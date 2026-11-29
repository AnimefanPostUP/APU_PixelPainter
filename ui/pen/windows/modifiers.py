"""The Modifiers window and the Gradient window (``model/modifiers.py``), opened from the
buttons above the pen menu's top-right corner (for now).

**Modifiers** -- what changes from stamp to stamp, shared by every brush and scaled by the
active tool's Modifier value M (the amount; the general spacing is not scaled). On the
left an icon per modifier (a green dot while it is on); a tap shows its settings on the
right (state ``pen_modifiers_page``):

* *Spacing*: the active tool's mode (Distance / Time), its value and Constant;
* *Pattern*: on / off, its curve (``curve_pattern``), its length in px, and what it scales:
  Strength, Alpha, Modifier;
* *Jitter*: per channel -- Place (the radius), Size, Strength, Alpha, Hue, Saturation,
  Brightness -- on / off, its range and its own distribution (a preview; a tap shows it in
  ``curve_jitter``), and Scatter;
* *Bi-Color*: on / off, the length, Once / Repeat / Ping-Pong; the colors come from the
  gradient (the Gradient window).

**Gradient** -- Bi-Color's gradient from the primary to the secondary color as a bar,
shaped by its distribution curve (``curve_gradient``: x = along it, y = the mix).
"""

import math

from ...kit import Column, Grid, Row, Slider, Spacer, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from ..icons.menu import captioned, paint_curve
from ..icons.settings import icon_pressure
from ..metrics import TINT_JITTER, TINT_SPACING
from ..style import PenButton
from ..widgets.knob import Knob
from ..widgets.segmented import Segmented
from .curve import paint_curve_preview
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
        a.mod_set(name, int(round(v)) if integer else round(float(v), 3))
    return Knob(label, tag=tag, value=lambda: a.mod_get(name, lo), on_value=set_value, value_range=(lo, hi),
                integer=integer, fmt=fmt, size=CELL, tint=tint, fill_color=(*tint, 1.0),
                key=key or 'MOD_' + name.upper().removeprefix('MOD_'), **kwargs)


def _toggle(a, key, name, painter, tint, default=False):
    on = lambda: bool(a.mod_get(name, default))
    return _button(key, painter, lambda: a.mod_set(name, not on()), tint, selected=on)


# The modifiers by group: (group label, tint, ((page id, label), ...)).
GROUPS = (
    ("Stroke", TINT_SPACING, (('SPACING', "Spacing"), ('PATTERN', "Pattern"), ('FADE', "Fade"),
                              ('SPEED', "Speed"), ('PRESSURE', "Pressure"))),
    ("Shape", TINT_JITTER, (('JITTER', "Jitter"), ('DITHER', "Dither"))),
    ("Color", TINT_COLOR_MODS, (('EDGE', "Edge"), ('STEP', "Step"), ('PALETTE', "Palette"))),
    ("Random", TINT_RANDOM, (('RANDOM', "Random"),)),
)
PAGES = tuple(page for _label, _tint, pages in GROUPS for page in pages)
PAGE_IDS = tuple(p for p, _l in PAGES)
DEFAULT_PAGE = 'SPACING'
PAGE_WIDTH = 236.0                        # the settings on the right (as wide for every page)
SLIDER_H = 24.0
BUTTON_H = 26.0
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


def paint_dither(dc, x, y, size, alpha):
    """Dither: a checker of pixels."""
    s, ink = _s(dc, size), _ink(dc, alpha)
    cell = s * 0.5
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                x0, y0 = x - s + i * cell, y - s + j * cell
                draw.rect(_rect(x0, y0, x0 + cell, y0 + cell), ink)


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


OFF_ALPHA = 0.4                           # the icon of a modifier that is off: grayed out


def with_on_dot(painter, on):
    """``painter`` -- grayed out while ``on()`` is false -- and, while it is true, a small
    green dot in its top-right corner (``on`` None: always on, no dot)."""
    def paint(dc, x, y, size, alpha):
        lit = on is None or bool(_resolve(on, False))
        painter(dc, x, y, size, alpha if lit else alpha * OFF_ALPHA)
        if on is not None and lit:
            r = dc.theme.px(3.0)
            draw.circle(x + size * 0.36, y + size * 0.36, r, (*ON_DOT, alpha), segments=12)
    return paint


SWITCH_W = 52.0
LINE_ON = (0.40, 0.85, 0.45)     # under the title: the modifier is on ...
LINE_OFF = (0.90, 0.32, 0.30)    # ... or off


