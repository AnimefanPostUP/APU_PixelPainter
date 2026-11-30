"""Parity tests: the C# backend (native/, utils/native.py) against the Python implementations.

Every test runs the Python path (native forced off) and the C# path (forced on)
on identical images and compares the results. Skipped when the library is not
built for this platform (native/build.ps1).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import random
import sys
import types
import unittest
from types import SimpleNamespace

import numpy as np

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))


# Blender stubs and the addon modules are imported once below, then removed
# from sys.modules again so the other test files keep their own environment.
_MODULES_BEFORE = set(sys.modules)
_ADDED_ATTRS = []   # (module, attribute) set on modules that existed before


def _stub(name, **attrs):
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        sys.modules[name] = module
    for key, value in attrs.items():
        if not hasattr(module, key):
            setattr(module, key, value)
            if name in _MODULES_BEFORE:
                _ADDED_ATTRS.append((module, key))
    return module


class _Anything:
    """Stand-in for Blender API objects that are touched at import time only."""

    def __getattr__(self, _name):
        return _Anything()

    def __call__(self, *args, **kwargs):
        return _Anything()


class _AnyModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _Anything()


for _name in ('bpy_extras', 'bpy_extras.view3d_utils', 'mathutils', 'mathutils.geometry',
              'mathutils.bvhtree', 'mathutils.kdtree', 'bmesh'):
    sys.modules.setdefault(_name, _AnyModule(_name))

_stub('bpy', types=_Anything(), props=_Anything(), utils=_Anything())
_stub('bpy.app')
_stub('bpy.app.handlers', persistent=lambda fn: fn)
_stub('bpy.types', Operator=object, Panel=object)
_stub('bpy.props')
_stub('blf')
_stub('gpu')
_stub('gpu_extras')
_stub('gpu_extras.batch', batch_for_shader=lambda *a, **k: None)
_stub('bpy', app=sys.modules['bpy.app'])
_stub('bpy.app', handlers=sys.modules['bpy.app.handlers'])

_LOADED = {name: importlib.import_module(f'{_PACKAGE}.{name}') for name in (
    'utils.native', 'utils.pixel_io', 'utils.math_utils', 'paint.blending', 'paint.pixels',
    'paint.smooth', 'paint.native_paths', 'tools.mask.data', 'tools.mask.guard', 'tools.mask.geometry',
    'tools.selection.geometry', 'tools.base', 'tools.brushes.square', 'tools.brushes.circle',
    'tools.brushes.spray', 'tools.brushes.eraser', 'tools.filters.smooth', 'tools.filters.smear',
    'core.view3d.mesh', 'core.view3d.islands', 'core.view3d.footprint', 'core.view3d.patch',
    'tools.extras.ao', 'paint.edge_ramp', 'paint.special', 'tools.special.particles', 'model.modifiers')}

for _name in set(sys.modules) - _MODULES_BEFORE:
    del sys.modules[_name]
for _module, _attr in _ADDED_ATTRS:
    delattr(_module, _attr)


def _mod(name):
    return _LOADED[name]


# the tool classes by group (one module per tool)
BRUSHES = SimpleNamespace(
    SquareBrushTool=_mod('tools.brushes.square').SquareBrushTool,
    CircleBrushTool=_mod('tools.brushes.circle').CircleBrushTool,
    SprayBrushTool=_mod('tools.brushes.spray').SprayBrushTool,
    EraserTool=_mod('tools.brushes.eraser').EraserTool)
V3D = SimpleNamespace(   # the 3D Viewport modules (core/view3d/)
    mesh=_mod('core.view3d.mesh'), islands=_mod('core.view3d.islands'),
    footprint=_mod('core.view3d.footprint'), patch=_mod('core.view3d.patch'))
FILTERS = SimpleNamespace(
    SmoothTool=_mod('tools.filters.smooth').SmoothTool,
    SmearTool=_mod('tools.filters.smear').SmearTool)


native = _mod('utils.native')
pixel_io = _mod('utils.pixel_io')
math_utils = _mod('utils.math_utils')

BLENDS = list(native.BLEND_IDS)
FALLOFFS = ('CONSTANT', 'LINEAR', 'SMOOTH', 'SPHERE', 'SHARPEN', 'PLATEAU', 'ROOT', 'SPIKE',
            'STEPPED', 'RING', 'INVERTED', ('SHAPE', 0.4, 0.6), ('SHAPE', 0.0, 1.0), ('SHAPE', 1.0, 0.0))


class FakePixels:
    def __init__(self, arr):
        self.arr = arr

    def foreach_get(self, out):
        out[:] = self.arr

    def foreach_set(self, data):
        self.arr[:] = np.asarray(data, dtype=np.float32).reshape(-1)

    def __len__(self):
        return self.arr.size


class FakeImage:
    _uid = 0

    def __init__(self, w, h, arr):
        FakeImage._uid += 1
        self.session_uid = FakeImage._uid
        self.size = (w, h)
        self.pixels = FakePixels(np.array(arr, dtype=np.float32).reshape(-1).copy())
        self.updates = 0

    def update(self):
        self.updates += 1

    @property
    def arr(self):
        return self.pixels.arr


def random_image(w, h, seed, transparent=0.0):
    rng = np.random.default_rng(seed)
    arr = rng.random((h, w, 4), dtype=np.float32)
    if transparent:
        arr[..., 3][rng.random((h, w)) < transparent] = 0.0
    return arr.reshape(-1)


def random_pixels(w, h, n, seed, margin=0):
    rng = random.Random(seed)
    pts = {(rng.randint(-margin, w - 1 + margin), rng.randint(-margin, h - 1 + margin)) for _ in range(n)}
    return sorted(pts)


@unittest.skipUnless(native.available(), f"C# backend not built: {native.status()}")
class NativeTestCase(unittest.TestCase):
    ATOL = 2e-6

    def tearDown(self):
        native.set_override(None)
        pixel_io.end_stroke()

    def both(self, fn, base, w, h):
        """Run ``fn(img)`` on two copies of ``base``: Python first, then C#; return both buffers."""
        results = []
        for use_native in (False, True):
            native.set_override(use_native)
            img = FakeImage(w, h, base)
            fn(img)
            results.append(img.arr.copy())
        native.set_override(None)
        return results

    def assertClose(self, a, b, atol=None, msg=None):
        np.testing.assert_allclose(a, b, rtol=0, atol=atol if atol is not None else self.ATOL, err_msg=msg or '')


