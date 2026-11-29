"""Segmented: buttons joined into one switch -- one rounded track, the options side by side
(round ends only outside), thin lines between them, the chosen ones lit.

``items``: ``[(key, label, selected(), on_click(), enabled()), ...]``. A single choice (Distance
/ Time) selects one item at a time; a multi choice (Size / Strength / Alpha / M) any of them --
the widget only shows what ``selected()`` says.
"""

from ...kit import Rect, Widget
from ...kit import draw
from ...kit.form import text_left
from ...kit.ring import highlight_color
from ...kit.theme import mix, with_alpha
from ...kit.widget import _resolve


class SegmentItem(Widget):
    """One option of a :class:`Segmented`."""

    interactive = True

    def __init__(self, label, first, last, tint, font_size, **kwargs):
        super().__init__(**kwargs)
        self.label = label
        self.first, self.last = first, last
        self.tint = tint
        self.font_size = font_size

    def draw_self(self, dc):
        theme = dc.theme
        r = self.rect
        alpha = dc.alpha * (1.0 if self.is_enabled else theme.disabled_alpha)
        radius = r.height * 0.5
        fill = None
        if self.is_selected:
            fill = mix(theme.surface, highlight_color(theme, self.tint), 0.55)
        elif self.hover_t > 0.01:
            fill = mix(theme.surface, theme.surface_hover, 0.8 * self.hover_t)
        if fill is not None:
            # A rounded end only on the outer sides of the first / last option.
            if self.first or self.last:
                draw.rounded_rect(r, radius, with_alpha(fill, alpha))
                if not self.first:
                    draw.rect(Rect(r.x0, r.y0, r.cx, r.y1), with_alpha(fill, alpha))
                if not self.last:
                    draw.rect(Rect(r.cx, r.y0, r.x1, r.y1), with_alpha(fill, alpha))
            else:
                draw.rect(r, with_alpha(fill, alpha))
        size = theme.px(self.font_size)
        text = str(_resolve(self.label, ""))
        w = draw.text_size(text, size, theme.font_id)[0]
        color = theme.text if self.is_selected else theme.text_muted
        text_left(text, r.cx - w * 0.5, r.cy, size, with_alpha(color, alpha), theme.font_id)


class Segmented(Widget):
    """The track and its options, ``width`` x ``height`` (unscaled px)."""

    def __init__(self, items, *, width, height=24.0, tint=None, font_size=9.0, **kwargs):
        super().__init__(**kwargs)
        self.size = (width, height)
        self.tint = tint
        n = len(items)
        for i, (key, label, selected, on_click, enabled) in enumerate(items):
            self.add(SegmentItem(label, i == 0, i == n - 1, tint, font_size, key=key, selected=selected,
                                 on_click=on_click, enabled=enabled if enabled is not None else True))

    def measure(self, theme):
        return theme.px(self.size[0]), theme.px(self.size[1])

    def arrange(self, rect, theme):
        self.rect = rect
        n = max(1, len(self.children))
        step = rect.width / n
        for i, child in enumerate(self.children):
            child.arrange(Rect(rect.x0 + i * step, rect.y0, rect.x0 + (i + 1) * step, rect.y1), theme)

    def draw(self, dc):
        if not self.visible:
            return
        theme = dc.theme
        r = self.rect
        radius = r.height * 0.5
        base = theme.surface_dark if self.tint is None else mix(theme.surface_dark, (*self.tint[:3], 1.0), 0.12)
        draw.rounded_rect(r, radius, with_alpha(base, dc.alpha), rim=theme.edge_for(base, dc.alpha))
        super().draw(dc)
        line = with_alpha(theme.border, 0.8 * dc.alpha)
        inset = r.height * 0.2
        for child in self.children[1:]:
            x = child.rect.x0
            draw.polyline([(x, r.y0 + inset), (x, r.y1 - inset)], line, 1.0)
