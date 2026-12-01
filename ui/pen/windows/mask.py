"""The Mask window: one rectangular body of square buttons and round knobs, three lines.

* top: the Mask's On / Off switch, Show (the stripes over protected pixels) fused with their
  Opacity (a knob, grayed out while the stripes are hidden),
  Pick (tap islands / parts on the canvas);
* middle: Reset (a small round button: forget all chosen faces, asks first), Grow (a
  knob), Invert,
  and only while a selection tool runs, under Pick, the source (UV Islands / Mesh Parts /
  Sharp Areas / Faces, a tap steps) -- its cell stays empty otherwise; right of it the
  Sharp Angle (with Sharp Areas);
* bottom, the other selection tools: Add / Remove (a screen brush turning faces on / off),
  its Size (a knob, screen px) and Edit Mode (choose the faces with Blender's own tools,
  then Finish on the viewport).

While Edit Mask is on for a layer with a model mask, the window edits that mask (its title
says so): the selection tools, Reset, Grow and Invert act on it; On / Off and Show stay
the paint mask's.
"""

from ...kit import Column, Row, Spacer
from ..icons.menu import captioned, paint_mask_invert
from ..icons.settings import icon_eye, icon_reset
from ..icons.windows import (MASK_SOURCES, icon_mask_title, paint_edit, paint_edit_mode, paint_mask_brush,
                             paint_source_name, source_options)
from ..metrics import TINT_MASK
from ..style import PenButton, fmt_degrees, fmt_px
from ..widgets.knob import Knob
from .parts import TITLE_INDENT, DialCenter, FusedRow, Slot, SwitchButton, WindowGroup

CELL = 38.0                  # a button / knob, unscaled px (as the Special window)
GAP = 4.0
OPACITY_KNEE = (0.5, 0.10)   # the first half of the Opacity knob covers 0 .. 10 %
SIZE_RANGE = (2, 400)        # the brush circle's radius, screen px
SIZE_KNEE = (0.5, 0.2)       # the first half of the Size knob covers up to ~80 px
RESET_SCALE = 0.6            # Reset: a round button, 60% of a cell
# per-button colors
TINT_MASK_INVERT = (1.00, 0.55, 0.15)   # orange
TINT_MASK_CLEAR = (0.95, 0.30, 0.30)    # red
TINT_MASK_SHOW = (0.45, 0.80, 0.45)     # green
TINT_MASK_EDIT = (0.35, 0.58, 1.00)     # blue
TINT_MASK_ADD = (0.45, 0.85, 0.45)      # green
TINT_MASK_REMOVE = (0.95, 0.40, 0.40)   # red