class KernelParityTest(NativeTestCase):
    def setUp(self):
        self.pixel_writer = _mod('paint.pixels')
        self.smooth_mod = _mod('paint.smooth')

    def test_write_pixels_every_blend_mode(self):
        w, h = 23, 17
        base = random_image(w, h, 1, transparent=0.3)
        pixels = random_pixels(w, h, 220, 2, margin=3)
        weights = [random.Random(i).random() * 1.3 for i in range(len(pixels))]
        for blend in BLENDS:
            for protect in (False, True):
                for wts in (None, weights):
                    py, cs = self.both(lambda img: self.pixel_writer.write_pixels_to_image(
                        img, pixels, (0.8, 0.25, 0.6), blend=blend, opacity=0.7, alpha_opacity=0.9,
                        pixel_weights=wts, protect_transparent=protect), base, w, h)
                    self.assertClose(py, cs, msg=f"{blend} protect={protect} weights={wts is not None}")

    def test_write_pixels_with_base_buffer(self):
        w, h = 16, 16
        base = random_image(w, h, 3)
        back = random_image(w, h, 4)
        pixels = random_pixels(w, h, 60, 5)
        py, cs = self.both(lambda img: self.pixel_writer.write_pixels_to_image(
            img, pixels, (0.1, 0.9, 0.3), base_buffer=back, blend='OVERLAY', opacity=0.5), base, w, h)
        self.assertClose(py, cs)
        # all pixels outside: nothing written, not even the base buffer
        py, cs = self.both(lambda img: self.pixel_writer.write_pixels_to_image(
            img, [(-5, 2), (40, 40)], (1, 1, 1), base_buffer=back), base, w, h)
        self.assertClose(py, base)
        self.assertClose(cs, base)

    def test_set_alpha(self):
        w, h = 20, 20
        base = random_image(w, h, 6, transparent=0.4)
        pixels = random_pixels(w, h, 150, 7, margin=2)
        weights = [((i * 37) % 100) / 100.0 for i in range(len(pixels))]
        for protect in (False, True):
            py, cs = self.both(lambda img: self.pixel_writer.set_pixels_alpha(
                img, pixels, 0.2, opacity=0.8, protect_transparent=protect, pixel_weights=weights), base, w, h)
            self.assertClose(py, cs)

    def test_smooth_sat_and_direct(self):
        for (w, h, n, radius) in ((30, 25, 120, 3), (40, 40, 300, 7), (1100, 1000, 6, 2)):
            base = random_image(w, h, 8, transparent=0.2)
            pixels = random_pixels(w, h, n, 9)
            if w > 1000:   # bbox spans the image -> direct path
                pixels = [(0, 0), (1, 2), (w - 1, h - 1), (w - 3, h - 2), (500, 500), (3, h - 1)]
            weights = [0.0 if i % 11 == 0 else ((i * 13) % 10) / 10.0 + 0.05 for i in range(len(pixels))]
            py, cs = self.both(lambda img: self.smooth_mod.smooth_pixels_in_image(
                img, pixels, radius, 0.75, pixel_weights=weights), base, w, h)
            self.assertClose(py, cs, atol=1e-5, msg=f"{w}x{h} r={radius}")

    def test_smear(self):
        w, h = 32, 24
        base = random_image(w, h, 10)
        pixels = random_pixels(w, h, 200, 11, margin=2)
        weights = [((i * 7) % 10) / 9.0 for i in range(len(pixels))]
        for (dx, dy, reach) in ((1, 0, 2.5), (-2, 3, 1.5), (0, 0, 4.0), (3, -1, 0.5)):
            py, cs = self.both(lambda img: self.smooth_mod.smear_pixels_in_image(
                img, pixels, dx, dy, reach, 0.6, pixel_weights=weights), base, w, h)
            self.assertClose(py, cs, msg=f"d=({dx},{dy}) reach={reach}")

    def masked(self, fn, w, h, base, valid):
        """``fn(buf, valid)`` on copies of ``base``: Python, then C#."""
        results = []
        for use_native in (False, True):
            native.set_override(use_native)
            buf = base.copy()
            fn(buf, valid)
            results.append(buf)
        native.set_override(None)
        return results

    def test_smooth_valid_mask(self):
        for (w, h, radius) in ((30, 25, 3), (1100, 1000, 2)):
            base = random_image(w, h, 12, transparent=0.2)
            valid = np.random.default_rng(13).random(w * h) > 0.4
            valid[:w * 3] = False                      # whole rows unreadable
            pixels = random_pixels(min(w, 30), min(h, 25), 150, 14)
            pixels += [(1, 1), (0, 0)]                  # boxes with nothing readable (r=2/3 near row 0..2)
            weights = [((i * 13) % 10) / 10.0 + 0.05 for i in range(len(pixels))]
            py, cs = self.masked(lambda buf, v: self.smooth_mod.smooth_buffer(
                buf, w, h, pixels, radius, 0.8, pixel_weights=weights, valid=v), w, h, base, valid)
            self.assertClose(py, cs, atol=1e-5, msg=f"{w}x{h}")
            # all readable == no mask
            full, _ = self.masked(lambda buf, v: self.smooth_mod.smooth_buffer(
                buf, w, h, pixels, radius, 0.8, pixel_weights=weights, valid=v), w, h, base,
                np.ones(w * h, dtype=bool))
            plain, _ = self.masked(lambda buf, v: self.smooth_mod.smooth_buffer(
                buf, w, h, pixels, radius, 0.8, pixel_weights=weights), w, h, base, None)
            self.assertClose(full, plain, atol=1e-5)

    def test_smooth_never_reads_invalid(self):
        w, h = 12, 12
        base = np.zeros((h, w, 4), dtype=np.float32)
        base[..., 0] = 1.0
        base[..., 3] = 1.0
        base[:, 6:, :3] = (0.0, 1.0, 0.0)              # right half green, unreadable
        valid = np.ones((h, w), dtype=bool)
        valid[:, 6:] = False
        pixels = [(x, y) for y in range(h) for x in range(3, 6)]
        for use_native in (False, True):
            native.set_override(use_native)
            buf = base.reshape(-1).copy()
            self.smooth_mod.smooth_buffer(buf, w, h, pixels, 3, 1.0, valid=valid.reshape(-1))
            np.testing.assert_allclose(buf.reshape(h, w, 4)[:, 3:6, 1], 0.0)
        native.set_override(None)

    def test_smear_valid_mask(self):
        w, h = 32, 24
        base = random_image(w, h, 15)
        valid = np.random.default_rng(16).random(w * h) > 0.3
        pixels = random_pixels(w, h, 200, 17, margin=2)
        weights = [((i * 7) % 10) / 9.0 for i in range(len(pixels))]
        for (dx, dy, reach) in ((1, 0, 2.5), (-2, 3, 1.5), (0, 0, 4.0), (6, -1, 3.0)):
            py, cs = self.masked(lambda buf, v: self.smooth_mod.smear_buffer(
                buf, w, h, pixels, dx, dy, reach, 0.6, pixel_weights=weights, valid=v), w, h,
                base.copy(), valid)
            self.assertClose(py, cs, msg=f"d=({dx},{dy}) reach={reach}")


class FootprintTest(NativeTestCase):
    def setUp(self):
        self.np_paint = _mod('paint.native_paths')

    @staticmethod
    def python_merge(centers, radius, falloff):
        weights = {}
        for (cx, cy) in centers:
            for px, wt in zip(*math_utils.get_pixels_in_circle_weighted(cx, cy, radius, falloff)):
                if wt > weights.get(px, 0.0):
                    weights[px] = wt
        return weights

    def test_falloff_kernels_match_python_merge(self):
        w, h = 60, 50
        centers = [(5, 5), (7, 6), (30, 25), (58, 49), (0, 0), (45, 10)]
        for falloff in FALLOFFS:
            for radius in (0, 1, 4, 9):
                expected = {px: wt for px, wt in self.python_merge(centers, radius, falloff).items()
                            if 0 <= px[0] < w and 0 <= px[1] < h}
                kernel = self.np_paint.falloff_kernel(radius, falloff)
                xy, wts = native.stamp(centers, radius, kernel, w, h)
                got = {(int(x), int(y)): float(v) for (x, y), v in zip(xy, wts)}
                self.assertEqual(set(got), set(expected), f"{falloff} r={radius}")
                for px, wt in expected.items():
                    self.assertAlmostEqual(got[px], wt, places=6)

    def test_shape_kernels(self):
        w, h = 40, 40
        for shape in ('SQUARE', 'CIRCLE'):
            for radius in (0, 1, 3, 6):
                centers = [(2, 3), (20, 20), (21, 22), (39, 0)]
                expected = set()
                for (cx, cy) in centers:
                    expected |= math_utils.get_pixels_in_shape(cx, cy, radius, shape)
                expected = {p for p in expected if 0 <= p[0] < w and 0 <= p[1] < h}
                xy, wts = native.stamp(centers, radius, self.np_paint.shape_kernel(radius, shape), w, h)
                self.assertEqual({(int(x), int(y)) for x, y in xy}, expected, f"{shape} r={radius}")
                self.assertTrue(np.all(wts == 1.0))

    def test_stroke_grid_emits_new_pixels_once(self):
        w, h = 30, 30
        grid = np.zeros(w * h, dtype=np.float32)
        kernel = self.np_paint.falloff_kernel(3, 'LINEAR')
        xy1, _ = native.stamp([(10, 10)], 3, kernel, w, h, grid)
        xy2, _ = native.stamp([(11, 10)], 3, kernel, w, h, grid)
        first, second = {tuple(p) for p in xy1.tolist()}, {tuple(p) for p in xy2.tolist()}
        self.assertFalse(first & second)
        expected = self.python_merge([(10, 10), (11, 10)], 3, 'LINEAR')
        self.assertEqual(first | second, set(expected))
        for (x, y), wt in expected.items():
            self.assertAlmostEqual(float(grid[y * w + x]), wt, places=6)

    def test_spray(self):
        w, h = 80, 80
        radius, density = 6, 0.3
        kernel = self.np_paint.falloff_kernel(radius, 'CONSTANT')
        xy, wts = native.spray([(40, 40)], radius, density, kernel, 1234, w, h)
        expected_count = max(1, int(density * max(1, int(np.pi * radius * radius))))
        self.assertEqual(len(xy), expected_count)
        self.assertEqual(len({tuple(p) for p in xy.tolist()}), len(xy))
        self.assertTrue(np.all((xy[:, 0] - 40) ** 2 + (xy[:, 1] - 40) ** 2 <= radius * radius))
        self.assertTrue(np.all(wts == 1.0))
        again, _ = native.spray([(40, 40)], radius, density, kernel, 1234, w, h)
        self.assertTrue(np.array_equal(xy, again))   # deterministic per seed


