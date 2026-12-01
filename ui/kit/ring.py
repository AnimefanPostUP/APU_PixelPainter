"""Dial: a center widget surrounded by rings of pie segments (pen friendly, no hover needed).

* :class:`Dial` lays out a center widget (e.g. a :class:`~.widgets.DragBubble`)
  and :class:`RingSegment` children placed by radius / angle. ``add_arc`` splits
  an angular range evenly between segments.
* Every segment is drawn shrunk by half the dial's ``gap`` on its side edges,
  parallel to its radial line, and rings are separated by the same gap -- so all
  spacings between segments are equally wide at any radius.
* Each ``add_arc`` is a *group* (a category): neighbouring groups are separated
  by the wider ``group_gap`` with a thin divider line through its middle, and
  ``tint`` colors all of a group's segments slightly.
* ``add_corner`` fills the corners of the dial's enclosing square with
  :class:`CornerSegment` buttons: the inner edge follows the circle, the outer
  edges the square (its extreme corners cut off diagonally by ``chamfer``).
* Hit-testing uses the unshrunk segment, so the gaps still belong to a segment.
* :class:`DropSegment` hangs from the circle like a water drop (a sphere joined to it by
  two concave half arches), placed with ``add_band``.
* :class:`RingSlider` is a radial slider: the value runs from the inner to the
  outer radius; press / drag sets it from the pointer's distance to the center.

Radii are unscaled px, angles degrees (counter-clockwise from +x, 90 = up).
"""

import math

from . import anim
from . import draw
from .geometry import Rect, corner_contains, corner_room, corner_segment_points, polygon_centroid, ring_contains, ring_segment_points, round_strip
from .theme import mix, with_alpha
from .widget import Widget, _resolve, draw_dots


def highlight_color(theme, tint=None):
    """The selected color of a tinted button: a brighter version of ``tint`` (the theme
    accent without one)."""
    if tint is None:
        return theme.accent
    return (*(c + (1.0 - c) * 0.3 for c in tint[:3]), 1.0)


_STRIPS = {}   # RingSegment.points around (0, 0), by radii / angles / insets / rounding


