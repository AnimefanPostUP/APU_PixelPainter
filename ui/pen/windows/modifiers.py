"""The Modifiers window (``model/modifiers.py``), opened from the round button right outside the
pen menu's palette band.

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

Edge Color's gradient is edited in the Gradient window (``ui/pen/windows/gradient.py``).
"""

from typing import NamedTuple

from ...kit import Column, Grid, Row, Slider, Spacer, TextBlock, Widget
from ...kit import draw
from ...kit.widget import _resolve
from ..icons.menu import captioned, paint_curve
from ..icons.modifiers import (paint_dither, paint_edge, paint_fade, paint_modifiers, paint_palette_cycle,
                              paint_pattern, paint_random, paint_speed, paint_step, with_on_dot)
from ..icons.settings import icon_pressure
from ..metrics import TINT_JITTER, TINT_SPACING
from ..style import PenButton, fmt_percent, fmt_plus_minus_degrees, fmt_plus_minus_percent, fmt_px
from ..widgets.segmented import Segmented
from .curve import paint_curve_preview
from .gradient import TINT_GRADIENT, paint_gradient_icon
from ..widgets.spacing import paint_increment, paint_jitter
from .parts import SWITCH_OFF, SWITCH_ON, TITLE_INDENT, SwitchButton, WindowGroup
from ....model import modifiers as modifier_model

CELL = 38.0
GAP = 4.0
TINT_MODIFIERS = (0.55, 0.80, 0.95)
TINT_COLOR_MODS = (0.95, 0.62, 0.30)     # the color modifiers: orange
TINT_RANDOM = (0.45, 0.85, 0.55)         # Random: green
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)


# ---- layout ----------------------------------------------------------------------------------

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
SWITCH_W = 52.0
NAME_W = 72.0                             # an on / off button before a curve or range
LINE_ON, LINE_OFF = SWITCH_ON, SWITCH_OFF   # the line under the title: on / off
TARGET_LABELS = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "M"}


class Page(NamedTuple):
    """One modifier's page: its icon, ``on()`` (None: always on), title and rows; ``scaled``:
    by the tool's M; ``switch``: the property its title's on / off switch toggles."""
    icon: object
    on: object
    title: str
    rows: list
    scaled: bool = True
    switch: str = None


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


# ---- the pages' controls ---------------------------------------------------------------------

