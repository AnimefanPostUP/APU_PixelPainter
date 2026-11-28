"""Unit tests for stroke jitter (model/jitter.py).

    python -m unittest discover -s tests -v
"""

import importlib
import math
import os
import random
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

jitter = importlib.import_module(f'{_PACKAGE}.model.jitter')


class CurveText(unittest.TestCase):
    def test_round_trip(self):
        pts = [(0.0, 1.0), (0.5, 0.25), (1.0, 0.0)]
        self.assertEqual(jitter.parse(jitter.format_points(pts)), pts)

    def test_broken_text_gives_default(self):
        for text in ("", "nonsense", "1,2", "a,b;c,d"):
            self.assertEqual(jitter.parse(text), list(jitter.DEFAULT_CURVE), text)

    def test_clean_spans_and_sorts(self):
        self.assertEqual(jitter.clean([(0.8, 2.0), (0.2, -1.0)]), [(0.0, 0.0), (1.0, 1.0)])


class Evaluate(unittest.TestCase):
    def test_linear_between_anchors(self):
        pts = [(0.0, 0.0), (1.0, 1.0)]
        self.assertAlmostEqual(jitter.evaluate(pts, 0.25), 0.25)
        self.assertAlmostEqual(jitter.evaluate(pts, 2.0), 1.0)


class Offsets(unittest.TestCase):
    def test_zero_radius_stays(self):
        self.assertEqual(jitter.offset(jitter.DEFAULT_CURVE, 0), (0, 0))

    def test_within_radius(self):
        rng = random.Random(1)
        for _ in range(500):
            dx, dy = jitter.offset(list(jitter.DEFAULT_CURVE), 6, rng)
            self.assertLessEqual(math.hypot(dx, dy), 6 + 0.75)

    def test_curve_shapes_the_spread(self):
        def mean_distance(points):
            rng = random.Random(7)
            ds = [math.hypot(*jitter.offset(points, 20, rng)) for _ in range(2000)]
            return sum(ds) / len(ds)
        center = mean_distance([(0.0, 1.0), (1.0, 0.0)])
        edge = mean_distance([(0.0, 0.0), (1.0, 1.0)])
        self.assertLess(center, edge)

    def test_flat_zero_curve_keeps_the_path(self):
        self.assertEqual(jitter.offset([(0.0, 0.0), (1.0, 0.0)], 10, random.Random(3)), (0, 0))

    def test_steps_stay_in_image(self):
        out = jitter.jitter_steps([(0, 0), (9, 9)], 30, list(jitter.DEFAULT_CURVE), 10, 10, random.Random(2))
        self.assertTrue(all(0 <= x < 10 and 0 <= y < 10 for x, y in out))
        self.assertEqual(len(out), 2)


if __name__ == '__main__':
    unittest.main()
