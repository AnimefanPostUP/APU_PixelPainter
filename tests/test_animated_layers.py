"""Unit tests for animated layers in the pure parts: the layer stack model
(model/layer_stack.py: frames, the frame shown, JSON) and the backup bundles
(backup/bundle.py: frame members, their order, copies with new uids).

    python -m unittest discover -s tests -v
"""

import importlib
import json
import os
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

ls = importlib.import_module(f'{_PACKAGE}.model.layer_stack')
bundle = importlib.import_module(f'{_PACKAGE}.backup.bundle')


def stack_with_animation():
    still = ls.Layer(uid="bg", name="Background")
    anim = ls.Layer(uid="a0", name="Flame", tiles=2, frames=["a1", "a2", "a3"], mask="am")
    return ls.LayerStack(layers=[still, anim], uid="tex", frame=1, fps=12)


class LayerModelTest(unittest.TestCase):
    def test_frames(self):
        stack = stack_with_animation()
        still, anim = stack.layers
        self.assertFalse(still.animated)
        self.assertEqual(still.frame_uids(), ["bg"])
        self.assertTrue(anim.animated)
        self.assertEqual(anim.frame_count, 4)
        self.assertEqual(anim.frame_uid(5), "a1")
        self.assertEqual(anim.frame_index_of("a3"), 3)
        self.assertIsNone(anim.frame_index_of("am"))
        self.assertEqual(anim.anim_label(), "2x2")
        self.assertEqual(stack.image_uids(), ["bg", "a0", "a1", "a2", "a3", "am"])
        self.assertEqual(stack.frame_count(), 4)
        self.assertEqual(stack.shown_uid(anim), "a1")
        self.assertEqual(stack.shown_uid(still), "bg")    # a still layer always shows its image

    def test_set_frame_wraps(self):
        stack = stack_with_animation()
        self.assertTrue(stack.set_frame(6))
        self.assertEqual(stack.frame, 2)
        self.assertFalse(stack.set_frame(2))
        self.assertTrue(stack.set_frame(-1))
        self.assertEqual(stack.frame, 3)

    def test_json_round_trip(self):
        stack = stack_with_animation()
        back = ls.LayerStack.from_json(stack.to_json())
        self.assertEqual(back.layers[1].frames, ["a1", "a2", "a3"])
        self.assertEqual(back.layers[1].tiles, 2)
        self.assertEqual((back.frame, back.fps), (1, 12))

    def test_bad_values(self):
        layer = ls.Layer.from_dict({'uid': "x", 'tiles': 99, 'frames': ["y"]})
        self.assertFalse(layer.animated)                     # no 99 x 99
        layer = ls.Layer.from_dict({'uid': "x", 'tiles': 3, 'frames': []})
        self.assertFalse(layer.animated)                     # no frames: still
        self.assertEqual(ls.LayerStack.from_json(json.dumps({'layers': [{'uid': 'a'}], 'fps': 999})).fps, ls.MAX_FPS)


class BundleTest(unittest.TestCase):
    def row(self):
        stack = stack_with_animation()
        comp = {'name': "Tex", 'bundle_uid': "tex", 'role': 'composite', 'stack': stack.to_json(),
                'width': 4, 'height': 4}

        def member(uid, role, **extra):
            return dict({'name': f"Tex.{uid}", 'bundle_uid': "tex", 'role': role, 'uid': uid, 'layer': "x"}, **extra)
        entries = [comp, member("am", 'mask'), member("a3", 'frame', frame=3), member("bg", 'layer'),
                   member("a1", 'frame', frame=1), member("a0", 'layer'), member("a2", 'frame', frame=2)]
        return bundle.group(entries)[0]

    def test_members_in_stack_order(self):
        row = self.row()
        self.assertEqual([e['uid'] for e in row['members']], ["bg", "a0", "a1", "a2", "a3", "am"])
        self.assertEqual(bundle.layer_count(row), 2)
        self.assertEqual(bundle.animated_count(row), 1)
        self.assertIn("(1 animated)", bundle.describe(row))

    def test_remap_frames_for_a_copy(self):
        stack = stack_with_animation()
        mapping = {u: u + "_new" for u in stack.image_uids()}
        data = json.loads(bundle.remap_stack(stack.to_json(), mapping, "copy"))
        self.assertEqual(data['uid'], "copy")
        self.assertEqual(data['layers'][1]['frames'], ["a1_new", "a2_new", "a3_new"])
        self.assertEqual(data['layers'][1]['mask'], "am_new")


if __name__ == '__main__':
    unittest.main()
