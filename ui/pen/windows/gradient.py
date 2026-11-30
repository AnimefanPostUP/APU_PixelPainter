"""The Gradient window: a gradient editor like a graphics program's color ramp, for anything
that paints with a gradient (:class:`GradientTarget`; today Edge Color, the active tool's).

* the bar: the gradient over a checkerboard (alpha); under it a marker per color stop --
  press a marker to choose it and drag it along; press the bar to add a stop there (in the
  color the gradient has there); drag a marker down off the bar to remove it;
* Add (a stop in the middle of the chosen one's segment), Delete, Flip, the color space
  (RGB / HSV);
* the chosen stop: where its color comes from (the stamp's color, the other button's, the
  primary / secondary / tertiary color, or a fixed one -- *Use Pen Color* sets it from the
  pen's color), its position and alpha, and how it goes on to the next stop: the blend
  (Linear / Ease / Smooth / Constant) and the midpoint (where the mix is half way);
* presets: the built-ins and the user's, kept in ``gradient_presets.json`` for every
  project (``utils/gradient_library.py``): tap one to use it, *Save as Preset*, *Delete*.

Model: ``model/gradient_ramp.py``.
"""

from ...kit import Column, Grid, Rect, Row, Slider, TextBlock, Widget
from ...kit import draw
from ...kit.theme import with_alpha
from ..style import DangerButton, PenButton
from ..widgets.segmented import Segmented
from .parts import TITLE_INDENT, WindowGroup, _Shown
from ....model import gradient_ramp as gr
from ....utils import gradient_library

W = 280.0
BAR_H = 26.0
MARKER_H = 16.0
BUTTON_H = 24.0
SLIDER_H = 22.0
GAP = 4.0
REMOVE_DROP = 34.0            # unscaled px below the bar: a dragged marker is removed
PRESET_SLOTS = 16
PRESET_COLUMNS = 4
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


class RampBar(Widget):
    """The bar and its stop markers (see the module doc)."""

    interactive = True
    draggable = True

    def __init__(self, window, **kwargs):
        super().__init__(**kwargs)
        self.window = window
        self._drag = None          # the stop index being moved
        self._removing = False
        self._scale = 1.0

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

    def _marker_at(self, x, y):
        ramp = self.window.ramp()
        reach = 8.0 * self._scale
        best = None
        for i, stop in enumerate(ramp.stops):
            d = abs(self._x_of(stop.position) - x)
            if d <= reach and (best is None or d < best[0]):
                best = (d, i)
        return None if best is None else best[1]

    def drag_begin(self, x, y):
        index = self._marker_at(x, y) if y < self._bar().y0 + 2.0 else None
        if index is None:                       # on the bar: a new stop there
            index = self.window.add_stop(self._position_at(x))
        if index is not None:
            self.window.select(index)
        self._drag = index
        self._removing = False

    def drag_update(self, x, y):
        if self._drag is None:
            return
        self._removing = y < self._bar().y0 - (REMOVE_DROP + MARKER_H) * self._scale and \
            len(self.window.ramp().stops) > 2
        self._drag = self.window.move_stop(self._drag, self._position_at(x))

    def drag_end(self, x, y, cancelled=False):
        if self._drag is not None and self._removing and not cancelled:
            self.window.delete_stop(self._drag)
        self._drag, self._removing = None, False

    def draw_self(self, dc):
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
            draw.rect_outline(box, with_alpha(theme.accent if i == chosen else theme.border, a),
                              width=theme.px(2.0 if i == chosen else 1.0))


class PresetButton(_Shown, PenButton):
    pass


