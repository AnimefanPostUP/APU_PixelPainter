"""The Layers window (Windows ring > outer ring > *Layers*): the texture layers of the shown
texture (``layers/service.py``).

* Without layers: *Enable Layers* (the texture's pixels become the Background layer).
* Top: New (a popup: *Pixel Layer* -- a new empty layer --, *Mask Layer* -- a mask on the
  active layer -- or *Image...* -- a project image as a new layer: a list with thumbnails,
  ``IMAGE_ROWS`` at a time: the texture's size first, the open ones first, no hidden '.'
  images; other sizes are scaled to the texture by nearest neighbour), Duplicate, Up / Down, Merge Down, Delete (asks first); the active layer's
  name (tap to rename) with its *Layer* button (a popup: Still / 2x2 / 3x3 / 4x4 / 5x5 / 6x6 / 8x8 --
  an N x N tiled animation, one image per frame; fewer frames ask first --, Copy Frame as
  Layer, Export -- an animated layer: its sprite sheet --, the Animation window), its blend
  mode (opens the mode popup) and opacity. Duplicate on an animated layer (dots) asks
  first: the whole animation, or only the frame shown.
* The list, top layer first (``MAX_ROWS`` at a time at first -- the bar on the window's
  bottom edge shows more / fewer rows; the mouse wheel over the layers' group or the
  scrollbar on its right -- drag the thumb, or tap the track -- scroll it): per row the eye
  (show / hide), the padlock (lock the pixels) -- press one and drag up / down across the
  others to set them all the same way --, the layer (a thumbnail, its name, mode and opacity; tap:
  paint on it, drag up / down: change the order -- a line shows where it lands; with the
  setting *Show Layer Image* on, a tap on its picture also shows the layer's own image in
  the Image Editor, tapped again the texture) and its
  mask chip (tap: paint the mask / back to the layer; without a mask: add one).
* Mask (only while the active layer has one): Edit, Use (on / off), Invert, Apply (into the layer's alpha), Delete.
* Title plate: the log button (``ui/pen/windows/log.py``, channel ``layers``): every
  message of the status line, with a dot -- orange blink on a warning, red on an error.
* Bottom: the status line (the last message, also why a stroke did not paint: a locked /
  hidden layer) and, bottom right, *More* (a popup: Merge Visible, Flatten -- one layer --,
  Apply -- keep the merged texture, remove the layers; the last two ask first --, and the
  *Show Layer Image* switch).
"""

import math

from ...kit import MENU, Column, Grid, Label, Rect, Row, Slider, TextBlock, TextField, Widget
from ...kit import draw
from ...kit.events import PRESS
from ...kit.form import text_left
from ...kit.theme import with_alpha
from ..style import DangerButton, PenButton, PenFlyoutButton, PenPanel, PlainGroup, pen_fill, BUTTON_ROUND
from ..icons.layers import (icon_check, icon_duplicate, icon_image, icon_mask, icon_merge_down, icon_move, icon_padlock, icon_plus,
                            icon_trash, icon_visible, paint_layers)
from ..metrics import BLEND_ENTRY_SIZE, BLEND_GROUPS
from ..icons.animation import icon_sheet, paint_animation
from ....model import blend_modes
from ....model.layer_stack import TILE_CHOICES

PAGE_WIDTH = 284.0
INNER = PAGE_WIDTH - 20.0     # a group's content width
ROW_H = 32.0
ROW_GAP = 3.0
MAX_ROWS = 8                  # rows shown at first (the window's bottom bar changes it)
MIN_ROWS = 3
ROWS_LIMIT = 24               # rows built: the most the bottom bar can show
ICON_W = 24.0                 # eye / padlock
CHIP_W = 30.0                 # the mask chip
SCROLL_W = 16.0               # the scrollbar right of the rows (wide enough to grab with a pen)
ITEM_W = INNER - 2 * ICON_W - CHIP_W - SCROLL_W - 4 * ROW_GAP
MIN_THUMB = 28.0              # unscaled px: the scrollbar thumb is never shorter
DRAG_THRESHOLD = 6.0          # unscaled px before a press on a row becomes a drag
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
CHECKER = ((0.32, 0.32, 0.32, 1.0), (0.22, 0.22, 0.22, 1.0))
IMAGE_ROWS = 8                # the Image... popup's list, per page
BLEND_KEY = "LAYERS_BLEND_"   # + a blend mode id: the blend popup's entries
LAYER_MORE_W = 50.0           # the active layer's Layer popup button (beside its name)
TILE_W = 40.0                 # the layer popup's 2x2 / 3x3 ... buttons

INTRO = ("Layers let you paint details on their own sheets above the",
         "texture. The texture always shows the merged result.")


def _fit(text, chars):
    text = str(text)
    return text if len(text) <= chars else text[:chars - 1] + "…"


def _percent(v):
    return f"{int(round(float(v) * 100))}%"


class _Shown:
    """Mixin: visible only while ``shown()``."""

    def __init__(self, *args, shown, **kwargs):
        super().__init__(*args, **kwargs)
        self._shown = shown

    visible = property(lambda self: bool(getattr(self, '_shown', lambda: True)()), lambda self, value: None)


class ShownColumn(_Shown, Column):
    pass


class ShownRow(_Shown, Row):
    pass


class ShownFlyoutButton(_Shown, PenFlyoutButton):
    pass


class _ShownText(_Shown, TextBlock):
    pass


# ---------------------------------------------------------------------------
# Thumbnails
# ---------------------------------------------------------------------------

