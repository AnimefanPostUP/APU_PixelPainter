"""Stroke modifiers (pure, no Blender): what changes from stamp to stamp of a stroke.

Everything here is scaled by the *amount* -- the tool's Modifier value (M, 0..1; pen
pressure applied). The general spacing (when a stroke stamps) is not.

Stroke (when / how strong):

* **Pattern**: a curve over ``length`` px of the stroke (repeating), its y scaling the
  stamp's Size / Strength / Alpha / Modifier (:func:`pattern_factor`).
* **Fade**: the stroke ramps up over its first ``fade_in`` px and, ``fade_out_after`` px in,
  ramps down over ``fade_out`` px (:func:`fade_factor`) -- Size / Strength / Alpha.
* **By Speed**: faster strokes get less (or, inverted, more) Size / Strength / Alpha / M:
  per target its own switch and curve (x = the speed, 0 at rest .. 1 at ``speed_max`` px / s;
  y = the factor -- a falling curve: faster = less, a rising one: faster = more):
  :func:`speed_factor`.

Shape and place:

* **Jitter**: the stamp's place (``model/jitter.py``, its radius times the amount; *Scatter*
  stamps every spacing step ``count`` times, each jittered on its own) -- and per channel
  (:data:`JITTER_CHANNELS`: Size, Strength, Alpha, Hue, Saturation, Brightness), each switched
  on its own, with its range and its own distribution curve (x = the shift's share of the
  range, y = how likely): :func:`jitter_shift`.
* **Dither**: stamps paint only the pixels of a checker / 4 x 4 Bayer pattern, ``level`` of
  them (:func:`dither_keep`).

Color:

* **Edge Color**: inside every stamp the tool's gradient (``model/gradient_ramp.py``) runs
  from its center (0) to its edge (1) -- by default the stamp's color into the other
  button's (the left button: the secondary, the right one: the primary) -- :func:`edge_color`.
* **Step**: every stroke paints the tertiary color (the pen menu's gradient slider), and the
  tertiary point moves on by 1 / x after it -- Clip / Repeat / Ping-Pong at the end, Flip
  starts at the secondary end (:func:`step_next`); the slider's marker shows where it is.
* **Palette**: the stamps take the active palette's colors -- along the stroke every
  ``length`` px, the next one each stroke, or at random (:func:`palette_color`).

* **Random** (per stroke): every stroke starts with random offsets of Hue / Saturation /
  Value / Size / Strength / Alpha, up to their ranges (:func:`random_offsets`).

Curves are anchors ``(x, y)`` in 0..1, linear in between (texts "x,y;x,y" like the jitter
curve: :func:`model.jitter.parse` / ``format_points``).
"""

import colorsys
import math
import random

from . import gradient_ramp, jitter

def mix(a, b, f):
    return tuple(p + (q - p) * f for p, q in zip(a[:3], b[:3]))


def _clamp01(v):
    return max(0.0, min(1.0, float(v)))


# ---- pattern --------------------------------------------------------------------------------

PATTERN_TARGETS = ('size', 'strength', 'alpha', 'modifier')
PATTERN_PRESETS = (
    ('PULSE', "Pulse", ((0.0, 1.0), (0.5, 0.2), (1.0, 1.0))),
    ('RAMP', "Ramp", ((0.0, 0.1), (1.0, 1.0))),
    ('FADE', "Fade", ((0.0, 1.0), (1.0, 0.1))),
    ('DASH', "Dash", ((0.0, 1.0), (0.49, 1.0), (0.51, 0.0), (1.0, 0.0))),
    ('DOTS', "Dots", ((0.0, 1.0), (0.15, 1.0), (0.2, 0.0), (1.0, 0.0))),
    ('WAVE', "Wave", ((0.0, 0.5), (0.25, 1.0), (0.5, 0.5), (0.75, 0.0), (1.0, 0.5))),
)
DEFAULT_PATTERN = PATTERN_PRESETS[0][2]
DEFAULT_PATTERN_TEXT = jitter.format_points(DEFAULT_PATTERN)
PATTERN_LENGTH = (2, 256)


