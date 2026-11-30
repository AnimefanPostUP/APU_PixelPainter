"""Curve windows: one shared design for every curve the pen UI edits -- the brush's custom
falloff, the jitter distribution, the Extras window's curves. Each menu gets its own
:class:`CurveWindow` instance (a floating window: movable, lockable, resizable, kept open)
built from a :class:`CurveTarget` (what it edits, its title and icon); all of them share
the presets (``model/curve_presets.py``, user presets in ``curve_presets.json``).

Layout, top to bottom:

* the title plate: the icon and the title naming what the curve is for (the falloff: the
  active tool, with its icon); lock, '?', X, resize triangle;
* *Edit* | *Draw* (grouped), the small red *Reset* (back to the chosen preset, or linear
  without one) and, in the top-right corner, the chosen preset's name ("*" once edited);
* the curve box (``kit.CurveEditor``): Edit -- drag dots; drag a new one out of the dot
  well (top right) between two dots; drag one onto the trash (bottom right) to delete it.
  Draw -- draw the curve;
* a row of the first built-in presets (buttons showing just the curve) and *Presets*,
  which opens this window's popup with every preset (built-in and saved ones) and
  *Save / Delete*.

*Save / Delete* opens the :class:`CurvePresetManager` -- one popup for all curve windows
(only one can be open): a name field with Save (overwrites a preset of that name; a
built-in's name stores an override), and the saved presets of the curve's kind, each with
a delete button (tap twice). Editing a curve never changes a stored preset.
"""

from ...kit import Column, Grid, Row, TextBlock, TextField, Widget
from ...kit import draw
from ...kit.curve import CurveEditor
from ...kit.form import text_left
from ...kit.theme import mix, with_alpha
from ...kit.widget import _resolve
from ....model import curve_presets
from ....utils import curve_library
from ..icons.modifiers import paint_modifiers
from ..icons.palettes import paint_trash
from ..icons.settings import icon_reset
from ..style import DangerButton, PenButton, PenPanel
from .frame import HintLabel
from .parts import GAP, HELP_SIZE, WindowGroup

CURVE_WIDTH = 236.0                   # the window's content width, unscaled px
CURVE_HEIGHT = 140.0                  # the curve box (with its tray)
CONTROL_HEIGHT = 24.0
MODE_WIDTH = 50.0
RESET_SIZE = 22.0
QUICK_HEIGHT = 26.0
MORE_WIDTH = 56.0
POPUP_COLUMNS = 5
GROUP_WIDTH = 104.0                   # the browser's group buttons
POPUP_CELL = (54.0, 46.0)
MANAGER_WIDTH = 236.0
MODES = (('EDIT', "Edit"), ('DRAW', "Draw"))


class CurveTarget:
    """What a :class:`CurveWindow` edits.

    ``name``: the window's name (state ``pen_<name>_*``); ``kind()``: the curve kind
    (``model/curve_presets.KINDS``; may change, e.g. with the Extras tool); ``title()`` and
    ``painter`` (``painter(dc, x, y, size, alpha)``, its icon); ``points()`` /
    ``set_points(anchors)``; ``save_points()`` the anchors to store (default ``points()``;
    the falloff's keep their handle types); ``sample`` the real curve for drawing (see
    ``CurveEditor``); ``on_open()`` runs when the window opens."""

    def __init__(self, name, *, kind, title, painter, points, set_points, save_points=None, sample=None,
                 tint=(0.85, 0.85, 0.85), on_open=None):
        self.name = name
        self.kind = kind if callable(kind) else (lambda: kind)
        self.title = title if callable(title) else (lambda: title)
        self.painter = painter
        self.points = points
        self.set_points = set_points
        self.save_points = save_points or points
        self.sample = sample
        self.tint = tint
        self.on_open = on_open


def paint_flip(axis):
    """Invert X: a double arrow left <-> right; Invert Y: up <-> down."""
    def paint(dc, x, y, size, alpha):
        theme = dc.theme
        s = min(size * 0.3, theme.px(7.0))
        ink = with_alpha(theme.text, 0.92 * alpha)
        w = max(1.0, theme.px(1.4))
        (dx, dy) = (1.0, 0.0) if axis == 'X' else (0.0, 1.0)
        a, b = (x - dx * s, y - dy * s), (x + dx * s, y + dy * s)
        draw.polyline([a, b], ink, w)
        for (px, py), sign in ((a, -1.0), (b, 1.0)):
            head = s * 0.45
            draw.polyline([(px - dx * head * sign + dy * head, py - dy * head * sign + dx * head), (px, py),
                           (px - dx * head * sign - dy * head, py - dy * head * sign - dx * head)], ink, w)
    return paint


