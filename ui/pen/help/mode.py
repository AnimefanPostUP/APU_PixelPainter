"""Help mode of the pen UI: while the *Help mode* toggle (``pixel_painter_help_enabled``, in
the Help window -- the pen menu's '?', bottom left) is on, the control or window under the
pointer is explained in a box -- also with the Help window closed
(``kit.help.Callout``) with a line to the control (straight and 45 degree parts). Where
the box goes, its size and opacity are the Help window's options (``window.py``):
*Fixed* -- one spot per window, underneath it or another side with room, the same for all
of its controls; *Dynamic* -- beside the window, level with the control; *Corner* -- the
editor's bottom-right corner.

Self-contained: :class:`HelpMode` only needs the :class:`~..bar.PenBar` to read the
pointer (:meth:`track`, from ``PenBar.handle``), the windows (``PenBar._stack``), the
editor bounds and the base theme. It does not change how events are handled -- every
control keeps working while it is explained. The texts are in :mod:`.texts`.
"""

import time

from ...kit import Callout
from ...kit import anim, draw
from ..metrics import BAR_SCALE, POINTER_TYPES
from ..windows.frame import MenuLayer
from .texts import build_catalog

WINDOW = 'help'      # the Help window (TOOL_WINDOWS): the toggle and the box's options
FADE = 0.12          # seconds: a new callout fades in


def window_frame(root, widget):
    """The rect of the window ``widget`` belongs to: in the menu layer the menu itself, a
    flyout or the dialog (the root's child holding it); any other layer is one window."""
    if not isinstance(root, MenuLayer):
        return root.rect
    while widget.parent is not None and widget.parent is not root:
        widget = widget.parent
    return widget.rect


class HelpMode:
    """Part of :class:`~..bar.PenBar`: the help mode toggle, the hovered control's text and
    its callout."""

    def __init__(self, bar):
        self.bar = bar
        self._catalog = None
        self.pointer = None         # region coords of the last pointer event
        self._owner = None          # the widget explained last (a change restarts the fade)
        self._since = 0.0

    @property
    def catalog(self):
        if self._catalog is None:   # built on first use: the resolvers read the tool registry
            self._catalog = build_catalog(self.bar.actions)
        return self._catalog

    # ---- state -------------------------------------------------------------------------

    def enabled(self):
        """Help mode is on: the *Help mode* toggle (``pixel_painter_help_enabled``) -- whether
        the Help window is open or not -- and the pen menu is not collapsed."""
        if getattr(self.bar.menu, 'collapsed', False):
            return False
        return bool(self._option('help_enabled', False))

    def toggle(self):
        """Open / close the Help window (the pen menu's '?')."""
        self.bar.toggle_window(WINDOW)
        self._owner = None
        anim.request_frame()

    def _option(self, name, default):
        try:
            value = self.bar.actions.wm_get(name, default)
        except Exception:
            return default
        return default if value is None else value

    def track(self, event):
        """Remember the pointer (every event ``PenBar.handle`` sees); redraw when the
        explained control changes."""
        if event.type not in POINTER_TYPES:
            return
        self.pointer = (event.x, event.y)
        if self.enabled():
            found = self.target()
            if (found[0] if found else None) is not self._owner:
                anim.request_frame()

    # ---- what is explained ------------------------------------------------------------------

    def target(self):
        """``(owner, entry, frame)``: the widget explained (the hovered one or the nearest
        ancestor with a text), its :class:`~.kit.HelpEntry` and its window's rect -- or None
        (off, nothing hovered, something being dragged)."""
        if self.pointer is None or not self.enabled():
            return None
        x, y = self.pointer
        overlays = [ov for ov in self.bar._stack() if ov.root.visible]
        if any(ov.dragging is not None for ov in overlays):
            return None     # a drag owns the screen (its readout / radial slider)
        for overlay in overlays:
            hit = overlay.root.pick(x, y)
            if hit is None:
                continue
            owner, entry = self.catalog.lookup(hit)
            if entry is None:
                return None
            return owner, entry, window_frame(overlay.root, owner)
        return None

    # ---- drawing -------------------------------------------------------------------------

    def _theme(self):
        base = self.bar._args[-1] if self.bar._args else None
        if base is None:
            return None
        size = max(0.3, float(self._option('help_size', 0.7)))
        return base.scaled(base.scale * BAR_SCALE * size)

    def draw(self):
        found = self.target()
        if found is None:
            self._owner = None
            return
        theme = self._theme()
        if theme is None:
            return
        owner, entry, frame = found
        now = time.perf_counter()
        if owner is not self._owner:
            self._owner, self._since = owner, now
        alpha = min(1.0, (now - self._since) / FADE)
        if alpha < 1.0:
            anim.request_frame()
        callout = Callout(theme, lambda text, size: draw.text_size(text, size, theme.font_id)[0])
        callout.draw(entry, owner, frame, self.bar.bounds, alpha=alpha,
                     placement=self._option('help_placement', 'FIXED'),
                     opacity=float(self._option('help_opacity', 0.95)))
