"""The Animation window: plays the animated layers of the shown texture and sets the
frame shown (``layers/animation.py``, ``layers/service.py``).

* top: the texture and the frame shown ("frame 3 / 16");
* buttons: previous frame, play / pause, next frame; knobs: the frame and the speed (FPS);
* the frames as a grid laid out like the N x N sheet: tap one (or drag across) to show it.

Painting goes to the frame shown, also while it plays. Layers become animated in the
Layers window (a layer's *...* > 2x2 / 3x3 / 4x4 ...).
"""

import math

from ...kit import Column, Row, TextBlock, Widget
from ...kit import draw
from ...kit.geometry import Rect
from ...kit.theme import mix, with_alpha
from ..icons.animation import icon_play, icon_step, paint_animation
from ..metrics import TINT_ANIMATION
from ..style import PenButton, pen_fill
from ..widgets.knob import Knob
from .parts import TITLE_INDENT, WindowGroup, _Shown

CELL = 38.0
GAP = 4.0
GRID_WIDTH = 3 * CELL + 2 * GAP + 2 * (CELL + GAP)   # as wide as the controls' row
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
MAX_FPS = 30


class FrameGrid(Widget):
    """The frames as an N x N grid (``tiles()`` N; ``count()`` frames, left to right, top to
    bottom like the sheet). A tap shows that frame; dragging across shows each frame passed."""

    interactive = True
    draggable = True

    def __init__(self, count, current, tiles, on_frame, width=GRID_WIDTH, **kwargs):
        super().__init__(**kwargs)
        self.count = count
        self.current = current
        self.tiles = tiles
        self.on_frame = on_frame
        self.width = width
        self._last = None

    def _n(self):
        n = int(self.tiles() or 0)
        return n if n >= 2 else max(1, math.ceil(math.sqrt(max(1, self.count()))))

    def measure(self, theme):
        if self.count() <= 1:
            return 0.0, 0.0
        w = theme.px(self.width)
        rows = math.ceil(self.count() / self._n())
        return w, rows * (w / self._n())

    def cell_at(self, x, y):
        n = self._n()
        r = self.rect
        if r.width <= 0 or not r.contains(x, y):
            return None
        size = r.width / n
        col, row = int((x - r.x0) // size), int((r.y1 - y) // size)
        k = row * n + col
        return k if 0 <= col < n and 0 <= k < self.count() else None

    def _cell_rect(self, k):
        n = self._n()
        size = self.rect.width / n
        col, row = k % n, k // n
        x0, y1 = self.rect.x0 + col * size, self.rect.y1 - row * size
        return Rect(x0, y1 - size, x0 + size, y1)

    def drag_begin(self, x, y):
        self._last = None
        self.drag_update(x, y)

    def drag_update(self, x, y):
        k = self.cell_at(x, y)
        if k is not None and k != self._last:
            self._last = k
            self.on_frame(k)

    def drag_end(self, x, y, cancelled=False):
        self._last = None

    def draw_self(self, dc):
        count = self.count()
        if count <= 1:
            return
        theme = dc.theme
        current = self.current()
        hot = self.cell_at(*dc.pointer) if dc.hot is self else None
        pad = max(1.0, theme.px(1.5))
        for k in range(count):
            r = self._cell_rect(k).expand(-pad)
            fill = mix(theme.surface_dark, theme.surface_hover, 0.6) if k == hot else theme.surface_dark
            if k == current:
                fill = mix(fill, (*TINT_ANIMATION, 1.0), 0.55)
            radius = min(theme.px(4.0), r.height * 0.3)
            draw.rounded_rect(r, radius, with_alpha(fill, dc.alpha), rim=theme.edge_for(fill, dc.alpha))
            size = min(theme.px(9.0), r.height * 0.45)
            draw.text_centered(str(k + 1), r.cx, r.cy, size,
                               with_alpha(theme.text if k == current else theme.text_muted, dc.alpha), theme.font_id)


class ShownText(_Shown, TextBlock):
    pass


class ShownRow(_Shown, Row):
    pass


def build_animation_window(bar):
    """The Animation window's content (a Group)."""
    a = bar.actions
    info = a.anim_info
    has = lambda: info() is not None

    def line():
        found = info()
        name = a.layer_texture_name()
        if found is None:
            return [f"{name[:30]}: no animated layer.", "Layers > the Layer button > 2x2 / 3x3 / 4x4 ..."]
        frame, count, fps = found
        state = "playing" if a.anim_playing() else "paused"
        return [f"{name[:30]}", f"Frame {frame + 1} / {count}  ({fps} fps, {state})"]

    def button(key, painter, on_click, **kwargs):
        return PenButton("", painter=painter, icon_only=True, size=(CELL, CELL), key=key, tint=TINT_ANIMATION,
                         enabled=has, on_click=on_click, **kwargs)

    prev = button('ANIM_PREV', icon_step(-1), lambda: a.anim_step(-1))
    play = button('ANIM_PLAY', icon_play(a.anim_playing), a.anim_toggle_play, selected=a.anim_playing)
    nxt = button('ANIM_NEXT', icon_step(1), lambda: a.anim_step(1))
    frame = Knob("Frame", tag="Frame", value=lambda: (info() or (0, 1, 8))[0],
                 on_value=a.anim_set_frame, value_range=lambda: (0, max(1, (info() or (0, 1, 8))[1] - 1)),
                 integer=True, fmt=lambda v: f"{int(round(v)) + 1}", size=CELL, enabled=has,
                 tint=TINT_ANIMATION, fill_color=(*TINT_ANIMATION, 1.0), key='ANIM_FRAME')
    fps = Knob("Speed (frames per second)", tag="FPS", value=lambda: (info() or (0, 1, 8))[2],
               on_value=a.anim_set_fps, value_range=(1, MAX_FPS), integer=True, fmt=lambda v: f"{int(round(v))}",
               size=CELL, enabled=has, tint=TINT_ANIMATION, fill_color=(*TINT_ANIMATION, 1.0), key='ANIM_FPS')
    controls = Row([prev, play, nxt, frame, fps], gap=GAP)
    grid = FrameGrid(lambda: (info() or (0, 1, 8))[1], lambda: (info() or (0, 1, 8))[0], a.anim_tiles,
                     a.anim_set_frame, key='ANIM_FRAMES')
    text = TextBlock(line, size=9.0, width=GRID_WIDTH, color=TEXT_COLOR)
    content = Column([text, controls, grid], gap=6.0)
    return WindowGroup("Animation", content, tint=TINT_ANIMATION, painter=paint_animation,
                       title_indent=TITLE_INDENT)
