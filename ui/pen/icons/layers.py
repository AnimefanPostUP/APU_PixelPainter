"""Icon painters of the Layers window (``ui/pen/windows/layers.py``): the window icon (a
stack of sheets), visibility, padlock, new / duplicate / up / down, mask, merge."""

import math

from ...kit import Rect
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from .common import ink_color


def _width(dc, size):
    return max(1.0, min(dc.theme.px(1.5), size * 0.08))


def _sheet(cx, cy, w, h):
    """A sheet seen at an angle: a rhombus."""
    return [(cx - w, cy), (cx, cy - h), (cx + w, cy), (cx, cy + h)]


def paint_layers(dc, x, y, size, alpha):
    """Three stacked sheets, the top one filled."""
    w, h = size * 0.36, size * 0.17
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    for i, dy in enumerate((-h * 1.1, 0.0)):
        draw.polyline(_sheet(x, y + dy, w, h), with_alpha(ink, ink[3] * (0.55 + 0.2 * i)), lw, closed=True)
    pts = _sheet(x, y + h * 1.1, w, h)
    draw.triangle(pts[0], pts[1], pts[2], ink)
    draw.triangle(pts[0], pts[2], pts[3], ink)


def icon_visible(shown):
    """An open eye, or a closed one (a lid line with lashes) while hidden."""
    def paint(dc, x, y, size, alpha):
        on = bool(_resolve(shown, True))
        w, h = size * 0.34, size * 0.2
        ink = ink_color(dc, alpha, 0.92 if on else 0.5)
        lw = _width(dc, size)
        top = [(x - w + 2 * w * i / 16, y + h * math.sin(math.pi * i / 16)) for i in range(17)]
        bottom = [(px, y - (py - y)) for px, py in top]
        if on:
            draw.polyline(top, ink, lw)
            draw.polyline(bottom, ink, lw)
            draw.circle(x, y, h * 0.7, ink, segments=16)
        else:
            draw.polyline(bottom, ink, lw)
            for f in (-0.55, 0.0, 0.55):
                bx = x + w * f
                by = y - h * math.sin(math.pi * (f + 1.0) * 0.5)
                draw.polyline([(bx, by), (bx + w * f * 0.25, by - h * 0.6)], ink, lw)
    return paint


def icon_padlock(locked):
    """A padlock; the shackle lifts (one leg free) while unlocked."""
    def paint(dc, x, y, size, alpha):
        on = bool(_resolve(locked, False))
        ink = ink_color(dc, alpha, 0.95 if on else 0.5)
        lw = _width(dc, size)
        bw, bh = size * 0.36, size * 0.26
        body = Rect(x - bw * 0.5, y - bh * 0.75, x + bw * 0.5, y + bh * 0.25)
        draw.rect(body, ink)
        sr = bw * 0.3
        lift = 0.0 if on else size * 0.08
        top = body.y1 + lift + sr * 0.6
        draw.arc(x, top, sr, 0.0, math.pi, ink, width=lw, segments=12)
        draw.polyline([(x - sr, top), (x - sr, body.y1 + lift)], ink, lw)
        draw.polyline([(x + sr, top), (x + sr, body.y1)], ink, lw)
    return paint


def icon_plus(dc, x, y, size, alpha):
    s = size * 0.28
    ink = ink_color(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.4)
    draw.polyline([(x - s, y), (x + s, y)], ink, lw)
    draw.polyline([(x, y - s), (x, y + s)], ink, lw)


def icon_duplicate(dc, x, y, size, alpha):
    s = size * 0.2
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    draw.rect_outline(Rect(x - s * 1.4, y - s * 1.4, x + s * 0.6, y + s * 0.6), with_alpha(ink, ink[3] * 0.6), lw)
    draw.rect(Rect(x - s * 0.6, y - s * 0.6, x + s * 1.4, y + s * 1.4), ink)