class StatusLine(Widget):
    """A thin line under a page's title: green while the modifier is on, red while off."""

    def __init__(self, on, width=None, **kwargs):
        super().__init__(**kwargs)
        self.on = on
        self.width = width

    def measure(self, theme):
        return theme.px(self.width or PAGE_WIDTH), theme.px(3.0)

    def draw_self(self, dc):
        lit = self.on is None or bool(_resolve(self.on, False))
        r = self.rect
        draw.rounded_rect(r, r.height * 0.5, (*(LINE_ON if lit else LINE_OFF), 0.9 * dc.alpha))


class SwitchButton(PenButton):
    """The On / Off switch of a modifier (top right of its page): green while on, red while off."""

    def __init__(self, lit, on_click, **kwargs):
        super().__init__(lambda: "On" if lit() else "Off", layout='row', size=(SWITCH_W, 22.0), font_size=9.0,
                         selected=lit, on_click=on_click, tint_amount=0.45, **kwargs)
        self.lit = lit

    tint = property(lambda self: LINE_ON if self.lit() else LINE_OFF, lambda self, value: None)


def page_header(a, title, page_id, switch, on):
    """A page's title -- with, for a modifier that switches on / off, the switch on the right
    (the same for all of them) -- and the green / red line under it."""
    if switch is None:
        top = TextBlock([title], size=10.0, width=PAGE_WIDTH, color=TEXT_COLOR)
    else:
        lit = lambda: bool(a.mod_get(switch, False))
        button = SwitchButton(lit, lambda: a.mod_set(switch, not lit()), key=f'MOD_{page_id}')
        top = Row([TextBlock([title], size=10.0, width=PAGE_WIDTH - SWITCH_W - GAP, color=TEXT_COLOR), button],
                  gap=GAP)
    return Column([top, StatusLine(on, key=f'MOD_{page_id}_STATE')], gap=3.0)


class GroupLabel(TextBlock):
    """A group's name over its icons, in the group's color."""

    def __init__(self, text, tint):
        super().__init__([text], size=8.0, width=2 * CELL + GAP, color=(*tint, 0.95))


