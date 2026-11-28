"""The pen menu's spacing (model/spacing.py), one capsule along the circle at the top
right: on the left the mode button (Constant -> Fixed -> Time, shown as an icon like
Blender's NOCURVE / SNAP_INCREMENT / TEMP; a tap steps and a readout beside the menu names
the new mode), right of it the mode's value as an arc slider showing just the number and
unit (Constant: pixels per stamp, Fixed: pixels between stamps, Time: ms between stamps; Time's
scale is two-part, model/spacing.slider_value). While dragged, a readout beside the
menu gives the value's full name.
"""

import math

from ...kit import Rect, RingSegment, draw
from ...kit.theme import with_alpha
from ....model import spacing as spacing_model
from ..metrics import CAPSULE_ICON_SIZE, SLIDER_TEXT_SIZE
from ..windows.parts import ArcSlider


def _text_along_arc(segment, dc, text, alpha, size=SLIDER_TEXT_SIZE):
    """``text`` centered on ``segment``'s middle, along the circle, kept upright."""
    theme = dc.theme
    px = theme.px(size)
    mx, my = segment.middle()
    angle = math.atan2(my - segment.cy, mx - segment.cx) - math.pi * 0.5
    if math.cos(angle) < 0.0:
        angle += math.pi
    ux, uy = math.cos(angle), math.sin(angle)
    w = draw.text_size(text, px, theme.font_id)[0]
    draw.text_along(text, mx - ux * w * 0.5, my - uy * w * 0.5, px, with_alpha(theme.text, alpha), angle,
                    theme.font_id)


def paint_constant(dc, x, y, size, alpha):
    """Like Blender's NOCURVE: a flat line over a baseline (the same every pixel)."""
    theme = dc.theme
    s = size * 0.5
    ink = with_alpha(theme.text, 0.92 * alpha)
    width = max(1.0, theme.px(1.6))
    draw.polyline([(x - s, y + s * 0.15), (x + s, y + s * 0.15)], ink, width)
    for px in (x - s, x + s):
        draw.circle(px, y + s * 0.15, width * 1.3, ink, segments=10)
    draw.polyline([(x - s, y - s * 0.55), (x + s, y - s * 0.55)], with_alpha(theme.text_muted, 0.6 * alpha),
                  max(1.0, theme.px(1.0)))


def paint_increment(dc, x, y, size, alpha):
    """Like Blender's SNAP_INCREMENT: a grid of cells, the steps along it filled."""
    theme = dc.theme
    cell = size * 0.3
    gap = cell * 0.22
    ink = with_alpha(theme.text, 0.92 * alpha)
    rim = with_alpha(theme.text_muted, 0.7 * alpha)
    for i in range(3):
        for j in range(3):
            r = Rect.from_center(x + (i - 1) * cell, y + (j - 1) * cell, cell - gap, cell - gap)
            if i == j:
                draw.rect(r, ink)
            else:
                draw.rect_outline(r, rim, width=max(1.0, theme.px(1.0)))


def paint_stopwatch(dc, x, y, size, alpha):
    """Like Blender's TEMP: a stopwatch."""
    theme = dc.theme
    r = size * 0.4
    cy = y - r * 0.12
    ink = with_alpha(theme.text, 0.92 * alpha)
    width = max(1.0, theme.px(1.5))
    draw.circle_outline(x, cy, r, ink, width=width)
    draw.rect(Rect.from_center(x, cy + r * 1.22, r * 0.5, r * 0.22), ink)          # the button on top
    draw.polyline([(x, cy + r), (x, cy + r * 1.12)], ink, width)
    draw.polyline([(x, cy), (x, cy + r * 0.68)], ink, width)                      # the hands
    draw.polyline([(x, cy), (x + r * 0.5, cy - r * 0.18)], ink, width)


MODE_PAINTERS = {'PIXEL': paint_constant, 'FREE': paint_increment, 'TIME': paint_stopwatch}


