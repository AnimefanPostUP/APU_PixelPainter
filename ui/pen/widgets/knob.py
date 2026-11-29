"""Knob: a round slider (the Special window's settings).

A filled circle in the pen menu's style with a value track around the inside: 270
degrees from the bottom left, clockwise over the top to the bottom right. The short
name sits in the middle, the value under it.

* a tap on the track sets the value at that angle (a tap in the middle does nothing);
* dragging opens the 360 degree radial slider around the press point
  (``kit.RadialDrag``: the pointer's direction sets the value, farther out = finer),
  which also shows the full name and value;
* ESC / right click restore the value from before.

``value()``, ``on_value(v)``, ``value_range`` (lo, hi) or a callable; ``fmt(v)`` the
value text; ``tag`` the short name written on the knob, ``label`` the full name;
``knee`` ``(kf, kv)``: a two-part scale (``windows.parts.knee_value``).
"""

import math

from ...kit import RadialDrag, Widget
from ...kit import draw
from ...kit.theme import mix, with_alpha
from ...kit.widget import _resolve
from ..style import pen_fill
from ..windows.parts import knee_fraction, knee_value

SWEEP_START = math.radians(225.0)   # the minimum: bottom left
SWEEP = math.radians(270.0)         # clockwise from there to the maximum (bottom right)
TRACK = 3.0                         # unscaled px: the value track's width
FONT = 10.0


def knob_angle(fraction):
    """Screen angle (radians, counter-clockwise) of ``fraction`` (0..1) on the track."""
    return SWEEP_START - max(0.0, min(1.0, fraction)) * SWEEP


def knob_fraction(cx, cy, x, y):
    """The track fraction at the pointer ``(x, y)`` of a knob centered on ``(cx, cy)``;
    the gap at the bottom snaps to the nearer end."""
    a = math.atan2(y - cy, x - cx)
    turned = (SWEEP_START - a) % math.tau          # clockwise from the start
    if turned > SWEEP:                             # in the gap at the bottom
        return 0.0 if turned > SWEEP + (math.tau - SWEEP) * 0.5 else 1.0
    return turned / SWEEP


class Knob(Widget):
    interactive = True

    def __init__(self, label="", *, value, on_value, value_range=(0.0, 1.0), fmt=None, tag=None,
                 size=38.0, tint=None, fill_color=None, integer=False, knee=None, **kwargs):
        super().__init__(**kwargs)
        self.label = label
        self.tag = tag
        self.value = value
        self.on_value = on_value
        self.value_range = value_range
        self.fmt = fmt
        self.size = size
        self.tint = tint
        self.fill_color = fill_color
        self.integer = integer
        self.knee = knee
        self.radial = RadialDrag()
        self._scale = 1.0
        self._original = None

    @property
    def draggable(self):
        return self.is_enabled

    @property
    def dragging(self):
        return self._original is not None

    # ---- values -------------------------------------------------------------------

    def _range(self):
        lo, hi = _resolve(self.value_range, (0.0, 1.0))
        return float(lo), float(hi)

    def _value(self):
        lo, _hi = self._range()
        try:
            return float(_resolve(self.value, lo))
        except (TypeError, ValueError):
            return lo

    def fraction(self):
        lo, hi = self._range()
        return knee_fraction(self._value(), lo, hi, self.knee)

    def value_of(self, fraction):
        lo, hi = self._range()
        v = knee_value(fraction, lo, hi, self.knee)
        return int(round(v)) if self.integer else v

    def value_text(self):
        v = self._value()
        return self.fmt(v) if self.fmt is not None else f"{v:.2f}"

    # ---- layout / picking ---------------------------------------------------------

    def measure(self, theme):
        self._scale = theme.scale
        d = theme.px(self.size)
        return d, d

    def contains(self, x, y):
        return math.hypot(x - self.rect.cx, y - self.rect.cy) <= min(self.rect.width, self.rect.height) * 0.5

    def _on_track(self, x, y):
        r = min(self.rect.width, self.rect.height) * 0.5
        return math.hypot(x - self.rect.cx, y - self.rect.cy) >= r * 0.45

    # ---- dragging -----------------------------------------------------------------

    def drag_begin(self, x, y):
        self._original = self._value()
        self.radial.begin(x, y, self.fraction(), self._scale)

    def drag_update(self, x, y):
        f = self.radial.update(x, y)
        if f is not None:
            self.on_value(self.value_of(f))

    def drag_end(self, x, y, cancelled=False):
        if cancelled and self._original is not None:
            self.on_value(self._original)
        elif self._original is not None and not self.radial.moved and self._on_track(x, y):
            self.on_value(self.value_of(knob_fraction(self.rect.cx, self.rect.cy, x, y)))   # a tap on the track
        self.radial.end()
        self._original = None

    def draw_drag_layer(self, dc):
        if self._original is not None:
            self.radial.draw(dc, self.fraction(), self.value_text(), self.label, self.fill_color)

    # ---- drawing ------------------------------------------------------------------

    def draw_self(self, dc):
        theme = dc.theme
        self._scale = theme.scale
        cx, cy = self.rect.cx, self.rect.cy
        r = min(self.rect.width, self.rect.height) * 0.5
        alpha = dc.alpha * (1.0 if self.is_enabled else theme.disabled_alpha)
        fill, t = pen_fill(dc, self, self.tint, base=theme.surface_dark, tint_amount=0.22)
        if self._original is not None:
            t = 1.0
        draw.circle(cx, cy, r, with_alpha(fill, alpha), rim=theme.edge_for(fill, alpha))
        if t > 0.01:
            draw.circle_outline(cx, cy, r, with_alpha(theme.accent, t * alpha), width=theme.px(1.5))
        # The track and the value along it.
        width = max(1.0, theme.px(TRACK))
        tr = r - width * 0.5 - theme.px(2.5)
        draw.arc(cx, cy, tr, SWEEP_START, SWEEP_START - SWEEP, with_alpha(theme.surface, 0.9 * alpha), width=width)
        f = self.fraction()
        if f > 0.0:
            color = self.fill_color or theme.accent
            draw.arc(cx, cy, tr, SWEEP_START, knob_angle(f), with_alpha(color, alpha), width=width)
        # The name, the value under it (compact: no space before a unit).
        name = self.tag or str(self.label)[:1].upper()
        name_size, value_size = theme.px(FONT * 0.85), theme.px(FONT * 0.75)
        room = tr * 1.5
        w = draw.text_size(name, name_size, theme.font_id)[0]
        if w > room:
            name_size *= room / w
        gap = (name_size + value_size) * 0.28
        text = mix(theme.text, self.fill_color or theme.accent, 0.35) if self._original is not None else theme.text
        draw.text_centered(name, cx, cy + gap, name_size, with_alpha(text, alpha), theme.font_id)
        draw.text_centered(self.value_text().replace(" ", ""), cx, cy - gap, value_size,
                           with_alpha(theme.text_muted, alpha), theme.font_id)