def pattern_factor(points, distance, length, amount=1.0):
    """The pattern's factor at ``distance`` px along the stroke (repeating every ``length``
    px), pulled toward 1 as the amount drops (0: no effect)."""
    length = max(1.0, float(length))
    y = jitter.evaluate(points, (float(distance) % length) / length)
    return 1.0 - _clamp01(amount) * (1.0 - y)


# ---- fade ------------------------------------------------------------------------------------

FADE_TARGETS = ('size', 'strength', 'alpha')
FADE_LENGTH = (0, 1024)


def fade_factor(distance, fade_in, fade_out_after, fade_out, amount=1.0):
    """1 in the stroke's middle; ramps from 0 over the first ``fade_in`` px, and down to 0
    over ``fade_out`` px once ``fade_out_after`` px are painted (0: no fade out)."""
    d = max(0.0, float(distance))
    f = 1.0
    if fade_in > 0:
        f = min(f, d / float(fade_in))
    if fade_out > 0 and fade_out_after >= 0:
        f = min(f, 1.0 - (d - float(fade_out_after)) / float(fade_out))
    f = _clamp01(f)
    return 1.0 - _clamp01(amount) * (1.0 - f)


# ---- by speed --------------------------------------------------------------------------------

SPEED_TARGETS = ('size', 'strength', 'alpha', 'modifier')
SPEED_RANGE = (100, 20000)          # px / s at which the effect is complete
SPEED_SMOOTHING = 0.35              # share of a new measurement in the running speed


def measure_speed(previous, distance, dt):
    """The running stroke speed (px / s) after ``distance`` px in ``dt`` seconds."""
    if dt <= 1e-4:
        return previous or 0.0
    now = float(distance) / dt
    return now if previous is None else previous + (now - previous) * SPEED_SMOOTHING


SPEED_PRESETS = (
    ('FALL', "Faster: Less", ((0.0, 1.0), (1.0, 0.0))),
    ('RISE', "Faster: More", ((0.0, 0.0), (1.0, 1.0))),
    ('SOFT_FALL', "Soft Less", ((0.0, 1.0), (0.5, 0.85), (1.0, 0.3))),
    ('LATE_FALL', "Late Less", ((0.0, 1.0), (0.6, 1.0), (1.0, 0.0))),
    ('EARLY_FALL', "Early Less", ((0.0, 1.0), (0.3, 0.2), (1.0, 0.0))),
    ('SOFT_RISE', "Soft More", ((0.0, 0.3), (0.5, 0.85), (1.0, 1.0))),
)
DEFAULT_SPEED_CURVE = SPEED_PRESETS[0][2]


def speed_factor(speed, speed_max, curve=DEFAULT_SPEED_CURVE, amount=1.0):
    """The curve at the speed (x = 0 at rest .. 1 at ``speed_max``), pulled toward 1 as the
    amount drops."""
    x = _clamp01(float(speed) / max(1.0, float(speed_max)))
    f = _clamp01(jitter.evaluate(curve, x))
    return 1.0 - _clamp01(amount) * (1.0 - f)


# ---- dither ----------------------------------------------------------------------------------

DITHER_PATTERNS = (
    ('CHECKER', "Checker", "Every other pixel, like a chessboard"),
    ('BAYER', "Bayer", "An ordered 4 x 4 pattern: the level sets how many pixels"),
)
DITHER_PATTERN_IDS = tuple(p for p, _l, _d in DITHER_PATTERNS)
_BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


DITHER_SIZE = (1, 16)


def dither_keep(x, y, pattern, level, invert=False, size=1):
    """Does the dither pattern let pixel ``(x, y)`` be painted (``level``: the share kept;
    ``size``: the pattern's cells are that many pixels wide and high)?"""
    size = max(1, int(size))
    x, y = x // size, y // size
    if pattern == 'CHECKER':
        keep = (x + y) % 2 == 0
    else:
        keep = _BAYER[y % 4][x % 4] < _clamp01(level) * 16.0
    return keep != bool(invert)


# ---- color jitter -----------------------------------------------------------------------------

