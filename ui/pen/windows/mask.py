"""The Mask window: one rectangular body of square buttons and round knobs, two lines.

* top: Mask (on / off), Show (the stripes over protected pixels), their Opacity (a knob,
  grayed out while the stripes are hidden);
* bottom: Reset (forget all chosen islands / parts, asks first), Grow (a knob), Invert,
  Edit (choose islands / parts on the canvas);
* only while editing, a column on the right: the source (UV Islands / Mesh Parts /
  Sharp Areas, a tap steps) above the Sharp Angle (with Sharp Areas).
"""

from ...kit import Grid, Row, Spacer
from ..icons.menu import captioned, paint_mask, paint_mask_invert
from ..icons.settings import icon_eye, icon_reset
from ..icons.windows import icon_mask_title, paint_edit, paint_source_name, source_options
from ..metrics import TINT_MASK
from ..style import PenButton
from ..widgets.knob import Knob
from .parts import TITLE_INDENT, ShownColumnGrid, WindowGroup, _Shown

CELL = 38.0                  # a button / knob, unscaled px (as the Special window)
GAP = 4.0
SECTION_GAP = 6.0            # between the buttons and the editing column
OPACITY_KNEE = (0.5, 0.10)   # the first half of the Opacity knob covers 0 .. 10 %
# per-button colors
TINT_MASK_INVERT = (1.00, 0.55, 0.15)   # orange
TINT_MASK_CLEAR = (0.95, 0.30, 0.30)    # red
TINT_MASK_SHOW = (0.45, 0.80, 0.45)     # green
TINT_MASK_EDIT = (0.35, 0.58, 1.00)     # blue


class ShownButton(_Shown, PenButton):
    pass


class ShownKnob(_Shown, Knob):
    pass


def build_mask_window(bar):
    """The Mask window's content (a Group)."""
    a = bar.actions

    def button(key, painter, tint=TINT_MASK, **kwargs):
        return PenButton("", painter=painter, icon_only=True, size=(CELL, CELL), key=f'MASKWIN_{key}', tint=tint,
                         **kwargs)

    show = lambda: bool(a.wm_get('mask_show'))
    opacity = Knob("Opacity", tag="Opacity", value=lambda: a.wm_get('mask_opacity', 0.15),
                   on_value=lambda v: a.wm_set('mask_opacity', round(float(v), 3)), value_range=(0.0, 1.0),
                   knee=OPACITY_KNEE, fmt=lambda v: f"{v * 100:.0f}%" if v >= 0.1 else f"{v * 100:.1f}%",
                   enabled=show, size=CELL, tint=TINT_MASK_SHOW, fill_color=(*TINT_MASK_SHOW, 1.0),
                   key='MASKWIN_OPACITY')
    grow = Knob("Grow", tag="Grow", value=lambda: a.wm_get('mask_grow', 0) or 0,
                on_value=lambda v: a.wm_set('mask_grow', int(round(v))),
                value_range=lambda: a.wm_range('mask_grow')[:2], integer=True,
                fmt=lambda v: f"{int(round(v))} px", size=CELL, tint=TINT_MASK, fill_color=(*TINT_MASK, 1.0),
                key='MASKWIN_GROW')
    buttons = Grid([
        button('MASK', paint_mask, selected=a.mask_enabled, on_click=a.toggle_mask),
        button('SHOW', captioned(icon_eye, "Show"), tint=TINT_MASK_SHOW, selected=show,
               on_click=lambda: a.wm_set('mask_show', not show())),
        opacity,
        Spacer(CELL, CELL),
        button('CLEAR', captioned(icon_reset, "Reset"), tint=TINT_MASK_CLEAR,
               on_click=lambda: bar.confirm(["Forget all chosen islands / parts?"], a.clear_mask, "Reset")),
        grow,
        button('INVERT', paint_mask_invert, tint=TINT_MASK_INVERT, selected=a.mask_inverted,
               on_click=a.toggle_mask_invert),
        button('EDIT', paint_edit, tint=TINT_MASK_EDIT, selected=a.mask_picking, on_click=a.toggle_mask_pick),
    ], columns=4, gap=GAP)

    # Only while editing: the source, the Sharp Angle (with Sharp Areas).
    source = ShownButton("", shown=lambda: True,
                         painter=lambda dc, x, y, size, alpha: paint_source_name(a.mask_source())(dc, x, y, size, alpha),
                         icon_only=True, size=(CELL, CELL), key='MASKWIN_SOURCE', tint=TINT_MASK,
                         on_click=a.toggle_mask_source, options=lambda: source_options(a.mask_source()))
    angle = ShownKnob("Sharp Angle", shown=lambda: a.mask_source() == 'SHARP', tag="Sharp",
                      value=lambda: a.wm_get('sharp_angle', 30.0),
                      on_value=lambda v: a.wm_set('sharp_angle', float(round(v))),
                      value_range=lambda: a.wm_range('sharp_angle')[:2], fmt=lambda v: f"{int(round(v))}°",
                      size=CELL, tint=TINT_MASK, fill_color=(*TINT_MASK, 1.0), key='MASKWIN_SHARP_ANGLE')
    editing = ShownColumnGrid([source, angle], shown=a.mask_picking, cell=CELL, gap=GAP)
    content = Row([buttons, editing], gap=SECTION_GAP, align='top')
    return WindowGroup("Mask", content, tint=TINT_MASK, painter=icon_mask_title, title_indent=TITLE_INDENT)
