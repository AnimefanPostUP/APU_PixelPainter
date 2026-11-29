"""Icons of the custom brushes (the Brushes / Brush Edit windows): a brush's icon -- its
tool's icon, its pixel icon or one of Blender's tool icons -- and the windows' small icons.
"""

import math

import numpy as np

from ...kit import Rect
from ...kit import draw
from ...kit.theme import mix, with_alpha
from ....utils import blender_icons
from .brushes import BRUSH_PAINTERS
from .menu import paint_eyedropper, thick_line
from .settings import icon_brush, icon_reset

CHECKER = ((0.30, 0.30, 0.30, 1.0), (0.22, 0.22, 0.22, 1.0))

_RUNS = {}          # (brush id, revision) -> (quads (N, 4) in cells, colors (N, 4)) of a pixel icon


def _ink(dc, alpha, amount=0.92):
    return with_alpha(dc.theme.text, amount * alpha)


# ---- pixel icons ---------------------------------------------------------------------------

def pixel_runs(pixels):
    """A pixel icon as quads: one per run of equal pixels in a row (transparent ones left
    out). ``(quads (N, 4) x0, y0, x1, y1 in cells, colors (N, 4) 0..1 straight alpha)``."""
    size = pixels.size
    rgba = np.frombuffer(bytes(pixels.data), dtype=np.uint8).reshape(size, size, 4)
    quads, colors = [], []
    for y in range(size):
        row = rgba[y]
        x = 0
        while x < size:
            if row[x, 3] == 0:
                x += 1
                continue
            start = x
            color = row[x]
            x += 1
            while x < size and np.array_equal(row[x], color):
                x += 1
            quads.append((start, y, x, y + 1))
            colors.append(color)
    if not quads:
        return np.zeros((0, 4), np.float32), np.zeros((0, 4), np.float32)
    return np.asarray(quads, np.float32), np.asarray(colors, np.float32) / 255.0


def _runs_for(key, pixels):
    runs = _RUNS.get(key) if key is not None else None
    if runs is None:
        runs = pixel_runs(pixels)
        if key is not None:
            if len(_RUNS) > 64:
                _RUNS.clear()
            _RUNS[key] = runs
    return runs


def draw_checker(rect, cells=8, alpha=1.0):
    cw, ch = rect.width / cells, rect.height / cells
    for j in range(cells):
        for i in range(cells):
            c = CHECKER[(i + j) % 2]
            draw.rect(Rect(rect.x0 + i * cw, rect.y0 + j * ch, rect.x0 + (i + 1) * cw, rect.y0 + (j + 1) * ch),
                      (*c[:3], c[3] * alpha))


def draw_pixels(pixels, rect, alpha=1.0, key=None):
    """``pixels`` (a ``PixelIcon``) stretched over ``rect``, one quad per run."""
    quads, colors = _runs_for(key, pixels)
    if not len(quads):
        return
    cell_w, cell_h = rect.width / pixels.size, rect.height / pixels.size
    x0 = rect.x0 + quads[:, 0] * cell_w
    x1 = rect.x0 + quads[:, 2] * cell_w
    y0 = rect.y0 + quads[:, 1] * cell_h
    y1 = rect.y0 + quads[:, 3] * cell_h
    verts = np.stack([np.stack([x0, y0], 1), np.stack([x1, y0], 1), np.stack([x1, y1], 1),
                      np.stack([x0, y0], 1), np.stack([x1, y1], 1), np.stack([x0, y1], 1)], 1).reshape(-1, 2)
    cols = np.repeat(colors, 6, axis=0).copy()
    cols[:, 3] *= alpha
    draw.shaded_tris(verts, cols)


# ---- Blender's tool icons ------------------------------------------------------------------

