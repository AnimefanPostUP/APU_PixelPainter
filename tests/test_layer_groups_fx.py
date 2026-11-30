"""Unit tests for layer groups and FX layers: the stack's tree (model/layer_stack.py), the
FX catalog (model/layer_fx.py), the filters (paint/layer_fx.py) and merging the tree
(paint/layer_composite.py). All pure.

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
layer_fx = importlib.import_module(f'{_PACKAGE}.model.layer_fx')
fx = importlib.import_module(f'{_PACKAGE}.paint.layer_fx')
lc = importlib.import_module(f'{_PACKAGE}.paint.layer_composite')


def L(name, kind='PIXEL', parent="", **kwargs):
    return ls.Layer(uid=name.lower(), name=name, kind=kind, parent=parent, **kwargs)


def stack_of(*layers):
    stack = ls.LayerStack(uid="tex", layers=list(layers))
    stack.normalize()
    return stack


def names(stack):
    return [layer.name for layer in stack.layers]


def solid(rgba, h=4, w=4):
    return np.tile(np.asarray(rgba, dtype=np.float32), (h, w, 1))


class TreeTest(unittest.TestCase):
    def sample(self):
        # bottom -> top: BG, [A, B] in G, Top
        return stack_of(L("BG"), L("A", parent="g"), L("B", parent="g"), L("G", 'GROUP'), L("Top"))

    def test_normalize_gathers_members_under_their_group(self):
        stack = stack_of(L("A", parent="g"), L("X"), L("G", 'GROUP'), L("B", parent="g"))
        self.assertEqual(names(stack), ["X", "A", "B", "G"])
        stack = stack_of(L("A", parent="nope"), L("B", parent="b"))      # bad parents: top level
        self.assertEqual([l.parent for l in stack.layers], ["", ""])

    def test_cycles_and_depth_are_cut(self):
        stack = stack_of(L("G1", 'GROUP', parent="g2"), L("G2", 'GROUP', parent="g1"))
        self.assertTrue(any(not l.parent for l in stack.layers))
        chain = [L(f"G{k}", 'GROUP', parent=f"g{k - 1}" if k else "") for k in range(ls.MAX_DEPTH + 2)]
        stack = stack_of(*chain)
        self.assertLessEqual(max(stack.depth(i) for i in range(len(stack))), ls.MAX_DEPTH)

    def test_blocks_members_depth(self):
        stack = self.sample()
        g = stack.index_of("g")
        self.assertEqual(stack.block_start(g), 1)
        self.assertEqual(list(stack.block(g)), [1, 2, 3])
        self.assertEqual(stack.members(g), [1, 2])
        self.assertEqual(stack.depth(1), 1)
        self.assertEqual(stack.depth(g), 0)
        self.assertEqual(stack.block_start(0), 0)

    def test_frame_uids_only_for_pixel_layers(self):
        stack = stack_of(L("BG"), L("G", 'GROUP', mask="m"), L("F", 'FX', fx='INVERT'))
        self.assertEqual(stack.image_uids(), ["bg", "m"])
        self.assertEqual(stack.layers[2].frame_uid(3), "f")
        self.assertFalse(stack.layers[1].animated)

    def test_tree_lines(self):
        # bottom -> top: BG, [A, [F on B], B] in G, Top
        stack = stack_of(L("BG"), L("A", parent="g"), L("F", 'FX', fx='BLUR', parent="b"), L("B", parent="g"),
                         L("G", 'GROUP'), L("Top"))
        self.assertEqual(stack.tree_lines(stack.index_of("top")), [])
        self.assertEqual(stack.tree_lines(stack.index_of("b")), [True])       # A is below it: a tee
        self.assertEqual(stack.tree_lines(stack.index_of("f")), [True, False])  # G's line goes on; F: an elbow
        self.assertEqual(stack.tree_lines(stack.index_of("a")), [False])      # the last in G: an elbow

    def test_backup_copy_keeps_the_tree(self):
        """A bundle restored as a copy (backup/bundle.remap_stack) reads back with the same
        order, groups and FX on their layers."""
        bundle = importlib.import_module(f'{_PACKAGE}.backup.bundle')
        stack = stack_of(L("BG"), L("F", 'FX', fx='OUTLINE', parent="body"), L("Body", parent="g"), L("G", 'GROUP'),
                         L("P", 'FX', fx='POSTERIZE'))
        out = bundle.remap_stack(stack.to_json(), {'bg': 'BG2', 'body': 'BODY2'}, 's2')
        back = ls.LayerStack.from_json(out)
        self.assertEqual(names(back), names(stack))
        self.assertEqual(back.owner(1), 2)
        self.assertEqual(back.parent_index(2), 3)
        self.assertEqual([l.kind for l in back.layers], ['PIXEL', 'FX', 'PIXEL', 'GROUP', 'FX'])

    def test_rows_hide_collapsed_groups(self):
        stack = self.sample()
        self.assertEqual(stack.rows(), [4, 3, 2, 1, 0])
        stack.layers[3].expanded = False
        self.assertEqual(stack.rows(), [4, 3, 0])

    def test_shown_and_locked_follow_the_groups(self):
        stack = self.sample()
        stack.layers[3].visible = False
        self.assertFalse(stack.shown(1))
        self.assertTrue(stack.shown(0))
        stack.layers[3].locked = True
        self.assertEqual(stack.locked_by(2), 3)
        self.assertIsNone(stack.locked_by(4))

    def test_insert_goes_into_the_active_group(self):
        stack = self.sample()
        stack.select(stack.index_of("g"))
        stack.insert(L("New"))
        self.assertEqual(stack.active_layer.name, "New")
        self.assertEqual(stack.active_layer.parent, "g")
        self.assertEqual(names(stack), ["BG", "A", "B", "New", "G", "Top"])
        stack.select(stack.index_of("a"))
        stack.insert(L("Next"))
        self.assertEqual(stack.active_layer.parent, "g")
        self.assertEqual(names(stack)[:3], ["BG", "A", "Next"])

    def test_step_moves_blocks_in_and_out_of_groups(self):
        stack = self.sample()
        bg = stack.index_of("bg")
        self.assertTrue(stack.step(bg, 1))                        # up: into the open group, at its bottom
        self.assertEqual(names(stack), ["BG", "A", "B", "G", "Top"])
        self.assertEqual(stack.layers[stack.index_of("bg")].parent, "g")
        self.assertTrue(stack.step(stack.index_of("a"), -1))       # down past BG, still in the group
        self.assertEqual(names(stack), ["A", "BG", "B", "G", "Top"])
        self.assertTrue(stack.step(0, -1))                         # its group's bottom: out, below it
        self.assertEqual(stack.layers[0].parent, "")
        self.assertEqual(stack.block_start(stack.index_of("g")), 1)
        stack = self.sample()
        b = stack.index_of("b")
        self.assertTrue(stack.step(b, 1))                          # the top of its group: out, above it
        self.assertEqual(names(stack), ["BG", "A", "G", "B", "Top"])
        self.assertEqual(stack.layers[3].parent, "")
        stack = self.sample()
        g = stack.index_of("g")
        self.assertTrue(stack.step(g, -1))                         # a group moves with its layers
        self.assertEqual(names(stack), ["A", "B", "G", "BG", "Top"])
        self.assertIsNone(stack.step_target(len(stack) - 1, 1))

    def test_step_skips_a_collapsed_group(self):
        stack = self.sample()
        stack.layers[3].expanded = False
        stack.step(stack.index_of("top"), -1)
        self.assertEqual(names(stack), ["BG", "Top", "A", "B", "G"])
        self.assertEqual(stack.layers[1].parent, "")

    def test_move_to_gap_and_into(self):
        stack = self.sample()
        top = stack.index_of("top")
        self.assertTrue(stack.move_to(top, 2))                     # between A and B: into the group
        self.assertEqual(names(stack), ["BG", "A", "Top", "B", "G"])
        self.assertEqual(stack.layers[2].parent, "g")
        stack = self.sample()
        self.assertTrue(stack.move_to(stack.index_of("bg"), 0, into=stack.index_of("g")))
        self.assertEqual(names(stack), ["A", "B", "BG", "G", "Top"])
        self.assertEqual(stack.layers[2].parent, "g")
        stack = self.sample()
        g = stack.index_of("g")
        self.assertFalse(stack.move_to(g, 2))                      # into itself: nothing
        self.assertFalse(stack.move_to(g, 0, into=g))
        self.assertTrue(stack.move_to(g, 0))                       # the whole block, below BG
        self.assertEqual(names(stack), ["A", "B", "G", "BG", "Top"])

    def test_group_and_ungroup(self):
        stack = stack_of(L("BG"), L("A"), L("B"))
        self.assertTrue(stack.group(1, L("G", 'GROUP')))
        self.assertEqual(names(stack), ["BG", "A", "G", "B"])
        self.assertEqual(stack.active_layer.name, "G")
        self.assertEqual(stack.layers[1].parent, "g")
        stack.ungroup(stack.index_of("g"))
        self.assertEqual(names(stack), ["BG", "A", "B"])
        self.assertEqual(stack.active_layer.name, "A")
        self.assertTrue(all(not l.parent for l in stack.layers))

    def test_remove_block(self):
        stack = self.sample()
        stack.select(stack.index_of("top"))
        removed = stack.remove_block(stack.index_of("g"))
        self.assertEqual([l.name for l in removed], ["A", "B", "G"])
        self.assertEqual(names(stack), ["BG", "Top"])
        self.assertEqual(stack.active_layer.name, "Top")
        only = stack_of(L("A", parent="g"), L("G", 'GROUP'))
        self.assertIsNone(only.remove_block(1))                    # nothing would be left

    def test_merge_down_target_stays_in_the_group(self):
        stack = self.sample()
        self.assertEqual(stack.merge_down_target(stack.index_of("b")), stack.index_of("a"))
        self.assertIsNone(stack.merge_down_target(stack.index_of("a")))   # its group's bottom
        self.assertEqual(stack.merge_down_target(stack.index_of("top")), stack.index_of("g"))
        self.assertEqual(stack.merge_down_target(stack.index_of("g")), stack.index_of("bg"))

    def test_editing_mask_of_a_group_is_always_on(self):
        stack = stack_of(L("BG"), L("G", 'GROUP', mask="m"))
        stack.select(1)
        stack.edit_mask = False
        self.assertTrue(stack.editing_mask())

    def test_json_round_trip_keeps_the_tree(self):
        stack = self.sample()
        stack.insert(L("Fx", 'FX', fx='POSTERIZE', params={'levels': 3}), len(stack))
        stack.layers[3].passthrough = True
        back = ls.LayerStack.from_json(stack.to_json())
        self.assertEqual(names(back), names(stack))
        self.assertEqual(back.layers[1].parent, "g")
        self.assertTrue(back.layers[3].passthrough)
        fx_layer = back.layers[back.index_of("fx")]
        self.assertEqual(fx_layer.kind, 'FX')
        self.assertEqual(fx_layer.fx_params()['levels'], 3)


class CatalogTest(unittest.TestCase):
    def test_every_fx_has_a_filter_and_defaults(self):
        for item in layer_fx.CATALOG:
            self.assertIn(item.id, fx._FILTERS, item.id)
            self.assertEqual(set(layer_fx.defaults(item.id)), {p.key for p in item.params})

    def test_normalize_clamps_and_fills_in(self):
        p = layer_fx.normalize('POSTERIZE', {'levels': 99, 'dither': "x"})
        self.assertEqual(p['levels'], 32)
        self.assertEqual(p['dither'], 0.0)
        p = layer_fx.normalize('OUTLINE', {'side': 'NOPE', 'color': [2, -1, 0.5]})
        self.assertEqual(p['side'], 'OUTSIDE')
        self.assertEqual(p['color'], (1.0, 0.0, 0.5))
        p = layer_fx.normalize('QUANTIZE', {'palette': ["#ff0000", [0, 1, 0], "junk"]})
        self.assertEqual(p['palette'], ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
        self.assertEqual(layer_fx.normalize('NOPE', {'a': 1}), {})


class CurvesTest(unittest.TestCase):
    def test_curve_param_is_cleaned(self):
        p = layer_fx.normalize('CURVES', {'curve': [[1.2, 0.5], [0.0, -1.0], "junk"], 'channel': 'NOPE'})
        self.assertEqual(p['curve'], ((0.0, 0.0), (1.0, 0.5)))
        self.assertEqual(p['channel'], 'RGB')
        self.assertEqual(layer_fx.normalize('CURVES', {'curve': [[0.5, 0.5]]})['curve'], layer_fx.LINEAR_CURVE)
        self.assertEqual(layer_fx.storable(p)['curve'], [[0.0, 0.0], [1.0, 0.5]])

    def test_linear_curve_keeps_and_inverted_inverts(self):
        src = solid((0.2, 0.6, 0.9, 0.5), 2, 2)
        np.testing.assert_allclose(fx.apply('CURVES', src, {}), src, atol=2e-3)
        out = fx.apply('CURVES', src, {'curve': [[0.0, 1.0], [1.0, 0.0]]})
        np.testing.assert_allclose(out[0, 0], (0.8, 0.4, 0.1, 0.5), atol=2e-3)

    def test_one_channel_only(self):
        src = solid((0.2, 0.6, 0.9, 1.0), 1, 1)
        out = fx.apply('CURVES', src, {'curve': [[0.0, 1.0], [1.0, 1.0]], 'channel': 'G'})
        np.testing.assert_allclose(out[0, 0], (0.2, 1.0, 0.9, 1.0), atol=2e-3)


class FilterTest(unittest.TestCase):
    def test_every_filter_keeps_the_shape(self):
        rng = np.random.default_rng(1)
        src = rng.random((9, 7, 4)).astype(np.float32)
        for item in layer_fx.CATALOG:
            out = fx.apply(item.id, src, layer_fx.defaults(item.id), (3, 5))
            self.assertEqual(out.shape, src.shape, item.id)
            self.assertTrue(np.isfinite(out).all(), item.id)

    def test_hsl_round_trip_and_hue_shift(self):
        rgb = np.array([[[1.0, 0.0, 0.0], [0.2, 0.6, 0.4]]], dtype=np.float32)
        h, s, l = fx.rgb_to_hsl(rgb)
        np.testing.assert_allclose(fx.hsl_to_rgb(h, s, l), rgb, atol=1e-5)
        red = solid((1.0, 0.0, 0.0, 1.0), 1, 1)
        out = fx.apply('HSL', red, {'hue': 120.0})
        np.testing.assert_allclose(out[0, 0], (0.0, 1.0, 0.0, 1.0), atol=1e-5)
        gray = fx.apply('HSL', red, {'saturation': -1.0})
        self.assertAlmostEqual(float(gray[0, 0, 0]), float(gray[0, 0, 1]), places=5)

    def test_posterize_levels(self):
        src = solid((0.4, 0.6, 0.1, 1.0), 1, 1)
        out = fx.apply('POSTERIZE', src, {'levels': 2})
        np.testing.assert_allclose(out[0, 0, :3], (0.0, 1.0, 0.0))

    def test_quantize_picks_the_nearest_palette_color(self):
        src = solid((0.9, 0.1, 0.1, 0.5), 2, 2)
        out = fx.apply('QUANTIZE', src, {'palette': [(1, 0, 0), (0, 0, 1)]})
        np.testing.assert_allclose(out[..., :3], np.tile([1.0, 0.0, 0.0], (2, 2, 1)))
        np.testing.assert_allclose(out[..., 3], 0.5)                  # alpha kept
        np.testing.assert_allclose(fx.apply('QUANTIZE', src, {}), src)  # no palette: as is

    def test_outline_outside_and_inside(self):
        src = np.zeros((5, 5, 4), dtype=np.float32)
        src[2, 2] = (1.0, 1.0, 1.0, 1.0)
        out = fx.apply('OUTLINE', src, {'width': 1, 'color': (1.0, 0.0, 0.0)})
        self.assertEqual(int((out[..., 3] > 0).sum()), 5)            # the pixel + 4 neighbours
        np.testing.assert_allclose(out[2, 3], (1.0, 0.0, 0.0, 1.0))
        np.testing.assert_allclose(out[2, 2], (1.0, 1.0, 1.0, 1.0))
        corners = fx.apply('OUTLINE', src, {'width': 1, 'corners': True})
        self.assertEqual(int((corners[..., 3] > 0).sum()), 9)
        inside = fx.apply('OUTLINE', src, {'side': 'INSIDE', 'color': (0.0, 0.0, 1.0)})
        np.testing.assert_allclose(inside[2, 2], (0.0, 0.0, 1.0, 1.0))

    def test_shadow_goes_down_right(self):
        src = np.zeros((5, 5, 4), dtype=np.float32)
        src[2, 2] = (1.0, 1.0, 1.0, 1.0)
        out = fx.apply('SHADOW', src, {'offset_x': 1, 'offset_y': 1, 'opacity': 1.0})
        np.testing.assert_allclose(out[1, 3], (0.0, 0.0, 0.0, 1.0))  # rows go bottom-up: row 1 is lower
        np.testing.assert_allclose(out[2, 2], (1.0, 1.0, 1.0, 1.0))

    def test_patterns_are_anchored_to_the_texture(self):
        rng = np.random.default_rng(3)
        full = rng.random((12, 12, 4)).astype(np.float32)
        for fx_id, params in (('NOISE', {'amount': 0.5}), ('POSTERIZE', {'levels': 3, 'dither': 1.0}),
                              ('PIXELATE', {'size': 4})):
            whole = fx.apply(fx_id, full, params)
            part = fx.apply(fx_id, full[3:11, 2:10], params, origin=(3, 2))
            if fx_id == 'PIXELATE':        # blocks cut by the box differ: compare whole blocks only
                np.testing.assert_allclose(part[1:5, 2:6], whole[4:8, 4:8], atol=1e-6)
            else:
                np.testing.assert_allclose(part, whole[3:11, 2:10], atol=1e-6, err_msg=fx_id)

    def test_blur_keeps_a_flat_image(self):
        src = solid((0.3, 0.5, 0.7, 1.0), 6, 6)
        np.testing.assert_allclose(fx.apply('BLUR', src, {'radius': 2}), src, atol=1e-6)
        self.assertEqual(fx.reach('BLUR', {'radius': 3}), 3)
        self.assertEqual(fx.reach('HSL', {}), 0)


class CompositeTreeTest(unittest.TestCase):
    def test_plain_tuples_still_merge_like_composite(self):
        a, b = solid((1.0, 0.0, 0.0, 1.0)), solid((0.0, 0.0, 1.0, 0.5))
        old = lc.composite([(a, 'MIX', 1.0, None), (b, 'MIX', 1.0, None)])
        new = lc.composite_parts([(a, 'MIX', 1.0, None), (b, 'MIX', 1.0, None)], a.shape)
        np.testing.assert_allclose(new, old)

    def test_fx_changes_only_what_lies_below(self):
        bg = solid((1.0, 0.0, 0.0, 1.0))
        top = solid((0.0, 1.0, 0.0, 1.0))
        top[:, :2, 3] = 0.0
        parts = [lc.Part('PIXEL', bg, 'MIX', 1.0, None), lc.Part('FX', ('INVERT', {}), 'MIX', 1.0, None),
                 lc.Part('PIXEL', top, 'MIX', 1.0, None)]
        out = lc.composite_parts(parts, bg.shape)
        np.testing.assert_allclose(out[0, 0], (0.0, 1.0, 1.0, 1.0))   # inverted red under the hole
        np.testing.assert_allclose(out[0, 3], (0.0, 1.0, 0.0, 1.0))   # the layer above: untouched

    def test_fx_opacity_and_mask_mix_it_in(self):
        bg = solid((1.0, 1.0, 1.0, 1.0), 1, 2)
        mask = np.array([[1.0, 0.0]], dtype=np.float32)
        out = lc.composite_parts([lc.Part('PIXEL', bg, 'MIX', 1.0, None),
                                  lc.Part('FX', ('INVERT', {}), 'MIX', 0.5, mask)], bg.shape)
        np.testing.assert_allclose(out[0, 0, :3], 0.5)
        np.testing.assert_allclose(out[0, 1, :3], 1.0)

    def test_isolated_group_keeps_fx_inside(self):
        bg = solid((1.0, 0.0, 0.0, 1.0))
        dot = np.zeros_like(bg)
        dot[0, 0] = (0.0, 0.0, 1.0, 1.0)
        group = [lc.Part('PIXEL', dot, 'MIX', 1.0, None), lc.Part('FX', ('INVERT', {}), 'MIX', 1.0, None)]
        out = lc.composite_parts([lc.Part('PIXEL', bg, 'MIX', 1.0, None),
                                  lc.Part('GROUP', group, 'MIX', 1.0, None, False)], bg.shape)
        np.testing.assert_allclose(out[0, 0], (1.0, 1.0, 0.0, 1.0))   # the inverted dot
        np.testing.assert_allclose(out[1, 1], (1.0, 0.0, 0.0, 1.0))   # the background: untouched
        through = lc.composite_parts([lc.Part('PIXEL', bg, 'MIX', 1.0, None),
                                      lc.Part('GROUP', group, 'MIX', 1.0, None, True)], bg.shape)
        np.testing.assert_allclose(through[1, 1], (0.0, 1.0, 1.0, 1.0))   # pass through: inverted too

    def test_group_mask_hides_the_group(self):
        bg = solid((1.0, 0.0, 0.0, 1.0), 1, 2)
        green = solid((0.0, 1.0, 0.0, 1.0), 1, 2)
        mask = np.array([[1.0, 0.0]], dtype=np.float32)
        out = lc.composite_parts([lc.Part('PIXEL', bg, 'MIX', 1.0, None),
                                  lc.Part('GROUP', [lc.Part('PIXEL', green, 'MIX', 1.0, None)], 'MIX', 1.0, mask)],
                                 bg.shape)
        np.testing.assert_allclose(out[0, 0], (0.0, 1.0, 0.0, 1.0))
        np.testing.assert_allclose(out[0, 1], (1.0, 0.0, 0.0, 1.0))


class HookTest(unittest.TestCase):
    def tree(self):
        """bottom -> top: BG, A with its FX [F1, F2] (children), Top FX (all below)."""
        return stack_of(L("BG"), L("F1", 'FX', fx='INVERT', parent="a"), L("F2", 'FX', fx='BLUR', parent="a"),
                        L("A"), L("Top", 'FX', fx='POSTERIZE'))

    def test_fx_children_of_a_pixel_layer(self):
        stack = self.tree()
        self.assertEqual(names(stack), ["BG", "F1", "F2", "A", "Top"])
        a = stack.index_of("a")
        self.assertEqual(stack.owner(stack.index_of("f1")), a)
        self.assertIsNone(stack.owner(stack.index_of("top")))
        self.assertEqual(list(stack.block(a)), [1, 2, 3])
        self.assertTrue(stack.has_members(a))
        self.assertEqual(stack.depth(stack.index_of("f2")), 1)
        stack.layers[a].expanded = False
        self.assertEqual(stack.rows(), [4, 3, 0])                    # its FX folded away

    def test_only_fx_layers_go_into_a_pixel_layer(self):
        stack = stack_of(L("BG"), L("X", parent="bg"), L("G", 'GROUP', parent="bg"))
        self.assertEqual([l.parent for l in stack.layers], ["", "", ""])
        stack = self.tree()
        self.assertFalse(stack.move_to(0, 0, into=stack.index_of("a")))   # a pixel layer: no
        bg = stack.index_of("bg")
        self.assertFalse(stack.move_to(bg, 2))                       # among A's FX: below A -- where it is
        top = stack.index_of("top")
        stack.layers[top].kind, stack.layers[top].fx = 'PIXEL', ""
        self.assertTrue(stack.move_to(top, 2))                       # a pixel layer: below A, not among its FX
        self.assertEqual(names(stack), ["BG", "Top", "F1", "F2", "A"])
        self.assertEqual(stack.layers[1].parent, "")

    def test_attach_and_detach(self):
        stack = self.tree()
        top = stack.index_of("top")
        self.assertTrue(stack.can_attach(top))
        self.assertTrue(stack.attach(top))                           # onto A, as its top FX
        self.assertEqual(names(stack), ["BG", "F1", "F2", "Top", "A"])
        self.assertEqual(stack.owner(stack.index_of("top")), stack.index_of("a"))
        self.assertTrue(stack.attach(stack.index_of("top")))         # again: all below, above A
        self.assertEqual(names(stack), ["BG", "F1", "F2", "A", "Top"])
        self.assertIsNone(stack.owner(stack.index_of("top")))
        plain = stack_of(L("BG"), L("F1", 'FX', fx='INVERT'), L("F2", 'FX', fx='BLUR'))
        self.assertFalse(plain.can_attach(2))                        # an FX below: nothing to apply it to
        grouped = stack_of(L("BG"), L("F", 'FX', fx='INVERT', parent="g"), L("G", 'GROUP'))
        self.assertFalse(grouped.can_attach(1))                      # the group's bottom: nothing in the group

    def test_moving_a_layer_takes_its_fx(self):
        stack = self.tree()
        self.assertTrue(stack.step(stack.index_of("a"), -1))
        self.assertEqual(names(stack), ["F1", "F2", "A", "BG", "Top"])
        f2 = stack.index_of("f2")
        self.assertTrue(stack.step(f2, 1))                           # the top of its layer: out, above it
        self.assertEqual(names(stack), ["F1", "A", "F2", "BG", "Top"])
        self.assertIsNone(stack.owner(stack.index_of("f2")))
        removed = stack.remove_block(stack.index_of("a"))
        self.assertEqual([l.name for l in removed], ["F1", "A"])

    def test_merge_down_of_fx_on_a_layer(self):
        stack = self.tree()
        self.assertEqual(stack.merge_down_target(stack.index_of("f1")), stack.index_of("a"))   # the lowest: into A
        self.assertIsNone(stack.merge_down_target(stack.index_of("f2")))
        self.assertEqual(stack.merge_down_target(stack.index_of("a")), stack.index_of("bg"))

    def test_insert_next_to_a_layers_fx(self):
        stack = self.tree()
        stack.select(stack.index_of("f2"))
        stack.insert(L("F3", 'FX', fx='NOISE'))
        self.assertEqual(stack.layers[stack.active].parent, "a")     # a new FX joins A's FX
        stack.insert(L("P"))
        self.assertEqual(stack.layers[stack.active].parent, "")      # a pixel layer goes above A
        self.assertEqual(names(stack)[-2:], ["P", "Top"])

    def test_older_hooked_fx_become_children(self):
        stack = stack_of(L("BG"), L("A"), L("F1", 'FX', fx='INVERT', hooked=True),
                         L("F2", 'FX', fx='BLUR', hooked=True), L("F3", 'FX', fx='BLUR'))
        self.assertEqual([stack.layers[stack.index_of(u)].parent for u in ("f1", "f2", "f3")], ["a", "a", ""])
        self.assertFalse(any(l.hooked for l in stack.layers))
        self.assertEqual(names(stack), ["BG", "F1", "F2", "A", "F3"])

    def test_fx_layers_have_no_lock(self):
        layer = ls.Layer.from_dict({'uid': 'f', 'name': 'F', 'kind': 'FX', 'fx': 'INVERT', 'locked': True})
        self.assertFalse(layer.locked)
        self.assertFalse(ls.Layer.from_dict({'uid': 'p', 'name': 'P', 'hooked': True}).hooked)

    def test_category_of_every_fx(self):
        cats = {c for c, _l in layer_fx.CATEGORIES}
        for item in layer_fx.CATALOG:
            self.assertIn(item.category, cats)
        self.assertEqual(layer_fx.category('QUANTIZE'), 'PIXEL')
        self.assertEqual(layer_fx.category_label('EDGES'), "Edges")

    def test_hooked_fx_filters_only_its_base(self):
        bg = solid((1.0, 0.0, 0.0, 1.0), 1, 2)
        top = np.zeros_like(bg)
        top[0, 0] = (0.0, 0.0, 1.0, 1.0)
        hook = lc.Part('FX', ('INVERT', {}), 'MIX', 1.0, None)
        out = lc.composite_parts([lc.Part('PIXEL', bg, 'MIX', 1.0, None),
                                  lc.Part('HOOKED', (lc.Part('PIXEL', top, 'MIX', 1.0, None), [hook]),
                                          'MIX', 1.0, None)], bg.shape)
        np.testing.assert_allclose(out[0, 0], (1.0, 1.0, 0.0, 1.0))   # the layer: inverted
        np.testing.assert_allclose(out[0, 1], (1.0, 0.0, 0.0, 1.0))   # below it: untouched

    def test_hooked_outline_follows_the_layer_opacity(self):
        top = np.zeros((3, 3, 4), np.float32)
        top[1, 1] = (1.0, 1.0, 1.0, 1.0)
        hook = lc.Part('FX', ('OUTLINE', {'color': (1.0, 0.0, 0.0)}), 'MIX', 1.0, None)
        out = lc.composite_parts([lc.Part('HOOKED', (lc.Part('PIXEL', top, 'MIX', 0.5, None), [hook]),
                                          'MIX', 0.5, None)], top.shape)
        self.assertAlmostEqual(float(out[1, 2, 3]), 0.5, places=5)   # the outline at the layer's opacity


if __name__ == '__main__':
    unittest.main()
