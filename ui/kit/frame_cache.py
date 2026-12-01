"""Retained drawing for POST_PIXEL overlays.

An overlay UI is drawn immediate-mode: every redraw of the editor walks the whole
widget tree. The editor redraws far more often than the UI changes (the 3D Viewport
redraws for every cursor move, orbit and paint dab), so :class:`FrameCache` keeps
what the UI drew in a GPU texture the size of the region and, while nothing changed,
shows that again as one textured quad.

The cached picture is drawn again (:meth:`FrameCache.fresh` is False) when

* the host's ``key`` changed (region size, theme, the values the UI shows -- the
  host decides what is cheap enough to compare every frame),
* :meth:`FrameCache.invalidate` / :func:`invalidate_all` was called (events),
* the last picture animated (it called :func:`anim.request_frame` while drawn),
* it is older than :data:`MAX_AGE` -- what the key does not cover is never shown
  stale for longer. When the picture was reused, :func:`settle_due` tells the host
  to redraw once after that time, so a change made between the picture and a reuse
  is not left on screen (an idle UI is not redrawn: nothing was reused).

Blending: shapes drawn with 'ALPHA' onto a cleared (transparent) texture leave
premultiplied colors, so the texture is shown with 'ALPHA_PREMULT'.

Color space: the kit's colors are sRGB. Drawn straight into an editor whose framebuffer
is sRGB (the 3D Viewport's overlays), Blender's shape and text shaders convert them to
linear first (``blender_srgb_to_framebuffer_space``); into the plain offscreen they are
stored as given. The built-in IMAGE shader would then write those sRGB values as linear
ones (the whole UI brighter), so the picture is shown with :func:`_blit_shader`, which
does the same conversion (on the unpremultiplied color). Blender sets its ``srgbTarget``
uniform like it does for its own shaders.
"""

import time
import traceback
import weakref

from . import anim, draw

try:  # pragma: no cover - only unavailable outside Blender
    import gpu
    from mathutils import Matrix
except ImportError:  # pragma: no cover
    gpu = None
    Matrix = None


MAX_AGE = 0.5     # s: a picture older than this is drawn again on the next redraw

_generation = 0
_caches = weakref.WeakSet()


def invalidate_all():
    """Every cache draws again on its next redraw (an event may have changed anything)."""
    global _generation
    _generation += 1


def settle_due():
    """True (once) when a cache reused a picture that is now older than :data:`MAX_AGE`:
    the host should redraw its editor once (the cache then draws a new picture)."""
    due = False
    for cache in list(_caches):
        if cache.take_settle():
            due = True
    return due


_BLIT = {}   # 'shader' / 'batch': the cache's textured quad (see the module docstring)

_BLIT_VERT = """
void main()
{
  uv = texCoord;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
"""

_BLIT_FRAG = """
void main()
{
  vec4 c = texture(image, uv);
  if (srgbTarget != 0 && c.a > 0.0) {
    vec3 s = clamp(c.rgb / c.a, 0.0, 1.0);
    vec3 lin = mix(s / 12.92, pow((s + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), s));
    c.rgb = lin * c.a;
  }
  fragColor = c;
}
"""


def _blit_shader():
    """``(shader, batch)``: a unit quad sampling ``image`` and converting it like Blender's
    UI shaders do for the bound framebuffer (``srgbTarget``, set by Blender)."""
    if 'shader' not in _BLIT:
        from gpu_extras.batch import batch_for_shader
        iface = gpu.types.GPUStageInterfaceInfo("apu_frame_cache_iface")
        iface.smooth('VEC2', "uv")
        info = gpu.types.GPUShaderCreateInfo()
        info.push_constant('MAT4', "ModelViewProjectionMatrix")
        info.push_constant('INT', "srgbTarget")
        info.sampler(0, 'FLOAT_2D', "image")
        info.vertex_in(0, 'VEC2', "pos")
        info.vertex_in(1, 'VEC2', "texCoord")
        info.vertex_out(iface)
        info.fragment_out(0, 'VEC4', "fragColor")
        info.vertex_source(_BLIT_VERT)
        info.fragment_source(_BLIT_FRAG)
        shader = gpu.shader.create_from_info(info)
        coords = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
        _BLIT['shader'] = shader
        _BLIT['batch'] = batch_for_shader(shader, 'TRI_FAN', {'pos': coords, 'texCoord': coords})
    return _BLIT['shader'], _BLIT['batch']


