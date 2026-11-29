"""Icons of the custom brushes (the Brushes / Brush Edit windows): a brush's icon -- its
tool's icon, its pixel icon or one of Blender's tool icons, the last two with the icon's hue /
saturation / brightness adjustment -- and the windows' small icons.
"""

import math

import numpy as np

from ...kit import Rect
from ...kit import draw
from ...kit.theme import mix, with_alpha
from ....model import custom_brushes as cb
from ....utils import blender_icons
from .brushes import BRUSH_PAINTERS
from .menu import thick_line
from .settings import icon_brush, icon_reset

CHECKER = ((0.30, 0.30, 0.30, 1.0), (0.22, 0.22, 0.22, 1.0))

_RUNS = {}          # ((brush id, revision), shift) -> (quads (N, 4) in cells, colors (N, 4)) of a pixel icon
_SHIFTED = {}       # (Blender icon name, shift) -> its vertex colors shifted


def shift_colors(colors, shift):
    """RGBA rows (N, 4, 0..1) with hue turned by ``shift[0]`` degrees and saturation / value
    (``shift[1:]``, -1 .. 1) added -- :func:`model.custom_brushes.shift_color` for arrays."""
    hue, sat, val = shift
    if not (hue or sat or val) or not len(colors):
        return colors
    rgb = np.clip(colors[:, :3], 0.0, 1.0)
    mx, mn = rgb.max(axis=1), rgb.min(axis=1)
    d = mx - mn
    safe = np.where(d > 1e-9, d, 1.0)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    h = np.where(mx == r, ((g - b) / safe) % 6.0, np.where(mx == g, (b - r) / safe + 2.0, (r - g) / safe + 4.0))
    h = np.where(d > 1e-9, h / 6.0, 0.0)
    s = np.where(mx > 1e-9, d / np.where(mx > 1e-9, mx, 1.0), 0.0)
    h = (h + hue / 360.0) % 1.0
    s = np.clip(s + sat, 0.0, 1.0)
    v = np.clip(mx + val, 0.0, 1.0)
    i = np.floor(h * 6.0).astype(int) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p, q, t = v * (1.0 - s), v * (1.0 - s * f), v * (1.0 - s * (1.0 - f))
    choices = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)]
    out = np.array(colors, dtype=np.float32, copy=True)
    for k, (cr, cg, cb_) in enumerate(choices):
        m = i == k
        out[m, 0], out[m, 1], out[m, 2] = cr[m], cg[m], cb_[m]
    return out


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


def _runs_for(key, pixels, shift=(0.0, 0.0, 0.0)):
    key = (key, tuple(shift)) if key is not None else None
    runs = _RUNS.get(key) if key is not None else None
    if runs is None:
        quads, colors = pixel_runs(pixels)
        runs = (quads, shift_colors(colors, shift))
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


def draw_pixels(pixels, rect, alpha=1.0, key=None, shift=(0.0, 0.0, 0.0)):
    """``pixels`` (a ``PixelIcon``) stretched over ``rect``, one quad per run; ``shift``: the
    icon's (hue degrees, saturation, value) adjustment."""
    quads, colors = _runs_for(key, pixels, shift)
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

def draw_blender_icon(name, x, y, size, alpha=1.0, shift=(0.0, 0.0, 0.0)):
    """Blender's tool icon ``name`` centered at ``(x, y)`` (``shift``: hue / saturation /
    value adjustment). False when it cannot be drawn."""
    geometry = blender_icons.geometry(name)
    if geometry is None:
        return False
    coords, colors = geometry
    if any(shift):
        key = (name, tuple(shift))
        if key not in _SHIFTED:
            if len(_SHIFTED) > 64:
                _SHIFTED.clear()
            _SHIFTED[key] = shift_colors(colors, shift)
        colors = _SHIFTED[key]
    verts = np.empty_like(coords)
    verts[:, 0] = x - size * 0.5 + coords[:, 0] * size
    verts[:, 1] = y - size * 0.5 + coords[:, 1] * size
    if alpha < 1.0:
        colors = colors.copy()
        colors[:, 3] *= alpha
    draw.shaded_tris(verts, colors)
    return True


def blender_icon_painter(name_fn, shift_fn=None):
    def paint(dc, x, y, size, alpha):
        shift = shift_fn() if shift_fn is not None else (0.0, 0.0, 0.0)
        if not draw_blender_icon(name_fn(), x, y, size * 1.1, alpha, shift):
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
        shift = cb.icon_adjustment(brush.icon)
        if kind == 'pixels':
            pixels = a.cb_pixels(brush.id)
            if pixels is not None and not pixels.is_empty():
                draw_pixels(pixels, Rect.from_center(x, y, size, size), alpha, key=(brush.id, brush.revision),
                            shift=shift)
                return
        elif kind == 'blender':
            if draw_blender_icon(brush.icon.get('name'), x, y, size * 1.1, alpha, shift):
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


def icon_draw_tools(dc, x, y, size, alpha):
    """Draw with Tools: a brush over a pixel grid."""
    s = size * 0.09
    color = with_alpha(mix(dc.theme.text, dc.theme.accent, 0.4), alpha)
    for dx, dy in ((-2, -2), (-1, -2), (-2, -1), (0, -2)):
        draw.rect(Rect(x + dx * s * 2 - s, y + dy * s * 2 - s, x + dx * s * 2 + s, y + dy * s * 2 + s), color)
    icon_brush(dc, x + size * 0.08, y + size * 0.08, size * 0.85, alpha)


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


def icon_warning(dc, x, y, size, alpha):
    """A warning: a yellow triangle with an exclamation mark."""
    s = size * 0.42
    draw.triangle((x - s, y - s * 0.85), (x + s, y - s * 0.85), (x, y + s * 0.95), (1.0, 0.78, 0.2, alpha))
    dark = (0.12, 0.10, 0.05, alpha)
    lw = max(1.5, size * 0.09)
    draw.polyline([(x, y + s * 0.45), (x, y - s * 0.2)], dark, lw)
    draw.circle(x, y - s * 0.52, lw * 0.6, dark, segments=10)
