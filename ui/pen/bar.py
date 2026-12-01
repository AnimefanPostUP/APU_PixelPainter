"""Pen UI: on-screen controls made for pens / tablets -- the pen menu (a dial) and
the color selector, two floating elements.

Pens often cannot move the pointer without touching (no reliable hover), so
everything here works with press, drag and release only.

* **Floating elements**: the pen menu and the color selector are moved by
  dragging their empty background and resized by dragging the triangle in
  their bottom-right corner (each has its own size: pen menu 0.2x .. 2x,
  color selector 0.5x .. 2x, and never larger than the editor). The padlock
  (pen menu: bottom-left corner; color selector: top left) locks both. They are clipped to the editor
  borders (and an overlapping sidebar). Size and position are remembered;
  *Reset Pen UI* (settings popup, N-panel) restores the defaults: the pen
  menu in the bottom corner at the chosen side, the color selector beside it.
  The *X* in the top-right corner collapses the pen menu to a *Pen* tab /
  closes the color selector.
* **Pen menu** (:class:`~.kit.Dial`): everything around the *Size* knob in
  the center, as pie segments in two rings; categories are separated by a
  wider gap with a divider line:

  - top right: *S* / *A* / *M* (Strength, Alpha, Modifier) radial sliders,
    through the inner ring and most of the outer one: press sets the value from
    the distance to the center, drag keeps setting it; outside them, along the
    circle, the color history (the last painted colors, newest at the top; tap
    paints with it), a thin divider line and the palette band (24 slots in two
    bands, slot 0 at the top-left end);
  - top left: the tools (half in each ring; tap selects);
  - bottom: *Undo* / *Redo* arrows (inner ring); outside them (outer ring)
    the favorite blend modes (tap: paint with it) in rows, names written
    across (upright);
  - bottom right: the falloff -- the *falloff field* (the Shape falloff, swiped
    like the color selector: toward the center = hard, outward = soft; the
    upper end = linear fade, the lower end = sharp; a swipe moves along two
    fixed straight axes -- a cross through the field's middle -- not along the
    arc; a tap jumps; while pressed the cursor is hidden and kept on the marker;
    quarter preview discs in its corners, the marker is a cross; the current falloff
    curve is drawn in the field, from the outer line (full strength) toward the inner
    side; plain gray, only the outer band marks it as selected)
    in the outer ring and the inner ring's outer half; *Custom* (in its own
    color) and *Curve* in the inner ring's inner half.

  The corners of the square around the circle are buttons shaped to fit
  between the circle and the square (icons). Top left the color section: the
  *gradient slider* along the circle (primary at the left end, secondary at the
  top; press / drag picks the optional *tertiary color* on it and selects it --
  the pen tip then paints with it), the secondary and primary color (tap a
  color: the pen paints with it -- the secondary one sets the RMB lock; the
  color buttons have round corners), each with its own
  *Picker* on its outer side (eyedropper for that color: arms it for the next canvas
  press; the picker of the color the selector edits is bright, the other grey), and
  between them *Swap* with the *tertiary bubble* behind it toward the corner (shows
  the tertiary color; tap: selects it / back to the color before). With the
  tertiary color selected, the color selector still edits the primary or the
  secondary color: that one has a dotted outline, a tap on the other switches.
  hanging from the palette band's outer edge on the top-right diagonal, *Palettes* (switches the band
  between the active palette's colors and the project's 24 palettes) -- a drop,
  like a water drop from a ceiling (a sphere joined to it by two concave arches);
  at the bottom, centered below the favorite blend modes, *Blend*, also a drop
  (opens the flyout; a dark-to-light gray gradient with the mode's name);
  bottom left, a capsule (an arc band with round ends) along the circle: *Windows* (opens the Windows ring on the press), *Save* (saves /
  packs the painted image as set in settings > Pen > Save Image; a green dot
  while it has unsaved changes) and the pixel *Grid* (opacity %; tap: on / off,
  drag up / down: opacity). Bottom right, outside the falloff, from the bottom up: the
  *jitter* capsule (the distribution button -- opens its curve window -- and the radius
  value), the *spacing* capsule (the Distance / Time button and the value; dragging a value
  -- or any window slider -- opens a 360 degree radial slider: the pointer's direction sets
  the value), then two round buttons of the same shape, not connected: the spacing's
  *Constant* toggle (no build-up, both spacing modes) and above it *Alphalock* (protect
  transparent pixels).
* **Palettes** are stored per project (in the .blend); the library window
  (``ui/pen/windows/palettes.py``) imports / exports them to ``palettes.json`` and the
  clipboard -- project and library are not synced. *From image...* turns an
  image file's pixel colors into a new project palette.
* **Drag & drop** (setting *Drag Colors*): drag the primary / secondary color,
  the tertiary bubble, a history color, a palette color or the color selector's old / new bubble (a
  short press stays a tap). Drop it on a palette slot to store it (palette onto
  palette: the two swap), on the primary / secondary color to set it; drop a
  palette color off the menu to remove it. In the palette view, palettes are
  dragged the same way: onto another slot (swap), into the library list
  (saved there), from the library onto a slot (loaded; replacing a palette
  asks first); a project palette dropped off the menu is deleted after a
  confirmation. Tap an empty palette slot to store the current color; tap a
  palette color to paint with it.
* **Curve windows** (``windows/curve.py``): *Curve* opens the custom falloff curve (the
  brush's falloff curve; x = distance from the center, y = weight) in a floating window;
  the jitter distribution and the Extras curves use the same window. *Edit*: drag dots,
  drag a new one out of the dot well, drop one on the trash; *Draw*: draw the curve
  freehand; *Reset*: back to the chosen preset (or linear). Presets: a row of built-ins,
  the *Presets* popup, and one shared Save / Delete popup (``curve_presets.json``).
* **Size knob**: press and drag up / down; the value changes relative to
  where the drag started. A readout -- for Size with a preview of the brush
  footprint -- shows beside the menu while a knob or slider is dragged. Pens
  cannot scroll, so the knob and sliders stand in for the wheel.
* **Color selector** (:class:`~.kit.ColorSelector`): the row at the top holds the
  old / new bubble, the Shape button (a popup: Sheet, Square, Triangle, Wheel) and the
  sliders button, which folds out the RGB / HSV / HSL channel sliders (each
  with an input field), their toggles and a hex field with Copy / Paste. The
  model (HSV / HSL) comes from the settings (Color Selector tab). Every part is swiped
  like a touchpad; a tap jumps. It edits the color the pen paints (secondary
  with the RMB lock; with the tertiary color selected, the dotted one). The change applies when the pen is lifted; the color
  from before editing stays marked with a cross and shows in the old / new
  bubble at the top until the bubble is tapped (accept: the new color becomes
  the reference). With *Preview* on (settings popup, Color Selector tab) the
  selector only previews: the brush keeps its color (marked with the cross)
  and the picked one shows in the bubble until the bubble is tapped, which
  applies it.
* **Windows ring**: the Windows corner button's popup, a full ring over the
  inner ring (around the Size knob; while open a backdrop hides both rings,
  the tools too):
  *Settings* (the settings flyout), *Mask* / *View* (their windows), *Color*
  (the color selector), *Palettes* (the palette library) and *Extras* (Fill /
  Edges / Ambient Occlusion on UV islands or mesh parts). Opened by the
  *press* like a flyout: keep the pen down, drag onto an entry and lift -- or
  lift anywhere and tap an entry. A tap outside or on Windows closes it.
* **Flyout** (Blend): opened by the *press*. Keep the pen down, drag
  onto an entry and lift -- or lift anywhere and tap an entry. A tap outside
  closes the flyout. Columns Common / Contrast / Math / HSL/HSV; a star right of
  each mode marks / unmarks it as a favorite (gold while it is one; the flyout
  stays open).
* **Help mode** (``ui/pen/help/``): the round *?* in the menu's bottom-left corner (between
  the Windows / Save / Grid capsule and the padlock) opens the Help window; while it is open
  and its *Help mode* toggle is on, the control or window under the pointer is explained in
  a box (a line to the control; title, description, notes). The window sets the box's
  placement (Fixed / Dynamic / Corner), size and opacity. Controls keep working.
  The Special window's status line is behind their own log button instead.
  While a crash left texture backups the user has not looked at, a red *!* takes the
  *?*'s place: it opens the Backup window on the newest of them (then the *?* is back).
* **Brushes** (``ui/pen/windows/custom_brushes.py``, Windows ring > outer ring): the
  Brushes window holds only the brushes -- every painting tool and the custom brushes
  (a tool with all its settings, a name and an icon) -- with *Edit* (the Brush Edit window:
  the current brush's settings, Global / Own per value, Reset, Save) and *Save as Preset*.
* **Logs** (``ui/pen/windows/log.py``): the Layers window's log button (top, left of its X)
  opens the shared Log window on its messages; its dot blinks orange on a warning, turns
  red on an error and is cleared by opening the log.
* **Look**: the windows and flyouts share the pen style (``ui/pen/style.py``):
  neutral grays, one accent color, rounded shapes, titles on plates.

This module builds, lays out and draws the widgets (two non-modal UI-kit
layers). :class:`tools.pen.tool.PenBarTool` forwards events and provides the
``actions`` object the widgets call.
"""


