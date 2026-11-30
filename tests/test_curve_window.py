"""Unit tests for a pen curve window (ui/pen/windows/curve.py) against a plain target: Invert
X / Y, the row underneath showing a chosen set of presets, the browser's groups (no drawing).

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

curve_win = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.curve')
cp = importlib.import_module(f'{_PACKAGE}.model.curve_presets')
curve_library = importlib.import_module(f'{_PACKAGE}.utils.curve_library')


class CurveWindowTest(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.points = [[(0.0, 0.0), (0.25, 1.0), (1.0, 0.5)]]
        actions = types.SimpleNamespace(set_state=self.state.__setitem__)
        self.bar = types.SimpleNamespace(actions=actions, _get=lambda k, d=None: self.state.get(k, d),
                                         _relayout=lambda: None, flyout=None, toggle_flyout=lambda *a: None)
        self._lib = curve_library._library
        curve_library._library = cp.Library({'jitter': [('Mine', ((0.0, 0.2), (1.0, 0.8)))]})
        self.addCleanup(setattr, curve_library, '_library', self._lib)
        target = curve_win.CurveTarget('curve_pattern', kind='pattern', title="Pattern", painter=lambda *a: None,
                                       points=lambda: self.points[0], set_points=lambda p: self.points.__setitem__(0, p))
        self.window = curve_win.CurveWindow(self.bar, target)

    def test_invert(self):
        self.window.flip('X')
        self.assertEqual(self.points[0], [(0.0, 0.5), (0.75, 1.0), (1.0, 0.0)])
        self.window.flip('Y')
        self.assertEqual(self.points[0], [(0.0, 0.5), (0.75, 0.0), (1.0, 1.0)])

    def test_row_underneath_shows_the_chosen_set(self):
        self.assertEqual(self.window.quick_group(), 'KIND:pattern')
        self.assertEqual(self.window._quick(0)[0], cp.KINDS['pattern'].builtins[0][0])
        self.window.browse('COMMON')
        self.window.show_underneath()
        self.assertEqual(self.window.quick_group(), 'COMMON')
        self.assertEqual(self.window._quick(1)[0], "Fall")
        self.window._load_quick(1)
        self.assertEqual(self.points[0], [(0.0, 1.0), (1.0, 0.0)])
        self.assertTrue(self.window._quick_selected(1))

    def test_browser_reaches_every_group(self):
        self.window.browse('CUSTOM')                                     # every user preset, of any kind
        self.assertEqual(curve_win.curve_presets.group_presets(self.window.library(), 'CUSTOM'),
                         [('Mine', ((0.0, 0.2), (1.0, 0.8)))])
        grid = self.window._build_popup_grid()
        grid.children[0].activate()                                      # a jitter preset into the pattern
        self.assertEqual(self.points[0], [(0.0, 0.2), (1.0, 0.8)])
        self.window.browse('KIND:falloff')
        self.assertGreater(len(self.window._build_popup_grid().children), 6)
        self.assertEqual(self.window.group_label('KIND:pattern'), "Pattern (this)")


if __name__ == '__main__':
    unittest.main()
