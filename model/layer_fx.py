"""FX layers: what each filter is and which settings it has (pure data, no numpy).

An FX layer holds no pixels. It filters what lies below it *in its scope* (the layers
under it in the same group, or the whole stack at the top level) and mixes the result in
with its blend mode, opacity and mask (``paint/layer_composite.py``; the filters
themselves: ``paint/layer_fx.py``).

Every FX has an id, a label, a category (:data:`CATEGORIES`: Color, Tone, Pixel Art, Detail,
Edges -- the UI gives each its icon and color) and its parameters (:class:`Param`). A layer
stores its values as a plain dict (``Layer.params``); :func:`normalize` fills in the
defaults and clamps them, so any stored dict (older, edited, broken) works.
"""

from dataclasses import dataclass, field
from typing import Tuple

from . import color_palette


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    kind: str                    # 'FLOAT' / 'INT' / 'BOOL' / 'ENUM' / 'COLOR' / 'PALETTE' / 'CURVE'
    default: object = 0.0
    lo: float = 0.0
    hi: float = 1.0
    items: Tuple = ()            # ENUM: ((id, label), ...)
    fmt: str = ''                # how the UI shows the value: '' plain, 'PERCENT', 'SIGNED', 'DEGREES', 'PX'


@dataclass(frozen=True)
class FX:
    id: str
    label: str
    category: str                # a CATEGORIES id
    description: str
    params: Tuple[Param, ...] = field(default_factory=tuple)

    def param(self, key):
        return next((p for p in self.params if p.key == key), None)


_BLACK, _WHITE = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
LINEAR_CURVE = ((0.0, 0.0), (1.0, 1.0))
MAX_CURVE_POINTS = 32
CHANNELS = (('RGB', "RGB"), ('R', "Red"), ('G', "Green"), ('B', "Blue"), ('A', "Alpha"))