HUE_RANGE = 180.0           # degrees, either way
COLOR_CURVE_DEFAULT = jitter.DEFAULT_CURVE
COLOR_CURVE_PRESETS = (
    ('EVEN', "Even", ((0.0, 1.0), (1.0, 1.0))),
    ('SUBTLE', "Subtle", ((0.0, 1.0), (1.0, 0.0))),
    ('STRONG', "Strong", ((0.0, 0.0), (1.0, 1.0))),
    ('MOSTLY', "Mostly", ((0.0, 1.0), (0.3, 1.0), (0.35, 0.1), (1.0, 0.1))),
    ('MIDDLE', "Middle", ((0.0, 0.0), (0.5, 1.0), (1.0, 0.0))),
    ('EDGE', "Edge", ((0.0, 0.0), (0.7, 0.0), (0.75, 1.0), (1.0, 1.0))),
)
_TRIES = 32


def _magnitude(points, rng):
    """A shift size 0..1, distributed by the curve (rejection sampling)."""
    peak = max((y for _x, y in points), default=1.0)
    if peak <= 0.0:
        return 0.0
    for _ in range(_TRIES):
        x = rng.random()
        if rng.random() * peak <= jitter.evaluate(points, x):
            return x
    return 0.0


JITTER_CHANNELS = ('size', 'strength', 'alpha', 'hue', 'saturation', 'value')
JITTER_LABELS = {'place': "Place", 'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'hue': "Hue",
                 'saturation': "Saturation", 'value': "Brightness"}


def jitter_shift(points, limit, amount=1.0, rng=random):
    """One stamp's shift of a jitter channel: a random sign, a size drawn from the curve,
    times ``limit`` (the range) and the amount."""
    if limit <= 0.0 or amount <= 0.0:
        return 0.0
    sign = -1.0 if rng.random() < 0.5 else 1.0
    return sign * _magnitude(points, rng) * float(limit) * _clamp01(amount)


def color_shift(points, hue, saturation, value, amount=1.0, rng=random):
    """``(dh, ds, dv)`` for one stamp: hue in turns (``hue`` degrees at most), saturation /
    value in 0..1 units; each with a random sign and a size drawn from the curve, times the
    amount."""
    amount = _clamp01(amount)
    out = []
    for limit, scale in ((hue, 1.0 / 360.0), (saturation, 1.0), (value, 1.0)):
        if limit <= 0.0 or amount <= 0.0:
            out.append(0.0)
            continue
        sign = -1.0 if rng.random() < 0.5 else 1.0
        out.append(sign * _magnitude(points, rng) * limit * scale * amount)
    return tuple(out)


def shift_rgb(rgb, shift):
    """``rgb`` with the HSV ``shift`` applied (hue wraps, saturation / value clamp)."""
    dh, ds, dv = shift
    if not (dh or ds or dv):
        return tuple(rgb[:3])
    h, s, v = colorsys.rgb_to_hsv(*(_clamp01(c) for c in rgb[:3]))
    return colorsys.hsv_to_rgb((h + dh) % 1.0, _clamp01(s + ds), _clamp01(v + dv))


# ---- edge color ------------------------------------------------------------------------------

def edge_color(ramp, d, colors, base, amount=1.0):
    """``(rgb, alpha)`` of a stamp's pixel at ``d`` (0 center .. 1 edge): the gradient there
    (``model/gradient_ramp.py``; its stops' colors from ``colors``), mixed into the stamp's
    color ``base`` by the amount; the alpha scales how strongly the pixel is painted."""
    rgb, alpha = gradient_ramp.sample(ramp, d, colors)
    a = _clamp01(amount)
    return mix(base, rgb, a), 1.0 - a * (1.0 - alpha)


# ---- step ------------------------------------------------------------------------------------

# Step moves the tertiary point of the pen menu's gradient (``model/tertiary_color.py``) after
# every stroke; the strokes paint its color. At the end of the gradient: Clip stops there,
# Repeat starts over at the other end, Ping-Pong turns around.
STEP_COUNT = (2, 64)
STEP_MODES = (
    ('CLIP', "Clip", "Stops at the end of the gradient"),
    ('REPEAT', "Repeat", "Starts over at the other end"),
    ('PINGPONG', "Ping-Pong", "Turns around at the end"),
)
STEP_MODE_IDS = tuple(m for m, _l, _d in STEP_MODES)
_STEP_EPS = 1e-6


