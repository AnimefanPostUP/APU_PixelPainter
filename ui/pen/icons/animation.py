"""Icon painters of the Animation window (``ui/pen/windows/animation.py``) and the
animated layers: the window icon (a strip of film frames), play / pause, previous / next
frame, the sprite sheet (N x N tiles)."""

from ...kit import Rect
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve


def _ink(dc, alpha, amount=0.92):
    return with_alpha(dc.theme.text, amount * alpha)


def _s(dc, size, cap=9.0):
    return min(size * 0.3, dc.theme.px(cap))


def paint_animation(dc, x, y, size, alpha):
    """A film strip: a frame with sprocket holes along both edges."""
    s = _s(dc, size)
    ink = _ink(dc, alpha)
    body = Rect(x - s * 1.1, y - s * 0.8, x + s * 1.1, y + s * 0.8)
    draw.rect_outline(body, ink, width=max(1.0, s * 0.16))
    hole = s * 0.22
    for k in range(4):
        hx = body.x0 + s * 0.3 + k * (body.width - s * 0.6) / 3.0
        for hy in (body.y1 - s * 0.22, body.y0 + s * 0.22):
            draw.rect(Rect.from_center(hx, hy, hole, hole), ink)
    draw.rect(Rect(x - s * 0.45, y - s * 0.3, x + s * 0.45, y + s * 0.3), with_alpha(ink, 0.6 * ink[3]))


def icon_play(playing):
    """Play (a triangle) -- pause (two bars) while ``playing()``."""
    def paint(dc, x, y, size, alpha):
        s = _s(dc, size, 10.0)
        ink = _ink(dc, alpha)
        if _resolve(playing, False):
            for dx in (-s * 0.42, s * 0.42):
                draw.rect(Rect.from_center(x + dx, y, s * 0.42, s * 1.5), ink)
            return
        draw.triangle((x - s * 0.6, y - s * 0.8), (x - s * 0.6, y + s * 0.8), (x + s * 0.8, y), ink)
    return paint


def icon_step(direction):
    """Previous (``direction`` -1) / next (1) frame: a bar and a triangle."""
    def paint(dc, x, y, size, alpha):
        s = _s(dc, size)
        ink = _ink(dc, alpha)
        d = 1.0 if direction > 0 else -1.0
        draw.triangle((x - d * s * 0.6, y - s * 0.7), (x - d * s * 0.6, y + s * 0.7), (x + d * s * 0.45, y), ink)
        draw.rect(Rect.from_center(x + d * s * 0.7, y, s * 0.25, s * 1.4), ink)
    return paint


def icon_sheet(tiles=4):
    """An N x N sprite sheet."""
    def paint(dc, x, y, size, alpha):
        s = _s(dc, size)
        ink = _ink(dc, alpha)
        n = max(2, min(4, int(_resolve(tiles, 4) or 4)))
        cell = 2.0 * s / n
        for i in range(n):
            for j in range(n):
                r = Rect(x - s + i * cell, y - s + j * cell, x - s + (i + 1) * cell, y - s + (j + 1) * cell)
                draw.rect(r.expand(-max(0.5, cell * 0.12)), with_alpha(ink, (0.95 if (i + j) % 2 else 0.5) * ink[3]))
    return paint
