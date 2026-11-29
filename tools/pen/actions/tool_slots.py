"""Actions of the pen menu's tool slots: what each slot of the tool rings holds.

A slot holds an *item*: a tool id (a main tool or a special brush), a custom brush id
(``CB<n>``) or a Filling tool (``FILL`` / ``EDGES`` / ``AO``: tapping it arms the tool), or
nothing (None). The items are dragged into the slots from the slots themselves (two slots
swap), the Special window and the Brushes window; a slot dragged off the menu is emptied.
Stored in the tool state ``pen_tool_slots`` (a list, one entry per slot; None = the
default order: the main tools). Saved per project with the layout; *Reset Pen UI* brings
back the defaults.
"""

from .brushes import FILLING_TOOLS

SLOTS_KEY = 'pen_tool_slots'


class ToolSlotActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

    def tool_slot_defaults(self):
        """The default slots: the main tools in the registry's order."""
        return [t.tool_id for t in self.tools() if getattr(t, 'group', 'MAIN') == 'MAIN']

    def tool_slot_count(self):
        return len(self.tool_slot_defaults())

    def slot_item_valid(self, item):
        if item is None:
            return False
        if item in FILLING_TOOLS:
            return True
        try:
            if self.cb_brush(item) is not None:
                return True
        except Exception:
            pass
        return any(t.tool_id == item for t in self.tools())

    def tool_slots(self):
        """One item (or None) per slot."""
        defaults = self.tool_slot_defaults()
        stored = self._c().state.get(SLOTS_KEY)
        if not isinstance(stored, (list, tuple)):
            return list(defaults)
        slots = [item if self.slot_item_valid(item) else None for item in list(stored)[:len(defaults)]]
        return slots + [None] * (len(defaults) - len(slots))

    def tool_slot(self, index):
        slots = self.tool_slots()
        return slots[index] if 0 <= index < len(slots) else None

    def _store_slots(self, slots):
        self._c().state[SLOTS_KEY] = list(slots)
        self._c().redraw()

    def set_tool_slot(self, index, item):
        """Put ``item`` (or None: empty) into slot ``index``; a slot already holding it is
        emptied (an item is in one slot at most)."""
        slots = self.tool_slots()
        if not 0 <= index < len(slots):
            return
        if item is not None:
            slots = [None if s == item else s for s in slots]
        slots[index] = item
        self._store_slots(slots)

    def swap_tool_slots(self, i, j):
        slots = self.tool_slots()
        if i == j or not (0 <= i < len(slots) and 0 <= j < len(slots)):
            return
        slots[i], slots[j] = slots[j], slots[i]
        self._store_slots(slots)

    def reset_tool_slots(self):
        self._c().state[SLOTS_KEY] = None
        self._c().redraw()

    # ---- an item's state / tap ---------------------------------------------------------

    def slot_item_selected(self, item):
        if item is None:
            return False
        if item in FILLING_TOOLS:
            return self.extras_selected(item)
        try:
            if self.cb_brush(item) is not None:
                return self.cb_current_id() == item
        except Exception:
            return False
        return self.active_tool() == item

    def slot_item_activate(self, item):
        if item is None:
            return
        if item in FILLING_TOOLS:
            self.toggle_extras_mode(item)
            return
        try:
            custom = self.cb_brush(item) is not None
        except Exception:
            custom = False
        if custom:
            self.cb_activate(item)
        else:
            self.select_tool(item)

    def slot_item_label(self, item):
        from .brushes import FILLING_LABELS
        if item is None:
            return ""
        if item in FILLING_LABELS:
            return FILLING_LABELS[item]
        try:
            return self.cb_label(item)
        except Exception:
            return str(item)
