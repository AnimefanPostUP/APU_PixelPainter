"""The color selector's layouts (:class:`ColorShape` variants: Sheet, Square, Wheel, Triangle):
how each lays out and draws the color field and value bar, and maps a swipe to a color;
plus the small drawing helpers they share with the selector."""

import math

from . import draw
from .color_models import HSL, clamp01, from_tone_weights, to_rgb, tone_weights
from .geometry import Rect
from .theme import with_alpha

H, S, T = 0, 1, 2          # channel indices: hue, saturation, tone (value / lightness)
# A tap at the far end of a hue axis: the same red as 0, but the marker stays at that end
# (0 would put it back at the start).
HUE_END = 1.0 - 1e-6


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------

def _rgba(model, color, alpha):
    return (*to_rgb(model, color), alpha)


def _pure(model, h, alpha):
    """The fully saturated hue ``h`` (the hue ring / bar color)."""
    return _rgba(model, (h, 1.0, 0.5 if model == HSL else 1.0), alpha)


CAPSULE = 1e9             # corner radius of the bars: half their thickness (round ends)
SHEET_ROUND = 6.0         # corner radius of the sheet / square, unscaled px


def _grid(rect, color_at, cols, rows, radius=CAPSULE, key=None):
    """``rect`` filled with ``color_at(fx, fy)`` (fractions 0..1), interpolated on a grid,
    corners rounded by ``radius`` screen px (default: a capsule -- the bars). ``key``: what
    ``color_at`` depends on (memoizes the mesh, see :func:`draw.rounded_grid`)."""
    draw.rounded_grid(rect, radius, color_at, cols, rows, key=key)


def _outline(r, grabbed, alpha, theme, radius=CAPSULE):
    if grabbed:
        grow = theme.px(2.0)
        draw.rounded_rect_outline(r.expand(grow), radius + grow, with_alpha(theme.accent_light, alpha),
                                  width=theme.px(1.5))
    else:
        draw.rounded_rect_outline(r, radius, with_alpha(theme.border, alpha), width=theme.px(1.0))


def _double_line(points, alpha, theme):
    """Handle stroke: black under white, readable on any color."""
    for width, color in ((3.0, (0.0, 0.0, 0.0, 0.9)), (1.5, (1.0, 1.0, 1.0, 1.0))):
        draw.polyline(points, with_alpha(color, alpha), theme.px(width))


def _handle_v(r, f, alpha, theme):
    y = r.y0 + f * r.height
    ext = theme.px(3.0)
    _double_line([(r.x0 - ext, y), (r.x1 + ext, y)], alpha, theme)


def _handle_h(r, f, alpha, theme):
    x = r.x0 + f * r.width
    ext = theme.px(3.0)
    _double_line([(x, r.y0 - ext), (x, r.y1 + ext)], alpha, theme)


def _tick_v(r, f, color, theme):
    y = r.y0 + f * r.height
    draw.polyline([(r.x0 - theme.px(6.0), y), (r.x0 - theme.px(2.0), y)], color, theme.px(2.0))


def _tick_h(r, f, color, theme):
    x = r.x0 + f * r.width
    draw.polyline([(x, r.y0 - theme.px(6.0)), (x, r.y0 - theme.px(2.0))], color, theme.px(2.0))


def _cross(x, y, color, theme):
    arm = theme.px(4.0)
    draw.polyline([(x - arm, y), (x + arm, y)], color, theme.px(1.5))
    draw.polyline([(x, y - arm), (x, y + arm)], color, theme.px(1.5))


def _cursor(x, y, rgba, grabbed, alpha, theme):
    r = theme.px(6.0 if grabbed else 5.0)
    draw.circle(x, y, r, rgba)
    draw.circle_outline(x, y, r, (0.0, 0.0, 0.0, 0.9 * alpha), width=theme.px(3.0))
    draw.circle_outline(x, y, r, (1.0, 1.0, 1.0, alpha), width=theme.px(1.5))


def _faint(alpha):
    return (1.0, 1.0, 1.0, 0.55 * alpha)


def _wrap_angle(a):
    return (a + math.pi) % math.tau - math.pi


def _closest_on_segment(p, a, b):
    abx, aby = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / max(1e-12, abx * abx + aby * aby)
    t = clamp01(t)
    return a[0] + abx * t, a[1] + aby * t


