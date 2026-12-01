"""The Layers window (Windows ring > outer ring > *Layers*): the texture layers of the shown
texture (``layers/service.py``).

* Without layers: *Enable Layers* (the texture's pixels become the Background layer).
* Top: New (a popup: *Pixel Layer* -- a new empty layer --, *Group* -- an empty group --,
  *Mask Layer* -- a mask on the active layer -- or *Image...* -- a project image as a new layer: a list with thumbnails,
  ``IMAGE_ROWS`` at a time: the texture's size first, the open ones first, no hidden '.'
  images; other sizes are scaled to the texture by nearest neighbour), Duplicate, Up / Down, Merge Down, Delete (asks first; a row dragged onto it deletes that layer); the active layer's
  blend mode and opacity (a layer is renamed by a double tap on its row). Every row's *...*
  (right behind the layer) opens that layer's menu (a popup: Add Mask, FX Settings / Hook to
  Layer Below for an FX layer, Put into a New Group -- the selected layers, several selected --,
  Duplicate, *Animation...* -- its own popup: Still / 2x2 / 3x3 / 4x4 / 5x5 / 6x6 / 8x8, an
  N x N tiled animation, one image per frame; fewer frames ask first; the Animation window --,
  Export -- an animated layer: its sprite sheet). Duplicate (toolbar or menu) on an animated
  layer asks first (a popup): the whole layer with every frame, or only the frame shown.
* The list, top layer first (``MAX_ROWS`` at a time at first -- the bar on the window's
  bottom edge shows more / fewer rows; the mouse wheel over the layers' group or the
  scrollbar on its right -- drag the thumb, or tap the track -- scroll it, smoothly; while a
  row is dragged the wheel scrolls too and holding it near / past the list's top or bottom
  edge scrolls the faster the farther out): per row the eye
  (show / hide), the padlock (lock the pixels) -- press one and drag up / down across the
  others to set them all the same way --, the layer (a thumbnail, its name, mode and opacity; tap:
  paint on it, Shift+tap: add it to / remove it from the selection, Ctrl+tap: select every
  row from the active one to it -- as in Blender --, double tap: rename it; drag up / down:
  change the order -- a line shows where it lands, selected layers move together; with the
  setting *Show Layer Image* on, a tap on its picture also shows the layer's own image in
  the Image Editor, tapped again the texture) and its
  mask chip (tap: paint the mask / back to the layer; empty without a mask -- *...* > Add Mask).
  An FX layer's padlock is its settings button (its category's icon): it opens the FX
  Settings window (``layer_fx.py``) on that layer; its row has no picture of its own.
* Groups (``layer_list.py``): their layers listed below them, indented; the arrow / folder
  shows / hides them; Up / Down and dragging move a group with its layers, into and out of
  groups. While a group is active: Pass Through, Ungroup, Merge (into one pixel layer).
* FX layers come from the FX window (``layer_fx.py``; the *FX Window* button at the bottom):
  tap a filter, or drag it into the list -- it lands where the line shows (onto a pixel
  layer's row: on that layer only).
* Selection (only while several layers are selected): Put into a New Group, Deselect.
* Mask (only while the active layer has one): Edit, Use (on / off), Invert, Apply (into the layer's alpha), Delete.
  A group's mask hides the whole group; an FX layer's mask limits its filter.
* Title plate: the log button (``ui/pen/windows/log.py``, channel ``layers``): every
  message of the status line, with a dot -- orange blink on a warning, red on an error.
* Bottom: *FX Window* (opens the FX window) and, bottom right, *More* (a popup: Merge Visible, Flatten -- one layer --,
  Apply -- keep the merged texture, remove the layers; the last two ask first --, and the
  *Show Layer Image* switch).
"""

import math
import time
from contextlib import contextmanager

from ...kit import MENU, Column, Grid, Label, Rect, Row, Slider, TextBlock
from ...kit import anim
from ..style import DangerButton, PenButton, PenFlyoutButton, PenPanel, PlainGroup, fmt_percent
from ..icons.layers import (icon_check, icon_duplicate, icon_fx, icon_group, icon_hook, icon_image, icon_mask,
                            icon_model_mask,
                            icon_merge_down, icon_move, icon_trash, paint_layers)
from ..metrics import BLEND_ENTRY_SIZE, BLEND_GROUPS
from ..icons.animation import icon_sheet, paint_animation
from ....model import blend_modes
from ....model.layer_stack import TILE_CHOICES
from ....model.text import fit
from .parts import Pager
from .layer_list import (INNER, PAGE_WIDTH, ROW_GAP, ROW_H, TEXT_COLOR, LayerList, LayerRow, LayerScrollArea,
                         LayerScrollBar, draw_image)

MAX_ROWS = 8                  # rows shown at first (the window's bottom bar changes it)
SCROLL_SPEED = 16.0           # 1/s: how fast the shown list catches up with the scroll position
AUTO_MARGIN = 22.0            # unscaled px inside the list's top / bottom edge where a dragged row scrolls it
AUTO_MIN = 3.0                # rows / s at that margin ...
AUTO_GAIN = 0.15              # ... plus this per unscaled px farther out ...
AUTO_MAX = 40.0               # ... at most
DOUBLE_TAP = 0.4              # s: a second tap on the same row within it renames the layer
MIN_ROWS = 3
ROWS_LIMIT = 24               # rows built: the most the bottom bar can show
IMAGE_ROWS = 8                # the Image... popup's list, per page
BLEND_KEY = "LAYERS_BLEND_"   # + a blend mode id: the blend popup's entries
TILE_W = 40.0                 # the layer popup's 2x2 / 3x3 ... buttons

