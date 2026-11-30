"""The Layers window's FX parts: the *FX Layer* popup (every filter of ``model/layer_fx.py``,
Adjust and Filter columns) and the active FX layer's settings, built from the filters'
parameters:

* a number: a slider (one undo step when it is let go);
* a switch: a button that stays pressed while on; a choice: a row of buttons;
* a color: its swatch -- tap it to take the brush color;
* a palette (Quantize): its colors and *Use Active Palette*.

Every filter's controls are built once; only the active filter's are shown.
"""

from ...kit import Column, Label, Rect, Row, Slider, TextBlock
from ...kit import draw
from ...kit.theme import with_alpha
from ..style import PenButton, PenFlyoutButton, PenPanel, PlainGroup, fmt_percent, fmt_px
from ..icons.layers import icon_fx
from ....model import layer_fx
from .layer_list import INNER, PAGE_WIDTH

FX_KEY = 'LAYERS_FX_'          # + an FX id: the FX popup's entries
PARAM_KEY = 'LAYERS_FXP_'      # + FX id + '_' + parameter: the settings' controls
ENTRY_W = 150.0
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


class FxSettings:
    """The active FX layer's settings (``self.group``, visible while an FX layer is active)."""

    def __init__(self, menu):
        self.menu = menu
        a = self.a = menu.a
        columns = [self._controls(fx) for fx in layer_fx.CATALOG]
        hint = TextBlock(lambda: [self._description()], size=8.5, width=INNER)
        self.group = PlainGroup(lambda: f"FX: {layer_fx.label(self._fx_id())}", Column([hint, *columns], gap=4.0),
                                painter=icon_fx, width=PAGE_WIDTH, visible=self._active_fx)

    def _layer(self):
        return self.a.layer(self.a.layer_active())

    def _fx_id(self):
        layer = self._layer()
        return layer.fx if layer is not None and layer.is_fx else None

    def _active_fx(self):
        return self._fx_id() is not None

    def _description(self):
        fx = layer_fx.get(self._fx_id())
        return fx.description if fx is not None else ""

    def _controls(self, fx):
        rows = [self._control(fx, p) for p in fx.params]
        if not rows:
            rows = [TextBlock(["No settings: opacity, mode and mask set how much it shows."], size=8.5,
                              width=INNER)]
        return Column(rows, gap=4.0, visible=lambda f=fx.id: self._fx_id() == f)

    def _value(self, key, default=None):
        value = self.a.layer_fx_value(key)
        return default if value is None else value

    def _control(self, fx, param):
        a = self.a
        key = f"{PARAM_KEY}{fx.id}_{param.key.upper()}"
        if param.kind in ('FLOAT', 'INT'):
            return Slider(param.label, lambda k=param.key, d=param.default: self._value(k, d),
                          lambda v, k=param.key: a.set_layer_fx_value(k, v, push=False),
                          value_range=(param.lo, param.hi), step=1 if param.kind == 'INT' else None,
                          fmt=_fmt(param), size=(INNER, 22.0), corner=11.0, radial=False,
                          on_end=lambda: a.end_layer_fx_value(), key=key)
        if param.kind == 'BOOL':
            return PenButton(param.label, layout='row', size=(INNER, 24.0), font_size=9.0, key=key,
                             selected=lambda k=param.key: bool(self._value(k, False)),
                             on_click=lambda k=param.key: a.set_layer_fx_value(k, not self._value(k, False)))
        if param.kind == 'ENUM':
            w = (INNER - LABEL_W - 4.0 * len(param.items)) / max(1, len(param.items))
            buttons = [PenButton(label, layout='row', size=(w, 24.0), font_size=9.0, key=f"{key}_{item}",
                                 selected=lambda k=param.key, i=item: self._value(k) == i,
                                 on_click=lambda k=param.key, i=item: a.set_layer_fx_value(k, i))
                       for item, label in param.items]
            return Row([TextBlock([param.label], size=9.0, width=LABEL_W), *buttons], gap=4.0)
        if param.kind == 'COLOR':
            color = lambda k=param.key, d=param.default: tuple(self._value(k, d))
            return PenButton(lambda p=param: f"{p.label}: tap for the brush color", painter=swatch(color),
                             layout='row', size=(INNER, 24.0), font_size=9.0, key=key,
                             on_click=lambda k=param.key: a.layer_fx_brush_color(k))
        if param.kind == 'PALETTE':
            colors = lambda k=param.key: self._value(k, ())
            strip = PenButton(lambda k=param.key: f"{len(self._value(k, ()))} colors" if self._value(k, ())
                              else "No colors yet", painter=palette_strip(colors), layout='row',
                              size=(INNER, 24.0), font_size=9.0, key=f"{key}_SHOW", enabled=lambda: False)
            use = PenButton("Use Active Palette", layout='row', size=(INNER, 24.0), font_size=9.0, key=key,
                            on_click=lambda k=param.key: a.layer_fx_use_palette(k))
            return Column([strip, use], gap=4.0)
        return Label(param.label, size=9.0)


def build_fx_flyout(menu):
    """The FX Layer popup: every filter, Adjust and Filter side by side."""
    def entry(fx):
        def run():
            menu.bar.close_flyout()
            menu.a.layer_run(f'FX_{fx.id}')
        return PenFlyoutButton(fx.label, painter=icon_fx, layout='row', size=(ENTRY_W, 26.0), font_size=9.0,
                               key=f"{FX_KEY}{fx.id}", on_click=run)

    columns = [Column([Label(title, size=10.0)] + [entry(fx) for fx in layer_fx.CATALOG if fx.category == cat],
                      gap=3.0) for cat, title in layer_fx.CATEGORIES]
    panel = PenPanel(Row(columns, gap=8.0, align='top'), title="FX Layer", padding=8.0)
    panel.below_opener = True
    return panel
