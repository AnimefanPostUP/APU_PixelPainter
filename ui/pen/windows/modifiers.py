"""The Modifiers window and the Gradient window (``model/modifiers.py``), opened from the
buttons above the pen menu's top-right corner (for now).

**Modifiers** -- what changes from stamp to stamp, shared by every brush and scaled by the
active tool's Modifier value M (the amount; the general spacing is not scaled). On the
left an icon per modifier (a green dot while it is on); a tap shows its settings on the
right (state ``pen_modifiers_page``):

* *Spacing*: the active tool's mode (Distance / Time), its value and Constant;
* *Pattern*: on / off, its curve (``curve_pattern``), its length in px, and what it scales:
  Strength, Alpha, Modifier;
* *Jitter*: the stamps' place -- the radius and its distribution (``curve_jitter``);
* *Color*: Hue / Saturation / Brightness ranges and how big the shifts are (``curve_color``);
* *Bi-Color*: on / off, the length, Once / Repeat / Ping-Pong; the colors come from the
  gradient (the Gradient window).

**Gradient** -- Bi-Color's gradient from the primary to the secondary color as a bar,
shaped by its distribution curve (``curve_gradient``: x = along it, y = the mix).
"""

import math

from ...kit import Column, Grid, Row, Spacer, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from ..icons.menu import captioned, paint_curve
from ..icons.settings import icon_pressure
from ..metrics import TINT_JITTER, TINT_SPACING
from ..style import PenButton
from ..widgets.knob import Knob
from ..widgets.spacing import paint_constant, paint_increment, paint_jitter, paint_stopwatch
from .parts import TITLE_INDENT, WindowGroup, _Shown
from ....model import modifiers as modifier_model

CELL = 38.0
GAP = 4.0
WIDTH = 7 * CELL + 6 * GAP       # a group's content width: seven cells
TINT_MODIFIERS = (0.55, 0.80, 0.95)
TINT_GRADIENT = (0.95, 0.75, 0.40)
TINT_COLOR_MODS = (0.95, 0.62, 0.30)     # the color modifiers: orange
TINT_RANDOM = (0.45, 0.85, 0.55)         # Random: green
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)


# ---- icons --------------------------------------------------------------------------------

def paint_modifiers(dc, x, y, size, alpha):
    """The Modifiers window: stamps along a path, getting lighter."""
    s = min(size * 0.3, dc.theme.px(9.0))
    for k in range(4):
        px = x - s + k * s * 0.66
        py = y + math.sin(k * 1.3) * s * 0.45
        draw.circle(px, py, s * 0.32, with_alpha(dc.theme.text, (0.95 - k * 0.2) * alpha), segments=12)


def paint_gradient_icon(dc, x, y, size, alpha):
    """The Gradient window: a bar with three point markers."""
    s = min(size * 0.3, dc.theme.px(9.0))
    ink = with_alpha(dc.theme.text, 0.92 * alpha)
    draw.rect_outline(_rect(x - s * 1.1, y - s * 0.35, x + s * 1.1, y + s * 0.35), ink, width=max(1.0, s * 0.14))
    for fx in (-1.1, 0.0, 1.1):
        draw.triangle((x + fx * s, y - s * 0.45), (x + fx * s - s * 0.3, y - s), (x + fx * s + s * 0.3, y - s), ink)


def _rect(x0, y0, x1, y1):
    from ...kit.geometry import Rect
    return Rect(x0, y0, x1, y1)


def paint_toggle(label):
    """An on / off button's caption."""
    def paint(dc, x, y, size, alpha):
        draw.text_centered(label, x, y, dc.theme.px(8.5), with_alpha(dc.theme.text, 0.95 * alpha), dc.theme.font_id)
    return paint


# ---- the gradient bar -----------------------------------------------------------------------