# ---------------------------------------------------------------------------
# Layout variants
# ---------------------------------------------------------------------------

class ColorShape:
    """The main area of a :class:`ColorSelector`: how hue / saturation / tone map
    onto the screen. Colors are tuples in the selector's ``model``.

    Subclasses define the parts (name -> Rect, used for hit-testing and the
    grab highlight) and, per part, a relative ``swipe`` and an absolute ``tap``.
    """

    id = ''
    main = None            # the 2D part that can follow the pointer (hover hosts)
    hover_bars = ()        # bars that follow the pointer too (hover hosts): their channel only
    free_channel = None    # the channel the main part does not set (wheel over the main part)
    part_channels = {}     # 1D part -> channel index it sets (wheel over that part)

    def __init__(self, selector):
        self.sel = selector
        self.parts = {}

    @property
    def model(self):
        return self.sel.model

    def _px(self, theme, value):
        """Unscaled px -> screen px, including the selector's fit-to-width factor."""
        return theme.px(value) * self.sel.fit_factor

    def natural_size(self):
        """Unscaled (w, h). Default: the sheet's width and a square-ish height."""
        sel = self.sel
        return sel.area[0] + 2.0 * (sel.bar + sel.gap), sel.area[1] * 1.35

    def arrange(self, rect, theme):
        """Lay the parts out in ``rect``; returns ``self.parts``."""
        raise NotImplementedError

    def part_at(self, x, y):
        raise NotImplementedError

    def follows(self, x, y):
        """Whether the pointer at ``x``/``y`` is over the main part (hover selection)."""
        return self.part_at(x, y) == self.main and self.parts[self.main].contains(x, y)

    def near_main(self, x, y, margin):
        """Whether ``x``/``y`` lies within ``margin`` screen px of the main part."""
        r = self.parts[self.main]
        dx = max(r.x0 - x, 0.0, x - r.x1)
        dy = max(r.y0 - y, 0.0, y - r.y1)
        return math.hypot(dx, dy) <= margin

    def main_point(self, color):
        """Screen point of ``color`` on the main part."""
        raise NotImplementedError

    def channel_of(self, part):
        """Channel the mouse wheel changes over ``part`` (the free one over the main part)."""
        return self.part_channels.get(part, self.free_channel)

    def begin(self, part, color, x, y):
        """Drag state for a press on ``part`` (passed back to ``swipe``)."""
        return {}

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        """``color`` after the pointer moved by ``dx``/``dy`` (now at ``x``/``y``)."""
        return color

    def tap(self, part, x, y, color):
        """``color`` with ``part`` set to the spot under ``x``/``y``."""
        return color

    def draw(self, dc, color, grabbed, original):
        raise NotImplementedError


