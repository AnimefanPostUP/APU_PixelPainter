"""Small GPU drawing primitives shared by the canvas overlays (POST_PIXEL, screen space).

``draw_uniform`` / ``draw_sector`` draw with the GPU state the caller set (an
``overlay_state()`` block: alpha blending, no depth test); the ``draw_*`` helpers that
draw one thing set that state themselves.
"""

import math
from contextlib import contextmanager

import gpu
import gpu_extras.batch
import numpy as np

from ..utils import blender_utils


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

@contextmanager
def overlay_state(line_width=None):
    """Alpha blending, no depth test (and ``line_width``) inside the block; Blender's
    defaults after it."""
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('NONE')
    if line_width is not None:
        gpu.state.line_width_set(line_width)
    try:
        yield
    finally:
        gpu.state.blend_set('NONE')
        gpu.state.depth_test_set('LESS_EQUAL')
        if line_width is not None:
            gpu.state.line_width_set(1.0)


def draw_uniform(prim, vertices, color):
    """``vertices`` as ``prim`` ('LINES', 'LINE_STRIP', 'TRIS', 'TRI_FAN') in one color."""
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = gpu_extras.batch.batch_for_shader(shader, prim, {"pos": vertices})
    shader.uniform_float("color", color)
    batch.draw(shader)


def arc_points(cx, cy, radius, a0=0.0, a1=math.tau, steps=40):
    """``steps + 1`` points on the circle from angle ``a0`` to ``a1`` (radians)."""
    return [(cx + radius * math.cos(a0 + (a1 - a0) * i / steps), cy + radius * math.sin(a0 + (a1 - a0) * i / steps))
            for i in range(steps + 1)]


def draw_sector(cx, cy, radius, color, a0=0.0, a1=math.tau, steps=40):
    """A filled circle (or the pie slice ``a0`` .. ``a1``)."""
    draw_uniform('TRI_FAN', [(cx, cy), *arc_points(cx, cy, radius, a0, a1, steps)], color)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

def draw_lines(vertices, color):
    with overlay_state(line_width=1.5):
        draw_uniform('LINES', vertices, color)


def view_to_region_affine(v2d):
    """``(ox, oy, sx, sy)``: region = (ox + u * sx, oy + v * sy) for view ``(u, v)``.
    ``View2D.view_to_region`` is affine, so two calls replace one per vertex."""
    x0, y0 = v2d.view_to_region(0.0, 0.0, clip=False)
    x1, y1 = v2d.view_to_region(1.0, 1.0, clip=False)
    return x0, y0, x1 - x0, y1 - y0


def segments_to_screen_verts(segments, v2d, w, h, offset_x=0.0, offset_y=0.0):
    """``(E, 2, 2)`` image-space segments -> ``(2E, 2)`` float32 region vertices (rounded)."""
    ox, oy, sx, sy = view_to_region_affine(v2d)
    pts = np.asarray(segments, dtype=np.float64).reshape(-1, 2)
    out = np.empty_like(pts)
    out[:, 0] = ox + (pts[:, 0] + offset_x) * (sx / w)
    out[:, 1] = oy + (pts[:, 1] + offset_y) * (sy / h)
    return np.round(out).astype(np.float32)


def draw_precision_pixel_guide(context, px, py, color=(1.0, 1.0, 1.0, 0.85)):
    """Draw thin corner brackets for one image pixel.

    The middle 60% of each edge is intentionally omitted so only corner hints
    remain, making the exact pixel bounds easier to read without visual clutter.
    """
    space, img = blender_utils.get_space_img(context)
    if not space or not img:
        return

    w, h = img.size
    if w == 0 or h == 0:
        return

    _, v2d = blender_utils.get_window_region_and_v2d(context.area)
    if not v2d:
        return

    x0 = px / w
    y0 = py / h
    x1 = (px + 1) / w
    y1 = (py + 1) / h

    # Draw only 20% at each side of an edge: 40% visible, 60% omitted.
    t = 0.2
    sx0, sy0 = v2d.view_to_region(x0, y0)
    sx1, sy1 = v2d.view_to_region(x1, y1)
    if sx0 is None or sy0 is None or sx1 is None or sy1 is None:
        return

    # Screen-space rectangle corners (not rounded to keep sub-pixel smoothness).
    left = min(sx0, sx1)
    right = max(sx0, sx1)
    bot = min(sy0, sy1)
    top = max(sy0, sy1)

    dx = right - left
    dy = top - bot
    hx = dx * t
    hy = dy * t

    verts = [
        # Bottom edge corners
        (left, bot), (left + hx, bot),
        (right - hx, bot), (right, bot),
        # Top edge corners
        (left, top), (left + hx, top),
        (right - hx, top), (right, top),
        # Left edge corners
        (left, bot), (left, bot + hy),
        (left, top - hy), (left, top),
        # Right edge corners
        (right, bot), (right, bot + hy),
        (right, top - hy), (right, top),
    ]

    with overlay_state(line_width=1.0):
        draw_uniform('LINES', verts, color)


def draw_wide_circle_outline(cx, cy, radius, rgba, width=2.0, steps=60):
    """A circle outline ``width`` px wide (draws with the caller's GPU state)."""
    pts = arc_points(cx, cy, radius, steps=max(8, int(steps)))
    gpu.state.line_width_set(width)
    draw_uniform('LINES', [p for a, b in zip(pts, pts[1:]) for p in (a, b)], rgba)


def draw_filled_circle(cx, cy, radius, color, segments=40):
    with overlay_state():
        draw_sector(cx, cy, radius, color, steps=segments)


def draw_circle_outline(cx, cy, radius, color, segments=40):
    with overlay_state(line_width=1.5):
        draw_uniform('LINE_STRIP', arc_points(cx, cy, radius, steps=segments), color)


def draw_fill(vertices, color):
    with overlay_state():
        draw_uniform('TRI_FAN', vertices, color)