class RegionMaskRasterTest(NativeTestCase):
    def test_restore_blocked(self):
        guard = _mod('tools.mask.guard')
        w, h = 25, 20
        before = random_image(w, h, 12)
        after = before.copy()
        after[::7] += 0.5
        after[40] = np.nan
        allowed = np.random.default_rng(13).random(w * h) < 0.5
        results = []
        for use_native in (False, True):
            native.set_override(use_native)
            buf = after.copy()
            guard.restore_all(buf, before.copy(), allowed)
            results.append(buf)
        np.testing.assert_array_equal(results[0], results[1])
        # protected pixels back to ``before``, the others untouched
        b4, a4, r4 = before.reshape(-1, 4), after.reshape(-1, 4), results[0].reshape(-1, 4)
        np.testing.assert_array_equal(r4[~allowed], b4[~allowed])
        np.testing.assert_array_equal(r4[allowed], a4[allowed])

    def test_blend_region_every_mode(self):
        blending = _mod('paint.blending')
        dst = random_image(9, 7, 14).reshape(7, 9, 4)
        src = random_image(9, 7, 15).reshape(7, 9, 4)
        for blend in BLENDS:
            for opacity in (0.0, 0.35, 1.0, 1.4):
                native.set_override(False)
                py = blending.blend_region_pixels(dst, src, blend, opacity)
                native.set_override(True)
                cs = blending.blend_region_pixels(dst, src, blend, opacity)
                self.assertClose(py, cs, msg=f"{blend} {opacity}")

    def test_blit_region(self):
        selection_ops = _mod('tools.selection.geometry')
        w, h = 30, 26
        base = random_image(w, h, 16)
        region = random_image(7, 5, 17).reshape(5, 7, 4)
        cases = [
            dict(dest_left=3, dest_bottom=4),
            dict(dest_left=-2, dest_bottom=20, blend='MUL', opacity=0.6),
            dict(dest_left=5, dest_bottom=2, dest_box=(5, 2, 19, 13), blend='HUE', opacity=0.8),
            dict(dest_left=1, dest_bottom=1, dest_box=(1, 1, 3, 2), clear_box=(10, 10, 15, 12)),
        ]
        for case in cases:
            py, cs = self.both(lambda img: selection_ops.blit_region(img, region, **case), base, w, h)
            self.assertClose(py, cs, msg=str(case))

    def test_raster_triangles(self):
        geo = _mod('tools.mask.geometry')
        rng = np.random.default_rng(18)
        tris = rng.random((40, 3, 2))
        for (w, h, grow) in ((64, 48, 0.0), (33, 70, 1.5), (128, 128, 0.0)):
            native.set_override(False)
            py = geo.raster_triangles(tris, w, h, grow)
            native.set_override(True)
            cs = geo.raster_triangles(tris, w, h, grow)
            np.testing.assert_array_equal(py, cs)


class PixelIoTest(NativeTestCase):
    def test_stroke_buffer_and_deferred_upload(self):
        img = FakeImage(4, 4, np.zeros(64, dtype=np.float32))
        pixel_io.begin_stroke(img)
        with pixel_io.deferred(img):
            buf = pixel_io.buffer(img)
            buf[0] = 1.0
            pixel_io.write(img, buf)
            self.assertEqual(img.arr[0], 0.0)           # not uploaded yet
            self.assertEqual(pixel_io.read(img)[0], 1.0)  # but visible to readers
            copy = pixel_io.read(img)
            copy[1] = 5.0
            self.assertEqual(pixel_io.buffer(img)[1], 0.0)  # read() is private
        self.assertEqual(img.arr[0], 1.0)
        self.assertEqual(img.updates, 1)
        pixel_io.end_stroke()
        other = FakeImage(4, 4, np.full(64, 0.5, dtype=np.float32))
        self.assertEqual(pixel_io.read(other)[0], 0.5)