class SheetShape(ColorShape):
    """[T] [ hue -> / tone ^ sheet ] [S]  over  [ hue bar ]  (the classic ColorPad)."""

    id = 'SHEET'
    SHEET, HUE, VALUE, SATURATION = 'SHEET', 'HUE', 'VALUE', 'SATURATION'
    main = SHEET
    free_channel = S
    part_channels = {HUE: H, VALUE: T, SATURATION: S}

    def main_point(self, color):
        sheet = self.parts[self.SHEET]
        return sheet.x0 + color[H] * sheet.width, sheet.y0 + color[T] * sheet.height

    def natural_size(self):
        sel = self.sel
        return sel.area[0] + 2.0 * (sel.bar + sel.gap), sel.area[1] + sel.gap + sel.bar

    def arrange(self, rect, theme):
        bar, gap = self._px(theme, self.sel.bar), self._px(theme, self.sel.gap)
        sheet = Rect(rect.x0 + bar + gap, rect.y0 + bar + gap, rect.x1 - bar - gap, rect.y1)
        self.parts = {
            self.SHEET: sheet,
            self.HUE: Rect(sheet.x0, rect.y0, sheet.x1, rect.y0 + bar),
            self.VALUE: Rect(rect.x0, sheet.y0, rect.x0 + bar, sheet.y1),
            self.SATURATION: Rect(rect.x1 - bar, sheet.y0, rect.x1, sheet.y1),
        }
        return self.parts

    def part_at(self, x, y):
        """Nearest part, so gaps and corners count."""
        sheet, hue = self.parts[self.SHEET], self.parts[self.HUE]
        if y < sheet.y0 - (sheet.y0 - hue.y1) * 0.5:
            return self.HUE
        if x < sheet.x0:
            return self.VALUE
        if x > sheet.x1:
            return self.SATURATION
        return self.SHEET

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        h, s, t = color
        sheet = self.parts[self.SHEET]
        hue_px = max(1.0, (self.parts[self.HUE] if part == self.HUE else sheet).width)
        val_px = max(1.0, sheet.height)
        if part in (self.SHEET, self.HUE):
            h = (h + dx * gain / hue_px) % 1.0
        if part in (self.SHEET, self.VALUE):
            t = clamp01(t + dy * gain / val_px)
        if part == self.SATURATION:
            s = clamp01(s + dy * gain / val_px)
        return h, s, t

    def tap(self, part, x, y, color):
        h, s, t = color
        r = self.parts[part]
        fx = clamp01((x - r.x0) / max(1.0, r.width))
        fy = clamp01((y - r.y0) / max(1.0, r.height))
        hue = min(fx, HUE_END)
        if part == self.SHEET:
            return hue, s, fy
        if part == self.HUE:
            return hue, s, t
        if part == self.VALUE:
            return h, s, fy
        return h, fy, t

    def draw(self, dc, color, grabbed, original):
        theme, alpha, model = dc.theme, dc.alpha, self.model
        h, s, t = color
        p = self.parts
        sheet, hue, val, sat = p[self.SHEET], p[self.HUE], p[self.VALUE], p[self.SATURATION]
        corner = self._px(theme, SHEET_ROUND)
        _grid(sheet, lambda fx, fy: _rgba(model, (fx, s, fy), alpha), 24, 8, corner, key=('hs', model, s, alpha))
        _grid(hue, lambda fx, fy: _pure(model, fx, alpha), 24, 1, key=('hue_x', model, alpha))
        _grid(val, lambda fx, fy: _rgba(model, (h, s, fy), alpha), 1, 8, key=('t_y', model, h, s, alpha))
        _grid(sat, lambda fx, fy: _rgba(model, (h, fy, t), alpha), 1, 8, key=('s_y', model, h, t, alpha))
        for part, r in p.items():
            _outline(r, part == grabbed, alpha, theme, corner if part == self.SHEET else CAPSULE)

        if original is not None:
            oh, os_, ot = original
            faint = _faint(alpha)
            _cross(sheet.x0 + oh * sheet.width, sheet.y0 + ot * sheet.height, faint, theme)
            _tick_h(hue, oh, faint, theme)
            _tick_v(val, ot, faint, theme)
            _tick_v(sat, os_, faint, theme)

        _handle_h(hue, h, alpha, theme)
        _handle_v(val, t, alpha, theme)
        _handle_v(sat, s, alpha, theme)
        _cursor(sheet.x0 + h * sheet.width, sheet.y0 + t * sheet.height, _rgba(model, color, alpha),
                grabbed == self.SHEET, alpha, theme)


