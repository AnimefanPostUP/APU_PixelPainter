"""Unit tests for the pen menu's tool slots (tools/pen/actions/tool_slots.py and
ui/pen/widgets/tool_slots.py): defaults, assigning / swapping / emptying, what a slot's
tap does, and dropping a dragged item on a slot (no drawing).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

slots_mod = importlib.import_module(f'{_PACKAGE}.tools.pen.actions.tool_slots')
widgets = importlib.import_module(f'{_PACKAGE}.ui.pen.widgets.tool_slots')
kit = importlib.import_module(f'{_PACKAGE}.ui.kit')


class _Tool:
    def __init__(self, tool_id, group='MAIN'):
        self.tool_id = tool_id
        self.group = group
        self.label = tool_id.title()


class _Ctx:
    def __init__(self):
        self.state = {}

    def redraw(self):
        pass


class FakeActions(slots_mod.ToolSlotActions):
    def __init__(self):
        self.ctx = _Ctx()
        self.active = 'SQUARE'
        self.custom = {'CB1': "My Brush"}
        self.current_custom = None
        self.calls = []
        self.colors = lambda: ((1.0, 1.0, 1.0), (0.0, 0.0, 0.0))

    def _c(self):
        return self.ctx

    def tools(self):
        return [_Tool('SQUARE'), _Tool('CIRCLE'), _Tool('SPRAY'), _Tool('RUST', 'SPECIAL')]

    def cb_brush(self, brush_id):
        return self.custom.get(brush_id)

    def cb_label(self, brush_id):
        return self.custom.get(brush_id) or brush_id.title()

    def cb_current_id(self):
        return self.current_custom or self.active

    def cb_activate(self, brush_id):
        self.calls.append(('CB', brush_id))
        self.current_custom = brush_id

    def active_tool(self):
        return self.active

    def select_tool(self, tool_id):
        self.calls.append(('SELECT', tool_id))
        self.active = tool_id

    def extras_selected(self, mode):
        return self.ctx.state.get('extras_mode') == mode

    def toggle_extras_mode(self, mode):
        self.calls.append(('ARM', mode))
        self.ctx.state['extras_mode'] = None if self.extras_selected(mode) else mode


class ToolSlotActionsTest(unittest.TestCase):
    def setUp(self):
        self.a = FakeActions()

    def test_defaults_are_the_main_tools(self):
        self.assertEqual(self.a.tool_slots(), ['SQUARE', 'CIRCLE', 'SPRAY'])
        self.assertEqual(self.a.tool_slot_count(), 3)

    def test_assign_moves_an_item(self):
        self.a.set_tool_slot(2, 'RUST')
        self.assertEqual(self.a.tool_slots(), ['SQUARE', 'CIRCLE', 'RUST'])
        self.a.set_tool_slot(0, 'RUST')                  # in one slot at most
        self.assertEqual(self.a.tool_slots(), ['RUST', 'CIRCLE', None])
        self.a.swap_tool_slots(0, 2)
        self.assertEqual(self.a.tool_slots(), [None, 'CIRCLE', 'RUST'])
        self.a.reset_tool_slots()
        self.assertEqual(self.a.tool_slots(), ['SQUARE', 'CIRCLE', 'SPRAY'])

    def test_unknown_items_are_dropped(self):
        self.a.ctx.state[slots_mod.SLOTS_KEY] = ['GONE', 'CB9', 'FILL', 'CIRCLE', 'EXTRA']
        self.assertEqual(self.a.tool_slots(), [None, None, 'FILL'])

    def test_taps(self):
        for item in ('CIRCLE', 'CB1', 'FILL'):
            self.a.slot_item_activate(item)
        self.assertEqual(self.a.calls, [('SELECT', 'CIRCLE'), ('CB', 'CB1'), ('ARM', 'FILL')])
        self.assertTrue(self.a.slot_item_selected('CB1'))
        self.assertTrue(self.a.slot_item_selected('FILL'))
        self.assertFalse(self.a.slot_item_selected(None))
        self.assertEqual(self.a.slot_item_label('AO'), "Ambient Occlusion")
        self.assertEqual(self.a.slot_item_label('CB1'), "My Brush")


class ToolSlotWidgetTest(unittest.TestCase):
    def setUp(self):
        self.a = FakeActions()
        self.bar = types.SimpleNamespace(actions=self.a, icons=None, drag_preview=None, dropped=[],
                                         overlay=types.SimpleNamespace(theme=kit.Theme()))
        self.bar.drop = lambda payload, x, y, source: self.bar.dropped.append(payload)
        self.slots = [widgets.ToolSlot(self.bar, i, key=f'TOOL_SLOT_{i}') for i in range(3)]

    def test_drop_from_outside_and_swap(self):
        self.assertTrue(self.slots[1].accepts(('tool', 'RUST', None)))
        self.assertFalse(self.slots[1].accepts(('color', (1, 0, 0), None)))
        self.slots[1].accept_drop(('tool', 'RUST', None), None)
        self.assertEqual(self.a.tool_slots(), ['SQUARE', 'RUST', 'SPRAY'])
        self.slots[0].accept_drop(('tool', 'RUST', ('slot', 1)), self.slots[1])
        self.assertEqual(self.a.tool_slots(), ['RUST', 'SQUARE', 'SPRAY'])

    def test_drag_carries_the_item_and_tap_activates(self):
        slot = self.slots[2]
        slot.drag_begin(0.0, 0.0)
        slot.drag_update(40.0, 0.0)
        self.assertEqual(self.bar.drag_preview[0], ('tool', 'SPRAY', ('slot', 2)))
        slot.drag_end(40.0, 0.0)
        self.assertEqual(self.bar.dropped, [('tool', 'SPRAY', ('slot', 2))])
        self.assertIsNone(self.bar.drag_preview)
        slot.drag_begin(0.0, 0.0)
        slot.drag_end(1.0, 0.0)                          # a tap
        self.assertEqual(self.a.calls[-1], ('SELECT', 'SPRAY'))

    def test_empty_slot_is_not_draggable(self):
        self.a.set_tool_slot(0, None)
        self.assertFalse(self.slots[0].draggable)
        self.assertEqual(self.slots[0]._help(), 'TOOL_SLOT_EMPTY')
        self.assertEqual(self.slots[1]._help(), 'TOOL_CIRCLE')


if __name__ == '__main__':
    unittest.main()
