"""Custom brushes (pure, no bpy): the settings a brush stores, brush records, the library
(JSON, ``custom_brushes.json``, see ``brushes/storage.py``), pixel icons and the color shift.

A *brush* is either a built-in tool (its id is the tool id) or a **custom brush**: a base
tool plus its own copy of every setting, a name and an icon. Every setting of a brush is
stored as ``[value, global]``:

* ``global`` -- the brush uses the shared (global) value instead of its own;
* ``value``  -- its value; for a global one the shared value at the time it was saved, so
  *Reset* can put the shared value back too.

A brush keeps two sets: ``settings`` (the working values, what the brush had when it was
left) and ``saved`` (what *Save* stored; *Reset* goes back to them). Settings listed in
``ignore`` are skipped by *Reset*. Built-in tools only keep ``saved`` and ``ignore``
(their working values are the tools' own properties); before they are saved once, their
saved values are the defaults.

How the settings reach the painting code (WindowManager properties, the swap of shared
values while a custom brush is active) is ``brushes/service.py``; this module only
describes them.
"""

import base64
import colorsys
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import text as text_util

VERSION = 1
NAME_LENGTH = 24
ICON_SIZE = 64                    # pixel icons are ICON_SIZE x ICON_SIZE RGBA
ID_PREFIX = 'CB'                  # custom brush ids: 'CB1', 'CB2', ... (never a tool id)
FLOAT_TOLERANCE = 1e-4

# Pages of the edit window, in order.
PAGES = (('VALUES', "Values"), ('STROKE', "Stroke"), ('COLOR', "Color"), ('TOOL', "Tool"),
         ('MODIFIERS', "Modifiers"))

# Kinds (how the value reaches the tools, see brushes/service.py):
#   'native' -- per tool properties with a use-global toggle (size, strength, jitter, spacing);
#   'tool'   -- a per tool property without a global one (the falloff type);
#   'shared' -- one property for every tool; a custom brush may keep its own value, swapped in
#               while it is active (built-in tools always use the shared value).
NATIVE, TOOL, SHARED = 'native', 'tool', 'shared'
# A custom brush's icon adjustments (``Brush.icon``): hue in degrees, saturation / brightness -1 .. 1.
ICON_ADJUSTMENTS = (('hue', "Hue", (-180, 180)), ('saturation', "Saturation", (-1.0, 1.0)),
                    ('value', "Brightness", (-1.0, 1.0)))


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    page: str
    kind: str
    type: str                     # 'int' | 'float' | 'enum' | 'bool' | 'curve' | 'text'
    default: object = None        # None: unknown (Reset leaves it alone until saved once)
    range: Optional[Tuple[float, float]] = None
    fmt: str = ''                 # '' | 'px' | 'ms' | 'percent' | 'signed_percent' | 'deg'
    items: Tuple = ()             # enum: ((id, label), ...); empty = the property's own items
    tools: Optional[Tuple[str, ...]] = None   # only these tools (None: ``rule`` decides)
    rule: str = 'stroke'          # 'stroke' | 'strength' | 'alpha' | 'modifier' | 'falloff' | 'color' | 'modifiers'
    group: str = ''               # settings sharing one use-global toggle (spacing)

    @property
    def can_global(self):
        return self.kind in (NATIVE, SHARED)


SPACING_ITEMS = (('FREE', "Distance"), ('TIME', "Time"))
PULL_ITEMS = (('DRAG', "Drag"), ('PINCH', "Pinch"), ('PUSH', "Push"))
REPAIR_ITEMS = (('AUTO', "Auto"), ('SOURCE', "Source"))