class QuickSheetShape(ColorShape):
    """[ thin saturation bar ]  over  [ hue -> / tone ^ sheet ]: a quick layout for hover hosts
    (the E menu's Quick mode; not among :data:`LAYOUTS`). Hovering the sheet picks hue and tone,
    hovering the bar picks the saturation; the gap between them leaves room past the sheet's top
    (the follow margin), so the brightest tones stay easy to reach. A host may loop the hue (its
    pointer wrapped around the sheet's left / right end)."""

    id = 'QUICK_SHEET'
    SHEET, SATURATION = 'SHEET', 'SATURATION'
    main = SHEET
    hover_bars = (SATURATION,)
    free_channel = S
    part_channels = {SATURATION: S}
    BAR_SCALE = 0.5        # the saturation bar: half as thick as the other layouts' bars

    def main_point(self, color):
        sheet = self.parts[self.SHEET]
        return sheet.x0 + color[H] * sheet.width, sheet.y0 + color[T] * sheet.height

    def natural_size(self):
        sel = self.sel
        return sel.area[0], sel.area[1] + sel.gap + sel.bar * self.BAR_SCALE

    def arrange(self, rect, theme):
        bar = self._px(theme, self.sel.bar * self.BAR_SCALE)
        gap = self._px(theme, self.sel.gap)
        self.parts = {
            self.SHEET: Rect(rect.x0, rect.y0, rect.x1, rect.y1 - bar - gap),
            self.SATURATION: Rect(rect.x0, rect.y1 - bar, rect.x1, rect.y1),
        }
        return self.parts

    def part_at(self, x, y):
        sheet, sat = self.parts[self.SHEET], self.parts[self.SATURATION]
        return self.SATURATION if y > (sheet.y1 + sat.y0) * 0.5 else self.SHEET

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        h, s, t = color
        sheet = self.parts[self.SHEET]
        if part == self.SATURATION:
            return h, clamp01(s + dx * gain / max(1.0, self.parts[self.SATURATION].width)), t
        return (h + dx * gain / max(1.0, sheet.width)) % 1.0, s, clamp01(t + dy * gain / max(1.0, sheet.height))

    def tap(self, part, x, y, color):
        h, s, t = color
        r = self.parts[part]
        fx = clamp01((x - r.x0) / max(1.0, r.width))
        if part == self.SATURATION:
            return h, fx, t
        return min(fx, HUE_END), s, clamp01((y - r.y0) / max(1.0, r.height))

    def draw(self, dc, color, grabbed, original):
        theme, alpha, model = dc.theme, dc.alpha, self.model
        h, s, t = color
        sheet, sat = self.parts[self.SHEET], self.parts[self.SATURATION]
        corner = self._px(theme, SHEET_ROUND)
        _grid(sheet, lambda fx, fy: _rgba(model, (fx, s, fy), alpha), 24, 8, corner, key=('hs', model, s, alpha))
        _grid(sat, lambda fx, fy: _rgba(model, (h, fx, t), alpha), 12, 1, key=('s_x', model, h, t, alpha))
        _outline(sheet, grabbed == self.SHEET, alpha, theme, corner)
        _outline(sat, grabbed == self.SATURATION, alpha, theme)
        if original is not None:
            oh, os_, ot = original
            faint = _faint(alpha)
            _cross(sheet.x0 + oh * sheet.width, sheet.y0 + ot * sheet.height, faint, theme)
            _tick_h(sat, os_, faint, theme)
        _handle_h(sat, s, alpha, theme)
        _cursor(sheet.x0 + h * sheet.width, sheet.y0 + t * sheet.height, _rgba(model, color, alpha),
                grabbed == self.SHEET, alpha, theme)


class SquareShape(ColorShape):
    """[ saturation -> / tone ^ square ] [hue bar]"""

    id = 'SQUARE'
    SQUARE, HUE = 'SQUARE', 'HUE'
    main = SQUARE
    free_channel = H
    part_channels = {HUE: H}

    def main_point(self, color):
        square = self.parts[self.SQUARE]
        return square.x0 + color[S] * square.width, square.y0 + color[T] * square.height

    def arrange(self, rect, theme):
        bar, gap = self._px(theme, self.sel.bar), self._px(theme, self.sel.gap)
        side = max(1.0, min(rect.height, rect.width - gap - bar))
        x0 = rect.cx - (side + gap + bar) * 0.5
        y0 = rect.cy - side * 0.5
        square = Rect(x0, y0, x0 + side, y0 + side)
        self.parts = {
            self.SQUARE: square,
            self.HUE: Rect(square.x1 + gap, y0, square.x1 + gap + bar, y0 + side),
        }
        return self.parts

    def part_at(self, x, y):
        square, hue = self.parts[self.SQUARE], self.parts[self.HUE]
        return self.HUE if x > (square.x1 + hue.x0) * 0.5 else self.SQUARE

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        h, s, t = color
        r = self.parts[part]
        if part == self.HUE:
            return (h + dy * gain / max(1.0, r.height)) % 1.0, s, t
        return h, clamp01(s + dx * gain / max(1.0, r.width)), clamp01(t + dy * gain / max(1.0, r.height))

    def tap(self, part, x, y, color):
        h, s, t = color
        r = self.parts[part]
        fx = clamp01((x - r.x0) / max(1.0, r.width))
        fy = clamp01((y - r.y0) / max(1.0, r.height))
        if part == self.HUE:
            return min(fy, HUE_END), s, t
        return h, fx, fy

    def draw(self, dc, color, grabbed, original):
        theme, alpha, model = dc.theme, dc.alpha, self.model
        h, s, t = color
        square, hue = self.parts[self.SQUARE], self.parts[self.HUE]
        corner = self._px(theme, SHEET_ROUND)
        _grid(square, lambda fx, fy: _rgba(model, (h, fx, fy), alpha), 8, 8, corner, key=('st', model, h, alpha))
        _grid(hue, lambda fx, fy: _pure(model, fy, alpha), 1, 24, key=('hue_y', model, alpha))
        for part, r in self.parts.items():
            _outline(r, part == grabbed, alpha, theme, corner if part == self.SQUARE else CAPSULE)
        if original is not None:
            oh, os_, ot = original
            faint = _faint(alpha)
            _cross(square.x0 + os_ * square.width, square.y0 + ot * square.height, faint, theme)
            _tick_v(hue, oh, faint, theme)
        _handle_v(hue, h, alpha, theme)
        _cursor(square.x0 + s * square.width, square.y0 + t * square.height, _rgba(model, color, alpha),
                grabbed == self.SQUARE, alpha, theme)


