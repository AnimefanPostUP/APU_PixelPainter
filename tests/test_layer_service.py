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


class FakeFrameRef(SimpleNamespace):
    def __init__(self):
        super().__init__(uid="", image=None)


class FakeFrameRefs(list):
    def add(self):
        ref = FakeFrameRef()
        self.append(ref)
        return ref

    def remove(self, index):
        del self[index]


class FakeRef(SimpleNamespace):
    """A layer of the property group (``layers/properties.py``)."""

    def __init__(self):
        super().__init__(uid="", name="", image=None, opacity=1.0, blend='MIX', visible=True, locked=False,
                         mask_uid="", mask=None, mask_enabled=True, tiles=0, frames=FakeFrameRefs(),
                         kind='PIXEL', parent="", fx="", fx_params="", expanded=True, passthrough=False,
                         hooked=False, mask_model="")


class FakeRefs(list):
    def add(self):
        ref = FakeRef()
        self.append(ref)
        return ref

    def remove(self, index):
        del self[index]


class FakeStackGroup(SimpleNamespace):
    """``Image.pixel_painter_stack``."""

    def __init__(self):
        super().__init__(version=0, uid="", active=0, edit_mask=False, revision=0, layers=FakeRefs(),
                         frame=0, fps=8)


class FakeImage(dict):
    """ID properties are the dict items."""

    __hash__ = object.__hash__

    def __eq__(self, other):       # an ID: equal to itself only (not by its ID properties)
        return self is other

    def __ne__(self, other):
        return self is not other

    def __init__(self, name, w, h, float_buffer=False):
        super().__init__()
        self.pixel_painter_stack = FakeStackGroup()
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

    def unregister(self, fn):
        if fn in self.fns:
            self.fns.remove(fn)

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
    for name in ('undo_pre', 'redo_pre', 'undo_post', 'redo_post', 'load_pre', 'load_post', 'save_pre',
                 'depsgraph_update_post'):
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
        cls.pixel_io = importlib.import_module(f'{_PACKAGE}.utils.pixel_io')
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
        self.service._frames.clear()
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

    @staticmethod
    def snapshot(img):
        """The stored stack as Blender's undo keeps it."""
        g = img.pixel_painter_stack
        return ({k: v for k, v in vars(g).items() if k != 'layers'}, [dict(vars(r)) for r in g.layers])

    @staticmethod
    def put_back(img, snap):
        """What Blender's undo restores."""
        fields, refs = snap
        g = img.pixel_painter_stack
        for k, v in fields.items():
            setattr(g, k, v)
        del g.layers[:]
        for r in refs:
            g.layers.add().__dict__.update(r)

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

    def test_model_mask(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.paint(layer, 0, 0, (1.0, 1.0, 1.0, 1.0))
        self.paint(layer, 0, 1, (1.0, 1.0, 1.0, 1.0))
        shown = np.zeros((3, 4), dtype=bool)
        shown[0, 0] = True                                  # the faces cover pixel (0, 0) only
        geo = importlib.import_module(f'{_PACKAGE}.tools.mask.geometry')
        model = {'faces': {"Cube": [0]}}
        self.assertTrue(self.service.add_model_mask(self.tex, None, model, geo.mask_rgba(shown.reshape(-1))))
        stack = self.service.peek(self.tex)
        self.assertTrue(stack.active_layer.has_model_mask)
        self.assertTrue(stack.editing_mask())
        self.assertEqual(stack.active_layer.mask_model['faces'], {"Cube": [0]})
        self.assertIn("Add Model Mask", self.pushes)
        np.testing.assert_allclose(self.tex.view()[0, 0], (1.0, 1.0, 1.0, 1.0), atol=1e-6)
        np.testing.assert_allclose(self.tex.view()[0, 1], self.original[0, 1], atol=1e-6)    # hidden
        mask = self.service.find_image(stack.active_layer.mask)
        self.assertIn("Model Mask", self.service.block_reason(mask))     # not painted by hand
        self.assertFalse(self.service.add_model_mask(self.tex))           # one mask per layer

        # new faces: a new image content and the faces stored (one undo step)
        shown[0, 1] = True
        self.pushes.clear()
        self.service.set_model_mask(self.tex, 1, {'faces': {"Cube": [0, 1]}}, "Edit Model Mask",
                                    pixels=geo.mask_rgba(shown.reshape(-1)))
        self.assertEqual(self.pushes, ["Edit Model Mask"])
        np.testing.assert_allclose(self.tex.view()[0, 1], (1.0, 1.0, 1.0, 1.0), atol=1e-6)
        self.assertEqual(self.service.peek(self.tex).active_layer.mask_model['faces'], {"Cube": [0, 1]})

        # invert: the pixels and the flag (later edits are drawn inverted)
        self.service.invert_mask(self.tex)
        self.assertTrue(self.service.peek(self.tex).active_layer.mask_model['invert'])
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)

        # a duplicate keeps a model mask of its own
        self.service.duplicate_layer(self.tex)
        stack = self.service.peek(self.tex)
        copy = stack.layers[stack.active]
        self.assertTrue(copy.has_model_mask)
        self.assertNotEqual(copy.mask, stack.layers[1].mask)
        self.service.delete_layer(self.tex)

        # bake: an ordinary mask from now on, painted by hand
        self.service.bake_model_mask(self.tex, 1)
        stack = self.service.peek(self.tex)
        self.assertTrue(stack.layers[1].has_mask)
        self.assertFalse(stack.layers[1].has_model_mask)
        self.assertIsNone(self.service.block_reason(mask))
        self.assertIs(self.service.find_image(stack.layers[1].mask), mask)

    def test_delete_mask_drops_the_model(self):
        self.service.enable(self.tex)
        self.service.add_model_mask(self.tex, 0, {'faces': {"Cube": [1]}}, np.ones(12 * 4, dtype=np.float32))
        self.service.delete_mask(self.tex, 0)
        layer = self.service.peek(self.tex).layers[0]
        self.assertFalse(layer.has_mask)
        self.assertEqual(layer.mask_model, {})
        self.assertEqual(self.tex.pixel_painter_stack.layers[0].mask_model, "")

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
        saved = self.snapshot(self.tex)
        self.service.delete_layer(self.tex)
        np.testing.assert_allclose(self.tex.view()[0, 1], self.original[0, 1], atol=1e-6)
        self.put_back(self.tex, saved)                      # what Blender's undo restores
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
        saved = self.snapshot(self.tex)                     # active: the top layer
        self.service.select_layer(self.tex, 0)
        self.put_back(self.tex, saved)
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
        self.bpy.data.images.new("a", 4, 3)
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
        self.assertEqual(metas["Tex"]['stack'], self.service.peek(self.tex).to_json())
        self.assertIsNone(metas["Dirty"])
        self.assertEqual({metas[n]['bundle_uid'] for n in members}, {stack.uid})

    def test_active_sync_sends_the_bundle_of_the_shown_texture(self):
        self._bundle_setup()
        collected = self.backup.BackupService._collect([self.tex], False)
        self.assertEqual(len(collected), 1 + len(self.service.peek(self.tex).image_uids()))
        for img in self.bpy.data.images:
            img.is_dirty = False
        self.assertEqual(self.backup.BackupService._collect([self.tex], False), [])   # all saved

    def _write_save(self, png=False, images=None):
        """A save of what the backup would send. ``png``: as the add-on sends it (8-bit
        textures as bytes -> PNG files), else every texture as float32."""
        import tempfile
        import zlib
        root = tempfile.mkdtemp(prefix="pp_bundle_test_")
        self.addCleanup(__import__('shutil').rmtree, root, True)
        out = []
        collected = self.backup.BackupService._collect(self.bpy.data.images if images is None else images, False)
        for img, meta in collected:
            arr = self.pixel_io.read(img)
            payload, fields = self.backup.encode_pixels(img, arr) if png else (arr, {})
            header = self.backup.image_meta(img, payload.nbytes, zlib.crc32(arr.tobytes()), "")
            header.update(fields)
            header.update(meta or {})
            out.append(self.store_mod.encode(header, payload.tobytes()))
        self.backup.SERVICE._root = root
        return self.store_mod.Store(root).write_save(out, 'crash')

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

    def _tree_setup(self):
        """bottom -> top: Background, [Body with its Outline FX, a Posterize FX] in a group
        (masked, pass through)."""
        self.service.enable(self.tex)
        self.service.add_layer(self.tex, "Body")
        self.paint(self.target_paint_image(), 1, 1, (0.0, 0.0, 1.0, 1.0))
        self.service.run(self.tex, 'FX_OUTLINE')
        self.service.run(self.tex, 'HOOK')                      # on Body only
        self.service.select_layer(self.tex, self.service.peek(self.tex).index_of(
            next(l.uid for l in self.service.peek(self.tex).layers if l.name == "Body")))
        self.service.run(self.tex, 'GROUP')
        self.service.run(self.tex, 'ADD_MASK')                  # a group mask
        self.service.run(self.tex, 'FX_POSTERIZE')
        stack = self.service.peek(self.tex)
        self.service.select_layer(self.tex, len(stack) - 1)
        self.service.set_fx_param(self.tex, len(stack) - 1, 'levels', 3)
        for img in self.bpy.data.images:
            img.is_dirty = True
        return self.service.peek(self.tex)

    @staticmethod
    def _tree_of(stack):
        """The layer order with everything that makes the hierarchy (uids left out)."""
        names = {l.uid: l.name for l in stack.layers}
        return [(l.name, l.kind, names.get(l.parent, ""), l.fx, l.fx_params() if l.is_fx else {},
                 l.passthrough, bool(l.mask)) for l in stack.layers]

    def test_backup_restores_groups_and_fx_in_place(self):
        before = self._tree_setup()
        tree, pixels = self._tree_of(before), self.tex.view().copy()
        self.assertEqual([t[:3] for t in tree], [("Background", 'PIXEL', ""), ("Outline", 'FX', "Body"),
                                                 ("Body", 'PIXEL', "Group 1"), ("Posterize", 'FX', "Group 1"),
                                                 ("Group 1", 'GROUP', "")])
        save = self._write_save()
        self.service.run(self.tex, 'DELETE', 4)                 # the group goes (with everything in it)
        self.assertEqual(len(self.service.peek(self.tex)), 1)
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        after = self.service.peek(self.tex)
        self.assertEqual(self._tree_of(after), tree)
        np.testing.assert_allclose(self.tex.view(), pixels, atol=1e-6)

    def test_backup_restores_groups_and_fx_as_copy(self):
        before = self._tree_setup()
        tree = self._tree_of(before)
        save = self._write_save()
        restored, errors = self.restore.restore(save['id'], "Tex", as_copy=True)
        self.assertEqual(errors, [])
        copy = self.service.peek(restored[0])
        self.assertEqual(self._tree_of(copy), tree)
        self.assertFalse({l.uid for l in copy.layers} & {l.uid for l in before.layers})   # its own uids
        self.assertEqual(copy.owner(1), 2)                      # the Outline still only on Body
        np.testing.assert_allclose(restored[0].view(), self.tex.view(), atol=1e-6)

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



    # ---- storage: the property group, older files, IDs ------------------------------------

    def test_stack_lives_in_the_property_group(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.add_mask(self.tex)
        stack = self.service.peek(self.tex)
        g = self.tex.pixel_painter_stack
        self.assertNotIn(self.service.ls.STACK_KEY, self.tex)          # no JSON any more
        self.assertEqual(g.uid, stack.uid)
        self.assertEqual(g.uid, self.tex[self.service.UID_KEY])
        self.assertEqual([r.name for r in g.layers], ["Background", "Layer 1"])
        for ref, layer in zip(g.layers, stack.layers):
            self.assertIs(ref.image, self.service.find_image(layer.uid))   # real references
        self.assertIs(g.layers[1].mask, self.service.find_image(stack.layers[1].mask))
        self.assertIsNone(g.layers[0].mask)

    def test_older_file_with_json_is_moved_to_the_property_group(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        stack = self.service.peek(self.tex)
        g = self.tex.pixel_painter_stack
        del g.layers[:]                                             # what an older version saved
        self.tex[self.service.ls.STACK_KEY] = stack.to_json()
        self.service._peek.clear()
        self.assertEqual(len(self.service.peek(self.tex)), 2)       # read as it is
        self.service._on_load_post()
        self.bpy.app.timers.run_all()
        self.assertNotIn(self.service.ls.STACK_KEY, self.tex)
        self.assertEqual([r.uid for r in g.layers], [l.uid for l in stack.layers])
        self.assertIs(g.layers[1].image, self.service.find_image(stack.layers[1].uid))
        np.testing.assert_allclose(self.tex.view()[0, 0], (1, 0, 0, 1))

    def _duplicate(self, share_images):
        """A second texture with the same stored stack (an appended copy of the file's
        texture: its own images with the same uids; or a copied texture: the same images)."""
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        twin = self.bpy.data.images.new("Tex.001", 4, 3)
        twin.view()[:] = self.tex.view()
        for key in (self.service.UID_KEY,):
            twin[key] = self.tex[key]
        src, dst = self.tex.pixel_painter_stack, twin.pixel_painter_stack
        dst.uid, dst.active = src.uid, src.active
        for ref in src.layers:
            new = dst.layers.add()
            new.__dict__.update(vars(ref))
            if not share_images:
                img = self.bpy.data.images.new(ref.image.name + ".001", 4, 3)
                img._px[:] = ref.image._px
                img.pack()                                       # appended: its pixels came packed
                for key in (self.service.UID_KEY, self.service.OWNER_KEY):
                    img[key] = ref.image[key]
                new.image = img
        return twin

    def _assert_separate(self, twin):
        a, b = self.service.peek(self.tex), self.service.peek(twin)
        self.assertNotEqual(a.uid, b.uid)
        self.assertFalse(set(a.image_uids()) & set(b.image_uids()))
        for stack, owner in ((a, self.tex), (b, twin)):
            for uid in stack.image_uids():
                self.assertIs(self.service.composite_of(self.service.find_image(uid)), owner)
        np.testing.assert_allclose(twin.view(), self.tex.view())
        self.paint(self.service.paint_target(twin), 1, 1, (0, 1, 0, 1))     # painting one ...
        np.testing.assert_allclose(self.tex.view()[1, 1], self.original[1, 1])   # ... leaves the other

    def test_appended_twice_each_texture_gets_its_own_ids(self):
        twin = self._duplicate(share_images=False)
        notes = self.service.repair()
        self.assertTrue(any("ID" in n for n in notes) or notes == [], notes)
        self._assert_separate(twin)

    def test_copied_texture_gets_its_own_layer_images(self):
        twin = self._duplicate(share_images=True)
        notes = self.service.repair()
        self.assertIn("2 shared layer image(s) copied", notes)
        self.assertIsNot(twin.pixel_painter_stack.layers[0].image, self.tex.pixel_painter_stack.layers[0].image)
        self._assert_separate(twin)

    def test_appended_texture_is_checked_without_a_reload(self):
        self.service._remember_composites()
        twin = self._duplicate(share_images=False)
        twin.view()[:] = 0.0                                          # its file held a stale texture
        self.service._image_count[0] = 1
        self.service._on_depsgraph_update()                           # more images: look again
        self.bpy.app.timers.run_all()
        self._assert_separate(twin)

    def test_lost_reference_is_found_by_uid(self):
        self.service.enable(self.tex)
        ref = self.tex.pixel_painter_stack.layers[0]
        image = ref.image
        ref.image = None
        self.service.repair()
        self.assertIs(ref.image, image)

    def test_plain_copies_get_their_own_uid(self):
        a = self.bpy.data.images.new("A", 2, 2)
        uid = self.service.ensure_image_uid(a)
        self.assertEqual(self.service.ensure_image_uid(a), uid)       # kept
        b = self.bpy.data.images.new("B", 2, 2)
        b[self.service.UID_KEY] = uid                                 # img.copy()
        self.service.repair()
        self.assertEqual(self.service.uid_of(a), uid)
        self.assertNotEqual(self.service.uid_of(b), uid)

    # ---- editing in Blender's UI ---------------------------------------------------------

    def test_panel_edit_merges(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        ref = self.tex.pixel_painter_stack.layers[1]
        ref.opacity = 0.0
        self.service.on_user_edit(self.tex)
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-6)
        self.tex.pixel_painter_stack.active = 0                      # picked in the list
        self.service.on_user_edit(self.tex)
        self.assertIs(self.target_paint_image(), self.tex.pixel_painter_stack.layers[0].image)

    def test_panel_rename_renames_the_images(self):
        self.service.enable(self.tex)
        ref = self.tex.pixel_painter_stack.layers[0]
        ref.name = "Paper"
        self.service.on_user_rename(self.tex, ref)
        self.assertEqual(ref.image.name, "Tex.Paper")
        self.assertEqual(self.service.peek(self.tex).layers[0].name, "Paper")

    def test_panel_swaps_a_layer_image(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        ref = self.tex.pixel_painter_stack.layers[1]
        old = ref.image
        art = self.bpy.data.images.new("Art", 4, 3)
        art.view()[:] = (0.0, 0.0, 1.0, 1.0)
        ref.image = art
        self.service.on_user_reference(self.tex, ref, False)
        self.assertIs(self.service.find_image(ref.uid), art)
        self.assertIs(self.service.composite_of(art), self.tex)
        self.assertFalse(old.use_fake_user)                          # orphaned, kept for undo
        np.testing.assert_allclose(self.tex.view()[0, 0], (0, 0, 1, 1))
        small = self.bpy.data.images.new("Small", 2, 2)
        ref.image = small
        self.service.on_user_reference(self.tex, ref, False)
        self.assertIs(ref.image, art)                                # refused: put back
        self.assertIn("4 x 3", self.service.STATUS['text'])

    def test_panel_cannot_take_another_textures_layer(self):
        self.service.enable(self.tex)
        other = self.bpy.data.images.new("Other", 4, 3)
        self.service.enable(other)
        ref = self.tex.pixel_painter_stack.layers[0]
        mine = ref.image
        ref.image = other.pixel_painter_stack.layers[0].image
        self.service.on_user_reference(self.tex, ref, False)
        self.assertIs(ref.image, mine)
        self.assertIn("already belongs to 'Other'", self.service.STATUS['text'])

    # ---- Show Layer Image: the Image Editor shows the layer's own image -------------------

    def _editor(self, img):
        """An Image Editor (in a window of the fake window manager) showing ``img``."""
        space = SimpleNamespace(type='IMAGE_EDITOR', image=img)
        area = SimpleNamespace(type='IMAGE_EDITOR', spaces=SimpleNamespace(active=space),
                               tag_redraw=lambda: None)
        windows = self.bpy.context.window_manager.windows
        windows.append(SimpleNamespace(screen=SimpleNamespace(areas=[area])))
        self.addCleanup(windows.clear)
        return space

    def test_focus_shows_the_layer_and_again_the_texture(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        editor = self._editor(self.tex)
        other = self._editor(self.bpy.data.images.new("Other", 2, 2))      # another texture: untouched
        self.service.run(self.tex, 'FOCUS', 0)
        stack = self.service.peek(self.tex)
        self.assertEqual(stack.active, 0)
        self.assertIs(editor.image, self.service.find_image(stack.layers[0].uid))
        self.assertEqual(other.image.name, "Other")
        self.assertIs(self.service.target_for(editor.image), self.tex)      # the window still edits Tex
        self.service.run(self.tex, 'FOCUS', 0)                               # tapped again
        self.assertIs(editor.image, self.tex)

    def test_shown_layer_follows_the_painted_one(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        editor = self._editor(self.tex)
        self.service.run(self.tex, 'FOCUS', 1)
        self.service.run(self.tex, 'SELECT', 0)
        stack = self.service.peek(self.tex)
        self.assertIs(editor.image, self.service.find_image(stack.layers[0].uid))
        self.service.run(self.tex, 'ADD_MASK', 0)                            # Edit Mask: the mask
        self.assertIs(editor.image, self.service.find_image(self.service.peek(self.tex).layers[0].mask))
        self.service.run(self.tex, 'SELECT', 1)
        self.service.run(self.tex, 'DELETE', 1)                              # gone: the one painted now
        self.assertIs(editor.image, self.service.paint_target(self.tex))
        self.service.run(self.tex, 'APPLY')                                  # no layers: the texture
        self.assertIs(editor.image, self.tex)

    def test_focus_without_an_image_editor(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FOCUS', 0)
        self.assertIn("No Image Editor shows 'Tex'", self.service.STATUS['text'])

    # ---- backup: PNG files with their IDs, restore by uid ----------------------------------

    def _quantize(self, *images):
        for img in images:                                           # 8-bit textures hold bytes
            img._px[:] = np.round(img._px * 255.0) / 255.0

    def test_byte_texture_backup_is_a_png_with_its_ids(self):
        self._bundle_setup()
        self._quantize(*self.bpy.data.images)
        save = self._write_save(png=True)
        store = self.store_mod.Store(self.backup.SERVICE._root)
        files = sorted(os.listdir(store.save_dir(save['id'])))
        self.assertTrue(files and all(f.endswith('.png') for f in files), files)
        comp = next(e for e in save['images'] if e.get('role') == 'composite')
        meta, rows = self.store_mod.read_png(os.path.join(store.save_dir(save['id']), comp['file']))
        stack = self.service.peek(self.tex)
        self.assertEqual(meta['image_uid'], stack.uid)
        self.assertEqual(meta['bundle_uid'], stack.uid)
        self.assertEqual(meta['format'], self.store_mod.FORMAT)
        self.assertEqual(meta['save']['id'], save['id'])
        top = np.frombuffer(rows, dtype=np.uint8).reshape(3, 4, 4)[0]          # PNG: top row first
        np.testing.assert_allclose(top / 255.0, self.tex.view()[2], atol=1e-6)

    def test_png_backup_restores_exactly_into_the_renamed_texture(self):
        self._bundle_setup()
        self._quantize(*self.bpy.data.images)
        save = self._write_save(png=True)
        saved_tex = self.tex.view().copy()
        layer = self.service.find_image(self.service.peek(self.tex).layers[1].uid)
        saved_layer = layer.view().copy()
        self.paint(layer, 0, 0, (0, 0, 1, 1))
        self.tex.name = "Renamed"                                    # found by its uid
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        self.assertEqual(restored, [self.tex])
        np.testing.assert_array_equal(layer.view(), saved_layer)                 # exact
        np.testing.assert_allclose(self.tex.view(), saved_tex, atol=1e-6)

    def test_plain_texture_restore_by_uid(self):
        self._quantize(self.tex)
        self.tex.is_dirty = True
        save = self._write_save(png=True, images=[self.tex])
        uid = self.service.uid_of(self.tex)
        self.assertTrue(uid)                                         # given by its first backup
        saved = self.tex.view().copy()
        self.tex.view()[:] = 0.0
        self.tex.name = "Body"
        impostor = self.bpy.data.images.new("Tex", 4, 3)             # same name, another texture
        self.service.ensure_image_uid(impostor)
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual((restored, errors), ([self.tex], []))
        np.testing.assert_array_equal(self.tex.view(), saved)
        np.testing.assert_array_equal(impostor.view(), 0.0)

    def test_deleted_texture_returns_with_its_uid(self):
        self._quantize(self.tex)
        self.tex.is_dirty = True
        save = self._write_save(png=True, images=[self.tex])
        uid = self.service.uid_of(self.tex)
        self.bpy.data.images._items.remove(self.tex)
        self.service._index.clear()
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        self.assertEqual(restored[0].name, "Tex")
        self.assertEqual(self.service.uid_of(restored[0]), uid)
        np.testing.assert_array_equal(restored[0].view(), self.tex.view())

    def test_deleted_layered_texture_returns_with_its_ids(self):
        self._bundle_setup()
        self._quantize(*self.bpy.data.images)
        save = self._write_save(png=True)
        stack = self.service.peek(self.tex)
        for uid in [stack.uid, *stack.image_uids()]:
            self.bpy.data.images._items.remove(self.service.find_image(uid))
        self.service._index.clear()
        self.service._index_count[0] = -1
        restored, errors = self.restore.restore(save['id'], "Tex")
        self.assertEqual(errors, [])
        back = self.service.peek(restored[0])
        self.assertEqual(back.uid, stack.uid)
        self.assertEqual(back.image_uids(), stack.image_uids())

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

    def test_undo_that_rereads_an_unchanged_layer_gets_its_pixels_back(self):
        """Undoing a step that did not paint the layer (Delete Layer: only its fake user
        changed) still re-reads it in Blender -- from the packed data of that step, older
        than its stamp. The pixels recorded at the stamp go back in (seen in Blender 4.2)."""
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.paint(layer, 1, 1, (1.0, 0.0, 1.0, 1.0))
        stamp = layer.get(self.history.STAMP_KEY)
        snap = self.snapshot(self.tex)
        painted = layer.view().copy()
        self.service.delete_layer(self.tex)
        self.put_back(self.tex, snap)                       # the undo: the stack is back ...
        layer[self.history.STAMP_KEY] = stamp               # ... same stamp ...
        layer._px[:] = 0.0                                  # ... but re-read from the old packed data
        layer.is_dirty = False
        self.history._on_undo_redo_post()
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()
        np.testing.assert_allclose(layer.view(), painted)
        np.testing.assert_allclose(self.tex.view()[1, 1], (1, 0, 1, 1))

    def test_unchanged_stamp_keeps_blenders_own_strokes(self):
        """An image with unsaved edits (``is_dirty``) after an undo was not re-read: a
        stroke of Blender's own brushes in it stays."""
        self.service.enable(self.tex)
        layer = self.target_paint_image()
        self.paint(layer, 1, 1, (1.0, 0.0, 1.0, 1.0))
        layer._px.reshape(3, 4, 4)[1, 1] = (0.0, 1.0, 0.0, 1.0)   # a native stroke over it
        layer.is_dirty = True
        self.history._on_undo_redo_post()
        np.testing.assert_allclose(layer.view()[1, 1], (0, 1, 0, 1))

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

    def test_missing_layer_message_names_its_texture(self):
        """After an undo every texture is merged again: the message says which one."""
        self.service.enable(self.tex)
        lost = self.service.find_image(self.service.peek(self.tex).layers[0].uid)
        self.bpy.data.images._items.remove(lost)
        self.service._on_undo_redo_post()
        self.bpy.app.timers.run_all()
        self.assertTrue(self.service.STATUS['text'].startswith("'Tex': the image of layer 'Background'"),
                        self.service.STATUS['text'])
        self.assertEqual(self.service.STATUS['level'], 'ERROR')

    def test_leftover_layer_image_with_layers_is_a_texture_of_its_own(self):
        """A layer image whose texture is gone (a restored copy deleted) that got layers
        itself: its stale owner mark goes (enable and repair)."""
        self.service.enable(self.tex)
        base = self.target_paint_image()
        base[self.service.OWNER_KEY] = "gone-texture"               # its texture was deleted
        self.service.enable(base)
        self.assertNotIn(self.service.OWNER_KEY, base)
        other = self.bpy.data.images.new("Other", 4, 3)
        self.service.enable(other)
        other[self.service.OWNER_KEY] = "gone-texture"
        self.service.repair()
        self.assertNotIn(self.service.OWNER_KEY, other)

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

    # ---- texture file vs. the layers in the .blend ------------------------------------

    def _file_texture(self, content=b"png v1"):
        """``self.tex`` as an image with its own file (the layers live in the .blend)."""
        import tempfile
        folder = tempfile.mkdtemp(prefix="pp_stamp_test_")
        self.addCleanup(__import__('shutil').rmtree, folder, True)
        path = os.path.join(folder, "tex.png")
        with open(path, 'wb') as f:
            f.write(content)
        self.tex.source, self.tex.filepath_raw = 'FILE', path
        return path

    def _reopen(self):
        self.service._on_load_post()
        self.bpy.app.timers.run_all()

    def test_newer_texture_file_becomes_a_recovered_layer(self):
        path = self._file_texture()
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        self.service._on_save_pre()                          # the .blend is saved
        self.assertIn(self.service.FILE_STAMP_KEY, self.tex)
        newer = np.full((3, 4, 4), (0.9, 0.1, 0.5, 1.0), dtype=np.float32)
        with open(path, 'wb') as f:                          # only the texture is saved later ...
            f.write(b"png v2")
        self.tex.view()[:] = newer                           # ... and that is what loads
        self._reopen()
        stack = self.service.peek(self.tex)
        self.assertEqual(stack.layers[-1].name, "Recovered")
        np.testing.assert_allclose(self.tex.view(), newer, atol=1e-6)     # nothing overwritten
        recovered = self.service.find_image(stack.layers[-1].uid)
        np.testing.assert_allclose(recovered.view(), newer, atol=1e-6)
        self.assertIn("newer than the layers", self.service.STATUS['text'])
        self._reopen()                                       # once only
        self.assertEqual([l.name for l in self.service.peek(self.tex).layers].count("Recovered"), 1)

    def test_unchanged_texture_file_is_merged(self):
        self._file_texture()
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1, 0, 0, 1))
        merged = self.tex.view().copy()
        self.service._on_save_pre()
        self.tex.view()[:] = 0.0                              # an older file: the layers win
        self._reopen()
        self.assertEqual(len(self.service.peek(self.tex).layers), 2)
        np.testing.assert_allclose(self.tex.view(), merged, atol=1e-6)

    def test_resaved_file_showing_the_layers_adds_nothing(self):
        path = self._file_texture()
        self.service.enable(self.tex)
        self.service._on_save_pre()
        with open(path, 'wb') as f:
            f.write(b"same pixels, other bytes")
        self._reopen()
        self.assertEqual([l.name for l in self.service.peek(self.tex).layers], ["Background"])

    def test_active_sync_reads_only_the_painted_images(self):
        self._bundle_setup()
        stack = self.service.peek(self.tex)
        painted = self.service.paint_target(self.tex)
        other = next(self.service.find_image(u) for u in stack.image_uids()
                     if self.service.find_image(u) is not painted)
        sent = []
        svc = self.backup.BackupService()
        svc.running = lambda: True
        svc.sender = SimpleNamespace(put=lambda key, header, payload=None: sent.append(header['name']))
        self.bpy.data.filepath, self.bpy.data.is_dirty = "", True
        old = self.backup.active_images
        self.backup.active_images = lambda: [self.tex]
        try:
            svc.sync_active()
            self.assertIn(other.name, sent)                   # first time: the whole bundle
            sent.clear()
            other._px[:] = 0.5                                # no history stamp: not read again
            painted._px[:] = 0.5                              # e.g. Blender's own brush
            svc.sync_active()
            self.assertEqual(sent, [painted.name])
        finally:
            self.backup.active_images = old

    # ---- animated layers ---------------------------------------------------------------

    def _animated(self, tiles=2):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (1.0, 0.0, 0.0, 1.0))
        self.service.set_animation(self.tex, 1, tiles)
        return self.service.peek(self.tex).layers[1]

    def test_animate_a_layer_makes_frames(self):
        layer = self._animated(2)
        self.assertTrue(layer.animated)
        self.assertEqual(layer.frame_count, 4)
        frames = [self.service.find_image(u) for u in layer.frame_uids()]
        self.assertTrue(all(img is not None for img in frames))
        for k, img in enumerate(frames):                   # like the uid: on the image itself
            self.assertEqual(img[self.service.ANIM_KEY], "2x2")
            self.assertEqual(img[self.service.FRAME_KEY], k)
            self.assertEqual(img[self.service.FRAME_OF_KEY], layer.uid)
            self.assertTrue(img.use_fake_user)
            np.testing.assert_allclose(img.view()[0, 0], (1.0, 0.0, 0.0, 1.0))   # copies of the frame
        self.assertEqual(len(self.tex.pixel_painter_stack.layers[1].frames), 3)   # real references
        self.assertIs(self.tex.pixel_painter_stack.layers[1].frames[0].image, frames[1])

    def test_frames_show_and_paint(self):
        layer = self._animated(2)
        self.assertTrue(self.service.set_frame(self.tex, 2))
        painted = self.target_paint_image()
        self.assertIs(painted, self.service.find_image(layer.frames[1]))      # frame 2: painting goes there
        self.paint(painted, 0, 0, (0.0, 1.0, 0.0, 1.0))
        np.testing.assert_allclose(self.tex.view()[0, 0], (0.0, 1.0, 0.0, 1.0), atol=1e-6)
        self.service.set_frame(self.tex, 0)
        np.testing.assert_allclose(self.tex.view()[0, 0], (1.0, 0.0, 0.0, 1.0), atol=1e-6)
        self.assertEqual(self.service.frame_info(self.tex), (0, 4, 8))
        self.service.set_frame(self.tex, 5)                                  # wraps around
        self.assertEqual(self.service.frame_info(self.tex)[0], 1)
        self.service.set_fps(self.tex, 12)
        self.assertEqual(self.service.frame_info(self.tex)[2], 12)
        self.assertEqual(self.tex.pixel_painter_stack.frame, 1)               # stored in the file

    def test_layer_of_a_frame_image(self):
        layer = self._animated(2)
        frame_img = self.service.find_image(layer.frames[2])
        target, _stack, index, is_mask = self.service.layer_of(frame_img)
        self.assertEqual((target, index, is_mask), (self.tex, 1, False))
        self.assertIs(self.service.composite_of(frame_img), self.tex)

    def test_still_again_keeps_the_frame_shown(self):
        layer = self._animated(2)
        self.service.set_frame(self.tex, 3)
        self.paint(self.target_paint_image(), 0, 0, (0.0, 0.0, 1.0, 1.0))
        dropped = [self.service.find_image(u) for u in layer.frames]
        self.service.set_animation(self.tex, 1, 0)
        still = self.service.peek(self.tex).layers[1]
        self.assertFalse(still.animated)
        np.testing.assert_allclose(self.service.find_image(still.uid).view()[0, 0], (0.0, 0.0, 1.0, 1.0))
        self.assertTrue(all(not img.use_fake_user for img in dropped))    # orphaned, kept for undo
        self.assertNotIn(self.service.ANIM_KEY, self.service.find_image(still.uid))

    def test_more_and_fewer_frames(self):
        layer = self._animated(2)
        self.service.set_animation(self.tex, 1, 3)
        grown = self.service.peek(self.tex).layers[1]
        self.assertEqual(grown.frame_count, 9)
        self.assertEqual(grown.frame_uids()[:4], layer.frame_uids())          # the old frames stay
        self.service.set_animation(self.tex, 1, 2)
        self.assertEqual(self.service.peek(self.tex).layers[1].frame_uids(), layer.frame_uids())

    def test_duplicate_animation_or_frame(self):
        layer = self._animated(2)
        self.service.set_frame(self.tex, 1)
        self.paint(self.target_paint_image(), 1, 1, (0.0, 1.0, 0.0, 1.0))
        self.service.run(self.tex, 'DUPLICATE', 1)
        stack = self.service.peek(self.tex)
        copy = stack.layers[2]
        self.assertTrue(copy.animated)
        self.assertEqual(copy.frame_count, 4)
        self.assertTrue(set(copy.frame_uids()).isdisjoint(layer.frame_uids()))
        self.service.run(self.tex, 'DUPLICATE_FRAME', 1)
        frame_copy = self.service.peek(self.tex).layers[2]
        self.assertFalse(frame_copy.animated)
        np.testing.assert_allclose(self.service.find_image(frame_copy.uid).view()[1, 1], (0.0, 1.0, 0.0, 1.0))
        self.service.run(self.tex, 'COPY_FRAME', 1)
        self.assertIn("frame 2", self.service.peek(self.tex).layers[2].name)

    def test_export_sprite_sheet(self):
        self._animated(2)
        for k in range(4):
            self.service.set_frame(self.tex, k)
            self.paint(self.target_paint_image(), 0, 0, (k / 4.0, 0.0, 0.0, 1.0))
        sheet = self.service.export_layer(self.tex, 1)
        self.assertEqual(sheet.size, (8, 6))
        self.assertEqual(sheet[self.service.ANIM_KEY], "2x2")
        self.assertNotIn(self.service.UID_KEY, sheet)                      # a plain image, no layer
        px = sheet.view()
        # frame 0 top left, 1 top right, 2 bottom left, 3 bottom right (rows go bottom-up)
        self.assertAlmostEqual(px[3, 0, 0], 0.0)
        self.assertAlmostEqual(px[3, 4, 0], 0.25)
        self.assertAlmostEqual(px[0, 0, 0], 0.5)
        self.assertAlmostEqual(px[0, 4, 0], 0.75)

    def test_delete_and_merges_with_animation(self):
        layer = self._animated(2)
        self.service.merge_down(self.tex, 1)                              # refused: would lose frames
        self.assertEqual(len(self.service.peek(self.tex)), 2)
        frames = [self.service.find_image(u) for u in layer.frames]
        self.service.delete_layer(self.tex, 1)
        self.assertTrue(all(not img.use_fake_user for img in frames))

    def test_backup_bundle_has_the_frames(self):
        layer = self._animated(2)
        _target, members = self.service.bundle(self.tex)
        roles = [(meta['role'], meta.get('frame')) for _img, meta in members]
        self.assertEqual(roles.count(('frame', 1)), 1)
        self.assertEqual(sum(1 for r, _f in roles if r == 'frame'), 3)
        save = self._write_save()
        restored, errors = self.restore.restore(save['id'], "Tex", as_copy=True)
        self.assertEqual(errors, [])
        copy_layer = self.service.peek(restored[0]).layers[1]
        self.assertTrue(copy_layer.animated)
        self.assertTrue(set(copy_layer.frame_uids()).isdisjoint(layer.frame_uids()))
        for k, uid in enumerate(copy_layer.frame_uids()):
            img = self.service.find_image(uid)
            self.assertEqual(img[self.service.FRAME_KEY], k)
            self.assertEqual(img[self.service.FRAME_OF_KEY], copy_layer.uid)

    def test_playback_steps_the_frame(self):
        animation = importlib.import_module(f'{_PACKAGE}.layers.animation')
        self._animated(2)
        self.service.set_frame(self.tex, 0)
        timers = self.bpy.app.timers
        self.assertTrue(animation.play(self.tex))
        self.assertTrue(animation.playing(self.tex))
        tick = timers.fns[-1]
        self.assertAlmostEqual(tick(), 1.0 / 8)              # the next tick after 1 / fps
        self.assertEqual(self.service.frame_info(self.tex)[0], 1)
        tick()
        self.assertEqual(self.service.frame_info(self.tex)[0], 2)
        self.assertEqual(self.tex.pixel_painter_stack.frame, 0)   # not stored while playing ...
        animation.stop()
        self.assertFalse(animation.playing())
        self.assertEqual(self.tex.pixel_painter_stack.frame, 2)   # ... but where it stopped
        self.service.set_animation(self.tex, 1, 0)
        animation.play(self.tex)
        self.assertFalse(animation.playing())                # nothing animated: nothing plays

    def test_repair_finds_a_lost_frame_reference(self):
        layer = self._animated(2)
        self.tex.pixel_painter_stack.layers[1].frames[1].image = None
        self.service.repair()
        self.assertIs(self.tex.pixel_painter_stack.layers[1].frames[1].image,
                      self.service.find_image(layer.frames[1]))

    def test_failed_pack_is_reported(self):
        self.service.enable(self.tex)
        base = self.target_paint_image()
        self.paint(base, 0, 0, (1, 1, 1, 1))                           # changed since its pack

        def broken():
            raise RuntimeError("disk full")
        base.pack = broken
        self.service._on_save_pre()
        self.assertIn("NOT", self.service.STATUS['text'])


    # ---- groups and FX layers ---------------------------------------------------------

    def _stack(self):
        return self.service.peek(self.tex)

    def test_fx_layer_filters_the_layers_below(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_INVERT')
        stack = self._stack()
        self.assertEqual(stack.active_layer.kind, 'FX')
        np.testing.assert_allclose(self.tex.view()[..., :3], 1.0 - self.original[..., :3], atol=1e-5)
        self.assertIs(self.target_paint_image(), self.tex)            # nothing to paint
        self.assertIn("FX layer", self.service.block_reason(self.tex))
        self.service.set_property(self.tex, stack.active, 'visible', False)
        np.testing.assert_allclose(self.tex.view(), self.original, atol=1e-5)

    def test_fx_settings_merge_and_survive_storage(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_POSTERIZE')
        index = self._stack().active
        self.service.set_fx_param(self.tex, index, 'levels', 2)
        layer = self._stack().layers[index]
        self.assertEqual(layer.fx_params()['levels'], 2)
        np.testing.assert_allclose(self.tex.view()[..., :3], np.round(self.original[..., :3]), atol=1e-5)
        self.service.set_fx_param(self.tex, index, 'levels', 999)     # clamped
        self.assertEqual(self._stack().layers[index].fx_params()['levels'], 32)

    def test_fx_mask_limits_the_filter(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_INVERT')
        self.service.add_mask(self.tex)
        mask = self.target_paint_image()                                # an FX layer paints its mask
        self.assertIsNot(mask, self.tex)
        self.paint(mask, 0, 0, (0.0, 0.0, 0.0, 1.0))
        view = self.tex.view()
        np.testing.assert_allclose(view[0, 0], self.original[0, 0], atol=1e-5)
        np.testing.assert_allclose(view[1, 1, :3], 1.0 - self.original[1, 1, :3], atol=1e-5)

    def test_group_with_layers_and_mask(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 1, 1, (1.0, 0.0, 0.0, 1.0))
        self.service.run(self.tex, 'GROUP')
        stack = self._stack()
        group = stack.active
        self.assertTrue(stack.active_layer.is_group)
        self.assertEqual(stack.layers[group - 1].parent, stack.active_layer.uid)
        np.testing.assert_allclose(self.tex.view()[1, 1], (1.0, 0.0, 0.0, 1.0), atol=1e-5)
        self.service.run(self.tex, 'ADD_MASK')
        self.paint(self.target_paint_image(), 1, 1, (0.0, 0.0, 0.0, 1.0))   # the group mask hides it
        np.testing.assert_allclose(self.tex.view()[1, 1], self.original[1, 1], atol=1e-5)
        self.service.run(self.tex, 'VISIBLE', group)
        self.service.select_layer(self.tex, group - 1)
        self.assertIn("hidden", self.service.block_reason(self.target_paint_image()))

    def test_stroke_box_merge_matches_a_whole_merge_with_a_blur(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        layer = self.target_paint_image()
        self.service.run(self.tex, 'FX_BLUR')
        self.service.select_layer(self.tex, 1)
        self.paint(layer, 1, 1, (1.0, 0.0, 0.0, 1.0))                   # a box merge
        boxed = self.tex.view().copy()
        self.service.refresh(self.tex)                                  # the whole texture
        np.testing.assert_allclose(boxed, self.tex.view(), atol=1e-5)

    def test_merge_fx_down_bakes_it(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_INVERT')
        self.service.run(self.tex, 'MERGE_DOWN')
        stack = self._stack()
        self.assertEqual(len(stack), 1)
        base = self.service.find_image(stack.layers[0].uid)
        np.testing.assert_allclose(base.view()[..., :3], 1.0 - self.original[..., :3], atol=1e-5)

    def test_merge_group_ungroup_delete_duplicate(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 0, 0, (0.0, 1.0, 0.0, 1.0))
        self.service.run(self.tex, 'GROUP')
        self.service.run(self.tex, 'DUPLICATE')
        self.assertEqual(len(self._stack()), 5)                         # BG, layer + group, copies
        self.assertTrue(self._stack().active_layer.is_group)
        self.service.run(self.tex, 'DELETE')                            # the copy, with its layer
        self.assertEqual(len(self._stack()), 3)
        before = self.tex.view().copy()
        self.service.run(self.tex, 'MERGE_GROUP')
        stack = self._stack()
        self.assertEqual(len(stack), 2)
        self.assertTrue(stack.active_layer.is_pixel)
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)
        self.service.run(self.tex, 'GROUP')
        self.service.run(self.tex, 'UNGROUP')
        self.assertEqual([l.kind for l in self._stack().layers], ['PIXEL', 'PIXEL'])

    def test_merge_visible_with_a_group_at_the_bottom(self):
        self.service.enable(self.tex)
        self.service.select_layer(self.tex, 0)
        self.service.run(self.tex, 'GROUP')
        self.service.run(self.tex, 'FX_INVERT')
        before = self.tex.view().copy()
        self.service.run(self.tex, 'FLATTEN')
        stack = self._stack()
        self.assertEqual(len(stack), 1)
        self.assertTrue(stack.layers[0].is_pixel)
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)

    def test_up_down_and_drop_move_blocks(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.run(self.tex, 'GROUP')
        self.service.select_layer(self.tex, 0)
        self.service.run(self.tex, 'UP')                                # into the group
        stack = self._stack()
        self.assertEqual(stack.layers[0].parent, stack.layers[2].uid)
        self.service.drop_layer(self.tex, 0, 3)                         # out, to the top
        stack = self._stack()
        self.assertEqual(stack.layers[2].parent, "")
        self.assertEqual(stack.layers[2].name, "Background")


    def test_fx_on_a_layer_filters_only_that_layer(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 1, 1, (0.0, 0.0, 1.0, 1.0))
        self.service.run(self.tex, 'FX_INVERT')
        view = self.tex.view()
        np.testing.assert_allclose(view[0, 0, :3], 1.0 - self.original[0, 0, :3], atol=1e-5)   # all below
        self.service.run(self.tex, 'HOOK')
        stack = self._stack()
        self.assertEqual(stack.owner(stack.active), stack.index_of(stack.layers[-1].uid))
        self.assertEqual([l.kind for l in stack.layers], ['PIXEL', 'FX', 'PIXEL'])
        view = self.tex.view()
        np.testing.assert_allclose(view[0, 0], self.original[0, 0], atol=1e-5)                # the background
        np.testing.assert_allclose(view[1, 1], (1.0, 1.0, 0.0, 1.0), atol=1e-5)               # the layer: inverted
        self.service.run(self.tex, 'LOCK')                                                     # no lock on FX
        self.assertFalse(self._stack().active_layer.locked)
        self.service.run(self.tex, 'HOOK')                                                     # all below again
        view = self.tex.view()
        np.testing.assert_allclose(view[0, 0, :3], 1.0 - self.original[0, 0, :3], atol=1e-5)
        self.service.run(self.tex, 'HOOK')
        self.service.run(self.tex, 'MERGE_DOWN')                                               # baked into the layer
        stack = self._stack()
        self.assertEqual([l.kind for l in stack.layers], ['PIXEL', 'PIXEL'])
        np.testing.assert_allclose(self.tex.view()[1, 1], (1.0, 1.0, 0.0, 1.0), atol=1e-5)
        np.testing.assert_allclose(self.tex.view()[0, 0], self.original[0, 0], atol=1e-5)

    def test_layer_with_fx_merges_down_with_them(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.paint(self.target_paint_image(), 1, 1, (0.0, 0.0, 1.0, 1.0))
        self.service.run(self.tex, 'FX_INVERT')
        self.service.run(self.tex, 'HOOK')
        before = self.tex.view().copy()
        self.service.select_layer(self.tex, 2)
        self.service.run(self.tex, 'MERGE_DOWN')
        stack = self._stack()
        self.assertEqual(len(stack), 1)
        np.testing.assert_allclose(self.tex.view(), before, atol=1e-5)

    def test_duplicate_a_layer_with_its_fx(self):
        self.service.enable(self.tex)
        self.service.add_layer(self.tex)
        self.service.run(self.tex, 'FX_INVERT')
        self.service.run(self.tex, 'HOOK')
        self.service.select_layer(self.tex, 2)
        self.service.run(self.tex, 'DUPLICATE')
        stack = self._stack()
        self.assertEqual([l.kind for l in stack.layers], ['PIXEL', 'FX', 'PIXEL', 'FX', 'PIXEL'])
        self.assertEqual(stack.owner(3), 4)
        self.assertEqual(stack.owner(1), 2)

    def test_hook_needs_a_layer_below(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_INVERT')
        self.service.run(self.tex, 'FX_BLUR')
        self.service.run(self.tex, 'HOOK')                      # an FX below it: refused
        self.assertIsNone(self._stack().owner(self._stack().active))
        self.assertIn("no pixel layer", self.service.STATUS['text'])

    def test_reset_fx(self):
        self.service.enable(self.tex)
        self.service.run(self.tex, 'FX_POSTERIZE')
        index = self._stack().active
        self.service.set_fx_param(self.tex, index, 'levels', 2)
        self.service.run(self.tex, 'RESET_FX')
        self.assertEqual(self._stack().layers[index].fx_params()['levels'], 4)


if __name__ == '__main__':
    unittest.main()
