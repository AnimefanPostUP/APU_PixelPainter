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
        self.type = 'UV_TEST'
        self.has_data = True
        self.alpha_mode = 'STRAIGHT'
        self.filepath_raw = ''
        self.source = 'GENERATED'

    @property
    def name_full(self):
        return self.name

    def update(self):
        pass

    def update_tag(self):
        pass

    def pack(self):
        self.packed_file = object()
        self.is_dirty = False
        self.source = 'FILE'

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
    bpy.path = SimpleNamespace(abspath=lambda p: p.replace('//', '/project/', 1))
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
        cls.backup = importlib.import_module(f'{_PACKAGE}.backup.service')
        cls.restore = importlib.import_module(f'{_PACKAGE}.backup.restore')
        cls.store_mod = importlib.import_module(f'{_PACKAGE}.backup.store')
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

    def test_slider_undo_step_before_undo(self):
        self.service.enable(self.tex)
        self.pushes.clear()
        self.service.set_property(self.tex, 0, 'opacity', 0.5, "Layer Opacity", later=True)
        self.assertEqual(self.pushes, [])                       # waits for the slider to settle
        self.assertTrue(self.service.flush_pending_undo())      # the Undo button records it first
        self.assertEqual(self.pushes, ["Layer Opacity"])
        self.assertFalse(self.service.flush_pending_undo())
        self.service.set_property(self.tex, 0, 'opacity', 0.25, "Layer Opacity", later=True)
        self.service._on_undo_redo_pre()                        # Ctrl+Z came first: dropped
        self.bpy.app.timers.run_all()
        self.assertEqual(self.pushes, ["Layer Opacity"])

    def test_pen_slider_step_on_release(self):
        self.service.enable(self.tex)
        self.pushes.clear()
        for v in (0.9, 0.7, 0.4):                                # a drag: many changes, no step
            self.service.set_property(self.tex, 0, 'opacity', v, "Layer Opacity", push=False)
        self.bpy.app.timers.run_all()
        self.assertEqual(self.pushes, [])
        self.assertEqual(self.service.peek(self.tex).layers[0].opacity, 0.4)
        self.assertTrue(self.service.flush_pending_undo())      # the pen lifts: one step
        self.assertEqual(self.pushes, ["Layer Opacity"])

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
        self.service._on_save_pre()                        # saving packs the layers
        self.tex.is_dirty = False
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        self.assertFalse(self.tex.is_dirty)
        self.tex.view()[0, 0] = (0.0, 0.0, 0.0, 0.0)      # stale composite: merged again
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)


    def test_why_a_texture_cannot_have_layers(self):
        missing = self.bpy.data.images.new("Missing", 4, 3)
        missing.size, missing.source, missing.filepath_raw = (0, 0), 'FILE', "//textures/gone.png"
        self.assertIsNone(self.service.enable(missing))
        self.assertEqual(self.service.STATUS['text'],
                         "'Missing': its file is missing (/project/textures/gone.png)")
        render = self.bpy.data.images.new("Render Result", 0, 0)
        render.type = 'RENDER_RESULT'
        self.service.add_layer(render)
        self.assertEqual(self.service.STATUS['text'],
                         "'Render Result' is a render result, not a texture: open a texture to paint on")
        self.assertFalse(self.service.has_layers(render))
        udim = self.bpy.data.images.new("Tiles", 4, 3)
        udim.size, udim.source = (0, 0), 'TILED'
        self.service.enable(udim)
        self.assertIn("UDIM", self.service.STATUS['text'])

    def test_image_choices(self):
        self.service.enable(self.tex)
        b = self.bpy.data.images.new("B", 4, 3)
        a = self.bpy.data.images.new("a", 4, 3)
        self.bpy.data.images.new("Small", 2, 3)                   # other size
        self.bpy.data.images.new(".hidden", 4, 3)                 # starts with '.'
        render = self.bpy.data.images.new("Render Result", 4, 3)
        render.type = 'RENDER_RESULT'
        small = self.bpy.data.images.get("Small")
        names = lambda opened: [i.name for i in self.service.image_choices(self.tex, opened)]
        self.assertEqual(names([]), ["a", "B", "Small"])          # same size first; no texture / layers / renders
        self.assertEqual(names([self.tex, b]), ["B", "a", "Small"])   # the open one first
        self.assertEqual(names([small, b]), ["B", "a", "Small"])  # an open other size stays after the same size

    def test_add_existing_image_as_layer(self):
        self.service.enable(self.tex)
        stamp = self.bpy.data.images.new("Stamp", 2, 3)          # other size: scaled (nearest)
        stamp.view()[:] = (0.0, 1.0, 0.0, 1.0)
        stamp.view()[0, 0] = (1.0, 0.0, 0.0, 1.0)
        self.assertEqual(self.service.image_choices(self.tex, []), [stamp])
        self.service.add_layer_from_image(self.tex, stamp)
        stack = self.service.peek(self.tex)
        self.assertEqual(len(stack), 2)
        self.assertEqual(stack.active_layer.name, "Stamp")
        layer = self.target_paint_image()
        self.assertIsNot(layer, stamp)
        self.assertEqual(layer.size, self.tex.size)
        np.testing.assert_allclose(layer.view()[0, :2], [(1, 0, 0, 1), (1, 0, 0, 1)])
        np.testing.assert_allclose(self.tex.view()[2, 3], (0, 1, 0, 1))
        np.testing.assert_allclose(stamp.view()[0, 1], (0, 1, 0, 1))   # the source is untouched
        self.assertNotIn(layer, self.service.image_choices(self.tex, []))
        self.assertIn("scaled", self.service.STATUS['text'])

    def test_add_image_enables_layers(self):
        other = self.bpy.data.images.new("Other", 4, 3)
        self.service.add_layer_from_image(self.tex, other)
        self.assertEqual([l.name for l in self.service.peek(self.tex).layers], ["Background", "Other"])

    def test_pack_layers_for_the_save_button(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.add_mask(self.tex)
        self.assertFalse(self.service.bundle_unsaved(self.tex))       # new layers are packed at once
        for img in self.bpy.data.images:                               # ... then painted
            img.is_dirty = True
        self.assertTrue(self.service.bundle_unsaved(self.tex))
        result = self.service.pack_layers(self.tex)
        self.assertEqual(result, {'layers': [2, 2], 'masks': [1, 1], 'errors': []})
        self.assertFalse(self.service.bundle_unsaved(self.tex))
        self.service.set_edit_mask(self.tex, False)
        self.paint(self.target_paint_image(), 0, 0, (1, 1, 1, 1))     # one layer changes again
        self.assertTrue(self.service.bundle_unsaved(self.tex))
        self.assertEqual(self.service.pack_layers(self.tex), {'layers': [1, 2], 'masks': [0, 1], 'errors': []})

    # ---- the texture backup: layer bundles -------------------------------------------

    def _bundle_setup(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.add_mask(self.tex)
        self.service.select_layer(self.tex, 1, edit_mask=False)
        self.service.add_layer(self.tex)
        self.service.delete_layer(self.tex)            # an orphan (kept for undo)
        plain = self.bpy.data.images.new("Plain", 2, 2)
        dirty = self.bpy.data.images.new("Dirty", 2, 2)
        for img in self.bpy.data.images:
            img.is_dirty = False
        dirty.is_dirty = True
        self.paint(self.service.find_image(self.service.peek(self.tex).layers[1].uid), 0, 0, (1, 0, 0, 1))
        return plain, dirty

    def test_backup_keeps_the_whole_bundle(self):
        self._bundle_setup()
        stack = self.service.peek(self.tex)
        collected = self.backup.BackupService._collect(self.bpy.data.images, False)
        names = sorted(img.name for img, _meta in collected)
        members = sorted(self.service.find_image(u).name for u in stack.image_uids())
        self.assertEqual(names, sorted(["Dirty", "Tex", *members]))   # no orphan, no saved image
        metas = {img.name: meta for img, meta in collected}
        self.assertEqual(metas["Tex"]['role'], 'composite')
        self.assertEqual(metas["Tex"]['stack'], self.tex[self.service.STACK_KEY])
        self.assertIsNone(metas["Dirty"])
        self.assertEqual({metas[n]['bundle_uid'] for n in members}, {stack.uid})

    def test_active_sync_sends_the_bundle_of_the_shown_texture(self):
        self._bundle_setup()
        collected = self.backup.BackupService._collect([self.tex], False)
        self.assertEqual(len(collected), 1 + len(self.service.peek(self.tex).image_uids()))
        for img in self.bpy.data.images:
            img.is_dirty = False
        self.assertEqual(self.backup.BackupService._collect([self.tex], False), [])   # all saved

    def _write_save(self):
        import tempfile
        import zlib
        root = tempfile.mkdtemp(prefix="pp_bundle_test_")
        self.addCleanup(__import__('shutil').rmtree, root, True)
        images = []
        for img, meta in self.backup.BackupService._collect(self.bpy.data.images, False):
            arr = self.pixel_io.read(img)
            header = self.backup.image_meta(img, arr.nbytes, zlib.crc32(arr.tobytes()), "")
            header.update(meta or {})
            images.append((header, self.store_mod.compress(arr.tobytes())))
        self.backup.SERVICE._root = root
        return self.store_mod.Store(root).write_save(images, 'crash')

    def test_restore_bundle_in_place(self):
        self._bundle_setup()
        save = self._write_save()
        layer = self.service.find_image(self.service.peek(self.tex).layers[1].uid)
        saved_tex = self.tex.view().copy()
        self.paint(layer, 0, 0, (0, 0, 1, 1))                    # changed after the backup
        self.service.delete_layer(self.tex, 1)
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        self.assertEqual(restored, [self.tex])
        stack = self.service.peek(self.tex)
        self.assertEqual(len(stack), 2)
        self.assertTrue(stack.layers[1].has_mask)
        self.assertIs(self.service.find_image(stack.layers[1].uid), layer)   # the same image again
        np.testing.assert_allclose(layer.view()[0, 0], (1, 0, 0, 1))
        np.testing.assert_allclose(self.tex.view(), saved_tex, atol=1e-6)

    def test_restored_images_are_safe(self):
        self._bundle_setup()
        save = self._write_save()
        restored, errors = self.restore.restore(save['id'], "Tex", as_copy=True)
        self.assertEqual(errors, [])
        copy = restored[0]
        members = [self.service.find_image(u) for u in self.service.peek(copy).image_uids()]
        for img in [copy, *members]:
            self.assertTrue(img.use_fake_user, img.name)        # never dropped as unused on save
            self.assertIsNotNone(img.packed_file, img.name)     # its pixels go into the .blend
            self.assertIsNotNone(img.get(self.history.STAMP_KEY), img.name)   # redo can rebuild it
        expected = members[0].view().copy()
        self._recreate_by_redo(members[0])
        np.testing.assert_allclose(members[0].view(), expected)

    def test_plain_backup_into_a_layered_texture_is_a_copy(self):
        import tempfile
        import zlib
        root = tempfile.mkdtemp(prefix="pp_plain_test_")
        self.addCleanup(__import__('shutil').rmtree, root, True)
        arr = self.pixel_io.read(self.tex)                      # a backup from before the layers
        header = self.backup.image_meta(self.tex, arr.nbytes, zlib.crc32(arr.tobytes()), "")
        save = self.store_mod.Store(root).write_save([(header, self.store_mod.compress(arr.tobytes()))], 'crash')
        self.backup.SERVICE._root = root
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        self.assertIsNot(restored[0], self.tex)                 # not into the layered texture
        np.testing.assert_allclose(restored[0].view(), self.original)
        np.testing.assert_allclose(self.tex.view()[0, 0], (1, 0, 0, 1))

    def test_restore_never_leaves_two_images_with_one_uid(self):
        self._bundle_setup()
        save = self._write_save()
        stack = self.service.peek(self.tex)
        ink = self.service.find_image(stack.layers[1].uid)
        ink.size = (2, 2)                                       # resized since the backup
        ink._px = np.zeros(16, dtype=np.float32)
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        uid = stack.layers[1].uid
        carriers = [img for img in self.bpy.data.images if img.get(self.service.UID_KEY) == uid]
        self.assertEqual(len(carriers), 1)
        self.assertIsNot(carriers[0], ink)
        self.assertEqual(carriers[0].size, self.tex.size)

    def test_restore_bundle_as_copy(self):
        self._bundle_setup()
        save = self._write_save()
        original = self.service.peek(self.tex)
        restored, errors = self.restore.restore(save['id'], "Tex", as_copy=True)
        self.assertEqual(errors, [])
        copy = restored[0]
        self.assertIsNot(copy, self.tex)
        self.assertTrue(copy.name.startswith("Tex (backup"))
        stack = self.service.peek(copy)
        self.assertEqual([l.name for l in stack.layers], [l.name for l in original.layers])
        self.assertNotEqual(stack.uid, original.uid)
        self.assertFalse(set(stack.image_uids()) & set(original.image_uids()))
        for uid in stack.image_uids():
            img = self.service.find_image(uid)
            self.assertTrue(img.name.startswith(copy.name + "."))
            self.assertIs(self.service.composite_of(img), copy)
        np.testing.assert_allclose(copy.view(), self.tex.view(), atol=1e-6)
        self.assertEqual(len(self.service.peek(self.tex)), len(original))   # the original untouched


    # ---- data safety ---------------------------------------------------------------------

    def _recreate_by_redo(self, img):
        """What Blender does when an undo removed ``img`` and a redo brings it back: the ID
        is rebuilt from its creation settings (blank pixels), same session uid / ID props."""
        stamp = img.get(self.history.STAMP_KEY)
        self.bpy.data.images._items.remove(img)
        self.history._on_undo_redo_post()                   # the undo: the image is gone
        fill = np.asarray(img.generated_color, dtype=np.float32)
        img._px[:] = np.tile(fill, img._px.size // 4)
        self.bpy.data.images._items.append(img)
        img[self.history.STAMP_KEY] = stamp
        self.history._on_undo_redo_post()                   # the redo: it is back

    def _undo_like_blender(self, img):
        """One Ctrl+Z over ``img``'s last stroke the way Blender does it: the image's ID is
        re-read with the previous stamp; an unpacked *generated* image comes back from its
        creation settings (blank), a packed one keeps its pixels. Then the handlers run."""
        step = self.history.steps[img.get(self.history.STAMP_KEY)]
        img[self.history.STAMP_KEY] = step.prev
        if img.source == 'GENERATED' and img.packed_file is None:
            fill = np.asarray(img.generated_color, dtype=np.float32)
            img._px[:] = np.tile(fill, img._px.size // 4)
        self.history._on_undo_redo_post()
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()

    def test_undo_on_a_new_layer_takes_back_one_stroke(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.assertIsNotNone(layer.packed_file)                 # packed when created
        for x in range(3):
            self.paint(layer, 1, x, (1.0, 0.0, 1.0, 1.0))
        self._undo_like_blender(layer)
        np.testing.assert_allclose(layer.view()[1, :2], [(1, 0, 1, 1)] * 2)    # strokes 1, 2 kept
        np.testing.assert_allclose(layer.view()[1, 2], (0, 0, 0, 0))            # stroke 3 undone
        np.testing.assert_allclose(self.tex.view()[1, :2], [(1, 0, 1, 1)] * 2)
        np.testing.assert_allclose(self.tex.view()[1, 2], self.original[1, 2], atol=1e-6)

    def test_undo_redo_when_blender_resets_the_image(self):
        """What real Blender does to an image created in this session: every undo / redo that
        re-reads it hands it back with its creation-time pixels (seen in Blender 4.2)."""
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        stamps = [None]
        for x in range(3):
            self.paint(layer, 1, x, (1.0, 0.0, 1.0, 1.0))
            stamps.append(layer.get(self.history.STAMP_KEY))

        def reread(stamp):
            layer[self.history.STAMP_KEY] = stamp
            layer._px[:] = 0.0                                   # reset to the blank creation state
            self.history._on_undo_redo_post()
            self.service._on_undo_redo_post()
            self.bpy.app.timers.run_all()

        def present():
            return [bool(np.allclose(layer.view()[1, x], (1, 0, 1, 1))) for x in range(3)]
        for n in (2, 1, 0):                                      # undo x3
            reread(stamps[n])
            self.assertEqual(present(), [x < n for x in range(3)], f"undo to {n}")
        for n in (1, 2, 3):                                      # redo x3
            reread(stamps[n])
            self.assertEqual(present(), [x < n for x in range(3)], f"redo to {n}")
        np.testing.assert_allclose(self.tex.view()[1, :3], [(1, 0, 1, 1)] * 3)

    def test_redo_of_enable_keeps_the_background(self):
        self.service.enable(self.tex)
        base = self.target_paint_image()
        self._recreate_by_redo(base)
        np.testing.assert_allclose(base.view(), self.original)       # its pixels came back
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view(), self.original, atol=1e-6)

    def test_redo_replays_strokes_after_the_creation(self):
        self.service.enable(self.tex)
        self.service.duplicate_layer(self.tex)
        copy = self.target_paint_image()
        self.paint(copy, 1, 1, (1, 0, 1, 1))
        expected = copy.view().copy()
        self._recreate_by_redo(copy)
        np.testing.assert_allclose(copy.view(), expected)

    def test_new_layer_step_costs_no_memory_for_its_blank_pixels(self):
        self.service.enable(self.tex)
        base = self.target_paint_image()
        step = self.history.steps[base.get(self.history.STAMP_KEY)]
        self.assertEqual(step.before.strides[:2], (0, 0))     # one pixel broadcast over the box

    def test_missing_layer_never_overwrites_the_texture(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        saved = self.tex.view().copy()
        lost = self.service.find_image(self.service.peek(self.tex).layers[0].uid)   # the Background
        self.bpy.data.images._items.remove(lost)
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view(), saved)                # kept, not half-merged
        self.assertIn("Background", self.service.STATUS['text'])
        self.service.merge_visible(self.tex, discard_hidden=True)         # refuses: would lose it
        self.assertEqual(len(self.service.peek(self.tex)), 2)
        self.service.apply_layers(self.tex)                                # refuses too
        self.assertTrue(self.service.has_layers(self.tex))
        np.testing.assert_allclose(self.tex.view(), saved)

    def test_refresh_merges_without_the_missing_layer(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        lost = self.service.find_image(self.service.peek(self.tex).layers[0].uid)
        self.bpy.data.images._items.remove(lost)
        self.service.run(self.tex, 'REFRESH')
        stack = self.service.peek(self.tex)
        self.assertFalse(stack.layers[0].visible)                         # hidden, not deleted
        np.testing.assert_allclose(self.tex.view()[0, 0], (1, 0, 0, 1))
        np.testing.assert_allclose(self.tex.view()[1, 1], (0, 0, 0, 0))

    def test_unsaved_layer_images_after_load_keep_the_texture(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        saved = self.tex.view().copy()
        for img in self.bpy.data.images:                    # a file saved without the packing
            img.packed_file, img.source = None, 'GENERATED'
            if img is not self.tex:
                img._px[:] = 0.0                            # Blender regenerates them blank
        self.tex.source = 'FILE'
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(self.tex.view(), saved)               # the texture is kept
        self.assertIn("were not saved in this file", self.service.STATUS['text'])

    def test_failed_pack_is_reported(self):
        self.service.enable(self.tex)
        base = self.target_paint_image()
        self.paint(base, 0, 0, (1, 1, 1, 1))                           # changed since its pack

        def broken():
            raise RuntimeError("disk full")
        base.pack = broken
        self.service._on_save_pre()
        self.assertIn("NOT", self.service.STATUS['text'])


if __name__ == '__main__':
    unittest.main()