CATALOG = (
    FX('HSL', "Hue / Saturation", 'COLOR', "Shifts the hue, saturation and lightness (Colorize: one hue)", (
        Param('hue', "Hue", 'FLOAT', 0.0, -180.0, 180.0, fmt='DEGREES'),
        Param('saturation', "Saturation", 'FLOAT', 0.0, -1.0, 1.0, fmt='SIGNED'),
        Param('lightness', "Lightness", 'FLOAT', 0.0, -1.0, 1.0, fmt='SIGNED'),
        Param('colorize', "Colorize", 'BOOL', False),
    )),
    FX('BRIGHT_CONTRAST', "Brightness / Contrast", 'TONE', "Makes the colors brighter / darker, more / less "
                                                             "contrasted", (
        Param('brightness', "Brightness", 'FLOAT', 0.0, -1.0, 1.0, fmt='SIGNED'),
        Param('contrast', "Contrast", 'FLOAT', 0.0, -1.0, 1.0, fmt='SIGNED'),
    )),
    FX('LEVELS', "Levels", 'TONE', "Maps an input range of values to an output range (with gamma)", (
        Param('in_black', "In Black", 'FLOAT', 0.0, 0.0, 1.0, fmt='PERCENT'),
        Param('in_white', "In White", 'FLOAT', 1.0, 0.0, 1.0, fmt='PERCENT'),
        Param('gamma', "Gamma", 'FLOAT', 1.0, 0.1, 4.0),
        Param('out_black', "Out Black", 'FLOAT', 0.0, 0.0, 1.0, fmt='PERCENT'),
        Param('out_white', "Out White", 'FLOAT', 1.0, 0.0, 1.0, fmt='PERCENT'),
    )),
    FX('CURVES', "Gradation Curves", 'TONE', "Remaps the values with a curve (edit it in the curve window)", (
        Param('curve', "Curve", 'CURVE', LINEAR_CURVE),
        Param('channel', "Channel", 'ENUM', 'RGB', items=CHANNELS),
    )),
    FX('POSTERIZE', "Posterize", 'PIXEL', "Fewer values per channel (optionally ordered dithering)", (
        Param('levels', "Levels", 'INT', 4, 2, 32),
        Param('dither', "Dither", 'FLOAT', 0.0, 0.0, 1.0, fmt='PERCENT'),
    )),
    FX('QUANTIZE', "Quantize to Palette", 'PIXEL', "Every pixel takes the nearest color of a palette "
                                                    "(optionally ordered dithering)", (
        Param('palette', "Palette", 'PALETTE', ()),
        Param('dither', "Dither", 'FLOAT', 0.0, 0.0, 1.0, fmt='PERCENT'),
    )),
    FX('INVERT', "Invert", 'COLOR', "Inverts the colors", ()),
    FX('THRESHOLD', "Threshold", 'TONE', "Two colors: dark below the level, light above it", (
        Param('level', "Level", 'FLOAT', 0.5, 0.0, 1.0, fmt='PERCENT'),
        Param('dark', "Dark", 'COLOR', _BLACK),
        Param('light', "Light", 'COLOR', _WHITE),
    )),
    FX('GRADIENT_MAP', "Gradient Map", 'COLOR', "The brightness picks a color between two colors", (
        Param('dark', "Dark", 'COLOR', _BLACK),
        Param('light', "Light", 'COLOR', _WHITE),
    )),
    FX('COLOR_OVERLAY', "Color Overlay", 'COLOR', "One color over everything (the shapes stay)", (
        Param('color', "Color", 'COLOR', (1.0, 0.25, 0.25)),
    )),
    FX('BLUR', "Blur", 'DETAIL', "Softens (a box blur)", (
        Param('radius', "Radius", 'INT', 1, 1, 8, fmt='PX'),
    )),
    FX('SHARPEN', "Sharpen", 'DETAIL', "Crisper edges", (
        Param('amount', "Amount", 'FLOAT', 0.5, 0.0, 2.0, fmt='PERCENT'),
    )),
    FX('PIXELATE', "Pixelate", 'PIXEL', "Big blocks of averaged color", (
        Param('size', "Block", 'INT', 4, 2, 32, fmt='PX'),
    )),
    FX('OUTLINE', "Outline", 'EDGES', "A pixel outline along the shapes' edges", (
        Param('width', "Width", 'INT', 1, 1, 4, fmt='PX'),
        Param('color', "Color", 'COLOR', _BLACK),
        Param('side', "Side", 'ENUM', 'OUTSIDE', items=(('OUTSIDE', "Outside"), ('INSIDE', "Inside"))),
        Param('corners', "Corners", 'BOOL', False),
    )),
    FX('SHADOW', "Drop Shadow", 'EDGES', "A shadow of the shapes, offset below them", (
        Param('offset_x', "Offset X", 'INT', 1, -16, 16, fmt='PX'),
        Param('offset_y', "Offset Y", 'INT', 1, -16, 16, fmt='PX'),
        Param('opacity', "Opacity", 'FLOAT', 0.5, 0.0, 1.0, fmt='PERCENT'),
        Param('color', "Color", 'COLOR', _BLACK),
    )),
    FX('NOISE', "Noise", 'DETAIL', "Grain: the same for every pixel each time (seeded)", (
        Param('amount', "Amount", 'FLOAT', 0.1, 0.0, 1.0, fmt='PERCENT'),
        Param('mono', "Mono", 'BOOL', True),
        Param('seed', "Seed", 'INT', 0, 0, 999),
    )),
)

CATEGORIES = (('COLOR', "Color"), ('TONE', "Tone"), ('PIXEL', "Pixel Art"), ('DETAIL', "Detail"),
              ('EDGES', "Edges"))
_ORDER = ['HSL', 'COLOR_OVERLAY', 'GRADIENT_MAP', 'INVERT', 'BRIGHT_CONTRAST', 'LEVELS', 'CURVES', 'THRESHOLD', 'POSTERIZE', 'QUANTIZE', 'PIXELATE', 'BLUR', 'SHARPEN', 'NOISE', 'OUTLINE', 'SHADOW']
CATALOG = tuple(sorted(CATALOG, key=lambda fx: _ORDER.index(fx.id)))   # by category
_BY_ID = {fx.id: fx for fx in CATALOG}
_CATEGORY_LABELS = dict(CATEGORIES)


