"""Unit tests for the curve presets (model/curve_presets.py): built-ins per curve kind,
user presets over them, the JSON round trip.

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

presets = importlib.import_module(f'{_PACKAGE}.model.curve_presets')
cp = presets


class BuiltinTests(unittest.TestCase):
    def test_every_kind_has_valid_builtins(self):
        for kind in presets.KINDS.values():
            self.assertGreaterEqual(len(kind.builtins), presets.QUICK_COUNT if kind.id != 'jitter' else 4)
            for name, points in kind.builtins:
                self.assertLessEqual(len(name), presets.NAME_LENGTH)
                self.assertIsNotNone(presets.normalize(points, kind.handles), name)
            self.assertIsNotNone(presets.normalize(kind.linear))

    def test_falloff_keeps_handle_types(self):
        stepped = presets.Library().find('falloff', 'stepped')
        self.assertEqual(stepped.points[0][2], 'VECTOR')
        self.assertTrue(stepped.builtin and not stepped.user)

    def test_other_kinds_drop_handle_types(self):
        pts = presets.normalize([(0.0, 1.0, 'VECTOR'), (1.0, 0.0, 'VECTOR')], handles=False)
        self.assertEqual(pts, ((0.0, 1.0), (1.0, 0.0)))

    def test_quick_row_is_builtins_only(self):
        lib = presets.Library({'falloff': [("Mine", [(0, 1), (1, 0)])]})
        quick = lib.quick('falloff')
        self.assertEqual(len(quick), presets.QUICK_COUNT)
        self.assertTrue(all(p.builtin for p in quick))


class LibraryTests(unittest.TestCase):
    def test_save_find_overwrite_delete(self):
        lib = presets.Library()
        self.assertTrue(lib.save('ao', "  Soft   Glow ", [(1, 1), (0, 0.2)]))
        found = lib.find('ao', 'soft glow')
        self.assertEqual(found.name, "Soft Glow")
        self.assertEqual(found.points, ((0.0, 0.2), (1.0, 1.0)))
        lib.save('ao', "SOFT GLOW", [(0, 0), (1, 0.5)])
        self.assertEqual(len(lib.user_presets('ao')), 1)
        self.assertEqual(lib.find('ao', 'soft glow').points[-1], (1.0, 0.5))
        self.assertTrue(lib.delete('ao', 'Soft Glow'))
        self.assertIsNone(lib.find('ao', 'soft glow'))

    def test_bad_input_is_refused(self):
        lib = presets.Library()
        self.assertFalse(lib.save('ao', "   ", [(0, 0), (1, 1)]))
        self.assertFalse(lib.save('ao', "One", [(0, 0)]))
        self.assertFalse(lib.save('nope', "One", [(0, 0), (1, 1)]))

    def test_names_are_short(self):
        lib = presets.Library()
        lib.save('edge', "A very long preset name", [(0, 1), (1, 0)])
        self.assertEqual(lib.user_presets('edge')[0].name, "A very long")   # cut, no trailing space

    def test_override_takes_the_builtins_place_and_delete_restores_it(self):
        lib = presets.Library()
        names = [p.name for p in lib.entries('jitter')]
        lib.save('jitter', "ring", [(0, 1), (1, 1)])
        entries = lib.entries('jitter')
        self.assertEqual([p.name for p in entries], [n if n != "Ring" else "ring" for n in names])
        ring = lib.find('jitter', 'Ring')
        self.assertTrue(ring.builtin and ring.user)
        self.assertEqual(ring.points, ((0.0, 1.0), (1.0, 1.0)))
        lib.delete('jitter', 'Ring')
        self.assertFalse(lib.find('jitter', 'Ring').user)

    def test_user_presets_follow_the_builtins(self):
        lib = presets.Library({'fill': [("Zed", [(0, 1), (1, 0)])]})
        self.assertEqual(lib.entries('fill')[-1].name, "Zed")

    def test_json_round_trip(self):
        lib = presets.Library()
        lib.save('falloff', "Corner", [(0, 1, 'VECTOR'), (0.5, 0.5), (1, 0, 'VECTOR')])
        lib.save('ao', "Dark", [(0, 0), (1, 0.8)])
        back = presets.decode(presets.encode(lib))
        self.assertEqual(back.user, lib.user)

    def test_broken_json_gives_an_empty_library(self):
        for text in ("", "{", "[]", '{"kinds": {"ao": [{"name": "x"}], "bad": []}}'):
            self.assertEqual(presets.decode(text).user, {}, text)


class CurveTests(unittest.TestCase):
    def test_same_curve_ignores_handles_and_tiny_differences(self):
        self.assertTrue(presets.same_curve([(0, 1, 'VECTOR'), (1, 0)], [(0.0005, 1.0), (1.0, 0.0)]))
        self.assertFalse(presets.same_curve([(0, 1), (1, 0)], [(0, 1), (0.5, 0.5), (1, 0)]))
        self.assertFalse(presets.same_curve(None, [(0, 1), (1, 0)]))

    def test_sampler(self):
        down = presets.sampler('falloff', ((0.0, 1.0), (1.0, 0.0)))
        self.assertAlmostEqual(down(0.25), 0.75)
        jitter_ring = presets.sampler('jitter', ((0.0, 0.0), (0.5, 0.0), (1.0, 1.0)))
        self.assertAlmostEqual(jitter_ring(0.75), 0.5)


if __name__ == '__main__':
    unittest.main()


class FlipAndCommonTests(unittest.TestCase):
    def test_flip(self):
        pts = [(0.0, 0.0), (0.25, 1.0, 'VECTOR'), (1.0, 0.5)]
        self.assertEqual(cp.flip_points(pts, 'X'), [(0.0, 0.5), (0.75, 1.0, 'VECTOR'), (1.0, 0.0)])
        self.assertEqual(cp.flip_points(pts, 'Y'), [(0.0, 1.0), (0.25, 0.0, 'VECTOR'), (1.0, 0.5)])
        self.assertEqual(cp.flip_points(cp.flip_points(pts, 'X'), 'X'), [(0.0, 0.0), (0.25, 1.0, 'VECTOR'), (1.0, 0.5)])

    def test_every_window_has_the_common_shapes(self):
        common = {cp._key(name) for name, _points in cp.COMMON}
        for kind in cp.KINDS.values():
            names = [cp._key(name) for name, _points in kind.builtins]
            self.assertTrue(common <= set(names), kind.id)
            self.assertEqual(len(names), len(set(names)), kind.id)        # no name twice