class ToolParityTest(NativeTestCase):
    """Whole tool draw steps (footprint + paint) through both backends."""

    def setUp(self):
        self.base_mod = _mod('tools.base')
        self.brushes = BRUSHES
        self.filters = FILTERS

    def run_tool(self, tool, base, w, h, step_lists, spacing='FREE', protect=False, constant=False, **env_kw):
        results = []
        for use_native in (False, True):
            native.set_override(use_native)
            img = FakeImage(w, h, base)
            state = {'last_paint_cx': None, 'last_paint_cy': None, 'stroke_painted': None}
            wm = SimpleNamespace(pixel_painter_circle_falloff='SMOOTH', pixel_painter_smooth_falloff='LINEAR',
                                 pixel_painter_smear_falloff='SPHERE', pixel_painter_spray_strength=1.0)
            pixel_io.begin_stroke(img)
            for i, steps in enumerate(step_lists):
                colors = env_kw.get('colors')
                env = self.base_mod.DrawEnvironment(
                    context=None, state=state, img=img, mode=tool.tool_id,
                    color=colors[i] if colors else (0.9, 0.2, 0.4),
                    blend=env_kw.get('blend', 'MIX'), opacity=env_kw.get('opacity', 0.6),
                    alpha_opacity=0.8, protect_transparent=protect, radius=env_kw.get('radius', 3),
                    spacing=spacing, constant=constant, wm=wm, cursor_x=steps[-1][0], cursor_y=steps[-1][1],
                    interpolation_steps=(lambda s=steps: list(s)), curve_sampler_factory=lambda ctx: None,
                    modifier=0.5)
                if i == 0:
                    tool.on_stroke_begin(env)
                with pixel_io.deferred(img):
                    tool.on_draw(env)
            pixel_io.end_stroke()
            results.append(img.arr.copy())
        native.set_override(None)
        return results

    STEPS = [[(5, 5)], [(6, 5), (7, 6), (8, 6)], [(9, 7), (10, 8)], [(10, 9)], [(30, 12), (31, 13)]]

    def test_brush_tools(self):
        w, h = 40, 30
        base = random_image(w, h, 19, transparent=0.25)
        for tool_cls in (self.brushes.SquareBrushTool, self.brushes.CircleBrushTool, self.brushes.EraserTool):
            for spacing, constant in (('FREE', False), ('FREE', True), ('TIME', True)):
                for protect in (False, True):
                    py, cs = self.run_tool(tool_cls(), base, w, h, self.STEPS, spacing=spacing, protect=protect,
                                           constant=constant, blend='SCREEN')
                    self.assertClose(py, cs, msg=f"{tool_cls.__name__} {spacing} constant={constant} "
                                                 f"protect={protect}")
                    self.assertFalse(np.allclose(cs, base), "tool painted nothing")

    def test_constant_does_not_build_up(self):
        """Constant: stamping the same spot again changes nothing; without it, it builds up."""
        w, h = 20, 20
        base = random_image(w, h, 23)
        again = [[(10, 10)], [(10, 10)], [(10, 10)]]
        for tool_cls in (self.brushes.SquareBrushTool, self.brushes.CircleBrushTool):
            once = self.run_tool(tool_cls(), base, w, h, again[:1], constant=True, opacity=0.4)[1]
            thrice = self.run_tool(tool_cls(), base, w, h, again, constant=True, opacity=0.4)[1]
            built = self.run_tool(tool_cls(), base, w, h, again, constant=False, opacity=0.4)[1]
            self.assertClose(once, thrice, msg=f"{tool_cls.__name__} constant")
            self.assertFalse(np.allclose(once, built), f"{tool_cls.__name__}: no build-up without Constant")

    def test_constant_keeps_each_stamps_color(self):
        """Constant with a color per stamp (the stroke modifiers): a later stamp does not
        recolor the earlier ones where it does not reach them stronger; native = Python."""
        w, h = 30, 20
        base = random_image(w, h, 29)
        steps = [[(5, 10)], [(12, 10)], [(19, 10)]]
        colors = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
        for tool_cls in (self.brushes.SquareBrushTool, self.brushes.CircleBrushTool):
            py, cs = self.run_tool(tool_cls(), base, w, h, steps, constant=True, colors=colors, opacity=1.0)
            self.assertClose(py, cs, msg=f"{tool_cls.__name__} per-stamp colors")
            first = cs.reshape(h, w, 4)[10, 5]
            self.assertGreater(first[0], first[2], f"{tool_cls.__name__}: the first stamp stays red")

    def test_filter_tools(self):
        w, h = 40, 30
        base = random_image(w, h, 20, transparent=0.25)
        for tool_cls in (self.filters.SmoothTool, self.filters.SmearTool):
            for protect in (False, True):
                py, cs = self.run_tool(tool_cls(), base, w, h, self.STEPS, protect=protect)
                self.assertClose(py, cs, atol=1e-5, msg=f"{tool_cls.__name__} protect={protect}")
                self.assertFalse(np.allclose(cs, base), "tool painted nothing")

    def test_native_path_is_taken(self):
        np_paint = _mod('paint.native_paths')
        calls = []
        original = np_paint.paint_weighted
        np_paint.paint_weighted = lambda *a, **k: calls.append(1) or original(*a, **k)
        try:
            base = random_image(20, 20, 21)
            self.run_tool(self.brushes.CircleBrushTool(), base, 20, 20, self.STEPS[:2])
        finally:
            np_paint.paint_weighted = original
        self.assertEqual(len(calls), 2)   # once per step, native run only


def quad_island_mesh():
    """Three UV islands of one quad each: A and B side by side (2 texels apart at 40 px),
    C stacked exactly on A (mirrored UVs)."""
    rects = [(0.1, 0.1, 0.45, 0.9), (0.5, 0.1, 0.9, 0.9), (0.1, 0.1, 0.45, 0.9)]
    tri_verts, uvs = [], []
    for q, (u0, v0, u1, v1) in enumerate(rects):
        base = q * 4
        corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        for tri in ((0, 1, 2), (0, 2, 3)):
            tri_verts.append([base + i for i in tri])
            uvs.extend(corners[i] for i in tri)
    tri_verts = np.array(tri_verts, dtype=np.int32)
    tri_loops = np.arange(len(uvs), dtype=np.int32).reshape(-1, 3)
    uvs = np.array(uvs, dtype=np.float32)
    # the two triangles of a quad share the diagonal: same vertices, same UVs
    return SimpleNamespace(tri_verts=tri_verts, tri_loops=tri_loops, uvs=uvs, version=987654,
                           tri_uv=uvs[tri_loops].astype(np.float64))


class IslandClipTest(NativeTestCase):
    W = H = 40

    def setUp(self):
        self.view3d = V3D
        self.base_mod = _mod('tools.base')
        self.brushes = BRUSHES
        self.filters = FILTERS
        self.cache = quad_island_mesh()
        self._orig_cache = self.view3d.mesh.mesh_cache
        self.view3d.mesh.mesh_cache = lambda context: self.cache
        self.view3d.islands._island_map = None

    def tearDown(self):
        self.view3d.mesh.mesh_cache = self._orig_cache
        self.view3d.islands._island_map = None
        super().tearDown()

    def island_map(self, use_native):
        native.set_override(use_native)
        self.view3d.islands._island_map = None
        return self.view3d.islands.island_map(None, SimpleNamespace(size=(self.W, self.H)))

    def test_labels_both_backends(self):
        maps = [self.island_map(False), self.island_map(True)]
        np.testing.assert_array_equal(maps[0].labels, maps[1].labels)
        np.testing.assert_array_equal(maps[0].tri_label, maps[1].tri_label)
        m = maps[1]
        a = m.labels[20 * self.W + 10]
        b = m.labels[20 * self.W + 28]
        self.assertGreaterEqual(a, 0)
        self.assertGreaterEqual(b, 0)
        self.assertNotEqual(a, b)
        self.assertEqual(m.tri_label[0], a)            # A's triangles
        self.assertEqual(m.tri_label[4], a)            # C overlaps A: merged
        self.assertEqual(m.tri_label[2], b)
        self.assertEqual(m.labels[0], -1)              # padding far from every island

    def paint(self, tool, use_native, cursor, cursor_tri, steps, base):
        islands = self.island_map(use_native)
        native.set_override(use_native)
        img = FakeImage(self.W, self.H, base)
        state = {'last_paint_cx': None, 'last_paint_cy': None, 'stroke_painted': None}
        wm = SimpleNamespace(pixel_painter_circle_falloff='CONSTANT', pixel_painter_smooth_falloff='CONSTANT',
                             pixel_painter_smear_falloff='CONSTANT', pixel_painter_spray_falloff='CONSTANT',
                             pixel_painter_spray_strength=0.5)
        env = self.base_mod.DrawEnvironment(
            context=None, state=state, img=img, mode=tool.tool_id, color=(1.0, 0.0, 0.0), blend='MIX',
            opacity=1.0, alpha_opacity=1.0, protect_transparent=False, radius=8, spacing='FREE', wm=wm,
            cursor_x=cursor[0], cursor_y=cursor[1], interpolation_steps=lambda: list(steps),
            curve_sampler_factory=lambda ctx: None, modifier=0.5)
        env.islands = self.view3d.islands.IslandClip(islands, cursor, cursor_tri)
        pixel_io.begin_stroke(img)
        tool.on_stroke_begin(env)
        with pixel_io.deferred(img):
            tool.on_draw(env)
        pixel_io.end_stroke()
        native.set_override(None)
        return img.arr.copy(), islands

    def test_stamps_stay_on_their_island(self):
        base = random_image(self.W, self.H, 30)
        cursor = (16, 20)            # island A, 2 texels from its right edge, B just beyond
        steps = [(15, 19), (16, 20)]
        for tool_cls in (self.brushes.SquareBrushTool, self.brushes.CircleBrushTool,
                         self.brushes.SprayBrushTool, self.brushes.EraserTool, self.filters.SmoothTool):
            results = []
            for use_native in (False, True):
                arr, islands = self.paint(tool_cls(), use_native, cursor, 0, steps, base)
                changed = np.any(arr.reshape(-1, 4) != base.reshape(-1, 4), axis=1)
                label_a = islands.tri_label[0]
                self.assertTrue(changed.any(), tool_cls.__name__)
                self.assertTrue(np.all(islands.labels[changed] == label_a),
                                f"{tool_cls.__name__} native={use_native} painted outside island A")
                results.append(arr)
            if tool_cls is not self.brushes.SprayBrushTool:   # spray is random per backend
                self.assertClose(results[0], results[1], atol=1e-5, msg=tool_cls.__name__)

    def test_stamp_centered_off_island_paints_nothing(self):
        base = random_image(self.W, self.H, 31)
        # interpolation step in the padding (no island), cursor stamp elsewhere on A
        for use_native in (False, True):
            arr, islands = self.paint(self.brushes.SquareBrushTool(), use_native, (10, 20), 0,
                                      [(2, 2)], base)
            self.assertTrue(np.array_equal(arr, base))