class WheelShape(ColorShape):
    """[ disc: hue = angle, saturation = radius ] [tone bar]"""

    id = 'WHEEL'
    DISC, TONE = 'DISC', 'TONE'
    main = DISC
    free_channel = T
    part_channels = {TONE: T}
    _SEGMENTS = 72

    def follows(self, x, y):
        cx, cy = self.center
        return math.hypot(x - cx, y - cy) <= self.radius

    def near_main(self, x, y, margin):
        cx, cy = self.center
        return math.hypot(x - cx, y - cy) <= self.radius + margin

    def main_point(self, color):
        px, py = self._point(color)
        cx, cy = self.center
        return cx + px * self.radius, cy + py * self.radius

    def arrange(self, rect, theme):
        bar, gap = self._px(theme, self.sel.bar), self._px(theme, self.sel.gap)
        d = max(1.0, min(rect.height, rect.width - 2.0 * gap - bar))
        x0 = rect.cx - (d + 2.0 * gap + bar) * 0.5
        y0 = rect.cy - d * 0.5
        disc = Rect(x0, y0, x0 + d, y0 + d)
        self.center = (disc.cx, disc.cy)
        self.radius = d * 0.5
        self.parts = {
            self.DISC: disc,
            self.TONE: Rect(disc.x1 + 2.0 * gap, y0, disc.x1 + 2.0 * gap + bar, y0 + d),
        }
        return self.parts

    def part_at(self, x, y):
        disc, tone = self.parts[self.DISC], self.parts[self.TONE]
        return self.TONE if x > (disc.x1 + tone.x0) * 0.5 else self.DISC

    def _point(self, color):
        """Normalized disc point (unit radius) of ``color``."""
        a = color[H] * math.tau
        return [color[S] * math.cos(a), color[S] * math.sin(a)]

    def _from_point(self, point, color):
        r = math.hypot(*point)
        if r > 1.0:
            point[0] /= r
            point[1] /= r
            r = 1.0
        h = (math.atan2(point[1], point[0]) / math.tau) % 1.0 if r > 1e-6 else color[H]
        return h, r, color[T]

    def begin(self, part, color, x, y):
        return {'point': self._point(color)} if part == self.DISC else {}

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        if part == self.TONE:
            r = self.parts[self.TONE]
            return color[H], color[S], clamp01(color[T] + dy * gain / max(1.0, r.height))
        point = data['point']
        scale = gain / max(1.0, self.radius)
        point[0] += dx * scale
        point[1] += dy * scale
        return self._from_point(point, color)

    def tap(self, part, x, y, color):
        if part == self.TONE:
            r = self.parts[self.TONE]
            return color[H], color[S], clamp01((y - r.y0) / max(1.0, r.height))
        cx, cy = self.center
        point = [(x - cx) / max(1.0, self.radius), (y - cy) / max(1.0, self.radius)]
        return self._from_point(point, color)

    def draw(self, dc, color, grabbed, original):
        theme, alpha, model = dc.theme, dc.alpha, self.model
        h, s, t = color
        cx, cy = self.center
        rad = self.radius
        # Saturation is linear in RGB for both models: one ring of triangles is exact radially.
        mid = _rgba(model, (0.0, 0.0, t), alpha)
        verts, colors = [], []
        n = self._SEGMENTS
        for i in range(n):
            a0, a1 = i / n, (i + 1) / n
            verts += [(cx, cy),
                      (cx + math.cos(a0 * math.tau) * rad, cy + math.sin(a0 * math.tau) * rad),
                      (cx + math.cos(a1 * math.tau) * rad, cy + math.sin(a1 * math.tau) * rad)]
            colors += [mid, _rgba(model, (a0, 1.0, t), alpha), _rgba(model, (a1, 1.0, t), alpha)]
        draw.shaded_tris(verts, colors)
        tone = self.parts[self.TONE]
        _grid(tone, lambda fx, fy: _rgba(model, (h, s, fy), alpha), 1, 8, key=('t_y', model, h, s, alpha))

        if grabbed == self.DISC:
            draw.circle_outline(cx, cy, rad + theme.px(2.0), with_alpha(theme.accent_light, alpha),
                                width=theme.px(1.5), segments=n)
        else:
            draw.circle_outline(cx, cy, rad, with_alpha(theme.border, alpha), width=theme.px(1.0), segments=n)
        _outline(tone, grabbed == self.TONE, alpha, theme)

        if original is not None:
            faint = _faint(alpha)
            ox, oy = self._point(original)
            _cross(cx + ox * rad, cy + oy * rad, faint, theme)
            _tick_v(tone, original[T], faint, theme)
        _handle_v(tone, t, alpha, theme)
        px, py = self._point(color)
        _cursor(cx + px * rad, cy + py * rad, _rgba(model, color, alpha), grabbed == self.DISC, alpha, theme)


