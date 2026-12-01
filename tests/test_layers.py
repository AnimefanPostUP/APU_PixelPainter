"""Unit tests for texture layers: the stack (model/layer_stack.py) and merging
(paint/layer_composite.py), both pure.

    python -m unittest discover -s tests -v
"""

import importlib
import os
import sys
import types
import unittest

import numpy as np

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

ls = importlib.import_module(f'{_PACKAGE}.model.layer_stack')
lc = importlib.import_module(f'{_PACKAGE}.paint.layer_composite')


def stack_of(*names):
    stack = ls.LayerStack(uid="tex")
    for name in names:
        stack.insert(ls.Layer(uid=name.lower(), name=name), len(stack))
    return stack


def solid(rgba, h=2, w=3):
    return np.tile(np.asarray(rgba, dtype=np.float32), (h, w, 1))


class StackTest(unittest.TestCase):
    def test_json_round_trip(self):
        stack = stack_of("Background", "Lines")
        stack.layers[1].opacity = 0.25
        stack.layers[1].blend = 'MUL'
        stack.layers[1].mask = "m1"
        stack.edit_mask = True
        back = ls.LayerStack.from_json(stack.to_json())
        self.assertEqual([l.name for l in back.layers], ["Background", "Lines"])
        self.assertEqual(back.layers[1].opacity, 0.25)
        self.assertEqual(back.layers[1].blend, 'MUL')
        self.assertTrue(back.editing_mask())
        self.assertEqual(back.image_uids(), ["background", "lines", "m1"])

    def test_bad_json(self):
        self.assertIsNone(ls.LayerStack.from_json(""))
        self.assertIsNone(ls.LayerStack.from_json("{not json"))
        self.assertIsNone(ls.LayerStack.from_json('{"layers": []}'))
        stack = ls.LayerStack.from_json('{"layers": [{"name": "A", "blend": "NOPE", "opacity": 5}], "active": 9}')
        self.assertEqual(stack.active, 0)
        self.assertEqual(stack.layers[0].blend, 'MIX')
        self.assertEqual(stack.layers[0].opacity, 1.0)

    def test_insert_above_active(self):
        stack = stack_of("A", "B", "C")
        stack.select(0)
        stack.insert(ls.Layer(uid="n", name="N"))
        self.assertEqual([l.name for l in stack.layers], ["A", "N", "B", "C"])
        self.assertEqual(stack.active, 1)

    def test_remove_keeps_one(self):
        stack = stack_of("A", "B")
        self.assertEqual(stack.remove(1).name, "B")
        self.assertEqual(stack.active, 0)
        self.assertIsNone(stack.remove(0))

    def test_move_keeps_active_layer(self):
        stack = stack_of("A", "B", "C")
        stack.select(1)                      # B
        self.assertTrue(stack.move(0, 2))    # A to the top
        self.assertEqual([l.name for l in stack.layers], ["B", "C", "A"])
        self.assertEqual(stack.active_layer.name, "B")
        self.assertFalse(stack.move(1, 1))

    def test_drop_index(self):
        stack = stack_of("A", "B", "C", "D")
        # gaps: 0 below A, 1 between A and B, ..., 4 above D
        self.assertEqual(stack.drop_index(0, 4), 3)   # A to the very top
        self.assertEqual(stack.drop_index(0, 1), 0)   # right above itself: no change
        self.assertEqual(stack.drop_index(3, 0), 0)   # D to the bottom
        self.assertEqual(stack.drop_index(3, 2), 2)   # D between B and C

    def test_unique_names(self):
        stack = stack_of("Layer 1", "Layer 2")
        self.assertEqual(stack.unique_name("Layer 1"), "Layer 1 2")
        self.assertEqual(stack.next_name(), "Layer 2 2")
        self.assertEqual(stack.unique_name("Ink"), "Ink")

    def test_merge_down_target(self):
        stack = stack_of("A", "B")
        self.assertEqual(stack.merge_down_target(1), 0)
        self.assertIsNone(stack.merge_down_target(0))

    def test_roots_drop_members_of_chosen_groups(self):
        stack = stack_of("A", "B", "C")
        stack.group(1, ls.Layer(uid="g", name="G", kind='GROUP'))      # A, [B] G, C
        g, b = stack.index_of("g"), stack.index_of("b")
        self.assertEqual(stack.roots([b, g, 0]), [0, g])

    def test_move_many_keeps_their_order(self):
        stack = stack_of("A", "B", "C", "D", "E")
        stack.select(2)                                         # C stays active
        self.assertTrue(stack.move_many([0, 2], 5))             # A and C to the top
        self.assertEqual([l.name for l in stack.layers], ["B", "D", "E", "A", "C"])
        self.assertEqual(stack.active_layer.name, "C")
        self.assertTrue(stack.move_many([3, 4], 0))             # ... and back to the bottom
        self.assertEqual([l.name for l in stack.layers], ["A", "C", "B", "D", "E"])
        self.assertFalse(stack.move_many([0, 1], 1))            # a gap between them: nothing changes
        self.assertFalse(stack.drop_many_changes([0, 1], 2))

    def test_move_many_into_a_group(self):
        stack = stack_of("A", "B", "C", "D")
        stack.insert(ls.Layer(uid="g", name="G", kind='GROUP'), len(stack))
        g = stack.index_of("g")
        self.assertTrue(stack.drop_many_changes([0, 2], 0, into=g))
        self.assertEqual([l.name for l in stack.layers], ["A", "B", "C", "D", "G"])   # a dry run
        self.assertTrue(stack.move_many([0, 2], 0, into=g))
        self.assertEqual([l.name for l in stack.layers], ["B", "D", "A", "C", "G"])
        self.assertEqual([l.parent for l in stack.layers], ["", "", "g", "g", ""])
        self.assertFalse(stack.move_many([2, 3], 0, into=stack.index_of("a")))   # into one of them / a pixel layer

    def test_group_many(self):
        stack = stack_of("A", "B", "C", "D")
        self.assertTrue(stack.group_many([0, 2], ls.Layer(uid="g", name="G")))
        self.assertEqual([l.name for l in stack.layers], ["B", "A", "C", "G", "D"])   # where C was
        self.assertEqual([l.parent for l in stack.layers], ["", "g", "g", "", ""])
        self.assertEqual(stack.active_layer.name, "G")
        self.assertTrue(stack.layers[3].is_group)

    def test_select_drops_edit_mask_without_mask(self):
        stack = stack_of("A", "B")
        stack.layers[1].mask = "m"
        stack.select(1)
        stack.edit_mask = True
        stack.select(0)
        self.assertFalse(stack.editing_mask())


