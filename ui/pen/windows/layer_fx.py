"""FX layers in the pen UI: the *FX Layer* popup of the Layers window (every filter of
``model/layer_fx.py``, by category -- each with its icon and color, ``metrics.FX_TINTS``)
and the **FX Settings window** (``fxsettings``): the active FX layer's settings, built
from the filter's parameters --

* a number: a slider (one undo step when it is let go);
* a switch: a button that stays pressed while on; a choice: a row of buttons;
* a color: its swatch -- tap it to take the brush color;
* a palette (Quantize): its colors and *Use Active Palette*;

and below them *Apply Only to Layer Below* (the FX becomes a child of the pixel layer right
below it and filters only that layer; on a layer: *Apply to All Below*) and *Reset* (the
filter's defaults). The window opens from an FX row's settings button (where
other layers have their padlock) and from the row's *...* menu; it always shows the active
layer -- choose another FX layer and it follows.
"""

from ...kit import Column, Label, Rect, Row, Slider, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ..metrics import FX_TINTS, TINT_FX
from ..style import PenButton, PenFlyoutButton, PenPanel, PlainGroup, fmt_percent, fmt_px
from ..icons.layers import icon_fx, icon_fx_category, icon_hook
from ....model import layer_fx
from ....model.text import fit
from .parts import TITLE_INDENT, WindowGroup

FX_KEY = 'LAYERS_FX_'          # + an FX id: the FX popup's entries
PARAM_KEY = 'FXSET_'           # + FX id + '_' + parameter: the settings' controls
ENTRY_W = 138.0
WIDTH = 264.0
LABEL_W = 64.0


def _fmt(param):
    if param.fmt == 'PERCENT':
        return fmt_percent
    if param.fmt == 'SIGNED':
        return lambda v: f"{v * 100:+.0f}%"
    if param.fmt == 'DEGREES':
        return lambda v: f"{v:+.0f}°"
    if param.fmt == 'PX':
        return fmt_px
    if param.kind == 'INT':
        return lambda v: f"{int(round(v))}"
    return lambda v: f"{v:.2f}"


def category_tint(category):
    return FX_TINTS.get(category, TINT_FX)


def swatch(color):
    """A painter: the color ``color()`` as a small square."""
    def paint(dc, x, y, size, alpha):
        rgb = color()
        if rgb is None:
            return
        s = size * 0.34
        box = Rect(x - s, y - s, x + s, y + s)
        draw.rect(box, (rgb[0], rgb[1], rgb[2], alpha))
        draw.rect_outline(box, with_alpha(dc.theme.text, 0.7 * alpha), max(1.0, dc.theme.px(1.0)))
    return paint


def palette_strip(colors):
    """A painter: up to 24 colors side by side."""
    def paint(dc, x, y, size, alpha):
        items = list(colors() or ())[:24]
        if not items:
            return
        w = size * 5.0 / max(1, len(items))
        x0 = x - size * 2.5
        for k, rgb in enumerate(items):
            draw.rect(Rect(x0 + k * w, y - size * 0.3, x0 + (k + 1) * w, y + size * 0.3),
                      (rgb[0], rgb[1], rgb[2], alpha))
    return paint


class CategoryBadge(Widget):
    """An FX category's icon on a plate in its color (the FX popup's column heads)."""

    def __init__(self, category, size=22.0, **kwargs):
        super().__init__(**kwargs)
        self.category = category
        self.size = size

    def measure(self, theme):
        return theme.px(self.size), theme.px(self.size)

    def draw_self(self, dc):
        r = self.rect
        tint = category_tint(self.category)
        draw.rounded_rect(r, r.height * 0.3, with_alpha((*tint, 1.0), 0.55 * dc.alpha))
        icon_fx_category(self.category)(dc, r.cx, r.cy, r.width, dc.alpha)