import math

from ..kit import ColorSelector, Column, Overlay, RoundButton, Spacer
from ..kit import draw
from ..kit.events import PRESS, RUNNING
from ..kit.frame_cache import FrameCache
from .widgets.color import BubbleDrag
from .icons.menu import paint_color_wheel, paint_gear
from .metrics import (CLOSE_BUTTON_ANGLE, CLOSE_BUTTON_DISTANCE, GRADIENT_BUTTON_ANGLE, GRADIENT_BUTTON_DISTANCE,
                      GRADIENT_BUTTON_RADIUS, HELP_BUTTON_ANGLE, HELP_BUTTON_DISTANCE, HELP_BUTTON_RADIUS,
                      MODIFIERS_BUTTON_ANGLE, MODIFIERS_BUTTON_DISTANCE, SHAPE_PAD,
                      TINT_ALERT, TINT_HELP,
                      TOOL_WINDOWS, POINTER_TYPES)
from .windows.frame import CornerButton, MenuLayer
from .menu.dial import DialControls
from .menu.flyouts import Flyouts
from .menu.drag_drop import ColorDragDrop
from .menu.window_layout import WindowLayout
from .windows.dialog import ConfirmDialog
from .windows.brushes import build_brushes_window
from .windows.tool_settings import build_tool_settings_window
from .windows.animation import build_animation_window
from .windows.layer_fx import FxLibrary, FxSettings, build_fx_library_window, build_fx_window
from .icons.modifiers import paint_modifiers
from .windows.modifiers import build_modifiers_window
from .windows.gradient import GradientWindow, edge_gradient_target, paint_gradient_icon
from .windows.backup import BackupMenu
from .windows.layers import LayersMenu
from .windows.custom_brushes import BrushEditMenu, BrushLibraryMenu
from .icons.custom_brushes import icon_edit
from .icons.settings import icon_brush
from .windows.log import LogButton, LogMenu
from .icons.layers import paint_layers
from .icons.windows import paint_alert_mark, paint_backup, paint_help, paint_help_mark, paint_log
from .windows.mask import build_mask_window
from .icons.palettes import paint_library
from .windows.palettes import PaletteLibrary
from .windows.settings import SettingsMenu
from .windows.shapes import dial_star
from .windows.parts import DialCenter, body_shapes, build_body_window, window_shapes
from .windows.frame import AnchorCluster, CornerSwitch
from .windows.view import build_view_window
from .windows.curve import CurvePresetManager, CurveWindow, pen_curve_targets
from .menu.readouts import Readouts
from .help.mode import HelpMode
from .help.window import build_help_content


