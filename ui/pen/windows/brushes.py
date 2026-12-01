"""The Special window: the special brushes (tools/special/) and the Filling tools
(tools/extras/: Fill / Edges / AO) on one rectangular body, opened from the Windows ring.

* the tools on two lines of square buttons -- top Particles, Rust, Noise Blur, Pull,
  Repair, Watercolor (a tap selects the brush; tapping the selected one goes back to the tool
  before), bottom Fill, Edges, AO (a tap arms the tool, tapping the armed one disarms it);
  each can also be dragged into one of the pen menu's tool slots;
* right of them a tall button opening the Tool Settings window
  (``ui/pen/windows/tool_settings.py``): the options of the tool last touched.

Size, strength, alpha, the modifier and the falloff stay on the pen menu. Under the
tools a one-line hint / the last Filling result, shown only while the window's log
button is on.
"""

from ...kit import Column, Grid, Row, TextBlock
from ..icons.brushes import BRUSH_PAINTERS, paint_brushes_title
from ..icons.extras import paint_ao, paint_edges, paint_fill
from ..icons.windows import paint_tool_settings
from ..metrics import TINT_BRUSHES, TINT_EXTRAS_TOOLS, TINT_TOOL_SETTINGS, TINT_TOOLS
from ..style import PenButton
from ..widgets.tool_slots import DragButton
from .parts import HELP_SIZE, TITLE_INDENT, WindowGroup
from ....tools.pen.actions.brushes import FILLING_TOOLS as EXTRAS_TOOLS, SPECIAL_TOOLS

CELL = 38.0              # a tool button, unscaled px
GAP = 4.0
SECTION_GAP = 6.0        # between the tools and the settings button
SETTINGS_WIDTH = 20.0    # the settings button right of the tools
ROW_GAP = 6.0            # the status line under the tools
STATUS_WIDTH = len(SPECIAL_TOOLS) * CELL + (len(SPECIAL_TOOLS) - 1) * GAP

HINTS = {
    'RUST': "Left: primary patches into secondary; right: swapped.",
    'PARTICLES': "Bodies bounce off the model, denting it; their paths show.",
    'NOISE_BLUR': "Pixels take random neighbours: a grainy blur.",
    'PULL': "Drag pixels along, pinch them in or push them out.",
    'REPAIR': "Paint over flaws. Right button: set a source.",
    'WATERCOLOR': "Wet paint: picks up and mixes the colors it crosses.",
}


def build_brushes_window(bar):
    """The Special window's content (a Group)."""
    a = bar.actions
    colors = a.colors
    shown_tool = a.settings_tool

    # ---- the tools, two lines: the special brushes, the Filling tools.
    tools = []
    for tool_id in SPECIAL_TOOLS:
        tools.append(DragButton("", bar=bar, item=tool_id, painter=BRUSH_PAINTERS[tool_id](colors), icon_only=True,
                                size=(CELL, CELL), tint=TINT_TOOLS, key=f'BRUSHES_{tool_id}',
                                selected=lambda t=tool_id: a.special_selected(t),
                                on_click=lambda t=tool_id: a.toggle_special(t)))
    filling_painters = {'FILL': paint_fill(colors), 'EDGES': paint_edges(colors), 'AO': paint_ao(colors)}
    for mode in EXTRAS_TOOLS:
        tools.append(DragButton("", bar=bar, item=mode, painter=filling_painters[mode], icon_only=True,
                                size=(CELL, CELL), tint=TINT_EXTRAS_TOOLS, key=f'EXTRAS_{mode}',
                                selected=lambda m=mode: a.extras_selected(m),
                                on_click=lambda m=mode: a.toggle_extras_mode(m)))
    tool_grid = Grid(tools, columns=len(SPECIAL_TOOLS), gap=GAP)

    settings = PenButton("", painter=paint_tool_settings, icon_only=True, size=(SETTINGS_WIDTH, 2 * CELL + GAP),
                         key='BRUSHES_SETTINGS', tint=TINT_TOOL_SETTINGS,
                         selected=lambda: a.panel_open('toolsettings'),
                         on_click=lambda: bar.toggle_window('toolsettings'))

    body = Row([tool_grid, settings], gap=SECTION_GAP, align='top')

    def status_lines():
        tool_id = shown_tool()
        if tool_id in EXTRAS_TOOLS:
            text = a.extras_status()
            if text:
                return [text]
            if a.extras_mode() is None:
                return ["Arm Fill, Edges or AO."]
            return ["Tap an island / part on the canvas."]
        if tool_id == 'REPAIR' and a.repair_mode() == 'SOURCE' and not a.repair_has_source():
            return ["Right click on the canvas: set the source."]
        return [HINTS.get(tool_id, "Choose a brush, or arm Fill / Edges / AO.")]

    status = TextBlock(status_lines, size=HELP_SIZE, width=STATUS_WIDTH, key='BRUSHES_STATUS',
                       visible=lambda: bar.log_shown('brushes'))   # only with the log button on
    content = Column([body, status], gap=ROW_GAP)
    return WindowGroup("Special", content, tint=TINT_BRUSHES, painter=paint_brushes_title(colors),
                       title_indent=TITLE_INDENT)