INTRO = ("Layers let you paint details on their own sheets above the",
         "texture. The texture always shows the merged result.")


SWEEP_FIELDS = {'VISIBLE': 'visible', 'LOCK': 'locked'}   # a row toggle's action -> the layer's field


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class FrameColumn(Column):
    """The window's body: drawn, laid out and hit tested inside :meth:`LayersMenu.frame`."""

    def __init__(self, menu, children, **kwargs):
        super().__init__(children, **kwargs)
        self.menu = menu

    def draw(self, dc):
        with self.menu.frame():
            super().draw(dc)

    def measure(self, theme):
        with self.menu.frame():
            return super().measure(theme)

    def arrange(self, rect, theme):
        self.menu.advance_scroll(theme)        # before the frame's reads: they see the new offset
        with self.menu.frame():
            super().arrange(rect, theme)

    def pick(self, x, y):
        with self.menu.frame():
            return super().pick(x, y)


class LayersMenu:
    """Builds the Layers window's body (``self.content``) and its blend mode popup
    (``self.blend_flyout``, a flyout of the menu layer) for a :class:`ui.pen.bar.PenBar`."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        self._frame = None   # while the body is drawn / laid out / hit tested: what was read (:meth:`frame`)
        self.image_pager = Pager(a, 'pen_layers_image_page', IMAGE_ROWS, lambda: len(a.layer_image_choices()))
        self.drag = None     # (layer index, gap, into) while a row is dragged
        self.drag_set = ()   # ... the layers moved with it (the selection's blocks; else just it)
        self.drag_delete = False   # ... and the pointer is on Delete (the release deletes the layer)
        self._drag_pointer = None  # ... the pointer (auto scrolling moves the rows under it)
        self._drop_cache = None    # (drag, drag_set, its answer) of drop_changes
        self.clock = time.perf_counter
        self._view = 0.0           # the offset shown (rows; eases toward the scroll position)
        self._view_clock = None
        self._theme = None         # the window's theme (its own scale), from the last layout
        self._sel = set()          # uids of the selected layers (with the active one)
        self._sel_active = None    # the active layer's uid when the selection was made (else: reset)
        self._last_tap = (None, 0.0)   # (layer uid, time) of the last plain tap: a double tap renames
        self.renaming = None       # uid of the layer renamed in place
        self._blend_preview = None   # (layer index, its own blend) while an entry is hovered
        self._length_start = MAX_ROWS
        self.sweep = None    # ('VISIBLE' / 'LOCK', the value set, {layer indices}) while an eye / padlock is dragged across
        has = lambda: self.stack() is not None
        active = lambda: self.layer(self.active_index())
        has_mask = lambda: getattr(active(), 'has_mask', False)

        def button(label, key, action, painter=None, width=None, danger=False, **kwargs):
            cls = DangerButton if danger else PenButton
            layout = 'row' if label else 'icon'
            return cls(label, painter=painter, layout=layout, size=(width or 32.0, 26.0), font_size=9.0, key=key,
                       on_click=(lambda: a.layer_run(action)) if isinstance(action, str) else action, **kwargs)

        # ---- no layers yet ----
        enable = PenButton("Enable Layers", painter=paint_layers, layout='row', size=(INNER, 32.0),
                           key='LAYERS_ENABLE', on_click=self.enable)
        off = Column([TextBlock(list(INTRO), size=8.5, width=INNER), enable,
                           TextBlock(lambda: [fit(a.layer_texture_name(), 46)], size=8.5, width=INNER)],
                          gap=6.0, visible=lambda: not has())

        # ---- toolbar ----
        tools = Row([
            self._add_button(),
            self._duplicate_button(),
            button("", 'LAYERS_UP', 'UP', icon_move(1), width=40.0, enabled=lambda: self._can_step(1)),
            button("", 'LAYERS_DOWN', 'DOWN', icon_move(-1), width=40.0, enabled=lambda: self._can_step(-1)),
            button("", 'LAYERS_MERGE_DOWN', 'MERGE_DOWN', icon_merge_down, width=40.0,
                   enabled=self._can_merge_down),
            self._delete_button(button),
        ], gap=4.0)

        # ---- the active layer (renamed by a double tap on its row) ----
        self._row_menu_slot = None      # the row whose '...' opened the layer menu
        self._row_menu_opener = None    # ... and that button (popups opened from the menu hang there)
        blend = PenButton(lambda: blend_modes.label(getattr(active(), 'blend', 'MIX')), layout='row',
                          size=(100.0, 24.0), font_size=9.0, key='LAYERS_BLEND', options=MENU,
                          selected=lambda: bar.flyout is self.blend_flyout)
        blend.on_click = lambda: bar.toggle_flyout(self.blend_flyout, blend)
        opacity = Slider("Opacity", lambda: getattr(active(), 'opacity', 1.0), a.set_layer_opacity,
                         value_range=(0.0, 1.0), fmt=fmt_percent, size=(INNER - 106.0, 24.0), corner=12.0, radial=False,
                         on_end=a.end_layer_opacity,
                         key='LAYERS_OPACITY')
        props = Row([blend, opacity], gap=6.0)

        # ---- the list ----
        self.rows = [LayerRow(self, k) for k in range(ROWS_LIMIT + 1)]   # + the one scrolled partly in
        self.list = LayerList(self, self.rows)
        self.scrollbar = LayerScrollBar(self, key='LAYERS_SCROLL')
        scroll = LayerScrollArea(self, [self.list, self.scrollbar], gap=ROW_GAP, align='top')
        self.stack_group = stack_group = PlainGroup(
                                 lambda: f"Layers of {fit(a.layer_texture_name(), 26)}"
                                         + (f"  ({self._page_text()})" if self.row_count() > self.rows_shown() else ""),
                                 Column([tools, props, scroll], gap=6.0), painter=paint_layers,
                                 width=PAGE_WIDTH)

        # ---- mask (only while the active layer has one: the row's '+' chip adds it) ----
        w5 = (INNER - 4 * 4.0) / 5.0
        mask_on = Row([
            button("Edit", 'LAYERS_EDIT_MASK', self.edit_mask, width=w5,
                   selected=lambda: bool(self.stack() and self.stack().editing_mask())),
            button("Use", 'LAYERS_USE_MASK', 'MASK_ENABLED', width=w5,
                   selected=lambda: getattr(active(), 'mask_enabled', False)),
            button("Invert", 'LAYERS_INVERT_MASK', 'INVERT_MASK', width=w5),
            button("Apply", 'LAYERS_APPLY_MASK', 'APPLY_MASK', width=w5),
            button("", 'LAYERS_DELETE_MASK', 'DELETE_MASK', icon_trash, width=w5, danger=True),
        ], gap=4.0)
        # a model mask (faces drawn into the mask): Edit opens the Mask window's selection tools
        is_model = lambda: bool(getattr(active(), 'has_model_mask', False))
        w2 = (INNER - 4.0) / 2.0
        model_row = Row([
            button("Bake to Texture", 'LAYERS_BAKE_MODEL_MASK', 'BAKE_MODEL_MASK', width=w2),
            button("Update", 'LAYERS_UPDATE_MODEL_MASK', 'UPDATE_MODEL_MASK', width=w2),
        ], gap=4.0, visible=is_model)
        mask_title = lambda: ("Model Mask (chosen faces show; Edit: Mask window)" if is_model()
                              else "Mask (black hides, white shows)")
        mask_group = Column([PlainGroup(mask_title, Column([mask_on, model_row], gap=4.0), width=PAGE_WIDTH)],
                            visible=has_mask)

        # ---- the active group / FX layer ----
        is_group = lambda: bool(getattr(active(), 'is_group', False))
        w3 = (INNER - 2 * 4.0) / 3.0
        group_group = PlainGroup("Group", Row([
            button("Pass Through", 'LAYERS_PASSTHROUGH', 'PASSTHROUGH', width=w3,
                   selected=lambda: bool(getattr(active(), 'passthrough', False))),
            button("Ungroup", 'LAYERS_UNGROUP', 'UNGROUP', width=w3),
            button("Merge", 'LAYERS_MERGE_GROUP', 'MERGE_GROUP', width=w3),
        ], gap=4.0), painter=icon_group, width=PAGE_WIDTH, visible=is_group)
        # ---- several layers selected ----
        w2s = (INNER - 4.0) / 2.0
        selection_group = PlainGroup(
            lambda: f"{len(self.selection())} Layers Selected",
            Row([button("Put into a New Group", 'LAYERS_GROUP_SELECTED', self.group_selection, icon_group,
                        width=w2s + 30.0),
                 button("Deselect", 'LAYERS_DESELECT', self.select_only, width=w2s - 30.0)], gap=4.0),
            painter=icon_group, width=PAGE_WIDTH, visible=lambda: has() and len(self.selection()) > 1)
        on = Column([stack_group, selection_group, group_group, mask_group], gap=8.0, visible=has)
        # ---- bottom: the FX window, More (Merge Visible / Flatten / Apply) bottom right ----
        fx_open = lambda: bool(getattr(a, 'panel_open', lambda _n: False)('fx'))
        fx = PenButton("FX Window", painter=icon_fx, layout='row', size=(PAGE_WIDTH - 58.0, 26.0), font_size=9.0,
                       key='LAYERS_FX_WINDOW', selected=fx_open, on_click=lambda: bar.toggle_window('fx'))
        more = self._opener("More", 'LAYERS_MORE', lambda: self.more_flyout, None, 52.0, enabled=has)
        self.content = FrameColumn(self, [off, on, Row([fx, more], gap=6.0)], gap=8.0)
        self.blend_flyout = self._build_blend_flyout()
        self.add_flyout = self._build_add_flyout()
        self.image_flyout = self._build_image_flyout()
        self.more_flyout = self._build_more_flyout()
        self.layer_flyout = self._build_layer_flyout()
        self.duplicate_flyout = self._build_duplicate_flyout()
        self.anim_flyout = self._build_anim_flyout()
        self.flyouts = (self.blend_flyout, self.add_flyout, self.image_flyout, self.more_flyout,
                        self.layer_flyout, self.duplicate_flyout, self.anim_flyout)
        for flyout in self.flyouts:     # popups: hidden until their button opens them
            flyout.visible = False

    def _add_button(self):
        self.add_button = self._opener("New", 'LAYERS_ADD', lambda: self.add_flyout, None, 44.0,
                                       selected=lambda: self.bar.flyout in (self.add_flyout, self.image_flyout))
        return self.add_button

    def _delete_button(self, button):
        """Delete (the active layer; asks first) -- also where a dragged row is dropped to delete it."""
        self.delete_button = button("", 'LAYERS_DELETE', self.delete, icon_trash, width=40.0, danger=True,
                                    enabled=lambda: len(self.stack() or ()) > 1,
                                    selected=lambda: self.drag is not None and self.drag_delete)
        return self.delete_button

    def _opener(self, label, key, flyout, painter, width, **kwargs):
        """A button opening a popup (``flyout()``) under it, on the press: its name in the
        button font (the menu dots -- ``options=MENU`` -- already say it opens a popup)."""
        kwargs.setdefault('selected', lambda: self.bar.flyout is flyout())
        layout = 'row' if label else 'icon'
        opener = PenButton(label, painter=painter, layout=layout, size=(width, 26.0), font_size=9.0, key=key,
                           options=MENU, **kwargs)
        opener.on_click = lambda: self.bar.toggle_flyout(flyout(), opener)
        return opener

    # ---- a row's '...' menu, the FX Settings window ------------------------------------

    def open_row_menu(self, slot, opener):
        """A row's '...': its layer becomes active and its menu opens under the button."""
        index = self.slot_layer(slot)
        if index is None:
            return
        if index in self.selection():          # one of the selected: it becomes active, the rest stay
            self._select_keep(index, self._selected_uids())
        elif index != self.active_index():
            self.a.layer_run('SELECT', index)
        if self.bar.flyout is self.layer_flyout and self._row_menu_slot == slot:
            self.bar.close_flyout()
            return
        self._row_menu_slot = slot
        self._row_menu_opener = opener
        if self.bar.flyout is self.layer_flyout:
            self.bar.close_flyout()
        self.bar.toggle_flyout(self.layer_flyout, opener)

    def row_menu_open(self, slot):
        return self.bar.flyout is self.layer_flyout and self._row_menu_slot == slot

    def fx_settings_open(self):
        panel_open = getattr(self.a, 'panel_open', None)
        return bool(panel_open('fxsettings')) if panel_open is not None else False

    def open_fx_settings(self, index=None):
        """Edit the FX layer ``index`` (default: the active one) in the FX Settings window."""
        if index is not None and index != self.active_index():
            self.a.layer_run('SELECT', index)
        self.bar.open_window('fxsettings')

    def toggle_fx_settings(self, index):
        """An FX row's settings button: open the window on that layer -- tapped again while
        the window already shows it, close the window."""
        if self.fx_settings_open() and index == self.active_index():
            self.bar.toggle_window('fxsettings')
            return
        self.open_fx_settings(index)

    # ---- moving ----------------------------------------------------------------------

    def _can_step(self, direction):
        stack = self.stack()
        return stack is not None and stack.step_target(stack.active, direction) is not None

    def _can_merge_down(self):
        stack = self.stack()
        return stack is not None and stack.merge_down_target() is not None

    # ---- one frame's reads ------------------------------------------------------------

    @contextmanager
    def frame(self):
        """While the body is drawn, laid out or hit tested (:class:`FrameColumn`): the stack,
        the rows listed and the paging are read once and kept (every row's bindings ask for
        them, many times each). Outside -- actions, drags -- every call reads them anew."""
        if self._frame is not None:
            yield
            return
        self._frame = {}
        try:
            yield
        finally:
            self._frame = None

    def _memo(self, key, compute):
        cache = self._frame
        if cache is None:
            return compute()
        if key not in cache:
            cache[key] = compute()
        return cache[key]

    def stack(self):
        """The shown texture's :class:`~model.layer_stack.LayerStack` (None: no layers)."""
        return self._memo('stack', self.a.layer_stack)

    def layer(self, index):
        """The layer at ``index`` (0 = bottom), or None."""
        stack = self.stack()
        if stack is None or index is None or not 0 <= index < len(stack.layers):
            return None
        return stack.layers[index]

    def active_index(self):
        stack = self.stack()
        return stack.active if stack is not None else -1

    # ---- slots / paging --------------------------------------------------------------

    def _rows(self):
        """The layers listed, top first (``LayerStack.rows``: closed groups' layers left out)."""
        def rows():
            stack = self.stack()
            return stack.rows() if stack is not None else []
        return self._memo('rows', rows)

    def row_count(self):
        return len(self._rows())

    def _offset(self):
        return self._memo('offset', self._read_offset)

    def _read_offset(self):
        """The scroll position (rows from the top; a fraction while the scrollbar is dragged or
        a dragged row scrolls the list)."""
        try:
            value = float(self.a.get_state('pen_layers_scroll') or 0)
        except (TypeError, ValueError):
            value = 0.0
        return max(0.0, min(float(self._max_offset()), value))

    def view_offset(self):
        """The offset shown: it eases toward :meth:`_offset` (:meth:`advance_scroll`)."""
        return self._memo('view', lambda: max(0.0, min(float(self._max_offset()), self._view)))

    def scroll_pos(self):
        """``(first row, fraction)`` of the offset shown: the list shows the rows from the
        first one on, moved up by the fraction of a row (:class:`.layer_list.LayerList`)."""
        def pos():
            view = self.view_offset()
            base = int(math.floor(view + 1e-6))
            frac = view - base
            return base, (frac if frac > 1e-3 else 0.0)
        return self._memo('scroll_pos', pos)

    def theme(self):
        """The window's theme (its own scale; the menu's before the first layout)."""
        return self._theme or self.bar.overlay.theme

    def advance_scroll(self, theme=None):
        """Every layout (before the frame's reads): the offset shown eases toward the scroll
        position; while a row is dragged near / past the list's top or bottom edge the list
        scrolls, the faster the farther out. Asks for frames while it moves."""
        if theme is not None:
            self._theme = theme
        now = self.clock()
        dt = 0.0 if self._view_clock is None else max(0.0, min(0.1, now - self._view_clock))
        self._view_clock = now
        if self.stack() is None:
            return
        target = self._offset()
        speed = self._auto_speed(target)
        if speed:
            target = max(0.0, min(float(self._max_offset()), target + speed * dt))
            self.a.set_state('pen_layers_scroll', target)
            self._view = target
            anim.request_frame()
            return
        diff = target - self._view
        if abs(diff) < 0.002:
            self._view = target
            return
        self._view += diff * (1.0 - math.exp(-dt * SCROLL_SPEED))
        anim.request_frame()

    def _auto_speed(self, target):
        """Rows / s a dragged row scrolls the list (negative: up), 0 when it does not."""
        if self.drag is None or self._drag_pointer is None:
            return 0.0
        rect, theme = self.list.rect, self.theme()
        if rect.height <= 0.0:
            return 0.0
        y = self._drag_pointer[1]
        margin = theme.px(AUTO_MARGIN)
        if y > rect.y1 - margin and target > 0.0:
            distance, direction = y - (rect.y1 - margin), -1.0
        elif y < rect.y0 + margin and target < self._max_offset():
            distance, direction = (rect.y0 + margin) - y, 1.0
        else:
            return 0.0
        return direction * min(AUTO_MAX, AUTO_MIN + AUTO_GAIN * distance / max(1e-6, theme.px(1.0)))

    def settle_scroll(self):
        """Show the scroll position at once (no easing)."""
        self._view = self._offset()

    def _max_offset(self):
        return max(0, self.row_count() - self.rows_shown())

    def rows_shown(self):
        """How many rows the list shows at most (the window's bottom bar sets it)."""
        return self._memo('rows_shown', self._read_rows_shown)

    def _read_rows_shown(self):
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
        return self.stack() is not None and self.row_count() > MIN_ROWS

    def length_begin(self):
        self._length_start = min(self.rows_shown(), max(MIN_ROWS, self.row_count()))

    def length_drag(self, dy, theme):
        step = max(1.0, theme.px(ROW_H + ROW_GAP))
        rows = self._length_start + int(round(-dy / step))
        rows = max(MIN_ROWS, min(ROWS_LIMIT, max(MIN_ROWS, self.row_count()), rows))
        self.a.set_state('pen_layers_rows', rows)

    def length_end(self, cancelled):
        if cancelled:
            self.a.set_state('pen_layers_rows', self._length_start)

    def scroll(self, step):
        """Scroll by whole rows (the wheel; the list glides there)."""
        self.scroll_to(round(self._offset()) + step)

    def scroll_to(self, offset, immediate=False):
        """Scroll to ``offset`` rows (``immediate``: shown at once -- the scrollbar's thumb)."""
        value = max(0.0, min(float(self._max_offset()), float(offset)))
        self.a.set_state('pen_layers_scroll', value)
        if immediate:
            self._view = value
        anim.request_frame()

    def _page_text(self):
        n = self.row_count()
        first = int(round(self.view_offset())) + 1
        return f"{first}-{min(n, first + self.rows_shown() - 1)} of {n}"

    def slot_layer(self, slot):
        """Index of the layer shown in row ``slot`` (0 = the top row), or None. While the list
        is scrolled by a fraction of a row, one more row is shown (partly)."""
        rows = self._rows()
        base, frac = self.scroll_pos()
        k = base + slot
        shown = self.rows_shown() + (1 if frac else 0)
        return rows[k] if 0 <= k < len(rows) and slot < shown else None

    # ---- selection (several layers, as in Blender) ------------------------------------------

    def selection(self):
        """Indices of the selected layers (always with the active one). Another layer made
        active elsewhere (a new layer, undo, ...) ends a selection."""
        return self._memo('selection', self._read_selection)

    def _read_selection(self):
        stack = self.stack()
        active = stack.active_layer if stack is not None else None
        if active is None:
            return set()
        if self._sel_active != active.uid:
            self._sel, self._sel_active = {active.uid}, active.uid
        chosen = {stack.index_of(uid) for uid in self._sel}
        chosen.discard(None)
        chosen.add(stack.active)
        return chosen

    def _selected_uids(self):
        stack = self.stack()
        return {stack.layers[i].uid for i in self.selection()} if stack is not None else set()

    def _select_keep(self, index, uids):
        """Make ``index`` the active layer with ``uids`` selected."""
        if index != self.active_index():
            self.a.layer_run('SELECT', index)
        stack = self.stack()
        active = stack.active_layer if stack is not None else None
        if active is None:
            return
        self._sel = set(uids) | {active.uid}
        self._sel_active = active.uid

    def select_only(self):
        """Only the active layer stays selected."""
        self._sel_active = None

    def tap_select(self, index, shift=False, ctrl=False):
        """Shift+tap: add the layer to the selection (it becomes active) -- the active one
        is deselected, another selected one becomes active. Ctrl+tap: every row from the
        active one to it is selected as well."""
        stack = self.stack()
        layer = self.layer(index)
        if stack is None or layer is None:
            return
        uids = self._selected_uids()
        active = stack.active_layer.uid
        if ctrl:
            rows = self._rows()
            if stack.active in rows and index in rows:
                a, b = sorted((rows.index(stack.active), rows.index(index)))
                uids.update(stack.layers[i].uid for i in rows[a:b + 1])
            uids.add(layer.uid)
        elif layer.uid not in uids:
            uids.add(layer.uid)
        elif layer.uid == active and len(uids) > 1:
            uids.discard(layer.uid)                  # the active one: off, the nearest other one takes over
            rows = self._rows()
            here = rows.index(index) if index in rows else 0
            others = [i for i in (stack.index_of(u) for u in uids) if i is not None]
            index = min(others, key=lambda i: abs((rows.index(i) if i in rows else here) - here))
        self._select_keep(index, uids)

    def group_selection(self):
        """Put the selected layers (several: together) into a new group."""
        chosen = self.selection()
        if len(chosen) > 1 and hasattr(self.a, 'layer_group_many'):
            self.a.layer_group_many(sorted(chosen))
        else:
            self.a.layer_run('GROUP')
        self.select_only()

    # ---- renaming in place -----------------------------------------------------------------

    def double_tap(self, index):
        """A plain tap on the layer ``index``: True when it is the second one in a row."""
        layer = self.layer(index)
        now = self.clock()
        uid, at = self._last_tap
        if layer is not None and uid == layer.uid and now - at <= DOUBLE_TAP:
            self._last_tap = (None, 0.0)
            return True
        self._last_tap = (getattr(layer, 'uid', None), now)
        return False

    def _overlay(self):
        windows = getattr(self.bar, 'windows', None) or {}
        entry = windows.get('layers')
        return entry[1] if entry else None

    def begin_rename(self, item):
        """Rename the layer of the row ``item`` in place: its text field takes the keyboard."""
        layer = item._layer()
        if layer is None:
            return
        index = self.layer_index(layer.uid)
        if index is not None and index != self.active_index():
            self.a.layer_run('SELECT', index)
        self.renaming = layer.uid
        item.field.begin_edit()
        overlay = self._overlay()
        if overlay is not None:
            overlay.set_focus(item.field)

    def commit_rename(self, text):
        uid, self.renaming = self.renaming, None
        index = self.layer_index(uid)
        if index is not None and text.strip():
            self.a.layer_rename(text, index)

    def layer_index(self, uid):
        stack = self.stack()
        return stack.index_of(uid) if stack is not None and uid else None

    # ---- eye / padlock sweeps -----------------------------------------------------------

    def _toggle_value(self, action, index):
        return bool(getattr(self.layer(index), SWEEP_FIELDS[action], False))

    def sweep_begin(self, action, slot):
        """Press on a row's eye / padlock: toggle it; the new state is what a drag sets."""
        index = self.slot_layer(slot)
        if index is None or self.layer(index) is None:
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
            if action == 'LOCK' and getattr(self.layer(index), 'is_fx', False):
                return                  # FX layers have no lock (their button opens the settings)
            if self._toggle_value(action, index) != target:
                self.a.layer_run(action, index)
            return

    # ---- drag & drop -----------------------------------------------------------------

    def over_delete(self, x, y):
        """``(x, y)`` is on the Delete button (and it can delete)."""
        button = getattr(self, 'delete_button', None)
        return (x is not None and button is not None and button.visible and button.is_enabled
                and button.rect.contains(x, y))

    def drag_start(self, src):
        """A row (the layer ``src``) begins to be dragged: one of several selected ones takes
        the others along."""
        stack = self.stack()
        self.drag, self._drag_pointer = None, None
        if stack is None or src is None or self.layer(src) is None:
            self.drag_set = ()
            return
        chosen = self.selection()
        self.drag_set = tuple(stack.roots(chosen)) if src in chosen and len(chosen) > 1 else (src,)

    def drag_to(self, y, x=None):
        """The dragged row's pointer at ``(x, y)``: where it would land (or Delete)."""
        if not self.drag_set:
            self.drag, self.drag_delete = None, False
            return
        self._drag_pointer = (x, y)
        src = self._drag_src()
        self.drag = (src, *self.list.drop_at(y, src))
        self.drag_delete = len(self.drag_set) == 1 and self.over_delete(x, y)

    def _drag_src(self):
        """The layer grabbed (of several: the topmost)."""
        return self.drag_set[-1] if self.drag_set else None

    def refresh_drag(self):
        """The rows moved under the dragged one (scrolling): where it lands now."""
        if self.drag is not None and self._drag_pointer is not None:
            x, y = self._drag_pointer
            self.drag_to(y, x)

    def drag_cancel(self):
        self.drag, self.drag_set, self.drag_delete, self._drag_pointer = None, (), False, None

    def dragged(self):
        """Indices of the layers being dragged (their blocks)."""
        def read():
            stack = self.stack()
            if self.drag is None or stack is None:
                return frozenset()
            return frozenset(i for r in self.drag_set if 0 <= r < len(stack) for i in stack.block(r))
        return self._memo('dragged', read)

    def drop_changes(self):
        """Dropping now would change something."""
        stack = self.stack()
        if self.drag is None or stack is None:
            return False
        key = (self.drag, self.drag_set, id(stack), len(stack))
        cache = self._drop_cache
        if cache is None or cache[0] != key:
            _src, gap, into = self.drag
            cache = self._drop_cache = (key, stack.drop_many_changes(self.drag_set, gap, into))
        return cache[1]

    def drop(self):
        """Drop the dragged row: on Delete (deletes the layer, asks first), into the gap (the
        group of the layer below it) or into a group -- several selected ones together."""
        drag, drag_set, on_delete = self.drag, self.drag_set, self.drag_delete
        changes = self.drop_changes()
        self.drag_cancel()
        stack = self.stack()
        if drag is None or stack is None:
            return
        src, gap, into = drag
        if on_delete:
            self.delete(src)
            return
        if not changes:
            return
        if len(drag_set) > 1 and hasattr(self.a, 'layer_drop_many'):
            self.a.layer_drop_many(drag_set, gap, into)
        else:
            self.a.layer_drop(src, gap, into)

    # ---- confirmations ---------------------------------------------------------------

    def enable(self):
        """Enable Layers; a protected (linked) texture asks to use a local copy instead."""
        needs_copy = getattr(self.a, 'layer_needs_copy', None)
        if needs_copy is not None and needs_copy():
            self.bar.confirm([f"'{fit(self.a.layer_texture_name(), 30)}' is protected (linked).",
                              "Use a local copy of it with layers?",
                              "The original stays unchanged."],
                             lambda: self.a.layer_run('LOCAL_COPY'), "Make Copy")
            return
        self.a.layer_run('ENABLE')

    def edit_mask(self, index=None):
        """Edit Mask on / off (``index``: that layer's, it becomes active); a model mask is
        edited with the Mask window's selection tools, so that window opens."""
        self.a.layer_run('EDIT_MASK', index)
        stack = self.stack()
        layer = stack.active_layer if stack is not None else None
        if layer is not None and layer.has_model_mask and stack.editing_mask():
            open_window = getattr(self.bar, 'open_window', None)
            if open_window is not None:
                open_window('mask')

    def delete(self, index=None):
        """Delete the layer ``index`` (default: the active one) -- asks first."""
        index = self.active_index() if index is None else index
        layer = self.layer(index)
        if layer is None:
            return
        stack = self.stack()
        inner = len(stack.block(index)) - 1 if stack is not None and layer.is_group else 0
        what = "group" if layer.is_group else ("FX layer" if layer.is_fx else "layer")
        lines = [f"Delete the {what} '{fit(layer.name, 24)}'?"]
        if inner:
            lines.append(f"Its {inner} layer(s) go with it.")
        self.bar.confirm(lines + ["Undo brings it back."], lambda: self.a.layer_run('DELETE', index), "Delete")

    def flatten(self):
        hidden = sum(1 for layer in self.stack().layers if not layer.visible) if self.stack() else 0
        lines = ["Merge every layer into one?"]
        if hidden:
            lines.append(f"{hidden} hidden layer(s) will be dropped.")
        if self.stack() is not None and self.stack().animated():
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
        """New: a pixel layer, a group, a mask on the active layer or an image (FX layers come
        from the FX window)."""
        a = self.a
        no_mask = lambda: not getattr(self.layer(self.active_index()), 'has_mask', True)
        return self._popup("New", [
            self._entry("Pixel Layer", 'LAYERS_NEW_PIXEL', paint_layers, lambda: a.layer_run('ADD')),
            self._entry("Group", 'LAYERS_NEW_GROUP', icon_group, lambda: a.layer_run('ADD_GROUP')),
            self._entry("Mask Layer", 'LAYERS_NEW_MASK', icon_mask, lambda: a.layer_run('ADD_MASK'),
                        enabled=no_mask),
            self._entry("Model Mask", 'LAYERS_NEW_MODEL_MASK', icon_model_mask,
                        lambda: a.layer_run('ADD_MODEL_MASK'), enabled=no_mask),
            self._entry("Image...", 'LAYERS_NEW_IMAGE', icon_image, self.open_images),
        ])

    # ---- Image...: a project image as a new layer ----------------------------------------

    def open_images(self):
        """Show the image list under the '+' (the New popup closed first)."""
        self.image_pager.reset()
        self.bar.toggle_flyout(self.image_flyout, self.add_button)

    def image_at(self, slot):
        """The image listed in row ``slot`` of the current page, or None."""
        images = self.a.layer_image_choices()
        i = self.image_pager.index(slot)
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
                return f"{fit(img.name, 22)}  {w} x {h}{'  scaled' if scaled else ''}"

            def thumb(dc, x, y, size, alpha):
                draw_image(self.image_at(slot), Rect.from_center(x, y, size, size))

            return PenFlyoutButton(label, painter=thumb, layout='row', size=(230.0, 30.0), font_size=9.0,
                                     key=f'LAYERS_IMAGE_{slot}', on_click=lambda: self.choose_image(slot),
                                     visible=lambda: self.image_at(slot) is not None)

        def arrow(key, step, painter, enabled):
            return PenButton("", painter=painter, layout='icon', size=(40.0, 24.0), key=key,
                             on_click=lambda: self.image_pager.turn(step), enabled=enabled)

        empty = TextBlock(["No other images in this project."], size=9.0, width=230.0,
                           visible=lambda: not self.a.layer_image_choices())
        pager = Row([
            arrow('LAYERS_IMAGE_PREV', -1, icon_move(1), lambda: self.image_pager.page() > 0),
            TextBlock(lambda: [f"{self.image_pager.page() + 1} / {self.image_pager.pages()}"], size=9.0, color=TEXT_COLOR),
            arrow('LAYERS_IMAGE_NEXT', 1, icon_move(-1), lambda: self.image_pager.page() < self.image_pager.pages() - 1),
        ], gap=8.0, visible=lambda: self.image_pager.pages() > 1)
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
        return self.layer(self.active_index())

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
            lines = ([f"Make '{fit(layer.name, 22)}' a still layer?", "Only the frame shown now stays."]
                     if not tiles else [f"Animate '{fit(layer.name, 22)}' {tiles} x {tiles}?",
                                        f"Frames {after + 1}-{now} are dropped."])
            self.bar.confirm(lines + ["Undo brings them back."], lambda: self.a.layer_run(action),
                             "Still" if not tiles else "Animate")
            return
        self.a.layer_run(action)

    def _build_layer_flyout(self):
        """A layer's menu (its row's '...'; the layer is active): Add Mask; an FX layer's
        settings and Hook to Layer Below; Put into a New Group (several selected: all of them);
        Duplicate (an animated layer asks: the whole layer or the frame shown); Animation...
        (a popup: still / N x N animation, the Animation window); export (an animated layer:
        its sprite sheet)."""
        animated = self._animated

        def export_label():
            return "Export Sprite Sheet" if animated() else "Export as Image"

        is_pixel = lambda: bool(getattr(self._active_layer(), 'is_pixel', False))
        is_fx = lambda: bool(getattr(self._active_layer(), 'is_fx', False))
        def on_layer():
            stack = self.stack()
            return stack is not None and stack.owner(stack.active) is not None

        def can_attach():
            stack = self.stack()
            return stack is not None and stack.can_attach(stack.active)

        def open_fx():
            self.bar.close_flyout()
            self.open_fx_settings()

        def group_label():
            count = len(self.selection())
            return f"Put {count} Layers into a New Group" if count > 1 else "Put into a New Group"

        def animation_label():
            tiles = self._tiles()
            return f"Animation ({tiles}x{tiles})..." if tiles else "Animation..."

        entries = [
            self._entry("Add Mask", 'LAYERS_MENU_ADD_MASK', icon_mask, lambda: self.a.layer_run('ADD_MASK'),
                        enabled=lambda: not getattr(self._active_layer(), 'has_mask', True)),
            self._entry("Add Model Mask", 'LAYERS_MENU_ADD_MODEL_MASK', icon_model_mask,
                        lambda: self.a.layer_run('ADD_MODEL_MASK'),
                        enabled=lambda: not getattr(self._active_layer(), 'has_mask', True)),
            self._entry("FX Settings...", 'LAYERS_MENU_FX', icon_fx, open_fx, visible=is_fx),
            self._entry(lambda: "Apply to All Below" if on_layer() else "Apply Only to Layer Below",
                        'LAYERS_MENU_HOOK', icon_hook, lambda: self.a.layer_run('HOOK'),
                        visible=is_fx, enabled=can_attach, selected=on_layer),
            self._entry(group_label, 'LAYERS_GROUP', icon_group, self.group_selection),
            self._entry(lambda: "Duplicate..." if animated() else "Duplicate", 'LAYERS_MENU_DUPLICATE',
                        icon_duplicate, lambda: self.duplicate(self._row_menu_opener)),
            self._entry(animation_label, 'LAYERS_MENU_ANIMATION', paint_animation, self.open_animation_popup,
                        visible=is_pixel),
            self._entry(export_label, 'LAYERS_EXPORT', icon_sheet(lambda: self._tiles() or 2),
                        lambda: self.a.layer_run('EXPORT'), visible=lambda: not is_fx()),
        ]
        return self._popup("Layer", entries)

    def open_animation_popup(self):
        """The layer menu's *Animation...*: its own popup under the row's '...'."""
        self.bar.toggle_flyout(self.anim_flyout, self._row_menu_opener)

    def _build_anim_flyout(self):
        """Animation: still or an N x N tiled animation (one image per frame), the
        Animation window."""
        tiles = [PenFlyoutButton("Still", size=(TILE_W, 26.0), font_size=9.0, key='LAYERS_ANIM_STILL',
                                 selected=lambda: self._tiles() == 0, on_click=lambda: self.set_tiles(0))]
        tiles += [PenFlyoutButton(f"{n}x{n}", size=(TILE_W, 26.0), font_size=9.0, key=f'LAYERS_ANIM_{n}',
                                  selected=lambda n=n: self._tiles() == n, on_click=lambda n=n: self.set_tiles(n))
                  for n in TILE_CHOICES]

        def open_animation():
            self.bar.close_flyout()
            self.bar.open_window('animation')

        return self._popup("Animation", [
            TextBlock(["N x N tiles: one image per frame."], size=8.5, width=176.0),
            Grid(tiles, columns=4, gap=4.0),
            self._entry("Animation Window", 'LAYERS_OPEN_ANIMATION', paint_animation, open_animation),
        ])

    # ---- Duplicate: an animated layer asks what to copy ------------------------------------

    def _duplicate_button(self):
        button = PenButton("", painter=icon_duplicate, layout='icon', size=(40.0, 26.0), key='LAYERS_DUPLICATE',
                           options=lambda: MENU if self._animated() else None,
                           selected=lambda: self.bar.flyout is self.duplicate_flyout)

        button.on_click = lambda: self.duplicate(button)
        self.duplicate_button = button
        return button

    def duplicate(self, opener):
        """Duplicate the active layer; an animated one asks first (a popup under ``opener``):
        the whole layer with every frame, or only the frame shown."""
        if self._animated():
            self.bar.toggle_flyout(self.duplicate_flyout, opener)
        else:
            self.a.layer_run('DUPLICATE')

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
            self._entry(lambda: f"Whole Layer ({frames()} frames)", 'LAYERS_DUPLICATE_ANIMATION', paint_animation,
                        lambda: self.a.layer_run('DUPLICATE')),
            self._entry(lambda: f"Current Frame {frame_no()} (still)", 'LAYERS_DUPLICATE_FRAME', icon_duplicate,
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
            index = self.active_index()
            layer = self.layer(index)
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
            return getattr(self.layer(self.active_index()), 'blend', None)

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