def seam_strip_mesh():
    """Two quads side by side in 3D (sharing the edge x = 1), cut apart in UV:
    A at u, v in 0.1..0.4, B at 0.6..0.9 (same orientation)."""
    view3d = V3D
    verts = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0)], dtype=np.float32)
    tri_verts = np.array([(0, 1, 2), (0, 2, 3), (1, 4, 5), (1, 5, 2)], dtype=np.int32)
    a = {0: (0.1, 0.1), 1: (0.4, 0.1), 2: (0.4, 0.4), 3: (0.1, 0.4)}
    b = {1: (0.6, 0.6), 4: (0.9, 0.6), 5: (0.9, 0.9), 2: (0.6, 0.9)}
    uvs = [a[v] for v in (0, 1, 2, 0, 2, 3)] + [b[v] for v in (1, 4, 5, 1, 5, 2)]
    uvs = np.array(uvs, dtype=np.float32)
    tri_loops = np.arange(12, dtype=np.int32).reshape(-1, 3)
    return view3d.mesh.MeshCache('seam-strip', None, tri_verts, tri_loops, verts, uvs, np.ones(4))


class EdgeFilterTest(NativeTestCase):
    """Edge mode: Smooth / Smear read across the UV seam, never the texture margin."""
    W = H = 40
    RED, BLUE, GREEN = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)

    def setUp(self):
        self.view3d = V3D
        self.base_mod = _mod('tools.base')
        self.filters = FILTERS
        self.cache = seam_strip_mesh()
        self._orig_cache = self.view3d.mesh.mesh_cache
        self.view3d.mesh.mesh_cache = lambda context: self.cache

    def tearDown(self):
        self.view3d.mesh.mesh_cache = self._orig_cache
        super().tearDown()

    def image(self):
        """Island A red (texels 4..15), island B blue (24..35), the margin green."""
        arr = np.zeros((self.H, self.W, 4), dtype=np.float32)
        arr[..., :3] = self.GREEN
        arr[..., 3] = 1.0
        arr[4:16, 4:16, :3] = self.RED
        arr[24:36, 24:36, :3] = self.BLUE
        return arr.reshape(-1)

    def draw(self, tool, use_native, step_lists, base, cursor_tris):
        native.set_override(use_native)
        img = FakeImage(self.W, self.H, base)
        state = {'last_paint_cx': None, 'last_paint_cy': None, 'stroke_painted': None}
        wm = SimpleNamespace(pixel_painter_smooth_falloff='CONSTANT', pixel_painter_smear_falloff='CONSTANT')
        pixel_io.begin_stroke(img)
        for i, (steps, tri) in enumerate(zip(step_lists, cursor_tris)):
            cx, cy = steps[-1]
            env = self.base_mod.DrawEnvironment(
                context=None, state=state, img=img, mode=tool.tool_id, color=(0, 0, 0), blend='MIX',
                opacity=1.0, alpha_opacity=1.0, protect_transparent=False, radius=4, spacing='FREE', wm=wm,
                cursor_x=cx, cursor_y=cy, interpolation_steps=(lambda s=steps: list(s)),
                curve_sampler_factory=lambda ctx: None, modifier=1.0)
            env.edge_mode = True
            env.expand_stamp = lambda x, y, p, wt, tri=tri, cx=cx, cy=cy: self.view3d.footprint.edge_expand(
                None, img, x, y, p, wt, (0, 0), prefer_tri=tri if (x, y) == (cx, cy) else None)
            env.edge_patch = lambda x, y, p, pad, tri=tri, cx=cx, cy=cy: self.view3d.patch.edge_patch(
                None, img, x, y, p, pad, (0, 0), prefer_tri=tri if (x, y) == (cx, cy) else None)
            if i == 0:
                tool.on_stroke_begin(env)
            with pixel_io.deferred(img):
                tool.on_draw(env)
        pixel_io.end_stroke()
        native.set_override(None)
        return img.arr.reshape(self.H, self.W, 4).copy()

    def both(self, tool_cls, step_lists, cursor_tris):
        base = self.image()
        results = [self.draw(tool_cls(), use_native, step_lists, base, cursor_tris)
                   for use_native in (False, True)]
        self.assertClose(results[0], results[1], atol=1e-5, msg=tool_cls.__name__)
        return base.reshape(self.H, self.W, 4), results[1]

    def test_patch_unfolds_neighbour(self):
        img = SimpleNamespace(size=(self.W, self.H))
        pixels = [(x, 10) for x in range(12, 20)]
        patch = self.view3d.patch.edge_patch(None, img, 15, 10, pixels, 2, (0, 0), prefer_tri=0)
        self.assertIsNotNone(patch)
        # texel 17 lies right of A's edge (x = 16): on the surface it is B's texel 25 (row 30)
        f = patch.flat([(17, 10)])[0]
        self.assertTrue(patch.valid[f])
        self.assertEqual(patch.source[f], 30 * self.W + 25)
        # A's own texel maps to itself
        f = patch.flat([(14, 10)])[0]
        self.assertEqual(patch.source[f], 10 * self.W + 14)
        # B's texel 25 (row 30) sits two texels right of A's 15 on the unfolded surface
        lx, ly = patch.locate(25, 30)
        self.assertAlmostEqual(lx + patch.x0, 17.0, places=5)
        self.assertAlmostEqual(ly + patch.y0, 10.0, places=5)

    def test_smooth_reads_across_seam_not_margin(self):
        base, out = self.both(self.filters.SmoothTool, [[(15, 10)]], [0])
        changed = np.any(out != base, axis=2)
        self.assertTrue(changed.any())
        np.testing.assert_allclose(out[..., 1], base[..., 1])      # no green pulled in
        self.assertGreater(out[10, 15, 2], 0.0)                      # A's edge picked up B's blue
        self.assertGreater(out[30, 24, 0], 0.0)                      # B's edge picked up A's red
        self.assertFalse(changed[:, 16:24].any())                    # the margin is untouched

    def test_smear_drags_across_seam(self):
        # drag right along A, then over the seam onto B (texel 15 -> 24, same surface row)
        base, out = self.both(self.filters.SmearTool, [[(13, 10)], [(15, 10)], [(25, 30)]], [0, 0, 2])
        np.testing.assert_allclose(out[..., 1], base[..., 1])      # no green pulled in
        self.assertGreater(out[30, 26, 0], 0.0)                      # red dragged into B
        self.assertFalse(np.any(out[:, 16:24] != base[:, 16:24]))


