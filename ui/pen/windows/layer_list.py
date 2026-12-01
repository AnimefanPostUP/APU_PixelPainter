"""The Layers window's list: a row per layer (eye, padlock, the layer with its thumbnail, the
mask chip, *...* -- the layer's menu), dragged to reorder, swept to toggle; scrolled with a
bar beside it.

Scrolling is smooth: the list shows a fractional offset (``LayersMenu.view_offset``) that
eases toward the scroll position; the rows are shifted by its fraction (one more row than
shown is built) and cut off at the list's edges (``kit.draw.clipped``). While a row is
dragged the wheel scrolls (``LayerItem.drag_wheel``) and holding it near / past the list's
top or bottom edge scrolls it, the faster the farther out (``LayersMenu.advance_scroll``).

Selection (``LayersMenu.selection``): a tap selects one layer; Shift+tap adds / removes a
layer (Shift+tap on the active one deselects it), Ctrl+tap selects every row from the active
one to it -- as in Blender. Selected rows are highlighted and dragged together. A double tap
on a row renames its layer in place (a text field over the name).

FX layers have no lock: their padlock column is a button with their category's icon that
opens the FX Settings window on them -- so their row has no picture (the icon is on that
button). Their rows are tinted in their category's color (``metrics.FX_TINTS``). FX layers can be children of a pixel layer (they filter only that
layer): listed indented under it with a hook, the layer gets an arrow (tap: show / hide
them) and "+N FX". Dragging an FX row onto the middle of a pixel layer's row puts it there.

The hierarchy is drawn like a tree (:meth:`LayerItem._draw_tree`): every level indented by
``INDENT``, a vertical line per level that goes on below the row, an elbow / tee into each
member's picture, a stem down from an open group's (a layer's with FX) picture to its first
member; an FX layer's connector to its layer in its category's color.

Groups list their layers below them, indented (``INDENT`` per level); a group's picture
is its open / closed arrow and folder (tap: show / hide its layers), an FX layer's a
wand. A row dragged onto the middle of a group's row goes into the group (the row is
ringed), elsewhere a line shows where it lands (into the group of the layer below it); onto
the toolbar's Delete: deletes the layer (asks first).

A filter dragged in from the FX window (the payload ``('fx', fx id, None)``) is dropped the
same way: a line where the new FX layer lands, a pixel layer's row ringed (on that layer)."""

import math

from ...kit import Column, Rect, Row, TextField, Widget
from ...kit import draw
from ...kit.events import PRESS
from ...kit.form import text_left
from ...kit.theme import with_alpha
from ..style import BUTTON_ROUND, CHECKER, PenButton, fmt_percent, pen_fill
from ..icons.layers import (icon_disclosure, icon_fx_category, icon_group, icon_padlock,
                            icon_visible)
from ...kit.widget import _resolve
from ..metrics import FX_TINTS, TINT_FX
from ....model import blend_modes, layer_fx
from ....model.text import fit


PAGE_WIDTH = 284.0
INNER = PAGE_WIDTH - 20.0     # a group's content width
ROW_H = 32.0
ROW_GAP = 3.0
ICON_W = 24.0                 # eye / padlock
CHIP_W = 30.0                 # the mask chip
MORE_W = 22.0                 # the row's '...' (the layer's menu)
SCROLL_W = 16.0               # the scrollbar right of the rows (wide enough to grab with a pen)
ITEM_W = INNER - 2 * ICON_W - CHIP_W - MORE_W - SCROLL_W - 5 * ROW_GAP
FX_TINT_AMOUNT = 0.38         # how strongly an FX row takes its category's color
MIN_THUMB = 28.0              # unscaled px: the scrollbar thumb is never shorter
DRAG_THRESHOLD = 6.0          # unscaled px before a press on a row becomes a drag
INDENT = 11.0                 # unscaled px per hierarchy level
TREE_LINE = 1.2               # unscaled px: the hierarchy lines' width
TREE_ALPHA = 0.45             # ... their opacity (the text's muted color)
INTO_ZONE = 0.3               # the middle of a group's row (share of its height either way): drop into it
RENAME_H = 20.0               # unscaled px: the rename field's height
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)


