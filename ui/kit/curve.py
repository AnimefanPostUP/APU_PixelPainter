"""CurveEditor: edit a 0..1 -> 0..1 curve of anchors by pen (press / drag / release only).

Right of the curve box sits a *tray* (``tray=True``, the default): the *dot well* on top
and the *trash* field at the bottom. Modes (``mode``: value or callable):

* ``'EDIT'``  press an anchor and drag it (the end anchors stay at x = 0 / 1, inner
  anchors between their neighbours; outside the box they stay on its edge). Drag a new
  dot out of the dot well into the box: it is inserted between the two anchors around
  it (it follows the pen until lifted; lifted outside the box, nothing is added). Drag
  an inner anchor onto the trash to delete it (dragged off again before lifting, it
  comes back). Any other mode name than ``'DRAW'`` counts as ``'EDIT'``.
* ``'DRAW'``  draw the curve freehand; on release the stroke is turned into
  anchors (:func:`stroke_to_curve`). The tray is dimmed.

Anchors may carry extra items after ``(x, y)`` (e.g. a handle type); they are kept
on anchors that are not edited. ``points()`` returns the anchors ``[(x, y), ...]``; ``on_change(points)`` gets
every edit (sorted by x). ``sample(t)`` (optional callable, or a callable
returning one) draws the real curve -- e.g. the host's smoothed curve -- else
straight lines between anchors are drawn. ESC / right click while dragging
restores the anchors from before the press.
"""

import math

from . import draw
from .geometry import Rect
from .theme import mix, with_alpha
from .widget import Widget, _resolve


MIN_GAP = 0.01        # minimum x distance between anchors
DANGER = (0.85, 0.22, 0.22, 1.0)   # the trash


def _clamp01(v):
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v


def simplify(points, tolerance):
    """Ramer-Douglas-Peucker: drop points closer than ``tolerance`` to the simplified line."""
    if len(points) < 3:
        return list(points)
    (x0, y0), (x1, y1) = points[0], points[-1]
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1e-9
    worst, index = 0.0, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        d = abs(dy * (px - x0) - dx * (py - y0)) / length
        if d > worst:
            worst, index = d, i
    if worst <= tolerance:
        return [points[0], points[-1]]
    return simplify(points[:index + 1], tolerance)[:-1] + simplify(points[index:], tolerance)


def stroke_to_curve(stroke, bins=48, tolerance=0.02, max_points=12):
    """Anchors for a freehand ``stroke`` (``[(x, y), ...]`` in 0..1): the stroke is
    read as y over x (later strokes over the same x win in each bin), gaps and the
    ends are filled, then simplified to at most ``max_points`` anchors spanning
    x = 0 .. 1. None when the stroke spans too little x."""
    if len(stroke) < 2:
        return None
    pts = [(_clamp01(x), _clamp01(y)) for x, y in stroke]
    if max(p[0] for p in pts) - min(p[0] for p in pts) < 0.05:
        return None
    # Densify so fast strokes still hit every bin.
    dense = [pts[0]]
    step = 0.5 / bins
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        n = max(1, int(abs(bx - ax) / step))
        dense += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(1, n + 1)]
    values = [None] * bins
    for x, y in dense:
        values[min(bins - 1, int(x * bins))] = y
    known = [i for i, v in enumerate(values) if v is not None]
    for i in range(bins):
        if values[i] is not None:
            continue
        lower = max((k for k in known if k < i), default=None)
        upper = min((k for k in known if k > i), default=None)
        if lower is None:
            values[i] = values[upper]
        elif upper is None:
            values[i] = values[lower]
        else:
            t = (i - lower) / (upper - lower)
            values[i] = values[lower] + (values[upper] - values[lower]) * t
    line = [(0.0, values[0])] + [((i + 0.5) / bins, v) for i, v in enumerate(values)] + [(1.0, values[-1])]
    while True:
        result = simplify(line, tolerance)
        if len(result) <= max_points:
            return [(round(x, 4), round(y, 4)) for x, y in result]
        tolerance *= 1.5