class GradientBar(Widget):
    """Bi-Color's gradient as a bar, shaped by its distribution curve (a preview)."""

    def __init__(self, sample, width=WIDTH, height=22.0, **kwargs):
        super().__init__(**kwargs)
        self.sample = sample
        self.size = (width, height)

    def measure(self, theme):
        return theme.px(self.size[0]), theme.px(self.size[1])

    def draw_self(self, dc):
        r = self.rect
        n = 48
        for i in range(n):
            c = self.sample((i + 0.5) / n)
            draw.rect(_rect(r.x0 + r.width * i / n, r.y0, r.x0 + r.width * (i + 1) / n + 0.5, r.y1),
                      (c[0], c[1], c[2], dc.alpha))
        draw.rect_outline(r, with_alpha(dc.theme.border, dc.alpha), width=1.0)


# ---- builders -------------------------------------------------------------------------------

def _button(key, painter, on_click, tint, **kwargs):
    return PenButton("", painter=painter, icon_only=True, size=(CELL, CELL), key=key, tint=tint,
                     on_click=on_click, **kwargs)


def _knob(a, label, tag, name, lo, hi, fmt, tint, integer=True, key=None, **kwargs):
    def set_value(v):
        a.wm_set(name, int(round(v)) if integer else round(float(v), 3))
    return Knob(label, tag=tag, value=lambda: a.wm_get(name, lo), on_value=set_value, value_range=(lo, hi),
                integer=integer, fmt=fmt, size=CELL, tint=tint, fill_color=(*tint, 1.0),
                key=key or 'MOD_' + name.upper().removeprefix('MOD_'), **kwargs)


def _toggle(a, key, name, painter, tint, default=False):
    on = lambda: bool(a.wm_get(name, default))
    return _button(key, painter, lambda: a.wm_set(name, not on()), tint, selected=on)


# The modifiers by group: (group label, tint, ((page id, label), ...)).
GROUPS = (
    ("Stroke", TINT_SPACING, (('SPACING', "Spacing"), ('PATTERN', "Pattern"), ('FADE', "Fade"),
                              ('SPEED', "Speed"), ('PRESSURE', "Pressure"))),
    ("Shape", TINT_JITTER, (('JITTER', "Jitter"), ('SIZE', "Size"), ('DITHER', "Dither"))),
    ("Color", TINT_COLOR_MODS, (('COLOR', "Color"), ('EDGE', "Edge"), ('STEP', "Step"), ('PALETTE', "Palette"))),
    ("Random", TINT_RANDOM, (('RANDOM', "Random"),)),
)
PAGES = tuple(page for _label, _tint, pages in GROUPS for page in pages)
PAGE_IDS = tuple(p for p, _l in PAGES)
DEFAULT_PAGE = 'SPACING'
PAGE_WIDTH = 4 * CELL + 3 * GAP + 10.0    # the settings on the right (as wide for every page)
ON_DOT = (0.45, 0.90, 0.50)               # a modifier that is on: a dot on its icon


class ShownColumn(_Shown, Column):
    pass


# ---- icons of the modifiers ------------------------------------------------------------------

def _ink(dc, alpha):
    return with_alpha(dc.theme.text, 0.92 * alpha)


def _s(dc, size):
    return min(size * 0.3, dc.theme.px(9.0))


def paint_pattern(dc, x, y, size, alpha):
    """Pattern: dashes of falling height along a line."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    for k, h in enumerate((1.0, 0.45, 1.0, 0.45)):
        px = x - s + k * s * 0.66
        draw.rect(_rect(px - s * 0.16, y - s * 0.6, px + s * 0.16, y - s * 0.6 + s * 1.2 * h), ink)


def paint_fade(dc, x, y, size, alpha):
    """Fade: a stroke thin -> thick -> thin."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    draw.triangle((x - s * 1.1, y), (x, y + s * 0.6), (x, y - s * 0.6), ink)
    draw.triangle((x + s * 1.1, y), (x, y + s * 0.6), (x, y - s * 0.6), with_alpha(ink, 0.55 * ink[3]))