def paint_curve_preview(kind_id, points, tint, frame=True):
    """``painter(dc, x, y, size, alpha)`` drawing ``points`` (a preset) as a small curve."""
    sample = curve_presets.sampler(kind_id, points)

    def paint(dc, x, y, size, alpha):
        theme = dc.theme
        w, h = size * 1.1, size * 0.7
        x0, y0 = x - w * 0.5, y - h * 0.5
        if frame:
            draw.polyline([(x0, y0), (x0 + w, y0)], with_alpha(theme.text_muted, 0.6 * alpha), 1.0)
        steps = 24
        try:
            line = [(x0 + w * i / steps, y0 + h * max(0.0, min(1.0, float(sample(i / steps)))))
                    for i in range(steps + 1)]
        except Exception:
            return
        draw.polyline(line, with_alpha((*tint[:3], 1.0), alpha), max(1.0, theme.px(1.6)))
    return paint


class _ModeGroup(Row):
    """Edit | Draw on one shared plate (a grouped pair)."""

    def draw_self(self, dc):
        theme = dc.theme
        r = self.rect.expand(theme.px(2.0))
        draw.rounded_rect(r, theme.px(9.0), with_alpha(mix(theme.surface_dark, (0, 0, 0, 1), 0.3), dc.alpha))


class _NameLabel(Widget):
    """One line of text in a fixed box: the chosen preset's name (right-aligned, the
    window's top-right corner) or a saved preset's name (``align='left'``, the manager)."""

    def __init__(self, text, *, width, height, align='right', muted=True, **kwargs):
        super().__init__(**kwargs)
        self.text = text
        self.size = (width, height)
        self.align = align
        self.muted = muted

    def measure(self, theme):
        return theme.px(self.size[0]), theme.px(self.size[1])

    def draw_self(self, dc):
        theme = dc.theme
        text = str(_resolve(self.text, ""))
        if not text:
            return
        size = theme.px(10.0)
        r = self.rect
        if self.align == 'left':
            x = r.x0 + theme.px(2.0)
        else:
            x = r.x1 - draw.text_size(text, size, theme.font_id)[0] - theme.px(2.0)
        color = theme.text_muted if self.muted else theme.text
        text_left(text, x, r.cy, size, with_alpha(color, dc.alpha), theme.font_id)


class _Rebuilt(Widget):
    """A container whose single child is rebuilt by ``build()`` whenever ``signature()``
    changes (lists of presets: the library and the curve kind change)."""

    def __init__(self, build, signature, **kwargs):
        super().__init__(**kwargs)
        self.build = build
        self.signature = signature
        self._signature = object()
        self._child = None

    def refresh(self, force=False):
        sig = self.signature()
        if force or sig != self._signature or self._child is None:
            self._signature = sig
            self.children = []
            self._child = self.add(self.build())

    def measure(self, theme):
        self.refresh()
        return self._child.measure(theme)

    def arrange(self, rect, theme):
        self.rect = rect
        self.refresh()
        self._child.arrange(rect, theme)


