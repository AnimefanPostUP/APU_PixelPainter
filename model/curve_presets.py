"""Curve presets (pure, no bpy): the built-in presets of every curve the pen UI edits and
the user's own presets, stored as JSON (``curve_presets.json``, see
``utils/curve_library.py``).

A curve is a list of anchors ``(x, y)`` in 0..1 (the falloff curve's may carry a third
item, the Blender handle type, e.g. ``'VECTOR'`` for sharp corners). Every curve window
(``ui/pen/windows/curve.py``) edits one *kind*:

* ``'falloff'`` -- the brush's custom falloff (x = distance from the center, y = weight);
* ``'jitter'``  -- the jitter distribution (``model/jitter.py``);
* ``'edge'`` / ``'fill'`` / ``'ao'`` -- the Extras window's curves (``model/value_curve.py``).

Editing a curve never changes a stored preset: only *Save* in the preset popup writes
one (under a new name, or over an existing one). A user preset with a built-in's name
overrides that built-in (shown in its place); deleting it brings the built-in back.
"""

import json
from dataclasses import dataclass
from typing import Optional, Tuple

from . import falloff, jitter, modifiers, value_curve
from . import text as text_util

VERSION = 1
NAME_LENGTH = 12              # preset names are kept short (they show in a corner of the window)
QUICK_COUNT = 6               # built-ins shown in the window's bottom row (the rest: the Presets popup)
_DECIMALS = 4


@dataclass(frozen=True)
class CurveKind:
    id: str
    label: str
    builtins: Tuple                 # ((name, anchors), ...)
    linear: Tuple                   # what Reset falls back to without a chosen preset
    handles: bool = False           # anchors may carry a handle type (the brush curve)

    def builtin(self, name):
        key = _key(name)
        for preset_name, points in self.builtins:
            if _key(preset_name) == key:
                return preset_name, points
        return None


@dataclass(frozen=True)
class Preset:
    name: str
    points: Tuple
    builtin: bool                   # a built-in has this name
    user: bool                      # stored in the JSON (a user preset, or one overriding a built-in)


def _short(label):
    return {'Inverted': "Invert", 'Constant': "Flat", 'Threshold': "Hard"}.get(label, label)


_DOWN = ((0.0, 1.0), (1.0, 0.0))
_UP = ((0.0, 0.0), (1.0, 1.0))
def _key(name):
    return str(name or "").strip().lower()


# The same basic shapes in every curve window (after the kind's own ones; names already
# taken by the kind are skipped).
COMMON = (
    ("Rise", _UP), ("Fall", _DOWN), ("Flat", ((0.0, 1.0), (1.0, 1.0))),
    ("Ease In", ((0.0, 0.0), (0.5, 0.15), (1.0, 1.0))), ("Ease Out", ((0.0, 0.0), (0.5, 0.85), (1.0, 1.0))),
    ("S-Curve", ((0.0, 0.0), (0.25, 0.08), (0.5, 0.5), (0.75, 0.92), (1.0, 1.0))),
    ("Hill", ((0.0, 0.0), (0.5, 1.0), (1.0, 0.0))), ("Valley", ((0.0, 1.0), (0.5, 0.0), (1.0, 1.0))),
)


def _with_common(builtins):
    names = {_key(name) for name, _points in builtins}
    return tuple(builtins) + tuple((n, p) for n, p in COMMON if _key(n) not in names)


def flip_points(points, axis):
    """``points`` mirrored: ``'X'`` -- left <-> right (the order reversed), ``'Y'`` -- up <->
    down. Anything after x, y (a handle type) stays with its anchor."""
    out = []
    for p in points:
        x, y, rest = float(p[0]), float(p[1]), tuple(p[2:])
        out.append((1.0 - x, y, *rest) if axis == 'X' else (x, 1.0 - y, *rest))
    return sorted(out, key=lambda p: p[0])