class _Controls:
    """The controls of the pages: full-width sliders with their whole name, text buttons and
    connected switches, reading / writing the active tool's modifier values."""

    def __init__(self, bar):
        self.bar = bar
        self.a = bar.actions

    def on(self, name, default=False):
        return lambda: bool(self.a.mod_get(name, default))

    def slider(self, key, label, name, lo, hi, fmt, tint, integer=True, enabled=True, value=None, on_value=None,
               value_range=None, width=PAGE_WIDTH, default=None, digits=3):
        a = self.a

        def set_value(v):
            a.mod_set(name, int(round(v)) if integer else round(float(v), digits))
        return Slider(label, value or (lambda: a.mod_get(name, lo if default is None else default)),
                      on_value or set_value, value_range=value_range or (lo, hi), step=1 if integer else None,
                      fmt=fmt, size=(width, SLIDER_H), corner=SLIDER_H * 0.5, fill_color=(*tint, 1.0),
                      font_size=9.0, enabled=enabled, key=key, radial=False)

    def toggle(self, key, label, name, tint, width=PAGE_WIDTH, default=False, enabled=True):
        on = self.on(name, default)
        return PenButton(label, layout='row', size=(width, BUTTON_H), font_size=9.0, key=key, tint=tint,
                         selected=on, enabled=enabled, on_click=lambda: self.a.mod_set(name, not on()))

    def action(self, key, label, on_click, tint, painter=None, **kwargs):
        return PenButton(label, painter=painter, layout='row', size=(PAGE_WIDTH, BUTTON_H), font_size=9.0,
                         key=key, tint=tint, on_click=on_click, **kwargs)

    def caption(self, text):
        return TextBlock([text], size=8.5, width=PAGE_WIDTH)

    def _titled(self, switch, title):
        return [self.caption(title), switch] if title else [switch]

    def choices(self, key, name, items, default, tint, enabled=True, title=None):
        """A single choice as one connected switch (the chosen option lit)."""
        a = self.a
        switch = Segmented([(f'{key}_{item}', label, (lambda i=item: a.mod_get(name, default) == i),
                             (lambda i=item: a.mod_set(name, i)), enabled) for item, label, _desc in items],
                           width=PAGE_WIDTH, height=BUTTON_H, tint=tint)
        return self._titled(switch, title)

    def flags(self, items, tint, title=None, enabled=None):
        """Several on / off options as one connected switch: ``[(key, label, property, default)]``."""
        def item(key, label, name, default):
            on = self.on(name, default)
            return key, label, on, (lambda: self.a.mod_set(name, not on())), enabled
        switch = Segmented([item(*i) for i in items], width=PAGE_WIDTH, height=BUTTON_H, tint=tint)
        return self._titled(switch, title)

    def targets(self, prefix, names, tint, enabled, default, title="Affects"):
        return self.flags([(f'MOD_{prefix.upper()}_{t.upper()}', TARGET_LABELS[t], f'mod_{prefix}_{t}', t == default)
                           for t in names], tint, title, enabled)

    def window(self, key, label, window, tint, painter):
        """A button opening / closing ``window`` (lit while it is open)."""
        return self.action(key, label, lambda: self.bar.toggle_window(window), tint, painter=painter,
                           selected=lambda: self.a.panel_open(window))

    def curve_preview(self, key, kind, points, tint, width, selected, on_click, enabled=True):
        """A button showing a channel's curve (``kind()``, ``points()``); a tap opens it."""
        def paint(dc, x, y, size, alpha):
            paint_curve_preview(kind(), points(), tint, frame=True)(dc, x, y, size * 0.9, alpha)
        return PenButton("", painter=paint, layout='icon', size=(width, BUTTON_H), key=key, tint=tint,
                         enabled=enabled, selected=selected, on_click=on_click)


# ---- the pages, by group ---------------------------------------------------------------------