def build_mask_window(bar):
    """The Mask window's content (a Group)."""
    a = bar.actions

    def button(key, painter, tint=TINT_MASK, **kwargs):
        return PenButton("", painter=painter, icon_only=True, size=(CELL, CELL), key=f'MASKWIN_{key}', tint=tint,
                         **kwargs)

    def tool_button(key, tool, painter, tint):
        return button(key, painter, tint=tint, selected=lambda: a.mask_tool() == tool,
                      on_click=lambda: a.toggle_mask_tool(tool))

    show = lambda: bool(a.wm_get('mask_show'))
    opacity = Knob("Opacity", tag="Opacity", value=lambda: a.wm_get('mask_opacity', 0.15),
                   on_value=lambda v: a.wm_set('mask_opacity', round(float(v), 3)), value_range=(0.0, 1.0),
                   knee=OPACITY_KNEE, fmt=lambda v: f"{v * 100:.0f}%" if v >= 0.1 else f"{v * 100:.1f}%",
                   enabled=show, size=CELL, tint=TINT_MASK_SHOW, fill_color=(*TINT_MASK_SHOW, 1.0),
                   key='MASKWIN_OPACITY')
    grow = Knob("Grow", tag="Grow", value=lambda: a.mask_grow() or 0,
                on_value=a.set_mask_grow, value_range=a.mask_grow_range, integer=True,
                fmt=fmt_px, size=CELL, tint=TINT_MASK, fill_color=(*TINT_MASK, 1.0),
                key='MASKWIN_GROW')
    # Only while a selection tool runs: the source under Pick, the Sharp Angle (with Sharp Areas) right of it.
    source = PenButton("", visible=a.mask_picking,
                       painter=lambda dc, x, y, size, alpha: paint_source_name(a.mask_source())(dc, x, y, size, alpha),
                       icon_only=True, size=(CELL, CELL), key='MASKWIN_SOURCE', tint=TINT_MASK,
                       on_click=a.toggle_mask_source, options=lambda: source_options(a.mask_source(), MASK_SOURCES))
    angle = Knob("Sharp Angle", tag="Sharp", value=lambda: a.wm_get('sharp_angle', 30.0),
                 on_value=lambda v: a.wm_set('sharp_angle', float(round(v))),
                 value_range=lambda: a.wm_range('sharp_angle')[:2], fmt=fmt_degrees,
                 size=CELL, tint=TINT_MASK, fill_color=(*TINT_MASK, 1.0), key='MASKWIN_SHARP_ANGLE')
    show_button = button('SHOW', captioned(icon_eye, "Show"), tint=TINT_MASK_SHOW, selected=show,
                         on_click=lambda: a.wm_set('mask_show', not show()))
    what = lambda: "this layer's model mask" if a.mask_target_is_layer() else "the paint mask"
    reset = DialCenter(painter=icon_reset, tint=TINT_MASK_CLEAR, radius=CELL * 0.5 * RESET_SCALE, key='MASKWIN_CLEAR',
                       on_click=lambda: bar.confirm([f"Forget all faces chosen for {what()}?"], a.clear_mask, "Reset"))
    size = Knob("Brush Size", tag="Size", value=a.mask_brush_size, on_value=a.set_mask_brush_size,
                value_range=SIZE_RANGE, knee=SIZE_KNEE, integer=True, fmt=fmt_px, size=CELL, tint=TINT_MASK,
                fill_color=(*TINT_MASK, 1.0), key='MASKWIN_BRUSH_SIZE')
    top = Row([
        SwitchButton(a.mask_enabled, a.toggle_mask, size=(CELL, CELL), caption="Mask", key='MASKWIN_MASK'),
        FusedRow([show_button, opacity], gap=GAP),       # the stripes and how strong they show
        tool_button('EDIT', 'PICK', paint_edit, TINT_MASK_EDIT),
    ], gap=GAP)
    middle = Row([
        Slot(reset, CELL),        # round, smaller: not pressed by accident
        grow,
        button('INVERT', paint_mask_invert, tint=TINT_MASK_INVERT, selected=a.mask_inverted,
               on_click=a.toggle_mask_invert),
        Slot(source, CELL),       # keeps its cell while hidden
    ], gap=GAP)
    bottom = Row([
        tool_button('ADD', 'ADD', paint_mask_brush(True), TINT_MASK_ADD),
        tool_button('REMOVE', 'REMOVE', paint_mask_brush(False), TINT_MASK_REMOVE),
        size,
        button('EDIT_MODE', paint_edit_mode, tint=TINT_MASK_EDIT, selected=a.mask_editmode_running,
               on_click=a.start_mask_editmode),
    ], gap=GAP)
    buttons = Column([top, middle, bottom], gap=GAP)
    sharp = Column([Spacer(CELL, CELL), angle], gap=GAP,
                   visible=lambda: a.mask_picking() and a.mask_source() == 'SHARP')
    content = Row([buttons, sharp], gap=GAP, align='top')
    title = lambda: a.mask_target_label() if a.mask_target_is_layer() else "Mask"
    return WindowGroup(title, content, tint=TINT_MASK, painter=icon_mask_title, title_indent=TITLE_INDENT)
