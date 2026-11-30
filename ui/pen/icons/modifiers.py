"""Icons of the Modifiers window (``ui/pen/windows/modifiers.py``): the window's own icon,
one per modifier, and :func:`with_on_dot` (grayed out while off, a green dot while on)."""

import math

from ...kit import Rect
from ...kit import draw
from ...kit.theme import with_alpha
from ...kit.widget import _resolve
from .common import glyph_size, ink_color

ON_DOT = (0.45, 0.90, 0.50)               # a modifier that is on: a dot on its icon


def paint_modifiers(dc, x, y, size, alpha):
    """The Modifiers window: stamps along a path, getting lighter."""
    s = glyph_size(dc, size)
    for k in range(4):
        px = x - s + k * s * 0.66
        py = y + math.sin(k * 1.3) * s * 0.45
        draw.circle(px, py, s * 0.32, with_alpha(dc.theme.text, (0.95 - k * 0.2) * alpha), segments=12)


def paint_pattern(dc, x, y, size, alpha):
    """Pattern: dashes of falling height along a line."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    for k, h in enumerate((1.0, 0.45, 1.0, 0.45)):
        px = x - s + k * s * 0.66
        draw.rect(Rect(px - s * 0.16, y - s * 0.6, px + s * 0.16, y - s * 0.6 + s * 1.2 * h), ink)


def paint_fade(dc, x, y, size, alpha):
    """Fade: a stroke thin -> thick -> thin."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    draw.triangle((x - s * 1.1, y), (x, y + s * 0.6), (x, y - s * 0.6), ink)
    draw.triangle((x + s * 1.1, y), (x, y + s * 0.6), (x, y - s * 0.6), with_alpha(ink, 0.55 * ink[3]))


def paint_speed(dc, x, y, size, alpha):
    """By Speed: a dot with speed lines behind it."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    draw.circle(x + s * 0.5, y, s * 0.45, ink, segments=16)
    for k, dy in enumerate((-0.45, 0.0, 0.45)):
        draw.polyline([(x - s * 1.1 + k * s * 0.15, y + dy * s), (x - s * 0.1, y + dy * s)], ink,
                      max(1.0, dc.theme.px(1.2)))


def paint_dither(dc, x, y, size, alpha):
    """Dither: a checker of pixels."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    cell = s * 0.5
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                x0, y0 = x - s + i * cell, y - s + j * cell
                draw.rect(Rect(x0, y0, x0 + cell, y0 + cell), ink)


def paint_edge(colors):
    """Edge Color: a stamp in the primary color, its rim in the secondary."""
    def paint(dc, x, y, size, alpha):
        s = glyph_size(dc, size)
        primary, secondary = colors()
        draw.circle(x, y, s, (*secondary[:3], alpha), segments=24)
        draw.circle(x, y, s * 0.55, (*primary[:3], alpha), segments=20)
    return paint


def paint_step(dc, x, y, size, alpha):
    """Step: stairs."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    pts = [(x - s, y - s * 0.8)]
    for k in range(3):
        pts += [(x - s + k * s * 0.66, y - s * 0.8 + (k + 1) * s * 0.53),
                (x - s + (k + 1) * s * 0.66, y - s * 0.8 + (k + 1) * s * 0.53)]
    draw.polyline(pts, ink, max(1.0, dc.theme.px(1.5)))


def paint_palette_cycle(dc, x, y, size, alpha):
    """Palette: four color cells in a row."""
    s = glyph_size(dc, size)
    for k, rgb in enumerate(((0.9, 0.3, 0.3), (0.95, 0.8, 0.3), (0.35, 0.8, 0.45), (0.35, 0.55, 0.95))):
        x0 = x - s + k * s * 0.5
        draw.rect(Rect(x0, y - s * 0.45, x0 + s * 0.46, y + s * 0.45), (*rgb, alpha))


def paint_random(dc, x, y, size, alpha):
    """Random: a die."""
    s, ink = glyph_size(dc, size), ink_color(dc, alpha)
    draw.rect_outline(Rect(x - s * 0.8, y - s * 0.8, x + s * 0.8, y + s * 0.8), ink, width=max(1.0, s * 0.15))
    for dx, dy in ((-0.4, 0.4), (0.0, 0.0), (0.4, -0.4)):
        draw.circle(x + dx * s, y + dy * s, s * 0.14, ink, segments=10)


OFF_ALPHA = 0.4                           # the icon of a modifier that is off: grayed out


def with_on_dot(painter, on):
    """``painter`` -- grayed out while ``on()`` is false -- and, while it is true, a small
    green dot in its top-right corner (``on`` None: always on, no dot)."""
    def paint(dc, x, y, size, alpha):
        lit = on is None or bool(_resolve(on, False))
        painter(dc, x, y, size, alpha if lit else alpha * OFF_ALPHA)
        if on is not None and lit:
            r = dc.theme.px(3.0)
            draw.circle(x + size * 0.36, y + size * 0.36, r, (*ON_DOT, alpha), segments=12)
    return paint
