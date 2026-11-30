"""Gradients (pure, no Blender): color stops along 0 .. 1, like a color ramp in a graphics
program.

A :class:`Stop` has a position, where its color comes from (``source``), an alpha, and how
the gradient goes on to the next stop: its blend (``interp``: Linear / Ease / Smooth /
Constant) and the *midpoint* between the two (where the mix is half way; 0.5 = in the
middle). A stop's color is either fixed (``FIXED`` with ``color``) or taken when the gradient
is used (:data:`SOURCES`): the stamp's own color, the other mouse button's color, the
primary, secondary or tertiary color -- so the same gradient follows the colors chosen.

:class:`Ramp`: the stops (kept sorted) and the color space the mix runs in (RGB, or HSV:
around the hue circle the short way). :func:`sample` gives ``(rgb, alpha)`` at a position.
Text: :func:`encode` / :func:`decode` (JSON); :class:`Library`: the built-in presets and the
user's (``gradient_presets.json``, ``utils/gradient_library.py``).
"""

import colorsys
import json
from dataclasses import dataclass, field, replace
from typing import List, Tuple

SOURCES = (
    ('STAMP', "Stamp", "The stamp's own color (the brush color, after the other modifiers)"),
    ('OTHER', "Other", "The other mouse button's color (left: the secondary, right: the primary)"),
    ('PRIMARY', "Primary", "The primary color"),
    ('SECONDARY', "Second.", "The secondary color"),
    ('TERTIARY', "Tert.", "The tertiary color (the point on the pen menu's gradient)"),
    ('FIXED', "Custom", "A color of its own"),
)
SOURCE_IDS = tuple(s for s, _l, _d in SOURCES)
INTERPS = (
    ('LINEAR', "Linear", "An even mix to the next stop"),
    ('EASE', "Ease", "Eases out of this stop and into the next"),
    ('SMOOTH', "Smooth", "A softer ease (flat at both ends)"),
    ('CONSTANT', "Constant", "This stop's color up to the next one: a hard edge"),
)
INTERP_IDS = tuple(i for i, _l, _d in INTERPS)
SPACES = (('RGB', "RGB", "Mix the red, green and blue values"),
          ('HSV', "HSV", "Mix hue, saturation and value (the hue the short way around)"))
SPACE_IDS = tuple(s for s, _l, _d in SPACES)
MID_RANGE = (0.05, 0.95)
MAX_STOPS = 16
VERSION = 1


def _clamp01(v):
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


@dataclass(frozen=True)
class Stop:
    position: float
    source: str = 'FIXED'
    color: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    alpha: float = 1.0
    interp: str = 'LINEAR'        # how it goes on to the next stop
    mid: float = 0.5              # where the mix to the next stop is half way (0 .. 1 of the way)

    @classmethod
    def of(cls, data):
        if not isinstance(data, dict):
            return None
        try:
            color = tuple(_clamp01(c) for c in (data.get('color') or (1.0, 1.0, 1.0))[:3])
            if len(color) != 3:
                color = (1.0, 1.0, 1.0)
        except TypeError:
            color = (1.0, 1.0, 1.0)
        source = data.get('source', 'FIXED')
        interp = data.get('interp', 'LINEAR')
        lo, hi = MID_RANGE
        return cls(position=_clamp01(data.get('position', 0.0)),
                   source=source if source in SOURCE_IDS else 'FIXED', color=color,
                   alpha=_clamp01(data.get('alpha', 1.0)),
                   interp=interp if interp in INTERP_IDS else 'LINEAR',
                   mid=max(lo, min(hi, float(data.get('mid', 0.5) or 0.5))))

    def to_dict(self):
        return {'position': round(self.position, 4), 'source': self.source,
                'color': [round(c, 4) for c in self.color], 'alpha': round(self.alpha, 4),
                'interp': self.interp, 'mid': round(self.mid, 4)}