def step_start(flip=False):
    """``(t, direction)`` at the start: the primary end (Flip: the secondary end, stepping back)."""
    return (1.0, -1) if flip else (0.0, 1)


def step_next(t, direction, count, mode, flip=False):
    """``(t, direction)`` of the tertiary point after a stroke: one step of 1 / ``count`` on
    (snapped to the steps), the end handled by ``mode``. Clip / Repeat step away from the
    start (Flip: toward the primary); Ping-Pong keeps its direction until it turns."""
    count = max(1, int(count))
    if mode != 'PINGPONG':
        direction = -1 if flip else 1
    direction = 1 if direction >= 0 else -1
    k = int(round(_clamp01(t) * count))
    nxt = k + direction
    if 0 <= nxt <= count:
        return nxt / count, direction
    if mode == 'CLIP':
        return k / count, direction
    if mode == 'REPEAT':
        return (0.0 if direction > 0 else 1.0), direction
    direction = -direction                       # Ping-Pong: turn around
    nxt = max(0, min(count, k + direction))
    return nxt / count, direction


# ---- palette ---------------------------------------------------------------------------------

PALETTE_MODES = (
    ('ALONG', "Along", "The next color every Length pixels of the stroke"),
    ('STROKE', "Stroke", "One color per stroke, the next one with each stroke"),
    ('RANDOM', "Random", "A random color for every stamp"),
)
PALETTE_MODE_IDS = tuple(m for m, _l, _d in PALETTE_MODES)
PALETTE_LENGTH = (1, 512)