_KINDS = (
    CurveKind('falloff', "Falloff",
              (("Linear", _DOWN), ("Flat", ((0.0, 1.0), (1.0, 1.0))),
               *((_short(label), points) for _pid, label, points in falloff.CURVE_PRESETS)),
              _DOWN, handles=True),
    CurveKind('jitter', "Jitter", tuple((label, points) for _pid, label, points in jitter.PRESETS), _DOWN),
    CurveKind('edge', "Edges", tuple((_short(label), points) for _pid, label, points in value_curve.EDGE_PRESETS),
              _DOWN),
    CurveKind('fill', "Fill", tuple((_short(label), points) for _pid, label, points in value_curve.FILL_PRESETS),
              _DOWN),
    CurveKind('ao', "AO", tuple((_short(label), points) for _pid, label, points in value_curve.AO_PRESETS), _UP),
    CurveKind('pattern', "Pattern", tuple((label, points) for _pid, label, points in modifiers.PATTERN_PRESETS),
              ((0.0, 1.0), (1.0, 1.0))),
    CurveKind('speed', "Speed", tuple((label, points) for _pid, label, points in modifiers.SPEED_PRESETS), _DOWN),
    CurveKind('tone', "Tone", (
        ("Linear", _UP), ("Brighten", ((0.0, 0.0), (0.5, 0.68), (1.0, 1.0))),
        ("Darken", ((0.0, 0.0), (0.5, 0.32), (1.0, 1.0))),
        ("Contrast", ((0.0, 0.0), (0.25, 0.15), (0.75, 0.85), (1.0, 1.0))),
        ("Soft", ((0.0, 0.12), (0.5, 0.5), (1.0, 0.88))),
        ("Invert", _DOWN),
        ("Solarize", ((0.0, 0.0), (0.5, 1.0), (1.0, 0.0))),
        ("Bands", ((0.0, 0.0), (0.32, 0.0), (0.34, 0.5), (0.65, 0.5), (0.67, 1.0), (1.0, 1.0))),
    ), _UP),
    CurveKind('colorjit', "Color Jitter",
              tuple((label, points) for _pid, label, points in modifiers.COLOR_CURVE_PRESETS), _DOWN),
)
KINDS = {k.id: CurveKind(k.id, k.label, _with_common(k.builtins), k.linear, k.handles) for k in _KINDS}


def kind(kind_id):
    return KINDS.get(kind_id) or KINDS['falloff']


def clean_name(text):
    """A preset name (:func:`model.text.clean_name`, at most ``NAME_LENGTH`` characters)."""
    return text_util.clean_name(text, NAME_LENGTH)


def normalize(points, handles=False):
    """Anchors sorted by x, clamped to 0..1, rounded; ``(x, y)`` or (``handles``) ``(x, y,
    handle)`` when one is given. None when fewer than two are valid."""
    out = []
    for p in points or ():
        try:
            x = round(min(1.0, max(0.0, float(p[0]))), _DECIMALS)
            y = round(min(1.0, max(0.0, float(p[1]))), _DECIMALS)
        except (TypeError, ValueError, IndexError):
            continue
        handle = p[2] if handles and len(p) > 2 and isinstance(p[2], str) else None
        out.append((x, y, handle) if handle else (x, y))
    out.sort(key=lambda p: p[0])
    return tuple(out) if len(out) >= 2 else None


def same_curve(a, b, tolerance=2e-3):
    """Do two anchor lists describe the same curve (positions only)?"""
    if a is None or b is None or len(a) != len(b):
        return False
    pa = sorted((float(p[0]), float(p[1])) for p in a)
    pb = sorted((float(p[0]), float(p[1])) for p in b)
    return all(abs(x0 - x1) <= tolerance and abs(y0 - y1) <= tolerance for (x0, y0), (x1, y1) in zip(pa, pb))