class CurveWindow:
    """One curve window (see the module doc). ``content`` goes into the bar's window frame;
    ``popup`` is its Presets popup (a flyout of the bar's menu layer)."""

    def __init__(self, bar, target):
        self.bar = bar
        self.target = target
        self.mode = 'EDIT'
        t = target
        key = t.name.upper()
        self.editor = CurveEditor(t.points, self._edited, sample=t.sample, mode=lambda: self.mode,
                                  size=(CURVE_WIDTH, CURVE_HEIGHT), curve_color=(*t.tint, 1.0),
                                  key=f'{key}_EDITOR')
        modes = _ModeGroup([PenButton(label, key=f'{key}_{mode}', size=(MODE_WIDTH, CONTROL_HEIGHT),
                                      tint=t.tint, selected=lambda m=mode: self.mode == m,
                                      on_click=lambda m=mode: self._set_mode(m))
                            for mode, label in MODES], gap=2.0)
        reset = DangerButton("Reset", painter=icon_reset, layout='icon', key=f'{key}_RESET',
                             size=(RESET_SIZE, RESET_SIZE), on_click=self.reset)
        flips = [PenButton("", painter=paint_flip(axis), layout='icon', key=f'{key}_FLIP_{axis}',
                           size=(RESET_SIZE, RESET_SIZE), tint=t.tint, on_click=lambda ax=axis: self.flip(ax))
                 for axis in ('X', 'Y')]
        name_width = CURVE_WIDTH - 2 * MODE_WIDTH - 2.0 - 3 * RESET_SIZE - 4 * GAP
        top = Row([modes, reset, *flips, _NameLabel(self.preset_label, width=name_width, height=CONTROL_HEIGHT)],
                  gap=GAP)

        # Bottom: the first built-ins as curve-only buttons, then Presets (the popup).
        count = curve_presets.QUICK_COUNT
        cell = (CURVE_WIDTH - MORE_WIDTH - count * GAP) / count
        quick = [PenButton("", key=f'{key}_QUICK_{i}', layout='icon', size=(cell, QUICK_HEIGHT),
                           painter=self._quick_painter(i), selected=lambda i=i: self._quick_selected(i),
                           on_click=lambda i=i: self._load_quick(i))
                 for i in range(count)]
        self.more = PenButton("Presets", key=f'{key}_PRESETS', size=(MORE_WIDTH, QUICK_HEIGHT), font_size=9.0,
                              selected=lambda: bar.flyout is self.popup,
                              on_click=lambda: bar.toggle_flyout(self.popup, self.more))
        bottom = Row([*quick, self.more], gap=GAP)

        self.content = WindowGroup(t.title, Column([top, self.editor, bottom], gap=GAP + 2.0),
                                   tint=t.tint, painter=t.painter)
        self.popup = self._build_popup()
        self.popup.visible = False

    # ---- state -------------------------------------------------------------------------

    @property
    def a(self):
        return self.bar.actions

    def kind(self):
        return self.target.kind()

    def library(self):
        return curve_library.library()

    def _preset_key(self):
        return f'pen_curve_preset_{self.kind()}'

    def selected_name(self):
        return self.bar._get(self._preset_key(), None)

    def selected_preset(self):
        name = self.selected_name()
        return self.library().find(self.kind(), name) if name else None

    def select(self, name):
        self.a.set_state(self._preset_key(), name)

    def preset_label(self):
        """The chosen preset's name ("*": edited since), "Custom" without one."""
        preset = self.selected_preset()
        if preset is None:
            return "Custom"
        edited = not curve_presets.same_curve(preset.points, self.target.points())
        return preset.name + ("*" if edited else "")

    def flip(self, axis):
        """Invert the curve along ``axis`` ('X': left <-> right, 'Y': up <-> down)."""
        self.target.set_points(curve_presets.flip_points(self.target.save_points(), axis))

    def _set_mode(self, mode):
        self.mode = mode
        self.bar._relayout()

    def _edited(self, points):
        self.target.set_points(points)

    # ---- presets -------------------------------------------------------------------------

    def load(self, preset):
        if preset is None:
            return
        self.load_points(preset.name, preset.points)

    def load_points(self, name, points):
        """A preset of any group into this curve (fitted to its kind: the falloff keeps handle
        types, the others drop them)."""
        pts = curve_presets.normalize(points, curve_presets.kind(self.kind()).handles)
        if pts is None:
            return
        self.target.set_points([tuple(p) for p in pts])
        self.select(name)

    # ---- the sets: the row underneath shows one group, the browser every group ----------

    def own_group(self):
        return curve_presets.kind_group(self.kind())

    def _group_state(self, what):
        return f'pen_{self.target.name}_{what}'

    def quick_group(self):
        """The group the row underneath shows (the window's own kind until another is chosen)."""
        group = self.bar._get(self._group_state('quickset'), None)
        return group if group in dict(curve_presets.groups()) else self.own_group()

    def browse_group(self):
        group = self.bar._get(self._group_state('browse'), None)
        return group if group in dict(curve_presets.groups()) else self.quick_group()

    def browse(self, group):
        self.a.set_state(self._group_state('browse'), group)
        self.bar._relayout()

    def show_underneath(self):
        self.a.set_state(self._group_state('quickset'), self.browse_group())
        self.bar._relayout()

    def group_label(self, group):
        label = dict(curve_presets.groups()).get(group, group)
        return label + (" (this)" if group == self.own_group() else "")

    def reset(self):
        """Back to the chosen preset; linear without one (or when it is gone)."""
        preset = self.selected_preset()
        if preset is not None:
            self.target.set_points([tuple(p) for p in preset.points])
            return
        self.target.set_points([tuple(p) for p in curve_presets.kind(self.kind()).linear])

    def _quick(self, i):
        """``(name, anchors)`` of slot ``i`` of the row underneath (the chosen set)."""
        presets = curve_presets.group_presets(self.library(), self.quick_group())[:curve_presets.QUICK_COUNT]
        return presets[i] if i < len(presets) else None

    def _quick_painter(self, i):
        def paint(dc, x, y, size, alpha):
            preset = self._quick(i)
            if preset is not None:
                paint_curve_preview(self.kind(), preset[1], self.target.tint)(dc, x, y, size, alpha)
        return paint

    def _quick_selected(self, i):
        preset = self._quick(i)
        return preset is not None and preset[0] == self.selected_name()

    def _load_quick(self, i):
        preset = self._quick(i)
        if preset is not None:
            self.load_points(*preset)

    # ---- the Presets popup ----------------------------------------------------------------

    def _popup_signature(self):
        lib = self.library()
        group = self.browse_group()
        return group, self.kind(), tuple(curve_presets.group_presets(lib, group))

    def _build_popup_grid(self):
        kind_id = self.kind()
        key = self.target.name.upper()
        group = self.browse_group()
        cells = [PenButton(name[:12], key=f'{key}_PRESET_{i}', layout='column', size=POPUP_CELL, font_size=8.5,
                           painter=paint_curve_preview(kind_id, points, self.target.tint, frame=False),
                           selected=lambda n=name: self.selected_name() == n,
                           on_click=lambda n=name, p=points: self.load_points(n, p))
                 for i, (name, points) in enumerate(curve_presets.group_presets(self.library(), group))]
        if not cells:
            return TextBlock(["No presets here yet: Save / Delete... keeps", "the curve as one of yours."],
                             size=8.5, width=POPUP_COLUMNS * (POPUP_CELL[0] + GAP))
        return Grid(cells, columns=POPUP_COLUMNS, gap=GAP, align='left')

    def _build_popup(self):
        key = self.target.name.upper()
        groups = Column([PenButton(lambda g=group: self.group_label(g), key=f'{key}_GROUP_{i}', layout='row',
                                   size=(GROUP_WIDTH, CONTROL_HEIGHT), font_size=8.5, tint=self.target.tint,
                                   selected=lambda g=group: self.browse_group() == g,
                                   on_click=lambda g=group: self.browse(g))
                         for i, (group, _label) in enumerate(curve_presets.groups())], gap=2.0)
        grid = _Rebuilt(self._build_popup_grid, self._popup_signature)
        title = TextBlock(lambda: [f"{self.group_label(self.browse_group())}: tap one to use it"], size=9.0,
                          width=POPUP_COLUMNS * (POPUP_CELL[0] + GAP), color=(1.0, 1.0, 1.0, 0.9))
        under = PenButton("Show Underneath", key=f'{key}_SHOW_UNDER', size=(120.0, CONTROL_HEIGHT), font_size=9.0,
                          tint=self.target.tint, selected=lambda: self.quick_group() == self.browse_group(),
                          on_click=self.show_underneath)
        manage = PenButton("Save / Delete...", key=f'{key}_MANAGE', size=(120.0, CONTROL_HEIGHT), font_size=9.0,
                           on_click=lambda: self.bar.curve_manager.open(self, self.more))
        right = Column([title, grid, Row([under, manage], gap=GAP)], gap=GAP + 2.0)
        panel = PenPanel(Row([groups, right], gap=10.0, align='top'), title="Curve Presets (every project)",
                         padding=8.0)
        panel.below_opener = True
        return panel

    def opened(self):
        """The window was opened (``target.on_open``; the library is re-read)."""
        curve_library.load()
        if self.target.on_open is not None:
            self.target.on_open()


