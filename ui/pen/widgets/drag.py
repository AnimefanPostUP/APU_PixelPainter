"""Drag & drop of a payload between the pen menu's widgets (colors, palettes, tools)."""

import math

from ..metrics import DRAG_THRESHOLD


class PayloadDrag:
    """Mixin (before the widget class): a press that moves less than ``DRAG_THRESHOLD`` is
    a tap (``activate``); a longer move carries ``drag_payload()`` -- ``(kind, value,
    origin)`` --, shown under the pen, and the release drops it (:meth:`PenBar.drop`)."""

    bar = None

    def drag_payload(self):
        return None

    def drag_begin(self, x, y):
        self._press = (x, y)
        self._carry = self.drag_payload()
        self._moved = False

    def drag_update(self, x, y):
        if not self._moved:
            reach = self.bar.overlay.theme.px(DRAG_THRESHOLD)
            self._moved = math.hypot(x - self._press[0], y - self._press[1]) >= reach
        if self._moved:
            self.bar.drag_preview = (self._carry, x, y, self)

    def drag_end(self, x, y, cancelled=False):
        self.bar.drag_preview = None
        if cancelled:
            return
        if self._moved:
            self.bar.drop(self._carry, x, y, self)
        else:
            self.activate()