class TriangleShape(ColorShape):
    """Hue ring around a fixed triangle: pure hue (right), white (top left),
    black (bottom left). Saturation grows to the right, tone upward."""

    id = 'TRIANGLE'
    RING, TRIANGLE = 'RING', 'TRIANGLE'
    main = TRIANGLE
    free_channel = H
    part_channels = {RING: H}
    _SEGMENTS = 72

    def follows(self, x, y):
        return self.part_at(x, y) == self.TRIANGLE   # the triangle clamps the pointer onto it

    def near_main(self, x, y, margin):
        return False     # the ring lies around it: everything inside the ring already follows

    def main_point(self, color):
        return self._point(color)

    def arrange(self, rect, theme):
        bar, gap = self._px(theme, self.sel.bar), self._px(theme, self.sel.gap)
        d = max(1.0, min(rect.width, rect.height))
        cx, cy = rect.cx, rect.cy
        self.center = (cx, cy)
        self.outer = d * 0.5
        self.inner = max(1.0, self.outer - bar)
        rt = self.tri_radius = max(1.0, self.inner - gap)
        self.vertices = tuple(
            (cx + math.cos(a) * rt, cy + math.sin(a) * rt)
            for a in (0.0, math.tau / 3.0, 2.0 * math.tau / 3.0))   # hue, white, black
        xs = [v[0] for v in self.vertices]
        ys = [v[1] for v in self.vertices]
        self.parts = {
            self.RING: Rect.from_center(cx, cy, d, d),
            self.TRIANGLE: Rect(min(xs), min(ys), max(xs), max(ys)),
        }
        return self.parts

    def part_at(self, x, y):
        """Outside the middle of the gap between triangle and ring: the ring."""
        cx, cy = self.center
        edge = (self.inner + self.tri_radius) * 0.5
        return self.RING if math.hypot(x - cx, y - cy) > edge else self.TRIANGLE

    # ---- triangle mapping ------------------------------------------------------

    def _point(self, color):
        hue_v, white_v, black_v = self.vertices
        hw, ww = tone_weights(self.model, color[S], color[T])
        return (black_v[0] + hw * (hue_v[0] - black_v[0]) + ww * (white_v[0] - black_v[0]),
                black_v[1] + hw * (hue_v[1] - black_v[1]) + ww * (white_v[1] - black_v[1]))

    def _weights(self, p):
        hue_v, white_v, black_v = self.vertices
        e1x, e1y = hue_v[0] - black_v[0], hue_v[1] - black_v[1]
        e2x, e2y = white_v[0] - black_v[0], white_v[1] - black_v[1]
        px, py = p[0] - black_v[0], p[1] - black_v[1]
        det = e1x * e2y - e1y * e2x
        if abs(det) < 1e-12:
            return 0.0, 0.0
        return (px * e2y - py * e2x) / det, (e1x * py - e1y * px) / det

    def _clamp(self, p):
        hw, ww = self._weights(p)
        if hw >= 0.0 and ww >= 0.0 and hw + ww <= 1.0:
            return tuple(p)
        v = self.vertices
        candidates = [_closest_on_segment(p, v[i], v[(i + 1) % 3]) for i in range(3)]
        return min(candidates, key=lambda q: (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2)

    def _from_point(self, p, color):
        hw, ww = self._weights(p)
        s, t = from_tone_weights(self.model, hw, ww, color[S])
        return color[H], s, t

    def _angle(self, x, y):
        cx, cy = self.center
        return math.atan2(y - cy, x - cx)

    # ---- interaction ---------------------------------------------------------------

    def begin(self, part, color, x, y):
        if part == self.RING:
            return {'angle': self._angle(x, y)}
        return {'point': self._point(color)}

    def swipe(self, part, color, x, y, dx, dy, data, gain):
        if part == self.RING:
            a = self._angle(x, y)
            da = _wrap_angle(a - data['angle'])
            data['angle'] = a
            return (color[H] + da / math.tau * gain) % 1.0, color[S], color[T]
        px, py = data['point']
        data['point'] = self._clamp((px + dx * gain, py + dy * gain))
        return self._from_point(data['point'], color)

    def tap(self, part, x, y, color):
        if part == self.RING:
            return (self._angle(x, y) / math.tau) % 1.0, color[S], color[T]
        return self._from_point(self._clamp((x, y)), color)

    # ---- drawing -------------------------------------------------------------------

    def draw(self, dc, color, grabbed, original):
        theme, alpha, model = dc.theme, dc.alpha, self.model
        h = color[H]
        cx, cy = self.center
        ro, ri = self.outer, self.inner
        n = self._SEGMENTS
        verts, colors = [], []
        for i in range(n):
            a0, a1 = i / n, (i + 1) / n
            c0, c1 = _pure(model, a0, alpha), _pure(model, a1, alpha)
            p0o = (cx + math.cos(a0 * math.tau) * ro, cy + math.sin(a0 * math.tau) * ro)
            p1o = (cx + math.cos(a1 * math.tau) * ro, cy + math.sin(a1 * math.tau) * ro)
            p0i = (cx + math.cos(a0 * math.tau) * ri, cy + math.sin(a0 * math.tau) * ri)
            p1i = (cx + math.cos(a1 * math.tau) * ri, cy + math.sin(a1 * math.tau) * ri)
            verts += [p0i, p0o, p1o, p0i, p1o, p1i]
            colors += [c0, c0, c1, c0, c1, c1]
        draw.shaded_tris(verts, colors)
        # Both models are linear in the (hue, white, black) weights: vertex colors are exact.
        draw.shaded_tris(list(self.vertices),
                         [_pure(model, h, alpha), (1.0, 1.0, 1.0, alpha), (0.0, 0.0, 0.0, alpha)])

        ring_grab = grabbed == self.RING
        ring_color = with_alpha(theme.accent_light if ring_grab else theme.border, alpha)
        ring_w = theme.px(1.5 if ring_grab else 1.0)
        draw.circle_outline(cx, cy, ro, ring_color, width=ring_w, segments=n)
        draw.circle_outline(cx, cy, ri, ring_color, width=ring_w, segments=n)
        tri_grab = grabbed == self.TRIANGLE
        tri_color = with_alpha(theme.accent_light if tri_grab else theme.border, alpha)
        draw.polyline([*self.vertices, self.vertices[0]], tri_color, theme.px(1.5 if tri_grab else 1.0))

        if original is not None:
            faint = _faint(alpha)
            ox, oy = self._point(original)
            _cross(ox, oy, faint, theme)
            a = original[H] * math.tau
            cos_a, sin_a = math.cos(a), math.sin(a)
            r0, r1 = ro + theme.px(2.0), ro + theme.px(6.0)
            draw.polyline([(cx + cos_a * r0, cy + sin_a * r0), (cx + cos_a * r1, cy + sin_a * r1)],
                          faint, theme.px(2.0))

        a = h * math.tau
        cos_a, sin_a = math.cos(a), math.sin(a)
        ext = theme.px(3.0)
        _double_line([(cx + cos_a * (ri - ext), cy + sin_a * (ri - ext)),
                      (cx + cos_a * (ro + ext), cy + sin_a * (ro + ext))], alpha, theme)
        px, py = self._point(color)
        _cursor(px, py, _rgba(model, color, alpha), tri_grab, alpha, theme)


SHAPES = {cls.id: cls for cls in (SheetShape, SquareShape, TriangleShape, WheelShape, QuickSheetShape)}
