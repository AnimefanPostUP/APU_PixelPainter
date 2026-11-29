"""Unit tests for the stroke modifiers (model/modifiers.py): the gradient's points and
their falloffs, the spacing pattern, color jitter, Bi-Color and a stamp's values.

    python -m unittest discover -s tests -v
"""

import importlib
import os
import random
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

mods = importlib.import_module(f'{_PACKAGE}.model.modifiers')


class GradientTest(unittest.TestCase):
    def test_distribution_curve(self):
        for x in (0.0, 0.3, 1.0):
            self.assertAlmostEqual(mods.gradient_factor(x), x)                       # no curve: even
            self.assertAlmostEqual(mods.gradient_factor(x, mods.DEFAULT_GRADIENT), x)
        hard = dict((pid, pts) for pid, _l, pts in mods.GRADIENT_PRESETS)['HARD']
        self.assertAlmostEqual(mods.gradient_factor(0.3, hard), 0.0)
        self.assertAlmostEqual(mods.gradient_factor(0.7, hard), 1.0)
        self.assertAlmostEqual(mods.gradient_factor(2.0, hard), 1.0)                 # clamped


class PatternTest(unittest.TestCase):
    def test_repeats_over_the_length(self):
        dash = mods.PATTERN_PRESETS[3][2]
        self.assertAlmostEqual(mods.pattern_factor(dash, 2, 10), 1.0)
        self.assertAlmostEqual(mods.pattern_factor(dash, 8, 10), 0.0)
        self.assertAlmostEqual(mods.pattern_factor(dash, 18, 10), 0.0)
        self.assertAlmostEqual(mods.pattern_factor(dash, 8, 10, amount=0.5), 0.5)
        self.assertAlmostEqual(mods.pattern_factor(dash, 8, 10, amount=0.0), 1.0)


class ColorJitterTest(unittest.TestCase):
    def test_shift_stays_in_range(self):
        rng = random.Random(3)
        for _ in range(200):
            dh, ds, dv = mods.color_shift(mods.COLOR_CURVE_DEFAULT, 90.0, 0.2, 0.0, 0.5, rng)
            self.assertLessEqual(abs(dh), 0.125 + 1e-9)     # 90 degrees x 0.5 = an eighth of a turn
            self.assertLessEqual(abs(ds), 0.1 + 1e-9)
            self.assertEqual(dv, 0.0)

    def test_shift_rgb(self):
        r, g, b = mods.shift_rgb((1.0, 0.0, 0.0), (1.0 / 3.0, 0.0, 0.0))   # red + 120 degrees
        self.assertAlmostEqual(g, 1.0)
        self.assertAlmostEqual(r, 0.0)
        self.assertEqual(mods.shift_rgb((0.2, 0.3, 0.4), (0.0, 0.0, 0.0)), (0.2, 0.3, 0.4))
        self.assertAlmostEqual(mods.shift_rgb((0.5, 0.5, 0.5), (0.0, 0.0, 0.9))[0], 1.0)   # clamped


class BiColorTest(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(mods.bicolor_position(30, 20, 'ONCE'), 1.0)
        self.assertAlmostEqual(mods.bicolor_position(30, 20, 'REPEAT'), 0.5)
        self.assertAlmostEqual(mods.bicolor_position(30, 20, 'PINGPONG'), 0.5)
        self.assertAlmostEqual(mods.bicolor_position(35, 20, 'PINGPONG'), 0.25)

    def test_stamp_colors_along_the_stroke(self):
        s = mods.Settings(amount=1.0, bicolor=True, bicolor_length=10, bicolor_mode='ONCE',
                          gradient=((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), None))
        self.assertTrue(s.active)
        self.assertEqual(s.stamp(0, (1, 0, 0), 1, 1, 0.5)[0], (1.0, 0.0, 0.0))
        self.assertEqual(s.stamp(10, (1, 0, 0), 1, 1, 0.5)[0], (0.0, 0.0, 1.0))
        mid = s.stamp(5, (1, 0, 0), 1, 1, 0.5)[0]
        self.assertAlmostEqual(mid[0], 0.5)
        self.assertEqual(s.stamp(0, (0, 0, 1), 1, 1, 0.5, secondary=True)[0], (0.0, 0.0, 1.0))   # RMB: reversed


class SettingsTest(unittest.TestCase):
    def test_amount_zero_is_off(self):
        s = mods.Settings(amount=0.0, pattern=mods.DEFAULT_PATTERN, pattern_targets=('strength',), hue=90)
        self.assertFalse(s.active)

    def test_pattern_targets(self):
        s = mods.Settings(amount=1.0, pattern=mods.PATTERN_PRESETS[3][2], pattern_length=10,
                          pattern_targets=('alpha', 'modifier'))
        _c, strength, alpha, modifier = s.stamp(8, (1, 1, 1), 0.8, 1.0, 0.6)
        self.assertEqual((strength, alpha, modifier), (0.8, 0.0, 0.0))

    def test_distances(self):
        d, total = mods.stamp_distances([(3, 4), (6, 8)], (0, 0), 10.0)
        self.assertEqual(d, [15.0, 20.0])
        self.assertEqual(total, 20.0)
        d, _ = mods.stamp_distances([(1, 1)], None, 0.0)
        self.assertEqual(d, [0.0])


if __name__ == '__main__':
    unittest.main()