@dataclass(frozen=True)
class Ramp:
    stops: Tuple[Stop, ...] = field(default_factory=tuple)
    space: str = 'RGB'

    def __post_init__(self):
        object.__setattr__(self, 'stops', tuple(sorted(self.stops, key=lambda s: s.position)))

    # ---- editing (each returns a new ramp; ``index``: the stop's index in ``stops``) ----

    def with_stop(self, index, **changes):
        """The stop ``index`` changed; returns ``(ramp, its new index)`` (moving it may
        reorder the stops)."""
        if not 0 <= index < len(self.stops):
            return self, index
        changed = replace(self.stops[index], **changes)
        others = [s for i, s in enumerate(self.stops) if i != index]
        ramp = Ramp(tuple(others) + (changed,), self.space)
        return ramp, _index_of(ramp, changed)

    def added(self, position, colors=None):
        """A new fixed stop at ``position`` in the color the gradient has there; returns
        ``(ramp, its index)`` (unchanged at :data:`MAX_STOPS`)."""
        if len(self.stops) >= MAX_STOPS:
            return self, None
        rgb, alpha = sample(self, position, colors or {})
        stop = Stop(_clamp01(position), 'FIXED', tuple(rgb), alpha)
        ramp = Ramp(self.stops + (stop,), self.space)
        return ramp, _index_of(ramp, stop)

    def removed(self, index):
        """Without the stop ``index`` (a gradient keeps two stops at least)."""
        if len(self.stops) <= 2 or not 0 <= index < len(self.stops):
            return self
        return Ramp(tuple(s for i, s in enumerate(self.stops) if i != index), self.space)

    def flipped(self):
        """Mirrored: positions 1 - x (each segment's midpoint and blend move with it)."""
        stops = list(self.stops)
        out = []
        for i, s in enumerate(stops):
            prev = stops[i - 1] if i > 0 else None      # the segment that now follows this stop
            out.append(replace(s, position=1.0 - s.position,
                               interp=prev.interp if prev is not None else s.interp,
                               mid=(1.0 - prev.mid) if prev is not None else s.mid))
        return Ramp(tuple(out), self.space)


def _index_of(ramp, stop):
    return next(i for i, s in enumerate(ramp.stops) if s is stop)


def default_ramp():
    """The stamp's color in the middle, the other button's at the edge (Edge Color's)."""
    return Ramp((Stop(0.0, 'STAMP'), Stop(1.0, 'OTHER')))


# ---- colors ----------------------------------------------------------------------------------

def stop_rgb(stop, colors):
    """The stop's color: its own (``FIXED``) or ``colors[source]``."""
    if stop.source == 'FIXED':
        return tuple(stop.color)
    rgb = colors.get(stop.source)
    return tuple(rgb[:3]) if rgb is not None else tuple(stop.color)


def _shape(u, interp, mid):
    """The mix 0 .. 1 at ``u`` of a segment (its midpoint ``mid``, its blend)."""
    u = _clamp01(u)
    if interp == 'CONSTANT':
        return 0.0
    m = max(MID_RANGE[0], min(MID_RANGE[1], mid))
    u = 0.5 * u / m if u <= m else 0.5 + 0.5 * (u - m) / (1.0 - m)     # the midpoint is half way
    if interp == 'EASE':
        return u * u * (3.0 - 2.0 * u)
    if interp == 'SMOOTH':
        return u * u * u * (u * (6.0 * u - 15.0) + 10.0)
    return u


def _mix(a, b, f, space):
    if space == 'HSV':
        ha, sa, va = colorsys.rgb_to_hsv(*a)
        hb, sb, vb = colorsys.rgb_to_hsv(*b)
        if sa < 1e-6:
            ha = hb
        if sb < 1e-6:
            hb = ha
        dh = ((hb - ha + 0.5) % 1.0) - 0.5          # the short way around
        return colorsys.hsv_to_rgb((ha + dh * f) % 1.0, sa + (sb - sa) * f, va + (vb - va) * f)
    return tuple(p + (q - p) * f for p, q in zip(a, b))


def sample(ramp, x, colors):
    """``(rgb, alpha)`` of ``ramp`` at ``x`` (0 .. 1); ``colors``: ``{source: rgb}``."""
    stops = ramp.stops
    if not stops:
        return (0.0, 0.0, 0.0), 0.0
    x = _clamp01(x)
    if x <= stops[0].position:
        return stop_rgb(stops[0], colors), stops[0].alpha
    for a, b in zip(stops, stops[1:]):
        if x <= b.position:
            span = b.position - a.position
            f = 1.0 if span <= 1e-9 else _shape((x - a.position) / span, a.interp, a.mid)
            rgb = _mix(stop_rgb(a, colors), stop_rgb(b, colors), f, ramp.space)
            return tuple(_clamp01(c) for c in rgb), a.alpha + (b.alpha - a.alpha) * f
    return stop_rgb(stops[-1], colors), stops[-1].alpha


# ---- text ------------------------------------------------------------------------------------