def draw_blender_icon(name, x, y, size, alpha=1.0):
    """Blender's tool icon ``name`` centered at ``(x, y)``. False when it cannot be drawn."""
    geometry = blender_icons.geometry(name)
    if geometry is None:
        return False
    coords, colors = geometry
    verts = np.empty_like(coords)
    verts[:, 0] = x - size * 0.5 + coords[:, 0] * size
    verts[:, 1] = y - size * 0.5 + coords[:, 1] * size
    if alpha < 1.0:
        colors = colors.copy()
        colors[:, 3] *= alpha
    draw.shaded_tris(verts, colors)
    return True


def blender_icon_painter(name_fn):
    def paint(dc, x, y, size, alpha):
        if not draw_blender_icon(name_fn(), x, y, size * 1.1, alpha):
            icon_brush(dc, x, y, size, alpha)
    return paint


# ---- a brush's icon -------------------------------------------------------------------------

def paint_tool_icon(bar, tool_id, dc, x, y, size, alpha):
    """A tool's own icon: its image, the Special window's painter, else a brush."""
    tool = bar.actions.registry.get(tool_id)
    if tool.icon and bar.icons.draw(tool.tool_id, x, y, size, alpha):
        return
    painter = BRUSH_PAINTERS.get(tool.tool_id)
    if painter is not None:
        painter(bar.actions.colors, caption=False)(dc, x, y, size, alpha)
        return
    icon_brush(dc, x, y, size, alpha)


def paint_brush(bar, brush_id_fn):
    """Painter of the brush ``brush_id_fn()`` (a custom brush or a tool id) as its icon."""
    a = bar.actions

    def paint(dc, x, y, size, alpha):
        brush_id = brush_id_fn()
        if brush_id is None:
            return
        brush = a.cb_brush(brush_id)
        if brush is None:
            paint_tool_icon(bar, brush_id, dc, x, y, size, alpha)
            return
        kind = brush.icon.get('kind')
        if kind == 'pixels':
            pixels = a.cb_pixels(brush.id)
            if pixels is not None and not pixels.is_empty():
                draw_pixels(pixels, Rect.from_center(x, y, size, size), alpha, key=(brush.id, brush.revision))
                return
        elif kind == 'blender':
            if draw_blender_icon(brush.icon.get('name'), x, y, size * 1.1, alpha):
                return
        paint_tool_icon(bar, brush.tool, dc, x, y, size, alpha)
    return paint


# ---- small icons ------------------------------------------------------------------------------

def icon_edit(dc, x, y, size, alpha):
    """A pencil (edit the brush)."""
    s = size * 0.3
    color = _ink(dc, alpha)
    thick_line((x - s * 0.7, y - s * 0.7), (x + s * 0.8, y + s * 0.8), max(1.5, size * 0.11), color)
    draw.triangle((x - s * 1.05, y - s * 1.05), (x - s * 0.55, y - s * 0.85), (x - s * 0.85, y - s * 0.55), color)


def icon_preset(dc, x, y, size, alpha):
    """A brush with a plus (save as a new preset)."""
    icon_brush(dc, x - size * 0.08, y - size * 0.04, size * 0.9, alpha)
    s = size * 0.13
    color = with_alpha(dc.theme.accent, alpha)
    lw = max(1.5, size * 0.07)
    cx, cy = x + size * 0.24, y + size * 0.22
    draw.polyline([(cx - s, cy), (cx + s, cy)], color, lw)
    draw.polyline([(cx, cy - s), (cx, cy + s)], color, lw)


def icon_reset_mark(ignored, changed):
    """The row's reset toggle: the reset arrow (crossed out while the setting is ignored
    by Reset), a dot while the value differs from the saved one."""
    def paint(dc, x, y, size, alpha):
        off = ignored()
        icon_reset(dc, x, y, size, alpha * (0.4 if off else 1.0))
        if off:
            s = size * 0.3
            draw.polyline([(x - s, y - s), (x + s, y + s)], (0.95, 0.35, 0.35, alpha), max(1.5, size * 0.08))
        if changed():
            draw.circle(x + size * 0.3, y + size * 0.28, size * 0.09, with_alpha(dc.theme.accent, alpha), segments=12)
    return paint


