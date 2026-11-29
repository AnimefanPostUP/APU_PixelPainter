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

from ...kit import Column, Row, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from ..icons.menu import captioned, paint_curve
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
TINT_BICOLOR = (0.95, 0.55, 0.45)
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
BICOLOR_LABELS = {m: label for m, label, _d in modifier_model.BICOLOR_MODES}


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


PAGES = (('SPACING', "Spacing"), ('PATTERN', "Pattern"), ('JITTER', "Jitter"), ('COLOR', "Color"),
         ('BICOLOR', "Bi-Color"))
PAGE_IDS = tuple(p for p, _l in PAGES)
DEFAULT_PAGE = 'SPACING'
PAGE_WIDTH = 3 * CELL + 2 * GAP + 44.0    # the settings on the right (as wide for every page)
ON_DOT = (0.45, 0.90, 0.50)               # a modifier that is on: a dot on its icon


class ShownColumn(_Shown, Column):
    pass


def paint_pattern(dc, x, y, size, alpha):
    """The spacing pattern: dashes of falling height along a line."""
    s = min(size * 0.3, dc.theme.px(9.0))
    ink = with_alpha(dc.theme.text, 0.92 * alpha)
    for k, h in enumerate((1.0, 0.45, 1.0, 0.45)):
        px = x - s + k * s * 0.66
        draw.rect(_rect(px - s * 0.16, y - s * 0.6, px + s * 0.16, y - s * 0.6 + s * 1.2 * h), ink)


def paint_color_jitter(dc, x, y, size, alpha):
    """Color jitter: three dots of shifted hues."""
    import colorsys
    s = min(size * 0.3, dc.theme.px(9.0))
    for k, (dx, dy) in enumerate(((-0.55, -0.35), (0.55, -0.35), (0.0, 0.5))):
        r, g, b = colorsys.hsv_to_rgb(k / 3.0, 0.75, 0.95)
        draw.circle(x + dx * s, y + dy * s, s * 0.42, (r, g, b, alpha), segments=16)


def with_on_dot(painter, on):
    """``painter`` and, while ``on()``, a small green dot in its top-right corner."""
    def paint(dc, x, y, size, alpha):
        painter(dc, x, y, size, alpha)
        if _resolve(on, False):
            r = dc.theme.px(3.0)
            draw.circle(x + size * 0.36, y + size * 0.36, r, (*ON_DOT, alpha), segments=12)
    return paint


