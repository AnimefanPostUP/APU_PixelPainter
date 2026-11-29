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


class EdgeColorTest(unittest.TestCase):
    def test_center_to_edge(self):
        s = mods.Settings(amount=1.0, edge=True, gradient=((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), None))
        self.assertTrue(s.active)
        look = s.stamp(0, (1, 0, 0), 1, 1, 0.5)
        self.assertEqual(look.edge(0.0), (1.0, 0.0, 0.0))
        self.assertEqual(look.edge(1.0), (0.0, 0.0, 1.0))
        rmb = s.stamp(0, (0, 0, 1), 1, 1, 0.5, secondary=True)       # the right button: toward the primary
        self.assertEqual(rmb.edge(1.0), (1.0, 0.0, 0.0))
        half = mods.Settings(amount=0.5, edge=True, gradient=((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), None))
        self.assertAlmostEqual(half.stamp(0, (1, 0, 0), 1, 1, 0.5).edge(1.0)[2], 0.5)


class StepTest(unittest.TestCase):
    def test_repeat_and_pingpong(self):
        index, direction, seen = 0, 1, []
        for _ in range(6):
            index, direction = mods.step_next(index, direction, 2, False)
            seen.append(index)
        self.assertEqual(seen, [1, 2, 0, 1, 2, 0])
        index, direction, seen = 0, 1, []
        for _ in range(6):
            index, direction = mods.step_next(index, direction, 2, True)
            seen.append(index)
        self.assertEqual(seen, [1, 2, 1, 0, 1, 2])

    def test_position_and_flip(self):
        self.assertAlmostEqual(mods.step_position(1, 4), 0.25)
        self.assertAlmostEqual(mods.step_position(1, 4, flip=True), 0.75)
        s = mods.Settings(amount=1.0, step=True, step_position=1.0,
                          gradient=((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), None))
        self.assertEqual(s.stamp(0, (1, 0, 0), 1, 1, 0.5).color, (0.0, 0.0, 1.0))


class JitterChannelsTest(unittest.TestCase):
    def test_channels_each_with_their_curve(self):
        always_full = ((0.0, 0.0), (0.5, 0.0), (0.55, 1.0), (1.0, 1.0))   # only the bigger half of the shifts
        s = mods.Settings(amount=1.0, jitters={'size': (0.5, always_full), 'strength': (0.0, always_full)})
        self.assertTrue(s.active)
        self.assertNotIn('strength', s.jitters)                          # no range: off
        rng = random.Random(5)
        sizes = [s.stamp(0, (1, 1, 1), 1, 1, 0.5, rng=rng).size for _ in range(40)]
        self.assertTrue(all(0.5 <= v <= 1.5 for v in sizes))             # within +-50%
        self.assertTrue(all(abs(v - 1.0) >= 0.25 for v in sizes))        # the curve: never a small shift
        hue = mods.Settings(amount=1.0, jitters={'hue': (120.0, always_full)})
        self.assertTrue(hue.colors)
        r, g, b = hue.stamp(0, (1.0, 0.0, 0.0), 1, 1, 0.5, rng=random.Random(1)).color
        self.assertTrue(g > 0.9 or b > 0.9)                              # red turned by about 120 degrees


class StrokeModifiersTest(unittest.TestCase):
    def test_fade(self):
        self.assertAlmostEqual(mods.fade_factor(0, 10, 0, 0), 0.0)
        self.assertAlmostEqual(mods.fade_factor(5, 10, 0, 0), 0.5)
        self.assertAlmostEqual(mods.fade_factor(50, 10, 0, 0), 1.0)
        self.assertAlmostEqual(mods.fade_factor(60, 0, 50, 20), 0.5)       # fading out
        self.assertAlmostEqual(mods.fade_factor(80, 0, 50, 20), 0.0)

    def test_speed(self):
        self.assertAlmostEqual(mods.speed_factor(0, 1000), 1.0)
        self.assertAlmostEqual(mods.speed_factor(500, 1000), 0.5)
        self.assertAlmostEqual(mods.speed_factor(5000, 1000), 0.0)
        self.assertAlmostEqual(mods.speed_factor(500, 1000, invert=True), 0.5)
        self.assertAlmostEqual(mods.speed_factor(0, 1000, invert=True), 0.0)
        self.assertAlmostEqual(mods.measure_speed(None, 100, 0.1), 1000.0)

    def test_dither(self):
        keep = [mods.dither_keep(x, y, 'CHECKER', 0.5) for y in range(2) for x in range(2)]
        self.assertEqual(keep, [True, False, False, True])
        quarter = sum(mods.dither_keep(x, y, 'BAYER', 0.25) for y in range(4) for x in range(4))
        self.assertEqual(quarter, 4)
        s = mods.Settings(amount=1.0, dither=True, dither_pattern='CHECKER')
        self.assertTrue(s.active)
        self.assertFalse(s.keep_pixel(1, 0))

    def test_palette(self):
        colors = [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
        self.assertEqual(mods.palette_color(colors, 'ALONG', 25, 10, 0), (0, 0, 1))
        self.assertEqual(mods.palette_color(colors, 'STROKE', 0, 10, 4), (0, 1, 0))
        self.assertIn(mods.palette_color(colors, 'RANDOM', 0, 10, 0), colors)
        self.assertIsNone(mods.palette_color([None], 'ALONG', 0, 10, 0))

    def test_size_and_random(self):
        s = mods.Settings(amount=1.0, pattern=mods.PATTERN_PRESETS[3][2], pattern_length=10,
                          pattern_targets=('size',))
        self.assertEqual(s.stamp(8, (1, 1, 1), 1, 1, 0.5).size, 0.0)
        r = mods.Settings(amount=1.0, random_ranges={'strength': 0.5}, random_draw={'strength': -1.0})
        self.assertAlmostEqual(r.stamp(0, (1, 1, 1), 0.8, 1, 0.5).strength, 0.4)


if __name__ == '__main__':
    unittest.main()