def to_dict(ramp):
    return {'version': VERSION, 'space': ramp.space, 'stops': [s.to_dict() for s in ramp.stops]}


def of_dict(data):
    if not isinstance(data, dict):
        return None
    stops = [s for s in (Stop.of(d) for d in data.get('stops') or ()) if s is not None]
    if len(stops) < 2:
        return None
    space = data.get('space', 'RGB')
    return Ramp(tuple(stops[:MAX_STOPS]), space if space in SPACE_IDS else 'RGB')


def encode(ramp):
    return json.dumps(to_dict(ramp), separators=(',', ':'))


def decode(text, fallback=None):
    """The ramp stored in ``text``; ``fallback`` (default: :func:`default_ramp`) when broken."""
    try:
        ramp = of_dict(json.loads(text)) if text else None
    except (TypeError, ValueError):
        ramp = None
    return ramp if ramp is not None else (fallback if fallback is not None else default_ramp())


DEFAULT_TEXT = encode(default_ramp())


# ---- presets ---------------------------------------------------------------------------------

BUILTINS = (
    ("Two Colors", Ramp((Stop(0.0, 'STAMP'), Stop(1.0, 'OTHER')))),
    ("Primary - Secondary", Ramp((Stop(0.0, 'PRIMARY'), Stop(1.0, 'SECONDARY')))),
    ("Three Colors", Ramp((Stop(0.0, 'PRIMARY'), Stop(0.5, 'TERTIARY'), Stop(1.0, 'SECONDARY')))),
    ("Rim", Ramp((Stop(0.0, 'STAMP'), Stop(0.6, 'STAMP', interp='SMOOTH'), Stop(1.0, 'OTHER')))),
    ("Hard Edge", Ramp((Stop(0.0, 'STAMP', interp='CONSTANT'), Stop(0.5, 'OTHER'), Stop(1.0, 'OTHER')))),
    ("Fade Out", Ramp((Stop(0.0, 'STAMP', interp='EASE'), Stop(1.0, 'STAMP', alpha=0.0)))),
    ("Hue Wheel", Ramp((Stop(0.0, 'FIXED', (1.0, 0.0, 0.0)), Stop(0.5, 'FIXED', (0.0, 1.0, 0.0)),
                        Stop(1.0, 'FIXED', (0.0, 0.0, 1.0))), 'HSV')),
    ("Glow", Ramp((Stop(0.0, 'FIXED', (1.0, 1.0, 1.0), interp='EASE', mid=0.35), Stop(1.0, 'STAMP')))),
)


@dataclass
class Library:
    """The built-in presets and the user's (``[(name, ramp)]``; a user preset may replace a
    built-in of the same name)."""
    user: List[Tuple[str, Ramp]] = field(default_factory=list)

    def entries(self):
        """``[(name, ramp, is_user)]``: the built-ins (or their user versions), then the
        other user presets."""
        users = {name: ramp for name, ramp in self.user}
        out = [(name, users.get(name, ramp), name in users) for name, ramp in BUILTINS]
        builtin_names = {name for name, _ramp in BUILTINS}
        out += [(name, ramp, True) for name, ramp in self.user if name not in builtin_names]
        return out

    def find(self, name):
        return next((ramp for n, ramp, _user in self.entries() if n == name), None)

    def next_name(self, base="Gradient"):
        names = {n for n, _r, _u in self.entries()}
        k = 1
        while f"{base} {k}" in names:
            k += 1
        return f"{base} {k}"

    def save(self, name, ramp):
        self.user = [(n, r) for n, r in self.user if n != name] + [(name, ramp)]

    def delete(self, name):
        """Remove the user's preset ``name`` (a built-in comes back as it was)."""
        before = len(self.user)
        self.user = [(n, r) for n, r in self.user if n != name]
        return len(self.user) != before


def encode_library(library):
    return json.dumps({'version': VERSION, 'presets': [{'name': n, 'gradient': to_dict(r)} for n, r in library.user]},
                      indent=1)


def decode_library(text):
    try:
        data = json.loads(text) if text else {}
    except (TypeError, ValueError):
        data = {}
    user = []
    for item in (data.get('presets') or []) if isinstance(data, dict) else []:
        if not isinstance(item, dict) or not str(item.get('name') or '').strip():
            continue
        ramp = of_dict(item.get('gradient'))
        if ramp is not None:
            user.append((str(item['name']).strip()[:24], ramp))
    return Library(user)