SETTINGS = (
    # ---- Values: size and the S / A / M sliders (per mouse button) ----
    Setting('size', "Size", 'VALUES', NATIVE, 'int', 1, (0, 64), 'px'),
    Setting('strength', "Strength", 'VALUES', NATIVE, 'float', 1.0, (0.0, 1.0), 'percent', rule='strength'),
    Setting('strength_rmb', "Strength (Right)", 'VALUES', NATIVE, 'float', 1.0, (0.0, 1.0), 'percent',
            rule='strength'),
    Setting('alpha', "Alpha", 'VALUES', NATIVE, 'float', 1.0, (0.0, 1.0), 'percent', rule='alpha'),
    Setting('alpha_rmb', "Alpha (Right)", 'VALUES', NATIVE, 'float', 1.0, (0.0, 1.0), 'percent', rule='alpha'),
    Setting('modifier', "Modifier", 'VALUES', NATIVE, 'float', 0.5, (0.0, 1.0), 'percent', rule='modifier'),
    Setting('modifier_rmb', "Modifier (Right)", 'VALUES', NATIVE, 'float', 0.5, (0.0, 1.0), 'percent',
            rule='modifier'),
    # ---- Stroke: spacing, jitter, falloff ----
    Setting('spacing_mode', "Spacing", 'STROKE', NATIVE, 'enum', 'FREE', items=SPACING_ITEMS, group='spacing'),
    Setting('spacing_distance', "Distance", 'STROKE', NATIVE, 'int', 1, (1, 64), 'px', group='spacing'),
    Setting('spacing_interval', "Interval", 'STROKE', NATIVE, 'int', 100, (5, 1000), 'ms', group='spacing'),
    Setting('spacing_constant', "Constant", 'STROKE', NATIVE, 'bool', False, group='spacing'),
    Setting('jitter', "Jitter", 'STROKE', NATIVE, 'int', 0, (0, 32), 'px'),
    Setting('falloff', "Falloff", 'STROKE', TOOL, 'enum', None, rule='falloff'),
    Setting('falloff_hardness', "Shape Hardness", 'STROKE', SHARED, 'float', 0.0, (0.0, 1.0), 'percent',
            rule='falloff'),
    Setting('falloff_sharpness', "Shape Sharpness", 'STROKE', SHARED, 'float', 0.0, (0.0, 1.0), 'percent',
            rule='falloff'),
    Setting('falloff_curve', "Custom Curve", 'STROKE', SHARED, 'curve', None, rule='falloff'),
    # ---- Color: blend mode, Alphalock ----
    Setting('blend', "Blend", 'COLOR', SHARED, 'enum', 'MIX', rule='color'),
    # The tool's stroke modifiers (model/modifiers.py: its values as JSON, ``<TOOL>_modifiers``).
    Setting('modifiers', "Modifiers", 'MODIFIERS', TOOL, 'text', "", rule='modifiers'),
    Setting('protect_transparent', "Alphalock", 'COLOR', SHARED, 'bool', False),
    # ---- Tool: the settings of one tool (shared properties) ----
    Setting('spray_strength', "Spray Density", 'TOOL', SHARED, 'float', 0.1, (0.01, 1.0), 'percent',
            tools=('SPRAY',)),
    Setting('rust_scale', "Rust Scale", 'TOOL', SHARED, 'int', 8, (2, 48), 'px', tools=('RUST',)),
    Setting('rust_coverage', "Rust Coverage", 'TOOL', SHARED, 'float', 0.6, (0.0, 1.0), 'percent',
            tools=('RUST',)),
    Setting('particle_count', "Particle Count", 'TOOL', SHARED, 'int', 6, (1, 24), '', tools=('PARTICLES',)),
    Setting('particle_bounces', "Particle Bounces", 'TOOL', SHARED, 'int', 2, (0, 6), '', tools=('PARTICLES',)),
    Setting('particle_size', "Particle Size", 'TOOL', SHARED, 'int', 2, (0, 8), 'px', tools=('PARTICLES',)),
    Setting('particle_amount', "Particle Amount", 'TOOL', SHARED, 'float', 1.0, (0.0, 1.0), 'percent',
            tools=('PARTICLES',)),
    Setting('noise_scatter', "Noise Scatter", 'TOOL', SHARED, 'int', 3, (1, 16), 'px', tools=('NOISE_BLUR',)),
    Setting('noise_grain', "Noise Grain", 'TOOL', SHARED, 'float', 0.5, (0.0, 1.0), 'percent',
            tools=('NOISE_BLUR',)),
    Setting('pull_mode', "Pull Mode", 'TOOL', SHARED, 'enum', 'DRAG', items=PULL_ITEMS, tools=('PULL',)),
    Setting('pull_smooth', "Pull Smooth", 'TOOL', SHARED, 'bool', False, tools=('PULL',)),
    Setting('repair_mode', "Repair Mode", 'TOOL', SHARED, 'enum', 'AUTO', items=REPAIR_ITEMS, tools=('REPAIR',)),
    Setting('repair_texture', "Repair Texture", 'TOOL', SHARED, 'float', 1.0, (0.0, 1.0), 'percent',
            tools=('REPAIR',)),
    Setting('watercolor_wetness', "Watercolor Wetness", 'TOOL', SHARED, 'float', 0.6, (0.0, 1.0), 'percent',
            tools=('WATERCOLOR',)),
    Setting('watercolor_load', "Watercolor Load", 'TOOL', SHARED, 'float', 0.3, (0.0, 1.0), 'percent',
            tools=('WATERCOLOR',)),
    Setting('watercolor_bleed', "Watercolor Bleed", 'TOOL', SHARED, 'float', 0.4, (0.0, 1.0), 'percent',
            tools=('WATERCOLOR',)),
)
BY_KEY = {s.key: s for s in SETTINGS}


