"""Integration test of the texture layer service (layers/service.py) against a small fake
``bpy`` (images with pixels and ID properties, timers, handlers): enabling layers, painting
a layer through ``utils/pixel_io`` (the box merge), lock / hidden, masks, merging, order,
apply.

    python -m unittest discover -s tests -v
"""

import importlib
import itertools
import os
import sys
import types
import unittest
from types import SimpleNamespace

import numpy as np

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))

# ---- a fake bpy -------------------------------------------------------------------------

_uids = itertools.count(1)


class _Pixels:
    def __init__(self, img):
        self.img = img

    def __len__(self):
        return self.img._px.size

    def foreach_get(self, arr):
        arr[:] = self.img._px

    def foreach_set(self, arr):
        self.img._px[:] = np.asarray(arr, dtype=np.float32).reshape(-1)
        self.img.is_dirty = True


class FakeImage(dict):
    """ID properties are the dict items."""

    __hash__ = object.__hash__

    def __init__(self, name, w, h, float_buffer=False):
        super().__init__()
        self.name = name
        self.size = (w, h)
        self._px = np.zeros(w * h * 4, dtype=np.float32)
        self.session_uid = next(_uids)
        self.is_float = float_buffer
        self.use_fake_user = False
        self.library = None
        self.colorspace_settings = SimpleNamespace(name='sRGB')
        self.generated_color = (0.0, 0.0, 0.0, 1.0)
        self.pixels = _Pixels(self)
        self.packed_file = None
        self.is_dirty = False
        self.file_format = 'PNG'

    def update(self):
        pass

    def update_tag(self):
        pass

    def pack(self):
        self.packed_file = object()
        self.is_dirty = False

    def view(self):
        w, h = self.size
        return self._px.reshape(h, w, 4)


class FakeImages:
    def __init__(self):
        self._items = []

    def new(self, name, w, h, alpha=True, float_buffer=False, **_kw):
        base, n = name, 1
        while self.get(name) is not None:
            name = f"{base}.{n:03d}"
            n += 1
        img = FakeImage(name, w, h, float_buffer)
        self._items.append(img)
        return img

    def get(self, name):
        return next((i for i in self._items if i.name == name), None)

    def __iter__(self):
        return iter(list(self._items))

    def __len__(self):
        return len(self._items)


class FakeTimers:
    def __init__(self):
        self.fns = []

    def register(self, fn, first_interval=0.0):
        if fn not in self.fns:
            self.fns.append(fn)

    def is_registered(self, fn):
        return fn in self.fns

    def run_all(self):
        """Run every registered timer once (re-scheduling ignored)."""
        while self.fns:
            self.fns.pop(0)()


def _install_fake_bpy():
    bpy = types.ModuleType('bpy')
    sys.modules['bpy'] = bpy
    handlers = types.ModuleType('bpy.app.handlers')
    handlers.persistent = lambda fn: fn
    for name in ('undo_pre', 'redo_pre', 'undo_post', 'redo_post', 'load_pre', 'load_post', 'save_pre'):
        setattr(handlers, name, [])
    app = types.ModuleType('bpy.app')
    app.handlers = handlers
    app.timers = FakeTimers()
    bpy.app = app
    sys.modules['bpy.app'] = app
    sys.modules['bpy.app.handlers'] = handlers
    bpy.data = SimpleNamespace(images=FakeImages())
    pushes = []

    class _Override:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    bpy.context = SimpleNamespace(temp_override=lambda **kw: _Override(),
                                  preferences=SimpleNamespace(edit=SimpleNamespace(undo_steps=32)),
                                  window_manager=SimpleNamespace(windows=[]))
    bpy.ops = SimpleNamespace(ed=SimpleNamespace(undo_push=lambda message="": pushes.append(message)))
    return bpy, pushes


class LayerServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Load the add-on's modules fresh against the fake bpy (other tests may have loaded
        # them with a bare stub); put everything back afterwards.
        cls._saved = {k: v for k, v in sys.modules.items()
                      if k in ('bpy', 'bpy.app', 'bpy.app.handlers') or k == _PACKAGE or k.startswith(_PACKAGE + '.')}
        for name in cls._saved:
            del sys.modules[name]
        cls.bpy, cls.pushes = _install_fake_bpy()
        cls.service = importlib.import_module(f'{_PACKAGE}.layers.service')
        cls.pixel_io = cls.service.pixel_io
        cls.history = importlib.import_module(f'{_PACKAGE}.core.history')
        cls.service.register()

    @classmethod
    def tearDownClass(cls):
        cls.service.unregister()
        for name in [k for k in sys.modules if k in ('bpy', 'bpy.app', 'bpy.app.handlers')
                     or k == _PACKAGE or k.startswith(_PACKAGE + '.')]:
            del sys.modules[name]
        sys.modules.update(cls._saved)

    def setUp(self):
        self.bpy.data.images = FakeImages()
        self.service._index.clear()
        self.service._index_count[0] = -1
        self.service._peek.clear()
        self.service._selection.clear()
        self.service.invalidate()
        self.history.clear()
        self.pushes.clear()
        self.tex = self.bpy.data.images.new("Tex", 4, 3)
        self.tex.view()[:] = (0.2, 0.4, 0.6, 1.0)
        self.original = self.tex.view().copy()

    # ---- helpers -------------------------------------------------------------------

    def paint(self, img, y, x, rgba):
        """A stroke step through pixel_io (as the tools paint)."""
        self.history.begin(img)
        arr = self.pixel_io.buffer(img).reshape(img.size[1], img.size[0], 4)
        arr[y, x] = rgba
        self.pixel_io.write(img, arr.reshape(-1))
        self.history.commit(img, push=False)

    def target_paint_image(self):
        return self.service.paint_target(self.tex)

    # ---- tests ---------------------------------------------------------------------

    def test_enable_keeps_the_texture(self):
        stack = self.service.enable(self.tex)
        self.assertEqual(len(stack), 1)
        base = self.target_paint_image()
        self.assertIsNot(base, self.tex)
        np.testing.assert_allclose(base.view(), self.original)
        np.testing.assert_allclose(self.tex.view(), self.original, atol=1e-6)
        self.assertTrue(base.use_fake_user)
        self.assertIn("Enable Layers", self.pushes)

    def test_painting_a_layer_merges_into_the_texture(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.assertEqual(self.service.peek(self.tex).active, 1)
        self.paint(layer, 1, 2, (1.0, 0.0, 0.0, 1.0))
        np.testing.assert_allclose(self.tex.view()[1, 2], (1.0, 0.0, 0.0, 1.0), atol=1e-6)
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)   # untouched
        # half transparent paint mixes with the background
        self.paint(layer, 0, 0, (1.0, 1.0, 1.0, 0.5))
        np.testing.assert_allclose(self.tex.view()[0, 0, :3], (0.6, 0.7, 0.8), atol=1e-5)

    def test_opacity_hide_and_order(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1.0, 1.0, 1.0, 1.0))
        self.service.set_property(self.tex, 1, 'opacity', 0.5)
        np.testing.assert_allclose(self.tex.view()[0, 0, :3], (0.6, 0.7, 0.8), atol=1e-5)
        self.service.toggle_property(self.tex, 1, 'visible')
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)
        self.service.toggle_property(self.tex, 1, 'visible')
        self.service.set_property(self.tex, 1, 'opacity', 1.0)
        self.service.move_layer(self.tex, 1, 0)           # the white layer under the opaque background
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)
        self.assertEqual(self.service.peek(self.tex).active_layer.name, "Layer 1")

    def test_locked_and_hidden_layers_cannot_be_painted(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.assertIsNone(self.service.block_reason(layer))
        self.service.toggle_property(self.tex, 1, 'locked')
        self.assertIn("locked", self.service.block_reason(layer))
        self.service.toggle_property(self.tex, 1, 'locked')
        self.service.toggle_property(self.tex, 1, 'visible')
        self.assertIn("hidden", self.service.block_reason(layer))
        self.assertIsNotNone(self.service.block_reason(self.tex))   # the composite itself
        plain = self.bpy.data.images.new("Plain", 2, 2)
        self.assertIsNone(self.service.block_reason(plain))
        self.assertIs(self.service.paint_target(plain), plain)

    def test_mask_hides_and_applies(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.paint(layer, 0, 0, (1.0, 1.0, 1.0, 1.0))
        self.service.add_mask(self.tex)
        mask = self.target_paint_image()
        self.assertIsNot(mask, layer)                      # Edit Mask is on: the mask is painted
        np.testing.assert_allclose(self.tex.view()[0, 0], (1.0, 1.0, 1.0, 1.0), atol=1e-6)
        self.paint(mask, 0, 0, (0.0, 0.0, 0.0, 1.0))       # black hides
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)
        self.service.apply_mask(self.tex)
        stack = self.service.peek(self.tex)
        self.assertFalse(stack.active_layer.has_mask)
        self.assertFalse(mask.use_fake_user)
        self.assertEqual(float(layer.view()[0, 0, 3]), 0.0)
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)

    def test_merge_down(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        top = self.target_paint_image()
        self.paint(top, 2, 3, (0.0, 1.0, 0.0, 1.0))
        self.service.set_property(self.tex, 1, 'opacity', 0.5)
        before = self.tex.view().copy()
        self.service.merge_down(self.tex)
        stack = self.service.peek(self.tex)
        self.assertEqual(len(stack), 1)
        self.assertFalse(top.use_fake_user)                  # orphaned, still there for undo
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)
        np.testing.assert_allclose(self.target_paint_image().view(), before, atol=1e-5)

    def test_flatten_and_apply(self):
        self.service.enable(self.tex)
        for _ in range(3):
            self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 1, 1, (0.0, 0.0, 0.0, 1.0))
        self.service.toggle_property(self.tex, 2, 'visible')
        before = self.tex.view().copy()
        self.service.merge_visible(self.tex)
        self.assertEqual(len(self.service.peek(self.tex)), 2)   # the hidden one stays
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)
        self.service.merge_visible(self.tex, discard_hidden=True)
        self.assertEqual(len(self.service.peek(self.tex)), 1)
        self.service.apply_layers(self.tex)
        self.assertFalse(self.service.has_layers(self.tex))
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)
        self.assertIs(self.service.paint_target(self.tex), self.tex)
        self.assertTrue(all(not img.use_fake_user for img in self.bpy.data.images if img is not self.tex))

    def test_delete_and_undo_finds_the_image_again(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.paint(layer, 0, 1, (1.0, 0.0, 1.0, 1.0))
        saved = self.tex[self.service.STACK_KEY]
        self.service.delete_layer(self.tex)
        np.testing.assert_allclose(self.tex.view()[0, 1], self.original[0, 1], atol=1e-6)
        self.tex[self.service.STACK_KEY] = saved            # what Blender's undo restores
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view()[0, 1], (1.0, 0.0, 1.0, 1.0), atol=1e-6)

    def test_selection_survives_undo(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.add_layer(self.tex)
        saved = self.tex[self.service.STACK_KEY]            # active: the top layer
        self.service.select_layer(self.tex, 0)
        self.tex[self.service.STACK_KEY] = saved
        self.service._on_undo_redo_post()
        self.assertEqual(self.service.peek(self.tex).active, 0)

    def test_save_packs_layer_images(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.add_mask(self.tex)
        self.service._on_save_pre()
        stack = self.service.peek(self.tex)
        for uid in stack.image_uids():
            self.assertIsNotNone(self.service.find_image(uid).packed_file)

    def test_renamed_image_is_found_by_uid(self):
        self.service.enable(self.tex)
        layer = self.target_paint_image()
        layer.name = "Something else"
        self.assertIs(self.target_paint_image(), layer)
        self.service.rename_layer(self.tex, 0, "Paper")
        self.assertEqual(layer.name, "Tex.Paper")
        self.assertEqual(self.service.peek(self.tex).layers[0].name, "Paper")

    def test_load_does_not_dirty_an_up_to_date_texture(self):
        self.service.enable(self.tex)
        self.tex.is_dirty = False
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        self.assertFalse(self.tex.is_dirty)
        self.tex.view()[0, 0] = (0.0, 0.0, 0.0, 0.0)      # stale composite: merged again
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)


if __name__ == '__main__':
    unittest.main()
