"""The Layers window's list: a row per layer (eye, padlock, the layer with its thumbnail, the
mask chip), dragged to reorder, swept to toggle; scrolled with a bar beside it.

Groups list their layers below them, indented (``INDENT`` per level); a group's picture
is its open / closed arrow and folder (tap: show / hide its layers), an FX layer's a
wand. A row dragged onto the middle of a group's row goes into the group (the row is
ringed), elsewhere a line shows where it lands (into the group of the layer below it)."""

import math

from ...kit import Column, Rect, Row, Widget
from ...kit import draw
from ...kit.events import PRESS
from ...kit.form import text_left
from ...kit.theme import with_alpha
from ..style import BUTTON_ROUND, CHECKER, PenButton, fmt_percent, pen_fill
from ..icons.layers import icon_disclosure, icon_fx, icon_group, icon_padlock, icon_plus, icon_visible
from ....model import blend_modes, layer_fx
from ....model.text import fit


PAGE_WIDTH = 284.0
INNER = PAGE_WIDTH - 20.0     # a group's content width
ROW_H = 32.0
ROW_GAP = 3.0
ICON_W = 24.0                 # eye / padlock
CHIP_W = 30.0                 # the mask chip
SCROLL_W = 16.0               # the scrollbar right of the rows (wide enough to grab with a pen)
ITEM_W = INNER - 2 * ICON_W - CHIP_W - SCROLL_W - 4 * ROW_GAP
MIN_THUMB = 28.0              # unscaled px: the scrollbar thumb is never shorter
DRAG_THRESHOLD = 6.0          # unscaled px before a press on a row becomes a drag
INDENT = 9.0                  # unscaled px per group level
INTO_ZONE = 0.3               # the middle of a group's row (share of its height either way): drop into it
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)


# ---------------------------------------------------------------------------
# Thumbnails
# ---------------------------------------------------------------------------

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
    draw.checker(box, CHECKER, box.width / 4, box.height / 4)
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

    def _depth(self):
        stack = self.menu.a.layer_stack()
        index = self.menu.slot_layer(self.slot)
        return stack.depth(index) if stack is not None and index is not None else 0

    def picture_rect(self, theme):
        """Where the layer's picture is drawn (indented by its group level)."""
        r, pad = self.rect, theme.px(4.0)
        x0 = r.x0 + pad * 2.0 + theme.px(INDENT) * min(self._depth(), 4)
        return Rect(x0, r.y0 + pad, x0 + r.height - 2 * pad, r.y1 - pad)

    def on_picture(self, x, y, theme):
        """``(x, y)`` taps the picture (with its margin up to the row's left edge)."""
        pic, pad = self.picture_rect(theme), theme.px(4.0)
        return Rect(self.rect.x0, self.rect.y0, pic.x1 + pad, self.rect.y1).contains(x, y)

    def activate(self, on_picture=False):
        index = self.menu.slot_layer(self.slot)
        if index is None:
            return
        layer = self.menu.a.layer(index)
        if on_picture and layer is not None and layer.is_group:
            self.menu.a.layer_run('EXPAND', index)        # the arrow / folder: show / hide its layers
        elif on_picture and layer is not None and layer.is_fx:
            self.menu.a.layer_run('SELECT', index)
        elif on_picture:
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
        if layer.is_group:
            half = thumb.width * 0.5
            icon_disclosure(layer.expanded)(dc, thumb.x0 + half * 0.45, thumb.cy, half * 1.4, alpha)
            icon_group(dc, thumb.cx + half * 0.3, thumb.cy, thumb.width * 0.95, alpha)
        elif layer.is_fx:
            draw.rounded_rect(thumb, theme.px(3.0), with_alpha(theme.surface_pressed, 0.7 * alpha))
            icon_fx(dc, thumb.cx, thumb.cy, thumb.width, alpha)
        else:
            draw_image(self.menu.a.layer_image(index), thumb)
        x = thumb.x1 + theme.px(6.0)
        size = theme.px(9.5)
        faded = 1.0 if layer.visible else 0.55
        text_left(fit(layer.name, max(8, 22 - 2 * self._depth())), x, r.cy + size * 0.55, size,
                  with_alpha(theme.text, 0.95 * alpha * faded), theme.font_id)
        info = f"{blend_modes.label(layer.blend)}  {fmt_percent(layer.opacity)}"
        if layer.is_group:
            info = ("Pass Through" if layer.passthrough else "Group") + f"  {fmt_percent(layer.opacity)}"
        elif layer.is_fx:
            info = f"{layer_fx.summary(layer.fx, layer.params)}  {fmt_percent(layer.opacity)}"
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


class LayerRow(Row):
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
        super().__init__([eye, lock, item, chip], gap=ROW_GAP, visible=lambda: index() is not None)
        self.slot = slot


class LayerList(Column):
    """The rows (top layer first); while a row is dragged, a line where it would land."""

    def __init__(self, menu, rows):
        super().__init__(rows, gap=ROW_GAP)
        self.menu = menu
        self.rows = rows

    def drop_at(self, y):
        """``(gap, into)`` at screen ``y``: the gap (0 = below the lowest layer) nearest to it
        -- below a row, below its whole block (a closed group's layers) -- or the group whose
        row's middle it is on (``into``; else None)."""
        stack = self.menu.a.layer_stack()
        last = None
        for row in self.rows:
            index = self.menu.slot_layer(row.slot)
            if index is None or not row.visible:
                continue
            layer = self.menu.a.layer(index)
            if layer is not None and layer.is_group and abs(y - row.rect.cy) <= row.rect.height * INTO_ZONE:
                return index + 1, index
            if y >= row.rect.cy:
                return index + 1, None
            last = stack.block_start(index) if stack is not None else index
        return (last if last is not None else 0), None

    def gap_at(self, y):
        """The gap (0 = below the lowest layer) nearest to screen ``y``."""
        return self.drop_at(y)[0]

    def draw(self, dc):
        super().draw(dc)
        drag = self.menu.drag
        if drag is None or not self.visible:
            return
        src, gap, into = drag
        stack = self.menu.a.layer_stack()
        if stack is None or not stack.drop_changes(src, gap, into):
            return
        theme = dc.theme
        color = with_alpha(theme.accent, dc.alpha)
        if into is not None:            # onto a group: its row ringed
            for row in self.rows:
                if row.visible and self.menu.slot_layer(row.slot) == into:
                    item = row.children[2]
                    draw.rounded_rect_outline(item.rect, theme.px(BUTTON_ROUND), color, width=theme.px(2.5))
            return
        half = theme.px(ROW_GAP) * 0.5
        y = None
        below = [(self.menu.slot_layer(row.slot), row) for row in self.rows
                 if row.visible and self.menu.slot_layer(row.slot) is not None]
        above_rows = [row for index, row in below if index >= gap]
        under_rows = [row for index, row in below if index < gap]
        if under_rows:
            y = under_rows[0].rect.y1 + half     # the first row below the gap: its top
        elif above_rows:
            y = above_rows[-1].rect.y0 - half
        if y is None:
            return
        x0, x1 = self.rect.x0, self.rect.x1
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
        n = min(self.menu.row_count(), self.menu.rows_shown())
        h = n * theme.px(ROW_H) + max(0, n - 1) * theme.px(ROW_GAP)
        return theme.px(SCROLL_W), max(h, 0.0)

    def thumb(self, theme):
        """``(top, height)`` of the thumb in screen px."""
        r = self.rect
        count = max(1, self.menu.row_count())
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
