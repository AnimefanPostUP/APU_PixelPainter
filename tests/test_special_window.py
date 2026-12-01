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
settings_win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.tool_settings')
modifiers_win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.modifiers')
modifier_icons = importlib.import_module(f'{_PACKAGE}.ui.pen.icons.modifiers')
parts = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.parts')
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
        self.ctx.state['special_shown_at'] = self.tool
        self.ctx.state['extras_mode'] = None if self.extras_mode() == mode else mode

    def extras_source(self):
        return self.wm_get('extras_source', 'UV_ISLAND')

    def toggle_extras_source(self):
        pass

    def extras_run_all(self):
        pass

    def extras_status(self):
        return ""

    def repair_mode(self):
        return self.wm_get('repair_mode', 'AUTO')

    def repair_has_source(self):
        return False

    def toggle_repair_mode(self):
        pass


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

    def test_settings_button_opens_the_window(self):
        opened = []
        self.bar.toggle_window = opened.append
        self.layout()
        button = self.group.find('BRUSHES_SETTINGS')
        self.assertGreater(button.rect.x0, self.group.find('BRUSHES_REPAIR').rect.x1)
        button.activate()
        self.assertEqual(opened, ['toolsettings'])


class ToolSettingsWindowTest(unittest.TestCase):
    def setUp(self):
        self.bar = FakeBar()
        self.a = self.bar.actions
        self.special = win.build_brushes_window(self.bar)
        self.group = settings_win.build_tool_settings_window(self.bar)
        self.theme = kit.Theme()

    def layout(self):
        w, h = self.group.measure(self.theme)
        self.group.arrange(kit.Rect.from_size(0.0, 0.0, w, h), self.theme)
        return w, h

    def shown_settings(self):
        self.layout()
        grid = next(w for w in self.group.walk() if isinstance(w, parts.ColumnGrid))
        return [c for c in grid.children if c.visible]

    def test_two_high_shared_first(self):
        self.special.find('EXTRAS_EDGES').activate()
        self.assertEqual(self.a.settings_tool(), 'EDGES')
        items = self.shown_settings()
        keys = [c.key for c in items]
        self.assertEqual(keys[:4], ['EXTRAS_SOURCE', 'EXTRAS_ALL', 'EXTRAS_EDGE_FADE', 'EXTRAS_EDGE_CURVE_OPEN'])
        self.assertEqual(len({round(c.rect.cy) for c in items}), 2)      # two rows
        self.assertAlmostEqual(items[0].rect.cx, items[1].rect.cx)       # filled column by column
        self.assertGreater(items[0].rect.cy, items[1].rect.cy)
        # The Sharp Angle (shared by the Filling tools) comes before the tool's own options.
        self.a.wm_set('extras_source', 'SHARP')
        self.assertEqual([c.key for c in self.shown_settings()][4], 'EXTRAS_SHARP_ANGLE')
        self.assertFalse(self.group.find('TOOLSETTINGS_EMPTY').visible)

    def test_brush_settings_are_knobs(self):
        self.special.find('BRUSHES_PARTICLES').activate()
        self.assertEqual(self.a.active_tool(), 'PARTICLES')
        items = self.shown_settings()
        self.assertEqual(len(items), 4)
        self.assertTrue(all(isinstance(c, knob.Knob) for c in items))

    def test_tool_without_settings(self):
        self.assertEqual(self.a.settings_tool(), 'SQUARE')
        self.assertEqual(self.shown_settings(), [])
        self.assertTrue(self.group.find('TOOLSETTINGS_EMPTY').visible)

    def test_follows_the_selected_tool(self):
        self.special.find('EXTRAS_FILL').activate()
        self.assertEqual(self.a.settings_tool(), 'FILL')
        self.a.select_tool('RUST')                  # e.g. from the pie
        self.assertEqual(self.a.settings_tool(), 'RUST')
        self.special.find('EXTRAS_AO').activate()
        self.assertEqual(self.a.settings_tool(), 'AO')
        self.a.select_tool('SQUARE')
        self.special.find('BRUSHES_PULL').activate()
        self.assertEqual(self.a.settings_tool(), 'PULL')
        self.special.find('BRUSHES_PULL').activate()   # tapped again: back to Square
        self.assertEqual(self.a.settings_tool(), 'SQUARE')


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

    def mask_tool(self):
        return self.wm.get('tool')

    def toggle_mask_tool(self, tool):
        self.wm['tool'] = None if self.wm.get('tool') == tool else tool
        self.picking = self.wm['tool'] is not None

    def mask_grow_range(self):
        return 0, 8

    def mask_target_label(self):
        return "Model Mask: Paint"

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
        top = [self.group.find(f'MASKWIN_{k}') for k in ('MASK', 'SHOW', 'OPACITY', 'EDIT')]
        bottom = [self.group.find(f'MASKWIN_{k}') for k in ('CLEAR', 'GROW', 'INVERT')]
        for line in (top, bottom):
            self.assertEqual(len({round(w.rect.cy) for w in line}), 1)
            xs = [w.rect.cx for w in line]
            self.assertEqual(xs, sorted(xs))
        self.assertGreater(top[0].rect.cy, bottom[0].rect.cy)
        self.assertAlmostEqual(top[0].rect.cx, bottom[0].rect.cx)           # the columns line up
        reset, grow = bottom[0], bottom[1]
        self.assertAlmostEqual(reset.rect.width, grow.rect.width * mask_win.RESET_SCALE)   # round, 60%
        self.assertEqual(top[0].tint, parts.SWITCH_OFF if not top[0].lit() else parts.SWITCH_ON)
        self.assertIsInstance(top[2], knob.Knob)
        self.assertIsInstance(bottom[1], knob.Knob)

    def test_source_under_edit_while_editing(self):
        w0, _h = self.layout()
        source = self.group.find('MASKWIN_SOURCE')
        self.assertFalse(source.visible)
        self.a.picking = True
        w1, _h = self.layout()
        self.assertEqual(w1, w0)                  # its cell was kept free
        edit = self.group.find('MASKWIN_EDIT')
        self.assertAlmostEqual(source.rect.cx, edit.rect.cx)
        self.assertLess(source.rect.cy, edit.rect.cy)
        self.a.wm_set('mask_source', 'SHARP')
        w2, _h = self.layout()
        self.assertGreater(w2, w1)
        angle = self.group.find('MASKWIN_SHARP_ANGLE')
        self.assertAlmostEqual(angle.rect.cy, source.rect.cy)
        self.assertGreater(angle.rect.x0, source.rect.x1)

    def test_selection_tools_line(self):
        self.layout()
        tools = [self.group.find(f'MASKWIN_{k}') for k in ('ADD', 'REMOVE', 'BRUSH_SIZE', 'EDIT_MODE')]
        self.assertEqual(len({round(w.rect.cy) for w in tools}), 1)
        self.assertLess(tools[0].rect.cy, self.group.find('MASKWIN_GROW').rect.cy)    # below the others
        self.assertIsInstance(tools[2], knob.Knob)
        tools[0].activate()
        self.assertEqual(self.a.mask_tool(), 'ADD')
        self.assertTrue(tools[0].is_selected)
        self.assertFalse(self.group.find('MASKWIN_EDIT').is_selected)
        tools[0].activate()                       # tapped again: off
        self.assertIsNone(self.a.mask_tool())

    def test_title_names_the_layer_while_its_model_mask_is_edited(self):
        self.assertEqual(self.group.title(), "Mask")
        self.a.mask_target_is_layer = lambda: True
        self.assertEqual(self.group.title(), "Model Mask: Paint")

    def test_opacity_knee(self):
        opacity = self.group.find('MASKWIN_OPACITY')
        self.assertAlmostEqual(opacity.value_of(0.5), 0.10)
        self.a.wm_set('mask_opacity', 0.10)
        self.assertAlmostEqual(opacity.fraction(), 0.5)


