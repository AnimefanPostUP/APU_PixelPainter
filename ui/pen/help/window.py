"""The Help window's body (opened by the pen menu's '?', bottom left): the *Help mode*
toggle (``pixel_painter_help_enabled``; help mode follows it alone -- it stays on with the
window closed), a hint and the help box's options -- *Placement* (Fixed / Dynamic /
Corner, ``pixel_painter_help_placement``), *Size* (``_help_size``) and *Opacity*
(``_help_opacity``). The keys ``SET_<property>[_<item>]`` get their help text from the
properties' descriptions, like the Settings window's.
"""

from ...kit import Column, Row, Slider, TextBlock
from ..icons.windows import paint_help
from ..style import PenButton, PlainGroup

PAGE_WIDTH = 240.0
PLACEMENTS = (('FIXED', "Fixed"), ('DYNAMIC', "Dynamic"), ('CORNER', "Corner"))
HINT = ("Point at any control or window to see",
        "what it does. Everything keeps working.")


def build_help_content(bar):
    a = bar.actions
    inner = PAGE_WIDTH - 20.0
    cell = (inner - 2 * 4.0) / len(PLACEMENTS)
    placement = Row([PenButton(label, layout='row', size=(cell, 26.0), key=f"SET_HELP_PLACEMENT_{pid}",
                               selected=lambda p=pid: a.wm_get('help_placement', 'FIXED') == p,
                               on_click=lambda p=pid: a.wm_set('help_placement', p))
                     for pid, label in PLACEMENTS], gap=4.0)
    enabled = lambda: bool(a.wm_get('help_enabled', False))
    toggle = PenButton(lambda: "Help mode: On" if enabled() else "Help mode: Off", painter=paint_help,
                       layout='row', size=(PAGE_WIDTH, 30.0), key='SET_HELP_ENABLED', selected=enabled,
                       on_click=lambda: a.wm_set('help_enabled', not enabled()))
    size = Slider("Size", lambda: a.wm_get('help_size', 0.7) or 0.7,
                  lambda v: a.wm_set('help_size', round(float(v), 2)), value_range=(0.5, 2.0),
                  fmt=lambda v: f"{v * 100:.0f}%", size=(inner, 24.0), corner=12.0, radial=False, key='SET_HELP_SIZE')
    opacity = Slider("Opacity", lambda: a.wm_get('help_opacity', 0.95),
                     lambda v: a.wm_set('help_opacity', round(float(v), 2)), value_range=(0.0, 1.0),
                     fmt=lambda v: f"{v * 100:.0f}%", size=(inner, 24.0), corner=12.0, radial=False, key='SET_HELP_OPACITY')
    return Column([
        toggle,
        TextBlock(list(HINT), size=9.0, width=inner, key='HELP_HINT'),
        PlainGroup("Placement", placement, width=PAGE_WIDTH),
        PlainGroup("Box", Column([size, opacity], gap=5.0), width=PAGE_WIDTH),
    ], gap=8.0)