def build_modifiers_window(bar):
    """The Modifiers window's content (a Group): the modifiers' icons on the left (a tap
    shows that one's settings), the shown one's settings on the right."""
    a = bar.actions
    px = lambda v: f"{int(round(v))} px"
    percent = lambda v: f"{v * 100:.0f}%"

    def page():
        value = a.get_state('pen_modifiers_page')
        return value if value in PAGE_IDS else DEFAULT_PAGE

    def show(page_id):
        a.set_state('pen_modifiers_page', page_id)
        bar._relayout()          # the right side changes size

    pattern_on = lambda: bool(a.wm_get('mod_pattern', False))
    bicolor_on = lambda: bool(a.wm_get('mod_bicolor', False))
    color_on = lambda: any(float(a.wm_get(n, 0.0) or 0.0) > 0.0 for n in ('mod_hue', 'mod_saturation', 'mod_value'))
    jitter_on = lambda: (a.jitter() or 0) > 0

    # ---- Spacing: the general spacing (not scaled by M).
    def paint_mode(dc, x, y, size, alpha):
        time_mode = a.spacing() == 'TIME'
        captioned(paint_stopwatch if time_mode else paint_increment, "Time" if time_mode else "Distance")(
            dc, x, y, size, alpha)

    mode = _button('MOD_SPACING_MODE', paint_mode, a.toggle_spacing, TINT_SPACING,
                   options=lambda: (2, 1 if a.spacing() == 'TIME' else 0), enabled=a.spacing_uses_value)
    value = Knob("Spacing", tag="Space", value=a.spacing_value, on_value=a.set_spacing_value,
                 value_range=a.spacing_range, integer=True, fmt=lambda v: a.spacing_text(v), size=CELL,
                 tint=TINT_SPACING, fill_color=(*TINT_SPACING, 1.0), enabled=a.spacing_uses_value,
                 key='MOD_SPACING_VALUE')
    constant = _button('MOD_SPACING_CONSTANT', captioned(paint_constant, "Const"), a.toggle_spacing_constant,
                       TINT_SPACING, selected=a.spacing_constant, enabled=a.spacing_uses_value)
    spacing_rows = [Row([mode, value, constant], gap=GAP)]

    # ---- Pattern: along the stroke, scaling Strength / Alpha / M.
    pattern = _toggle(a, 'MOD_PATTERN', 'mod_pattern', paint_toggle("On"), TINT_SPACING)
    pattern_curve = _button('MOD_PATTERN_CURVE', captioned(paint_curve, "Curve"),
                            lambda: bar.toggle_window('curve_pattern'), TINT_SPACING,
                            selected=lambda: a.panel_open('curve_pattern'))
    length = _knob(a, "Pattern Length", "Length", 'mod_pattern_length', *modifier_model.PATTERN_LENGTH, px,
                   TINT_SPACING, enabled=pattern_on)
    targets = [_toggle(a, f'MOD_PATTERN_{t.upper()}', f'mod_pattern_{t}', paint_toggle(label), TINT_SPACING,
                       default=(t == 'strength'))
               for t, label in (('strength', "S"), ('alpha', "A"), ('modifier', "M"))]
    for target in targets:
        target.enabled_binding = pattern_on
    pattern_rows = [Row([pattern, pattern_curve, length], gap=GAP), Row(targets, gap=GAP)]

    # ---- Jitter: the stamps' place (radius x M).
    radius = Knob("Jitter Radius", tag="Radius", value=a.jitter, on_value=lambda v: a.set_jitter(int(round(v))),
                  value_range=a.jitter_range, integer=True, fmt=lambda v: a.jitter_text(v), size=CELL,
                  tint=TINT_JITTER, fill_color=(*TINT_JITTER, 1.0), enabled=a.spacing_uses_value,
                  key='MOD_JITTER_RADIUS')
    distribution = _button('MOD_JITTER_CURVE', captioned(paint_jitter, "Spread"),
                           lambda: bar.toggle_window('curve_jitter'), TINT_JITTER,
                           selected=lambda: a.panel_open('curve_jitter'))
    jitter_rows = [Row([radius, distribution], gap=GAP)]

    # ---- Color: hue / saturation / brightness shifts.
    hue = _knob(a, "Hue Jitter", "Hue", 'mod_hue', 0.0, modifier_model.HUE_RANGE,
                lambda v: f"{int(round(v))}°", TINT_JITTER, integer=False)
    sat = _knob(a, "Saturation Jitter", "Sat", 'mod_saturation', 0.0, 1.0, percent, TINT_JITTER, integer=False)
    val = _knob(a, "Brightness Jitter", "Bright", 'mod_value', 0.0, 1.0, percent, TINT_JITTER, integer=False)
    color_curve = _button('MOD_COLOR_CURVE', captioned(paint_curve, "Shifts"),
                          lambda: bar.toggle_window('curve_color'), TINT_JITTER,
                          selected=lambda: a.panel_open('curve_color'))
    color_rows = [Row([hue, sat, val], gap=GAP), Row([color_curve], gap=GAP)]

    # ---- Bi-Color: the gradient along the stroke.
    bicolor = _toggle(a, 'MOD_BICOLOR', 'mod_bicolor', paint_toggle("On"), TINT_BICOLOR)
    bicolor_length = _knob(a, "Bi-Color Length", "Length", 'mod_bicolor_length', *modifier_model.BICOLOR_LENGTH,
                           px, TINT_BICOLOR, enabled=bicolor_on, key='MOD_BICOLOR_LENGTH')
    ids = modifier_model.BICOLOR_MODE_IDS
    bicolor_mode = _button('MOD_BICOLOR_MODE', lambda dc, x, y, size, alpha: paint_toggle(
        BICOLOR_LABELS[a.bicolor_mode()])(dc, x, y, size, alpha), a.next_bicolor_mode, TINT_BICOLOR,
        options=lambda: (len(ids), ids.index(a.bicolor_mode())), enabled=bicolor_on)
    gradient = _button('MOD_OPEN_GRADIENT', captioned(paint_gradient_icon, "Gradient"),
                       lambda: bar.toggle_window('gradient'), TINT_GRADIENT,
                       selected=lambda: a.panel_open('gradient'))
    bicolor_rows = [Row([bicolor, bicolor_length, bicolor_mode], gap=GAP), Row([gradient], gap=GAP)]

    # ---- the icons on the left, the shown page on the right.
    specs = {   # page: (icon, tint, on, title, rows, scaled by M)
        'SPACING': (paint_increment, TINT_SPACING, None, "Spacing", spacing_rows, False),
        'PATTERN': (paint_pattern, TINT_SPACING, pattern_on, "Spacing Pattern", pattern_rows, True),
        'JITTER': (paint_jitter, TINT_JITTER, jitter_on, "Jitter", jitter_rows, True),
        'COLOR': (paint_color_jitter, TINT_JITTER, color_on, "Color Jitter", color_rows, True),
        'BICOLOR': (paint_gradient_icon, TINT_BICOLOR, bicolor_on, "Bi-Color", bicolor_rows, True),
    }

    def amount_line(scaled):
        if not scaled:
            return ["Not scaled by M: when the", "stroke stamps, for every tool."]
        if not a.modifiers_supported():
            return ["The active tool does not use", "this modifier."]
        return [f"Amount: the tool's M = {a.modifier_amount() * 100:.0f}%"]

    icons, pages = [], []
    for page_id, label in PAGES:
        icon, tint, on, title, rows, scaled = specs[page_id]
        icons.append(_button(f'MOD_PAGE_{page_id}', with_on_dot(captioned(icon, label), on),
                             lambda p=page_id: show(p), tint, selected=lambda p=page_id: page() == p))
        heading = TextBlock([title], size=10.0, width=PAGE_WIDTH, color=TEXT_COLOR)
        note = TextBlock(lambda s=scaled: amount_line(s), size=8.5, width=PAGE_WIDTH)
        pages.append(ShownColumn([heading, *rows, note], gap=GAP + 2.0, shown=lambda p=page_id: page() == p))
    content = Row([Column(icons, gap=GAP), Column(pages, gap=0.0)], gap=10.0, align='top')
    return WindowGroup("Modifiers", content, tint=TINT_MODIFIERS, painter=paint_modifiers,
                       title_indent=TITLE_INDENT)


def build_gradient_window(bar):
    """The Gradient window's content (a Group): Bi-Color's gradient from the primary to the
    secondary color as a bar, and its distribution curve (``curve_gradient``)."""
    a = bar.actions
    gradient_bar = GradientBar(a.gradient_rgb, key='GRADIENT_BAR')
    distribution = _button('GRADIENT_CURVE', captioned(paint_curve, "Curve"),
                           lambda: bar.toggle_window('curve_gradient'), TINT_GRADIENT,
                           selected=lambda: a.panel_open('curve_gradient'))
    hint = TextBlock(["The distribution: x = along the gradient,", "y = primary (0) .. secondary (1).",
                      "Bi-Color (Modifiers) paints along it."], size=8.5, width=WIDTH - CELL - 10.0)
    content = Column([gradient_bar, Row([distribution, hint], gap=10.0)], gap=6.0)
    return WindowGroup("Gradient", content, tint=TINT_GRADIENT, painter=paint_gradient_icon,
                       title_indent=TITLE_INDENT)