def _brute_ray_cast(tri_pos):
    """mathutils BVHTree.ray_cast stand-in (both faces, nearest hit within distance)."""
    tris = np.asarray(tri_pos, dtype=np.float64)
    a, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]

    def ray_cast(origin, direction, distance):
        o, d = np.asarray(origin), np.asarray(direction)
        p = np.cross(d, e2)
        det = np.einsum('ij,ij->i', e1, p)
        ok = np.abs(det) > 1e-20
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = o - a
        u = np.einsum('ij,ij->i', s, p) * inv
        q = np.cross(s, e1)
        v = (q @ d) * inv
        t = np.einsum('ij,ij->i', e2, q) * inv
        hit = ok & (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 0) & (t <= distance)
        if not hit.any():
            return None, None, None, None
        i = int(np.flatnonzero(hit)[np.argmin(t[hit])])
        return o + d * t[i], np.cross(e1[i], e2[i]), i, t[i]
    return ray_cast


class OcclusionParityTest(NativeTestCase):
    def _scene(self, seed):
        """A floor quad with random boxes / triangles above it, and points on the floor."""
        rng = np.random.default_rng(seed)
        tris = [[[-1, -1, 0], [1, -1, 0], [1, 1, 0]], [[-1, -1, 0], [1, 1, 0], [-1, 1, 0]]]
        for _ in range(60):
            c = rng.uniform(-1, 1, 3) * (1, 1, 0.3) + (0, 0, 0.35)
            tris.append((c + rng.normal(0, 0.15, (3, 3))).tolist())
        tri_pos = np.asarray(tris, dtype=np.float64)
        n = 300
        pos = np.column_stack((rng.uniform(-0.9, 0.9, (n, 2)), np.zeros(n)))
        nrm = np.tile([0.0, 0.0, 1.0], (n, 1))
        cache = SimpleNamespace(tri_pos=tri_pos, verts=tri_pos.reshape(-1, 3),
                                bvh=SimpleNamespace(ray_cast=_brute_ray_cast(tri_pos)))
        return cache, pos, nrm

    def test_occlusion_matches_python(self):
        ao = _mod('tools.extras.ao')
        for seed in (1, 2, 3):
            cache, pos, nrm = self._scene(seed)
            results = []
            for use_native in (False, True):
                native.set_override(use_native)
                results.append(ao.occlusion(cache, pos, nrm, samples=24, distance=0.4))
            py, cs = results
            self.assertGreater(py.max(), 0.0)          # the scene does occlude
            # identical rays: only rays grazing a triangle's edge may differ
            self.assertLess(np.abs(py - cs).max(), 2.0 / 24 + 1e-9, msg=f"seed {seed}")
            self.assertLess(np.abs(py - cs).mean(), 1e-3, msg=f"seed {seed}")

    def test_open_floor_and_closed_box(self):
        ao = _mod('tools.extras.ao')
        native.set_override(True)
        floor = np.array([[[-1, -1, 0], [1, -1, 0], [1, 1, 0]], [[-1, -1, 0], [1, 1, 0], [-1, 1, 0]]], float)
        lid = floor + (0, 0, 0.1)
        tri_pos = np.concatenate((floor, lid))
        cache = SimpleNamespace(tri_pos=tri_pos, verts=tri_pos.reshape(-1, 3), bvh=None)
        pos = np.zeros((4, 3))
        nrm = np.tile([0.0, 0.0, 1.0], (4, 1))
        occ = ao.occlusion(cache, pos, nrm, samples=16, distance=1.0)
        self.assertTrue(np.all(occ > 0.9))         # under the lid: (almost) every ray hits
        cache.tri_pos, cache.verts = floor, floor.reshape(-1, 3)
        occ = ao.occlusion(cache, pos, nrm, samples=16, distance=1.0)
        np.testing.assert_array_equal(occ, 0.0)    # an open floor: nothing above


