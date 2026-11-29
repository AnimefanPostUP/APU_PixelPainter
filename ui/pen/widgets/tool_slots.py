"""The pen menu's tool slots and dragging tools into them.

* :class:`ItemDrag` (mixin, before the widget class): a press that moves farther than
  ``DRAG_THRESHOLD`` carries the payload ``('tool', item, origin)`` (``item``: a tool id, a
  custom brush id or a Filling tool; ``origin``: ``('slot', i)`` from a slot, else None),
  shown under the pen; the release drops it (:meth:`PenBar.drop`). A shorter press is a tap.
* :class:`ToolSlot`: one segment of the tool rings, showing its item
  (``ToolSlotActions.tool_slot``). Drag source and drop target: an item dropped on it goes
  in (from another slot: the two swap); dragged off the menu it is emptied.
* :class:`DragButton`: a button that also drags its item (the Special window's tools, the
  Brushes window's tiles).
"""

import math

from ...kit import RingSegment
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from ..icons.custom_brushes import paint_brush
from ..icons.extras import paint_ao, paint_edges, paint_fill
from ..metrics import DRAG_THRESHOLD
from ..style import PenButton
from ....tools.pen.actions.brushes import FILLING_TOOLS


def item_painter(bar, item_fn):
    """Painter of the item ``item_fn()``: a Filling tool's icon, else the brush's / tool's."""
    colors = bar.actions.colors
    filling = {'FILL': paint_fill(colors, caption=False), 'EDGES': paint_edges(colors, caption=False),
               'AO': paint_ao(colors, caption=False)}
    brush = paint_brush(bar, item_fn)

    def paint(dc, x, y, size, alpha):
        item = item_fn()
        if item is None:
            return
        painter = filling.get(item, brush)
        painter(dc, x, y, size, alpha)
    return paint


class ItemDrag:
    """Drag a tool / brush item (see the module docs)."""

    bar = None

    def drag_item(self):
        return None

    def drag_origin(self):
        return None

    @property
    def draggable(self):
        try:
            return self.drag_item() is not None
        except Exception:
            return False

    def drag_begin(self, x, y):
        self._press = (x, y)
        self._carry = ('tool', self.drag_item(), self.drag_origin())
        self._moved = False

    def drag_update(self, x, y):
        if not self._moved:
            reach = self.bar.overlay.theme.px(DRAG_THRESHOLD)
            self._moved = math.hypot(x - self._press[0], y - self._press[1]) >= reach
        if self._moved:
            self.bar.drag_preview = (self._carry, x, y, self)

    def drag_end(self, x, y, cancelled=False):
        self.bar.drag_preview = None
        if cancelled:
            return
        if self._moved:
            self.bar.drop(self._carry, x, y, self)
        else:
            self.activate()


class ToolSlot(ItemDrag, RingSegment):
    """Slot ``index`` of the tool rings."""

    def __init__(self, bar, index, **kwargs):
        a = bar.actions
        item = lambda: a.tool_slot(index)
        super().__init__("", painter=item_painter(bar, item), selected=lambda: a.slot_item_selected(item()),
                         on_click=lambda: a.slot_item_activate(item()), help=self._help, **kwargs)
        self.bar = bar
        self.index = index
        self.item = item

    def _help(self):
        item = self.item()
        if item is None:
            return 'TOOL_SLOT_EMPTY'
        if item in FILLING_TOOLS:
            return f'EXTRAS_{item}'
        if self.bar.actions.cb_brush(item) is not None:
            return 'TOOL_SLOT_CUSTOM'
        return f'TOOL_{item}'

    def drag_item(self):
        return self.item()

    def drag_origin(self):
        return ('slot', self.index)

    def accepts(self, payload):
        return payload[0] == 'tool'

    def accept_drop(self, payload, source):
        _kind, item, origin = payload
        a = self.bar.actions
        if origin and origin[0] == 'slot':
            a.swap_tool_slots(origin[1], self.index)
        else:
            a.set_tool_slot(self.index, item)

    def draw_content(self, dc, alpha):
        if self.item() is None:   # empty: a faint dot (drop a tool here)
            x, y = self.middle()
            draw.circle_outline(x, y, dc.theme.px(3.0), with_alpha(dc.theme.text_muted, 0.6 * alpha),
                                width=max(1.0, dc.theme.px(1.0)), segments=16)
            return
        super().draw_content(dc, alpha)


class DragButton(ItemDrag, PenButton):
    """A button whose item (``item()``) can also be dragged into a tool slot."""

    def __init__(self, label="", *, bar, item, **kwargs):
        super().__init__(label, **kwargs)
        self.bar = bar
        self.item = item

    def drag_item(self):
        return _resolve(self.item, None)


def draw_item_drag(bar, payload, x, y, theme):
    """The carried item under the pen: its icon on a small round plate, its name beside."""
    item = payload[1]
    r = theme.px(15.0)
    cx, cy = x, y + r * 1.6      # above the pen tip, so it stays visible
    draw.circle(cx, cy, r, with_alpha(theme.surface, 0.95), rim=theme.edge_for(theme.surface))
    item_painter(bar, lambda: item)(_PlainDC(theme), cx, cy, r * 1.4, 1.0)
    label = bar.actions.slot_item_label(item)
    if label:
        size = theme.px(9.0)
        draw.text_centered(label, cx, cy + r + size, size, with_alpha(theme.text, 0.95), theme.font_id)
    return cx, cy, r


class _PlainDC:
    """The little a painter needs from a draw context (outside the widget tree)."""

    def __init__(self, theme):
        self.theme = theme
        self.alpha = 1.0
