"""Unit tests for the pen UI's Special window (ui/pen/windows/brushes.py): the two tool
lines, the extend button and the settings section (two elements high, shared options
first), the round knobs (ui/pen/widgets/knob.py) and the shown tool (no drawing).

    python -m unittest discover -s tests -v
"""

import importlib
import math
import os
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.brushes')
knob = importlib.import_module(f'{_PACKAGE}.ui.pen.widgets.knob')
mask_win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.mask')
kit = importlib.import_module(f'{_PACKAGE}.ui.kit')
brush_actions = importlib.import_module(f'{_PACKAGE}.tools.pen.actions.brushes')


class _Ctx:
    def __init__(self):
        self.state = {}

    def redraw(self):
        pass


class FakeActions(brush_actions.BrushesActions):
    def __init__(self):
        self.ctx = _Ctx()
        self.wm = {}
        self.tool = 'SQUARE'
        self.colors = lambda: ((1.0, 1.0, 1.0), (0.0, 0.0, 0.0))

    def _c(self):
        return self.ctx

    def active_tool(self):
        return self.tool

    def select_tool(self, tool_id):
        self.tool = tool_id

    def wm_get(self, name, default=None):
        return self.wm.get(name, default)

    def wm_set(self, name, value):
        self.wm[name] = value

    def wm_range(self, name):
        return 5.0, 90.0, False

    def get_state(self, key):
        return self.ctx.state.get(key)

    def set_state(self, key, value):
        self.ctx.state[key] = value

    def panel_open(self, name):
        return False

    # the Filling actions (tools/pen/actions/extras.py needs Blender)
    def extras_mode(self):
        return self.ctx.state.get('extras_mode')

    def extras_selected(self, mode):
        return self.extras_mode() == mode

    def toggle_extras_mode(self, mode):
        self.ctx.state['special_shown'] = mode
        self.ctx.state['extras_mode'] = None if self.extras_mode() == mode else mode

    def extras_source(self):
        return self.wm_get('extras_source', 'UV_ISLAND')

    def toggle_extras_source(self):
        pass

    def extras_run_all(self):
        pass

    def extras_status(self):
        return ""


class FakeBar:
    def __init__(self):
        self.actions = FakeActions()

    def log_shown(self, name):
        return False

    def toggle_window(self, name):
        pass


class SpecialWindowTest(unittest.TestCase):
    def setUp(self):
        self.bar = FakeBar()
        self.a = self.bar.actions
        self.group = win.build_brushes_window(self.bar)
        self.theme = kit.Theme()

    def layout(self):
        w, h = self.group.measure(self.theme)
        self.group.arrange(kit.Rect.from_size(0.0, 0.0, w, h), self.theme)
        return w, h

    def shown_settings(self):
        grid = next(w for w in self.group.walk() if isinstance(w, win.ColumnGrid))
        return grid, [c for c in grid.children if c.visible]

    def test_tools_on_two_lines(self):
        self.layout()
        top = [self.group.find(f'BRUSHES_{t}') for t in brush_actions.SPECIAL_TOOLS]
        bottom = [self.group.find(f'EXTRAS_{t}') for t in brush_actions.FILLING_TOOLS]
        self.assertEqual(len({round(b.rect.cy) for b in top}), 1)
        self.assertEqual(len({round(b.rect.cy) for b in bottom}), 1)
        self.assertGreater(top[0].rect.cy, bottom[0].rect.cy)
        self.assertAlmostEqual(top[0].rect.x0, bottom[0].rect.x0)      # left-aligned
        for b in top + bottom:
            self.assertAlmostEqual(b.rect.width, b.rect.height)          # square

    def test_expand_extends_to_the_right(self):
        w0, _h = self.layout()
        grid, _items = self.shown_settings()
        self.assertFalse(grid.visible)
        self.group.find('BRUSHES_EXPAND').activate()
        w1, _h = self.layout()
        self.assertTrue(grid.visible)
        self.assertGreater(w1, w0)
        expand = self.group.find('BRUSHES_EXPAND')
        self.assertGreater(grid.rect.x0, expand.rect.x1)
        self.group.find('BRUSHES_EXPAND').activate()
        self.layout()
        self.assertFalse(grid.visible)

    def test_settings_two_high_shared_first(self):
        self.a.set_state('pen_brushes_expanded', True)
        self.group.find('EXTRAS_EDGES').activate()
        self.assertEqual(self.a.special_window_tool(), 'EDGES')
        self.layout()
        _grid, items = self.shown_settings()
        keys = [c.key for c in items]
        self.assertEqual(keys[:4], ['EXTRAS_SOURCE', 'EXTRAS_ALL', 'EXTRAS_EDGE_FADE', 'EXTRAS_EDGE_CURVE_OPEN'])
        self.assertEqual(len({round(c.rect.cy) for c in items}), 2)      # two rows
        self.assertAlmostEqual(items[0].rect.cx, items[1].rect.cx)       # filled column by column
        self.assertGreater(items[0].rect.cy, items[1].rect.cy)
        # The Sharp Angle (shared by the Filling tools) comes before the tool's own options.
        self.a.wm_set('extras_source', 'SHARP')
        keys = [c.key for c in self.shown_settings()[1]]
        self.assertEqual(keys[4], 'EXTRAS_SHARP_ANGLE')

    def test_brush_settings_are_knobs(self):
        self.a.set_state('pen_brushes_expanded', True)
        self.group.find('BRUSHES_PARTICLES').activate()
        self.assertEqual(self.a.active_tool(), 'PARTICLES')
        _grid, items = self.shown_settings()
        self.assertEqual(len(items), 4)
        self.assertTrue(all(isinstance(c, knob.Knob) for c in items))

    def test_selected_brush_wins_unless_filling_armed(self):
        self.group.find('EXTRAS_FILL').activate()
        self.a.select_tool('RUST')                  # e.g. from the pie
        self.assertEqual(self.a.special_window_tool(), 'FILL')
        self.group.find('EXTRAS_FILL').activate()   # disarmed
        self.assertEqual(self.a.special_window_tool(), 'RUST')