class CurvePresetManager:
    """Save / delete curve presets -- one popup for every curve window (opened from a
    window's Presets popup; it serves that window until opened from another)."""

    def __init__(self, bar):
        self.bar = bar
        self.window = None          # the CurveWindow served
        self.name = ""
        self.armed = None           # the preset name whose delete button was tapped once
        self.status = ""
        field = TextField(lambda: self.name, self._set_name, size=(150.0, CONTROL_HEIGHT), font_size=10.0,
                          max_length=curve_presets.NAME_LENGTH, key='CURVE_MANAGER_NAME')
        save = PenButton(self._save_label, key='CURVE_MANAGER_SAVE',
                         size=(MANAGER_WIDTH - 150.0 - GAP, CONTROL_HEIGHT), font_size=9.0, on_click=self.save)
        heading = TextBlock(self._heading, size=HELP_SIZE, width=MANAGER_WIDTH)
        status = HintLabel(lambda: self.status, size=9.0)
        saved = _Rebuilt(self._build_list, self._list_signature)
        self.panel = PenPanel(Column([heading, Row([field, save], gap=GAP), status, saved], gap=GAP + 2.0),
                              title="Save / Delete Presets", padding=8.0, key='CURVE_MANAGER')
        self.panel.below_opener = True
        self.panel.visible = False

    @property
    def is_open(self):
        return self.panel.visible

    def kind(self):
        return self.window.kind() if self.window is not None else 'falloff'

    def library(self):
        return curve_library.library()

    def open(self, window, opener):
        """Show the popup for ``window`` (replaces the Presets popup)."""
        curve_library.load()
        self.window = window
        self.armed = None
        self.status = ""
        preset = window.selected_preset()
        self.name = preset.name if preset is not None and preset.user else ""
        self.bar.close_flyout(relayout=False)
        self.bar.toggle_flyout(self.panel, opener)

    # ---- text ----------------------------------------------------------------------------

    def _heading(self):
        if self.window is None:
            return [""]
        return [f"{curve_presets.kind(self.kind()).label} presets  --  {self.window.target.title()}",
                "Name the current curve and save it:"]

    def _set_name(self, text):
        self.name = curve_presets.clean_name(text)
        self.armed = None

    def _save_label(self):
        exists = bool(self.name) and self.library().find(self.kind(), self.name) is not None
        return "Overwrite" if exists else "Save"

    # ---- saving / deleting -----------------------------------------------------------------

    def save(self):
        if self.window is None:
            return
        name = curve_presets.clean_name(self.name)
        if not name:
            self.status = "Type a name first."
            return
        lib = self.library()
        if not lib.save(self.kind(), name, self.window.target.save_points()):
            self.status = "This curve cannot be saved."
            return
        self.status = f"Saved \"{name}\"." if curve_library.save() else "Could not write the preset file."
        self.window.select(name)
        self.name = name

    def delete(self, name):
        """The first tap arms the button, the second deletes the preset."""
        if self.armed != name:
            self.armed = name
            self.status = f"Tap again to delete \"{name}\"."
            return
        self.armed = None
        lib = self.library()
        builtin = curve_presets.kind(self.kind()).builtin(name) is not None
        if lib.delete(self.kind(), name):
            ok = curve_library.save()
            self.status = ((f"\"{name}\" is the built-in again." if builtin else f"Deleted \"{name}\".")
                           if ok else "Could not write the preset file.")
        self.bar._relayout()

    def _list_signature(self):
        return self.kind(), tuple((p.name, p.points) for p in self.library().user_presets(self.kind())), self.armed

    def _build_list(self):
        presets = self.library().user_presets(self.kind())
        if not presets:
            return TextBlock(["No saved presets of this curve yet."], size=HELP_SIZE, width=MANAGER_WIDTH)
        tint = self.window.target.tint if self.window is not None else (0.85, 0.85, 0.85)
        rows = []
        name_width = MANAGER_WIDTH - 2 * (CONTROL_HEIGHT + 12.0) - 2 * GAP
        for i, p in enumerate(presets):
            preview = PenButton("", key=f'CURVE_MANAGER_LOAD_{i}', layout='icon',
                                size=(CONTROL_HEIGHT + 12.0, CONTROL_HEIGHT),
                                painter=paint_curve_preview(self.kind(), p.points, tint),
                                on_click=lambda n=p.name: self._load(n))
            label = _NameLabel(p.name + ("  (built-in)" if p.builtin else ""), width=name_width,
                               height=CONTROL_HEIGHT, align='left', muted=False)
            armed = self.armed == p.name
            remove = DangerButton("Sure?" if armed else "Delete", key=f'CURVE_MANAGER_DELETE_{i}',
                                  layout='row' if armed else 'icon', size=(CONTROL_HEIGHT + 12.0, CONTROL_HEIGHT),
                                  font_size=8.0, painter=None if armed else paint_trash,
                                  on_click=lambda n=p.name: self.delete(n))
            rows.append(Row([preview, label, remove], gap=GAP))
        return Column(rows, gap=3.0)

    def _load(self, name):
        if self.window is not None:
            self.window.load(self.library().find(self.kind(), name))
            self.name = name


