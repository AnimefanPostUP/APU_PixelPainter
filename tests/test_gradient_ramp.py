"""Unit tests for gradients (model/gradient_ramp.py): stops and their sources, the blends
and midpoints, RGB / HSV, editing, text and the preset library.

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

gr = importlib.import_module(f'{_PACKAGE}.model.gradient_ramp')
Stop, Ramp = gr.Stop, gr.Ramp
RED, BLUE = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
COLORS = {'STAMP': RED, 'OTHER': BLUE, 'PRIMARY': (1.0, 1.0, 1.0), 'SECONDARY': (0.0, 0.0, 0.0),
          'TERTIARY': (0.5, 0.5, 0.5)}


class SampleTests(unittest.TestCase):
    def test_sources_and_ends(self):
        ramp = gr.default_ramp()
        self.assertEqual(gr.sample(ramp, 0.0, COLORS), (RED, 1.0))
        self.assertEqual(gr.sample(ramp, 1.0, COLORS), (BLUE, 1.0))
        rgb, _a = gr.sample(ramp, 0.5, COLORS)
        self.assertAlmostEqual(rgb[0], 0.5)
        fixed = Ramp((Stop(0.2, 'FIXED', (0.0, 1.0, 0.0)), Stop(0.8, 'PRIMARY')))
        self.assertEqual(gr.sample(fixed, 0.0, COLORS)[0], (0.0, 1.0, 0.0))     # before the first stop
        self.assertEqual(gr.sample(fixed, 1.0, COLORS)[0], (1.0, 1.0, 1.0))     # after the last

    def test_midpoint_and_blends(self):
        early = Ramp((Stop(0.0, 'STAMP', mid=0.2), Stop(1.0, 'OTHER')))
        self.assertAlmostEqual(gr.sample(early, 0.2, COLORS)[0][0], 0.5)     # half way at the midpoint
        hard = Ramp((Stop(0.0, 'STAMP', interp='CONSTANT'), Stop(1.0, 'OTHER')))
        self.assertEqual(gr.sample(hard, 0.9, COLORS)[0], RED)
        ease = Ramp((Stop(0.0, 'STAMP', interp='EASE'), Stop(1.0, 'OTHER')))
        self.assertGreater(gr.sample(ease, 0.2, COLORS)[0][0], 0.8)          # slow out of the first stop
        fade = Ramp((Stop(0.0, 'STAMP'), Stop(1.0, 'STAMP', alpha=0.0)))
        self.assertAlmostEqual(gr.sample(fade, 0.25, COLORS)[1], 0.75)

    def test_hsv_takes_the_short_way(self):
        ramp = Ramp((Stop(0.0, 'FIXED', (1.0, 0.0, 0.0)), Stop(1.0, 'FIXED', (1.0, 0.0, 1.0))), 'HSV')
        rgb, _a = gr.sample(ramp, 0.5, COLORS)                               # red -> magenta via pink
        self.assertAlmostEqual(rgb[0], 1.0)
        self.assertAlmostEqual(rgb[1], 0.0)
        self.assertGreater(rgb[2], 0.3)


class EditTests(unittest.TestCase):
    def test_add_move_remove(self):
        ramp, k = gr.default_ramp().added(0.5, COLORS)
        self.assertEqual(len(ramp.stops), 3)
        self.assertEqual(k, 1)
        self.assertEqual(ramp.stops[1].source, 'FIXED')
        self.assertAlmostEqual(ramp.stops[1].color[0], 0.5)                  # the color it had there
        moved, k = ramp.with_stop(1, position=0.95)
        self.assertEqual(k, 1)
        moved, k = moved.with_stop(1, position=1.0)                          # still sorted
        self.assertEqual([s.position for s in moved.stops], [0.0, 1.0, 1.0])
        self.assertEqual(len(ramp.removed(1).stops), 2)
        self.assertEqual(len(gr.default_ramp().removed(0).stops), 2)         # two stops at least

    def test_flip(self):
        ramp = Ramp((Stop(0.0, 'STAMP', interp='CONSTANT', mid=0.3), Stop(1.0, 'OTHER')))
        flipped = ramp.flipped()
        self.assertEqual([s.source for s in flipped.stops], ['OTHER', 'STAMP'])
        self.assertEqual(flipped.stops[0].interp, 'CONSTANT')                # the segment's blend moves with it
        self.assertAlmostEqual(flipped.stops[0].mid, 0.7)
        self.assertEqual(gr.sample(flipped, 0.1, COLORS)[0], BLUE)


class TextAndLibraryTests(unittest.TestCase):
    def test_round_trip(self):
        ramp = Ramp((Stop(0.0, 'PRIMARY', alpha=0.5), Stop(0.6, 'FIXED', (0.1, 0.2, 0.3), interp='SMOOTH', mid=0.3),
                     Stop(1.0, 'TERTIARY')), 'HSV')
        self.assertEqual(gr.decode(gr.encode(ramp)), ramp)
        self.assertEqual(gr.decode("not json"), gr.default_ramp())

    def test_library(self):
        lib = gr.Library()
        names = [n for n, _r, _u in lib.entries()]
        self.assertEqual(names, [n for n, _r in gr.BUILTINS])
        lib.save(lib.next_name(), gr.default_ramp().flipped())
        lib.save("Rim", gr.default_ramp())                                   # a user version of a built-in
        back = gr.decode_library(gr.encode_library(lib))
        entries = {n: (r, u) for n, r, u in back.entries()}
        self.assertTrue(entries["Gradient 1"][1])
        self.assertTrue(entries["Rim"][1])
        self.assertEqual(entries["Rim"][0], gr.default_ramp())
        self.assertTrue(back.delete("Rim"))
        self.assertFalse(dict((n, u) for n, _r, u in back.entries())["Rim"])  # the built-in again


if __name__ == '__main__':
    unittest.main()
