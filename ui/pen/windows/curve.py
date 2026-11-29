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
POPUP_COLUMNS = 4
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
        name_width = CURVE_WIDTH - 2 * MODE_WIDTH - 2.0 - RESET_SIZE - 2 * GAP
        top = Row([modes, reset, _NameLabel(self.preset_label, width=name_width, height=CONTROL_HEIGHT)], gap=GAP)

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

    def _set_mode(self, mode):
        self.mode = mode
        self.bar._relayout()

    def _edited(self, points):
        self.target.set_points(points)

    # ---- presets -------------------------------------------------------------------------

    def load(self, preset):
        if preset is None:
            return
        self.target.set_points([tuple(p) for p in preset.points])
        self.select(preset.name)

    def reset(self):
        """Back to the chosen preset; linear without one (or when it is gone)."""
        preset = self.selected_preset()
        if preset is not None:
            self.target.set_points([tuple(p) for p in preset.points])
            return
        self.target.set_points([tuple(p) for p in curve_presets.kind(self.kind()).linear])

    def _quick(self, i):
        quick = self.library().quick(self.kind())
        return quick[i] if i < len(quick) else None

    def _quick_painter(self, i):
        def paint(dc, x, y, size, alpha):
            preset = self._quick(i)
            if preset is not None:
                paint_curve_preview(self.kind(), preset.points, self.target.tint)(dc, x, y, size, alpha)
        return paint

    def _quick_selected(self, i):
        preset = self._quick(i)
        return preset is not None and preset.name == self.selected_name()

    def _load_quick(self, i):
        self.load(self._quick(i))

    # ---- the Presets popup ----------------------------------------------------------------

    def _popup_signature(self):
        lib = self.library()
        return self.kind(), tuple((p.name, p.points) for p in lib.entries(self.kind()))

    def _build_popup_grid(self):
        kind_id = self.kind()
        key = self.target.name.upper()
        cells = [PenButton(p.name, key=f'{key}_PRESET_{i}', layout='column', size=POPUP_CELL, font_size=8.5,
                           painter=paint_curve_preview(kind_id, p.points, self.target.tint, frame=False),
                           selected=lambda n=p.name: self.selected_name() == n,
                           on_click=lambda n=p.name: self.load(self.library().find(self.kind(), n)))
                 for i, p in enumerate(self.library().entries(kind_id))]
        return Grid(cells, columns=POPUP_COLUMNS, gap=GAP)

    def _build_popup(self):
        key = self.target.name.upper()
        grid = _Rebuilt(self._build_popup_grid, self._popup_signature)
        manage = PenButton("Save / Delete...", key=f'{key}_MANAGE', size=(140.0, CONTROL_HEIGHT), font_size=9.0,
                           on_click=lambda: self.bar.curve_manager.open(self, self.more))
        panel = PenPanel(Column([grid, manage], gap=GAP + 2.0), title="Presets", padding=8.0)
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
    from ..metrics import TINT_CUSTOM, TINT_EXTRAS, TINT_JITTER, TINT_SPACING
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

    from .modifiers import paint_gradient_icon, paint_modifiers

    return {
        'curve_pattern': CurveTarget(
            'curve_pattern', kind='pattern', title="Spacing Pattern", painter=paint_modifiers,
            points=a.pattern_curve_points, set_points=a.set_pattern_curve_points, tint=TINT_SPACING),
        'curve_gradient': CurveTarget(
            'curve_gradient', kind='gradient', title="Gradient Distribution", painter=paint_gradient_icon,
            points=a.gradient_curve_points, set_points=a.set_gradient_curve_points, tint=TINT_CUSTOM),
        'curve_color': CurveTarget(
            'curve_color', kind='colorjit', title="Color Jitter Shifts", painter=paint_jitter,
            points=a.color_curve_points, set_points=a.set_color_curve_points, tint=TINT_JITTER),
        'curve_falloff': CurveTarget(
            'curve_falloff', kind='falloff', title=falloff_title, painter=falloff_icon,
            points=a.custom_curve_points, set_points=a.set_custom_curve_points,
            save_points=a.custom_curve_anchors, sample=a.custom_curve_sampler, tint=TINT_CUSTOM,
            on_open=a.use_custom_falloff),
        'curve_jitter': CurveTarget(
            'curve_jitter', kind='jitter', title="Jitter Distribution", painter=paint_jitter,
            points=a.jitter_curve_points, set_points=a.set_jitter_curve_points, tint=TINT_JITTER),
        'curve_extras': CurveTarget(
            'curve_extras', kind=a.extras_curve_kind, title=lambda: EXTRAS_TITLES[a.extras_curve_kind()],
            painter=extras_icon, points=lambda: a.extras_curve_points(a.extras_curve_kind()),
            set_points=lambda pts: a.set_extras_curve_points(a.extras_curve_kind(), pts),
            sample=lambda: a.extras_curve_sampler(a.extras_curve_kind()), tint=TINT_EXTRAS),
    }