# ---- the pen UI's curve windows --------------------------------------------------------------

EXTRAS_TITLES = {'fill': "Fill Fade-out", 'edge': "Edges Falloff", 'ao': "AO Curve"}


def pen_curve_targets(bar):
    """``{window name: CurveTarget}`` of the pen UI (``metrics.CURVE_WINDOWS``)."""
    from ..icons.extras import paint_ao, paint_edges, paint_fill
    from ..icons.menu import paint_curve
    from ..icons.layers import icon_fx_category
    from ..metrics import FX_TINTS, TINT_CUSTOM, TINT_EXTRAS, TINT_JITTER, TINT_SPACING
    from ..widgets.spacing import paint_jitter
    a = bar.actions

    def falloff_title():
        _tool_id, label, _icon = a.active_tool_info()
        return f"{label} Falloff"

    def falloff_icon(dc, x, y, size, alpha):
        tool_id, _label, has_icon = a.active_tool_info()
        if not (has_icon and bar.icons.draw(tool_id, x, y, size, alpha)):
            paint_curve(dc, x, y, size, alpha)

    extras_icons = {'fill': paint_fill(a.colors, caption=False), 'edge': paint_edges(a.colors, caption=False),
                    'ao': paint_ao(a.colors, caption=False)}

    def extras_icon(dc, x, y, size, alpha):
        extras_icons[a.extras_curve_kind()](dc, x, y, size * 1.3, alpha)

    return {
        'curve_pattern': CurveTarget(
            'curve_pattern', kind='pattern', title="Spacing Pattern", painter=paint_modifiers,
            points=a.pattern_curve_points, set_points=a.set_pattern_curve_points, tint=TINT_SPACING),
        'curve_speed': CurveTarget(
            'curve_speed', kind='speed', title=a.speed_curve_title, painter=paint_modifiers,
            points=a.speed_channel_points, set_points=a.set_speed_channel_points, tint=TINT_SPACING),
        'curve_falloff': CurveTarget(
            'curve_falloff', kind='falloff', title=falloff_title, painter=falloff_icon,
            points=a.custom_curve_points, set_points=a.set_custom_curve_points,
            save_points=a.custom_curve_anchors, sample=a.custom_curve_sampler, tint=TINT_CUSTOM,
            on_open=a.use_custom_falloff),
        'curve_jitter': CurveTarget(
            'curve_jitter', kind=a.jitter_curve_kind, title=a.jitter_curve_title, painter=paint_jitter,
            points=a.jitter_channel_points, set_points=a.set_jitter_channel_points, tint=TINT_JITTER),
        'curve_extras': CurveTarget(
            'curve_extras', kind=a.extras_curve_kind, title=lambda: EXTRAS_TITLES[a.extras_curve_kind()],
            painter=extras_icon, points=lambda: a.extras_curve_points(a.extras_curve_kind()),
            set_points=lambda pts: a.set_extras_curve_points(a.extras_curve_kind(), pts),
            sample=lambda: a.extras_curve_sampler(a.extras_curve_kind()), tint=TINT_EXTRAS),
        'curve_fx': CurveTarget(
            'curve_fx', kind='tone', title=a.layer_fx_curve_title, painter=icon_fx_category('TONE'),
            points=a.layer_fx_curve_points, set_points=a.set_layer_fx_curve_points, tint=FX_TINTS['TONE']),
    }