def icon_move(direction):
    """An arrow up (``direction`` > 0) or down."""
    def paint(dc, x, y, size, alpha):
        s = size * 0.26 * (1 if direction > 0 else -1)
        ink = ink_color(dc, alpha)
        draw.triangle((x, y + s), (x - abs(s), y), (x + abs(s), y), ink)
        draw.rect(Rect(x - abs(s) * 0.35, min(y, y - s * 0.9), x + abs(s) * 0.35, max(y, y - s * 0.9)), ink)
    return paint


def icon_mask(dc, x, y, size, alpha):
    """A layer mask: a square, half dark, with a white circle."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    draw.rect(Rect(x - s, y - s, x + s, y + s), with_alpha((0.1, 0.1, 0.1, 1.0), alpha))
    draw.rect_outline(Rect(x - s, y - s, x + s, y + s), ink, _width(dc, size))
    draw.circle(x, y, s * 0.55, ink, segments=20)


def icon_model_mask(dc, x, y, size, alpha):
    """A model mask: a dark square with a white triangle (faces) in it."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    draw.rect(Rect(x - s, y - s, x + s, y + s), with_alpha((0.1, 0.1, 0.1, 1.0), alpha))
    draw.rect_outline(Rect(x - s, y - s, x + s, y + s), ink, _width(dc, size))
    draw.triangle((x - s * 0.6, y - s * 0.5), (x + s * 0.6, y - s * 0.5), (x, y + s * 0.6), ink)


def icon_merge_down(dc, x, y, size, alpha):
    """Two sheets with an arrow from the upper into the lower one."""
    w, h = size * 0.32, size * 0.13
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    pts = _sheet(x, y - h * 1.5, w, h)
    draw.triangle(pts[0], pts[1], pts[2], ink)
    draw.triangle(pts[0], pts[2], pts[3], ink)
    draw.polyline(_sheet(x, y + h * 1.6, w, h), with_alpha(ink, ink[3] * 0.6), lw, closed=True)
    draw.polyline([(x, y + h * 1.2), (x, y - h * 0.2)], ink, lw)


def icon_trash(dc, x, y, size, alpha):
    s = size * 0.22
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    draw.rect(Rect(x - s * 1.1, y + s * 0.85, x + s * 1.1, y + s * 1.1), ink)
    draw.rect_outline(Rect(x - s * 0.85, y - s * 1.2, x + s * 0.85, y + s * 0.7), ink, lw)
    for f in (-0.35, 0.35):
        draw.polyline([(x + s * f, y - s * 0.9), (x + s * f, y + s * 0.4)], ink, lw)


def icon_check(dc, x, y, size, alpha):
    """A check mark (finish: apply the layers)."""
    s = size * 0.28
    ink = ink_color(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.3)
    draw.polyline([(x - s, y), (x - s * 0.3, y - s * 0.7), (x + s, y + s * 0.7)], ink, lw)


def icon_image(dc, x, y, size, alpha):
    """A picture: a frame with a mountain and a sun (an existing image)."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    draw.rect_outline(Rect(x - s, y - s * 0.8, x + s, y + s * 0.8), ink, lw)
    draw.triangle((x - s * 0.8, y - s * 0.6), (x - s * 0.15, y + s * 0.3), (x + s * 0.5, y - s * 0.6), ink)
    draw.circle(x + s * 0.45, y + s * 0.35, s * 0.18, ink, segments=12)


def icon_group(dc, x, y, size, alpha):
    """A folder: a group of layers."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    lw = _width(dc, size)
    draw.rect(Rect(x - s, y + s * 0.55, x - s * 0.1, y + s * 0.8), ink)
    draw.rect_outline(Rect(x - s, y - s * 0.75, x + s, y + s * 0.55), ink, lw)
    draw.rect(Rect(x - s, y - s * 0.75, x + s, y + s * 0.15), with_alpha(ink, ink[3] * 0.45))


