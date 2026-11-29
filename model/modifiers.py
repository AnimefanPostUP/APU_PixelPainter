"""Stroke modifiers (pure, no Blender): what changes from stamp to stamp of a stroke.

Everything here is scaled by the *amount* -- the tool's Modifier value (M, 0..1; pen
pressure applied). The general spacing (when a stroke stamps) is not.

* **Gradient** (Bi-Color's colors: primary -> secondary): a distribution curve turns a
  position 0..1 into the mix 0 (primary) .. 1 (secondary) -- :func:`gradient_factor`.
* **Spacing pattern**: a curve over ``length`` px of the stroke (repeating), its y scaling
  the stamp's Strength / Alpha / Modifier (:func:`pattern_factor`).
* **Jitter**: the stamp's place (``model/jitter.py``, its radius times the amount) and its
  color: Hue / Saturation / Value shift by up to their range, the size of the shift
  distributed by a curve (x = the shift's size as a share of the range, y = how likely) --
  :func:`color_shift`, :func:`shift_rgb`.
* **Bi-Color**: the gradient laid along the stroke -- over ``length`` px once, repeating or
  back and forth (:func:`bicolor_position`); the left button starts at the primary color,
  the right one at the secondary.

Curves are anchors ``(x, y)`` in 0..1, linear in between (texts "x,y;x,y" like the jitter
curve: :func:`model.jitter.parse` / ``format_points``).
"""

import colorsys
import math
import random

from . import jitter

# ---- the gradient's distribution -----------------------------------------------------------

# A curve: x = the position on the gradient (0 .. 1), y = the mix there (0 primary .. 1
# secondary). Linear: the even gradient.
GRADIENT_PRESETS = (
    ('LINEAR', "Linear", ((0.0, 0.0), (1.0, 1.0))),
    ('EASE_IN', "Ease In", ((0.0, 0.0), (0.5, 0.15), (1.0, 1.0))),
    ('EASE_OUT', "Ease Out", ((0.0, 0.0), (0.5, 0.85), (1.0, 1.0))),
    ('SMOOTH', "Smooth", ((0.0, 0.0), (0.25, 0.1), (0.5, 0.5), (0.75, 0.9), (1.0, 1.0))),
    ('HARD', "Hard", ((0.0, 0.0), (0.49, 0.0), (0.51, 1.0), (1.0, 1.0))),
    ('MIDDLE', "Middle", ((0.0, 0.0), (0.3, 0.5), (0.7, 0.5), (1.0, 1.0))),
)
DEFAULT_GRADIENT = GRADIENT_PRESETS[0][2]
DEFAULT_GRADIENT_TEXT = jitter.format_points(DEFAULT_GRADIENT)


def gradient_factor(x, points=None):
    """The mix primary (0) .. secondary (1) at position ``x`` of the gradient (its
    distribution curve ``points``; None: even)."""
    x = max(0.0, min(1.0, float(x)))
    if not points:
        return x
    return max(0.0, min(1.0, jitter.evaluate(points, x)))


def mix(a, b, f):
    return tuple(p + (q - p) * f for p, q in zip(a[:3], b[:3]))


# ---- spacing pattern ----------------------------------------------------------------------

PATTERN_TARGETS = ('strength', 'alpha', 'modifier')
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
    return 1.0 - max(0.0, min(1.0, amount)) * (1.0 - y)


# ---- color jitter -------------------------------------------------------------------------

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


def color_shift(points, hue, saturation, value, amount=1.0, rng=random):
    """``(dh, ds, dv)`` for one stamp: hue in turns (``hue`` degrees at most), saturation /
    value in 0..1 units (``saturation`` / ``value`` at most); each with a random sign and
    a size drawn from the curve, times the amount."""
    amount = max(0.0, min(1.0, amount))
    out = []
    for limit, scale in ((hue, 1.0 / 360.0), (saturation, 1.0), (value, 1.0)):
        if limit <= 0.0 or amount <= 0.0:
            out.append(0.0)
            continue
        sign = -1.0 if rng.random() < 0.5 else 1.0
        out.append(sign * _magnitude(points, rng) * limit * scale * amount)
    return tuple(out)


