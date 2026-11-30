"""The Gradient window: a gradient editor like a graphics program's color ramp, for anything
that paints with a gradient (:class:`GradientTarget`; today Edge Color, the active tool's).

Three sections:

* the gradient: Flip, the chosen point ("2/3"), the well ('+': drag a new stop out of it onto
  the bar) and the trash (drop a marker into it to remove it, two stay at least); the bar --
  the gradient over a checkerboard (alpha), under it a marker per color stop: press one to
  choose it and drag it along; how the chosen stop goes on to the next (a dropdown: Linear /
  Ease / Smooth / Constant) and the midpoint (where the mix is half way);
* the chosen point: where its color comes from (a dropdown: the stamp's color, the other
  button's, the primary / secondary / tertiary color, or a fixed one), the color field and
  *Edit* (the stop becomes custom, its color goes on the main color and the color wheel then
  edits the stop; choosing another custom stop goes on editing that one; *Exit*, choosing a
  stop that is not custom or closing the window puts the old main color back), the color space (RGB / HSV); the position (a number, percent) and the alpha;
* presets: the built-ins and the user's, kept in ``gradient_presets.json`` for every
  project (``utils/gradient_library.py``): tap one to use it, *Save as Preset*, *Delete*.

Model: ``model/gradient_ramp.py``.
"""

from ...kit import MENU, Column, Grid, Rect, Row, Slider, TextBlock, TextField, Widget
from ...kit import draw
from ...kit.theme import mix, with_alpha
from ..style import DANGER, DangerButton, PenButton, PenFlyoutButton, PenPanel
from ..widgets.segmented import Segmented
from .parts import TITLE_INDENT, WindowGroup
from ....model import gradient_ramp as gr
from ....utils import gradient_library

W = 280.0
BAR_H = 26.0
MARKER_H = 16.0
BUTTON_H = 24.0
SLIDER_H = 22.0
GAP = 4.0
TRAY_W = 30.0                 # the well and the trash, above the bar
PRESET_SLOTS = 18
PRESET_COLUMNS = 6
PRESET_H = 18.0
SOURCE_NAMES = {'STAMP': "Stamp", 'OTHER': "Other Button", 'PRIMARY': "Primary", 'SECONDARY': "Secondary",
                'TERTIARY': "Tertiary", 'FIXED': "Custom"}
TINT_GRADIENT = (0.95, 0.75, 0.40)
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
CHECKER = ((0.32, 0.32, 0.32), (0.22, 0.22, 0.22))


class GradientTarget:
    """What the Gradient window edits: ``title()``, ``ramp()`` / ``set_ramp(ramp)``, and the
    colors its stops' sources show as in the preview (``colors()``: ``{source: rgb}``)."""

    def __init__(self, name, *, title, ramp, set_ramp, colors, tint=TINT_GRADIENT):
        self.name = name
        self.title = title
        self.ramp = ramp
        self.set_ramp = set_ramp
        self.colors = colors
        self.tint = tint