def icon_fx(dc, x, y, size, alpha):
    """An FX layer: a wand with sparkles."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.3)
    draw.polyline([(x - s, y - s), (x + s * 0.3, y + s * 0.3)], ink, lw)
    for cx, cy, r in ((x + s * 0.6, y + s * 0.6, s * 0.32), (x - s * 0.35, y + s * 0.75, s * 0.2),
                      (x + s * 0.85, y - s * 0.25, s * 0.18)):
        draw.polyline([(cx - r, cy), (cx + r, cy)], ink, lw * 0.8)
        draw.polyline([(cx, cy - r), (cx, cy + r)], ink, lw * 0.8)


def icon_disclosure(expanded):
    """A group's open / closed arrow (pointing down while its layers are listed)."""
    def paint(dc, x, y, size, alpha):
        s = size * 0.22
        ink = ink_color(dc, alpha, 0.9)
        if _resolve(expanded, True):
            draw.triangle((x - s, y + s * 0.5), (x + s, y + s * 0.5), (x, y - s * 0.7), ink)
        else:
            draw.triangle((x - s * 0.5, y + s), (x - s * 0.5, y - s), (x + s * 0.7, y), ink)
    return paint


def _fx_color(dc, x, y, s, ink, lw):
    """Color: three overlapping drops of paint."""
    for k, (dx, dy) in enumerate(((-0.45, -0.3), (0.45, -0.3), (0.0, 0.4))):
        draw.circle_outline(x + dx * s, y + dy * s, s * 0.55, ink, lw, segments=20)


def _fx_tone(dc, x, y, s, ink, lw):
    """Tone: a circle, half filled (light / dark)."""
    draw.circle_outline(x, y, s * 0.9, ink, lw, segments=28)
    draw.sector(x, y, s * 0.9, math.pi * 0.5, math.pi * 1.5, ink, segments=14)


def _fx_pixel(dc, x, y, s, ink, lw):
    """Pixel Art: a 2 x 2 checker of pixels."""
    h = s * 0.85
    draw.rect(Rect(x - h, y, x, y + h), ink)
    draw.rect(Rect(x, y - h, x + h, y), ink)
    draw.rect_outline(Rect(x - h, y - h, x + h, y + h), ink, lw)


def _fx_detail(dc, x, y, s, ink, lw):
    """Detail: a dot fading into rings (blur / sharpen / grain)."""
    draw.circle(x, y, s * 0.3, ink, segments=14)
    draw.circle_outline(x, y, s * 0.6, with_alpha(ink, ink[3] * 0.7), lw, segments=24)
    draw.circle_outline(x, y, s * 0.92, with_alpha(ink, ink[3] * 0.4), lw, segments=28)


def _fx_edges(dc, x, y, s, ink, lw):
    """Edges: a shape with its outline and shadow."""
    h = s * 0.6
    draw.rect(Rect(x - h + s * 0.3, y - h - s * 0.3, x + h + s * 0.3, y + h - s * 0.3), with_alpha(ink, ink[3] * 0.4))
    draw.rect_outline(Rect(x - h, y - h, x + h, y + h), ink, lw * 1.3)


_FX_GLYPHS = {'COLOR': _fx_color, 'TONE': _fx_tone, 'PIXEL': _fx_pixel, 'DETAIL': _fx_detail, 'EDGES': _fx_edges}


def icon_fx_category(category):
    """The icon of an FX category (``model/layer_fx.CATEGORIES``; a callable: read when drawn);
    an unknown one: the FX wand."""
    def paint(dc, x, y, size, alpha):
        glyph = _FX_GLYPHS.get(_resolve(category, ''))
        if glyph is None:
            icon_fx(dc, x, y, size, alpha)
            return
        glyph(dc, x, y, size * 0.32, ink_color(dc, alpha), _width(dc, size))
    return paint


def icon_hook(dc, x, y, size, alpha):
    """A hook: the FX hangs on the layer below."""
    s = size * 0.3
    ink = ink_color(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.2)
    pts = [(x + s * 0.4, y + s)] + [(x + s * 0.4 - s * 0.55 * (1 - math.cos(math.pi * k / 8)),
                                     y - s * 0.4 - s * 0.55 * math.sin(math.pi * k / 8)) for k in range(9)]
    draw.polyline(pts, ink, lw)
    draw.triangle((x - s * 0.7, y - s * 0.4), (x - s * 0.95, y + s * 0.05), (x - s * 0.45, y + s * 0.05), ink)