def palette_color(colors, mode, distance, length, stroke_index, rng=random):
    """The palette color of a stamp, or None without colors."""
    colors = [c for c in colors if c is not None]
    if not colors:
        return None
    if mode == 'RANDOM':
        return tuple(rng.choice(colors)[:3])
    if mode == 'STROKE':
        return tuple(colors[int(stroke_index) % len(colors)][:3])
    k = int(max(0.0, float(distance)) // max(1.0, float(length)))
    return tuple(colors[k % len(colors)][:3])


# ---- random per stroke ------------------------------------------------------------------------

RANDOM_CHANNELS = ('hue', 'saturation', 'value', 'size', 'strength', 'alpha')


def random_offsets(rng=random):
    """``{channel: -1 .. 1}``: the random draw of one stroke (scaled by the ranges later)."""
    return {channel: rng.uniform(-1.0, 1.0) for channel in RANDOM_CHANNELS}


# ---- the stamps of a step ---------------------------------------------------------------------

def stamp_distances(steps, start, travelled):
    """``(distances, travelled)``: the stroke distance at each stamp (``start``: the last
    stamp before, None at the stroke's start; ``travelled``: the distance so far)."""
    out = []
    prev = start
    d = float(travelled)
    for p in steps:
        if prev is not None:
            d += math.hypot(p[0] - prev[0], p[1] - prev[1])
        out.append(d)
        prev = p
    return out, d


class Stamp:
    """One stamp's look: its color, strength, alpha, M, a factor on its radius, and per
    pixel (Edge Color) a color function of the distance from its center ``d`` (0 .. 1)."""

    __slots__ = ('color', 'strength', 'alpha', 'modifier', 'size', 'edge')   # edge: d -> (rgb, alpha)

    def __init__(self, color, strength, alpha, modifier, size=1.0, edge=None):
        self.color, self.strength, self.alpha, self.modifier = tuple(color[:3]), strength, alpha, modifier
        self.size = size
        self.edge = edge          # d -> rgb, or None


class Settings:
    """The modifiers' settings for one stroke step (read once, see ``StrokeTool.paint``)."""

    def __init__(self, amount=0.0, pattern=None, pattern_length=16, pattern_targets=(),
                 jitters=None, edge=False, edge_ramp=None, colors=None, step=False, step_color=None, fade=False, fade_in=0, fade_out_after=0, fade_out=0, fade_targets=(),
                 speed=False, speed_value=0.0, speed_max=2000, speed_curves=None,
                 dither=False, dither_pattern='CHECKER', dither_level=0.5, dither_invert=False, dither_size=1,
                 palette=None, palette_mode='ALONG', palette_length=8, palette_stroke=0,
                 random_ranges=None, random_draw=None):
        self.amount = _clamp01(amount)
        self.pattern = pattern                       # anchors, or None: off
        self.pattern_length = pattern_length
        self.pattern_targets = tuple(t for t in pattern_targets if t in PATTERN_TARGETS)
        # {channel: (range, curve)} of the switched-on jitter channels (hue in degrees).
        self.jitters = {c: (float(r), curve) for c, (r, curve) in (jitters or {}).items()
                        if c in JITTER_CHANNELS and float(r) > 0.0}
        self.edge = bool(edge)
        self.edge_ramp = edge_ramp                   # Edge Color's gradient (a gradient_ramp.Ramp)
        self.colors_in = colors                      # (primary, secondary, tertiary): the stops' colors
        self.step = bool(step)
        self.step_color = tuple(step_color[:3]) if step_color is not None else None   # the tertiary color
        self.fade = bool(fade)
        self.fade_in, self.fade_out_after, self.fade_out = fade_in, fade_out_after, fade_out
        self.fade_targets = tuple(t for t in fade_targets if t in FADE_TARGETS)
        self.speed = bool(speed)
        self.speed_value, self.speed_max = float(speed_value), speed_max
        # {target: curve} of the switched-on targets
        self.speed_curves = {t: c for t, c in (speed_curves or {}).items() if t in SPEED_TARGETS}
        self.dither = bool(dither)
        self.dither_pattern, self.dither_level, self.dither_invert = dither_pattern, dither_level, dither_invert
        self.dither_size = max(1, int(dither_size or 1))
        self.palette = [c for c in (palette or ()) if c is not None]
        self.palette_mode, self.palette_length, self.palette_stroke = palette_mode, palette_length, palette_stroke
        self.random_ranges = {k: float(v) for k, v in (random_ranges or {}).items() if v}
        self.random_draw = random_draw or {}

    # ---- what is on ---------------------------------------------------------------------

    @property
    def colors(self):
        """Something changes the stamps' color."""
        return (self.edge or self.step or bool(self.palette)
                or any(c in self.jitters for c in ('hue', 'saturation', 'value'))
                or any(self.random_ranges.get(c) for c in ('hue', 'saturation', 'value')))

    @property
    def active(self):
        """Something changes from stamp to stamp (else the step paints as before)."""
        if self.amount <= 0.0:
            return False
        return (self.colors or self.dither or bool(self.jitters) or bool(self.random_ranges)
                or (self.pattern is not None and bool(self.pattern_targets))
                or (self.fade and bool(self.fade_targets)) or (self.speed and bool(self.speed_curves)))

    def keep_pixel(self, x, y):
        """Dither: may pixel ``(x, y)`` be painted? (None when no dither.)"""
        if not self.dither or self.amount <= 0.0:
            return None
        level = 1.0 - self.amount * (1.0 - _clamp01(self.dither_level))
        return dither_keep(x, y, self.dither_pattern, level, self.dither_invert, self.dither_size)

    # ---- one stamp ----------------------------------------------------------------------

    def stamp(self, distance, color, strength, alpha, modifier, secondary=False, rng=random):
        """The :class:`Stamp` ``distance`` px along the stroke."""
        amount = self.amount
        factors = {'size': 1.0, 'strength': 1.0, 'alpha': 1.0, 'modifier': 1.0}
        primary, secondary_rgb, tertiary = self.colors_in or ((1.0, 1.0, 1.0), (0.0, 0.0, 0.0), (0.5, 0.5, 0.5))
        if self.step and self.step_color is not None and not secondary:
            color = mix(color, self.step_color, amount)
        if self.palette:
            picked = palette_color(self.palette, self.palette_mode, distance, self.palette_length,
                                   self.palette_stroke, rng)
            if picked is not None:
                color = mix(color, picked, amount)
        rnd, draw = self.random_ranges, self.random_draw
        if any(rnd.get(c) for c in ('hue', 'saturation', 'value')):
            color = shift_rgb(color, (draw.get('hue', 0.0) * rnd.get('hue', 0.0) / 360.0 * amount,
                                      draw.get('saturation', 0.0) * rnd.get('saturation', 0.0) * amount,
                                      draw.get('value', 0.0) * rnd.get('value', 0.0) * amount))
        jit = self.jitters
        if any(c in jit for c in ('hue', 'saturation', 'value')):
            shifts = [jitter_shift(jit[c][1], jit[c][0], amount, rng) if c in jit else 0.0
                      for c in ('hue', 'saturation', 'value')]
            color = shift_rgb(color, (shifts[0] / 360.0, shifts[1], shifts[2]))
        if self.pattern is not None and self.pattern_targets:
            f = pattern_factor(self.pattern, distance, self.pattern_length, amount)
            for t in self.pattern_targets:
                factors[t] *= f
        if self.fade and self.fade_targets:
            f = fade_factor(distance, self.fade_in, self.fade_out_after, self.fade_out, amount)
            for t in self.fade_targets:
                factors[t] *= f
        if self.speed:
            for t, curve in self.speed_curves.items():
                factors[t] *= speed_factor(self.speed_value, self.speed_max, curve, amount)
        for t in ('size', 'strength', 'alpha'):
            if t in jit:
                factors[t] *= max(0.0, 1.0 + jitter_shift(jit[t][1], jit[t][0], amount, rng))
        for t in ('size', 'strength', 'alpha'):
            if rnd.get(t):
                factors[t] *= max(0.0, 1.0 + draw.get(t, 0.0) * rnd[t] * amount)
        edge = None
        if self.edge:
            target = primary if secondary else secondary_rgb
            base = tuple(color[:3])
            ramp = self.edge_ramp or gradient_ramp.default_ramp()
            palette = {'STAMP': base, 'OTHER': target, 'PRIMARY': primary, 'SECONDARY': secondary_rgb,
                       'TERTIARY': tertiary}
            edge = lambda d, r=ramp, c=palette, b=base: edge_color(r, d, c, b, amount)
        return Stamp(color, max(0.0, min(1.0, strength * factors['strength'])),
                     max(0.0, min(1.0, alpha * factors['alpha'])), modifier * factors['modifier'],
                     factors['size'], edge)


# ---- per tool: the values, their defaults, a summary ------------------------------------------

def _defaults():
    d = {
        'mod_pattern': False, 'mod_pattern_curve': DEFAULT_PATTERN_TEXT, 'mod_pattern_length': 16,
        'mod_fade': False, 'mod_fade_in': 24, 'mod_fade_out_after': 96, 'mod_fade_out': 0,
        'mod_speed': False, 'mod_speed_max': 2000,
        'mod_scatter': 1, 'mod_jit_place': True,
        'mod_dither': False, 'mod_dither_pattern': 'CHECKER', 'mod_dither_level': 0.5, 'mod_dither_invert': False,
        'mod_dither_size': 1,
        'mod_edge': False, 'mod_edge_ramp': gradient_ramp.DEFAULT_TEXT,
        'mod_step': False, 'mod_step_count': 4, 'mod_step_mode': 'REPEAT', 'mod_step_flip': False,
        'mod_palette': False, 'mod_palette_mode': 'ALONG', 'mod_palette_length': 8,
        'mod_random': False,
        'pen_pressure_size': False, 'pen_pressure_strength': False, 'pen_pressure_alpha': False,
        'pen_pressure_modifier': False, 'pen_pressure_min': 0.0,
    }
    for t in PATTERN_TARGETS:
        d[f'mod_pattern_{t}'] = t == 'strength'
    for t in FADE_TARGETS:
        d[f'mod_fade_{t}'] = t == 'strength'
    for t in SPEED_TARGETS:
        d[f'mod_speed_{t}'] = t == 'size'
        d[f'mod_speed_{t}_curve'] = jitter.format_points(DEFAULT_SPEED_CURVE)
    even = jitter.format_points(COLOR_CURVE_DEFAULT)
    for c in JITTER_CHANNELS:
        d[f'mod_jit_{c}'] = False
        d[f'mod_jit_{c}_range'] = 30.0 if c == 'hue' else 0.25
        d[f'mod_jit_{c}_curve'] = even
    for c in RANDOM_CHANNELS:
        d[f'mod_random_{c}'] = 0.0
    return d


DEFAULTS = _defaults()     # every per-tool modifier value (and the pen pressure's)


def is_tool_value(name):
    """A per-tool modifier value (stored in the tool's ``<TOOL>_modifiers``)."""
    return name in DEFAULTS


def decode(text):
    """The values stored in a tool's ``<TOOL>_modifiers`` text (only known ones)."""
    import json
    try:
        data = json.loads(text) if text else {}
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in DEFAULTS}