class SegmentDistanceParityTest(NativeTestCase):
    def test_matches_python(self):
        edge = _mod('paint.edge_ramp')
        rng = np.random.default_rng(5)
        for w, h, reach in ((37, 29, 3.0), (64, 48, 6.5), (20, 70, 1.0)):
            labels = rng.integers(-1, 3, w * h)
            labels[: w * h // 2] = 0                       # a big element, and noise
            seg = rng.uniform(-5, max(w, h) + 5, (40, 2, 2))
            seg[:5, 1] = seg[:5, 0]                        # degenerate (point) segments
            seg[5:10] = np.floor(seg[5:10]) + 0.5          # snapped onto texel centers
            seg_label = rng.integers(0, 3, len(seg))
            results = []
            for use_native in (False, True):
                native.set_override(use_native)
                results.append(edge.segment_distance(seg, seg_label, labels, w, h, reach))
            py, cs = results
            np.testing.assert_array_equal(np.isinf(py), np.isinf(cs))
            fin = np.isfinite(py)
            self.assertTrue(fin.any())
            np.testing.assert_allclose(cs[fin], py[fin], rtol=0, atol=1e-12)

    def test_no_segments(self):
        native.set_override(True)
        out = _mod('paint.edge_ramp').segment_distance(np.zeros((0, 2, 2)), [], np.zeros(12, int), 4, 3, 2.0)
        self.assertTrue(np.isinf(out).all())


class SpecialBrushParityTest(NativeTestCase):
    def setUp(self):
        self.sp = _mod('paint.special')

    def _both(self, fn):
        out = []
        for use_native in (False, True):
            native.set_override(use_native)
            out.append(fn())
        native.set_override(None)
        return out

    def test_stamps_match(self):
        lut = self.sp.smooth_lut()
        rng = np.random.default_rng(3)
        for r in (0, 1, 4, 11):
            centers = [tuple(c) for c in rng.integers(-5, 45, (7, 2))]
            py, cs = self._both(lambda: self.sp.stamps(centers, r, lut, 40, 30))
            for a, b in zip(py, cs):
                np.testing.assert_array_equal(a, b, err_msg=f"r={r}")

    def test_heal_matches(self):
        rng = np.random.default_rng(4)
        for texture in (1.0, 0.4, 0.0):
            xs, ys, _w, _d = self.sp.disk(20, 20, 9, None, 60, 60)
            rx, ry = self.sp.ring(20, 20, 9, 60, 60)
            args = (rng.random((len(xs), 4), dtype=np.float32), rng.random((len(rx), 4), dtype=np.float32),
                    rng.random((len(rx), 4), dtype=np.float32), np.stack((xs, ys), 1), np.stack((rx, ry), 1),
                    texture)
            py, cs = self._both(lambda: self.sp.heal(*args))
            self.assertClose(py, cs, atol=1e-5, msg=f"texture {texture}")

    def _blur(self, base, centers, r, scatter=4.0, samples=4, protect=False, islands=None, opacity=1.0):
        buf = base.copy().reshape(-1)
        h, w = base.shape[:2]
        n = native.noise_blur(buf, w, h, centers, r, self.sp.disk_kernel(r, self.sp.smooth_lut()), scatter,
                              samples, 99, opacity, protect=protect, islands=islands)
        self.assertIsNotNone(n)
        return buf.reshape(h, w, 4)

    def test_noise_blur_footprint_and_clipping(self):
        w, h, r = 40, 30, 6
        base = np.random.default_rng(5).random((h, w, 4), dtype=np.float32)
        out = self._blur(base, [(20, 15)], r)
        xs, ys, wts, _d = self.sp.disk(20, 15, r, self.sp.smooth_lut(), w, h)
        inside = np.zeros((h, w), bool)
        inside[ys[wts > 0], xs[wts > 0]] = True
        changed = np.any(out != base, axis=2)
        self.assertFalse((changed & ~inside).any())              # nothing outside the stamp
        self.assertGreater(changed[inside].mean(), 0.9)
        # Alphalock: transparent pixels untouched, alpha kept
        base[..., 3] = np.where(np.arange(w) < 20, 0.0, 1.0)[None, :]
        out = self._blur(base, [(20, 15)], r, protect=True)
        np.testing.assert_array_equal(out[:, :20], base[:, :20])
        np.testing.assert_array_equal(out[..., 3], base[..., 3])
        # island clipping: label 1 on the right half, the stamp's center on it
        labels = np.where(np.arange(w) >= 20, 1, 0)[None, :].repeat(h, 0).reshape(-1)
        out = self._blur(base, [(22, 15)], r, islands=(labels, [1]))
        np.testing.assert_array_equal(out[:, :20], base[:, :20])
        out = self._blur(base, [(22, 15)], r, islands=(labels, [native.CLIP_SKIP]))
        np.testing.assert_array_equal(out, base)

    def test_noise_blur_statistics(self):
        # a checkerboard blurred with a wide scatter tends to its mean, like the Python version
        w = h = 64
        board = ((np.arange(w)[None, :] + np.arange(h)[:, None]) % 2).astype(np.float32)
        base = np.repeat(board[..., None], 4, axis=2)
        out = self._blur(base, [(32, 32)], 20, scatter=6.0, samples=8)
        xs, ys, wts, _d = self.sp.disk(32, 32, 20, None, w, h)
        core = (wts > 0.99)
        py = self.sp.noise_blur(base, xs[core], ys[core], 6.0, 0.0, np.random.default_rng(1))
        cs = out[ys[core], xs[core]]
        self.assertAlmostEqual(float(cs[:, 0].mean()), float(py[:, 0].mean()), delta=0.03)
        self.assertAlmostEqual(float(cs[:, 0].std()), float(py[:, 0].std()), delta=0.03)
        # a flat image stays flat
        flat = np.full((h, w, 4), 0.25, np.float32)
        np.testing.assert_allclose(self._blur(flat, [(10, 10), (40, 30)], 8), flat, atol=1e-6)


class _Vec:
    """mathutils.Vector stand-in (float64) for running tools/special/particle_sim.py here."""

    __slots__ = ('v',)

    def __init__(self, seq=(0.0, 0.0, 0.0)):
        self.v = np.array([float(c) for c in seq], dtype=np.float64)

    @staticmethod
    def _of(a):
        out = _Vec.__new__(_Vec)
        out.v = a
        return out

    def __add__(self, o): return _Vec._of(self.v + o.v)
    def __sub__(self, o): return _Vec._of(self.v - o.v)
    def __neg__(self): return _Vec._of(-self.v)
    def __mul__(self, s): return _Vec._of(self.v * float(s))
    __rmul__ = __mul__
    def __truediv__(self, s): return _Vec._of(self.v / float(s))
    def __getitem__(self, i): return float(self.v[i])
    def __iter__(self): return iter(self.v.tolist())
    def __len__(self): return 3
    def __eq__(self, o): return isinstance(o, _Vec) and bool(np.all(self.v == o.v))
    def __ne__(self, o): return not self == o
    def dot(self, o): return float(self.v @ o.v)
    def copy(self): return _Vec._of(self.v.copy())

    @property
    def length(self): return float(np.sqrt(self.v @ self.v))

    def normalized(self):
        n = self.length
        return _Vec._of(self.v / n if n > 0 else self.v * 0.0)


def _load_particle_sim():
    import importlib.util
    path = os.path.join(_ADDON_DIR, 'tools', 'special', 'particle_sim.py')
    saved = sys.modules.get('mathutils')
    sys.modules['mathutils'] = types.SimpleNamespace(Vector=_Vec)
    try:
        spec = importlib.util.spec_from_file_location('particle_sim_under_test', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        if saved is None:
            sys.modules.pop('mathutils', None)
        else:
            sys.modules['mathutils'] = saved
    return module


class _FixedRng:
    """rng.normal stand-in replaying pre-drawn rows (the C# sim gets the same rows)."""

    def __init__(self, rows):
        self.rows = list(rows)

    def normal(self, loc, scale, size):
        return self.rows.pop(0)


def _grid(n, size, z=0.0):
    xs = np.linspace(-size / 2, size / 2, n + 1)
    X, Y = np.meshgrid(xs, xs)
    V = np.stack((X, Y, np.full_like(X, z)), -1)
    a, b, c, d = V[:-1, :-1], V[:-1, 1:], V[1:, 1:], V[1:, :-1]
    return np.concatenate((np.stack((a, b, c), 2).reshape(-1, 3, 3), np.stack((a, c, d), 2).reshape(-1, 3, 3)))


def _rot_x(tris, angle):
    c, s = np.cos(angle), np.sin(angle)
    m = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    return tris @ m.T


def _cube(half=1.0):
    q = []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            face = _grid(4, 2 * half, 0.0)
            pts = face.reshape(-1, 3)
            pts = np.roll(pts, axis + 1, axis=1) if axis < 2 else pts
            pts = pts.copy()
            pts[:, axis] = sign * half
            q.append(pts.reshape(-1, 3, 3))
    return np.concatenate(q)


class ParticleParityTest(NativeTestCase):
    def setUp(self):
        self.sim = _load_particle_sim()

    def _run(self, tri_pos, target, view, bounces, n=6, seed=1):
        sim = self.sim
        verts = tri_pos.reshape(-1, 3)
        box = sim.bounds(verts)
        size = box[2]
        gravity = sim.gravity_for(size, _Vec((0, 0, -1)))
        brute = _brute_ray_cast(tri_pos)

        class Bvh:
            @staticmethod
            def ray_cast(o, d, dist):
                loc, nrm, tri, t = brute(np.asarray(list(o)), np.asarray(list(d)), dist)
                if loc is None:
                    return None, None, None, None
                return _Vec(loc), _Vec(nrm), tri, t

        rng = np.random.default_rng(seed)
        pairs = []
        with native.TriangleBVH(tri_pos) as tree:
            for _ in range(n):
                forward = _Vec(view).normalized()
                start = _Vec(target) + _Vec(rng.normal(0, 0.05 * size, 3)) - forward * (0.15 * size)
                vel = (forward + _Vec(rng.normal(0, 0.12, 3))).normalized() * sim.launch_speed(size)
                jitter = rng.normal(0.0, sim.JITTER, (bounces, 3))
                py = sim.fly(Bvh, start, vel, gravity, bounces, box, _FixedRng(jitter))
                cs = sim.fly_native(tree, start, vel, gravity, bounces, box, _FixedRng(jitter[None]))
                self.assertIsNotNone(cs)
                pairs.append((py, cs))
        return pairs, size

    def _compare(self, pairs, size):
        for py, cs in pairs:
            self.assertEqual(py.end, cs.end)
            self.assertEqual(len(py.contacts), len(cs.tris))
            self.assertEqual(len(py.path), len(cs.path))
            self.assertEqual(len(py.hits), len(cs.hits))
            if py.contacts:
                np.testing.assert_allclose(np.array([c[0].v for c in py.contacts]), cs.locs, atol=1e-9 * size)
                np.testing.assert_array_equal([c[1] for c in py.contacts], cs.tris)
                np.testing.assert_allclose([c[2] for c in py.contacts], cs.weights, atol=1e-12)
            np.testing.assert_allclose(np.array([q.v for q in py.path]), cs.path, atol=1e-9 * size)

    def test_ramp(self):
        tris = _rot_x(_grid(8, 6.0), 0.6)
        for bounces in (0, 2):
            pairs, size = self._run(tris, (0, 0, 0), (0, 0.3, -1), bounces)
            self._compare(pairs, size)
            self.assertTrue(all(cs.end == 'OUT' for _py, cs in pairs))
            self.assertTrue(any(len(cs.tris) > 10 for _py, cs in pairs))      # it slid

    def test_box_top_and_edges(self):
        tris = _cube()
        for target, view in (((0.2, 0.1, 1.0), (0, 0.2, -1)), ((0.9, 0.0, 1.0), (0.3, 0, -1))):
            pairs, size = self._run(tris, target, view, 1)
            self._compare(pairs, size)

    def test_step_wall(self):
        floor = _grid(6, 4.0)
        wall = _rot_x(_grid(6, 2.0), np.pi / 2) + (0, 0.5, 1.0)
        tris = np.concatenate((floor, wall))
        pairs, size = self._run(tris, (0, 0.2, 1.2), (0, 1, -0.6), 2)
        self._compare(pairs, size)


class ContactPixelsTest(unittest.TestCase):
    def test_quad_maps_onto_its_uvs(self):
        particles = _mod('tools.special.particles')
        # a quad in XY (2 x 2 units) with UVs 0..1 (second triangle: tiled one tile over)
        tri_pos = np.array([[[0, 0, 0], [2, 0, 0], [2, 2, 0]], [[0, 0, 0], [2, 2, 0], [0, 2, 0]]], float)
        tri_uv = np.array([[[0, 0], [1, 0], [1, 1]], [[1, 0], [2, 1], [1, 1]]], float)
        locs = np.array([[1.5, 0.5, 0], [0.5, 1.5, 0], [2.0, 2.0, 0]])
        px = particles.contact_pixels(tri_pos, tri_uv, locs, np.array([0, 1, 0]), 8, 8)
        np.testing.assert_array_equal(px, [[6, 2], [2, 6], [0, 0]])     # UV 1.0 wraps to 0 (like hit_to_pixel)

    def test_join_streaks(self):
        particles = _mod('tools.special.particles')
        # the impact (weight 1) stays a dot; the two slide contacts (3D step 3 texels) get a line
        out = particles.join_streaks([(0, 0), (4, 0), (4, 3)], [1.0, 0.6, 0.6], [0.0, 4.0, 3.0])
        self.assertEqual(out, [(0, 0, 1.0), (4, 0, 0.6), (4, 1, 0.6), (4, 2, 0.6), (4, 3, 0.6)])
        # far apart for their 3D step: a UV seam, no line
        out = particles.join_streaks([(0, 0), (40, 0)], [0.6, 0.6], [0.0, 2.0])
        self.assertEqual(out, [(0, 0, 0.6), (40, 0, 0.6)])



class StrokeModifierTest(NativeTestCase):
    """``StrokeTool.paint`` with the stroke modifiers: every stamp its own color / strength
    (Bi-Color along the stroke, the spacing pattern), the amount = the tool's M."""

    def stroke(self, mods, modifier=1.0, w=30, h=9, radius=0):
        mods_model = _mod('model.modifiers')
        img = FakeImage(w, h, np.zeros(w * h * 4, dtype=np.float32))
        wm = SimpleNamespace(pixel_painter_circle_falloff='CONSTANT', pixel_painter_modifier=modifier,
                             pixel_painter_mod_scatter=1,
                             pixel_painter_protect_transparent=False, pixel_painter_mask_enabled=False)
        brush = SimpleNamespace(color=(1.0, 0.0, 0.0), secondary_color=(0.0, 0.0, 1.0), blend='MIX')
        context = SimpleNamespace(window_manager=wm, tool_settings=SimpleNamespace(
            image_paint=SimpleNamespace(brush=brush)))

        class Settings:
            get_tool_strength = staticmethod(lambda *a, **k: 1.0)
            get_tool_alpha = staticmethod(lambda *a, **k: 1.0)
            get_tool_modifier = staticmethod(lambda *a, **k: modifier)
            get_tool_size = staticmethod(lambda *a, **k: radius)
            get_tool_spacing = staticmethod(lambda *a, **k: ('FREE', 1))
            get_tool_spacing_constant = staticmethod(lambda *a, **k: False)
            get_tool_jitter = staticmethod(lambda *a, **k: 0)
            get_falloff_curve_sampler = staticmethod(lambda *a, **k: None)
            get_brush_rgb = staticmethod(lambda c: brush.color)
            get_brush_secondary_rgb = staticmethod(lambda c: brush.secondary_color)

            get_tool_mod_value = staticmethod(lambda c, tool, name: mods_model.DEFAULTS.get(name))
            pressure_settings = staticmethod(lambda c, tool: SimpleNamespace())

            @staticmethod
            def get_modifiers(context, amount, primary, secondary, state, tool_id=None):
                return mods_model.Settings(amount=amount, colors=(primary, secondary, (0.5, 0.5, 0.5)), **mods)

        state = {'last_paint_cx': 1, 'last_paint_cy': 4, 'last_paint_mouse': None, 'use_secondary': False,
                 'modifier_distance': 0.0, 'modifier_last': (1, 4)}
        ctx = SimpleNamespace(state=state, cursor=(w - 2, 4), image=img, context=context, settings=Settings(),
                              wm=wm, force_global=False, is_3d=False, edge_mode=False, can_paint=True)
        tool = BRUSHES.CircleBrushTool()
        tool.uses_pen_pressure = False
        pixel_io.begin_stroke(img)
        tool.on_stroke_begin(SimpleNamespace(state=state, img=img, constant=False))
        tool.paint(ctx)
        pixel_io.end_stroke()
        return img.arr.reshape(h, w, 4)

    def test_step_colors_the_stroke(self):
        px = self.stroke({'step': True, 'step_color': (0.0, 0.0, 1.0)})
        self.assertGreater(px[4, 10][2], 0.9)          # the gradient's end: the secondary color
        px = self.stroke({'step': True, 'step_color': (0.0, 0.0, 1.0)}, modifier=0.0)
        self.assertGreater(px[4, 10][0], 0.9)          # M = 0: no step, the primary color

    def test_step_moves_the_tertiary_point_after_a_stroke(self):
        values = dict(_mod('model.modifiers').DEFAULTS, mod_step=True, mod_step_count=4, mod_step_mode='CLIP')
        settings = SimpleNamespace(get_tool_mod_value=lambda c, tool, name: values[name])
        state = {'mod_painted': True, 'pen_tertiary_t': 0.5}
        ctx = SimpleNamespace(state=state, settings=settings, context=None)
        tool = BRUSHES.CircleBrushTool()
        tool._advance_modifiers(ctx)
        self.assertAlmostEqual(state['pen_tertiary_t'], 0.75)       # one step of 1 / 4 on
        self.assertFalse(state['mod_painted'])
        tool._advance_modifiers(ctx)                                 # nothing painted since: stays
        self.assertAlmostEqual(state['pen_tertiary_t'], 0.75)

    def test_edge_color_inside_the_stamps(self):
        px = self.stroke({'edge': True}, radius=3)
        center, rim = px[4, 15], px[1, 15]
        self.assertGreater(center[0], center[2])        # red at the stamps' centers
        self.assertGreater(rim[2], rim[0])              # blue toward their edge

    def test_dither_skips_pixels(self):
        px = self.stroke({'dither': True, 'dither_pattern': 'CHECKER'})
        row = px[4, 3:27, 3]
        self.assertTrue((row > 0.5).any() and (row < 0.5).any())

    def test_pattern_scales_the_strength(self):
        dash = _mod('model.modifiers').PATTERN_PRESETS[3][2]       # on half, off half
        px = self.stroke({'pattern': dash, 'pattern_length': 10, 'pattern_targets': ('strength',)})
        painted = px[4, 2:28, 0] > 0.5
        self.assertTrue(painted.any() and not painted.all())


if __name__ == '__main__':
    unittest.main()