class FxSettings:
    """The FX Settings window's content (``self.content``): the active FX layer's settings."""

    def __init__(self, a):
        self.a = a
        header = TextBlock(lambda: self._header(), size=9.0, width=WIDTH)
        columns = [self._controls(fx) for fx in layer_fx.CATALOG]
        hook = PenButton(lambda: "Apply to All Below" if self._on_layer() else "Apply Only to Layer Below",
                         painter=icon_hook, layout='row', size=(WIDTH, 26.0), font_size=9.0,
                         key='FXSET_HOOK', tint=self._tint, selected=self._on_layer, enabled=self._can_attach,
                         on_click=lambda: a.layer_run('HOOK'))
        reset = PenButton("Reset to Defaults", layout='row', size=(WIDTH, 24.0), font_size=9.0, key='FXSET_RESET',
                          on_click=lambda: a.layer_fx_reset())
        settings = PlainGroup(lambda: layer_fx.category_label(layer_fx.category(self._fx_id())),
                              Column([*columns, hook, reset], gap=4.0),
                              painter=icon_fx_category(lambda: layer_fx.category(self._fx_id())), width=WIDTH + 20.0,
                              visible=self._active_fx)
        self.content = Column([header, settings], gap=6.0)

    # ---- the active FX layer -----------------------------------------------------------------

    def _layer(self):
        return self.a.layer(self.a.layer_active())

    def _fx_id(self):
        layer = self._layer()
        return layer.fx if layer is not None and layer.is_fx else None

    def _active_fx(self):
        return self._fx_id() is not None

    def _tint(self):
        return category_tint(layer_fx.category(self._fx_id()))

    def _on_layer(self):
        """The active FX layer is a child of a pixel layer (filters only that one)."""
        stack = self.a.layer_stack()
        return stack is not None and stack.layers and stack.owner(stack.active) is not None

    def _can_attach(self):
        stack = self.a.layer_stack()
        return stack is not None and bool(stack.layers) and stack.can_attach(stack.active)

    def _header(self):
        layer = self._layer()
        if layer is None:
            return ["No layers: Layers > New > FX Layer adds one."]
        if not layer.is_fx:
            return [f"'{fit(layer.name, 28)}' is no FX layer.",
                    "Tap an FX layer's settings button in the Layers list."]
        fx = layer_fx.get(layer.fx)
        lines = [f"{fit(layer.name, 30)}: {fx.label if fx else layer.fx}"]
        if fx is not None:
            lines.append(fx.description)
        stack = self.a.layer_stack()
        owner = stack.owner(stack.active) if stack is not None else None
        if owner is not None:
            lines.append(f"Filters only '{fit(stack.layers[owner].name, 24)}' (on that layer)")
        else:
            lines.append("Filters every layer below it")
        return lines

    # ---- controls ----------------------------------------------------------------------------

    def _controls(self, fx):
        rows = [self._control(fx, p) for p in fx.params]
        if not rows:
            rows = [TextBlock(["No settings: opacity, mode and mask (Layers window)", "set how much it shows."],
                              size=8.5, width=WIDTH)]
        return Column(rows, gap=4.0, visible=lambda f=fx.id: self._fx_id() == f)

    def _value(self, key, default=None):
        value = self.a.layer_fx_value(key)
        return default if value is None else value

    def _control(self, fx, param):
        a = self.a
        tint = category_tint(fx.category)
        key = f"{PARAM_KEY}{fx.id}_{param.key.upper()}"
        if param.kind in ('FLOAT', 'INT'):
            return Slider(param.label, lambda k=param.key, d=param.default: self._value(k, d),
                          lambda v, k=param.key: a.set_layer_fx_value(k, v, push=False),
                          value_range=(param.lo, param.hi), step=1 if param.kind == 'INT' else None,
                          fmt=_fmt(param), size=(WIDTH, 22.0), corner=11.0, radial=False,
                          fill_color=(*tint, 1.0), on_end=lambda: a.end_layer_fx_value(), key=key)
        if param.kind == 'BOOL':
            return PenButton(param.label, layout='row', size=(WIDTH, 24.0), font_size=9.0, key=key, tint=tint,
                             selected=lambda k=param.key: bool(self._value(k, False)),
                             on_click=lambda k=param.key: a.set_layer_fx_value(k, not self._value(k, False)))
        if param.kind == 'ENUM':
            w = (WIDTH - LABEL_W - 4.0 * len(param.items)) / max(1, len(param.items))
            buttons = [PenButton(label, layout='row', size=(w, 24.0), font_size=9.0, key=f"{key}_{item}", tint=tint,
                                 selected=lambda k=param.key, i=item: self._value(k) == i,
                                 on_click=lambda k=param.key, i=item: a.set_layer_fx_value(k, i))
                       for item, label in param.items]
            return Row([TextBlock([param.label], size=9.0, width=LABEL_W), *buttons], gap=4.0)
        if param.kind == 'COLOR':
            color = lambda k=param.key, d=param.default: tuple(self._value(k, d))
            return PenButton(f"{param.label}: tap for the brush color", painter=swatch(color),
                             layout='row', size=(WIDTH, 24.0), font_size=9.0, key=key,
                             on_click=lambda k=param.key: a.layer_fx_brush_color(k))
        if param.kind == 'PALETTE':
            colors = lambda k=param.key: self._value(k, ())
            strip = PenButton(lambda k=param.key: f"{len(self._value(k, ()))} colors" if self._value(k, ())
                              else "No colors yet", painter=palette_strip(colors), layout='row',
                              size=(WIDTH, 24.0), font_size=9.0, key=f"{key}_SHOW", enabled=lambda: False)
            use = PenButton("Use Active Palette", layout='row', size=(WIDTH, 24.0), font_size=9.0, key=key, tint=tint,
                            on_click=lambda k=param.key: a.layer_fx_use_palette(k))
            return Column([strip, use], gap=4.0)
        return Label(param.label, size=9.0)


def build_fx_window(bar):
    """The FX Settings window's content (a WindowGroup)."""
    return WindowGroup("FX Settings", bar.fx_settings.content, tint=TINT_FX, painter=icon_fx,
                       title_indent=TITLE_INDENT)


def build_fx_flyout(menu):
    """The FX Layer popup: the filters by category (Color, Tone, Pixel Art / Detail, Edges),
    each category under its icon in its color."""
    def entry(fx):
        def run():
            menu.bar.close_flyout()
            menu.a.layer_run(f'FX_{fx.id}')
        return PenFlyoutButton(fx.label, painter=icon_fx_category(fx.category), layout='row', size=(ENTRY_W, 26.0),
                               font_size=9.0, key=f"{FX_KEY}{fx.id}", tint=category_tint(fx.category),
                               tint_amount=0.3, on_click=run)

    def column(cat, title):
        tint = category_tint(cat)
        head = Row([CategoryBadge(cat), Label(title, size=10.0, color=(*tint, 1.0))], gap=4.0)
        return Column([head] + [entry(fx) for fx in layer_fx.CATALOG if fx.category == cat], gap=3.0)

    cats = [column(cat, title) for cat, title in layer_fx.CATEGORIES]
    body = Column([Row(cats[:3], gap=8.0, align='top'), Row(cats[3:], gap=8.0, align='top')], gap=8.0)
    panel = PenPanel(body, title="FX Layer", padding=8.0)
    panel.below_opener = True
    return panel