def paint_speed(dc, x, y, size, alpha):
    """By Speed: a dot with speed lines behind it."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    draw.circle(x + s * 0.5, y, s * 0.45, ink, segments=16)
    for k, dy in enumerate((-0.45, 0.0, 0.45)):
        draw.polyline([(x - s * 1.1 + k * s * 0.15, y + dy * s), (x - s * 0.1, y + dy * s)], ink,
                      max(1.0, dc.theme.px(1.2)))


def paint_size(dc, x, y, size, alpha):
    """Size: a small and a large dot."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    draw.circle(x - s * 0.6, y - s * 0.3, s * 0.3, ink, segments=12)
    draw.circle(x + s * 0.35, y + s * 0.15, s * 0.65, ink, segments=20)


def paint_dither(dc, x, y, size, alpha):
    """Dither: a checker of pixels."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    cell = s * 0.5
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                x0, y0 = x - s + i * cell, y - s + j * cell
                draw.rect(_rect(x0, y0, x0 + cell, y0 + cell), ink)


def paint_color_jitter(dc, x, y, size, alpha):
    """Color jitter: three dots of shifted hues."""
    import colorsys
    s = _s(dc, size)
    for k, (dx, dy) in enumerate(((-0.55, -0.35), (0.55, -0.35), (0.0, 0.5))):
        r, g, b = colorsys.hsv_to_rgb(k / 3.0, 0.75, 0.95)
        draw.circle(x + dx * s, y + dy * s, s * 0.42, (r, g, b, alpha), segments=16)


def paint_edge(colors):
    """Edge Color: a stamp in the primary color, its rim in the secondary."""
    def paint(dc, x, y, size, alpha):
        s = _s(dc, size)
        primary, secondary = colors()
        draw.circle(x, y, s, (*secondary[:3], alpha), segments=24)
        draw.circle(x, y, s * 0.55, (*primary[:3], alpha), segments=20)
    return paint


def paint_step(dc, x, y, size, alpha):
    """Step: stairs."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    pts = [(x - s, y - s * 0.8)]
    for k in range(3):
        pts += [(x - s + k * s * 0.66, y - s * 0.8 + (k + 1) * s * 0.53),
                (x - s + (k + 1) * s * 0.66, y - s * 0.8 + (k + 1) * s * 0.53)]
    draw.polyline(pts, ink, max(1.0, dc.theme.px(1.5)))


def paint_palette_cycle(dc, x, y, size, alpha):
    """Palette: four color cells in a row."""
    s = _s(dc, size)
    for k, rgb in enumerate(((0.9, 0.3, 0.3), (0.95, 0.8, 0.3), (0.35, 0.8, 0.45), (0.35, 0.55, 0.95))):
        x0 = x - s + k * s * 0.5
        draw.rect(_rect(x0, y - s * 0.45, x0 + s * 0.46, y + s * 0.45), (*rgb, alpha))