def shift_rgb(rgb, shift):
    """``rgb`` with the HSV ``shift`` (from :func:`color_shift`) applied (hue wraps,
    saturation / value clamp)."""
    dh, ds, dv = shift
    if not (dh or ds or dv):
        return tuple(rgb[:3])
    h, s, v = colorsys.rgb_to_hsv(*(max(0.0, min(1.0, c)) for c in rgb[:3]))
    return colorsys.hsv_to_rgb((h + dh) % 1.0, max(0.0, min(1.0, s + ds)), max(0.0, min(1.0, v + dv)))


# ---- Bi-Color -----------------------------------------------------------------------------

BICOLOR_MODES = (
    ('ONCE', "Once", "Primary to secondary over the length, then the secondary"),
    ('REPEAT', "Repeat", "Primary to secondary, again and again"),
    ('PINGPONG', "Ping-Pong", "Primary to secondary and back"),
)
BICOLOR_MODE_IDS = tuple(m for m, _l, _d in BICOLOR_MODES)
BICOLOR_LENGTH = (2, 1024)


def bicolor_position(distance, length, mode):
    """Where on the gradient (0..1) a stamp ``distance`` px along the stroke lands."""
    length = max(1.0, float(length))
    d = max(0.0, float(distance)) / length
    if mode == 'ONCE':
        return min(1.0, d)
    if mode == 'REPEAT':
        return d % 1.0
    phase = d % 2.0
    return phase if phase <= 1.0 else 2.0 - phase


# ---- the stamps of a step -----------------------------------------------------------------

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


class Settings:
    """The modifiers' settings for one stroke step (read once, see ``StrokeTool.paint``)."""

    def __init__(self, amount=0.0, pattern=None, pattern_length=16, pattern_targets=(),
                 hue=0.0, saturation=0.0, value=0.0, color_curve=COLOR_CURVE_DEFAULT,
                 bicolor=False, bicolor_length=32, bicolor_mode='PINGPONG', gradient=None):
        self.amount = max(0.0, min(1.0, float(amount)))
        self.pattern = pattern                       # anchors, or None: off
        self.pattern_length = pattern_length
        self.pattern_targets = tuple(t for t in pattern_targets if t in PATTERN_TARGETS)
        self.hue, self.saturation, self.value = float(hue), float(saturation), float(value)
        self.color_curve = color_curve
        self.bicolor = bool(bicolor)
        self.bicolor_length = bicolor_length
        self.bicolor_mode = bicolor_mode
        self.gradient = gradient                     # (primary, secondary, distribution) for Bi-Color

    @property
    def colors(self):
        """Something changes the stamps' color."""
        return self.bicolor or self.hue > 0.0 or self.saturation > 0.0 or self.value > 0.0

    @property
    def active(self):
        """Something changes from stamp to stamp (else the step paints as before)."""
        if self.amount <= 0.0:
            return False
        return self.colors or (self.pattern is not None and bool(self.pattern_targets))

    def stamp(self, distance, color, strength, alpha, modifier, secondary=False, rng=random):
        """``(color, strength, alpha, modifier)`` of a stamp ``distance`` px along the stroke."""
        amount = self.amount
        if self.pattern is not None and self.pattern_targets:
            f = pattern_factor(self.pattern, distance, self.pattern_length, amount)
            if 'strength' in self.pattern_targets:
                strength *= f
            if 'alpha' in self.pattern_targets:
                alpha *= f
            if 'modifier' in self.pattern_targets:
                modifier *= f
        if self.bicolor and self.gradient is not None:
            primary, secondary_rgb, distribution = self.gradient
            x = bicolor_position(distance, self.bicolor_length, self.bicolor_mode)
            if secondary:
                x = 1.0 - x
            target = mix(primary, secondary_rgb, gradient_factor(x, distribution))
            color = mix(color, target, amount)
        if self.hue > 0.0 or self.saturation > 0.0 or self.value > 0.0:
            color = shift_rgb(color, color_shift(self.color_curve, self.hue, self.saturation, self.value,
                                                 amount, rng))
        return tuple(color[:3]), strength, alpha, modifier