def _stroke_pages(c):
    a, m, S = c.a, modifier_model, TINT_SPACING
    spacing_mode = Segmented([(f'MOD_SPACING_MODE_{mode}', label, (lambda md=mode: a.spacing() == md),
                               (lambda md=mode: a.spacing() != md and a.toggle_spacing()), a.spacing_uses_value)
                              for mode, label in (('FREE', "Distance"), ('TIME', "Time"))],
                             width=PAGE_WIDTH, height=BUTTON_H, tint=S)
    spacing = [
        c.caption("Stamp by"),
        spacing_mode,
        c.slider('MOD_SPACING_VALUE', "Spacing", None, 1, 64, lambda v: a.spacing_text(v), S, value=a.spacing_value,
                 on_value=a.set_spacing_value, value_range=a.spacing_range, enabled=a.spacing_uses_value),
        c.action('MOD_SPACING_CONSTANT', "Constant (no build-up)", a.toggle_spacing_constant, S,
                 selected=a.spacing_constant, enabled=a.spacing_uses_value),
    ]

    pattern_on = c.on('mod_pattern')
    pattern = [
        c.window('MOD_PATTERN_CURVE', "Edit the Pattern Curve", 'curve_pattern', S, paint_curve),
        c.slider('MOD_PATTERN_LENGTH', "Length", 'mod_pattern_length', *m.PATTERN_LENGTH, fmt_px, S,
                 enabled=pattern_on),
        *c.targets('pattern', m.PATTERN_TARGETS, S, pattern_on, 'strength'),
    ]

    fade_on = c.on('mod_fade')
    fade = [
        c.slider('MOD_FADE_IN', "Fade in over", 'mod_fade_in', *m.FADE_LENGTH, fmt_px, S, enabled=fade_on),
        c.slider('MOD_FADE_OUT_AFTER', "Fade out after", 'mod_fade_out_after', *m.FADE_LENGTH, fmt_px, S,
                 enabled=fade_on),
        c.slider('MOD_FADE_OUT', "Fade out over", 'mod_fade_out', *m.FADE_LENGTH, fmt_px, S, enabled=fade_on),
        *c.targets('fade', m.FADE_TARGETS, S, fade_on, 'strength'),
    ]

    speed_on = c.on('mod_speed')
    speed = [
        c.slider('MOD_SPEED_MAX', "Full effect at", 'mod_speed_max', *m.SPEED_RANGE, lambda v: f"{int(v)} px/s", S,
                 enabled=speed_on),
        c.caption("Each: on / off and its curve (x = speed)"),
        *[Row([c.toggle(f'MOD_SPEED_{t.upper()}', TARGET_LABELS[t], f'mod_speed_{t}', S, width=NAME_W,
                        default=(t == 'size'), enabled=speed_on),
               c.curve_preview(f'MOD_SPEED_{t.upper()}_CURVE', lambda: 'speed',
                               lambda t=t: a.speed_channel_points(t), S, PAGE_WIDTH - NAME_W - GAP,
                               lambda t=t: a.panel_open('curve_speed') and a.speed_channel() == t,
                               lambda t=t: a.open_speed_curve(t), enabled=speed_on)], gap=GAP)
          for t in m.SPEED_TARGETS],
    ]

    pressure = [
        *c.flags([(f'MOD_PRESSURE_{t.upper()}', label, f'pen_pressure_{t}', False)
                  for t, label in TARGET_LABELS.items()], S, "The pen pressure scales"),
        c.slider('MOD_PRESSURE_MIN', "Lightest touch", 'pen_pressure_min', 0.0, 1.0, fmt_percent, S,
                 integer=False, enabled=a.pressure_on),
    ]
    return {
        'SPACING': Page(paint_increment, None, "Spacing", spacing, scaled=False),
        'PATTERN': Page(paint_pattern, pattern_on, "Pattern", pattern, switch='mod_pattern'),
        'FADE': Page(paint_fade, fade_on, "Fade In / Out", fade, switch='mod_fade'),
        'SPEED': Page(paint_speed, speed_on, "By Speed", speed, switch='mod_speed'),
        'PRESSURE': Page(icon_pressure, a.pressure_on, "Pen Pressure", pressure, scaled=False),
    }