class MaskActions:
    def __init__(self):
        self.wm = {}
        self.picking = False

    def wm_get(self, name, default=None):
        return self.wm.get(name, default)

    def wm_set(self, name, value):
        self.wm[name] = value

    def wm_range(self, name):
        return 0.0, 16.0, True

    def mask_picking(self):
        return self.picking

    def mask_source(self):
        return self.wm_get('mask_source', 'UV_ISLAND')

    def __getattr__(self, name):        # toggles / selected states
        return lambda *args: False


class MaskWindowTest(unittest.TestCase):
    def setUp(self):
        self.a = MaskActions()
        self.bar = types.SimpleNamespace(actions=self.a, confirm=lambda *args: None)
        self.group = mask_win.build_mask_window(self.bar)
        self.theme = kit.Theme()

    def layout(self):
        w, h = self.group.measure(self.theme)
        self.group.arrange(kit.Rect.from_size(0.0, 0.0, w, h), self.theme)
        return w, h

    def test_two_lines_in_order(self):
        self.layout()
        top = [self.group.find(f'MASKWIN_{k}') for k in ('MASK', 'SHOW', 'OPACITY')]
        bottom = [self.group.find(f'MASKWIN_{k}') for k in ('CLEAR', 'GROW', 'INVERT', 'EDIT')]
        for line in (top, bottom):
            self.assertEqual(len({round(w.rect.cy) for w in line}), 1)
            xs = [w.rect.cx for w in line]
            self.assertEqual(xs, sorted(xs))
        self.assertGreater(top[0].rect.cy, bottom[0].rect.cy)
        self.assertAlmostEqual(top[0].rect.x0, bottom[0].rect.x0)
        self.assertIsInstance(top[2], knob.Knob)
        self.assertIsInstance(bottom[1], knob.Knob)

    def test_source_column_only_while_editing(self):
        w0, _h = self.layout()
        self.a.picking = True
        w1, _h = self.layout()
        self.assertGreater(w1, w0)
        source = self.group.find('MASKWIN_SOURCE')
        self.assertGreater(source.rect.x0, self.group.find('MASKWIN_EDIT').rect.x1)
        self.assertFalse(self.group.find('MASKWIN_SHARP_ANGLE').visible)
        self.a.wm_set('mask_source', 'SHARP')
        self.assertTrue(self.group.find('MASKWIN_SHARP_ANGLE').visible)

    def test_opacity_knee(self):
        opacity = self.group.find('MASKWIN_OPACITY')
        self.assertAlmostEqual(opacity.value_of(0.5), 0.10)
        self.a.wm_set('mask_opacity', 0.10)
        self.assertAlmostEqual(opacity.fraction(), 0.5)


class KnobTest(unittest.TestCase):
    def test_fraction_along_the_track(self):
        self.assertAlmostEqual(knob.knob_fraction(0, 0, math.cos(math.radians(225)), math.sin(math.radians(225))), 0.0)
        self.assertAlmostEqual(knob.knob_fraction(0, 0, 0.0, 1.0), 0.5)
        self.assertAlmostEqual(knob.knob_fraction(0, 0, math.cos(math.radians(-45)), math.sin(math.radians(-45))), 1.0)
        self.assertEqual(knob.knob_fraction(0, 0, -0.1, -1.0), 0.0)     # the gap: the nearer end
        self.assertEqual(knob.knob_fraction(0, 0, 0.1, -1.0), 1.0)

    def test_tap_on_track_sets_value(self):
        values = []
        k = knob.Knob("Amount", value=lambda: 0.0, on_value=values.append, value_range=(0.0, 1.0))
        k.arrange(kit.Rect.from_center(0.0, 0.0, 40.0, 40.0), kit.Theme())
        k.drag_begin(0.0, 18.0)
        k.drag_end(0.0, 18.0)
        self.assertAlmostEqual(values[-1], 0.5)
        k.drag_begin(0.0, 0.0)                      # the middle: nothing
        k.drag_end(0.0, 0.0)
        self.assertEqual(len(values), 1)


if __name__ == '__main__':
    unittest.main()
