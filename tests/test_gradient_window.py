"""Unit tests for the Gradient window (ui/pen/windows/gradient.py) against a plain target:
the bar (drag a stop out of the well, drag a marker, drop it into the trash), the chosen
stop's settings, Edit (the main color edits a fixed stop), Flip and the presets (no drawing).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import shutil
import sys
import tempfile
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.gradient')
gr = importlib.import_module(f'{_PACKAGE}.model.gradient_ramp')
library = importlib.import_module(f'{_PACKAGE}.utils.gradient_library')
kit = importlib.import_module(f'{_PACKAGE}.ui.kit')

COLORS = {'STAMP': (1.0, 0.0, 0.0), 'OTHER': (0.0, 0.0, 1.0), 'PRIMARY': (1.0, 0.0, 0.0),
          'SECONDARY': (0.0, 0.0, 1.0), 'TERTIARY': (0.5, 0.0, 0.5)}


class GradientWindowTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pp_gradient_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self._path = library.library_path
        library.library_path = lambda: os.path.join(self.dir, "gradient_presets.json")
        self.addCleanup(setattr, library, 'library_path', self._path)
        library.load()
        self.ramp = [gr.default_ramp()]
        target = win.GradientTarget('gradient', title="Gradient", ramp=lambda: self.ramp[0],
                                    set_ramp=lambda r: self.ramp.__setitem__(0, r), colors=lambda: COLORS)
        self.main = [(0.0, 1.0, 0.0)]
        actions = types.SimpleNamespace(colors=lambda: (self.main[0], (0.0, 0.0, 0.0)),
                                        set_color=lambda which, rgb: self.main.__setitem__(0, tuple(rgb)))
        self.bar = types.SimpleNamespace(actions=actions, confirm=lambda lines, action, label: action(),
                                         _relayout=lambda: None, close_flyout=lambda: None, flyout=None)
        self.window = win.GradientWindow(self.bar, target)
        self.theme = kit.Theme()
        content = self.window.content
        w, h = content.measure(self.theme)
        content.arrange(kit.Rect.from_size(0.0, 0.0, w, h), self.theme)
        self.ramp_bar = self.window.ramp_bar

    def x_at(self, position):
        return self.ramp_bar._x_of(position)

    def test_drag_a_stop_out_of_the_well(self):
        well, bar = self.ramp_bar.well, self.ramp_bar._bar()
        self.ramp_bar.well_field.drag_begin(well.cx, well.cy)
        self.assertEqual(len(self.ramp[0].stops), 2)                       # not yet on the bar
        self.ramp_bar.drag_update(self.x_at(0.4), bar.cy)
        self.assertEqual(len(self.ramp[0].stops), 3)
        self.assertEqual(self.window.selected(), 1)
        self.ramp_bar.drag_update(self.x_at(0.7), bar.cy)
        self.ramp_bar.drag_end(self.x_at(0.7), bar.cy)
        self.assertAlmostEqual(self.ramp[0].stops[1].position, 0.7, places=3)

    def test_out_of_the_well_and_back_adds_nothing(self):
        well, bar = self.ramp_bar.well, self.ramp_bar._bar()
        self.ramp_bar.well_field.drag_begin(well.cx, well.cy)
        self.ramp_bar.drag_update(self.x_at(0.4), bar.cy)
        self.ramp_bar.drag_update(self.x_at(0.4), bar.y1 + 200.0)
        self.ramp_bar.drag_end(self.x_at(0.4), bar.y1 + 200.0)
        self.assertEqual(len(self.ramp[0].stops), 2)

    def test_pressing_the_bar_adds_nothing(self):
        bar = self.ramp_bar._bar()
        self.ramp_bar.drag_begin(self.x_at(0.4), bar.cy)
        self.ramp_bar.drag_end(self.x_at(0.4), bar.cy)
        self.assertEqual(len(self.ramp[0].stops), 2)

    def test_drop_a_marker_into_the_trash(self):
        self.window.add_stop(0.5)
        marker_y = self.ramp_bar._bar().y0 - 4.0
        self.ramp_bar.drag_begin(self.x_at(0.5), marker_y)
        self.assertEqual(len(self.ramp[0].stops), 3)                       # a marker: no new stop
        trash = self.ramp_bar.trash
        self.ramp_bar.drag_update(trash.cx, trash.cy)
        self.ramp_bar.drag_end(trash.cx, trash.cy)
        self.assertEqual(len(self.ramp[0].stops), 2)
        self.ramp_bar.drag_begin(self.x_at(0.0), marker_y)                 # two stay at least
        self.ramp_bar.drag_update(trash.cx, trash.cy)
        self.ramp_bar.drag_end(trash.cx, trash.cy)
        self.assertEqual(len(self.ramp[0].stops), 2)

    def test_stop_settings(self):
        self.window.select(0)
        self.window.source_flyout.find('GRADIENT_SOURCE_TERTIARY').activate()
        self.assertEqual(self.ramp[0].stops[0].source, 'TERTIARY')
        self.window.interp_flyout.find('GRADIENT_INTERP_CONSTANT').activate()
        self.assertEqual(self.ramp[0].stops[0].interp, 'CONSTANT')
        self.window.commit_position("25")
        self.assertAlmostEqual(self.ramp[0].stops[0].position, 0.25, places=3)
        self.window.content.find('GRADIENT_SPACE_HSV').activate()
        self.assertEqual(self.ramp[0].space, 'HSV')
        self.window.select(1)
        source = self.ramp[0].stops[1].source
        self.window.content.find('GRADIENT_FLIP').activate()
        self.assertEqual(self.ramp[0].stops[0].source, source)
        self.assertEqual(self.window.selected(), 0)                         # the chosen stop moved with it

    def test_edit_takes_the_main_color_and_gives_it_back(self):
        self.window.select(0)
        self.window.set_source('FIXED')
        self.window.change(color=(0.2, 0.3, 0.4))
        self.window.content.find('GRADIENT_EDIT').activate()
        self.assertTrue(self.window.editing())
        self.assertEqual(self.main[0], (0.2, 0.3, 0.4))                    # the stop's color on the wheel
        self.main[0] = (0.9, 0.1, 0.1)                                     # the color wheel changed it
        self.window.sync()
        self.assertEqual(self.ramp[0].stops[0].color, (0.9, 0.1, 0.1))
        self.window.content.find('GRADIENT_EDIT').activate()                # Exit
        self.assertFalse(self.window.editing())
        self.assertEqual(self.main[0], (0.0, 1.0, 0.0))                    # the old main color back

    def test_edit_makes_the_stop_fixed(self):
        self.window.select(1)                                               # the other button's color: blue
        self.assertNotEqual(self.ramp[0].stops[1].source, 'FIXED')
        self.window.content.find('GRADIENT_EDIT').activate()
        self.assertEqual((self.ramp[0].stops[1].source, self.ramp[0].stops[1].color), ('FIXED', (0.0, 0.0, 1.0)))
        self.assertEqual(self.main[0], (0.0, 0.0, 1.0))
        self.window.closed()
        self.assertEqual(self.main[0], (0.0, 1.0, 0.0))

    def test_edit_ends_on_another_stop(self):
        self.window.select(0)
        self.window.set_source('FIXED')
        self.window.begin_edit()
        self.window.select(1)
        self.assertFalse(self.window.editing())
        self.assertEqual(self.main[0], (0.0, 1.0, 0.0))

    def test_edit_goes_on_with_another_custom_stop(self):
        self.window.select(0)
        self.window.begin_edit()                                            # stop 0 becomes custom
        self.window.add_stop(0.5)                                           # new stops are custom
        self.assertTrue(self.window.editing())
        self.assertEqual(self.main[0], self.ramp[0].stops[1].color)         # its color on the wheel
        self.main[0] = (0.3, 0.3, 0.3)
        self.window.sync()
        self.assertEqual(self.ramp[0].stops[1].color, (0.3, 0.3, 0.3))
        self.window.select(2)                                               # not custom: Edit ends
        self.assertFalse(self.window.editing())
        self.assertEqual(self.main[0], (0.0, 1.0, 0.0))

    def test_presets_load_save_delete(self):
        self.window.content.find('GRADIENT_PRESET_2').activate()           # "Three Colors"
        self.assertEqual(len(self.ramp[0].stops), 3)
        self.assertFalse(self.window._user_preset())                        # a built-in: no Delete
        self.window.content.find('GRADIENT_SAVE').activate()
        self.assertTrue(os.path.exists(library.library_path()))
        name = self.window.preset_name
        self.assertTrue(self.window._user_preset())
        library.load()                                                      # from the file: still there
        self.assertIsNotNone(library.library().find(name))
        self.window.content.find('GRADIENT_DELETE_PRESET').activate()
        self.assertIsNone(library.library().find(name))


if __name__ == '__main__':
    unittest.main()