def _shape_pages(c):
    a, m, J = c.a, modifier_model, TINT_JITTER
    preview_w = 34.0
    range_w = PAGE_WIDTH - NAME_W - preview_w - 2 * GAP

    def jitter_row(channel, range_slider):
        name = 'mod_jit_place' if channel == 'place' else f'mod_jit_{channel}'
        switch = c.toggle(f'MOD_JIT_{channel.upper()}', m.JITTER_LABELS[channel], name, J, width=NAME_W,
                          default=(channel == 'place'))
        preview = c.curve_preview(f'MOD_JIT_{channel.upper()}_CURVE', lambda: a.jitter_curve_kind(channel),
                                  lambda: a.jitter_channel_points(channel), J, preview_w,
                                  lambda: a.panel_open('curve_jitter') and a.jitter_channel() == channel,
                                  lambda: a.open_jitter_curve(channel))
        return Row([switch, range_slider, preview], gap=GAP)

    def range_slider(channel):
        on = c.on(f'mod_jit_{channel}')
        if channel == 'hue':
            return c.slider('MOD_JIT_HUE_RANGE', "Range", 'mod_jit_hue_range', 0.0, m.HUE_RANGE,
                            fmt_plus_minus_degrees, J, integer=False, enabled=on, width=range_w, default=30.0,
                            digits=1)
        return c.slider(f'MOD_JIT_{channel.upper()}_RANGE', "Range", f'mod_jit_{channel}_range', 0.0, 1.0,
                        fmt_plus_minus_percent, J, integer=False, enabled=on, width=range_w, default=0.25)

    place_on = c.on('mod_jit_place', True)
    radius = c.slider('MOD_JITTER_RADIUS', "Radius", None, 0, 0, lambda v: a.jitter_text(v), J, value=a.jitter,
                      on_value=lambda v: a.set_jitter(int(round(v))), value_range=a.jitter_range, width=range_w,
                      enabled=lambda: place_on() and a.spacing_uses_value())
    jitter = [
        c.caption("Each channel: on / off, how far, how it spreads"),
        jitter_row('place', radius),
        c.slider('MOD_SCATTER', "Scatter (stamps per step)", 'mod_scatter', 1, 8, lambda v: f"x {int(round(v))}", J,
                 enabled=lambda: place_on() and (a.jitter() or 0) > 0),
        *[jitter_row(ch, range_slider(ch)) for ch in m.JITTER_CHANNELS],
    ]

    dither_on = c.on('mod_dither')
    dither = [
        *c.choices('MOD_DITHER_PATTERN', 'mod_dither_pattern', m.DITHER_PATTERNS, 'CHECKER', J, enabled=dither_on,
                   title="Pattern"),
        c.slider('MOD_DITHER_SIZE', "Pixel size", 'mod_dither_size', *m.DITHER_SIZE, fmt_px, J, enabled=dither_on),
        c.slider('MOD_DITHER_LEVEL', "Level (Bayer)", 'mod_dither_level', 0.0, 1.0, fmt_percent, J, integer=False,
                 enabled=lambda: dither_on() and a.mod_get('mod_dither_pattern', 'CHECKER') == 'BAYER'),
        c.toggle('MOD_DITHER_INVERT', "Inverted (the other pixels)", 'mod_dither_invert', J, enabled=dither_on),
    ]
    any_jitter = lambda: any(a.jitter_channel_on(ch) for ch in ('place', *m.JITTER_CHANNELS))
    return {
        'JITTER': Page(paint_jitter, any_jitter, "Jitter", jitter),
        'DITHER': Page(paint_dither, dither_on, "Dither", dither, switch='mod_dither'),
    }


def _color_pages(c):
    a, m, C = c.a, modifier_model, TINT_COLOR_MODS
    edge = [c.window('MOD_EDGE_GRADIENT', "Edit the Gradient", 'gradient', TINT_GRADIENT, paint_gradient_icon),
            c.caption("Center: your color; edge: the other one.")]

    step_on = c.on('mod_step')

    def paint_step_color(dc, x, y, size, alpha):
        rgb = a.step_rgb()
        r = min(size * 0.3, dc.theme.px(7.0))
        draw.circle(x, y, r, (*rgb[:3], alpha), rim=dc.theme.edge_for(rgb, alpha), segments=20)

    step = [
        c.slider('MOD_STEP_COUNT', "Step size", 'mod_step_count', *m.STEP_COUNT, lambda v: f"1 / {int(round(v))}", C,
                 enabled=step_on),
        *c.choices('MOD_STEP_MODE', 'mod_step_mode', m.STEP_MODES, 'REPEAT', C, enabled=step_on,
                   title="At the end of the gradient"),
        *c.flags([('MOD_STEP_FLIP', "Flip (start at the secondary)", 'mod_step_flip', False)], C, enabled=step_on),
        c.action('MOD_STEP_RESET', "Reset to the start", a.step_reset, C, painter=paint_step_color, enabled=step_on),
        TextBlock(lambda: [a.step_text()], size=8.5, width=PAGE_WIDTH),
        c.caption("It moves the pen menu's tertiary point:"),
        c.caption("its marker on the gradient shows the step."),
    ]

    palette_on = c.on('mod_palette')
    palette = [
        *c.choices('MOD_PALETTE_MODE', 'mod_palette_mode', m.PALETTE_MODES, 'ALONG', C, enabled=palette_on,
                   title="A color"),
        c.slider('MOD_PALETTE_LENGTH', "Per color", 'mod_palette_length', *m.PALETTE_LENGTH, fmt_px, C,
                 enabled=lambda: palette_on() and a.mod_get('mod_palette_mode', 'ALONG') == 'ALONG'),
    ]
    return {
        'EDGE': Page(paint_edge(a.colors), c.on('mod_edge'), "Edge Color", edge, switch='mod_edge'),
        'STEP': Page(paint_step, step_on, "Step", step, switch='mod_step'),
        'PALETTE': Page(paint_palette_cycle, palette_on, "Palette Cycling", palette, switch='mod_palette'),
    }