def draw_ramp(rect, ramp, colors, alpha, steps=48, checker=True):
    """``ramp`` across ``rect`` (over a checkerboard: its alpha shows)."""
    if checker:
        cell = rect.height * 0.5
        n = max(1, int(rect.width // max(1.0, cell)) + 1)
        for i in range(n):
            for j in range(2):
                x0 = rect.x0 + i * cell
                draw.rect(Rect(x0, rect.y0 + j * cell, min(rect.x1, x0 + cell), rect.y0 + (j + 1) * cell),
                          (*CHECKER[(i + j) % 2], alpha))
    for i in range(steps):
        rgb, a = gr.sample(ramp, (i + 0.5) / steps, colors)
        draw.rect(Rect(rect.x0 + rect.width * i / steps, rect.y0, rect.x0 + rect.width * (i + 1) / steps + 0.5,
                       rect.y1), (*rgb, a * alpha))


class Divider(Widget):
    """A thin line across the window between its sections (``space``: unscaled px above and
    below it)."""

    def __init__(self, width=W, space=6.0, **kwargs):
        super().__init__(**kwargs)
        self.width = width
        self.space = space

    def measure(self, theme):
        return theme.px(self.width), theme.px(self.space * 2.0 + 1.0)

    def draw_self(self, dc):
        r = self.rect
        draw.rect(Rect(r.x0, r.cy - 0.5, r.x1, r.cy + 0.5), with_alpha(dc.theme.border, 0.9 * dc.alpha))


class TrayField(Widget):
    """The well ('+': drag a new stop out of it onto the bar) or the trash (drop a marker into
    it), above the bar. A drag begun in the well is the bar's (:meth:`RampBar.begin_new`)."""

    interactive = True

    def __init__(self, ramp_bar, kind, size=(TRAY_W, BUTTON_H), **kwargs):
        super().__init__(**kwargs)
        self.ramp_bar = ramp_bar
        self.kind = kind
        self.size = size
        self.draggable = kind == 'WELL'

    def measure(self, theme):
        return theme.px(self.size[0]), theme.px(self.size[1])

    def drag_begin(self, x, y):
        self.ramp_bar.begin_new()

    def drag_update(self, x, y):
        self.ramp_bar.drag_update(x, y)

    def drag_end(self, x, y, cancelled=False):
        self.ramp_bar.drag_end(x, y, cancelled)

    def draw_self(self, dc):
        theme = dc.theme
        bar = self.ramp_bar
        r = self.rect
        radius = min(theme.px(5.0), r.height * 0.3)
        alpha = dc.alpha
        if self.kind == 'WELL':
            full = len(bar.window.ramp().stops) >= gr.MAX_STOPS
            plate = mix(theme.surface_dark, theme.accent, 0.35) if (bar._new or dc.hot is self) else theme.surface_dark
            a = alpha * (0.35 if full else 1.0)
            draw.rounded_rect(r, radius, with_alpha(plate, a), rim=theme.edge_for(plate, a))
            s = min(r.width, r.height) * 0.26
            draw.rect(Rect.from_center(r.cx, r.cy, s * 2.0, s * 2.0), with_alpha(theme.text, a))
            plus, ink, width = s * 0.6, (0.1, 0.1, 0.1, a), max(1.0, theme.px(1.2))
            draw.polyline([(r.cx - plus, r.cy), (r.cx + plus, r.cy)], ink, width)
            draw.polyline([(r.cx, r.cy - plus), (r.cx, r.cy + plus)], ink, width)
            return
        can_drop = bar._drag is not None and not bar._new and len(bar.window.ramp().stops) > 2
        fill = mix(theme.surface_dark, DANGER, 0.75 if bar._removing else (0.3 if can_drop else 0.12))
        draw.rounded_rect(r, radius, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if can_drop:
            draw.rounded_rect_outline(r, radius, with_alpha(DANGER, alpha), width=theme.px(1.5))
        s = min(r.width, r.height) * 0.24
        cx, cy = r.cx, r.cy
        glyph = with_alpha(mix(theme.text, DANGER, 0.35), alpha)
        lift = s * 0.35 if can_drop else 0.0     # the lid opens
        draw.rect(Rect(cx - s * 0.7, cy - s, cx + s * 0.7, cy + s * 0.55), glyph)
        draw.rect(Rect(cx - s, cy + s * 0.7 + lift, cx + s, cy + s * 0.9 + lift), glyph)
        draw.rect(Rect(cx - s * 0.3, cy + s * 0.9 + lift, cx + s * 0.3, cy + s * 1.1 + lift), glyph)


class RampBar(Widget):
    """The bar and its stop markers (see the module doc); the well and the trash above it
    (``well_field`` / ``trash_field``, :class:`TrayField`)."""

    interactive = True
    draggable = True

    def __init__(self, window, **kwargs):
        super().__init__(**kwargs)
        self.window = window
        self._drag = None          # the stop index being moved
        self._removing = False
        self._new = False          # a new stop dragged out of the well
        self._original = None
        self._scale = 1.0
        self.well_field = TrayField(self, 'WELL', key='GRADIENT_WELL')
        self.trash_field = TrayField(self, 'TRASH', key='GRADIENT_TRASH')

    @property
    def well(self):
        return self.well_field.rect

    @property
    def trash(self):
        return self.trash_field.rect

    def measure(self, theme):
        self._scale = theme.scale
        return theme.px(W), theme.px(BAR_H + MARKER_H)

    def _bar(self):
        r = self.rect
        return Rect(r.x0, r.y1 - r.height * BAR_H / (BAR_H + MARKER_H), r.x1, r.y1)

    def _x_of(self, position):
        bar = self._bar()
        return bar.x0 + bar.width * position

    def _position_at(self, x):
        bar = self._bar()
        return max(0.0, min(1.0, (x - bar.x0) / max(1.0, bar.width)))

    def _over_bar(self, x, y):
        return self.rect.expand(10.0 * self._scale).contains(x, y)

    def _marker_at(self, x, y):
        ramp = self.window.ramp()
        reach = 8.0 * self._scale
        best = None
        for i, stop in enumerate(ramp.stops):
            d = abs(self._x_of(stop.position) - x)
            if d <= reach and (best is None or d < best[0]):
                best = (d, i)
        return None if best is None else best[1]

    def begin_new(self):
        """A drag out of the well: a new stop once it is over the bar."""
        self._original = self.window.ramp()
        self._drag, self._removing = None, False
        self._new = len(self._original.stops) < gr.MAX_STOPS

    def drag_begin(self, x, y):
        self._original = self.window.ramp()
        self._drag, self._removing, self._new = None, False, False
        index = self._marker_at(x, y)
        if index is not None:
            self.window.select(index)
        self._drag = index

    def drag_update(self, x, y):
        if self._new:
            if self._over_bar(x, y):
                if self._drag is None:
                    self._drag = self.window.add_stop(self._position_at(x))
                else:
                    self._drag = self.window.move_stop(self._drag, self._position_at(x))
            elif self._drag is not None:            # out again: not added
                self.window.restore(self._original)
                self._drag = None
            return
        if self._drag is None:
            return
        self._removing = self.trash.expand(4.0 * self._scale).contains(x, y) and \
            len(self.window.ramp().stops) > 2
        if not self._removing:
            self._drag = self.window.move_stop(self._drag, self._position_at(x))

    def drag_end(self, x, y, cancelled=False):
        if cancelled and self._original is not None:
            self.window.restore(self._original)
        elif self._drag is not None and self._removing:
            self.window.delete_stop(self._drag)
        self._drag, self._removing, self._new, self._original = None, False, False, None

    def draw_self(self, dc):
        self.window.sync()                 # Edit: the main color goes into the stop
        theme = dc.theme
        ramp, colors = self.window.ramp(), self.window.target.colors()
        bar = self._bar()
        draw_ramp(bar, ramp, colors, dc.alpha)
        draw.rect_outline(bar, with_alpha(theme.border, dc.alpha), width=1.0)
        size = theme.px(MARKER_H) * 0.75
        chosen = self.window.selected()
        for i, stop in enumerate(ramp.stops):
            cx = self._x_of(stop.position)
            top = bar.y0
            faded = 0.35 if (self._removing and i == self._drag) else 1.0
            a = dc.alpha * faded
            draw.triangle((cx, top), (cx - size * 0.45, top - size * 0.5), (cx + size * 0.45, top - size * 0.5),
                          with_alpha(theme.text if i == chosen else theme.text_muted, a))
            box = Rect.from_center(cx, top - size * 0.95, size * 0.8, size * 0.8)
            rgb = gr.stop_rgb(stop, colors)
            draw.rect(box, (*rgb, a))
            edging = theme.accent if i == chosen else theme.border
            if i == chosen and self.window.editing():
                edging = (1.0, 1.0, 1.0, 1.0)
            draw.rect_outline(box, with_alpha(edging, a), width=theme.px(2.0 if i == chosen else 1.0))


class PresetButton(PenButton):
    """A preset: just its gradient, a rounded tile (no frame); outlined while hovered / chosen."""

    def __init__(self, window, k, **kwargs):
        super().__init__("", layout='icon', **kwargs)
        self.window = window
        self.k = k

    visible = property(lambda self: self.window._entry(self.k) is not None, lambda self, value: None)

    def draw_frame(self, dc, rect, fill, border, alpha):
        entry = self.window._entry(self.k)
        if entry is None:
            return
        theme = dc.theme
        ramp, colors = entry[1], self.window.target.colors()
        radius = min(theme.px(5.0), rect.height * 0.3)
        back = CHECKER[1]

        def color_at(fx, fy):
            rgb, a = gr.sample(ramp, fx, colors)
            return (*(c * a + b * (1.0 - a) for c, b in zip(rgb, back)), alpha)
        draw.rounded_grid(rect, radius, color_at, 16, 1)
        if self.is_selected:
            draw.rounded_rect_outline(rect, radius, with_alpha(theme.accent, alpha), width=theme.px(2.0))
        elif dc.hot is self:
            draw.rounded_rect_outline(rect, radius, with_alpha(theme.text, 0.8 * alpha), width=theme.px(1.5))


class GradientWindow:
    """The window's body (``content``) for a :class:`GradientTarget`; ``flyouts``: the
    dropdowns (the source, the blend to the next point -- popups of the menu layer)."""

    def __init__(self, bar, target):
        self.bar = bar
        self.target = target
        self._selected = 0
        self._edit = None            # Edit: the main color before (put back on Exit)
        self.preset_name = None
        t = target

        def slider(key, label, get, set_value, lo, hi, fmt, width, enabled=True):
            return Slider(label, get, set_value, value_range=(lo, hi), fmt=fmt, size=(width, SLIDER_H),
                          corner=SLIDER_H * 0.5, fill_color=(*t.tint, 1.0), font_size=9.0, enabled=enabled, key=key)

        percent = lambda v: f"{v * 100:.0f}%"
        has_next = lambda: self.selected() < len(self.ramp().stops) - 1
        left_w = 96.0                          # the dropdowns / "Position %" + its field
        right_w = W - left_w - GAP             # Mid and Alpha

        # ---- section 1: Flip, k/n, the well and the trash; the bar; to the next point ------
        self.ramp_bar = RampBar(self, key='GRADIENT_BAR')
        flip = PenButton("", painter=paint_flip_icon, icon_only=True, size=(TRAY_W, BUTTON_H), key='GRADIENT_FLIP',
                         tint=t.tint, on_click=self.flip)
        count = TextBlock(lambda: [f"{self.selected() + 1}/{len(self.ramp().stops)}"], size=10.0,
                          width=W - 3 * TRAY_W - 3 * GAP, color=TEXT_COLOR)
        head = Row([flip, count, self.ramp_bar.well_field, self.ramp_bar.trash_field], gap=GAP)

        self.interp_flyout, interp = self._dropdown(
            "To the Next Point", 'GRADIENT_INTERP', [(i, label) for i, label, _d in gr.INTERPS],
            lambda: self.stop().interp, lambda i: self.change(interp=i), left_w, enabled=has_next,
            label=lambda: dict((i, l) for i, l, _d in gr.INTERPS).get(self.stop().interp, "?"))
        mid = slider('GRADIENT_MID', "Midpoint", lambda: self.stop().mid, lambda v: self.change(mid=float(v)),
                     *gr.MID_RANGE, percent, right_w,
                     enabled=lambda: has_next() and self.stop().interp != 'CONSTANT')
        next_row = Row([interp, mid], gap=GAP)

        # ---- section 2: the chosen point's color, position and alpha -----------------------
        self.source_flyout, source = self._dropdown(
            "Its Color", 'GRADIENT_SOURCE', [(s, SOURCE_NAMES[s]) for s, _l, _d in gr.SOURCES],
            lambda: self.stop().source, self.set_source, left_w,
            label=lambda: SOURCE_NAMES.get(self.stop().source, "?"))

        def paint_swatch(dc, x, y, size, alpha):
            rgb = gr.stop_rgb(self.stop(), self.target.colors())
            r = Rect.from_center(x, y, size * 1.4, size * 0.7)
            draw.rect(r, (*rgb, alpha))
            draw.rect_outline(r, with_alpha(dc.theme.text if self.editing() else dc.theme.border, alpha), width=1.0)

        swatch_w, edit_w = 52.0, 52.0
        color_row = Row([
            source,
            PenButton("", painter=paint_swatch, layout='icon', size=(swatch_w, BUTTON_H), key='GRADIENT_SWATCH',
                      on_click=self.toggle_edit),
            PenButton(lambda: "Exit" if self.editing() else "Edit", layout='row', size=(edit_w, BUTTON_H),
                      font_size=9.0, key='GRADIENT_EDIT', tint=t.tint, on_click=self.toggle_edit,
                      selected=self.editing),
            Segmented([(f'GRADIENT_SPACE_{sp}', label, (lambda s=sp: self.ramp().space == s),
                        (lambda s=sp: self.set_space(s)), None) for sp, label, _d in gr.SPACES],
                      width=W - left_w - swatch_w - edit_w - 3 * GAP, height=BUTTON_H, tint=t.tint),
        ], gap=GAP)

        pos_w = 40.0
        position = TextField(lambda: f"{self.stop().position * 100:.0f}", self.commit_position,
                             size=(pos_w, SLIDER_H), font_size=9.0, allowed="0123456789.,", max_length=6,
                             key='GRADIENT_POSITION')
        alpha = slider('GRADIENT_ALPHA', "Alpha", lambda: self.stop().alpha, lambda v: self.change(alpha=float(v)),
                       0.0, 1.0, percent, right_w)
        place_row = Row([TextBlock(["Position %"], size=8.5, width=left_w - pos_w - GAP), position, alpha], gap=GAP)

        # ---- section 3: the presets ------------------------------------------------------------
        tile_w = (W - GAP * (PRESET_COLUMNS - 1)) / PRESET_COLUMNS
        presets = Grid([PresetButton(self, k, size=(tile_w, PRESET_H), key=f'GRADIENT_PRESET_{k}',
                                     on_click=lambda k=k: self.load_preset(k),
                                     selected=lambda k=k: self._entry(k) is not None
                                     and self._entry(k)[0] == self.preset_name)
                        for k in range(PRESET_SLOTS)], columns=PRESET_COLUMNS, gap=GAP, align='left')
        manage = Row([
            PenButton("Save as Preset", layout='row', size=((W - GAP) * 0.5, BUTTON_H), font_size=9.0,
                      key='GRADIENT_SAVE', tint=t.tint, on_click=self.save_preset),
            DangerButton("Delete Preset", layout='row', size=((W - GAP) * 0.5, BUTTON_H), font_size=9.0,
                         key='GRADIENT_DELETE_PRESET', on_click=self.delete_preset, enabled=self._user_preset),
        ], gap=GAP)

        title = lambda text: TextBlock([text], size=9.5, width=W, color=TEXT_COLOR)
        body = Column([
            title("Blending"), head, self.ramp_bar, next_row,
            Divider(space=4.0),
            title("Color"), color_row, place_row,
            Divider(space=7.0),
            title("Presets"), presets, manage,
        ], gap=GAP + 1.0)
        self.flyouts = (self.source_flyout, self.interp_flyout)
        for flyout in self.flyouts:      # popups: hidden until their button opens them
            flyout.visible = False
        self.content = WindowGroup(t.title, body, tint=t.tint, painter=paint_gradient_icon, title_indent=TITLE_INDENT)

    def _dropdown(self, title, key, items, current, choose, width, label, enabled=True):
        """``(panel, opener)``: a button showing ``label()`` that opens a list of ``items``
        (``(id, text)``) under it; tapping one runs ``choose(id)``."""
        opener = PenButton(label, layout='row', size=(width, BUTTON_H), font_size=9.0, key=key,
                           tint=self.target.tint, options=MENU, enabled=enabled,
                           selected=lambda: getattr(self.bar, 'flyout', None) is panel)

        def entry(item, text):
            def run():
                close = getattr(self.bar, 'close_flyout', None)
                if close is not None:
                    close()
                choose(item)
            return PenFlyoutButton(text, layout='row', size=(130.0, 26.0), font_size=9.0, key=f'{key}_{item}',
                                   tint=self.target.tint, selected=lambda: current() == item, on_click=run)
        panel = PenPanel(Column([entry(i, text) for i, text in items], gap=3.0), title=title, padding=8.0)
        panel.below_opener = True
        opener.on_click = lambda: self.bar.toggle_flyout(panel, opener)
        return panel, opener

    # ---- the ramp and the chosen stop --------------------------------------------------

    def ramp(self):
        return self.target.ramp()

    def selected(self):
        n = len(self.ramp().stops)
        return max(0, min(n - 1, self._selected))

    def select(self, index):
        changed = int(index) != self.selected()
        self._selected = int(index)
        if changed:
            self._follow()

    def _follow(self):
        """Another stop chosen while editing: a custom one goes on editing (its color on the
        main color), any other ends Edit."""
        if self._edit is None:
            return
        if self.stop().source == 'FIXED':
            self._set_main_color(self.stop().color)
        else:
            self.end_edit()

    def stop(self):
        return self.ramp().stops[self.selected()]

    def _store(self, ramp, index=None):
        self.target.set_ramp(ramp)
        if index is not None:
            self._selected = index
        self.preset_name = None if self.preset_name is None or gr.encode(ramp) != gr.encode(
            gradient_library.library().find(self.preset_name) or ramp) else self.preset_name

    def restore(self, ramp):
        """Back to ``ramp`` (a drag given up)."""
        self._store(ramp, self.selected())
        self._follow()

    def change(self, **changes):
        ramp, index = self.ramp().with_stop(self.selected(), **changes)
        self._store(ramp, index)

    def set_source(self, source):
        if source != 'FIXED':
            self.end_edit()
        if source == 'FIXED' and self.stop().source != 'FIXED':     # keeps the color it shows
            rgb = gr.stop_rgb(self.stop(), self.target.colors())
            self.change(source='FIXED', color=tuple(max(0.0, min(1.0, float(c))) for c in rgb))
        else:
            self.change(source=source)

    def commit_position(self, text):
        try:
            value = float(str(text).replace(',', '.'))
        except ValueError:
            return
        self.move_stop(self.selected(), max(0.0, min(100.0, value)) / 100.0)

    def move_stop(self, index, position):
        ramp, index = self.ramp().with_stop(index, position=max(0.0, min(1.0, float(position))))
        self._store(ramp, index)
        return index

    def add_stop(self, position):
        ramp, index = self.ramp().added(position, self.target.colors())
        if index is None:
            return None
        self._store(ramp, index)
        self._follow()                     # a new stop is custom: Edit goes on with it
        return index

    def delete_stop(self, index):
        ramp = self.ramp()
        if len(ramp.stops) > 2:
            self._store(ramp.removed(index), max(0, index - 1))
            self._follow()

    def flip(self):
        n = len(self.ramp().stops)
        self._store(self.ramp().flipped(), n - 1 - self.selected())

    def set_space(self, space):
        ramp = self.ramp()
        self._store(gr.Ramp(ramp.stops, space))

    # ---- Edit: the color wheel (the main color) edits the stop (made fixed) ------------

    def _main_color(self):
        try:
            return tuple(float(c) for c in self.bar.actions.colors()[0])[:3]
        except Exception:
            return None

    def _set_main_color(self, rgb):
        try:
            self.bar.actions.set_color('PRIMARY', tuple(rgb))
        except Exception:
            pass

    def editing(self):
        return self._edit is not None

    def begin_edit(self):
        """The stop becomes fixed (in the color it shows), its color goes on the main color."""
        if self.editing():
            return
        old = self._main_color()
        if old is None:
            return
        if self.stop().source != 'FIXED':
            self.set_source('FIXED')
        self._edit = old
        self._set_main_color(self.stop().color)

    def end_edit(self):
        """Exit: the main color as it was before."""
        if self._edit is None:
            return
        old, self._edit = self._edit, None
        self._set_main_color(old)

    def toggle_edit(self):
        if self.editing():
            self.end_edit()
        else:
            self.begin_edit()

    def sync(self):
        """While editing: the main color (changed on the color wheel) goes into the stop."""
        if self._edit is None:
            return
        if self.stop().source != 'FIXED':
            self.end_edit()
            return
        rgb = self._main_color()
        if rgb is None:
            return
        rgb = tuple(max(0.0, min(1.0, c)) for c in rgb)
        if any(abs(a - b) > 1e-5 for a, b in zip(rgb, self.stop().color)):
            self.change(color=rgb)

    # ---- presets -------------------------------------------------------------------------

    def opened(self):
        self.end_edit()
        gradient_library.load()      # edits from other Blender instances show up

    def closed(self):
        self.end_edit()

    def _entry(self, k):
        entries = gradient_library.library().entries()
        return entries[k] if k < len(entries) else None

    def load_preset(self, k):
        entry = self._entry(k)
        if entry is not None:
            name, ramp, _user = entry
            self.end_edit()
            self.target.set_ramp(ramp)
            self._selected = 0
            self.preset_name = name

    def _user_preset(self):
        if self.preset_name is None:
            return False
        return any(n == self.preset_name and user for n, _r, user in gradient_library.library().entries())

    def save_preset(self):
        lib = gradient_library.library()
        name = lib.next_name()
        lib.save(name, self.ramp())
        gradient_library.save()
        self.preset_name = name
        self.bar._relayout()

    def delete_preset(self):
        name = self.preset_name
        if not self._user_preset():
            return

        def delete():
            if gradient_library.library().delete(name):
                gradient_library.save()
            self.preset_name = None
            self.bar._relayout()
        self.bar.confirm([f"Delete the gradient preset '{name}'?"], delete, "Delete")


def edge_gradient_target(bar):
    """Edge Color's gradient of the active tool (from the stamp's center to its edge)."""
    a = bar.actions

    def title():
        try:
            return f"Gradient: Edge Color of {a.registry.get(a.active_tool()).label}"
        except Exception:
            return "Gradient: Edge Color"
    return GradientTarget('gradient', title=title, ramp=a.edge_ramp, set_ramp=a.set_edge_ramp,
                          colors=a.gradient_colors)


def paint_flip_icon(dc, x, y, size, alpha):
    """Flip: two arrows, one to each side."""
    s = min(size * 0.32, dc.theme.px(8.0))
    ink = with_alpha(dc.theme.text, 0.92 * alpha)
    width = max(1.0, s * 0.22)
    for dy, d in ((s * 0.45, 1.0), (-s * 0.45, -1.0)):
        tip = x + d * s
        draw.polyline([(x - d * s, y + dy), (tip - d * s * 0.3, y + dy)], ink, width)
        draw.triangle((tip, y + dy), (tip - d * s * 0.5, y + dy + s * 0.35), (tip - d * s * 0.5, y + dy - s * 0.35),
                      ink)


def paint_gradient_icon(dc, x, y, size, alpha):
    """The Gradient window: a bar with stop markers under it."""
    s = min(size * 0.3, dc.theme.px(9.0))
    ink = with_alpha(dc.theme.text, 0.92 * alpha)
    draw.rect_outline(Rect(x - s * 1.1, y - s * 0.1, x + s * 1.1, y + s * 0.6), ink, width=max(1.0, s * 0.14))
    for fx in (-1.1, 0.0, 1.1):
        draw.triangle((x + fx * s, y - s * 0.2), (x + fx * s - s * 0.3, y - s * 0.75), (x + fx * s + s * 0.3, y - s * 0.75),
                      ink)