class ModifierActions:
    """Just enough for the Modifiers window: values, toggles, state."""

    def __init__(self):
        self.wm, self.state = {}, {}

    def wm_get(self, name, default=None):
        return self.wm.get(name, default)

    def wm_set(self, name, value):
        self.wm[name] = value

    def get_state(self, key):
        return self.state.get(key)

    def set_state(self, key, value):
        self.state[key] = value

    mod_get, mod_set = wm_get, wm_set

    def spacing(self):
        return 'FREE'

    def spacing_range(self):
        return 1, 64

    def spacing_text(self, v=None):
        return "1 px"

    def jitter(self):
        return self.wm.get('jitter', 0)

    def jitter_range(self):
        return 0, 32

    def jitter_text(self, v=None):
        return "Off"

    def wm_choice(self, name, ids, default):
        return self.wm.get(name, default)

    def step_text(self):
        return "Step 0 / 4"

    def step_rgb(self):
        return (1.0, 0.0, 0.0)

    def colors(self):
        return (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)

    def modifier_amount(self):
        return 0.5

    def modifiers_supported(self):
        return True

    def __getattr__(self, name):          # toggles / selected states / values
        return lambda *args: 0


class ModifiersWindowTest(unittest.TestCase):
    def setUp(self):
        self.a = ModifierActions()
        self.relayouts = []
        self.bar = types.SimpleNamespace(actions=self.a, toggle_window=lambda n: None,
                                         _relayout=lambda: self.relayouts.append(1))
        self.group = modifiers_win.build_modifiers_window(self.bar)
        self.theme = kit.Theme()

    def layout(self):
        w, h = self.group.measure(self.theme)
        self.group.arrange(kit.Rect.from_size(0.0, 0.0, w, h), self.theme)

    def shown(self, key):
        widget = self.group.find(key)
        while widget is not None:
            if not widget.visible:
                return False
            widget = widget.parent
        return True

    def test_icons_left_settings_right(self):
        self.layout()
        icons = [self.group.find(f'MOD_PAGE_{p}') for p in modifiers_win.PAGE_IDS]
        self.assertEqual(len({round(i.rect.cx) for i in icons}), 2)          # two columns
        stroke = [self.group.find(f'MOD_PAGE_{p}') for p in ('SPACING', 'PATTERN', 'FADE', 'SPEED', 'PRESSURE')]
        color = [self.group.find(f'MOD_PAGE_{p}') for p in ('EDGE', 'STEP', 'PALETTE')]
        self.assertGreater(min(i.rect.cy for i in stroke), max(i.rect.cy for i in color))   # grouped, in order
        self.assertTrue(self.shown('MOD_SPACING_VALUE'))                     # the default page
        self.assertFalse(self.shown('MOD_JIT_HUE'))
        self.assertGreater(self.group.find('MOD_SPACING_VALUE').rect.x0, icons[0].rect.x1)

    def test_header_switch_top_right_and_line(self):
        self.group.find('MOD_PAGE_FADE').activate()
        self.layout()
        switch = self.group.find('MOD_FADE')
        line = self.group.find('MOD_FADE_STATE')
        fade_in = self.group.find('MOD_FADE_IN')
        self.assertAlmostEqual(switch.rect.x1, line.rect.x1, delta=1.0)     # right end of the page
        self.assertGreater(switch.rect.cy, line.rect.cy)                     # the line under the title
        self.assertGreater(line.rect.cy, fade_in.rect.cy)
        self.assertEqual(switch.label(), "Off")
        self.assertEqual(switch.tint, modifiers_win.LINE_OFF)
        switch.activate()
        self.assertTrue(self.a.wm['mod_fade'])
        self.assertEqual((switch.label(), switch.tint), ("On", modifiers_win.LINE_ON))
        self.group.find('MOD_PAGE_JITTER').activate()                       # no switch: only the line
        self.layout()
        self.assertIsNotNone(self.group.find('MOD_JITTER_STATE'))
        self.assertIsNone(self.group.find('MOD_JITTER'))

    def test_jitter_rows_switch_range_preview(self):
        opened = []
        self.a.open_jitter_curve = opened.append
        self.group.find('MOD_PAGE_JITTER').activate()
        self.layout()
        for channel in ('PLACE', 'SIZE', 'STRENGTH', 'ALPHA', 'HUE', 'SATURATION', 'VALUE'):
            switch = self.group.find(f'MOD_JIT_{channel}')
            preview = self.group.find(f'MOD_JIT_{channel}_CURVE')
            self.assertAlmostEqual(switch.rect.cy, preview.rect.cy, delta=1.0)     # one row each
            self.assertGreater(preview.rect.x0, switch.rect.x1)
        self.group.find('MOD_JIT_ALPHA_CURVE').activate()
        self.assertEqual(opened, ['alpha'])
        self.group.find('MOD_JIT_SIZE').activate()
        self.assertTrue(self.a.wm['mod_jit_size'])

    def test_connected_switches(self):
        self.group.find('MOD_PAGE_DITHER').activate()
        self.layout()
        checker, bayer = self.group.find('MOD_DITHER_PATTERN_CHECKER'), self.group.find('MOD_DITHER_PATTERN_BAYER')
        self.assertAlmostEqual(checker.rect.x1, bayer.rect.x0)              # joined, no gap
        bayer.activate()
        self.assertEqual(self.a.wm['mod_dither_pattern'], 'BAYER')
        self.assertTrue(bayer.is_selected and not checker.is_selected)
        self.group.find('MOD_PAGE_PATTERN').activate()
        self.layout()
        size, alpha = self.group.find('MOD_PATTERN_SIZE'), self.group.find('MOD_PATTERN_ALPHA')
        size.activate()
        alpha.activate()
        self.assertTrue(size.is_selected and alpha.is_selected)             # several at once

    def test_off_modifiers_are_grayed_out(self):
        seen = []
        inner = lambda dc, x, y, size, alpha: seen.append(alpha)
        dc = types.SimpleNamespace(theme=kit.Theme())
        on = [False]
        painter = modifier_icons.with_on_dot(inner, lambda: on[0])
        try:
            painter(dc, 0, 0, 30, 1.0)
        except Exception:
            pass                                   # (the dot needs the GPU; only the icon's alpha counts)
        on[0] = True
        try:
            painter(dc, 0, 0, 30, 1.0)
        except Exception:
            pass
        modifier_icons.with_on_dot(inner, None)(dc, 0, 0, 30, 1.0)
        self.assertEqual(seen, [modifier_icons.OFF_ALPHA, 1.0, 1.0])

    def test_tap_shows_that_modifier(self):
        self.group.find('MOD_PAGE_JITTER').activate()
        self.layout()
        self.assertTrue(self.shown('MOD_JIT_HUE'))
        self.assertFalse(self.shown('MOD_SPACING_VALUE'))
        self.assertTrue(self.group.find('MOD_PAGE_JITTER').is_selected)
        self.assertTrue(self.relayouts)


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
