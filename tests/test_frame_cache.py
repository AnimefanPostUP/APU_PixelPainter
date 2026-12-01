"""Unit tests for retained overlay drawing (ui/kit/frame_cache.py): when the cached
picture is reused and when it is drawn again (fake GPU, fake clock).

    python -m unittest discover -s tests -v
"""

import contextlib
import importlib
import os
import sys
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

frame_cache = importlib.import_module(f'{_PACKAGE}.ui.kit.frame_cache')
anim = importlib.import_module(f'{_PACKAGE}.ui.kit.anim')


class _Offscreen:
    def __init__(self, width, height):
        self.size = (width, height)
        self.texture_color = object()
        self.freed = False

    def bind(self):
        return contextlib.nullcontext()

    def free(self):
        self.freed = True


class _Any:
    def __getattr__(self, _name):
        return lambda *a, **k: _Any()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_gpu():
    gpu = types.SimpleNamespace(types=types.SimpleNamespace(GPUOffScreen=_Offscreen),
                                state=_Any(), matrix=_Any())
    return gpu


class FrameCacheTest(unittest.TestCase):
    def setUp(self):
        self._saved = (frame_cache.gpu, frame_cache.Matrix, frame_cache.draw.texture)
        frame_cache.gpu = _fake_gpu()
        frame_cache.Matrix = lambda rows: rows
        self.blits = []
        frame_cache.draw.texture = lambda tex, x, y, w, h, **kw: self.blits.append((tex, w, h, kw))
        self.now = 100.0
        self.cache = frame_cache.FrameCache(clock=lambda: self.now)
        self.cache.enabled = True
        self.paints = 0

    def tearDown(self):
        frame_cache.gpu, frame_cache.Matrix, frame_cache.draw.texture = self._saved
        frame_cache.settle_due()   # leave no settle pending for other tests

    def paint(self):
        self.paints += 1

    def frame(self, key='k', size=(800, 600)):
        """One redraw as a host does it: reuse when fresh, else draw anew."""
        if self.cache.fresh(*size, key):
            self.cache.show()
        else:
            self.cache.render(*size, key, self.paint)

    def test_unchanged_frames_reuse_the_picture(self):
        for _ in range(5):
            self.frame()
        self.assertEqual(self.paints, 1)
        self.assertEqual(len(self.blits), 5)
        self.assertEqual(self.blits[-1][3].get('blend'), 'ALPHA_PREMULT')

    def test_key_size_and_invalidation_redraw(self):
        self.frame()
        self.frame(key='other')
        self.assertEqual(self.paints, 2)
        self.frame(key='other', size=(900, 600))
        self.assertEqual(self.paints, 3)
        self.cache.invalidate()
        self.frame(key='other', size=(900, 600))
        self.assertEqual(self.paints, 4)
        frame_cache.invalidate_all()
        self.frame(key='other', size=(900, 600))
        self.assertEqual(self.paints, 5)
        self.frame(key='other', size=(900, 600))
        self.assertEqual(self.paints, 5)

    def test_animation_keeps_drawing_until_it_ends(self):
        def animated():
            self.paints += 1
            anim.request_frame()
        self.cache.render(800, 600, 'k', animated)
        self.assertFalse(self.cache.fresh(800, 600, 'k'))
        self.cache.render(800, 600, 'k', self.paint)    # the animation ended
        self.assertTrue(self.cache.fresh(800, 600, 'k'))
        anim.take_frame_request()

    def test_old_picture_is_drawn_again(self):
        self.frame()
        self.now += frame_cache.MAX_AGE + 0.01
        self.frame()
        self.assertEqual(self.paints, 2)

    def test_settle_only_after_a_reuse(self):
        self.frame()
        self.now += frame_cache.MAX_AGE + 0.01
        self.assertFalse(frame_cache.settle_due(), "nothing reused: what is shown is current")
        self.frame()                                    # drawn again (old)
        self.now += 0.1
        self.frame()                                    # reused: may be stale
        self.assertFalse(frame_cache.settle_due(), "not old yet")
        self.now += frame_cache.MAX_AGE
        self.assertTrue(frame_cache.settle_due())
        self.assertFalse(frame_cache.settle_due(), "once")

    def test_offscreen_failure_draws_directly_from_then_on(self):
        def broken(width, height):
            raise RuntimeError("no offscreen")
        frame_cache.gpu.types.GPUOffScreen = broken
        cache = frame_cache.FrameCache(clock=lambda: self.now)
        cache.enabled = True
        import io
        from contextlib import redirect_stderr
        with redirect_stderr(io.StringIO()):
            cache.render(800, 600, 'k', self.paint)
        self.assertEqual(self.paints, 1)
        self.assertFalse(cache.enabled)
        self.assertFalse(cache.fresh(800, 600, 'k'))
        cache.render(800, 600, 'k', self.paint)
        self.assertEqual(self.paints, 2)
        self.assertEqual(self.blits, [])

    def test_resize_frees_the_old_offscreen(self):
        self.frame()
        first = self.cache._offscreen
        self.frame(size=(1000, 600))
        self.assertTrue(first.freed)
        self.assertEqual(self.cache._offscreen.size, (1000, 600))


if __name__ == '__main__':
    unittest.main()