def insert_anchor(points, x, y):
    """``(points, index)`` with an anchor added at ``(x, y)`` between the ends
    (x kept ``MIN_GAP`` from its neighbours); index None when there is no room."""
    pts = sorted(points)
    x, y = _clamp01(x), _clamp01(y)
    for i in range(1, len(pts)):
        lo, hi = pts[i - 1][0] + MIN_GAP, pts[i][0] - MIN_GAP
        if pts[i - 1][0] <= x <= pts[i][0]:
            if lo > hi:
                return pts, None
            pts.insert(i, (min(max(x, lo), hi), y))
            return pts, i
    return pts, None


def move_anchor(points, index, x, y):
    """Anchor ``index`` moved to ``(x, y)``: ends keep their x, inner ones stay between neighbours."""
    pts = list(points)
    y = _clamp01(y)
    if index == 0 or index == len(pts) - 1:
        x = pts[index][0]
    else:
        x = min(max(x, pts[index - 1][0] + MIN_GAP), pts[index + 1][0] - MIN_GAP)
    pts[index] = (x, y)
    return pts


class CurveEditor(Widget):
    interactive = True
    draggable = True

    def __init__(self, points, on_change, *, sample=None, mode='EDIT', size=(200.0, 140.0),
                 padding=8.0, hit=12.0, tray=True, tray_width=28.0, tray_gap=4.0, curve_color=None,
                 **kwargs):
        super().__init__(**kwargs)
        self.points = points
        self.on_change = on_change
        self.sample = sample
        self.mode = mode
        self.size = size                  # the whole widget (box and tray), unscaled px
        self.padding = padding
        self.hit = hit                    # unscaled px: pick radius around anchors
        self.tray = tray
        self.tray_width = tray_width
        self.tray_gap = tray_gap
        self.curve_color = curve_color
        self._scale = 1.0
        self._original = None             # anchors before the press (cancel)
        self._edit = None                 # anchors while dragging
        self._active = None               # index of the dragged anchor
        self._removed = False             # the dragged anchor is over the trash (deleted)
        self._new = None                  # (x, y) of a dot dragged out of the well
        self._stroke = None               # DRAW: unit-space points

    # ---- geometry -------------------------------------------------------------------

    def measure(self, theme):
        self._scale = theme.scale
        return theme.px(self.size[0]), theme.px(self.size[1])

    def current_mode(self):
        return 'DRAW' if _resolve(self.mode, 'EDIT') == 'DRAW' else 'EDIT'

    @property
    def plot(self):
        """The curve's background (left of the tray)."""
        r = self.rect
        if not self.tray:
            return r
        return Rect(r.x0, r.y0, r.x1 - (self.tray_width + self.tray_gap) * self._scale, r.y1)

    @property
    def box(self):
        """The 0..1 area (inside the padding)."""
        pad = self.padding * self._scale
        r = self.plot
        return Rect(r.x0 + pad, r.y0 + pad, r.x1 - pad, r.y1 - pad)

    @property
    def well(self):
        """The dot well (top of the tray), or None without a tray."""
        if not self.tray:
            return None
        r = self.rect
        w = self.tray_width * self._scale
        return Rect(r.x1 - w, r.y1 - w, r.x1, r.y1)

    @property
    def trash(self):
        """The trash field (bottom of the tray), or None without a tray."""
        if not self.tray:
            return None
        r = self.rect
        w = self.tray_width * self._scale
        return Rect(r.x1 - w, r.y0, r.x1, r.y0 + max(w * 1.3, r.height * 0.45))

    def to_unit(self, x, y):
        b = self.box
        return (x - b.x0) / max(1.0, b.width), (y - b.y0) / max(1.0, b.height)

    def to_screen(self, u, v):
        b = self.box
        return b.x0 + u * b.width, b.y0 + v * b.height

    def _anchors(self):
        if self._edit is not None:
            return self._edit
        try:
            pts = sorted(tuple(p) for p in (_resolve(self.points, []) or []))
        except TypeError:
            pts = []
        return pts or [(0.0, 1.0), (1.0, 0.0)]

    def anchor_at(self, x, y):
        """Index of the anchor within the pick radius of ``(x, y)`` (nearest), or None."""
        best, index = self.hit * self._scale, None
        for i, p in enumerate(self._anchors()):
            sx, sy = self.to_screen(p[0], p[1])
            d = math.hypot(sx - x, sy - y)
            if d <= best:
                best, index = d, i
        return index

    def _in_box(self, x, y):
        return self.box.expand(self.hit * 0.5 * self._scale).contains(x, y)

    def _over_trash(self, x, y):
        trash = self.trash
        return trash is not None and trash.expand(self.hit * 0.5 * self._scale).contains(x, y)

    # ---- dragging ---------------------------------------------------------------------

    def _commit(self, pts):
        if self.on_change is not None:
            self.on_change(sorted(pts))

    def drag_begin(self, x, y):
        self._original = list(self._anchors())
        self._removed = False
        if self.current_mode() == 'DRAW':
            if self.tray and not self.plot.contains(x, y):
                self._original = None     # the dimmed tray does nothing
                return
            self._stroke = [self.to_unit(x, y)]
            return
        self._edit = list(self._original)
        well = self.well
        if well is not None and well.contains(x, y):
            self._new = (x, y)
            self._active = None
            return
        self._active = self.anchor_at(x, y)

    def drag_update(self, x, y):
        if self._stroke is not None:
            self._stroke.append(self.to_unit(x, y))
            return
        if self._new is not None:
            self._new = (x, y)
            inserted = self._active is not None
            if self._in_box(x, y):
                self._edit, self._active = insert_anchor(self._original, *self.to_unit(x, y))
                if self._active is not None:
                    self._commit(self._edit)
                    return
            self._edit, self._active = list(self._original), None
            if inserted:                  # dragged out of the box again: not added
                self._commit(self._original)
            return
        if self._active is None:
            return
        inner = 0 < self._active < len(self._edit) - 1
        self._removed = inner and self._over_trash(x, y)
        if not self._removed:
            self._edit = move_anchor(self._edit, self._active, *self.to_unit(x, y))
        committed = list(self._edit)
        if self._removed:
            del committed[self._active]
        self._commit(committed)

    def drag_end(self, x, y, cancelled=False):
        if cancelled:
            if self._original is not None:
                self._commit(self._original)
        elif self._stroke is not None:
            self._stroke.append(self.to_unit(x, y))
            curve = stroke_to_curve(self._stroke)
            if curve is not None:
                self._commit(curve)
        self._original = self._edit = self._active = self._stroke = self._new = None
        self._removed = False

    # ---- drawing ----------------------------------------------------------------------

    def _sampler(self):
        sample = self.sample
        if callable(sample):
            try:
                inner = sample()
            except TypeError:
                return sample          # sample(t) itself
            except Exception:
                return None
            return inner if callable(inner) else None
        return None

    def _draw_tray(self, dc):
        theme = dc.theme
        alpha = dc.alpha * (1.0 if self.current_mode() == 'EDIT' else 0.3)
        dragging = self._active is not None and self._new is None and self._edit is not None
        inner = dragging and 0 < self._active < len(self._edit) - 1
        radius = theme.px(5.0)
        # The dot well: a dot with a plus on a plate (lit while a new dot is dragged).
        well = self.well
        plate = mix(theme.surface_dark, theme.accent, 0.35) if self._new is not None else theme.surface_dark
        draw.rounded_rect(well, radius, with_alpha(plate, alpha), rim=theme.edge_for(plate, alpha))
        dot = theme.px(5.0)
        draw.circle(well.cx, well.cy, dot, with_alpha(theme.text, alpha), segments=16)
        draw.circle_outline(well.cx, well.cy, dot, (0.0, 0.0, 0.0, 0.7 * alpha), width=1.0)
        plus, ink, width = dot * 0.55, (0.1, 0.1, 0.1, alpha), max(1.0, theme.px(1.2))
        draw.polyline([(well.cx - plus, well.cy), (well.cx + plus, well.cy)], ink, width)
        draw.polyline([(well.cx, well.cy - plus), (well.cx, well.cy + plus)], ink, width)
        # The trash: outlined while an anchor could be dropped there, red while one is over it.
        trash = self.trash
        fill = mix(theme.surface_dark, DANGER, 0.75 if self._removed else (0.3 if inner else 0.12))
        draw.rounded_rect(trash, radius, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if inner:
            draw.rounded_rect_outline(trash, radius, with_alpha(DANGER, alpha), width=theme.px(1.5))
        s = min(trash.width, trash.height) * 0.22
        cx, cy = trash.cx, trash.cy
        glyph = with_alpha(mix(theme.text, DANGER, 0.35), alpha)
        lift = s * 0.35 if inner else 0.0     # the lid opens
        draw.rect(Rect(cx - s * 0.7, cy - s, cx + s * 0.7, cy + s * 0.55), glyph)
        draw.rect(Rect(cx - s, cy + s * 0.7 + lift, cx + s, cy + s * 0.9 + lift), glyph)
        draw.rect(Rect(cx - s * 0.3, cy + s * 0.9 + lift, cx + s * 0.3, cy + s * 1.1 + lift), glyph)

    def draw_self(self, dc):
        theme = dc.theme
        alpha = dc.alpha
        r, b = self.plot, self.box
        draw.rect(r, with_alpha(theme.surface_dark, alpha))
        grid = with_alpha(theme.border, 0.6 * alpha)
        for i in range(1, 4):
            gx = b.x0 + b.width * i / 4.0
            gy = b.y0 + b.height * i / 4.0
            draw.polyline([(gx, b.y0), (gx, b.y1)], grid, 1.0)
            draw.polyline([(b.x0, gy), (b.x1, gy)], grid, 1.0)
        draw.rect_outline(b, with_alpha(theme.border, alpha), width=1.0)
        if self.tray:
            self._draw_tray(dc)

        color = with_alpha(self.curve_color or theme.accent_light, alpha)
        anchors = self._anchors()
        sampler = None if self._edit is not None else self._sampler()
        line = None
        if sampler is not None:
            steps = 48
            try:
                line = [self.to_screen(i / steps, _clamp01(float(sampler(i / steps)))) for i in range(steps + 1)]
            except Exception:
                line = None
        if line is None:
            shown = [p for i, p in enumerate(anchors) if not (self._removed and i == self._active)]
            line = [self.to_screen(p[0], p[1]) for p in shown]
        draw.polyline(line, color, max(1.0, theme.px(2.0)))

        if self._stroke:
            draw.polyline([self.to_screen(_clamp01(u), _clamp01(v)) for u, v in self._stroke],
                          with_alpha(theme.accent, alpha), max(1.0, theme.px(2.5)))
            return
        dot = theme.px(4.0)
        for i, p in enumerate(anchors):
            if i == self._active and self._removed:
                continue                  # in the trash (it lights up instead)
            sx, sy = self.to_screen(p[0], p[1])
            active = i == self._active
            draw.circle(sx, sy, dot * (1.3 if active else 1.0),
                        with_alpha(theme.accent if active else theme.text, alpha), segments=16)
            draw.circle_outline(sx, sy, dot * (1.3 if active else 1.0), (0.0, 0.0, 0.0, 0.7 * alpha), width=1.0)
        if self._new is not None and self._active is None:   # the new dot, outside the box
            nx, ny = self._new
            draw.circle(nx, ny, dot * 1.3, with_alpha(theme.accent, 0.85 * alpha), segments=16)
            draw.circle_outline(nx, ny, dot * 1.3, (0.0, 0.0, 0.0, 0.7 * alpha), width=1.0)