def paint_random(dc, x, y, size, alpha):
    """Random: a die."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    draw.rect_outline(_rect(x - s * 0.8, y - s * 0.8, x + s * 0.8, y + s * 0.8), ink, width=max(1.0, s * 0.15))
    for dx, dy in ((-0.4, 0.4), (0.0, 0.0), (0.4, -0.4)):
        draw.circle(x + dx * s, y + dy * s, s * 0.14, ink, segments=10)


def with_on_dot(painter, on):
    """``painter`` and, while ``on()``, a small green dot in its top-right corner."""
    def paint(dc, x, y, size, alpha):
        painter(dc, x, y, size, alpha)
        if _resolve(on, False):
            r = dc.theme.px(3.0)
            draw.circle(x + size * 0.36, y + size * 0.36, r, (*ON_DOT, alpha), segments=12)
    return paint


class GroupLabel(TextBlock):
    """A group's name over its icons, in the group's color."""

    def __init__(self, text, tint):
        super().__init__([text], size=8.0, width=2 * CELL + GAP, color=(*tint, 0.95))


def build_modifiers_window(bar):
    """The Modifiers window's content (a Group): the modifiers' icons on the left, two
    columns, by group (Stroke, Shape, Color, Random; each in its color) -- a tap shows that
    one's settings on the right."""
    a = bar.actions
    px = lambda v: f"{int(round(v))} px"
    percent = lambda v: f"{v * 100:.0f}%"
    wm_on = lambda name: (lambda: bool(a.wm_get(name, False)))

    def page():
        value = a.get_state('pen_modifiers_page')
        return value if value in PAGE_IDS else DEFAULT_PAGE

    def show(page_id):
        a.set_state('pen_modifiers_page', page_id)
        bar._relayout()          # the right side changes size

    def targets(prefix, names, tint, enabled, default):
        labels = {'size': "Size", 'strength': "S", 'alpha': "A", 'modifier': "M"}
        out = []
        for t in names:
            button = _toggle(a, f'MOD_{prefix.upper()}_{t.upper()}', f'mod_{prefix}_{t}', paint_toggle(labels[t]),
                             tint, default=(t == default))
            button.enabled_binding = enabled
            out.append(button)
        return out

    def cycle(key, name, ids, labels, default, tint, enabled=True):
        return _button(key, lambda dc, x, y, size, alpha: paint_toggle(labels[a.wm_choice(name, ids, default)])(
            dc, x, y, size, alpha), lambda: a.next_wm_choice(name, ids, default), tint,
            options=lambda: (len(ids), ids.index(a.wm_choice(name, ids, default))), enabled=enabled)

    S, J, C, R = TINT_SPACING, TINT_JITTER, TINT_COLOR_MODS, TINT_RANDOM
    m = modifier_model

    # ---- Stroke -----------------------------------------------------------------------------
    def paint_mode(dc, x, y, size, alpha):
        time_mode = a.spacing() == 'TIME'
        captioned(paint_stopwatch if time_mode else paint_increment, "Time" if time_mode else "Distance")(
            dc, x, y, size, alpha)

    spacing_rows = [Row([
        _button('MOD_SPACING_MODE', paint_mode, a.toggle_spacing, S,
                options=lambda: (2, 1 if a.spacing() == 'TIME' else 0), enabled=a.spacing_uses_value),
        Knob("Spacing", tag="Space", value=a.spacing_value, on_value=a.set_spacing_value, value_range=a.spacing_range,
             integer=True, fmt=lambda v: a.spacing_text(v), size=CELL, tint=S, fill_color=(*S, 1.0),
             enabled=a.spacing_uses_value, key='MOD_SPACING_VALUE'),
        _button('MOD_SPACING_CONSTANT', captioned(paint_constant, "Const"), a.toggle_spacing_constant, S,
                selected=a.spacing_constant, enabled=a.spacing_uses_value),
    ], gap=GAP)]

    pattern_on = wm_on('mod_pattern')
    pattern_rows = [
        Row([_toggle(a, 'MOD_PATTERN', 'mod_pattern', paint_toggle("On"), S),
             _button('MOD_PATTERN_CURVE', captioned(paint_curve, "Curve"), lambda: bar.toggle_window('curve_pattern'),
                     S, selected=lambda: a.panel_open('curve_pattern')),
             _knob(a, "Pattern Length", "Length", 'mod_pattern_length', *m.PATTERN_LENGTH, px, S, enabled=pattern_on)],
            gap=GAP),
        Row(targets('pattern', m.PATTERN_TARGETS, S, pattern_on, 'strength'), gap=GAP),
    ]

    fade_on = wm_on('mod_fade')
    fade_rows = [
        Row([_toggle(a, 'MOD_FADE', 'mod_fade', paint_toggle("On"), S),
             _knob(a, "Fade In", "In", 'mod_fade_in', *m.FADE_LENGTH, px, S, enabled=fade_on),
             _knob(a, "Fade Out After", "After", 'mod_fade_out_after', *m.FADE_LENGTH, px, S, enabled=fade_on),
             _knob(a, "Fade Out", "Out", 'mod_fade_out', *m.FADE_LENGTH, px, S, enabled=fade_on)], gap=GAP),
        Row(targets('fade', m.FADE_TARGETS, S, fade_on, 'strength'), gap=GAP),
    ]

    speed_on = wm_on('mod_speed')
    speed_rows = [
        Row([_toggle(a, 'MOD_SPEED', 'mod_speed', paint_toggle("On"), S),
             _knob(a, "Full Effect at (px / s)", "Fast", 'mod_speed_max', *m.SPEED_RANGE, lambda v: f"{int(v)}", S,
                   enabled=speed_on),
             _toggle(a, 'MOD_SPEED_INVERT', 'mod_speed_invert', paint_toggle("Invert"), S)], gap=GAP),
        Row(targets('speed', m.SPEED_TARGETS, S, speed_on, 'size'), gap=GAP),
    ]

    pressure_labels = {'size': "Size", 'strength': "S", 'alpha': "A", 'modifier': "M"}
    pressure_rows = [
        Row([_toggle(a, f'MOD_PRESSURE_{c.upper()}', f'pen_pressure_{c}', paint_toggle(label), S)
             for c, label in pressure_labels.items()], gap=GAP),
        Row([_knob(a, "Minimum Pressure", "Min", 'pen_pressure_min', 0.0, 1.0, percent, S, integer=False,
                   key='MOD_PRESSURE_MIN')], gap=GAP),
    ]

    # ---- Shape ------------------------------------------------------------------------------
    jitter_rows = [Row([
        Knob("Jitter Radius", tag="Radius", value=a.jitter, on_value=lambda v: a.set_jitter(int(round(v))),
             value_range=a.jitter_range, integer=True, fmt=lambda v: a.jitter_text(v), size=CELL, tint=J,
             fill_color=(*J, 1.0), enabled=a.spacing_uses_value, key='MOD_JITTER_RADIUS'),
        _button('MOD_JITTER_CURVE', captioned(paint_jitter, "Spread"), lambda: bar.toggle_window('curve_jitter'), J,
                selected=lambda: a.panel_open('curve_jitter')),
        _knob(a, "Scatter (stamps per step)", "Scatter", 'mod_scatter', 1, 8, lambda v: f"x{int(round(v))}", J,
              enabled=lambda: (a.jitter() or 0) > 0),
    ], gap=GAP)]

    size_rows = [Row([_knob(a, "Size Jitter", "Size", 'mod_size_jitter', 0.0, 1.0, percent, J, integer=False)],
                     gap=GAP)]

    dither_on = wm_on('mod_dither')
    dither_labels = {p: label for p, label, _d in m.DITHER_PATTERNS}
    dither_rows = [
        Row([_toggle(a, 'MOD_DITHER', 'mod_dither', paint_toggle("On"), J),
             cycle('MOD_DITHER_PATTERN', 'mod_dither_pattern', m.DITHER_PATTERN_IDS, dither_labels, 'CHECKER', J,
                   enabled=dither_on),
             _knob(a, "Dither Level (Bayer)", "Level", 'mod_dither_level', 0.0, 1.0, percent, J, integer=False,
                   enabled=lambda: dither_on() and a.wm_get('mod_dither_pattern', 'CHECKER') == 'BAYER'),
             _toggle(a, 'MOD_DITHER_INVERT', 'mod_dither_invert', paint_toggle("Invert"), J)], gap=GAP),
    ]

    # ---- Color ------------------------------------------------------------------------------
    color_rows = [
        Row([_knob(a, "Hue Jitter", "Hue", 'mod_hue', 0.0, m.HUE_RANGE, lambda v: f"{int(round(v))}°", C,
                   integer=False),
             _knob(a, "Saturation Jitter", "Sat", 'mod_saturation', 0.0, 1.0, percent, C, integer=False),
             _knob(a, "Brightness Jitter", "Bright", 'mod_value', 0.0, 1.0, percent, C, integer=False),
             _button('MOD_COLOR_CURVE', captioned(paint_curve, "Shifts"), lambda: bar.toggle_window('curve_color'), C,
                     selected=lambda: a.panel_open('curve_color'))], gap=GAP),
    ]

    gradient_button = lambda key: _button(key, captioned(paint_gradient_icon, "Gradient"),
                                          lambda: bar.toggle_window('gradient'), TINT_GRADIENT,
                                          selected=lambda: a.panel_open('gradient'))
    edge_rows = [Row([_toggle(a, 'MOD_EDGE', 'mod_edge', paint_toggle("On"), C), gradient_button('MOD_EDGE_GRADIENT')],
                     gap=GAP)]

    step_on = wm_on('mod_step')

    def paint_step_color(dc, x, y, size, alpha):
        rgb = a.step_rgb()
        r = min(size * 0.32, dc.theme.px(10.0))
        draw.circle(x, y + size * 0.08, r, (*rgb[:3], alpha), rim=dc.theme.edge_for(rgb, alpha), segments=20)
        draw.text_centered("Reset", x, y - size * 0.36, dc.theme.px(7.5), with_alpha(dc.theme.text, 0.9 * alpha),
                           dc.theme.font_id)

    step_rows = [
        Row([_toggle(a, 'MOD_STEP', 'mod_step', paint_toggle("On"), C),
             _knob(a, "Step Size 1 / x", "1/x", 'mod_step_count', *m.STEP_COUNT, lambda v: f"1/{int(round(v))}", C,
                   enabled=step_on),
             _toggle(a, 'MOD_STEP_PINGPONG', 'mod_step_pingpong', paint_toggle("Ping-Pong"), C),
             _toggle(a, 'MOD_STEP_FLIP', 'mod_step_flip', paint_toggle("Flip"), C)], gap=GAP),
        Row([_button('MOD_STEP_RESET', paint_step_color, a.step_reset, C, enabled=step_on),
             gradient_button('MOD_STEP_GRADIENT')], gap=GAP),
        TextBlock(lambda: [a.step_text()], size=8.5, width=PAGE_WIDTH),
    ]

    palette_on = wm_on('mod_palette')
    palette_labels = {p: label for p, label, _d in m.PALETTE_MODES}
    palette_rows = [Row([
        _toggle(a, 'MOD_PALETTE', 'mod_palette', paint_toggle("On"), C),
        cycle('MOD_PALETTE_MODE', 'mod_palette_mode', m.PALETTE_MODE_IDS, palette_labels, 'ALONG', C,
              enabled=palette_on),
        _knob(a, "Palette Length (px per color)", "Length", 'mod_palette_length', *m.PALETTE_LENGTH, px, C,
              enabled=lambda: palette_on() and a.wm_get('mod_palette_mode', 'ALONG') == 'ALONG'),
    ], gap=GAP)]

    # ---- Random (per stroke) -------------------------------------------------------------------
    random_on = wm_on('mod_random')
    random_rows = [
        Row([_toggle(a, 'MOD_RANDOM', 'mod_random', paint_toggle("On"), R)], gap=GAP),
        Row([_knob(a, "Random Hue", "Hue", 'mod_random_hue', 0.0, m.HUE_RANGE, lambda v: f"{int(round(v))}°", R,
                   integer=False, enabled=random_on),
             _knob(a, "Random Saturation", "Sat", 'mod_random_saturation', 0.0, 1.0, percent, R, integer=False,
                   enabled=random_on),
             _knob(a, "Random Brightness", "Bright", 'mod_random_value', 0.0, 1.0, percent, R, integer=False,
                   enabled=random_on)], gap=GAP),
        Row([_knob(a, "Random Size", "Size", 'mod_random_size', 0.0, 1.0, percent, R, integer=False,
                   enabled=random_on),
             _knob(a, "Random Strength", "Str", 'mod_random_strength', 0.0, 1.0, percent, R, integer=False,
                   enabled=random_on),
             _knob(a, "Random Alpha", "Alpha", 'mod_random_alpha', 0.0, 1.0, percent, R, integer=False,
                   enabled=random_on)], gap=GAP),
    ]

    positive = lambda name: (lambda: float(a.wm_get(name, 0.0) or 0.0) > 0.0)
    specs = {   # page: (icon, on, title, rows, scaled by M)
        'SPACING': (paint_increment, None, "Spacing", spacing_rows, False),
        'PATTERN': (paint_pattern, pattern_on, "Pattern", pattern_rows, True),
        'FADE': (paint_fade, fade_on, "Fade In / Out", fade_rows, True),
        'SPEED': (paint_speed, speed_on, "By Speed", speed_rows, True),
        'PRESSURE': (icon_pressure, a.pressure_on, "Pen Pressure", pressure_rows, False),
        'JITTER': (paint_jitter, lambda: (a.jitter() or 0) > 0, "Jitter", jitter_rows, True),
        'SIZE': (paint_size, positive('mod_size_jitter'), "Size Jitter", size_rows, True),
        'DITHER': (paint_dither, dither_on, "Dither", dither_rows, True),
        'COLOR': (paint_color_jitter, lambda: any(positive(n)() for n in ('mod_hue', 'mod_saturation', 'mod_value')),
                  "Color Jitter", color_rows, True),
        'EDGE': (paint_edge(a.colors), wm_on('mod_edge'), "Edge Color", edge_rows, True),
        'STEP': (paint_step, step_on, "Step", step_rows, True),
        'PALETTE': (paint_palette_cycle, palette_on, "Palette Cycling", palette_rows, True),
        'RANDOM': (paint_random, random_on, "Random (per stroke)", random_rows, True),
    }
    notes = {'SPACING': ["Not scaled by M: when the stroke", "stamps, for every tool."],
             'PRESSURE': ["The pen's pressure scales these", "for every tool (lightest touch: Min)."]}

    def note_lines(page_id, scaled):
        if not scaled:
            return notes.get(page_id, [""])
        if not a.modifiers_supported():
            return ["The active tool does not use", "this modifier."]
        return [f"Amount: the tool's M = {a.modifier_amount() * 100:.0f}%"]

    blocks, pages = [], []
    for label, tint, group in GROUPS:
        icons = []
        for page_id, page_label in group:
            icon, on, _title, _rows, _scaled = specs[page_id]
            icons.append(_button(f'MOD_PAGE_{page_id}', with_on_dot(captioned(icon, page_label), on),
                                 lambda p=page_id: show(p), tint, selected=lambda p=page_id: page() == p))
        if len(icons) % 2:
            icons.append(Spacer(CELL, CELL))     # an odd group keeps the two columns
        blocks += [GroupLabel(label, tint), Grid(icons, columns=2, gap=GAP)]
    for page_id, _page_label in PAGES:
        _icon, _on, title, rows, scaled = specs[page_id]
        heading = TextBlock([title], size=10.0, width=PAGE_WIDTH, color=TEXT_COLOR)
        note = TextBlock(lambda p=page_id, s=scaled: note_lines(p, s), size=8.5, width=PAGE_WIDTH)
        pages.append(ShownColumn([heading, *rows, note], gap=GAP + 2.0, shown=lambda p=page_id: page() == p))
    content = Row([Column(blocks, gap=GAP), Column(pages, gap=0.0)], gap=10.0, align='top')
    return WindowGroup("Modifiers", content, tint=TINT_MODIFIERS, painter=paint_modifiers,
                       title_indent=TITLE_INDENT)


def build_gradient_window(bar):
    """The Gradient window's content (a Group): the gradient from the primary to the secondary
    color as a bar, and its distribution curve (``curve_gradient``) -- Step and Edge Color."""
    a = bar.actions
    gradient_bar = GradientBar(a.gradient_rgb, key='GRADIENT_BAR')
    distribution = _button('GRADIENT_CURVE', captioned(paint_curve, "Curve"),
                           lambda: bar.toggle_window('curve_gradient'), TINT_GRADIENT,
                           selected=lambda: a.panel_open('curve_gradient'))
    hint = TextBlock(["The distribution: x = the position,", "y = primary (0) .. secondary (1).",
                      "Step reads it along the gradient,", "Edge Color from a stamp's center to its edge."],
                     size=8.5, width=WIDTH - CELL - 10.0)
    content = Column([gradient_bar, Row([distribution, hint], gap=10.0)], gap=6.0)
    return WindowGroup("Gradient", content, tint=TINT_GRADIENT, painter=paint_gradient_icon,
                       title_indent=TITLE_INDENT)