def sampler(kind_id, points):
    """``t -> y`` for drawing a preset: linear for the jitter (as it is used), else the smooth
    monotone curve (close to the brush curve's auto handles)."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    if kind_id == 'jitter':
        pts = jitter.clean(pts)
        return lambda t: jitter.evaluate(pts, t)
    return lambda t: value_curve.sample(pts, t)


# ---- the library: user presets (JSON) over the built-ins ------------------------------------

class Library:
    """User presets per kind (``{kind: [(name, anchors), ...]}``, in the order saved) over
    the built-ins. Pure: :mod:`utils.curve_library` reads / writes the file."""

    def __init__(self, user=None):
        self.user = {}
        for kind_id, presets in (user or {}).items():
            for name, points in presets:
                self.save(kind_id, name, points)

    # ---- reading --------------------------------------------------------------------

    def _user_index(self, kind_id, name):
        key = _key(name)
        for i, (preset_name, _points) in enumerate(self.user.get(kind_id, ())):
            if _key(preset_name) == key:
                return i
        return None

    def user_presets(self, kind_id):
        """The JSON presets of a kind (the ones the manager popup can delete)."""
        k = kind(kind_id)
        return [Preset(name, points, k.builtin(name) is not None, True) for name, points in self.user.get(kind_id, ())]

    def entries(self, kind_id):
        """Every preset of a kind: the built-ins (overridden ones in their place), then the
        user's own."""
        k = kind(kind_id)
        out = []
        for name, points in k.builtins:
            i = self._user_index(kind_id, name)
            if i is not None:
                out.append(Preset(self.user[kind_id][i][0], self.user[kind_id][i][1], True, True))
            else:
                out.append(Preset(name, normalize(points, k.handles), True, False))
        out += [p for p in self.user_presets(kind_id) if not p.builtin]
        return out

    def quick(self, kind_id, count=QUICK_COUNT):
        """The first built-ins (or their overrides): the window's bottom row."""
        return [p for p in self.entries(kind_id) if p.builtin][:count]

    def find(self, kind_id, name) -> Optional[Preset]:
        key = _key(name)
        for preset in self.entries(kind_id):
            if _key(preset.name) == key:
                return preset
        return None

    def is_user(self, kind_id, name):
        return self._user_index(kind_id, name) is not None

    # ---- writing --------------------------------------------------------------------

    def save(self, kind_id, name, points):
        """Store (or overwrite) a user preset; False when the name or the anchors are unusable."""
        if kind_id not in KINDS:
            return False
        name = clean_name(name)
        pts = normalize(points, KINDS[kind_id].handles)
        if not name or pts is None:
            return False
        presets = self.user.setdefault(kind_id, [])
        i = self._user_index(kind_id, name)
        if i is None:
            presets.append((name, pts))
        else:
            presets[i] = (name, pts)
        return True

    def delete(self, kind_id, name):
        i = self._user_index(kind_id, name)
        if i is None:
            return False
        del self.user[kind_id][i]
        return True


def encode(library):
    kinds = {kind_id: [{'name': name, 'points': [list(p) for p in points]} for name, points in presets]
             for kind_id, presets in library.user.items() if presets}
    return json.dumps({'version': VERSION, 'kinds': kinds}, indent=1, sort_keys=True)


def decode(text):
    """A :class:`Library` from :func:`encode`'s text; unreadable parts are skipped."""
    try:
        raw = json.loads(text) if text else {}
    except (TypeError, ValueError):
        raw = {}
    kinds = raw.get('kinds') if isinstance(raw, dict) else None
    user = {}
    if isinstance(kinds, dict):
        for kind_id, presets in kinds.items():
            if kind_id not in KINDS or not isinstance(presets, list):
                continue
            for entry in presets:
                if isinstance(entry, dict) and isinstance(entry.get('points'), list):
                    user.setdefault(kind_id, []).append((entry.get('name'), entry['points']))
    return Library(user)


# ---- groups: the sets of presets a curve window can show / load from ---------------------------

COMMON_GROUP = 'COMMON'
CUSTOM_GROUP = 'CUSTOM'


def kind_group(kind_id):
    return f'KIND:{kind_id}'


def groups():
    """``[(group id, label)]``: every curve kind's presets, the basic shapes, the user's own."""
    return [(kind_group(k.id), k.label) for k in KINDS.values()] + [(COMMON_GROUP, "Basic"), (CUSTOM_GROUP, "Custom")]


def group_presets(library, group_id):
    """``[(name, anchors)]`` of a group: a kind's presets (built-ins and the user's), the basic
    shapes, or every user preset of every kind."""
    if group_id == COMMON_GROUP:
        return [(name, normalize(points)) for name, points in COMMON]
    if group_id == CUSTOM_GROUP:
        return [(name, points) for kind_id in KINDS for name, points in library.user.get(kind_id, ())]
    kind_id = group_id.split(':', 1)[1] if group_id.startswith('KIND:') else group_id
    if kind_id not in KINDS:
        return []
    return [(p.name, p.points) for p in library.entries(kind_id)]
