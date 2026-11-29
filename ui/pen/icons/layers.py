"""Icon painters of the Layers window (``ui/pen/windows/layers.py``): the window icon (a
stack of sheets), visibility, padlock, new / duplicate / up / down, mask, merge."""

import math

from ...kit import Rect
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve


def _ink(dc, alpha, amount=0.92):
    return with_alpha(dc.theme.text, amount * alpha)


def _width(dc, size):
    return max(1.0, min(dc.theme.px(1.5), size * 0.08))


def _sheet(cx, cy, w, h):
    """A sheet seen at an angle: a rhombus."""
    return [(cx - w, cy), (cx, cy - h), (cx + w, cy), (cx, cy + h)]


def paint_layers(dc, x, y, size, alpha):
    """Three stacked sheets, the top one filled."""
    w, h = size * 0.36, size * 0.17
    ink = _ink(dc, alpha)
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
        ink = _ink(dc, alpha, 0.92 if on else 0.5)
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
        ink = _ink(dc, alpha, 0.95 if on else 0.5)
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
    ink = _ink(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.4)
    draw.polyline([(x - s, y), (x + s, y)], ink, lw)
    draw.polyline([(x, y - s), (x, y + s)], ink, lw)


def icon_duplicate(dc, x, y, size, alpha):
    s = size * 0.2
    ink = _ink(dc, alpha)
    lw = _width(dc, size)
    draw.rect_outline(Rect(x - s * 1.4, y - s * 1.4, x + s * 0.6, y + s * 0.6), with_alpha(ink, ink[3] * 0.6), lw)
    draw.rect(Rect(x - s * 0.6, y - s * 0.6, x + s * 1.4, y + s * 1.4), ink)


def icon_move(direction):
    """An arrow up (``direction`` > 0) or down."""
    def paint(dc, x, y, size, alpha):
        s = size * 0.26 * (1 if direction > 0 else -1)
        ink = _ink(dc, alpha)
        draw.triangle((x, y + s), (x - abs(s), y), (x + abs(s), y), ink)
        draw.rect(Rect(x - abs(s) * 0.35, min(y, y - s * 0.9), x + abs(s) * 0.35, max(y, y - s * 0.9)), ink)
    return paint


def icon_mask(dc, x, y, size, alpha):
    """A layer mask: a square, half dark, with a white circle."""
    s = size * 0.3
    ink = _ink(dc, alpha)
    draw.rect(Rect(x - s, y - s, x + s, y + s), with_alpha((0.1, 0.1, 0.1, 1.0), alpha))
    draw.rect_outline(Rect(x - s, y - s, x + s, y + s), ink, _width(dc, size))
    draw.circle(x, y, s * 0.55, ink, segments=20)


def icon_merge_down(dc, x, y, size, alpha):
    """Two sheets with an arrow from the upper into the lower one."""
    w, h = size * 0.32, size * 0.13
    ink = _ink(dc, alpha)
    lw = _width(dc, size)
    pts = _sheet(x, y - h * 1.5, w, h)
    draw.triangle(pts[0], pts[1], pts[2], ink)
    draw.triangle(pts[0], pts[2], pts[3], ink)
    draw.polyline(_sheet(x, y + h * 1.6, w, h), with_alpha(ink, ink[3] * 0.6), lw, closed=True)
    draw.polyline([(x, y + h * 1.2), (x, y - h * 0.2)], ink, lw)


def icon_trash(dc, x, y, size, alpha):
    s = size * 0.22
    ink = _ink(dc, alpha)
    lw = _width(dc, size)
    draw.rect(Rect(x - s * 1.1, y + s * 0.85, x + s * 1.1, y + s * 1.1), ink)
    draw.rect_outline(Rect(x - s * 0.85, y - s * 1.2, x + s * 0.85, y + s * 0.7), ink, lw)
    for f in (-0.35, 0.35):
        draw.polyline([(x + s * f, y - s * 0.9), (x + s * f, y + s * 0.4)], ink, lw)


def icon_dots(dc, x, y, size, alpha):
    """'...': three dots in a row (a menu of more actions)."""
    ink = _ink(dc, alpha)
    r = max(1.2, size * 0.055)
    for f in (-1.0, 0.0, 1.0):
        draw.circle(x + f * size * 0.2, y, r, ink, segments=12)


def icon_check(dc, x, y, size, alpha):
    """A check mark (finish: apply the layers)."""
    s = size * 0.28
    ink = _ink(dc, alpha)
    lw = max(1.5, _width(dc, size) * 1.3)
    draw.polyline([(x - s, y), (x - s * 0.3, y - s * 0.7), (x + s, y + s * 0.7)], ink, lw)


def icon_image(dc, x, y, size, alpha):
    """A picture: a frame with a mountain and a sun (an existing image)."""
    s = size * 0.3
    ink = _ink(dc, alpha)
    lw = _width(dc, size)
    draw.rect_outline(Rect(x - s, y - s * 0.8, x + s, y + s * 0.8), ink, lw)
    draw.triangle((x - s * 0.8, y - s * 0.6), (x - s * 0.15, y + s * 0.3), (x + s * 0.5, y - s * 0.6), ink)
    draw.circle(x + s * 0.45, y + s * 0.35, s * 0.18, ink, segments=12)
