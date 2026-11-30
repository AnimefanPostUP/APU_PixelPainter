"""FX layers in the pen UI: the **FX window** (``fx``, opened with the *FX* button at the
bottom of the Layers window) -- every filter of ``model/layer_fx.py`` by category, each
category a foldout (its icon and color, ``metrics.FX_TINTS``) with its filters in two
columns; tap one: a new FX layer above the active layer, drag one into the Layers list:
the FX layer lands where the line shows (onto a pixel layer's row: only on that layer) --
and the **FX Settings window** (``fxsettings``): the active FX layer's settings, built
from the filter's parameters --

* a number: a slider (one undo step when it is let go);
* a switch: a button that stays pressed while on; a choice: a row of buttons;
* a color: its swatch -- tap it to take the brush color;
* a palette (Quantize): its colors and *Use Active Palette*;
* a curve (Gradation Curves): its preview -- tap it to edit it in the ``curve_fx`` window;

and below them *Apply Only to Layer Below* (the FX becomes a child of the pixel layer right
below it and filters only that layer; on a layer: *Apply to All Below*) and *Reset* (the
filter's defaults). The window opens from an FX row's settings button (where
other layers have their padlock) and from the row's *...* menu; it always shows the active
layer -- choose another FX layer and it follows.
"""

from ...kit import Column, Grid, Label, Rect, Row, Slider, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ..metrics import FX_TINTS, TINT_FX
from ..style import PenButton, PlainGroup, fmt_percent, fmt_px
from ..icons.layers import icon_fx, icon_fx_category, icon_hook
from ..widgets.drag import PayloadDrag
from ....model import layer_fx
from ....model.text import fit
from .custom_brushes import FoldoutGroup
from .parts import TITLE_INDENT, WindowGroup

FX_KEY = 'LAYERS_FX_'          # + an FX id: the FX window's entries
FOLD_KEY = 'FX_FOLD_'          # + a category id: the FX window's foldouts
PARAM_KEY = 'FXSET_'           # + FX id + '_' + parameter: the settings' controls
CURVE_WINDOW = 'curve_fx'      # the curve window of a Curves FX layer
CLOSED_STATE = 'pen_fx_closed'
ENTRY_W = 128.0
ENTRY_H = 28.0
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
        if param.kind == 'CURVE':
            bar = getattr(a, 'bar', None)
            curve = lambda k=param.key: self._value(k, layer_fx.LINEAR_CURVE)
            shown = lambda: bool(getattr(a, 'panel_open', lambda _n: False)(CURVE_WINDOW))
            return PenButton(lambda: "Close Curve" if shown() else "Edit Curve", painter=curve_painter(curve, tint),
                             layout='row', size=(WIDTH, 40.0), font_size=9.0, key=key, tint=tint, selected=shown,
                             on_click=lambda: bar.toggle_window(CURVE_WINDOW) if bar is not None else None)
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


def curve_painter(points, tint):
    """A painter: the curve ``points()`` in a small box (the Curves FX's Edit button)."""
    from .curve import paint_curve_preview

    def paint(dc, x, y, size, alpha):
        box = size * 0.9
        draw.rect_outline(Rect.from_center(x, y, box * 1.2, box), with_alpha(dc.theme.text_muted, 0.6 * alpha),
                          max(1.0, dc.theme.px(1.0)))
        paint_curve_preview('tone', points(), tint, frame=False)(dc, x, y, box * 1.05, alpha)
    return paint


class FxEntry(PayloadDrag, PenButton):
    """A filter of the FX window: tap -- a new FX layer above the active layer; drag it into
    the Layers list -- the payload ``('fx', fx id, None)``, dropped where the line shows."""

    draggable = True

    def __init__(self, library, fx, **kwargs):
        super().__init__(fx.label, painter=icon_fx_category(fx.category), layout='row', size=(ENTRY_W, ENTRY_H),
                         font_size=9.0, key=f"{FX_KEY}{fx.id}", tint=category_tint(fx.category),
                         tint_amount=0.3, on_click=lambda: library.add(fx.id), **kwargs)
        self.bar = library.bar
        self.fx = fx

    def drag_payload(self):
        return 'fx', self.fx.id, None


class FxLibrary:
    """The FX window's content (``self.content``): a foldout per category, its filters in
    two columns. Folded categories: the state ``pen_fx_closed``."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        hint = TextBlock(["Tap: add above the active layer.", "Drag into the Layers list: add it there."],
                         size=8.5, width=2 * ENTRY_W + 4.0)
        groups = []
        for cat, title in layer_fx.CATEGORIES:
            entries = [FxEntry(self, fx) for fx in layer_fx.CATALOG if fx.category == cat]
            tint = category_tint(cat)
            groups.append(FoldoutGroup(title, Grid(entries, columns=2, gap=4.0, align='left'),
                                       lambda c=cat: self.is_open(c), lambda c=cat: self.toggle(c),
                                       painter=icon_fx_category(cat), tint=tint, width=2 * ENTRY_W + 24.0,
                                       key=f"{FOLD_KEY}{cat}"))
        self.content = Column([hint, *groups], gap=6.0)

    def _closed(self):
        value = self.a.get_state(CLOSED_STATE)
        return set(value) if isinstance(value, (list, tuple, set)) else set()

    def is_open(self, cat):
        return cat not in self._closed()

    def toggle(self, cat):
        closed = self._closed() ^ {cat}
        self.a.set_state(CLOSED_STATE, tuple(c for c, _t in layer_fx.CATEGORIES if c in closed))
        relayout = getattr(self.bar, '_relayout', None)
        if relayout is not None:
            relayout()

    def add(self, fx_id):
        self.a.layer_run(f'FX_{fx_id}')


def build_fx_library_window(bar):
    """The FX window's content (a WindowGroup)."""
    return WindowGroup("FX", bar.fx_library.content, tint=TINT_FX, painter=icon_fx, title_indent=TITLE_INDENT)


def draw_fx_drag(fx_id, x, y, theme):
    """A filter carried from the FX window: its category's icon on a plate in its color, its
    name above. Returns ``(cx, cy, r)`` of the plate."""
    from ..widgets.tool_slots import _PlainDC
    cat = layer_fx.category(fx_id)
    r = theme.px(14.0)
    cx, cy = x, y + r * 1.6      # above the pen tip, so it stays visible
    tint = category_tint(cat)
    draw.circle(cx, cy, r, (tint[0] * 0.55, tint[1] * 0.55, tint[2] * 0.55, 0.95), rim=theme.edge_for(theme.surface))
    icon_fx_category(cat)(_PlainDC(theme), cx, cy, r * 1.5, 1.0)
    size = theme.px(9.0)
    draw.text_centered(layer_fx.label(fx_id), cx, cy + r + size, size, with_alpha(theme.text, 0.95), theme.font_id)
    return cx, cy, r