def _is_inside(widget, ancestor):
    while widget is not None:
        if widget is ancestor:
            return True
        widget = widget.parent
    return False


# Events that do not change the picture by themselves (see PenBar._note_event).
_MOVE_EVENTS = {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}
_QUIET_EVENTS = {'TIMER', 'TIMER0', 'TIMER1', 'TIMER2', 'TIMER_REPORT', 'TIMERREGION', 'NONE'}


class PenBar(DialControls, Flyouts, ColorDragDrop, WindowLayout, Readouts):
    """Widget layers of the pen menu and the color selector.
    ``actions`` is the :class:`tools.pen.tool.PenBarTool`."""

    def __init__(self, actions):
        from ..icons.tool_icons import ICONS  # late import: ui.icons imports the tool catalog
        self.actions = actions
        self.icons = ICONS
        self.flyout = None          # open flyout panel
        self.flyout_opener = None
        self._drag = None           # (channel, value at drag start) while a knob / slider is dragged
        self._move = None           # (element, stored pos, top-left, size) while an element is moved
        self._resize = None         # (element, scale, width, height, top-left, stored pos) while resized
        self._args = None           # the last layout() arguments
        self.drag_preview = None    # (rgb, x, y, source) while a color is dragged
        self.bounds = (0.0, 0.0, 0.0, 0.0)
        self.knobs = {}
        # The last drawn picture of every element, shown again while nothing changed
        # (tools/pen/tool.py draw_overlay); events over the elements invalidate it.
        self.frame_cache = FrameCache()
        self._over_ui = False
        self.arm_buttons = {}

        # Pen menu.
        self.blend_flyout = self._build_blend_flyout()
        self.blend_flyout.visible = False
        self.shape_flyout = self._build_shape_flyout()
        self.shape_flyout.visible = False
        # The curve windows: one instance per menu (falloff, jitter, Extras), sharing the
        # presets; one Save / Delete popup for all of them.
        self.curve_windows = {name: CurveWindow(self, target) for name, target in pen_curve_targets(self).items()}
        self.curve_manager = CurvePresetManager(self)
        self.gradient_window = GradientWindow(self, edge_gradient_target(self))   # the gradient editor
        self.settings_menu = SettingsMenu(self)
        self.library_menu = PaletteLibrary(self)
        self.backup_menu = BackupMenu(self)
        self.layers_menu = LayersMenu(self)
        self.fx_settings = FxSettings(actions)
        self.fx_library = FxLibrary(self)
        self.brushlib_menu = BrushLibraryMenu(self)
        self.brushedit_menu = BrushEditMenu(self)
        self.log_menu = LogMenu(self)
        self.confirm_dialog = ConfirmDialog(self)
        self.help = HelpMode(self)
        tab = RoundButton("Pen", radius=17.0, key='PEN_TAB', on_click=lambda: self.set_collapsed(False))
        self.menu = self._window('bar', self._build_dial(),
                                 None,                     # the X: bottom left with the '?' (_build_corner_buttons)
                                 tab=tab, lock_bottom=True,   # top left: the tertiary bubble
                                 extra=self._build_corner_buttons(), extra_anchor=self._help_anchor,
                                 shape=lambda panel, theme: [dial_star(panel.content, theme.px(SHAPE_PAD))])
        popups = [window.popup for window in self.curve_windows.values()]
        self.root = MenuLayer(self.menu, [self.blend_flyout, self.shape_flyout, *popups,
                                           self.curve_manager.panel, *self.layers_menu.flyouts,
                                           *self.brushedit_menu.flyouts, *self.gradient_window.flyouts],
                               self.confirm_dialog.panel)
        self.overlay = Overlay(self.root, modal=False, animate=False)

        # Color selector.
        a = actions
        self.color_pad = ColorSelector(a.pen_hsv, a.set_pen_hsv, original=a.original_hsv,
                                       live=a.color_preview, layout=a.color_layout, model=a.color_model,
                                       sliders=lambda: a.color_sliders() if a.color_sliders_open() else (),
                                       fields=True, key='COLOR_PAD')
        self.color_bubble = BubbleDrag(self, a.preview_colors, True, a.has_color_change, radius=12.0,
                                        on_click=a.accept_color_change, key='COLOR_BUBBLE')
        self.color_extras = self._build_color_extras()
        content = Column([self._build_color_header(), self.color_pad, self.color_extras,
                          Spacer(0.0, 2.0)], gap=6.0)
        self.color_window = self._window('color', build_body_window("Color", content, paint_color_wheel(None)),
                                         CornerButton('CLOSE', key='COLOR_CLOSE', on_click=a.toggle_color_panel),
                                         shape=body_shapes)
        self.color_overlay = Overlay(self.color_window, modal=False, animate=False)

        # Mask / View / Settings / Palettes / Special windows (opened from the Windows ring);
        # the last field: the window's log button, left of the X -- True: shows / hides its
        # status line (Special); a channel name: opens the Log window on that
        # channel's messages, with the unread dot (ui/pen/windows/log.py).
        builders = {
            'mask': (build_mask_window, body_shapes, False),
            'view': (build_view_window, window_shapes, False),
            'settings': (lambda bar: build_body_window("Settings", self.settings_menu.content, paint_gear),
                         body_shapes, False),
            'library': (lambda bar: build_body_window("Palettes", self.library_menu.content, paint_library),
                        body_shapes, False),
            'brushes': (build_brushes_window, body_shapes, True),
            'toolsettings': (build_tool_settings_window, body_shapes, False),
            'animation': (build_animation_window, body_shapes, False),
            'fxsettings': (build_fx_window, body_shapes, 'layers'),
            'fx': (build_fx_library_window, body_shapes, 'layers'),
            'modifiers': (build_modifiers_window, body_shapes, False),
            'gradient': (lambda bar: self.gradient_window.content, body_shapes, False),
            'backup': (lambda bar: build_body_window("Backup", self.backup_menu.content, paint_backup),
                       body_shapes, False),
            'layers': (lambda bar: build_body_window("Layers", self.layers_menu.content, paint_layers),
                       body_shapes, 'layers'),
            'log': (lambda bar: build_body_window("Log", self.log_menu.content, paint_log), body_shapes, False),
            'brushlib': (lambda bar: build_body_window("Brushes", self.brushlib_menu.content, icon_brush),
                         body_shapes, False),
            'brushedit': (lambda bar: build_body_window("Brush Edit", self.brushedit_menu.content, icon_edit),
                          body_shapes, False),
            'help': (lambda bar: build_body_window("Help", build_help_content(bar), paint_help), body_shapes, False),
            **{name: (lambda bar, w=window: w.content, body_shapes, False)
               for name, window in self.curve_windows.items()},
        }
        lengths = {'layers': self.layers_menu}    # windows with a bar on the bottom edge (lengthen)
        self.tool_windows = {}
        for name in TOOL_WINDOWS:
            build, shape, has_log = builders[name]
            close = CornerButton('CLOSE', key=f'{name.upper()}_CLOSE', on_click=lambda n=name: self.toggle_window(n))
            log_button = None
            if isinstance(has_log, str):
                log_button = LogButton(self, has_log)
            elif has_log:
                log_button = CornerButton('LOG', key=f'{name.upper()}_LOG',
                                          selected=lambda n=name: self.log_shown(n),
                                          on_click=lambda n=name: self.toggle_log(n))
            window = self._window(name, build(self), close, extra=log_button, shape=shape,
                                  length=lengths.get(name))
            window.visible = False
            self.tool_windows[name] = (window, Overlay(window, modal=False, animate=False))
        self.windows = {'bar': (self.menu, self.overlay), 'color': (self.color_window, self.color_overlay),
                        **self.tool_windows}

    def _build_corner_buttons(self):
        """The menu's extra buttons: the '?' (bottom-left diagonal) with the X (collapse) beside
        it, Gradient (a bubble right above the Windows button), Modifiers (right outside the
        palette band)."""
        def polar(angle, distance):
            def anchor(theme):
                r = self.menu.panel.content.rect
                a = math.radians(angle)
                return r.cx + math.cos(a) * theme.px(distance), r.cy + math.sin(a) * theme.px(distance)
            return anchor

        def above_windows(theme):
            r = self.menu.panel.content.rect
            angle = math.radians(GRADIENT_BUTTON_ANGLE)
            d = theme.px(GRADIENT_BUTTON_DISTANCE)
            return r.cx + math.cos(angle) * d, r.cy + math.sin(angle) * d

        def opener(name, painter, tint, key, radius=HELP_BUTTON_RADIUS):
            return DialCenter(painter=painter, tint=tint, radius=radius, key=key,
                              selected=lambda: self.actions.panel_open(name),
                              on_click=lambda: self.toggle_window(name))

        from .windows.modifiers import TINT_GRADIENT, TINT_MODIFIERS
        return AnchorCluster([
            (self._build_help_button(), self._help_anchor),
            (CornerButton('CLOSE', key='HIDE', on_click=lambda: self.set_collapsed(True)),
             polar(CLOSE_BUTTON_ANGLE, CLOSE_BUTTON_DISTANCE)),
            (opener('modifiers', paint_modifiers, TINT_MODIFIERS, 'MENU_MODIFIERS'),
             polar(MODIFIERS_BUTTON_ANGLE, MODIFIERS_BUTTON_DISTANCE)),
            (opener('gradient', paint_gradient_icon, TINT_GRADIENT, 'MENU_GRADIENT', GRADIENT_BUTTON_RADIUS),
             above_windows),
        ])

    def _build_help_button(self):
        """The '?' (opens / closes the Help window): a round pen-style button like the menu's
        toggles, bright while help mode is on (its toggle; the window may be closed). In its
        place, while a crash left backups the user has not looked at yet, the red '!'
        (:meth:`open_crash_backups`)."""
        alert = lambda: bool(self.crash_notice())
        help_button = DialCenter(visible=lambda: not alert(), painter=paint_help_mark, tint=TINT_HELP,
                                      radius=HELP_BUTTON_RADIUS, key='HELP_MODE',
                                      selected=self.help.enabled, on_click=self.help.toggle)
        crash_button = DialCenter(visible=alert, painter=paint_alert_mark, tint=TINT_ALERT,
                                       radius=HELP_BUTTON_RADIUS, key='CRASH_NOTICE', selected=True,
                                       on_click=self.open_crash_backups)
        return CornerSwitch([help_button, crash_button])

    # ---- crash notice ('!') and logs -------------------------------------------------

    @staticmethod
    def crash_notice():
        """Crash backups the user has not seen (``backup.service``); [] when unknown."""
        try:
            from ...backup.service import SERVICE
            return SERVICE.crash_notice()
        except Exception:
            return []

    def open_crash_backups(self):
        """The '!': the Backup window on *All* with the newest crash backup chosen; the
        notice is acknowledged (the '?' comes back)."""
        notice = self.crash_notice()
        self.actions.set_state('pen_backup_section', 'BACKUPS')
        self.actions.set_state('pen_backup_tab', 'ALL')
        if notice:
            self.actions.select_backup(notice[0]['id'])
        self.open_window('backup')           # opening acknowledges (BackupMenu.opened)
        try:
            from ...backup.service import SERVICE
            SERVICE.acknowledge()
        except Exception:
            pass
        n = len(notice)
        self.actions.set_state('pen_backup_status', f"Blender crashed: {n} backup{'s' if n != 1 else ''} "
                                                    f"to restore (newest chosen)." if n else None)
        self._relayout()

    def log_window_shows(self, channel):
        """The Log window is open on ``channel``."""
        return bool(self.actions.panel_open('log')) and self._get('pen_log_channel', 'layers') == channel

    def open_log(self, channel):
        """A window's log button: the Log window on ``channel`` (tapped again: closed)."""
        from ...model import message_log
        if self.log_window_shows(channel):
            self.toggle_window('log')
            return
        self.actions.set_state('pen_log_channel', channel)
        self.actions.set_state('pen_log_page', 0)
        message_log.get(channel).mark_read()
        self.open_window('log')
        self._relayout()

    def _help_anchor(self, theme):
        """Center of the '?': on the dial's bottom-left diagonal (``HELP_BUTTON_*``)."""
        r = self.menu.panel.content.rect
        a = math.radians(HELP_BUTTON_ANGLE)
        d = theme.px(HELP_BUTTON_DISTANCE)
        return r.cx + math.cos(a) * d, r.cy + math.sin(a) * d

    # ---- state -----------------------------------------------------------------------

    def _value(self, channel):
        try:
            return self.actions.get_value(channel)
        except Exception:
            return 0

    def _get(self, key, default=None):
        try:
            value = self.actions.get_state(key)
        except Exception:
            return default
        return default if value is None else value

    def busy(self):
        """A flyout or the confirmation is open, or something is dragged."""
        return (self.flyout is not None or self.confirm_dialog.is_open
                or any(ov.dragging is not None for _w, ov in self.windows.values()))

    def reset(self):
        """End drags, close flyouts, forget hover (session end / bar hidden)."""
        self.end_drag()
        self.confirm_dialog.close()
        self.close_flyout()
        self.layers_menu.end_blend_preview()
        for _window, overlay in self.windows.values():
            overlay.hot = None
            overlay.pressed = None
            overlay.pointer_widget = None
        self.frame_cache.invalidate()

    def handle(self, event):
        """Forward a :class:`~.kit.UIEvent` (region coords); True when an element used it."""
        self.modifiers = (bool(event.shift), bool(event.ctrl))   # read by taps (the Layers window's selection)
        used = self._handle(event)
        try:   # the blend popup's hover preview follows the pointer
            self.layers_menu.sync_blend_preview(self.overlay.hot if self.flyout is not None else None)
        except Exception as exc:
            print(f"Pixel Painter: blend preview failed: {exc}")
        self._note_event(event, used)
        return used

    def _note_event(self, event, used):
        """Invalidate the cached picture when the event may have changed it: anything used or
        not a pointer move, and pointer moves over (or just off) an element -- hover. Moves
        over the canvas (the cursor, painting) keep it."""
        if event.type in _QUIET_EVENTS and not used:
            return
        if (used or event.type not in _MOVE_EVENTS or self.busy() or self._move is not None
                or self._resize is not None or self._drag is not None or self.drag_preview is not None):
            self.frame_cache.invalidate()
            self._over_ui = True    # the next move off the elements redraws (hover ends)
            return
        over = any(ov.root.visible and ov.root.pick(event.x, event.y) is not None
                   for _window, ov in self.windows.values())
        if over or self._over_ui:
            self.frame_cache.invalidate()
        self._over_ui = over

    def _handle(self, event):
        self.help.track(event)
        stack = [ov for ov in self._stack() if ov.root.visible]
        for overlay in stack:
            if overlay.dragging is not None:
                return overlay.handle(event) == RUNNING
        if event.type == 'LEFTMOUSE' and event.value == PRESS:
            for overlay in stack:   # a press off an input field commits it
                overlay.blur_unless_over(event.x, event.y)
        elif event.type not in POINTER_TYPES:
            for overlay in stack:   # typing goes to the input field being edited
                if overlay.focus is not None:
                    if overlay.handle(event) == RUNNING:
                        return True
                    break
        if self.confirm_dialog.is_open:
            # Modal: only the dialog reacts; a press elsewhere, ESC or right click cancel.
            if event.value == PRESS and event.type in {'ESC', 'RIGHTMOUSE'}:
                self.confirm_dialog.close()
                self.overlay.layout()
                return True
            if event.value == PRESS and event.type == 'LEFTMOUSE':
                hit = self.root.pick(event.x, event.y)
                if not _is_inside(hit, self.confirm_dialog.panel):
                    self.confirm_dialog.close()
                    self.overlay.layout()
                    return True
            self.overlay.handle(event)
            return event.type in {'LEFTMOUSE', 'RIGHTMOUSE', 'ESC', 'MOUSEMOVE'}
        if self.flyout is not None and event.value == PRESS:
            if event.type in {'ESC', 'RIGHTMOUSE'}:
                self.close_flyout()
                return True
            if event.type == 'LEFTMOUSE':
                hit = self.root.pick(event.x, event.y)
                if hit is None:
                    self.close_flyout()
                    return True  # a tap outside only closes the flyout
                if not _is_inside(hit, self.flyout) and hit is not self.flyout_opener:
                    self.close_flyout()
        for overlay in stack:
            if overlay.handle(event) == RUNNING:
                return True
        return False

    # ---- drawing -----------------------------------------------------------------------

    def draw(self):
        shown = [overlay for overlay in reversed(self._stack()) if overlay.root.visible]
        for overlay in shown:
            overlay.draw(drag_layer=False)
        for overlay in shown:     # a dragged slider's radial slider: on top of every window
            overlay.draw_drag_layer()
        with draw.blend_mode('ALPHA'):
            self._draw_drag_readout()
            self._draw_arm_hint()
            self._draw_spacing_flash()
            self._draw_save_report()
            self._draw_color_drag()
            self.help.draw()      # help mode: the hovered control's callout, on top

