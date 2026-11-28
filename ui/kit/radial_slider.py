"""RadialDrag: the 360 degree radial slider that pops open while a slider is dragged.

The press point is the center. Once the pointer leaves a small dead zone around it,
its *direction* from the center sets the value: straight up = the minimum, clockwise
around to the maximum just left of the top (one turn = the whole range). The distance
does not change the value, and the ring keeps its size; a line from the center to the
pointer shows the direction (farther out, the same pointer movement turns the direction
less: fine adjustments are made far out). Crossing the top does not
jump between the ends: the value stays at the end it came from until the pointer comes
back to that side.

A slider widget owns one :class:`RadialDrag`:

* ``begin(x, y, fraction, scale)`` on its press (``fraction``: the value now, 0..1);
* ``update(x, y)`` on every move -- the new fraction, or None while still in the dead zone;
* ``moved``: it left the dead zone (on release: False = a tap);
* ``draw(dc, fraction, text, label, color)`` from the widget's ``draw_drag_layer(dc)``
  (:meth:`.overlay.Overlay.draw_drag_layer` draws it on top of everything);
* ``end()``.

:func:`direction_fraction` and :func:`unwrap` are pure (unit tested).
"""

import math

from . import draw
from .geometry import Rect
from .theme import with_alpha

DEAD_ZONE = 10.0         # unscaled px around the press point before the value follows
RADIUS = 58.0            # unscaled px: the ring's smallest radius
TRACK = 7.0              # unscaled px: the ring's width
BACKDROP = (0.08, 0.08, 0.08, 0.82)


def direction_fraction(cx, cy, x, y):
    """0..1 for the direction from ``(cx, cy)`` to ``(x, y)``: 0 straight up, growing
    clockwise (0.25 right, 0.5 down, 0.75 left)."""
    return (math.atan2(x - cx, y - cy) / math.tau) % 1.0


def unwrap(previous, fraction, pinned=None):
    """``(value, pinned)``: ``fraction`` kept from jumping across the top seam. A step of more
    than half a turn since ``previous`` pins the value to the end it came from (0 or 1); it
    stays there (``pinned``) until the pointer is back in the quarter next to that end."""
    if pinned is not None:
        if abs(fraction - pinned) < 0.25:
            return fraction, None
        return pinned, pinned
    if previous is not None and abs(fraction - previous) > 0.5:
        end = 1.0 if previous > 0.5 else 0.0
        return end, end
    return fraction, None


def _screen_angle(fraction):
    """``draw.arc`` angle (counter-clockwise from +x) of a fraction (clockwise from the top)."""
    return math.pi * 0.5 - fraction * math.tau


class RadialDrag:
    def __init__(self, dead_zone=DEAD_ZONE, radius=RADIUS):
        self.dead_zone = dead_zone
        self.radius = radius
        self.center = None       # (x, y) of the press while dragging
        self.pointer = None
        self.moved = False
        self.scale = 1.0
        self._last = None
        self._pinned = None

    @property
    def active(self):
        return self.center is not None

    def begin(self, x, y, fraction=None, scale=1.0):
        self.center = (x, y)
        self.pointer = (x, y)
        self.moved = False
        self.scale = scale
        self._last = fraction
        self._pinned = None

    def update(self, x, y):
        """The new value fraction for the pointer at ``(x, y)``; None in the dead zone."""
        if self.center is None:
            return None
        self.pointer = (x, y)
        cx, cy = self.center
        if not self.moved:
            if math.hypot(x - cx, y - cy) < self.dead_zone * self.scale:
                return None
            self.moved = True
            self._last = None          # the first direction is taken as it is
        fraction, self._pinned = unwrap(self._last, direction_fraction(cx, cy, x, y), self._pinned)
        self._last = fraction
        return fraction

    def end(self):
        self.center = self.pointer = self._last = self._pinned = None
        self.moved = False

    # ---- drawing ----------------------------------------------------------------------

    def ring_radius(self, theme):
        """The ring keeps one size (``radius``); only the line to the pointer follows it."""
        return theme.px(self.radius)

    def draw(self, dc, fraction, text="", label="", color=None):
        if self.center is None:
            return
        theme = dc.theme
        alpha = dc.alpha
        cx, cy = self.center
        fraction = max(0.0, min(1.0, float(fraction or 0.0)))
        r = self.ring_radius(theme)
        track = theme.px(TRACK)
        fill = color or theme.accent
        # Backdrop, the full track, the value from the top clockwise.
        draw.circle(cx, cy, r + track * 1.6, with_alpha(BACKDROP, BACKDROP[3] * alpha))
        draw.circle_outline(cx, cy, r, with_alpha(theme.surface_dark, alpha), width=track)
        if fraction > 0.0:
            draw.arc(cx, cy, r, _screen_angle(fraction), math.pi * 0.5, with_alpha(fill, 0.95 * alpha),
                     width=track, segments=96)
        # The seam at the top: min / max.
        draw.polyline([(cx, cy + r - track), (cx, cy + r + track)], with_alpha(theme.text, 0.8 * alpha),
                      max(1.0, theme.px(1.5)))
        # Ticks every eighth of a turn.
        for i in range(1, 8):
            a = _screen_angle(i / 8.0)
            ux, uy = math.cos(a), math.sin(a)
            draw.polyline([(cx + ux * (r - track * 0.35), cy + uy * (r - track * 0.35)),
                           (cx + ux * (r + track * 0.35), cy + uy * (r + track * 0.35))],
                          with_alpha(theme.text_muted, 0.45 * alpha), 1.0)
        # The knob where the value is, the pointer's direction as a line from the center.
        a = _screen_angle(fraction)
        kx, ky = cx + math.cos(a) * r, cy + math.sin(a) * r
        if self.moved and self.pointer is not None:
            draw.polyline([(cx, cy), self.pointer], with_alpha(fill, 0.45 * alpha), max(1.0, theme.px(1.2)))
        draw.circle(kx, ky, track * 0.95, with_alpha(theme.text, alpha), rim=theme.edge_for(theme.text, alpha))
        # The value in the middle, its name above it.
        size = theme.px(12.0)
        tw = draw.text_size(text, size, theme.font_id)[0] if text else 0.0
        if text:
            pill = Rect.from_center(cx, cy, tw + theme.px(14.0), size + theme.px(8.0))
            draw.rounded_rect(pill, pill.height * 0.5, with_alpha(theme.surface_dark, 0.95 * alpha))
            draw.text_centered(text, cx, cy, size, with_alpha(theme.text, alpha), theme.font_id)
        if label:
            draw.text_centered(str(label), cx, cy + size * 1.5, theme.px(9.5),
                               with_alpha(theme.text_muted, alpha), theme.font_id)
        if not self.moved:
            draw.text_centered("drag in a direction", cx, cy - size * 1.5, theme.px(8.5),
                               with_alpha(theme.text_muted, 0.8 * alpha), theme.font_id)