def _random_pages(c):
    m, R = modifier_model, TINT_RANDOM
    random_on = c.on('mod_random')
    rows = [
        c.slider('MOD_RANDOM_HUE', "Hue", 'mod_random_hue', 0.0, m.HUE_RANGE, fmt_plus_minus_degrees, R,
                 integer=False, enabled=random_on),
        *[c.slider(f'MOD_RANDOM_{ch.upper()}', label, f'mod_random_{ch}', 0.0, 1.0, fmt_plus_minus_percent, R,
                   integer=False, enabled=random_on)
          for ch, label in (('saturation', "Saturation"), ('value', "Brightness"), ('size', "Size"),
                            ('strength', "Strength"), ('alpha', "Alpha"))],
    ]
    return {'RANDOM': Page(paint_random, random_on, "Random (per stroke)", rows, switch='mod_random')}


# ---- the window ------------------------------------------------------------------------------

NOTES = {'SPACING': ["Not scaled by M: when the stroke", "stamps, for every tool."],
         'PRESSURE': ["The pen's pressure scales these", "for every tool (lightest touch: Min)."]}


def build_modifiers_window(bar):
    """The Modifiers window's content (a Group): the modifiers' icons on the left, two
    columns, by group (Stroke, Shape, Color, Random; each in its color) -- a tap shows that
    one's settings on the right."""
    c = _Controls(bar)
    a = c.a
    specs = {**_stroke_pages(c), **_shape_pages(c), **_color_pages(c), **_random_pages(c)}

    def page():
        value = a.get_state('pen_modifiers_page')
        return value if value in PAGE_IDS else DEFAULT_PAGE

    def show(page_id):
        a.set_state('pen_modifiers_page', page_id)
        bar._relayout()          # the right side changes size

    def note_lines(page_id, scaled):
        if not scaled:
            return NOTES.get(page_id, [""])
        if not a.modifiers_supported():
            return ["The active tool does not use", "this modifier."]
        return [f"Amount: the tool's M = {a.modifier_amount() * 100:.0f}%"]

    blocks = []
    for label, tint, group in GROUPS:
        icons = [PenButton("", painter=with_on_dot(captioned(specs[page_id].icon, page_label), specs[page_id].on),
                           icon_only=True, size=(CELL, CELL), key=f'MOD_PAGE_{page_id}', tint=tint,
                           on_click=lambda p=page_id: show(p), selected=lambda p=page_id: page() == p)
                 for page_id, page_label in group]
        if len(icons) % 2:
            icons.append(Spacer(CELL, CELL))     # an odd group keeps the two columns
        blocks += [GroupLabel(label, tint), Grid(icons, columns=2, gap=GAP)]
    pages = []
    for page_id, _page_label in PAGES:
        spec = specs[page_id]
        heading = page_header(a, spec.title, page_id, spec.switch, spec.on)
        note = TextBlock(lambda p=page_id, s=spec.scaled: note_lines(p, s), size=8.5, width=PAGE_WIDTH)
        pages.append(Column([heading, *spec.rows, note], gap=GAP + 2.0, visible=lambda p=page_id: page() == p))
    content = Row([Column(blocks, gap=GAP), Column(pages, gap=0.0)], gap=10.0, align='top')

    def title():                 # the modifiers are the active tool's own
        try:
            return f"Modifiers: {a.registry.get(a.active_tool()).label}"
        except Exception:
            return "Modifiers"
    return WindowGroup(title, content, tint=TINT_MODIFIERS, painter=paint_modifiers, title_indent=TITLE_INDENT)