class CompositeTest(unittest.TestCase):
    def test_single_layer_reproduces_itself(self):
        px = np.random.default_rng(1).random((4, 5, 4)).astype(np.float32)
        out = lc.composite([(px, 'MIX', 1.0, None)])
        np.testing.assert_allclose(out[px[..., 3] > 0], px[px[..., 3] > 0], atol=1e-5)

    def test_transparent_texels_keep_rgb(self):
        px = solid((0.2, 0.4, 0.6, 0.0))
        out = lc.composite([(px, 'MIX', 1.0, None)])
        np.testing.assert_allclose(out, px, atol=1e-6)

    def test_normal_over_opaque(self):
        base = solid((1.0, 0.0, 0.0, 1.0))
        top = solid((0.0, 0.0, 1.0, 0.5))
        out = lc.composite([(base, 'MIX', 1.0, None), (top, 'MIX', 1.0, None)])
        np.testing.assert_allclose(out[0, 0], (0.5, 0.0, 0.5, 1.0), atol=1e-6)

    def test_opacity_and_mask(self):
        base = solid((0.0, 0.0, 0.0, 1.0))
        top = solid((1.0, 1.0, 1.0, 1.0))
        mask = np.ones((2, 3), dtype=np.float32)
        mask[0, 0] = 0.0
        out = lc.composite([(base, 'MIX', 1.0, None), (top, 'MIX', 0.5, mask)])
        np.testing.assert_allclose(out[0, 0, :3], 0.0, atol=1e-6)    # masked out
        np.testing.assert_allclose(out[1, 1, :3], 0.5, atol=1e-6)    # half opacity

    def test_multiply_over_opaque(self):
        base = solid((0.5, 0.5, 0.5, 1.0))
        top = solid((0.5, 1.0, 0.0, 1.0))
        out = lc.composite([(base, 'MIX', 1.0, None), (top, 'MUL', 1.0, None)])
        np.testing.assert_allclose(out[0, 0], (0.25, 0.5, 0.0, 1.0), atol=1e-6)

    def test_blend_mode_over_nothing_is_normal(self):
        top = solid((0.3, 0.6, 0.9, 1.0))
        out = lc.composite([(top, 'MUL', 1.0, None)], base=np.zeros((2, 3, 4), dtype=np.float32))
        np.testing.assert_allclose(out[0, 0], (0.3, 0.6, 0.9, 1.0), atol=1e-6)

    def test_alpha_union(self):
        a = solid((1.0, 1.0, 1.0, 0.5))
        b = solid((0.0, 0.0, 0.0, 0.5))
        out = lc.composite([(a, 'MIX', 1.0, None), (b, 'MIX', 1.0, None)])
        self.assertAlmostEqual(float(out[0, 0, 3]), 0.75, places=6)
        # premultiplied: 0.5 * 0 + 0.5 * 0.5 * 1 = 0.25 -> / 0.75
        self.assertAlmostEqual(float(out[0, 0, 0]), 0.25 / 0.75, places=5)

    def test_box_matches_full(self):
        rng = np.random.default_rng(7)
        layers = [(rng.random((6, 7, 4)).astype(np.float32), blend, op, None)
                  for blend, op in (('MIX', 1.0), ('SCREEN', 0.7), ('HUE', 0.5))]
        full = lc.composite(layers)
        y0, y1, x0, x1 = 1, 4, 2, 6
        box = lc.composite([(px[y0:y1, x0:x1], b, o, m) for px, b, o, m in layers])
        np.testing.assert_allclose(box, full[y0:y1, x0:x1], atol=1e-6)

    def test_mask_values(self):
        m = np.array([[[1, 1, 1, 1], [0, 0, 0, 1], [1, 1, 1, 0.5]]], dtype=np.float32)
        np.testing.assert_allclose(lc.mask_values(m), [[1.0, 0.0, 0.5]])

    def test_bake_layer(self):
        px = solid((0.2, 0.2, 0.2, 0.8))
        mask = np.full((2, 3), 0.5, dtype=np.float32)
        out = lc.bake_layer(px, 0.5, mask)
        np.testing.assert_allclose(out[..., 3], 0.2, atol=1e-6)
        np.testing.assert_allclose(out[..., :3], 0.2, atol=1e-6)

    def test_resize_nearest(self):
        src = np.arange(2 * 2 * 4, dtype=np.float32).reshape(2, 2, 4)
        up = lc.resize_nearest(src, 4, 4)
        self.assertEqual(up.shape, (4, 4, 4))
        np.testing.assert_array_equal(up[0, 0], src[0, 0])
        np.testing.assert_array_equal(up[3, 3], src[1, 1])
        np.testing.assert_array_equal(up[1, 2], src[0, 1])
        down = lc.resize_nearest(up, 2, 2)
        np.testing.assert_array_equal(down, src)
        self.assertIsNot(lc.resize_nearest(src, 2, 2), src)

    def test_changed_box(self):
        a = np.zeros((5, 6, 4), dtype=np.float32)
        b = a.copy()
        self.assertIsNone(lc.changed_box(a, b))
        b[1, 2, 0] = 1.0
        b[3, 4, 3] = 1.0
        self.assertEqual(lc.changed_box(a, b), (1, 4, 2, 5))

    def test_merge_down_matches_composite_for_normal_lower(self):
        rng = np.random.default_rng(3)
        below = solid((0.1, 0.2, 0.3, 1.0), 4, 4)
        lower = rng.random((4, 4, 4)).astype(np.float32)
        upper = rng.random((4, 4, 4)).astype(np.float32)
        stacked = lc.composite([(below, 'MIX', 1.0, None), (lower, 'MIX', 0.6, None), (upper, 'MIX', 0.8, None)])
        merged = lc.blend_over(lc.bake_layer(lower, 0.6), upper, 'MIX', 0.8)
        flat = lc.composite([(below, 'MIX', 1.0, None), (merged, 'MIX', 1.0, None)])
        np.testing.assert_allclose(flat, stacked, atol=1e-5)


if __name__ == '__main__':
    unittest.main()