def encode(values):
    """The text of ``values`` -- only those that differ from the defaults."""
    import json
    kept = {k: v for k, v in sorted(values.items()) if k in DEFAULTS and v != DEFAULTS[k]}
    return json.dumps(kept, separators=(',', ':')) if kept else ""


def summary(get):
    """``[(name, details), ...]`` of the modifiers ``get(name)`` switches on (the Brush Edit
    window's Modifiers tab)."""
    out = []
    labels = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "M"}

    def targets(prefix, names):
        return ", ".join(labels[t] for t in names if get(f'{prefix}_{t}'))

    if get('mod_pattern'):
        out.append(("Pattern", f"{targets('mod_pattern', PATTERN_TARGETS) or 'nothing'}, every "
                               f"{int(get('mod_pattern_length'))} px"))
    if get('mod_fade'):
        parts = [f"in {int(get('mod_fade_in'))} px"] if get('mod_fade_in') else []
        if get('mod_fade_out'):
            parts.append(f"out after {int(get('mod_fade_out_after'))} px over {int(get('mod_fade_out'))} px")
        out.append(("Fade", f"{', '.join(parts) or 'no length'} ({targets('mod_fade', FADE_TARGETS)})"))
    if get('mod_speed'):
        out.append(("By Speed", f"{targets('mod_speed', SPEED_TARGETS) or 'nothing'} "
                                f"(full effect at {int(get('mod_speed_max'))} px/s)"))
    pressure = ", ".join(labels[c] for c in ('size', 'strength', 'alpha', 'modifier') if get(f'pen_pressure_{c}'))
    if pressure:
        out.append(("Pen Pressure", pressure))
    channels = []
    for c in JITTER_CHANNELS:
        if get(f'mod_jit_{c}'):
            r = get(f'mod_jit_{c}_range')
            channels.append(f"{JITTER_LABELS[c]} ± {int(round(r))}°" if c == 'hue'
                            else f"{JITTER_LABELS[c]} ± {r * 100:.0f}%")
    if int(get('mod_scatter') or 1) > 1:
        channels.append(f"Scatter x {int(get('mod_scatter'))}")
    if not get('mod_jit_place'):
        channels.append("no Place")
    if channels:
        out.append(("Jitter", ", ".join(channels)))
    if get('mod_dither'):
        pattern = get('mod_dither_pattern')
        size = int(get('mod_dither_size') or 1)
        out.append(("Dither", ("Checker" if pattern == 'CHECKER' else f"Bayer {get('mod_dither_level') * 100:.0f}%")
                    + (f", {size} px cells" if size > 1 else "")))
    if get('mod_edge'):
        out.append(("Edge Color", "the other color at the stamps' edge"))
    if get('mod_step'):
        mode = dict((m, label) for m, label, _d in STEP_MODES).get(get('mod_step_mode'), "")
        out.append(("Step", f"1 / {int(get('mod_step_count'))}, {mode}" + (", Flip" if get('mod_step_flip') else "")))
    if get('mod_palette'):
        mode = dict((m, label) for m, label, _d in PALETTE_MODES).get(get('mod_palette_mode'), "")
        out.append(("Palette", mode + (f", {int(get('mod_palette_length'))} px" if get('mod_palette_mode') == 'ALONG'
                                       else "")))
    if get('mod_random'):
        ranges = [JITTER_LABELS.get(c, c.title()) for c in RANDOM_CHANNELS if get(f'mod_random_{c}')]
        out.append(("Random", ", ".join(ranges) or "no range"))
    return out