def fx_tint(layer):
    """The color of an FX layer's category (None for other layers)."""
    if layer is None or not layer.is_fx:
        return None
    return FX_TINTS.get(layer_fx.category(layer.fx), TINT_FX)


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
    try:
        import gpu
        draw.texture(gpu.texture.from_image(img), box.x0, box.y0, box.width, box.height)   # over the checker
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
        self._src = None        # the layer pressed (the row may show another one once the list scrolls)
        self.field = self.add(TextField(self._name, self._commit_name, size=(80.0, RENAME_H), font_size=9.5,
                                        max_length=40, key=f'LAYERS_RENAME_{slot}', visible=self._renaming))

    @property
    def draggable(self):
        return self.menu.slot_layer(self.slot) is not None

    @property
    def is_selected(self):
        """Selected (the active layer and the others of a multi-selection): highlighted."""
        index = self.menu.slot_layer(self.slot)
        return index is not None and index in self.menu.selection()

    def is_active(self):
        index = self.menu.slot_layer(self.slot)
        stack = self.menu.stack()
        return stack is not None and index == stack.active

    # ---- renaming in place (a double tap) -------------------------------------------------

    def _layer(self):
        return self.menu.layer(self.menu.slot_layer(self.slot))

    def _name(self):
        return getattr(self._layer(), 'name', "")

    def _renaming(self):
        """The field shows while it edits the layer this row shows."""
        layer = self._layer()
        return self.field.editing and layer is not None and layer.uid == self.menu.renaming

    def _commit_name(self, text):
        self.menu.commit_rename(text)

    def arrange(self, rect, theme):
        self.rect = rect
        x0 = self.picture_rect(theme).x1 + theme.px(4.0)
        h = theme.px(RENAME_H)
        self.field.arrange(Rect(x0, rect.cy - h * 0.5, max(x0 + h, rect.x1 - theme.px(4.0)), rect.cy + h * 0.5),
                           theme)

    def measure(self, theme):
        """As wide as the row allows: it also takes the mask chip's place (no mask) and the
        scrollbar's (nothing to scroll), so every row ends at the same right edge."""
        width = ITEM_W
        layer = self.menu.layer(self.menu.slot_layer(self.slot))
        if not getattr(layer, 'has_mask', False):
            width += CHIP_W + ROW_GAP
        if self.menu._max_offset() <= 0:
            width += SCROLL_W + ROW_GAP
        return theme.px(width), theme.px(ROW_H)

    def _depth(self):
        """The indent level: the groups / the pixel layer the layer is in."""
        stack = self.menu.stack()
        index = self.menu.slot_layer(self.slot)
        if stack is None or index is None:
            return 0
        return stack.depth(index)

    def _fx_owner(self):
        """A pixel layer with FX layers of its own (its arrow folds them)."""
        stack = self.menu.stack()
        index = self.menu.slot_layer(self.slot)
        return (stack is not None and index is not None and stack.layers[index].is_pixel
                and stack.has_members(index))

    def picture_rect(self, theme):
        """Where the layer's picture is drawn (indented by its level; a layer with FX layers:
        after its arrow)."""
        r, pad = self.rect, theme.px(4.0)
        x0 = r.x0 + pad * 2.0 + theme.px(INDENT) * (min(self._depth(), 5) + (1 if self._fx_owner() else 0))
        layer = self.menu.layer(self.menu.slot_layer(self.slot))
        width = 0.0 if getattr(layer, 'is_fx', False) else r.height - 2 * pad   # FX: no picture
        return Rect(x0, r.y0 + pad, x0 + width, r.y1 - pad)

    def _level_x(self, theme, level):
        """Screen x of the hierarchy line of ``level`` (0: the top level's members)."""
        pad = theme.px(4.0)
        return self.rect.x0 + pad * 2.0 + theme.px(INDENT) * (level + 0.5)

    def _draw_tree(self, dc, index, layer, thumb, alpha):
        """The row's part of the hierarchy lines: for each level the line going on below it,
        its own elbow / tee into its picture, and -- an open group / a layer with FX -- the
        stem down to its first member. Lines reach into the gaps between rows (they join)."""
        stack = self.menu.stack()
        if stack is None:
            return
        theme = dc.theme
        r = self.rect
        half_gap = theme.px(ROW_GAP) * 0.5
        top, bottom = r.y1 + half_gap, r.y0 - half_gap
        width = max(1.0, theme.px(TREE_LINE))
        color = with_alpha(theme.text_muted, TREE_ALPHA * alpha)
        lines = stack.tree_lines(index)
        depth = len(lines)
        for level, more in enumerate(lines[:-1]):          # the outer levels: through the row
            if more:
                x = self._level_x(theme, level)
                draw.polyline([(x, top), (x, bottom)], color, width)
        if depth:                                          # its own connector
            own = color
            tint = fx_tint(layer) if stack.owner(index) is not None else None
            if tint is not None:                           # an FX on a layer: in its color
                own = with_alpha((*tint[:3], 1.0), 0.85 * alpha)
            x = self._level_x(theme, depth - 1)
            draw.polyline([(x, top), (x, r.cy if not lines[-1] else bottom)], color, width)
            end = thumb.x0 - theme.px(2.0)
            if self._fx_owner():
                end -= theme.px(INDENT)                    # stop before its arrow
            draw.polyline([(x, r.cy), (max(x, end), r.cy)], own, width * (1.4 if own is not color else 1.0))
        if (layer.is_group or self._fx_owner()) and layer.expanded and stack.has_members(index):
            x = self._level_x(theme, depth)                # the stem down to its members
            y = thumb.y0 if layer.is_group else r.cy - theme.px(INDENT) * 0.5
            draw.polyline([(x, y), (x, bottom)], color, width)

    def on_arrow(self, x, theme):
        """``x`` taps the arrow of a layer with FX layers (left of its picture)."""
        return self._fx_owner() and x < self.picture_rect(theme).x0

    def on_picture(self, x, y, theme):
        """``(x, y)`` taps the picture (with its margin up to the row's left edge)."""
        pic, pad = self.picture_rect(theme), theme.px(4.0)
        return Rect(self.rect.x0, self.rect.y0, pic.x1 + pad, self.rect.y1).contains(x, y)

    def activate(self, on_picture=False):
        index = self.menu.slot_layer(self.slot)
        if index is None:
            return
        layer = self.menu.layer(index)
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
        self._src = self.menu.slot_layer(self.slot)

    def drag_update(self, x, y):
        if self._press is None:
            return
        if not self._moved:
            reach = self.menu.theme().px(DRAG_THRESHOLD)
            self._moved = abs(y - self._press[1]) >= reach or math.hypot(x - self._press[0], y - self._press[1]) >= reach * 2
            if self._moved:
                self.menu.drag_start(self._src)
        if self._moved:
            self.menu.drag_to(y, x)

    def drag_wheel(self, event):
        """The mouse wheel while a row is dragged: scroll the list (the line follows)."""
        if self._moved:
            self.menu.scroll(-1 if event.type == 'WHEELUPMOUSE' else 1)

    def drag_end(self, x, y, cancelled=False):
        moved, self._moved, self._press = self._moved, False, None
        if cancelled:
            self.menu.drag_cancel()
            return
        if moved:
            self.menu.drop()
            return
        self.menu.drag_cancel()
        index = self.menu.slot_layer(self.slot)
        if index is None:
            return
        shift, ctrl = getattr(self.menu.bar, 'modifiers', (False, False))
        if shift or ctrl:                      # Shift: add / remove, Ctrl: the range (as in Blender)
            self.menu.tap_select(index, shift=shift, ctrl=ctrl)
            return
        press = self._press_at
        theme = self.menu.theme()
        if press is not None and self.on_arrow(press[0], theme):
            self.menu.a.layer_run('EXPAND', index)
            return
        on_picture = press is not None and self.on_picture(press[0], press[1], theme)
        if not on_picture and self.menu.double_tap(index):
            self.menu.begin_rename(self)
            return
        self.activate(on_picture=on_picture)
        self.menu.select_only()

    def draw_self(self, dc):
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.layer(index)
        if layer is None:
            return
        theme = dc.theme
        r = self.rect
        dragged = index in self.menu.dragged()
        alpha = dc.alpha * (0.45 if dragged else 1.0)
        radius = min(theme.px(BUTTON_ROUND), r.height * 0.5)
        tint = fx_tint(layer)
        fill, t = pen_fill(dc, self, tint, tint_amount=FX_TINT_AMOUNT) if tint else pen_fill(dc, self)
        draw.rounded_rect(r, radius, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if self.is_selected and len(self.menu.selection()) > 1:     # one of several: a thin accent ring
            draw.rounded_rect_outline(r, radius, with_alpha(theme.accent, 0.55 * alpha), width=theme.px(1.2))
        if self.is_active():
            band = theme.px(3.0)
            draw.rounded_rect(Rect(r.x0 + band * 0.8, r.y0 + band * 1.5, r.x0 + band * 1.8, r.y1 - band * 1.5),
                              band, with_alpha(theme.accent, alpha))
        if t > 0.01:
            draw.rounded_rect_outline(r, radius, with_alpha(theme.accent, t * alpha), width=theme.px(1.5))
        thumb = self.picture_rect(theme)
        self._draw_tree(dc, index, layer, thumb, alpha)
        if layer.is_group:
            half = thumb.width * 0.5
            icon_disclosure(layer.expanded)(dc, thumb.x0 + half * 0.45, thumb.cy, half * 1.4, alpha)
            icon_group(dc, thumb.cx + half * 0.3, thumb.cy, thumb.width * 0.95, alpha)
        elif layer.is_fx:
            pass                          # no picture: its settings button shows the icon
        else:
            if self._fx_owner():
                arrow = theme.px(INDENT)
                icon_disclosure(layer.expanded)(dc, thumb.x0 - arrow * 0.55, thumb.cy, arrow * 1.6, alpha)
            draw_image(self.menu.a.layer_image(index), thumb)
        x = thumb.x1 + theme.px(6.0)
        size = theme.px(9.5)
        faded = 1.0 if layer.visible else 0.55
        if self.field.visible:               # renaming: the field shows the name instead
            return
        text_left(fit(layer.name, max(8, 22 - 2 * self._depth())), x, r.cy + size * 0.55, size,
                  with_alpha(theme.text, 0.95 * alpha * faded), theme.font_id)
        info = f"{blend_modes.label(layer.blend)}  {fmt_percent(layer.opacity)}"
        if layer.is_group:
            info = ("Pass Through" if layer.passthrough else "Group") + f"  {fmt_percent(layer.opacity)}"
        elif layer.is_fx:
            info = f"{layer_fx.summary(layer.fx, layer.params)}  {fmt_percent(layer.opacity)}"
            stack = self.menu.stack()
            if stack is not None and stack.owner(index) is not None:
                info += "  this layer only"
        elif self._fx_owner():
            info += f"  +{len(self.menu.stack().members(index))} FX"
        if layer.animated:
            info += f"  {layer.anim_label()} anim"
        if layer.locked:
            info += "  locked"
        small = theme.px(8.0)
        text_left(info, x, r.cy - small * 0.75, small, with_alpha(theme.text_muted, alpha * faded), theme.font_id)


class MaskChip(PenButton):
    """A row's mask: its thumbnail (tap: paint the mask / back to the layer, ringed while
    painted); empty without a mask (the row's *...* menu adds one)."""

    def __init__(self, menu, slot, **kwargs):
        super().__init__("", layout='icon', size=(CHIP_W, ROW_H), enabled=self._has_mask, visible=self._has_mask,
                         **kwargs)
        self.menu = menu
        self.slot = slot
        self.on_click = self._click
        self.selected_binding = self._editing

    def _has_mask(self):
        return bool(getattr(self.menu.layer(self.menu.slot_layer(self.slot)), 'has_mask', False))

    def _editing(self):
        index = self.menu.slot_layer(self.slot)
        stack = self.menu.stack()
        return stack is not None and index == stack.active and stack.editing_mask()

    def _click(self):
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.layer(index)
        if layer is None or not layer.has_mask:
            return
        if hasattr(self.menu, 'edit_mask'):
            self.menu.edit_mask(index)       # a model mask opens the Mask window
            return
        self.menu.a.layer_run('EDIT_MASK', index)

    def draw_self(self, dc):
        index = self.menu.slot_layer(self.slot)
        layer = self.menu.layer(index)
        if layer is None or not layer.has_mask:
            return                       # no mask: an empty slot
        super().draw_self(dc)
        theme = dc.theme
        r = self.rect
        pad = theme.px(4.0)
        side = min(r.width, r.height) - 2 * pad
        box = Rect.from_center(r.cx, r.cy, side, side)
        draw_image(self.menu.a.layer_image(index, mask=True), box)
        if getattr(layer, 'has_model_mask', False):    # a model mask: a small triangle in the corner
            t = side * 0.32
            draw.triangle((box.x1 - t, box.y0), (box.x1, box.y0), (box.x1, box.y0 + t),
                          (1.0, 0.55, 0.15, dc.alpha))
        if not layer.mask_enabled:   # crossed out while the mask is off
            draw.polyline([(box.x0, box.y0), (box.x1, box.y1)], (0.95, 0.3, 0.3, dc.alpha), max(1.0, theme.px(1.5)))
        if self._editing():
            d = theme.px(1.5)
            draw.rect_outline(Rect(box.x0 - d, box.y0 - d, box.x1 + d, box.y1 + d),
                              with_alpha(theme.accent, dc.alpha), width=theme.px(2.0))


class SweepToggle(PenButton):
    """A row's eye / padlock: a press toggles it; dragging up / down from there sets every
    toggle of that column the pointer passes over to the same state (show / hide, lock /
    unlock several layers in one stroke). An FX layer's padlock is its settings button: a
    press opens the FX Settings window on it, a press while it is open there closes it."""

    draggable = True

    def __init__(self, menu, slot, action, painter, **kwargs):
        super().__init__("", painter=painter, layout='icon', size=(ICON_W, ROW_H), **kwargs)
        self.menu = menu
        self.slot = slot
        self.action = action
        self.on_click = self._click   # keyboard / confirm keys
        if action == 'LOCK':          # an FX layer's button: pressed while its settings window is open
            self.selected_binding = self._fx_shown

    def _fx_button(self):
        layer = self.menu.layer(self.menu.slot_layer(self.slot))
        return self.action == 'LOCK' and getattr(layer, 'is_fx', False)

    def _fx_shown(self):
        return (self._fx_button() and self.menu.fx_settings_open()
                and self.menu.slot_layer(self.slot) == self.menu.active_index())

    def _click(self):
        index = self.menu.slot_layer(self.slot)
        if self._fx_button():
            self.menu.toggle_fx_settings(index)
        else:
            self.menu.a.layer_run(self.action, index)

    def drag_begin(self, x, y):
        if self._fx_button():
            self.menu.sweep = None
            self.menu.toggle_fx_settings(self.menu.slot_layer(self.slot))
            return
        self.menu.sweep_begin(self.action, self.slot)

    def drag_update(self, x, y):
        self.menu.sweep_over(y)

    def drag_end(self, x, y, cancelled=False):
        self.menu.sweep = None


def _lock_or_fx(layer):
    """The padlock -- an FX layer's settings button: its category's icon."""
    padlock = icon_padlock(lambda: getattr(layer(), 'locked', False))

    def paint(dc, x, y, size, alpha):
        current = layer()
        if getattr(current, 'is_fx', False):
            icon_fx_category(layer_fx.category(current.fx))(dc, x, y, size, alpha)
        else:
            padlock(dc, x, y, size, alpha)
    return paint


class RowMenuButton(PenButton):
    """A row's '...': the layer's menu (Add Mask, groups, hook, animation, export ...)."""

    def __init__(self, menu, slot, **kwargs):
        super().__init__("...", layout='row', size=(MORE_W, ROW_H), font_size=10.0, **kwargs)
        self.menu = menu
        self.slot = slot
        self.on_click = lambda: menu.open_row_menu(slot, self)
        self.selected_binding = lambda: menu.row_menu_open(slot)


class LayerRow(Row):
    def __init__(self, menu, slot):
        a = menu.a
        index = lambda: menu.slot_layer(slot)
        layer = lambda: menu.layer(index())
        eye = SweepToggle(menu, slot, 'VISIBLE', icon_visible(lambda: getattr(layer(), 'visible', True)),
                          key=f'LAYERS_VISIBLE_{slot}')
        lock = SweepToggle(menu, slot, 'LOCK', _lock_or_fx(layer), key=f'LAYERS_LOCK_{slot}',
                           tint=lambda: fx_tint(layer()))
        item = LayerItem(menu, slot, key=f'LAYERS_ROW_{slot}')
        chip = MaskChip(menu, slot, key=f'LAYERS_MASK_{slot}')
        more = RowMenuButton(menu, slot, key=f'LAYERS_ROWMENU_{slot}')
        super().__init__([eye, lock, item, chip, more], gap=ROW_GAP, visible=lambda: index() is not None)
        self.slot = slot


class LayerList(Column):
    """The rows (top layer first); while a row is dragged, a line where it would land."""

    drop_outline = False     # a dragged filter: the line / ring shows where it goes, not a box
    clips_children = True    # rows wholly outside are not drawn; partly outside ones are cut off (draw)

    def __init__(self, menu, rows):
        super().__init__(rows, gap=ROW_GAP)
        self.menu = menu
        self.rows = rows

    # ---- smooth scrolling: the rows shifted by the shown offset's fraction --------------

    def measure(self, theme):
        """As tall as the rows shown (the extra, partly shown row while scrolling adds nothing)."""
        n = min(self.menu.row_count(), self.menu.rows_shown())
        if n <= 0:
            return 0.0, 0.0
        width = max((row.measure(theme)[0] for row in self._visible_children()), default=0.0)
        return width, n * theme.px(ROW_H) + (n - 1) * theme.px(ROW_GAP)

    def arrange(self, rect, theme):
        self.rect = rect
        gap = theme.px(ROW_GAP)
        _base, frac = self.menu.scroll_pos()
        y = rect.y1 + frac * (theme.px(ROW_H) + gap)
        for child in self._visible_children():
            w, h = child.measure(theme)
            child.arrange(Rect.from_size(rect.cx - w * 0.5, y - h, w, h), theme)
            y -= h + gap
        self.menu.refresh_drag()       # the rows moved under a dragged row: where it lands now

    def pick(self, x, y):
        """Only inside the list: a row scrolled partly out is not hit where it is cut off."""
        if not self.visible or not (self.rect.y0 - 1.0 <= y <= self.rect.y1 + 1.0):
            return None
        return super().pick(x, y)

    # ---- a filter dragged in from the FX window ----------------------------------------

    def accepts(self, payload):
        return bool(payload) and payload[0] == 'fx'

    def accept_drop(self, payload, source):
        """A filter dropped on the rows: a new FX layer where the line showed."""
        point = getattr(self.menu.bar, 'drop_point', None)
        gap, into = self.drop_at(point[1], fx=True) if point is not None else (None, None)
        self.menu.a.layer_add_fx(payload[1], gap, into)

    def _fx_drag(self):
        """``(gap, into)`` of a filter dragged over the rows, or None."""
        bar = self.menu.bar
        preview = getattr(bar, 'drag_preview', None)
        if preview is None or not self.accepts(preview[0]):
            return None
        payload, x, y, source = preview
        target = getattr(bar, '_drop_target', None)
        if target is None or target(x, y, source, payload) is not self:
            return None
        return self.drop_at(y, fx=True)

    def drop_at(self, y, src=None, fx=False):
        """``(gap, into)`` at screen ``y``: the gap (0 = below the lowest layer) nearest to it
        -- below a row, below its whole block (a closed group's layers) -- or the group whose
        row's middle it is on (``into``; else None). Dragging an FX layer (``src``), the middle
        of a pixel layer's row puts it on that layer (so does a new filter: ``fx``)."""
        stack = self.menu.stack()
        moving = self.menu.layer(src) if src is not None else None
        fx = fx or getattr(moving, 'is_fx', False)
        last = None
        for row in self.rows:
            index = self.menu.slot_layer(row.slot)
            if index is None or not row.visible:
                continue
            layer = self.menu.layer(index)
            takes = layer is not None and (layer.is_group or (layer.is_pixel and fx))
            if takes and index != src and abs(y - row.rect.cy) <= row.rect.height * INTO_ZONE:
                return index + 1, index
            if y >= row.rect.cy:
                return index + 1, None
            last = stack.block_start(index) if stack is not None else index
        return (last if last is not None else 0), None

    def gap_at(self, y):
        """The gap (0 = below the lowest layer) nearest to screen ``y``."""
        return self.drop_at(y)[0]

    def draw(self, dc):
        if not self.visible:
            return
        with draw.clipped(self.rect):
            super().draw(dc)
        drag = self.menu.drag
        stack = self.menu.stack()
        if drag is not None:
            src, gap, into = drag
            if self.menu.drag_delete or stack is None or not self.menu.drop_changes():
                return
        else:
            new = self._fx_drag()
            if new is None or stack is None:
                return
            gap, into = new
        theme = dc.theme
        color = with_alpha(theme.accent, dc.alpha)
        if into is not None:            # onto a group: its row ringed
            edge = theme.px(2.0)
            with draw.clipped(Rect(self.rect.x0 - edge, self.rect.y0 - edge, self.rect.x1 + edge, self.rect.y1 + edge)):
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
        y = max(self.rect.y0 - half, min(self.rect.y1 + half, y))     # a row scrolled partly out: at the edge
        x0, x1 = self.rect.x0, self.rect.x1
        draw.rounded_rect(Rect(x0, y - theme.px(1.5), x1, y + theme.px(1.5)), theme.px(1.5), color)
        draw.circle(x0, y, theme.px(3.5), color, segments=12)


class LayerScrollBar(Widget):
    """Right of the rows while there are more layers than rows shown: the thumb shows
    which part of the list is visible. Drag the thumb, or tap / drag on the track."""

    interactive = True

    def __init__(self, menu, **kwargs):
        kwargs.setdefault('visible', lambda: menu._max_offset() > 0)   # nothing to scroll: the rows take its place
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
        return r.y1 - (r.height - h) * self.menu.view_offset() / span, h

    def _scroll_to(self, top, theme):
        """The thumb's top at ``top``: the list follows at once (no easing), fractions too."""
        r = self.rect
        _top, h = self.thumb(theme)
        room = max(1e-6, r.height - h)
        frac = min(1.0, max(0.0, (r.y1 - top) / room))
        self.menu.scroll_to(frac * self.menu._max_offset(), immediate=True)

    def drag_begin(self, x, y):
        theme = self.menu.theme()
        top, h = self.thumb(theme)
        if top - h <= y <= top:
            self._grab = top - y            # keep the spot of the thumb that was pressed
        else:
            self._grab = h * 0.5            # a tap on the track: the thumb centers there
            self._scroll_to(y + self._grab, theme)

    def drag_update(self, x, y):
        if self._grab is not None:
            self._scroll_to(y + self._grab, self.menu.theme())

    def drag_end(self, x, y, cancelled=False):
        if self._grab is not None:                   # let go: glide onto the nearest whole row
            self.menu.scroll_to(round(self.menu._offset()))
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