def setting(key):
    return BY_KEY.get(key)


@dataclass(frozen=True)
class ToolTraits:
    """What a brush's tool reads (from its ``ToolBase`` attributes), deciding which
    settings it has."""
    tool_id: str
    stroke: bool = True           # a painting tool (StrokeTool)
    uses_values: frozenset = frozenset({'strength', 'alpha'})
    has_falloff: bool = False     # its own falloff property
    paints_color: bool = False
    modifiers: bool = False       # the stroke modifiers vary its stamps (``supports_modifiers``)


def traits_of(tool):
    """:class:`ToolTraits` of a ``ToolBase`` instance."""
    from_stroke = hasattr(tool, 'paint') and hasattr(tool, 'begin_stroke')
    return ToolTraits(tool.tool_id, stroke=from_stroke,
                      uses_values=frozenset(getattr(tool, 'uses_values', ()) or ()),
                      has_falloff=bool(getattr(tool, 'falloff_property', None)),
                      paints_color=bool(getattr(tool, 'paints_color', False)),
                      modifiers=bool(getattr(tool, 'supports_modifiers', False)))


def applies(spec, traits, custom=False):
    """Does the setting ``spec`` belong to a brush of the tool ``traits``? (``custom``: a
    custom brush -- today both have the same settings.)"""
    if spec.tools is not None:
        return traits.tool_id in spec.tools
    if not traits.stroke:
        return False
    rule = spec.rule
    if rule in ('strength', 'alpha', 'modifier'):
        return rule in traits.uses_values
    if rule == 'falloff':
        return traits.has_falloff
    if rule == 'color':
        return traits.paints_color
    if rule == 'modifiers':
        return traits.modifiers
    return True


def keys_for(traits, custom, page=None):
    """Keys of the settings a brush of ``traits`` has (on ``page``), in display order."""
    return [s.key for s in SETTINGS if applies(s, traits, custom) and (page is None or s.page == page)]


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def clean_value(spec, value):
    """``value`` as the setting's type (clamped to its range); None stays None."""
    if value is None:
        return None
    try:
        if spec.type == 'int':
            v = int(round(float(value)))
            return v if spec.range is None else max(int(spec.range[0]), min(int(spec.range[1]), v))
        if spec.type == 'float':
            v = float(value)
            return v if spec.range is None else max(float(spec.range[0]), min(float(spec.range[1]), v))
        if spec.type == 'bool':
            return bool(value)
        if spec.type == 'enum':
            return str(value)
        if spec.type == 'curve':
            return [tuple(p) for p in value] if value else None
        if spec.type == 'text':
            return str(value)
    except (TypeError, ValueError):
        return None
    return value


def same_value(a, b):
    """Equal for the edit window: floats within ``FLOAT_TOLERANCE``, curves point by point."""
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= FLOAT_TOLERANCE
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return False
        return all(same_value(x, y) for x, y in zip(a, b))
    return a == b


def same_entry(a, b):
    """Two ``[value, global]`` entries are equal (flag and value)."""
    if a is None or b is None:
        return a is b
    return bool(a[1]) == bool(b[1]) and same_value(a[0], b[0])


def format_value(spec, value):
    """The value as shown on a slider / readout."""
    if value is None:
        return "-"
    fmt = spec.fmt
    if spec.type == 'bool':
        return "On" if value else "Off"
    if spec.type == 'enum':
        return next((label for item, label in spec.items if item == value), str(value).title())
    if spec.type == 'curve':
        return f"{len(value)} points"
    if spec.type == 'text':
        return "set" if value else "-"
    if fmt == 'percent':
        return f"{float(value) * 100:.0f}%"
    if fmt == 'signed_percent':
        return f"{float(value) * 100:+.0f}%"
    if fmt == 'deg':
        return f"{int(value):+d}°"
    if fmt in ('px', 'ms'):
        return f"{int(value)} {fmt}"
    return f"{int(value)}" if spec.type == 'int' else f"{float(value):.2f}"


# ---------------------------------------------------------------------------
# Icon color adjustment
# ---------------------------------------------------------------------------

def icon_adjustment(icon):
    """``(hue degrees, saturation, value)`` of an icon record (zeros when unset)."""
    out = []
    for key, _label, (lo, hi) in ICON_ADJUSTMENTS:
        try:
            out.append(max(lo, min(hi, float((icon or {}).get(key, 0.0) or 0.0))))
        except (TypeError, ValueError):
            out.append(0.0)
    return tuple(out)