class GradientWindow:
    """The window's body (``content``) for a :class:`GradientTarget`."""

    def __init__(self, bar, target):
        self.bar = bar
        self.target = target
        self._selected = 0
        self.preset_name = None
        t = target

        self.ramp_bar = RampBar(self, key='GRADIENT_BAR')
        half = (W - 3 * GAP) / 4.0
        tools = Row([
            PenButton("Add", layout='row', size=(half, BUTTON_H), font_size=9.0, key='GRADIENT_ADD', tint=t.tint,
                      on_click=self.add_middle, enabled=lambda: len(self.ramp().stops) < gr.MAX_STOPS),
            DangerButton("Delete", layout='row', size=(half, BUTTON_H), font_size=9.0, key='GRADIENT_DELETE',
                         on_click=lambda: self.delete_stop(self.selected()),
                         enabled=lambda: len(self.ramp().stops) > 2),
            PenButton("Flip", layout='row', size=(half, BUTTON_H), font_size=9.0, key='GRADIENT_FLIP', tint=t.tint,
                      on_click=self.flip),
            Segmented([(f'GRADIENT_SPACE_{sp}', label, (lambda s=sp: self.ramp().space == s),
                        (lambda s=sp: self.set_space(s)), None) for sp, label, _d in gr.SPACES],
                      width=half, height=BUTTON_H, tint=t.tint),
        ], gap=GAP)

        point = TextBlock(lambda: [f"Point {self.selected() + 1} of {len(self.ramp().stops)}"], size=10.0,
                          width=W, color=TEXT_COLOR)
        source = Segmented([(f'GRADIENT_SOURCE_{s}', label, (lambda s=s: self.stop().source == s),
                             (lambda s=s: self.change(source=s)), None) for s, label, _d in gr.SOURCES],
                           width=W, height=BUTTON_H, tint=t.tint, font_size=8.0)

        def paint_swatch(dc, x, y, size, alpha):
            rgb = gr.stop_rgb(self.stop(), self.target.colors())
            r = Rect.from_center(x, y, size * 1.6, size * 0.7)
            draw.rect(r, (*rgb, alpha))
            draw.rect_outline(r, with_alpha(dc.theme.border, alpha), width=1.0)

        color_row = Row([
            PenButton("", painter=paint_swatch, layout='icon', size=(60.0, BUTTON_H), key='GRADIENT_SWATCH',
                      on_click=self.use_pen_color),
            PenButton("Use Pen Color (fixed)", layout='row', size=(W - 60.0 - GAP, BUTTON_H), font_size=9.0,
                      key='GRADIENT_PEN_COLOR', tint=t.tint, on_click=self.use_pen_color),
        ], gap=GAP)

        def slider(key, label, get, set_value, lo, hi, fmt, enabled=True):
            return Slider(label, get, set_value, value_range=(lo, hi), fmt=fmt, size=(W, SLIDER_H),
                          corner=SLIDER_H * 0.5, fill_color=(*t.tint, 1.0), font_size=9.0, enabled=enabled, key=key)

        percent = lambda v: f"{v * 100:.0f}%"
        position = slider('GRADIENT_POSITION', "Position", lambda: self.stop().position,
                          lambda v: self.move_stop(self.selected(), v), 0.0, 1.0, percent)
        alpha = slider('GRADIENT_ALPHA', "Alpha", lambda: self.stop().alpha, lambda v: self.change(alpha=float(v)),
                       0.0, 1.0, percent)
        has_next = lambda: self.selected() < len(self.ramp().stops) - 1
        interp = Segmented([(f'GRADIENT_INTERP_{i}', label, (lambda i=i: self.stop().interp == i),
                             (lambda i=i: self.change(interp=i)), has_next) for i, label, _d in gr.INTERPS],
                           width=W, height=BUTTON_H, tint=t.tint)
        mid = slider('GRADIENT_MID', "Midpoint", lambda: self.stop().mid, lambda v: self.change(mid=float(v)),
                     *gr.MID_RANGE, percent, enabled=lambda: has_next() and self.stop().interp != 'CONSTANT')

        presets = Grid([self._preset_button(k) for k in range(PRESET_SLOTS)], columns=PRESET_COLUMNS, gap=GAP,
                       align='left')
        manage = Row([
            PenButton("Save as Preset", layout='row', size=((W - GAP) * 0.5, BUTTON_H), font_size=9.0,
                      key='GRADIENT_SAVE', tint=t.tint, on_click=self.save_preset),
            DangerButton("Delete Preset", layout='row', size=((W - GAP) * 0.5, BUTTON_H), font_size=9.0,
                         key='GRADIENT_DELETE_PRESET', on_click=self.delete_preset, enabled=self._user_preset),
        ], gap=GAP)

        caption = lambda text: TextBlock([text], size=8.5, width=W)
        body = Column([
            self.ramp_bar, tools, point, caption("Its color"), source, color_row, position, alpha,
            caption("To the next point"), interp, mid, caption("Presets (kept for every project)"), presets, manage,
        ], gap=GAP + 1.0)
        self.content = WindowGroup(t.title, body, tint=t.tint, painter=paint_gradient_icon, title_indent=TITLE_INDENT)

    # ---- the ramp and the chosen stop --------------------------------------------------

    def ramp(self):
        return self.target.ramp()

    def selected(self):
        n = len(self.ramp().stops)
        return max(0, min(n - 1, self._selected))

    def select(self, index):
        self._selected = int(index)

    def stop(self):
        return self.ramp().stops[self.selected()]

    def _store(self, ramp, index=None):
        self.target.set_ramp(ramp)
        if index is not None:
            self._selected = index
        self.preset_name = None if self.preset_name is None or gr.encode(ramp) != gr.encode(
            gradient_library.library().find(self.preset_name) or ramp) else self.preset_name

    def change(self, **changes):
        ramp, index = self.ramp().with_stop(self.selected(), **changes)
        self._store(ramp, index)

    def move_stop(self, index, position):
        ramp, index = self.ramp().with_stop(index, position=max(0.0, min(1.0, float(position))))
        self._store(ramp, index)
        return index

    def add_stop(self, position):
        ramp, index = self.ramp().added(position, self.target.colors())
        if index is None:
            return None
        self._store(ramp, index)
        return index

    def add_middle(self):
        ramp = self.ramp()
        k = self.selected()
        nxt = ramp.stops[k + 1].position if k + 1 < len(ramp.stops) else 1.0
        here = ramp.stops[k].position
        self.add_stop((here + nxt) * 0.5 if nxt > here else max(0.0, here - 0.1))

    def delete_stop(self, index):
        ramp = self.ramp()
        if len(ramp.stops) > 2:
            self._store(ramp.removed(index), max(0, index - 1))

    def flip(self):
        n = len(self.ramp().stops)
        self._store(self.ramp().flipped(), n - 1 - self.selected())

    def set_space(self, space):
        ramp = self.ramp()
        self._store(gr.Ramp(ramp.stops, space))

    def use_pen_color(self):
        try:
            rgb = tuple(self.bar.actions.pen_rgb())[:3]
        except Exception:
            return
        self.change(source='FIXED', color=tuple(max(0.0, min(1.0, float(c))) for c in rgb))

    # ---- presets -------------------------------------------------------------------------

    def opened(self):
        gradient_library.load()      # edits from other Blender instances show up

    def _entry(self, k):
        entries = gradient_library.library().entries()
        return entries[k] if k < len(entries) else None

    def _preset_button(self, k):
        def paint(dc, x, y, size, alpha):
            entry = self._entry(k)
            if entry is None:
                return
            name, ramp, _user = entry
            r = Rect.from_center(x, y + size * 0.14, size * 1.7, size * 0.36)
            draw_ramp(r, ramp, self.target.colors(), alpha, steps=20)
            draw.text_centered(name[:12], x, y - size * 0.3, dc.theme.px(7.5),
                               with_alpha(dc.theme.text, 0.9 * alpha), dc.theme.font_id)

        def load():
            entry = self._entry(k)
            if entry is not None:
                name, ramp, _user = entry
                self.target.set_ramp(ramp)
                self._selected = 0
                self.preset_name = name

        return PresetButton("", shown=lambda: self._entry(k) is not None, painter=paint, layout='icon',
                            size=((W - GAP * (PRESET_COLUMNS - 1)) / PRESET_COLUMNS, 40.0), key=f'GRADIENT_PRESET_{k}',
                            tint=self.target.tint, on_click=load,
                            selected=lambda: self._entry(k) is not None and self._entry(k)[0] == self.preset_name)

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


def paint_gradient_icon(dc, x, y, size, alpha):
    """The Gradient window: a bar with stop markers under it."""
    s = min(size * 0.3, dc.theme.px(9.0))
    ink = with_alpha(dc.theme.text, 0.92 * alpha)
    draw.rect_outline(Rect(x - s * 1.1, y - s * 0.1, x + s * 1.1, y + s * 0.6), ink, width=max(1.0, s * 0.14))
    for fx in (-1.1, 0.0, 1.1):
        draw.triangle((x + fx * s, y - s * 0.2), (x + fx * s - s * 0.3, y - s * 0.75), (x + fx * s + s * 0.3, y - s * 0.75),
                      ink)
