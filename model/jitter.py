"""Stroke jitter (pure, no Blender): every stamp of a stroke lands at a random spot within
``radius`` pixels of its place on the path.

The distribution curve says where: x = the distance from the path (0 = on it, 1 = the
radius), y = how likely a stamp lands at that distance, per area -- a flat curve spreads
the stamps evenly over the disc, a falling one keeps most near the path. Anchors are
``(x, y)`` in 0..1, linear in between (the pen menu's curve editor draws the same).

Each tool has its own radius (``pixel_painter_<TOOL>_jitter``) but uses the global one
(``pixel_painter_jitter``) while ``pixel_painter_<TOOL>_use_global_jitter`` is on (the
default); the curve is shared (``pixel_painter_jitter_curve``, text: "x,y;x,y;...").
"""

import math
import random

MAX_RADIUS = 64
SLIDER_MAX = 32               # the sliders' range (soft limit); typed values go up to MAX_RADIUS
DEFAULT_CURVE = ((0.0, 1.0), (1.0, 1.0))
PRESETS = (
    ('EVEN', "Even", ((0.0, 1.0), (1.0, 1.0))),
    ('CENTER', "Center", ((0.0, 1.0), (1.0, 0.0))),
    ('EDGE', "Edge", ((0.0, 0.0), (1.0, 1.0))),
    ('RING', "Ring", ((0.0, 0.0), (0.55, 0.0), (0.8, 1.0), (1.0, 1.0))),
)
_TRIES = 32                   # rejection sampling: tries before a stamp stays on the path


def _clamp01(v):
    return max(0.0, min(1.0, float(v)))


def clean(points):
    """Anchors sorted by x, clamped to 0..1, spanning x = 0 .. 1 (at least two)."""
    pts = sorted((_clamp01(p[0]), _clamp01(p[1])) for p in points)
    if len(pts) < 2:
        return list(DEFAULT_CURVE)
    pts[0] = (0.0, pts[0][1])
    pts[-1] = (1.0, pts[-1][1])
    return pts


def parse(text):
    """Anchors from ``"x,y;x,y"``; the default curve when the text is broken."""
    try:
        pts = [tuple(float(v) for v in part.split(',')[:2]) for part in str(text).split(';') if part.strip()]
        if len(pts) >= 2 and all(len(p) == 2 for p in pts):
            return clean(pts)
    except (TypeError, ValueError):
        pass
    return list(DEFAULT_CURVE)


def format_points(points):
    return ";".join(f"{x:.4f},{y:.4f}" for x, y in clean(points))


DEFAULT_TEXT = format_points(DEFAULT_CURVE)


def evaluate(points, x):
    """The curve's y at ``x`` (linear between anchors)."""
    x = _clamp01(x)
    pts = points
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 if x1 - x0 <= 1e-9 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def offset(points, radius, rng=random):
    """A random ``(dx, dy)`` (whole pixels) within ``radius``, distributed by the curve."""
    if radius <= 0:
        return 0, 0
    for _ in range(_TRIES):
        d = math.sqrt(rng.random())          # uniform over the disc's area
        if rng.random() <= evaluate(points, d):
            angle = rng.random() * math.tau
            return int(round(math.cos(angle) * d * radius)), int(round(math.sin(angle) * d * radius))
    return 0, 0


def jitter_steps(steps, radius, points, width, height, rng=random):
    """``steps`` (pixel positions) each moved by :func:`offset`, kept inside the image."""
    if radius <= 0:
        return list(steps)
    out = []
    for x, y in steps:
        dx, dy = offset(points, radius, rng)
        out.append((min(max(x + dx, 0), width - 1), min(max(y + dy, 0), height - 1)))
    return out


def value_text(radius):
    return f"{int(radius)} px" if radius else "Off"