def category(fx_id):
    """The category id of ``fx_id`` ('' for an unknown filter)."""
    fx = _BY_ID.get(fx_id)
    return fx.category if fx is not None else ''


def category_label(cat):
    return _CATEGORY_LABELS.get(cat, "FX")
MAX_PALETTE = 256


def ids(category=None):
    return [fx.id for fx in CATALOG if category is None or fx.category == category]


def get(fx_id):
    """The :class:`FX` ``fx_id``, or None."""
    return _BY_ID.get(fx_id)


def label(fx_id):
    fx = _BY_ID.get(fx_id)
    return fx.label if fx is not None else "FX"


def _color(value, default):
    try:
        rgb = tuple(max(0.0, min(1.0, float(c))) for c in list(value)[:3])
    except (TypeError, ValueError):
        return tuple(default)
    return rgb if len(rgb) == 3 else tuple(default)


def _palette(value):
    out = []
    for c in (value or ())[:MAX_PALETTE] if isinstance(value, (list, tuple)) else ():
        rgb = color_palette._rgb(c)
        if rgb is not None:
            out.append(rgb)
    return tuple(out)


def _curve(value):
    """Curve anchors ``((x, y), ...)``: clamped to 0..1, sorted by x, at least two (else the
    straight line)."""
    out = []
    for p in list(value or ())[:MAX_CURVE_POINTS] if isinstance(value, (list, tuple)) else ():
        try:
            out.append((max(0.0, min(1.0, float(p[0]))), max(0.0, min(1.0, float(p[1])))))
        except (TypeError, ValueError, IndexError):
            continue
    out.sort(key=lambda p: p[0])
    return tuple(out) if len(out) >= 2 else LINEAR_CURVE


def clean_value(param, value):
    """``value`` as a valid value of ``param`` (its default when it cannot be read)."""
    kind = param.kind
    try:
        if kind == 'FLOAT':
            return max(param.lo, min(param.hi, float(value)))
        if kind == 'INT':
            return int(max(param.lo, min(param.hi, round(float(value)))))
        if kind == 'BOOL':
            return bool(value)
        if kind == 'ENUM':
            return value if value in [i for i, _l in param.items] else param.default
        if kind == 'COLOR':
            return _color(value, param.default)
        if kind == 'PALETTE':
            return _palette(value)
        if kind == 'CURVE':
            return _curve(value)
    except (TypeError, ValueError):
        pass
    return param.default


def defaults(fx_id):
    fx = _BY_ID.get(fx_id)
    return {p.key: p.default for p in fx.params} if fx is not None else {}


def normalize(fx_id, params):
    """Every parameter of ``fx_id``: the stored value (clamped) or its default."""
    fx = _BY_ID.get(fx_id)
    if fx is None:
        return {}
    params = params if isinstance(params, dict) else {}
    return {p.key: clean_value(p, params[p.key]) if p.key in params else p.default for p in fx.params}


def storable(params):
    """``params`` as JSON-friendly values (tuples -> lists)."""
    def plain(v):
        if isinstance(v, tuple):
            return [plain(x) for x in v]
        return v
    return {k: plain(v) for k, v in (params or {}).items()}


def summary(fx_id, params):
    """A short text of the main settings (the layer row's second line)."""
    fx = _BY_ID.get(fx_id)
    if fx is None:
        return "FX"
    p = normalize(fx_id, params)
    if fx_id == 'HSL':
        return "Colorize" if p['colorize'] else f"H {p['hue']:+.0f}  S {p['saturation']:+.2f}"
    if fx_id == 'POSTERIZE':
        return f"{p['levels']} levels"
    if fx_id == 'QUANTIZE':
        n = len(p['palette'])
        return f"{n} colors" if n else "no palette"
    if fx_id == 'CURVES':
        return f"{dict(CHANNELS)[p['channel']]} curve, {len(p['curve'])} points"
    if fx_id in ('BLUR',):
        return f"{p['radius']} px"
    if fx_id == 'PIXELATE':
        return f"{p['size']} px"
    if fx_id == 'OUTLINE':
        return f"{p['width']} px {p['side'].lower()}"
    return fx.label