def icon_globe(dc, x, y, size, alpha):
    """Shared (global) value: a globe."""
    r = size * 0.28
    color = _ink(dc, alpha, 0.85)
    lw = max(1.0, size * 0.055)
    draw.circle_outline(x, y, r, color, width=lw, segments=28)
    draw.polyline([(x - r, y), (x + r, y)], color, lw)
    pts = [(x + r * 0.45 * math.sin(t), y + r * math.cos(t)) for t in [i * math.pi / 12 for i in range(13)]]
    draw.polyline(pts, color, lw)
    draw.polyline([(2 * x - px, py) for px, py in pts], color, lw)


def icon_pixel_draw(dc, x, y, size, alpha):
    """Draw pixels: a pencil over a few pixels."""
    s = size * 0.09
    color = with_alpha(mix(dc.theme.text, dc.theme.accent, 0.4), alpha)
    for i, (dx, dy) in enumerate(((-2, -2), (-1, -2), (-2, -1))):
        draw.rect(Rect(x + dx * s * 2 - s, y + dy * s * 2 - s, x + dx * s * 2 + s, y + dy * s * 2 + s), color)
    icon_edit(dc, x + size * 0.06, y + size * 0.06, size * 0.8, alpha)


def icon_pixel_erase(dc, x, y, size, alpha):
    """Erase pixels: an eraser block."""
    s = size * 0.2
    color = _ink(dc, alpha)
    pts = [(x - s * 1.4, y - s * 0.2), (x - s * 0.2, y - s * 1.4), (x + s * 1.4, y + s * 0.2), (x + s * 0.2, y + s * 1.4)]
    draw.polyline(pts, color, max(1.5, size * 0.07), closed=True)
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = pts      # the tip: a line across, near the A-B end
    draw.polyline([(ax + (dx - ax) * 0.4, ay + (dy - ay) * 0.4), (bx + (cx - bx) * 0.4, by + (cy - by) * 0.4)],
                  color, max(1.0, size * 0.05))


def icon_pixel_fill(dc, x, y, size, alpha):
    """Flood fill: a bucket with a drop."""
    s = size * 0.2
    color = _ink(dc, alpha)
    draw.polyline([(x - s * 1.2, y + s * 0.2), (x - s * 0.1, y - s * 1.1), (x + s * 1.0, y + s * 0.0),
                   (x - s * 0.1, y + s * 1.2)], color, max(1.5, size * 0.07), closed=True)
    draw.circle(x + s * 1.3, y - s * 0.9, s * 0.35, with_alpha(dc.theme.accent, alpha), segments=12)


def icon_pixel_pick(dc, x, y, size, alpha):
    paint_eyedropper(dc, x, y, size, alpha)


def icon_pixel_clear(dc, x, y, size, alpha):
    """Clear: an empty frame with a cross."""
    s = size * 0.26
    color = _ink(dc, alpha)
    lw = max(1.2, size * 0.06)
    draw.rect_outline(Rect(x - s, y - s, x + s, y + s), color, width=lw)
    draw.polyline([(x - s * 0.5, y - s * 0.5), (x + s * 0.5, y + s * 0.5)], color, lw)
    draw.polyline([(x - s * 0.5, y + s * 0.5), (x + s * 0.5, y - s * 0.5)], color, lw)


def icon_arrow_side(direction):
    """An arrow left (``direction`` < 0) or right."""
    def paint(dc, x, y, size, alpha):
        s = size * 0.24 * (1 if direction > 0 else -1)
        color = _ink(dc, alpha)
        lw = max(1.5, size * 0.08)
        draw.polyline([(x - s, y), (x + s, y)], color, lw)
        draw.polyline([(x + s * 0.2, y + abs(s) * 0.8), (x + s, y), (x + s * 0.2, y - abs(s) * 0.8)], color, lw)
    return paint