def build_modifiers_window(bar):
    """The Modifiers window's content (a Group): the modifiers' icons on the left, two
    columns, by group (Stroke, Shape, Color, Random; each in its color) -- a tap shows that
    one's settings on the right."""
    a = bar.actions
    wm_on = lambda name: (lambda: bool(a.mod_get(name, False)))

    def page():
        value = a.get_state('pen_modifiers_page')
        return value if value in PAGE_IDS else DEFAULT_PAGE

    def show(page_id):
        a.set_state('pen_modifiers_page', page_id)
        bar._relayout()          # the right side changes size

    S, J, C, R = TINT_SPACING, TINT_JITTER, TINT_COLOR_MODS, TINT_RANDOM
    m = modifier_model
    W = PAGE_WIDTH

    # ---- the controls: full-width sliders with their whole name, text buttons ------------------
    def slider(key, label, name, lo, hi, fmt, tint, integer=True, enabled=True, value=None, on_value=None,
               value_range=None):
        def set_value(v):
            a.mod_set(name, int(round(v)) if integer else round(float(v), 3))
        return Slider(label, value or (lambda: a.mod_get(name, lo)), on_value or set_value,
                      value_range=value_range or (lo, hi), step=1 if integer else None, fmt=fmt,
                      size=(W, SLIDER_H), corner=SLIDER_H * 0.5, fill_color=(*tint, 1.0), font_size=9.0,
                      enabled=enabled, key=key, radial=False)

    def toggle(key, label, name, tint, width=W, default=False, enabled=True):
        on = lambda: bool(a.mod_get(name, default))
        return PenButton(label, layout='row', size=(width, BUTTON_H), font_size=9.0, key=key, tint=tint,
                         selected=on, enabled=enabled, on_click=lambda: a.mod_set(name, not on()))

    def action(key, label, on_click, tint, width=W, painter=None, **kwargs):
        return PenButton(label, painter=painter, layout='row', size=(width, BUTTON_H), font_size=9.0, key=key,
                         tint=tint, on_click=on_click, **kwargs)

    def choices(key, name, items, default, tint, enabled=True, title=None):
        """A single choice as one connected switch (the chosen option lit)."""
        switch = Segmented([(f'{key}_{item}', label, (lambda i=item: a.mod_get(name, default) == i),
                             (lambda i=item: a.mod_set(name, i)), enabled) for item, label, _desc in items],
                           width=W, height=BUTTON_H, tint=tint)
        return [caption(title), switch] if title else [switch]

    def flags(items, tint, title=None, enabled=None):
        """Several on / off options as one connected switch: ``[(key, label, property, default)]``."""
        def item(key, label, name, default):
            on = lambda: bool(a.mod_get(name, default))
            return key, label, on, (lambda: a.mod_set(name, not on())), enabled
        switch = Segmented([item(*i) for i in items], width=W, height=BUTTON_H, tint=tint)
        return [caption(title), switch] if title else [switch]

    def targets(prefix, names, tint, enabled, default, title="Affects"):
        labels = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "M"}
        return flags([(f'MOD_{prefix.upper()}_{t.upper()}', labels[t], f'mod_{prefix}_{t}', t == default)
                      for t in names], tint, title, enabled)

    def caption(text):
        return TextBlock([text], size=8.5, width=W)

    def curve(key, label, window, tint):
        return action(key, label, lambda: bar.toggle_window(window), tint, painter=paint_curve,
                      selected=lambda: a.panel_open(window))

    half = (W - GAP) * 0.5
    px = lambda v: f"{int(round(v))} px"
    percent = lambda v: f"{v * 100:.0f}%"
    degrees = lambda v: f"{int(round(v))}°"

    # ---- Stroke -----------------------------------------------------------------------------
    spacing_mode = Segmented([(f'MOD_SPACING_MODE_{mode}', label, (lambda md=mode: a.spacing() == md),
                               (lambda md=mode: a.spacing() != md and a.toggle_spacing()), a.spacing_uses_value)
                              for mode, label in (('FREE', "Distance"), ('TIME', "Time"))],
                             width=W, height=BUTTON_H, tint=S)
    spacing_rows = [
        caption("Stamp by"),
        spacing_mode,
        slider('MOD_SPACING_VALUE', "Spacing", None, 1, 64, lambda v: a.spacing_text(v), S,
               value=a.spacing_value, on_value=a.set_spacing_value, value_range=a.spacing_range,
               enabled=a.spacing_uses_value),
        action('MOD_SPACING_CONSTANT', "Constant (no build-up)", a.toggle_spacing_constant, S,
               selected=a.spacing_constant, enabled=a.spacing_uses_value),
    ]

    pattern_on = wm_on('mod_pattern')
    pattern_rows = [
        curve('MOD_PATTERN_CURVE', "Edit the Pattern Curve", 'curve_pattern', S),
        slider('MOD_PATTERN_LENGTH', "Length", 'mod_pattern_length', *m.PATTERN_LENGTH, px, S, enabled=pattern_on),
        *targets('pattern', m.PATTERN_TARGETS, S, pattern_on, 'strength'),
    ]

    fade_on = wm_on('mod_fade')
    fade_rows = [
        slider('MOD_FADE_IN', "Fade in over", 'mod_fade_in', *m.FADE_LENGTH, px, S, enabled=fade_on),
        slider('MOD_FADE_OUT_AFTER', "Fade out after", 'mod_fade_out_after', *m.FADE_LENGTH, px, S, enabled=fade_on),
        slider('MOD_FADE_OUT', "Fade out over", 'mod_fade_out', *m.FADE_LENGTH, px, S, enabled=fade_on),
        *targets('fade', m.FADE_TARGETS, S, fade_on, 'strength'),
    ]

    speed_on = wm_on('mod_speed')
    speed_rows = [
        slider('MOD_SPEED_MAX', "Full effect at", 'mod_speed_max', *m.SPEED_RANGE, lambda v: f"{int(v)} px/s", S,
               enabled=speed_on),
        toggle('MOD_SPEED_INVERT', "Inverted (faster = more)", 'mod_speed_invert', S, enabled=speed_on),
        *targets('speed', m.SPEED_TARGETS, S, speed_on, 'size', title="Faster strokes change"),
    ]

    pressure_labels = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "M"}
    pressure_rows = [
        *flags([(f'MOD_PRESSURE_{c.upper()}', label, f'pen_pressure_{c}', False)
                for c, label in pressure_labels.items()], S, "The pen pressure scales"),
        slider('MOD_PRESSURE_MIN', "Lightest touch", 'pen_pressure_min', 0.0, 1.0, percent, S, integer=False,
               enabled=a.pressure_on),
    ]

    # ---- Shape ------------------------------------------------------------------------------
    name_w, preview_w = 72.0, 34.0
    range_w = W - name_w - preview_w - 2 * GAP

    def preview(channel):
        def paint(dc, x, y, size, alpha):
            paint_curve_preview(a.jitter_curve_kind(channel), a.jitter_channel_points(channel), J, frame=True)(
                dc, x, y, size * 0.9, alpha)
        return PenButton("", painter=paint, layout='icon', size=(preview_w, BUTTON_H), key=f'MOD_JIT_{channel.upper()}_CURVE',
                         tint=J, selected=lambda: a.panel_open('curve_jitter') and a.jitter_channel() == channel,
                         on_click=lambda: a.open_jitter_curve(channel))

    def jitter_row(channel, range_slider):
        label = m.JITTER_LABELS[channel]
        name = 'mod_jit_place' if channel == 'place' else f'mod_jit_{channel}'
        switch = toggle(f'MOD_JIT_{channel.upper()}', label, name, J, width=name_w, default=(channel == 'place'))
        return Row([switch, range_slider, preview(channel)], gap=GAP)

    def range_slider(channel):
        on = wm_on(f'mod_jit_{channel}')
        if channel == 'hue':
            return Slider("Range", lambda: a.mod_get('mod_jit_hue_range', 30.0),
                          lambda v: a.mod_set('mod_jit_hue_range', round(float(v), 1)), value_range=(0.0, m.HUE_RANGE),
                          fmt=lambda v: f"± {int(round(v))}°", size=(range_w, SLIDER_H), corner=SLIDER_H * 0.5,
                          fill_color=(*J, 1.0), font_size=9.0, enabled=on, key='MOD_JIT_HUE_RANGE', radial=False)
        name = f'mod_jit_{channel}_range'
        return Slider("Range", lambda: a.mod_get(name, 0.25), lambda v: a.mod_set(name, round(float(v), 3)),
                      value_range=(0.0, 1.0), fmt=lambda v: f"± {v * 100:.0f}%", size=(range_w, SLIDER_H),
                      corner=SLIDER_H * 0.5, fill_color=(*J, 1.0), font_size=9.0, enabled=on,
                      key=f'MOD_JIT_{channel.upper()}_RANGE', radial=False)

    place_on = lambda: bool(a.mod_get('mod_jit_place', True))
    radius = Slider("Radius", a.jitter, lambda v: a.set_jitter(int(round(v))), value_range=a.jitter_range, step=1,
                    fmt=lambda v: a.jitter_text(v), size=(range_w, SLIDER_H), corner=SLIDER_H * 0.5,
                    fill_color=(*J, 1.0), font_size=9.0, enabled=lambda: place_on() and a.spacing_uses_value(),
                    key='MOD_JITTER_RADIUS', radial=False)
    jitter_rows = [
        caption("Each channel: on / off, how far, how it spreads"),
        jitter_row('place', radius),
        slider('MOD_SCATTER', "Scatter (stamps per step)", 'mod_scatter', 1, 8, lambda v: f"x {int(round(v))}", J,
               enabled=lambda: place_on() and (a.jitter() or 0) > 0),
        *[jitter_row(c, range_slider(c)) for c in m.JITTER_CHANNELS],
    ]

    dither_on = wm_on('mod_dither')
    dither_rows = [
        *choices('MOD_DITHER_PATTERN', 'mod_dither_pattern', m.DITHER_PATTERNS, 'CHECKER', J, enabled=dither_on,
                 title="Pattern"),
        slider('MOD_DITHER_LEVEL', "Level (Bayer)", 'mod_dither_level', 0.0, 1.0, percent, J, integer=False,
               enabled=lambda: dither_on() and a.mod_get('mod_dither_pattern', 'CHECKER') == 'BAYER'),
        toggle('MOD_DITHER_INVERT', "Inverted (the other pixels)", 'mod_dither_invert', J, enabled=dither_on),
    ]

    # ---- Color ------------------------------------------------------------------------------
    def open_gradient(key):
        return action(key, "Gradient Distribution", lambda: bar.toggle_window('gradient'), TINT_GRADIENT,
                      painter=paint_gradient_icon, selected=lambda: a.panel_open('gradient'))

    edge_rows = [open_gradient('MOD_EDGE_GRADIENT'),
                 caption("Center: your color; edge: the other one.")]

    step_on = wm_on('mod_step')

    def paint_step_color(dc, x, y, size, alpha):
        rgb = a.step_rgb()
        r = min(size * 0.3, dc.theme.px(7.0))
        draw.circle(x, y, r, (*rgb[:3], alpha), rim=dc.theme.edge_for(rgb, alpha), segments=20)

    step_rows = [
        slider('MOD_STEP_COUNT', "Step size", 'mod_step_count', *m.STEP_COUNT, lambda v: f"1 / {int(round(v))}", C,
               enabled=step_on),
        *flags([('MOD_STEP_PINGPONG', "Ping-Pong", 'mod_step_pingpong', False),
                ('MOD_STEP_FLIP', "Flip (start at the secondary)", 'mod_step_flip', False)], C, enabled=step_on),
        action('MOD_STEP_RESET', "Reset to the start", a.step_reset, C, painter=paint_step_color, enabled=step_on),
        open_gradient('MOD_STEP_GRADIENT'),
        TextBlock(lambda: [a.step_text()], size=8.5, width=W),
    ]

    palette_on = wm_on('mod_palette')
    palette_rows = [
        *choices('MOD_PALETTE_MODE', 'mod_palette_mode', m.PALETTE_MODES, 'ALONG', C, enabled=palette_on,
                 title="A color"),
        slider('MOD_PALETTE_LENGTH', "Per color", 'mod_palette_length', *m.PALETTE_LENGTH, px, C,
               enabled=lambda: palette_on() and a.mod_get('mod_palette_mode', 'ALONG') == 'ALONG'),
    ]

    # ---- Random (per stroke) -------------------------------------------------------------------
    random_on = wm_on('mod_random')
    plus_minus = lambda v: f"± {v * 100:.0f}%"
    random_rows = [
        slider('MOD_RANDOM_HUE', "Hue", 'mod_random_hue', 0.0, m.HUE_RANGE, lambda v: f"± {int(round(v))}°", R,
               integer=False, enabled=random_on),
        *[slider(f'MOD_RANDOM_{c.upper()}', label, f'mod_random_{c}', 0.0, 1.0, plus_minus, R, integer=False,
                 enabled=random_on)
          for c, label in (('saturation', "Saturation"), ('value', "Brightness"), ('size', "Size"),
                           ('strength', "Strength"), ('alpha', "Alpha"))],
    ]

    positive = lambda name: (lambda: float(a.mod_get(name, 0.0) or 0.0) > 0.0)
    specs = {   # page: (icon, on, title, rows, scaled by M)
        'SPACING': (paint_increment, None, "Spacing", spacing_rows, False),
        'PATTERN': (paint_pattern, pattern_on, "Pattern", pattern_rows, True),
        'FADE': (paint_fade, fade_on, "Fade In / Out", fade_rows, True),
        'SPEED': (paint_speed, speed_on, "By Speed", speed_rows, True),
        'PRESSURE': (icon_pressure, a.pressure_on, "Pen Pressure", pressure_rows, False),
        'JITTER': (paint_jitter, lambda: any(a.jitter_channel_on(c) for c in ('place', *m.JITTER_CHANNELS)),
                   "Jitter", jitter_rows, True),
        'DITHER': (paint_dither, dither_on, "Dither", dither_rows, True),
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
    switches = {'PATTERN': 'mod_pattern', 'FADE': 'mod_fade', 'SPEED': 'mod_speed', 'DITHER': 'mod_dither',
                'EDGE': 'mod_edge', 'STEP': 'mod_step', 'PALETTE': 'mod_palette', 'RANDOM': 'mod_random'}
    for page_id, _page_label in PAGES:
        _icon, on, title, rows, scaled = specs[page_id]
        heading = page_header(a, title, page_id, switches.get(page_id), on)
        note = TextBlock(lambda p=page_id, s=scaled: note_lines(p, s), size=8.5, width=PAGE_WIDTH)
        pages.append(ShownColumn([heading, *rows, note], gap=GAP + 2.0, shown=lambda p=page_id: page() == p))
    content = Row([Column(blocks, gap=GAP), Column(pages, gap=0.0)], gap=10.0, align='top')
    def title():                 # the modifiers are the active tool's own
        try:
            return f"Modifiers: {a.registry.get(a.active_tool()).label}"
        except Exception:
            return "Modifiers"
    return WindowGroup(title, content, tint=TINT_MODIFIERS, painter=paint_modifiers, title_indent=TITLE_INDENT)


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