class RingSegment(Widget):
    """One pie segment. Content: ``icon`` (from ``icons``), ``label`` text, or
    ``painter(dc, x, y, size, alpha)`` drawing custom content at the segment's
    middle (``size`` = room available there, screen px).

    ``fill``: base color (theme surface when None); ``tint`` (RGB) is mixed into
    it by ``tint_amount``. Selected segments get a highlight tint and a highlight
    band along the outer edge (a brighter ``tint``; the theme accent without one). ``round`` (unscaled px): corner radius of the
    drawn shape (0: sharp corners; hit-testing is unaffected).

    ``suspended`` (bool or ``() -> bool``): a selected segment that is set aside for
    the moment (e.g. something else uses the pointer) -- drawn with a dotted outline
    instead of the band until it is back.
    """

    interactive = True

    def __init__(self, label="", *, icon=None, icons=None, painter=None, fill=None,
                 tint=None, tint_amount=0.16, font_size=10.0, round=0.0, round_ends=(True, True),
                 suspended=None, **kwargs):
        super().__init__(**kwargs)
        self.suspended = suspended
        self.label = label
        self.round = round
        self.round_ends = round_ends   # which side edges (a0, a1) ``round`` applies to
        self._round_px = 0.0
        self.icon = icon
        self.icons = icons
        self.painter = painter
        self.fill = fill
        self.tint = tint
        self.tint_amount = tint_amount
        self.font_size = font_size
        # Unscaled ring position, set by Dial.add_arc / Dial.add_segment.
        self.r0 = self.r1 = 0.0
        self.a0 = self.a1 = 0.0
        self.edge_extra = (0.0, 0.0)   # extra unscaled inset at the a0 / a1 edge (group gaps)
        # Screen geometry, set by Dial.arrange.
        self.cx = self.cy = 0.0
        self.pr0 = self.pr1 = 0.0
        self.insets = (0.0, 0.0)

    # ---- geometry -----------------------------------------------------------------

    @property
    def angles(self):
        return math.radians(self.a0), math.radians(self.a1)

    def place_on(self, cx, cy, theme, gap):
        self.cx, self.cy = cx, cy
        self._round_px = theme.px(self.round)
        self.pr0, self.pr1 = theme.px(self.r0), theme.px(self.r1)
        half = theme.px(gap) * 0.5
        self.insets = (half + theme.px(self.edge_extra[0]), half + theme.px(self.edge_extra[1]))
        inner, outer = ring_segment_points(cx, cy, self.pr0, self.pr1, *self.angles)
        pts = inner + outer
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self.rect = Rect(min(xs), min(ys), max(xs), max(ys))

    def contains(self, x, y):
        return ring_contains(self.cx, self.cy, self.pr0, self.pr1, *self.angles, x, y)

    def points(self, r0=None, r1=None):
        r0 = self.pr0 if r0 is None else r0
        r1 = self.pr1 if r1 is None else r1
        key = (r0, r1, self.a0, self.a1, self.insets, self._round_px, tuple(self.round_ends))
        rel = _STRIPS.get(key)
        if rel is None:   # the rounded outline around (0, 0): drawn every frame, made once
            if len(_STRIPS) > 4096:
                _STRIPS.clear()
            inner, outer = ring_segment_points(0.0, 0.0, r0, r1, *self.angles,
                                               self.insets[0], inset1=self.insets[1])
            rel = _STRIPS[key] = round_strip(inner, outer, self._round_px, ends=self.round_ends)
        cx, cy = self.cx, self.cy
        return [(cx + x, cy + y) for x, y in rel[0]], [(cx + x, cy + y) for x, y in rel[1]]

    def middle(self, r=None):
        """Point in the middle of the drawn segment at radius ``r`` (default: mid radius)."""
        r = (self.pr0 + self.pr1) * 0.5 if r is None else r
        a = math.radians((self.a0 + self.a1) * 0.5)
        if r > max(self.insets):   # unequal insets: center between the drawn edges
            a += (math.asin(min(1.0, self.insets[0] / r)) - math.asin(min(1.0, self.insets[1] / r))) * 0.5
        return self.cx + math.cos(a) * r, self.cy + math.sin(a) * r

    def content_size(self):
        """Room for content at the middle: min(chord, depth) minus the gaps."""
        r = (self.pr0 + self.pr1) * 0.5
        chord = 2.0 * r * math.sin(math.radians(self.a1 - self.a0) * 0.5) - sum(self.insets)
        depth = self.pr1 - self.pr0 - min(self.insets) * 2.0
        return max(0.0, min(chord, depth))

    # ---- drawing ------------------------------------------------------------------

    def _fill(self, dc, active=None):
        theme = dc.theme
        t = anim.ease_in_out(self.hover_t) if active is None else active
        base = self.fill or theme.surface
        if self.tint is not None:
            base = mix(base, (*self.tint[:3], base[3]), self.tint_amount)
        pressed = dc.pressed is self and dc.hot is self
        fill = mix(base, theme.surface_pressed if pressed else theme.surface_hover, t * 0.8)
        if self.is_selected:
            fill = mix(fill, self.highlight(theme), 0.4)
        return fill, t

    def highlight(self, theme):
        return highlight_color(theme, self.tint)

    def _alpha(self, dc):
        return dc.alpha * (1.0 if self.is_enabled else dc.theme.disabled_alpha)

    def draw_frame(self, dc, active=None):
        """Background, selection band and hover outline; returns the alpha to draw content with."""
        theme = dc.theme
        alpha = self._alpha(dc)
        inner, outer = self.points()
        if not inner:
            return alpha
        fill, t = self._fill(dc, active)
        draw.ring_segment(inner, outer, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if self.is_selected:
            self.draw_selection(dc, alpha)
        if t > 0.01:
            draw.ring_segment_outline(inner, outer, with_alpha(theme.accent, t * alpha), width=theme.px(1.5))
        return alpha

    def draw_selection(self, dc, alpha):
        """Accent band along the outer edge; a dotted outline while ``suspended``."""
        theme = dc.theme
        if _resolve(self.suspended, False):
            draw.ring_segment_dashed_outline(*self.points(), with_alpha(theme.accent_light, alpha),
                                             width=theme.px(2.0), dash=theme.px(3.0), gap=theme.px(3.0))
            return
        band = dc.theme.px(3.0)
        draw.ring_segment(*self.points(self.pr1 - band, self.pr1), with_alpha(self.highlight(theme), alpha))

    def draw_self(self, dc):
        alpha = self.draw_frame(dc)
        self.draw_content(dc, alpha)

    def draw_options(self, dc, flags):
        """The option dots: a row along the circle by the inner edge (left to right,
        or top to bottom on the sides)."""
        theme = dc.theme
        step = theme.px(5.0)
        depth = self.pr1 - self.pr0
        if depth <= 0.0:
            return
        x, y = self.middle(self.pr0 + max(theme.px(4.5), depth * 0.16))
        a = math.atan2(y - self.cy, x - self.cx)
        dx, dy = -math.sin(a), math.cos(a)
        if dx < -0.3 or (abs(dx) <= 0.3 and dy > 0.0):
            dx, dy = -dx, -dy
        draw_dots(dc, flags, x, y, dx * step, dy * step, self._alpha(dc))

    def draw_content(self, dc, alpha):
        theme = dc.theme
        x, y = self.middle()
        size = self.content_size()
        if size <= 2.0:
            return
        if self.painter is not None:
            self.painter(dc, x, y, size, alpha)
            return
        if self.icons is not None and self.icon and self.icons.draw(self.icon, x, y, size * 0.8, alpha):
            return
        if self.label:
            draw.text_centered(self.label, x, y, theme.px(self.font_size),
                               with_alpha(theme.text, alpha), theme.font_id)


class CornerSegment(RingSegment):
    """A button filling (part of) a corner of the dial's enclosing square: from the
    circle ``r0`` out to the square ``half`` (unscaled), between angles ``a0 .. a1``;
    the square's corner is cut off by ``chamfer``. Set by :meth:`Dial.add_corner`."""

    def __init__(self, label="", **kwargs):
        super().__init__(label, **kwargs)
        self.half = 0.0
        self.chamfer = 0.0
        self._geo = None        # (r0, half, chamfer) screen px
        self._inner = self._outer = []
        self._drawn = ([], [])
        self._center = (0.0, 0.0)
        self._room = 0.0

    def place_on(self, cx, cy, theme, gap):
        self.cx, self.cy = cx, cy
        self._round_px = theme.px(self.round)
        self.pr0 = theme.px(self.r0)
        self.pr1 = half = theme.px(self.half)
        chamfer = theme.px(self.chamfer)
        self._geo = (self.pr0, half, chamfer)
        g = theme.px(gap) * 0.5
        self.insets = (g + theme.px(self.edge_extra[0]), g + theme.px(self.edge_extra[1]))
        a0, a1 = self.angles
        inner, outer = corner_segment_points(self.pr0, half, a0, a1, *self.insets, chamfer)
        self._inner = [(cx + x, cy + y) for x, y in inner]
        self._outer = [(cx + x, cy + y) for x, y in outer]
        self._drawn = round_strip(self._inner, self._outer, self._round_px, ends=self.round_ends)
        if not inner:
            self._room = 0.0
            return
        center = polygon_centroid(inner + list(reversed(outer)))
        self._center = (cx + center[0], cy + center[1])
        self._room = 2.0 * corner_room(center, self.pr0, half, a0, a1, *self.insets, chamfer)
        pts = self._inner + self._outer
        self.rect = Rect(min(p[0] for p in pts), min(p[1] for p in pts),
                         max(p[0] for p in pts), max(p[1] for p in pts))

    def contains(self, x, y):
        if self._geo is None:
            return False
        r0, half, chamfer = self._geo
        return corner_contains(r0, half, *self.angles, chamfer, x - self.cx, y - self.cy)

    def points(self, r0=None, r1=None):
        return self._drawn

    def middle(self, r=None):
        return self._center

    def content_size(self):
        return self._room

    def draw_selection(self, dc, alpha):
        """Accent line along the square edges."""
        draw.polyline(self._drawn[1], with_alpha(dc.theme.accent, alpha), dc.theme.px(3.0))


def drop_profile(length, radius, fillet, steps=8):
    """``[(s, w), ...]``: a sphere hanging from a ceiling, ``s`` the distance below the
    ceiling (0 .. ``length``), ``w`` the half width there. The sphere (``radius``) ends at
    ``length``; two concave half arches (circles of radius ``fillet``, touching both the
    ceiling and the sphere) join it to the ceiling -- no neck in between."""
    radius = max(1.0, min(radius, length))
    center = length - radius               # the sphere's center below the ceiling
    fillet = max(0.5, fillet)
    if center - fillet >= radius + fillet:     # too far down for the arches to reach: lift it
        center = radius + fillet
    # The arch's circle: center (fillet, wf), touching the ceiling and the sphere.
    wf = math.sqrt(max(0.0, (radius + fillet) ** 2 - (center - fillet) ** 2))
    t0 = math.pi + 0.3                     # stops short of the ceiling's tangent (no sliver)
    t1 = 2.0 * math.pi + math.atan2(-wf, center - fillet)   # where it meets the sphere
    out = [(0.0, wf + fillet * math.sin(t0))]
    for i in range(1, steps + 1):
        t = t0 + (t1 - t0) * i / steps
        out.append((fillet + fillet * math.cos(t), wf + fillet * math.sin(t)))
    a0 = math.atan2(wf, fillet - center)       # the meeting point, seen from the sphere's center
    a1 = 0.1                               # around the sphere, stopping just short of the tip
    for i in range(1, 3 * steps + 1):
        t = a0 + (a1 - a0) * i / (3 * steps)
        out.append((center + radius * math.cos(t), radius * math.sin(t)))
    return out


def _inside(points, x, y):
    """Point in polygon (even-odd)."""
    inside = False
    j = len(points) - 1
    for i in range(len(points)):
        (xi, yi), (xj, yj) = points[i], points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class DropSegment(RingSegment):
    """A button hanging from the dial's circle like a water drop from a ceiling: a sphere
    (``radius``) ending at ``r1``, joined to the circle ``r0`` by two concave half arches
    (``fillet`` radius); centered on the middle of ``a0 .. a1`` (set by ``add_band``).
    Unscaled px. Content sits in the sphere."""

    def __init__(self, label="", *, radius=13.0, fillet=4.0, **kwargs):
        super().__init__(label, **kwargs)
        self.radius = radius
        self.fillet = fillet
        self._drawn = ([], [])
        self._outline = []
        self._center = (0.0, 0.0)
        self._bulb_px = (0.0, 0.0)
        self._axis = 0.0

    def place_on(self, cx, cy, theme, gap):
        self.cx, self.cy = cx, cy
        self.pr0, self.pr1 = theme.px(self.r0), theme.px(self.r1)
        self.insets = (0.0, 0.0)
        self._axis = axis = math.radians((self.a0 + self.a1) * 0.5)
        radius = min(theme.px(self.radius), self.pr1 - self.pr0)
        self._bulb_px = (radius, radius)
        profile = drop_profile(self.pr1 - self.pr0, radius, theme.px(self.fillet))
        left, right = [], []
        for s, w in profile:
            r = self.pr0 + s
            da = w / max(1.0, r)           # half width measured along the circle there
            left.append((cx + math.cos(axis + da) * r, cy + math.sin(axis + da) * r))
            right.append((cx + math.cos(axis - da) * r, cy + math.sin(axis - da) * r))
        self._drawn = (left, right)
        self._outline = left + list(reversed(right))
        self._center = self._at(self.pr1 - radius)
        pts = self._outline
        self.rect = Rect(min(p[0] for p in pts), min(p[1] for p in pts),
                         max(p[0] for p in pts), max(p[1] for p in pts))

    def _at(self, r):
        return self.cx + math.cos(self._axis) * r, self.cy + math.sin(self._axis) * r

    def contains(self, x, y):
        return bool(self._outline) and _inside(self._outline, x, y)

    def points(self, r0=None, r1=None):
        return self._drawn

    def middle(self, r=None):
        return self._center if r is None else self._at(r)

    def content_size(self):
        return 2.0 * min(self._bulb_px) * 0.9

    def draw_selection(self, dc, alpha):
        """A highlight outline around the drop (dotted while ``suspended``)."""
        theme = dc.theme
        if _resolve(self.suspended, False):
            super().draw_selection(dc, alpha)
            return
        draw.ring_segment_outline(*self._drawn, with_alpha(self.highlight(theme), alpha), width=theme.px(2.0))

    def draw_options(self, dc, flags):
        """The option dots across the bulb's lower half."""
        theme = dc.theme
        x, y = self._at(self.pr1 - self._bulb_px[1] * 0.35)
        dx, dy = -math.sin(self._axis), math.cos(self._axis)
        if dx < -0.3 or (abs(dx) <= 0.3 and dy > 0.0):
            dx, dy = -dx, -dy
        step = theme.px(5.0)
        draw_dots(dc, flags, x, y, dx * step, dy * step, self._alpha(dc))


class RingSlider(RingSegment):
    """Radial slider: 0 at the inner radius, 1 at the bottom of the label cap.

    ``value`` (0..1, or callable) is shown as a band of ``fill_color`` from the
    inner edge; ``label`` sits in the cap at the outer end. A press sets the value
    from the pointer's distance to the center, dragging keeps setting it:
    ``on_drag_begin()``, ``on_value(v)`` per change, ``on_drag_end(cancelled)``.
    A press on the cap (the label) adjusts finely instead: no jump, the value
    follows ``fine_gain`` (1/4) of the pointer's movement along the slider.
    """

    draggable = True
    gradient_dark = 0.62     # the value band's color at 0, relative to ``fill_color`` (at 1)

    def __init__(self, label="", *, value=0.0, fill_color=(0.66, 0.44, 0.92, 1.0), cap=16.0,
                 on_drag_begin=None, on_value=None, on_drag_end=None, fine_gain=0.25, **kwargs):
        super().__init__(label, **kwargs)
        self.value = value
        self.fill_color = fill_color
        self.cap = cap
        self.on_drag_begin = on_drag_begin
        self.on_value = on_value
        self.on_drag_end = on_drag_end
        self.dragging = False
        self.fine_gain = fine_gain
        self._fine = None        # fine drag (pressed on the cap): (start value, start radius)
        self._cap_px = 0.0

    def place_on(self, cx, cy, theme, gap):
        super().place_on(cx, cy, theme, gap)
        self._cap_px = theme.px(self.cap)

    def _track(self):
        """Screen radii where the value is 0 and 1."""
        start = self.pr0 + min(self.insets)
        return start, max(start + 1.0, self.pr1 - self._cap_px)

    def value_at(self, x, y):
        t0, t1 = self._track()
        return max(0.0, min(1.0, (math.hypot(x - self.cx, y - self.cy) - t0) / (t1 - t0)))

    def _radius(self, x, y):
        return math.hypot(x - self.cx, y - self.cy)

    def drag_begin(self, x, y):
        self.dragging = True
        t0, t1 = self._track()
        r = self._radius(x, y)
        if r >= t1:   # on the cap: fine adjustment from the current value
            start = max(0.0, min(1.0, float(_resolve(self.value, 0.0) or 0.0)))
            self._fine = (start, r)
        else:
            self._fine = None
        if self.on_drag_begin is not None:
            self.on_drag_begin()
        if self._fine is None:
            self.drag_update(x, y)

    def drag_update(self, x, y):
        if not self.dragging or self.on_value is None:
            return
        if self._fine is None:
            self.on_value(self.value_at(x, y))
            return
        start, r0 = self._fine
        t0, t1 = self._track()
        moved = (self._radius(x, y) - r0) / max(1.0, t1 - t0)
        self.on_value(max(0.0, min(1.0, start + moved * self.fine_gain)))

    def drag_end(self, x, y, cancelled=False):
        self.dragging = False
        self._fine = None
        if self.on_drag_end is not None:
            self.on_drag_end(cancelled)

    def draw_self(self, dc):
        theme = dc.theme
        alpha = self.draw_frame(dc, active=1.0 if self.dragging else None)
        value = max(0.0, min(1.0, float(_resolve(self.value, 0.0) or 0.0)))
        t0, t1 = self._track()
        if value > 0.0:
            # A slight gradient along the track: darker at 0, the full color at 1.
            base = self.fill_color
            dark = tuple(c * self.gradient_dark for c in base[:3])
            top = tuple(dark[i] + (base[i] - dark[i]) * value for i in range(3))
            draw.gradient_ring_segment_radial(*self.points(self.pr0, t0 + (t1 - t0) * value),
                                              (*dark, base[3] * alpha), (*top, base[3] * alpha))
        # Cap: darker, with the label.
        draw.ring_segment(*self.points(t1, self.pr1), with_alpha(theme.surface_dark, 0.6 * alpha))
        x, y = self.middle((t1 + self.pr1) * 0.5)
        draw.text_centered(self.label, x, y, theme.px(self.font_size), with_alpha(theme.text, alpha), theme.font_id)


class Dial(Widget):
    """A center widget surrounded by :class:`RingSegment` rings (see the module docs).

    ``gap`` (unscaled px): the spacing between segments of a group and between rings.
    ``group_gap``: the spacing between groups (``add_arc`` calls), with a divider
    line (``divider_overhang`` px past the outer ring) through its middle.
    """

    def __init__(self, center=None, *, gap=4.0, group_gap=None, divider_overhang=6.0, **kwargs):
        super().__init__(**kwargs)
        self.gap = gap
        self.group_gap = gap if group_gap is None else group_gap
        self.divider_overhang = divider_overhang
        self.center = self.add(center) if center is not None else None
        self.segments = []
        self.corners = []     # segments outside the rings: corner segments, bands
        self.dividers = []    # angles (degrees) between groups
        self._divider_lines = []

    def add_segment(self, segment, r0, r1, a0, a1):
        segment.r0, segment.r1, segment.a0, segment.a1 = r0, r1, a0, a1
        self.segments.append(self.add(segment))
        return segment

    def _split(self, count, r0, r1, a0, a1, weights=None):
        """``(extra, spans)``: ``a0 .. a1`` split between ``count`` segments of one
        group so all of them are *drawn* equally wide (or, with ``weights``, in those
        proportions). The two end segments lose ``extra`` px more to the group gap than
        the others lose to the normal gap, so they get that much more angle (measured at
        the middle radius)."""
        extra = max(0.0, self.group_gap - self.gap) * 0.5
        count = max(1, count)
        weights = list(weights)[:count] if weights else []
        weights += [1.0] * (count - len(weights))
        total = float(sum(weights)) or 1.0
        mid = max(1e-6, (r0 + r1) * 0.5)
        extra_deg = math.degrees(extra / mid) if count > 1 else 0.0
        room = a1 - a0 - 2.0 * extra_deg
        if room <= 0.0:              # not enough room: plain split
            room, extra_deg = a1 - a0, 0.0
        edges = [a0]
        for i in range(count):
            edges.append(edges[-1] + room * weights[i] / total + (extra_deg if i in (0, count - 1) else 0.0))
        edges[-1] = a1
        return extra, list(zip(edges, edges[1:]))

    def add_band(self, segments, r0, r1, a0, a1, *, tint=None, weights=None):
        """Like :meth:`add_arc`, but outside the rings (e.g. in the corners): no
        dividers, not counted in :attr:`radius`."""
        segments = list(segments)
        extra, spans = self._split(len(segments), r0, r1, a0, a1, weights)
        for i, (segment, (b0, b1)) in enumerate(zip(segments, spans)):
            segment.r0, segment.r1 = r0, r1
            segment.a0, segment.a1 = b0, b1
            segment.edge_extra = (extra if i == 0 else 0.0, extra if i == len(segments) - 1 else 0.0)
            if tint is not None and segment.tint is None:
                segment.tint = tint
            self.corners.append(self.add(segment))
        return segments

    def add_arc(self, segments, r0, r1, a0, a1, *, tint=None, weights=None):
        """A group: split ``a0 .. a1`` between ``segments`` (listed from ``a0``) so
        they are drawn equally wide (``weights``: relative widths instead), with the
        group gap and a divider at both ends."""
        segments = list(segments)
        extra, spans = self._split(len(segments), r0, r1, a0, a1, weights)
        for i, (segment, (b0, b1)) in enumerate(zip(segments, spans)):
            self.add_segment(segment, r0, r1, b0, b1)
            segment.edge_extra = (extra if i == 0 else 0.0, extra if i == len(segments) - 1 else 0.0)
            if tint is not None and segment.tint is None:
                segment.tint = tint
        for angle in (a0, a1):
            if all(abs((angle - d + 180.0) % 360.0 - 180.0) > 1e-6 for d in self.dividers):
                self.dividers.append(angle % 360.0)
        return segments

    def add_corner(self, segments, r0, half, a0, a1, *, chamfer=0.0, weights=None, tint=None):
        """Corner buttons: split ``a0 .. a1`` between ``segments`` (listed from ``a0``;
        ``weights``: relative angular sizes) in the region between the circle ``r0`` and
        the square of half size ``half``. The ends get the group gap; no dividers."""
        segments = list(segments)
        weights = list(weights) if weights else [1.0] * len(segments)
        total = float(sum(weights))
        extra = max(0.0, self.group_gap - self.gap) * 0.5
        angle = a0
        for i, (segment, weight) in enumerate(zip(segments, weights)):
            end = a1 if i == len(segments) - 1 else angle + (a1 - a0) * weight / total
            segment.r0, segment.r1, segment.a0, segment.a1 = r0, half, angle, end
            segment.half, segment.chamfer = half, chamfer
            segment.edge_extra = (extra if i == 0 else 0.0, extra if i == len(segments) - 1 else 0.0)
            if tint is not None and segment.tint is None:
                segment.tint = tint
            self.corners.append(self.add(segment))
            angle = end
        return segments

    @property
    def radius(self):
        """Outer radius of the rings (corner segments excluded)."""
        return max((s.r1 for s in self.segments), default=0.0)

    def measure(self, theme):
        d = theme.px(self.radius + (self.divider_overhang if self.dividers else 0.0)) * 2.0
        d = max([d] + [theme.px(getattr(c, 'half', c.r1)) * 2.0 for c in self.corners])
        if self.center is not None:
            cw, ch = self.center.measure(theme)
            d = max(d, cw, ch)
        return d, d

    def arrange(self, rect, theme):
        self.rect = rect
        cx, cy = rect.cx, rect.cy
        if self.center is not None:
            w, h = self.center.measure(theme)
            self.center.arrange(Rect.from_center(cx, cy, w, h), theme)
        for segment in self.segments + self.corners:
            segment.place_on(cx, cy, theme, self.gap)
        r0 = theme.px(min((s.r0 for s in self.segments), default=0.0))
        r1 = theme.px(self.radius + self.divider_overhang)
        self._divider_lines = []
        for angle in self.dividers:
            ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            self._divider_lines.append(((cx + ux * r0, cy + uy * r0), (cx + ux * r1, cy + uy * r1)))

    def draw_self(self, dc):
        theme = dc.theme
        # Fades out toward the outer end.
        inner = with_alpha(theme.text_muted, 0.6 * dc.alpha)
        outer = with_alpha(theme.text_muted, 0.0)
        for start, end in self._divider_lines:
            draw.gradient_line(start, end, inner, outer, max(1.0, theme.px(1.5)))