def shift_color(rgb, hue_deg=0.0, saturation=0.0, value=0.0):
    """``rgb`` with its hue turned by ``hue_deg`` degrees and ``saturation`` / ``value``
    (-1 .. 1) added (clamped). Extra channels (alpha) are kept."""
    rgb = tuple(float(c) for c in rgb)
    if not (hue_deg or saturation or value):
        return rgb
    h, s, v = colorsys.rgb_to_hsv(*(max(0.0, min(1.0, c)) for c in rgb[:3]))
    h = (h + float(hue_deg) / 360.0) % 1.0
    s = max(0.0, min(1.0, s + float(saturation)))
    v = max(0.0, min(1.0, v + float(value)))
    return (*colorsys.hsv_to_rgb(h, s, v), *rgb[3:])


# ---------------------------------------------------------------------------
# Pixel icons
# ---------------------------------------------------------------------------

class PixelIcon:
    """An ``ICON_SIZE`` x ``ICON_SIZE`` RGBA icon (bytes, row 0 at the bottom)."""

    def __init__(self, data=None, size=ICON_SIZE):
        self.size = size
        n = size * size * 4
        self.data = bytearray(data) if data is not None and len(data) == n else bytearray(n)

    def index(self, x, y):
        return (y * self.size + x) * 4

    def inside(self, x, y):
        return 0 <= x < self.size and 0 <= y < self.size

    def get(self, x, y):
        if not self.inside(x, y):
            return None
        i = self.index(x, y)
        return tuple(self.data[i:i + 4])

    def set(self, x, y, rgba):
        """Set one pixel (``rgba``: 0..255 ints). True when it changed."""
        if not self.inside(x, y):
            return False
        i = self.index(x, y)
        new = bytes(max(0, min(255, int(c))) for c in rgba)
        if bytes(self.data[i:i + 4]) == new:
            return False
        self.data[i:i + 4] = new
        return True

    def line(self, x0, y0, x1, y1, rgba, width=1):
        """A line of ``width`` px squares (the stroke between two drag points)."""
        changed = False
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        r0 = -(width // 2)
        for k in range(steps + 1):
            x = round(x0 + (x1 - x0) * k / steps)
            y = round(y0 + (y1 - y0) * k / steps)
            for dy in range(r0, r0 + width):
                for dx in range(r0, r0 + width):
                    changed |= self.set(x + dx, y + dy, rgba)
        return changed

    def fill(self, x, y, rgba):
        """Flood fill from ``(x, y)`` (4-neighbours, exact color match)."""
        target = self.get(x, y)
        new = tuple(max(0, min(255, int(c))) for c in rgba)
        if target is None or target == new:
            return False
        stack = [(x, y)]
        while stack:
            px, py = stack.pop()
            if self.get(px, py) != target:
                continue
            self.set(px, py, new)
            stack.extend(((px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)))
        return True

    def clear(self):
        changed = any(self.data)
        self.data = bytearray(len(self.data))
        return changed

    def is_empty(self):
        return not any(self.data[3::4])

    def floats(self, premultiply=True):
        """Flat RGBA floats 0..1 (for a GPU texture); premultiplied alpha by default."""
        out = []
        data = self.data
        for i in range(0, len(data), 4):
            a = data[i + 3] / 255.0
            k = a if premultiply else 1.0
            out.extend((data[i] / 255.0 * k, data[i + 1] / 255.0 * k, data[i + 2] / 255.0 * k, a))
        return out

    def encode(self):
        return base64.b64encode(bytes(self.data)).decode('ascii')

    @classmethod
    def decode(cls, text, size=ICON_SIZE):
        try:
            return cls(base64.b64decode(text.encode('ascii')), size)
        except Exception:
            return cls(None, size)


# ---------------------------------------------------------------------------
# Brush records and the library
# ---------------------------------------------------------------------------

def _entry(raw):
    """A stored ``[value, global]`` (None when broken)."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return [raw[0], bool(raw[1])]
    return None


def _entries(raw):
    out = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            spec = BY_KEY.get(key)
            entry = _entry(value)
            if spec is not None and entry is not None:
                out[key] = [clean_value(spec, entry[0]), entry[1]]
    return out


def copy_entries(entries):
    return {k: [v[0] if not isinstance(v[0], list) else [tuple(p) for p in v[0]], bool(v[1])]
            for k, v in (entries or {}).items()}


@dataclass
class Brush:
    """A custom brush. ``icon``: ``{'kind': 'tool'}`` (the base tool's icon),
    ``{'kind': 'pixels', 'data': <base64>}`` or ``{'kind': 'blender', 'name': <icon file>}``."""
    id: str
    name: str
    tool: str
    icon: Dict = field(default_factory=lambda: {'kind': 'tool'})
    settings: Dict[str, list] = field(default_factory=dict)
    saved: Dict[str, list] = field(default_factory=dict)
    ignore: set = field(default_factory=set)
    revision: int = 0             # bumped on icon edits (texture caches key on it)

    custom = True

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'tool': self.tool, 'icon': dict(self.icon),
                'settings': copy_entries(self.settings), 'saved': copy_entries(self.saved),
                'ignore': sorted(self.ignore)}

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict) or not raw.get('id') or not raw.get('tool'):
            return None
        icon = raw.get('icon') if isinstance(raw.get('icon'), dict) else {'kind': 'tool'}
        return cls(str(raw['id']), clean_name(raw.get('name')) or "Brush", str(raw['tool']), dict(icon),
                   _entries(raw.get('settings')), _entries(raw.get('saved')),
                   {k for k in raw.get('ignore') or () if k in BY_KEY})


@dataclass
class BuiltinRecord:
    """A built-in tool's saved values (empty: the defaults) and its ignored settings."""
    saved: Dict[str, list] = field(default_factory=dict)
    ignore: set = field(default_factory=set)

    def to_dict(self):
        return {'saved': copy_entries(self.saved), 'ignore': sorted(self.ignore)}

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            return cls()
        return cls(_entries(raw.get('saved')), {k for k in raw.get('ignore') or () if k in BY_KEY})


def clean_name(text):
    """A brush name (:func:`model.text.clean_name`, at most ``NAME_LENGTH`` characters)."""
    return text_util.clean_name(text, NAME_LENGTH)


class Library:
    """Every custom brush, the built-in tools' saved values, the active custom brush and
    the shared values it replaced while it is active (``stash``: property -> value)."""

    def __init__(self):
        self.brushes: List[Brush] = []
        self.builtin: Dict[str, BuiltinRecord] = {}
        self.active: Optional[str] = None
        self.stash: Dict[str, object] = {}

    # ---- lookup ----

    def get(self, brush_id):
        return next((b for b in self.brushes if b.id == brush_id), None)

    def active_brush(self):
        return self.get(self.active) if self.active else None

    def builtin_record(self, tool_id):
        record = self.builtin.get(tool_id)
        if record is None:
            record = self.builtin[tool_id] = BuiltinRecord()
        return record

    def new_id(self):
        used = {b.id for b in self.brushes}
        n = 1
        while f"{ID_PREFIX}{n}" in used:
            n += 1
        return f"{ID_PREFIX}{n}"

    def unique_name(self, base):
        base = clean_name(base) or "Brush"
        names = {b.name.lower() for b in self.brushes}
        if base.lower() not in names:
            return base
        n = 2
        while True:
            stem = base[:NAME_LENGTH - len(str(n)) - 1]
            name = f"{stem} {n}"
            if name.lower() not in names:
                return name
            n += 1

    # ---- edits ----

    def add(self, name, tool, settings, icon=None):
        brush = Brush(self.new_id(), self.unique_name(name), tool, dict(icon or {'kind': 'tool'}),
                      copy_entries(settings), copy_entries(settings))
        self.brushes.append(brush)
        return brush

    def remove(self, brush_id):
        brush = self.get(brush_id)
        if brush is not None:
            self.brushes.remove(brush)
            if self.active == brush_id:
                self.active = None
                self.stash = {}
        return brush

    def move(self, brush_id, step):
        brush = self.get(brush_id)
        if brush is None:
            return False
        i = self.brushes.index(brush)
        j = max(0, min(len(self.brushes) - 1, i + step))
        if i == j:
            return False
        self.brushes.insert(j, self.brushes.pop(i))
        return True


def encode(library):
    return json.dumps({
        'version': VERSION,
        'brushes': [b.to_dict() for b in library.brushes],
        'builtin': {k: r.to_dict() for k, r in library.builtin.items() if r.saved or r.ignore},
        'active': library.active,
        'stash': library.stash,
    }, indent=1)


def decode(text):
    library = Library()
    try:
        raw = json.loads(text) if text else {}
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    for item in raw.get('brushes') or ():
        brush = Brush.from_dict(item)
        if brush is not None and library.get(brush.id) is None:
            library.brushes.append(brush)
    for tool_id, record in (raw.get('builtin') or {}).items():
        library.builtin[str(tool_id)] = BuiltinRecord.from_dict(record)
    active = raw.get('active')
    library.active = active if library.get(active) is not None else None
    stash = raw.get('stash')
    library.stash = dict(stash) if isinstance(stash, dict) and library.active else {}
    return library