def _ortho(width, height):
    """Region pixel space (0..width, 0..height) to clip space."""
    return Matrix(((2.0 / width, 0.0, 0.0, -1.0),
                   (0.0, 2.0 / height, 0.0, -1.0),
                   (0.0, 0.0, 1.0, 0.0),
                   (0.0, 0.0, 0.0, 1.0)))


class FrameCache:
    """One overlay UI's last drawn picture (see the module docstring)."""

    def __init__(self, clock=time.perf_counter):
        self.clock = clock
        self.enabled = gpu is not None
        self._offscreen = None
        self._size = None
        self._key = None
        self._generation = None
        self._stamp = 0.0
        self._dirty = True
        self._animating = False
        self._settled = True
        self.renders = 0           # statistics: pictures drawn / reused
        self.reuses = 0
        _caches.add(self)

    def invalidate(self):
        self._dirty = True

    def fresh(self, width, height, key):
        """The cached picture can be shown for a region ``width x height`` and ``key``."""
        return (self.enabled and self._offscreen is not None and not self._dirty
                and not self._animating and self._size == (width, height)
                and self._generation == _generation and self._key == key
                and self.clock() - self._stamp < MAX_AGE)

    def show(self):
        """Draw the cached picture again (call only when :meth:`fresh`)."""
        self.reuses += 1
        self._settled = False     # shown in place of a new picture: may be stale (settle_due)
        self._blit()

    def _blit(self):
        width, height = self._size
        texture = self._offscreen.texture_color
        try:
            shader, batch = _blit_shader()
        except Exception:     # no custom shaders: the built-in one (colors may look brighter)
            draw.texture(texture, 0.0, 0.0, width, height, blend='ALPHA_PREMULT')
            return
        draw.flush()
        gpu.state.blend_set('ALPHA_PREMULT')
        try:
            with gpu.matrix.push_pop():
                gpu.matrix.translate((0.0, 0.0))
                gpu.matrix.scale((width, height))
                shader.bind()
                shader.uniform_sampler('image', texture)
                batch.draw(shader)
        finally:
            gpu.state.blend_set('ALPHA')

    def render(self, width, height, key, paint):
        """Draw ``paint()`` (region pixel space) into the cache and show it. Without a GPU,
        or when the offscreen fails, ``paint()`` draws straight into the region."""
        if not self.enabled or width <= 0 or height <= 0:
            paint()
            return
        try:
            if self._offscreen is None or self._size != (width, height):
                self.free()
                self._offscreen = gpu.types.GPUOffScreen(width, height)
                self._size = (width, height)
            requests = anim.frame_requests()
            with self._offscreen.bind():
                gpu.state.active_framebuffer_get().clear(color=(0.0, 0.0, 0.0, 0.0))
                with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
                    gpu.matrix.load_identity()
                    gpu.matrix.load_projection_matrix(_ortho(width, height))
                    try:
                        paint()
                    finally:
                        draw.flush()
                        gpu.state.blend_set('ALPHA')
            self._animating = anim.frame_requests() != requests
        except Exception:
            # No retained drawing then (e.g. no offscreen support): as before, every frame.
            traceback.print_exc()
            self.enabled = False
            self.free()
            paint()
            return
        self._key = key
        self._generation = _generation
        self._stamp = self.clock()
        self._dirty = False
        self._settled = True      # what is shown is up to date
        self.renders += 1
        self._blit()

    def take_settle(self):
        if self._settled or self._offscreen is None or self.clock() - self._stamp < MAX_AGE:
            return False
        self._settled = True
        return True

    def free(self):
        offscreen, self._offscreen = self._offscreen, None
        self._size = None
        self._dirty = True
        if offscreen is not None:
            try:
                offscreen.free()
            except Exception:
                pass