def draw_checker(rect, cells=4):
    cw, ch = rect.width / cells, rect.height / cells
    for j in range(cells):
        for i in range(cells):
            draw.rect(Rect(rect.x0 + i * cw, rect.y0 + j * ch, rect.x0 + (i + 1) * cw, rect.y0 + (j + 1) * ch),
                      CHECKER[(i + j) % 2])


def draw_image(img, rect):
    """``img`` fitted into ``rect`` (aspect kept) over a checkerboard."""
    if img is None:
        return
    try:
        w, h = img.size
    except Exception:
        return
    if w <= 0 or h <= 0:
        return
    scale = min(rect.width / w, rect.height / h)
    dw, dh = w * scale, h * scale
    box = Rect.from_center(rect.cx, rect.cy, dw, dh)
    draw_checker(box)
    draw.flush()        # the checker under the texture
    try:
        import gpu
        from gpu_extras.presets import draw_texture_2d
        texture = gpu.texture.from_image(img)
        gpu.state.blend_set('ALPHA')
        draw_texture_2d(texture, (box.x0, box.y0), box.width, box.height)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------

class LayerItem(Widget):
    """The middle of a row: thumbnail, name, mode and opacity. Tap: paint on the layer;
    drag up / down: move it (the window draws where it lands)."""

    interactive = True

    def __init__(self, menu, slot, **kwargs):
        super().__init__(**kwargs)
        self.menu = menu
        self.slot = slot
        self._press = None
        self._press_at = None   # where the last press began (kept past drag_end's reset)
        self._moved = False

    @property
    def draggable(self):
        return self.menu.slot_layer(self.slot) is not None

    @property
    def is_selected(self):
        index = self.menu.slot_layer(self.slot)
        stack = self.menu.a.layer_stack()
        return stack is not None and index == stack.active

    def measure(self, theme):
        return theme.px(ITEM_W), theme.px(ROW_H)

    def picture_rect(self, theme):
        """Where the layer's picture is drawn."""
        r, pad = self.rect, theme.px(4.0)
        return Rect(r.x0 + pad * 2.0, r.y0 + pad, r.x0 + pad * 2.0 + r.height - 2 * pad, r.y1 - pad)

    def on_picture(self, x, y, theme):
        """``(x, y)`` taps the picture (with its margin up to the row's left edge)."""
        pic, pad = self.picture_rect(theme), theme.px(4.0)
        return Rect(self.rect.x0, self.rect.y0, pic.x1 + pad, self.rect.y1).contains(x, y)

    def activate(self, on_picture=False):
        index = self.menu.slot_layer(self.slot)
        if index is None:
            return
        if on_picture:
            self.menu.a.layer_tap_picture(index)
        else:
            self.menu.a.layer_run('SELECT', index)

    def drag_begin(self, x, y):
        self._press = (x, y)
        self._press_at = (x, y)
        self._moved = False

    def drag_update(self, x, y):
        if self._press is None:
            return
        if not self._moved:
            reach = self.menu.bar.overlay.theme.px(DRAG_THRESHOLD)
            self._moved = abs(y - self._press[1]) >= reach or math.hypot(x - self._press[0], y - self._press[1]) >= reach * 2
        if self._moved:
            self.menu.drag_to(self.slot, y)

    def drag_end(self, x, y, cancelled=False):
        moved, self._moved, self._press = self._moved, False, None
        if cancelled:
            self.menu.drag = None
            return
        if moved:
            self.menu.drop()
        else:
            self.menu.drag = None
            press = self._press_at
            theme = self.menu.bar.overlay.theme
            self.activate(on_picture=press is not None and self.on_picture(press[0], press[1], theme))

    def draw_self(self, dc):
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.a.layer(index)
        if layer is None:
            return
        theme = dc.theme
        r = self.rect
        dragged = self.menu.drag is not None and self.menu.drag[0] == index
        alpha = dc.alpha * (0.45 if dragged else 1.0)
        radius = min(theme.px(BUTTON_ROUND), r.height * 0.5)
        fill, t = pen_fill(dc, self)
        draw.rounded_rect(r, radius, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if self.is_selected:
            band = theme.px(3.0)
            draw.rounded_rect(Rect(r.x0 + band * 0.8, r.y0 + band * 1.5, r.x0 + band * 1.8, r.y1 - band * 1.5),
                              band, with_alpha(theme.accent, alpha))
        if t > 0.01:
            draw.rounded_rect_outline(r, radius, with_alpha(theme.accent, t * alpha), width=theme.px(1.5))
        thumb = self.picture_rect(theme)
        draw_image(self.menu.a.layer_image(index), thumb)
        x = thumb.x1 + theme.px(6.0)
        size = theme.px(9.5)
        faded = 1.0 if layer.visible else 0.55
        text_left(_fit(layer.name, 22), x, r.cy + size * 0.55, size, with_alpha(theme.text, 0.95 * alpha * faded),
                  theme.font_id)
        info = f"{blend_modes.label(layer.blend)}  {_percent(layer.opacity)}"
        if layer.animated:
            info += f"  {layer.anim_label()} anim"
        if layer.locked:
            info += "  locked"
        small = theme.px(8.0)
        text_left(info, x, r.cy - small * 0.75, small, with_alpha(theme.text_muted, alpha * faded), theme.font_id)


class MaskChip(PenButton):
    """A row's mask: its thumbnail (tap: paint the mask / back to the layer, ringed while
    painted); a faint '+' without a mask (tap: add one)."""

    def __init__(self, menu, slot, **kwargs):
        super().__init__("", layout='icon', size=(CHIP_W, ROW_H), **kwargs)
        self.menu = menu
        self.slot = slot
        self.on_click = self._click
        self.selected_binding = self._editing

    def _editing(self):
        index = self.menu.slot_layer(self.slot)
        stack = self.menu.a.layer_stack()
        return stack is not None and index == stack.active and stack.editing_mask()

    def _click(self):
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.a.layer(index)
        if layer is None:
            return
        self.menu.a.layer_run('EDIT_MASK' if layer.has_mask else 'ADD_MASK', index)

    def draw_self(self, dc):
        super().draw_self(dc)
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.a.layer(index)
        if layer is None:
            return
        theme = dc.theme
        r = self.rect
        if not layer.has_mask:
            icon_plus(dc, r.cx, r.cy, r.width * 0.6, dc.alpha * 0.5)
            return
        pad = theme.px(4.0)
        side = min(r.width, r.height) - 2 * pad
        box = Rect.from_center(r.cx, r.cy, side, side)
        draw_image(self.menu.a.layer_image(index, mask=True), box)
        if not layer.mask_enabled:   # crossed out while the mask is off
            draw.polyline([(box.x0, box.y0), (box.x1, box.y1)], (0.95, 0.3, 0.3, dc.alpha), max(1.0, theme.px(1.5)))
        if self._editing():
            d = theme.px(1.5)
            draw.rect_outline(Rect(box.x0 - d, box.y0 - d, box.x1 + d, box.y1 + d),
                              with_alpha(theme.accent, dc.alpha), width=theme.px(2.0))


SWEEP_FIELDS = {'VISIBLE': 'visible', 'LOCK': 'locked'}   # a row toggle's action -> the layer's field


class SweepToggle(PenButton):
    """A row's eye / padlock: a press toggles it; dragging up / down from there sets every
    toggle of that column the pointer passes over to the same state (show / hide, lock /
    unlock several layers in one stroke)."""

    draggable = True

    def __init__(self, menu, slot, action, painter, **kwargs):
        super().__init__("", painter=painter, layout='icon', size=(ICON_W, ROW_H), **kwargs)
        self.menu = menu
        self.slot = slot
        self.action = action
        self.on_click = lambda: menu.a.layer_run(action, menu.slot_layer(slot))   # keyboard / confirm keys

    def drag_begin(self, x, y):
        self.menu.sweep_begin(self.action, self.slot)

    def drag_update(self, x, y):
        self.menu.sweep_over(y)

    def drag_end(self, x, y, cancelled=False):
        self.menu.sweep = None


class LayerRow(ShownRow):
    def __init__(self, menu, slot):
        a = menu.a
        index = lambda: menu.slot_layer(slot)
        layer = lambda: a.layer(index())
        eye = SweepToggle(menu, slot, 'VISIBLE', icon_visible(lambda: getattr(layer(), 'visible', True)),
                          key=f'LAYERS_VISIBLE_{slot}')
        lock = SweepToggle(menu, slot, 'LOCK', icon_padlock(lambda: getattr(layer(), 'locked', False)),
                           key=f'LAYERS_LOCK_{slot}')
        item = LayerItem(menu, slot, key=f'LAYERS_ROW_{slot}')
        chip = MaskChip(menu, slot, key=f'LAYERS_MASK_{slot}')
        super().__init__([eye, lock, item, chip], gap=ROW_GAP, shown=lambda: index() is not None)
        self.slot = slot


class LayerList(Column):
    """The rows (top layer first); while a row is dragged, a line where it would land."""

    def __init__(self, menu, rows):
        super().__init__(rows, gap=ROW_GAP)
        self.menu = menu
        self.rows = rows

    def gap_at(self, y):
        """The gap (0 = below the lowest layer) nearest to screen ``y``."""
        last = None
        for row in self.rows:
            index = self.menu.slot_layer(row.slot)
            if index is None or not row.visible:
                continue
            if y >= row.rect.cy:
                return index + 1
            last = index
        return last if last is not None else 0

    def draw(self, dc):
        super().draw(dc)
        drag = self.menu.drag
        if drag is None or not self.visible:
            return
        src, gap = drag
        if self.menu.a.layer_stack() is None or self.menu.a.layer_stack().drop_index(src, gap) == src:
            return
        theme = dc.theme
        half = theme.px(ROW_GAP) * 0.5
        y = None
        for row in self.rows:
            index = self.menu.slot_layer(row.slot)
            if index is None:
                continue
            if index == gap:            # the layer right above the gap
                y = row.rect.y0 - half
            elif index == gap - 1:      # ... or right below it
                y = row.rect.y1 + half
                break
        if y is None:
            return
        x0, x1 = self.rect.x0, self.rect.x1
        color = with_alpha(theme.accent, dc.alpha)
        draw.rounded_rect(Rect(x0, y - theme.px(1.5), x1, y + theme.px(1.5)), theme.px(1.5), color)
        draw.circle(x0, y, theme.px(3.5), color, segments=12)


class LayerScrollBar(Widget):
    """Right of the rows while there are more layers than rows shown: the thumb shows
    which part of the list is visible. Drag the thumb, or tap / drag on the track."""

    interactive = True

    def __init__(self, menu, **kwargs):
        super().__init__(**kwargs)
        self.menu = menu
        self._grab = None      # pointer y minus the thumb's top while dragging the thumb

    @property
    def draggable(self):
        return self.menu._max_offset() > 0

    def measure(self, theme):
        n = min(self.menu.a.layer_count(), self.menu.rows_shown())
        h = n * theme.px(ROW_H) + max(0, n - 1) * theme.px(ROW_GAP)
        return theme.px(SCROLL_W), max(h, 0.0)

    def thumb(self, theme):
        """``(top, height)`` of the thumb in screen px."""
        r = self.rect
        count = max(1, self.menu.a.layer_count())
        h = max(theme.px(MIN_THUMB), r.height * min(1.0, self.menu.rows_shown() / count))
        h = min(h, r.height)
        span = max(1, self.menu._max_offset())
        return r.y1 - (r.height - h) * self.menu._offset() / span, h

    def _scroll_to(self, top, theme):
        r = self.rect
        _top, h = self.thumb(theme)
        room = max(1e-6, r.height - h)
        frac = min(1.0, max(0.0, (r.y1 - top) / room))
        self.menu.scroll_to(int(round(frac * self.menu._max_offset())))

    def drag_begin(self, x, y):
        theme = self.menu.bar.overlay.theme
        top, h = self.thumb(theme)
        if top - h <= y <= top:
            self._grab = top - y            # keep the spot of the thumb that was pressed
        else:
            self._grab = h * 0.5            # a tap on the track: the thumb centers there
            self._scroll_to(y + self._grab, theme)

    def drag_update(self, x, y):
        if self._grab is not None:
            self._scroll_to(y + self._grab, self.menu.bar.overlay.theme)

    def drag_end(self, x, y, cancelled=False):
        self._grab = None

    def draw_self(self, dc):
        if self.menu._max_offset() <= 0 or self.rect.height <= 0:
            return
        theme = dc.theme
        r = self.rect
        half = r.width * 0.5
        draw.rounded_rect(r, half, with_alpha(theme.surface_pressed, 0.6 * dc.alpha))
        top, h = self.thumb(theme)
        thumb = Rect(r.x0 + theme.px(2.0), top - h, r.x1 - theme.px(2.0), top)
        grip = theme.px(4.0)   # three grip lines across the thumb
        lines = with_alpha(theme.surface_dark, 0.8 * dc.alpha)
        color = theme.accent if (self._grab is not None or self.hover_t > 0.01) else theme.text_muted
        draw.rounded_rect(thumb, thumb.width * 0.5, with_alpha(color, 0.85 * dc.alpha))
        if thumb.height > grip * 3.5:
            for k in (-1, 0, 1):
                y = thumb.cy + k * grip
                draw.rect(Rect(thumb.x0 + thumb.width * 0.25, y - 0.5, thumb.x1 - thumb.width * 0.25, y + 0.5), lines)


class LayerScrollArea(Row):
    """The rows and the scrollbar; the mouse wheel over the layers' group (toolbar,
    active layer, rows) scrolls the list."""

    def __init__(self, menu, children, **kwargs):
        super().__init__(children, **kwargs)
        self.menu = menu

    def on_key(self, event, ui):
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and event.value == PRESS \
                and self.visible and self.menu.wheel_area().contains(event.x, event.y):
            self.menu.scroll(-1 if event.type == 'WHEELUPMOUSE' else 1)
            return True
        return super().on_key(event, ui)


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class LayersMenu:
    """Builds the Layers window's body (``self.content``) and its blend mode popup
    (``self.blend_flyout``, a flyout of the menu layer) for a :class:`ui.pen.bar.PenBar`."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        self.drag = None     # (layer index, gap) while a row is dragged
        self._blend_preview = None   # (layer index, its own blend) while an entry is hovered
        self._length_start = MAX_ROWS
        self.sweep = None    # ('VISIBLE' / 'LOCK', the value set, {layer indices}) while an eye / padlock is dragged across
        has = lambda: a.layer_stack() is not None
        active = lambda: a.layer(a.layer_active())
        has_mask = lambda: getattr(active(), 'has_mask', False)

        def button(label, key, action, painter=None, width=None, danger=False, **kwargs):
            cls = DangerButton if danger else PenButton
            layout = 'row' if label else 'icon'
            return cls(label, painter=painter, layout=layout, size=(width or 32.0, 26.0), font_size=9.0, key=key,
                       on_click=(lambda: a.layer_run(action)) if isinstance(action, str) else action, **kwargs)

        # ---- no layers yet ----
        enable = PenButton("Enable Layers", painter=paint_layers, layout='row', size=(INNER, 32.0),
                           key='LAYERS_ENABLE', on_click=self.enable)
        off = ShownColumn([TextBlock(list(INTRO), size=8.5, width=INNER), enable,
                           TextBlock(lambda: [_fit(a.layer_texture_name(), 46)], size=8.5, width=INNER)],
                          gap=6.0, shown=lambda: not has())

        # ---- toolbar ----
        tools = Row([
            self._add_button(),
            self._duplicate_button(),
            button("", 'LAYERS_UP', 'UP', icon_move(1), width=40.0,
                   enabled=lambda: a.layer_active() < a.layer_count() - 1),
            button("", 'LAYERS_DOWN', 'DOWN', icon_move(-1), width=40.0, enabled=lambda: a.layer_active() > 0),
            button("", 'LAYERS_MERGE_DOWN', 'MERGE_DOWN', icon_merge_down, width=40.0,
                   enabled=lambda: a.layer_active() > 0),
            button("", 'LAYERS_DELETE', self.delete, icon_trash, width=40.0, danger=True,
                   enabled=lambda: a.layer_count() > 1),
        ], gap=4.0)

        # ---- the active layer ----
        self.name_field = TextField(lambda: getattr(active(), 'name', ""), a.layer_rename,
                                    size=(INNER - LAYER_MORE_W - 4.0, 22.0), font_size=9.5, max_length=40,
                                    key='LAYERS_NAME')
        layer_more = PenButton("Layer", layout='row', size=(LAYER_MORE_W, 22.0), font_size=9.0,
                               key='LAYERS_LAYER_MORE', options=MENU,
                               selected=lambda: bar.flyout is self.layer_flyout)
        layer_more.on_click = lambda: bar.toggle_flyout(self.layer_flyout, layer_more)
        blend = PenButton(lambda: blend_modes.label(getattr(active(), 'blend', 'MIX')), layout='row',
                          size=(100.0, 24.0), font_size=9.0, key='LAYERS_BLEND', options=MENU,
                          selected=lambda: bar.flyout is self.blend_flyout)
        blend.on_click = lambda: bar.toggle_flyout(self.blend_flyout, blend)
        opacity = Slider("Opacity", lambda: getattr(active(), 'opacity', 1.0), a.set_layer_opacity,
                         value_range=(0.0, 1.0), fmt=_percent, size=(INNER - 106.0, 24.0), corner=12.0, radial=False,
                         on_end=a.end_layer_opacity,
                         key='LAYERS_OPACITY')
        props = Column([Row([self.name_field, layer_more], gap=4.0), Row([blend, opacity], gap=6.0)], gap=5.0)

        # ---- the list ----
        self.rows = [LayerRow(self, k) for k in range(ROWS_LIMIT)]
        self.list = LayerList(self, self.rows)
        self.scrollbar = LayerScrollBar(self, key='LAYERS_SCROLL')
        scroll = LayerScrollArea(self, [self.list, self.scrollbar], gap=ROW_GAP, align='top')
        self.stack_group = stack_group = PlainGroup(
                                 lambda: f"Layers of {_fit(a.layer_texture_name(), 26)}"
                                         + (f"  ({self._page_text()})" if a.layer_count() > self.rows_shown() else ""),
                                 Column([tools, props, scroll], gap=6.0), painter=paint_layers,
                                 width=PAGE_WIDTH)

        # ---- mask (only while the active layer has one: the row's '+' chip adds it) ----
        w5 = (INNER - 4 * 4.0) / 5.0
        mask_on = Row([
            button("Edit", 'LAYERS_EDIT_MASK', 'EDIT_MASK', width=w5,
                   selected=lambda: bool(a.layer_stack() and a.layer_stack().editing_mask())),
            button("Use", 'LAYERS_USE_MASK', 'MASK_ENABLED', width=w5,
                   selected=lambda: getattr(active(), 'mask_enabled', False)),
            button("Invert", 'LAYERS_INVERT_MASK', 'INVERT_MASK', width=w5),
            button("Apply", 'LAYERS_APPLY_MASK', 'APPLY_MASK', width=w5),
            button("", 'LAYERS_DELETE_MASK', 'DELETE_MASK', icon_trash, width=w5, danger=True),
        ], gap=4.0)
        mask_group = ShownColumn([PlainGroup("Mask (black hides, white shows)", mask_on, width=PAGE_WIDTH)],
                                 shown=has_mask)

        on = ShownColumn([stack_group, mask_group], gap=8.0, shown=has)
        # ---- bottom: status, More (Merge Visible / Flatten / Apply) bottom right ----
        status = TextBlock(lambda: [_fit(a.layer_status(), 44)], size=9.0, width=PAGE_WIDTH - 58.0)
        more = self._opener("More", 'LAYERS_MORE', lambda: self.more_flyout, None, 52.0, enabled=has)
        self.content = Column([off, on, Row([status, more], gap=6.0)], gap=8.0)
        self.blend_flyout = self._build_blend_flyout()
        self.add_flyout = self._build_add_flyout()
        self.image_flyout = self._build_image_flyout()
        self.more_flyout = self._build_more_flyout()
        self.layer_flyout = self._build_layer_flyout()
        self.duplicate_flyout = self._build_duplicate_flyout()
        self.flyouts = (self.blend_flyout, self.add_flyout, self.image_flyout, self.more_flyout,
                        self.layer_flyout, self.duplicate_flyout)
        for flyout in self.flyouts:     # popups: hidden until their button opens them
            flyout.visible = False

    def _add_button(self):
        self.add_button = self._opener("New", 'LAYERS_ADD', lambda: self.add_flyout, None, 44.0,
                                       selected=lambda: self.bar.flyout in (self.add_flyout, self.image_flyout))
        return self.add_button

    def _opener(self, label, key, flyout, painter, width, **kwargs):
        """A button opening a popup (``flyout()``) under it, on the press: its name in the
        button font (the menu dots -- ``options=MENU`` -- already say it opens a popup)."""
        kwargs.setdefault('selected', lambda: self.bar.flyout is flyout())
        layout = 'row' if label else 'icon'
        opener = PenButton(label, painter=painter, layout=layout, size=(width, 26.0), font_size=9.0, key=key,
                           options=MENU, **kwargs)
        opener.on_click = lambda: self.bar.toggle_flyout(flyout(), opener)
        return opener

    # ---- slots / paging --------------------------------------------------------------

    def _offset(self):
        try:
            value = int(self.a.get_state('pen_layers_scroll') or 0)
        except (TypeError, ValueError):
            value = 0
        return max(0, min(self._max_offset(), value))

    def _max_offset(self):
        return max(0, self.a.layer_count() - self.rows_shown())

    def rows_shown(self):
        """How many rows the list shows at most (the window's bottom bar sets it)."""
        try:
            value = int(self.a.get_state('pen_layers_rows') or MAX_ROWS)
        except (TypeError, ValueError):
            value = MAX_ROWS
        return max(MIN_ROWS, min(ROWS_LIMIT, value))

    def wheel_area(self):
        """Where the mouse wheel scrolls the list: the layers' group."""
        return self.stack_group.rect

    # ---- the window's bottom bar: more / fewer rows (``WindowLayout._window(length=)``) ----

    def length_enabled(self):
        """Only while there are more layers than the fewest rows (else nothing changes)."""
        return self.a.layer_stack() is not None and self.a.layer_count() > MIN_ROWS

    def length_begin(self):
        self._length_start = min(self.rows_shown(), max(MIN_ROWS, self.a.layer_count()))

    def length_drag(self, dy, theme):
        step = max(1.0, theme.px(ROW_H + ROW_GAP))
        rows = self._length_start + int(round(-dy / step))
        rows = max(MIN_ROWS, min(ROWS_LIMIT, max(MIN_ROWS, self.a.layer_count()), rows))
        self.a.set_state('pen_layers_rows', rows)

    def length_end(self, cancelled):
        if cancelled:
            self.a.set_state('pen_layers_rows', self._length_start)

    def scroll(self, step):
        self.scroll_to(self._offset() + step)

    def scroll_to(self, offset):
        self.a.set_state('pen_layers_scroll', max(0, min(self._max_offset(), int(offset))))

    def _page_text(self):
        n = self.a.layer_count()
        top = n - self._offset()
        return f"{max(1, top - self.rows_shown() + 1)}-{top} of {n}"

    def slot_layer(self, slot):
        """Index of the layer shown in row ``slot`` (0 = the top row), or None."""
        n = self.a.layer_count()
        index = n - 1 - (self._offset() + slot)
        return index if 0 <= index < n and slot < self.rows_shown() else None

    # ---- eye / padlock sweeps -----------------------------------------------------------

    def _toggle_value(self, action, index):
        return bool(getattr(self.a.layer(index), SWEEP_FIELDS[action], False))

    def sweep_begin(self, action, slot):
        """Press on a row's eye / padlock: toggle it; the new state is what a drag sets."""
        index = self.slot_layer(slot)
        if index is None or self.a.layer(index) is None:
            self.sweep = None
            return
        target = not self._toggle_value(action, index)
        self.a.layer_run(action, index)
        self.sweep = (action, target, {index})

    def sweep_over(self, y):
        """The pointer at screen ``y`` while sweeping: the row there gets the sweep's state."""
        if self.sweep is None:
            return
        action, target, done = self.sweep
        half = self.bar.overlay.theme.px(ROW_GAP) * 0.5 + 0.5
        for row in self.rows:
            if not row.visible or not (row.rect.y0 - half <= y <= row.rect.y1 + half):
                continue
            index = self.slot_layer(row.slot)
            if index is None or index in done:
                return
            done.add(index)
            if self._toggle_value(action, index) != target:
                self.a.layer_run(action, index)
            return

    # ---- drag & drop -----------------------------------------------------------------

    def drag_to(self, slot, y):
        src = self.slot_layer(slot)
        if src is None:
            self.drag = None
            return
        self.drag = (src, self.list.gap_at(y))

    def drop(self):
        drag, self.drag = self.drag, None
        stack = self.a.layer_stack()
        if drag is None or stack is None:
            return
        src, gap = drag
        dst = stack.drop_index(src, gap)
        if dst != src:
            self.a.layer_move(src, dst)

    # ---- confirmations ---------------------------------------------------------------

    def enable(self):
        """Enable Layers; a protected (linked) texture asks to use a local copy instead."""
        needs_copy = getattr(self.a, 'layer_needs_copy', None)
        if needs_copy is not None and needs_copy():
            self.bar.confirm([f"'{_fit(self.a.layer_texture_name(), 30)}' is protected (linked).",
                              "Use a local copy of it with layers?",
                              "The original stays unchanged."],
                             lambda: self.a.layer_run('LOCAL_COPY'), "Make Copy")
            return
        self.a.layer_run('ENABLE')

    def delete(self):
        layer = self.a.layer(self.a.layer_active())
        if layer is None:
            return
        self.bar.confirm([f"Delete the layer '{_fit(layer.name, 24)}'?", "Undo brings it back."],
                         lambda: self.a.layer_run('DELETE'), "Delete")

    def flatten(self):
        hidden = sum(1 for layer in self.a.layer_stack().layers if not layer.visible) if self.a.layer_stack() else 0
        lines = ["Merge every layer into one?"]
        if hidden:
            lines.append(f"{hidden} hidden layer(s) will be dropped.")
        if self.a.layer_stack() is not None and self.a.layer_stack().animated():
            lines.append("Animated layers keep only the frame shown.")
        self.bar.confirm(lines, lambda: self.a.layer_run('FLATTEN'), "Flatten")

    def apply(self):
        self.bar.confirm(["Keep the merged result as the texture", "and remove its layers?"],
                         lambda: self.a.layer_run('APPLY'), "Apply")

    # ---- the popups (flyouts of the menu layer, under their buttons) -------------------

    def _entry(self, label, key, painter, action, **kwargs):
        def run():
            self.bar.close_flyout()
            action()
        return PenFlyoutButton(label, painter=painter, layout='row', size=(176.0, 30.0), font_size=9.5, key=key,
                               on_click=run, **kwargs)

    def _popup(self, title, entries):
        panel = PenPanel(Column(entries, gap=4.0), title=title, padding=8.0)
        panel.below_opener = True
        return panel

    def _build_add_flyout(self):
        """'+': a new empty layer, or a mask on the active layer."""
        a = self.a
        no_mask = lambda: not getattr(a.layer(a.layer_active()), 'has_mask', True)
        return self._popup("New", [
            self._entry("Pixel Layer", 'LAYERS_NEW_PIXEL', paint_layers, lambda: a.layer_run('ADD')),
            self._entry("Mask Layer", 'LAYERS_NEW_MASK', icon_mask, lambda: a.layer_run('ADD_MASK'),
                        enabled=no_mask),
            self._entry("Image...", 'LAYERS_NEW_IMAGE', icon_image, self.open_images),
        ])

    # ---- Image...: a project image as a new layer ----------------------------------------

    def open_images(self):
        """Show the image list under the '+' (the New popup closed first)."""
        self.a.set_state('pen_layers_image_page', 0)
        self.bar.toggle_flyout(self.image_flyout, self.add_button)

    def _image_pages(self):
        return max(1, (len(self.a.layer_image_choices()) + IMAGE_ROWS - 1) // IMAGE_ROWS)

    def _image_page(self):
        try:
            page = int(self.a.get_state('pen_layers_image_page') or 0)
        except (TypeError, ValueError):
            page = 0
        return max(0, min(self._image_pages() - 1, page))

    def turn_images(self, step):
        self.a.set_state('pen_layers_image_page', max(0, min(self._image_pages() - 1, self._image_page() + step)))

    def image_at(self, slot):
        """The image listed in row ``slot`` of the current page, or None."""
        images = self.a.layer_image_choices()
        i = self._image_page() * IMAGE_ROWS + slot
        return images[i] if 0 <= i < len(images) else None

    def _size_hint(self):
        target = self.a.layer_target()
        if target is None:
            return ""
        w, h = target.size
        return f"{w} x {h} first; other sizes are scaled (nearest)."

    def choose_image(self, slot):
        img = self.image_at(slot)
        self.bar.close_flyout()
        if img is not None:
            self.a.layer_add_image(img)

    def _build_image_flyout(self):
        def entry(slot):
            def label():
                img = self.image_at(slot)
                if img is None:
                    return ""
                w, h = img.size
                target = self.a.layer_target()
                scaled = target is not None and (w, h) != tuple(target.size)
                return f"{_fit(img.name, 22)}  {w} x {h}{'  scaled' if scaled else ''}"

            def thumb(dc, x, y, size, alpha):
                draw_image(self.image_at(slot), Rect.from_center(x, y, size, size))

            return ShownFlyoutButton(label, painter=thumb, layout='row', size=(230.0, 30.0), font_size=9.0,
                                     key=f'LAYERS_IMAGE_{slot}', on_click=lambda: self.choose_image(slot),
                                     shown=lambda: self.image_at(slot) is not None)

        def arrow(key, step, painter, enabled):
            return PenButton("", painter=painter, layout='icon', size=(40.0, 24.0), key=key,
                             on_click=lambda: self.turn_images(step), enabled=enabled)

        empty = _ShownText(["No other images in this project."], size=9.0, width=230.0,
                           shown=lambda: not self.a.layer_image_choices())
        pager = ShownRow([
            arrow('LAYERS_IMAGE_PREV', -1, icon_move(1), lambda: self._image_page() > 0),
            TextBlock(lambda: [f"{self._image_page() + 1} / {self._image_pages()}"], size=9.0, color=TEXT_COLOR),
            arrow('LAYERS_IMAGE_NEXT', 1, icon_move(-1), lambda: self._image_page() < self._image_pages() - 1),
        ], gap=8.0, shown=lambda: self._image_pages() > 1)
        hint = TextBlock(lambda: [self._size_hint()], size=8.5, width=230.0)
        rows = [entry(k) for k in range(IMAGE_ROWS)]
        return self._popup("Add Image as Layer", [empty, *rows, pager, hint])

    def _build_more_flyout(self):
        """More: Merge Visible, Flatten, Apply."""
        return self._popup("Layers", [
            self._entry("Merge Visible", 'LAYERS_MERGE_VISIBLE', icon_merge_down,
                        lambda: self.a.layer_run('MERGE_VISIBLE')),
            self._entry("Flatten", 'LAYERS_FLATTEN', paint_layers, self.flatten),
            self._entry("Apply Layers", 'LAYERS_APPLY', icon_check, self.apply),
            self._entry("Show Layer Image", 'LAYERS_SHOW_IMAGE', icon_image, self.a.toggle_layer_show_image,
                        selected=self.a.layer_show_image_enabled),
        ])

    # ---- the active layer's Layer popup: animation, copy frame, export ------------------------

    def _active_layer(self):
        return self.a.layer(self.a.layer_active())

    def _animated(self):
        return bool(getattr(self._active_layer(), 'animated', False))

    def _tiles(self):
        layer = self._active_layer()
        return layer.tiles if layer is not None and layer.animated else 0

    def set_tiles(self, tiles):
        """Animate the active layer N x N (0: still); fewer frames than now asks first."""
        self.bar.close_flyout()
        layer = self._active_layer()
        if layer is None or tiles == self._tiles():
            return
        action = f'ANIM_{tiles}' if tiles else 'ANIM_STILL'
        now, after = layer.frame_count, (tiles * tiles if tiles else 1)
        if after < now:
            lines = ([f"Make '{_fit(layer.name, 22)}' a still layer?", "Only the frame shown now stays."]
                     if not tiles else [f"Animate '{_fit(layer.name, 22)}' {tiles} x {tiles}?",
                                        f"Frames {after + 1}-{now} are dropped."])
            self.bar.confirm(lines + ["Undo brings them back."], lambda: self.a.layer_run(action),
                             "Still" if not tiles else "Animate")
            return
        self.a.layer_run(action)

    def _build_layer_flyout(self):
        """The active layer's Layer popup: still / N x N animation, copy the frame shown as a layer,
        export (an animated layer: its sprite sheet), the Animation window."""
        tiles = [PenFlyoutButton("Still", size=(TILE_W, 26.0), font_size=9.0, key='LAYERS_ANIM_STILL',
                                 selected=lambda: self._tiles() == 0, on_click=lambda: self.set_tiles(0))]
        tiles += [PenFlyoutButton(f"{n}x{n}", size=(TILE_W, 26.0), font_size=9.0, key=f'LAYERS_ANIM_{n}',
                                  selected=lambda n=n: self._tiles() == n, on_click=lambda n=n: self.set_tiles(n))
                  for n in TILE_CHOICES]
        grid = Grid(tiles, columns=4, gap=4.0)
        animated = self._animated

        def export_label():
            return "Export Sprite Sheet" if animated() else "Export as Image"

        def open_animation():
            self.bar.close_flyout()
            self.bar.open_window('animation')

        entries = [
            Label("Animation (N x N tiles)", size=9.0),
            grid,
            self._entry("Copy Frame as Layer", 'LAYERS_COPY_FRAME', paint_layers,
                        lambda: self.a.layer_run('COPY_FRAME'), enabled=animated),
            self._entry(export_label, 'LAYERS_EXPORT', icon_sheet(lambda: self._tiles() or 2),
                        lambda: self.a.layer_run('EXPORT')),
            self._entry("Animation Window", 'LAYERS_OPEN_ANIMATION', paint_animation, open_animation),
        ]
        return self._popup("Layer", entries)

    # ---- Duplicate: an animated layer asks what to copy ------------------------------------

    def _duplicate_button(self):
        button = PenButton("", painter=icon_duplicate, layout='icon', size=(40.0, 26.0), key='LAYERS_DUPLICATE',
                           options=lambda: MENU if self._animated() else None,
                           selected=lambda: self.bar.flyout is self.duplicate_flyout)

        def click():
            if self._animated():
                self.bar.toggle_flyout(self.duplicate_flyout, button)
            else:
                self.a.layer_run('DUPLICATE')
        button.on_click = click
        self.duplicate_button = button
        return button

    def _build_duplicate_flyout(self):
        def frames():
            layer = self._active_layer()
            return getattr(layer, 'frame_count', 1)

        def frame_no():
            info = self.a.anim_info() if hasattr(self.a, 'anim_info') else None
            layer = self._active_layer()
            if info is None or layer is None:
                return 1
            return info[0] % max(1, layer.frame_count) + 1

        return self._popup("Duplicate", [
            self._entry(lambda: f"The Animation ({frames()} frames)", 'LAYERS_DUPLICATE_ANIMATION', paint_animation,
                        lambda: self.a.layer_run('DUPLICATE')),
            self._entry(lambda: f"Only Frame {frame_no()} (still)", 'LAYERS_DUPLICATE_FRAME', icon_duplicate,
                        lambda: self.a.layer_run('DUPLICATE_FRAME')),
        ])

    # ---- the blend mode popup --------------------------------------------------------

    def sync_blend_preview(self, hot):
        """Hover preview: while an entry of the open blend popup is under the pointer, the
        active layer is merged with that mode; otherwise its own mode is back."""
        key = getattr(hot, 'key', None) or ''
        if not (self.bar.flyout is self.blend_flyout and key.startswith(BLEND_KEY)):
            self.end_blend_preview()
            return
        blend = key[len(BLEND_KEY):]
        if self._blend_preview is None:
            index = self.a.layer_active()
            layer = self.a.layer(index)
            if layer is None:
                return
            self._blend_preview = (index, layer.blend)
        self.a.preview_layer_blend(blend, self._blend_preview[0])

    def end_blend_preview(self):
        """Put the previewed layer's own blend mode back (no undo step)."""
        preview, self._blend_preview = self._blend_preview, None
        if preview is not None:
            index, blend = preview
            self.a.preview_layer_blend(blend, index)

    def _build_blend_flyout(self):
        a, bar = self.a, self.bar

        def choose(blend_id):
            self.end_blend_preview()      # the undo step goes from the real blend mode
            a.set_layer_blend(blend_id)
            bar.close_flyout()

        def current():
            if self._blend_preview is not None:
                return self._blend_preview[1]
            return getattr(a.layer(a.layer_active()), 'blend', None)

        def entry(blend_id):
            return PenFlyoutButton(blend_modes.label(blend_id), key=BLEND_KEY + blend_id,
                                   size=BLEND_ENTRY_SIZE,
                                   selected=lambda b=blend_id: current() == b,
                                   on_click=lambda b=blend_id: choose(b))

        columns = []
        for title, group in (("Common", 'COMMON'),) + BLEND_GROUPS:
            columns.append(Column([Label(title, size=10.0)] + [entry(b) for b in blend_modes.ids(group)], gap=3.0))
        panel = PenPanel(Row(columns, gap=10.0, align='top'), title="Layer Mode", padding=8.0)
        panel.below_opener = True
        return panel