def paint_jitter(dc, x, y, size, alpha):
    """Scattered dots around a center dot (the jitter's distribution)."""
    theme = dc.theme
    r = size * 0.42
    ink = with_alpha(theme.text, 0.92 * alpha)
    dot = max(1.0, size * 0.07)
    draw.circle(x, y, dot * 1.3, ink, segments=10)
    for angle, d in ((20, 0.55), (95, 0.9), (150, 0.45), (215, 0.85), (290, 0.6), (340, 1.0), (60, 0.3)):
        a = math.radians(angle)
        draw.circle(x + math.cos(a) * r * d, y + math.sin(a) * r * d, dot, with_alpha(theme.text, 0.75 * alpha),
                    segments=8)
    draw.circle_outline(x, y, r + dot, with_alpha(theme.text_muted, 0.5 * alpha), width=max(1.0, theme.px(1.0)))


class JitterSlider(ArcSlider):
    """The jitter radius (``actions.jitter`` / ``set_jitter``): the band, then just the value
    ("3 px" / "Off") along the arc; the readout beside the menu names it while dragged."""

    def __init__(self, actions, **kwargs):
        self.actions = actions
        super().__init__("Jitter", value=actions.jitter, on_value=actions.set_jitter,
                         value_range=actions.jitter_range, fmt=actions.jitter_text, **kwargs)

    def drag_update(self, x, y):
        lo, hi = self._range()
        self.on_value(int(round(lo + self.fraction_at(x, y) * (hi - lo))))

    def draw_self(self, dc):
        label, self.label = self.label, ""
        fmt, self.fmt = self.fmt, (lambda _v: "")
        try:
            super().draw_self(dc)
        finally:
            self.label, self.fmt = label, fmt
        alpha = dc.alpha * (1.0 if self.is_enabled else dc.theme.disabled_alpha)
        _text_along_arc(self, dc, self.value_text(), alpha)


class SpacingModeButton(RingSegment):
    """Constant / Fixed / Time, as an icon: a tap steps to the next (``actions.toggle_spacing``),
    then ``on_changed()`` (e.g. the readout naming the new mode)."""

    def __init__(self, actions, on_changed=None, **kwargs):
        self.actions = actions

        def step():
            actions.toggle_spacing()
            if on_changed is not None:
                on_changed()
        super().__init__("", on_click=step, **kwargs)

    def draw_content(self, dc, alpha):
        try:
            mode = self.actions.spacing()
        except Exception:
            mode = spacing_model.DEFAULT_MODE
        painter = MODE_PAINTERS.get(mode, paint_increment)
        x, y = self.middle()
        size = min(self.content_size(), dc.theme.px(CAPSULE_ICON_SIZE))
        if size > 2.0:
            painter(dc, x, y, size, alpha)


class SpacingSlider(ArcSlider):
    """``actions``: the pen menu's actions (``spacing`` / ``spacing_label`` /
    ``spacing_value`` / ``set_spacing_value`` / ``spacing_range`` / ``spacing_text``)."""

    def __init__(self, actions, **kwargs):
        self.actions = actions
        super().__init__("Spacing", value=actions.spacing_value, on_value=actions.set_spacing_value,
                         value_range=actions.spacing_range, fmt=actions.spacing_text, **kwargs)

    _plain = False   # while ArcSlider draws the band: no text (the value is written along the arc)

    # The readout's name follows the mode (ArcSlider / RingSegment set ``label`` once: ignored).
    @property
    def label(self):
        if self._plain:
            return ""
        try:
            return self.actions.spacing_label()
        except Exception:
            return "Spacing"

    @label.setter
    def label(self, _value):
        pass

    # The slider's scale follows the mode (Time: the first 60 % up to 100 ms, model/spacing.py).
    def drag_update(self, x, y):
        self.on_value(int(round(spacing_model.slider_value(self.actions.spacing(), self.fraction_at(x, y)))))

    def _fraction(self):
        try:
            return spacing_model.slider_fraction(self.actions.spacing(), self.actions.spacing_value())
        except Exception:
            return super()._fraction()

    def value_text(self):
        return "" if self._plain else super().value_text()

    def draw_self(self, dc):
        """The band and its fill (ArcSlider), then only the value ("4 px", "100 ms") along the arc."""
        self._plain = True
        try:
            super().draw_self(dc)
        finally:
            self._plain = False
        alpha = dc.alpha * (1.0 if self.is_enabled else dc.theme.disabled_alpha)
        _text_along_arc(self, dc, self.value_text(), alpha)
