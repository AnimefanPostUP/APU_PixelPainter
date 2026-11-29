"""The Special window: the special brushes (tools/special/) and the Filling tools
(tools/extras/: Fill / Edges / AO) on one rectangular body, opened from the Windows ring.

* left: the tools on two lines of square buttons -- top Particles, Rust, Noise Blur,
  Pull, Repair (a tap selects the brush; tapping the selected one goes back to the tool
  before), bottom Fill, Edges, AO (a tap arms the tool, tapping the armed one disarms it);
* right of them a tall button that extends the window by the *settings* section (on /
  off, kept per project) -- the shown tool's options, two elements high, filled column by
  column: options several tools use first (Filling: Source, All, Fade, Curve, the Sharp
  Angle), those of only one tool last. Sliders are round knobs (:class:`Knob`): a tap on
  the track sets the value, dragging opens the radial slider with the full name and value.

The shown tool is the one last tapped here (a special brush selected elsewhere wins
unless a Filling tool is armed). Size, strength, alpha, the modifier and the falloff
stay on the pen menu. Under the tools a one-line hint / the last Filling result, shown
only while the window's log button is on.
"""

from ...kit import Column, Grid, Row, TextBlock
from ...kit import draw
from ...kit.theme import with_alpha
from ..icons.brushes import (BRUSH_PAINTERS, icon_auto, icon_drag, icon_pinch, icon_pixels, icon_push, icon_smooth,
                             icon_source, paint_brushes_title)
from ..icons.extras import (icon_all_edges, icon_angle, icon_curve, icon_fade, icon_marked, icon_pixel_line,
                            icon_symmetric, paint_ao, paint_all, paint_edges, paint_fill)
from ..icons.menu import captioned
from ..icons.windows import paint_source_name, source_options
from ..metrics import (CUSTOM_TINT_AMOUNT, TINT_BRUSHES, TINT_CUSTOM, TINT_EXTRAS_ALL, TINT_EXTRAS_EDGES,
                       TINT_EXTRAS_OPTIONS, TINT_EXTRAS_SOURCE, TINT_EXTRAS_TOOLS, TINT_EXTRAS_VALUES, TINT_TOOLS)
from ..style import PenButton
from ..widgets.knob import Knob
from .parts import HELP_SIZE, TITLE_INDENT, ColumnGrid, ShownColumnGrid, WindowGroup, _Shown
from ....tools.pen.actions.brushes import FILLING_TOOLS as EXTRAS_TOOLS, SPECIAL_TOOLS

CELL = 38.0              # a tool / option button and a knob, unscaled px
GAP = 4.0
SECTION_GAP = 6.0        # between the tools, the extend button and the settings
EXPAND_WIDTH = 14.0
ROW_GAP = 6.0            # the status line under the tools
STATUS_WIDTH = 5 * CELL + 4 * GAP
TINT_FADE = TINT_CUSTOM  # the Fade buttons and Fill's fade width: yellow
EDGE_SOURCES = (('ANGLE', "Angle"), ('ALL', "All"), ('MARKED', "Marked"))
EDGE_CENTERS = (('BETWEEN', "Symmetric"), ('ON', "Pixel line"))

HINTS = {
    'RUST': "Left: primary patches into secondary; right: swapped.",
    'PARTICLES': "Bodies bounce off the model, denting it; their paths show.",
    'NOISE_BLUR': "Pixels take random neighbours: a grainy blur.",
    'PULL': "Drag pixels along, pinch them in or push them out.",
    'REPAIR': "Paint over flaws. Right button: set a source.",
}


class ShownButton(_Shown, PenButton):
    pass


class ShownKnob(_Shown, Knob):
    pass


class ShownText(_Shown, TextBlock):
    pass


def paint_chevron(opened):
    """The extend button: an arrow to the right (closed) / left (open)."""
    def paint(dc, x, y, size, alpha):
        theme = dc.theme
        s = min(size * 0.3, theme.px(5.0))
        d = -1.0 if opened() else 1.0
        draw.polyline([(x - d * s * 0.5, y + s), (x + d * s * 0.5, y), (x - d * s * 0.5, y - s)],
                      with_alpha(theme.text, 0.92 * alpha), max(1.0, theme.px(1.5)))
    return paint


def build_brushes_window(bar):
    """The Special window's content (a Group)."""
    a = bar.actions
    colors = a.colors
    shown_tool = a.special_window_tool
    expanded = lambda: bool(a.get_state('pen_brushes_expanded'))

    def is_tool(tool_id):
        return lambda: shown_tool() == tool_id

    is_filling = lambda: shown_tool() in EXTRAS_TOOLS

    # ---- the tools, two lines: the special brushes, the Filling tools.
    tools = []
    for tool_id in SPECIAL_TOOLS:
        tools.append(PenButton("", painter=BRUSH_PAINTERS[tool_id](colors), icon_only=True, size=(CELL, CELL),
                               tint=TINT_TOOLS, key=f'BRUSHES_{tool_id}',
                               selected=lambda t=tool_id: a.special_selected(t),
                               on_click=lambda t=tool_id: a.toggle_special(t)))
    filling_painters = {'FILL': paint_fill(colors), 'EDGES': paint_edges(colors), 'AO': paint_ao(colors)}
    for mode in EXTRAS_TOOLS:
        tools.append(PenButton("", painter=filling_painters[mode], icon_only=True, size=(CELL, CELL),
                               tint=TINT_EXTRAS_TOOLS, key=f'EXTRAS_{mode}',
                               selected=lambda m=mode: a.extras_selected(m),
                               on_click=lambda m=mode: a.toggle_extras_mode(m)))
    tool_grid = Grid(tools, columns=len(SPECIAL_TOOLS), gap=GAP)

    expand = PenButton("", painter=paint_chevron(expanded), icon_only=True, size=(EXPAND_WIDTH, 2 * CELL + GAP),
                       key='BRUSHES_EXPAND', selected=expanded,
                       on_click=lambda: a.set_state('pen_brushes_expanded', not expanded()))

    # ---- the settings: shared options first, then those of one tool only.
    items = []

    def button(key, painter, shown, on_click, tint, selected=None, caption=None, **kwargs):
        if caption is not None:
            painter = captioned(painter, caption)
        items.append(ShownButton("", shown=shown, painter=painter, icon_only=True, size=(CELL, CELL), key=key,
                                 tint=tint, selected=selected, on_click=on_click, **kwargs))

    def knob(label, tag, name, lo, hi, fmt, shown, key=None, integer=True, color=TINT_EXTRAS_VALUES,
             enabled=True, value_range=None):
        def set_value(v):
            a.wm_set(name, int(round(v)) if integer else round(float(v), 2))
        items.append(ShownKnob(label, shown=shown, tag=tag, value=lambda: a.wm_get(name, lo), on_value=set_value,
                               value_range=value_range or (lo, hi), fmt=fmt, integer=integer, size=CELL,
                               tint=color, fill_color=(*color, 1.0), enabled=enabled,
                               key=key or f'BRUSHES_{name.upper()}'))

    px = lambda v: f"{int(round(v))} px"
    count = lambda v: f"{int(round(v))}"
    percent = lambda v: f"{v * 100:.0f}%"
    degrees = lambda v: f"{int(round(v))}°"

    # Filling, every tool: the source, All, Fade, Curve; the Sharp Angle with Sharp Areas.
    button('EXTRAS_SOURCE', lambda dc, x, y, size, alpha: paint_source_name(a.extras_source())(dc, x, y, size, alpha),
           is_filling, a.toggle_extras_source, TINT_EXTRAS_SOURCE, options=lambda: source_options(a.extras_source()))
    button('EXTRAS_ALL', paint_all, is_filling, a.extras_run_all, TINT_EXTRAS_ALL)
    fill_fade = lambda: bool(a.wm_get('extras_fill_fade', False))

    def wm_toggle(name, default=True):
        return lambda: a.wm_set(name, not a.wm_get(name, default))

    fades = (('FILL', 'FILL', fill_fade, wm_toggle('extras_fill_fade', False)),
             ('EDGES', 'EDGE', lambda: bool(a.wm_get('extras_edge_fade', True)), wm_toggle('extras_edge_fade')),
             ('AO', 'AO', lambda: bool(a.wm_get('extras_ao_fade', True)), wm_toggle('extras_ao_fade')))
    for mode, key, fade_on, fade_toggle in fades:
        button(f'EXTRAS_{key}_FADE', icon_fade, is_tool(mode), fade_toggle, TINT_FADE, selected=fade_on,
               caption="Fade", tint_amount=CUSTOM_TINT_AMOUNT)
    for mode, key, _on, _toggle in fades:
        button(f'EXTRAS_{key}_CURVE_OPEN', icon_curve, is_tool(mode), lambda: bar.toggle_window('curve_extras'),
               TINT_EXTRAS_OPTIONS, selected=lambda: a.panel_open('curve_extras'), caption="Curve")
    knob("Sharp Angle", "Sharp", 'sharp_angle', 5.0, 90.0, degrees,
         lambda: is_filling() and a.extras_source() == 'SHARP', key='EXTRAS_SHARP_ANGLE',
         color=TINT_EXTRAS_SOURCE, value_range=lambda: a.wm_range('sharp_angle')[:2])

    # Filling, one tool each.
    edge_kind = lambda: a.wm_get('extras_edge_source', 'ANGLE')
    edge_center = lambda: a.wm_get('extras_edge_center', 'BETWEEN')
    knob("Fade width", "Fade", 'extras_fill_width', 1, 32, px, is_tool('FILL'), key='EXTRAS_EXTRAS_FILL_WIDTH',
         color=TINT_FADE, enabled=fill_fade)
    knob("Width", "Width", 'extras_edge_width', 1, 16, px, is_tool('EDGES'), key='EXTRAS_EXTRAS_EDGE_WIDTH')
    knob("Angle", "Angle", 'extras_edge_angle', 5.0, 90.0, degrees, is_tool('EDGES'),
         key='EXTRAS_EXTRAS_EDGE_ANGLE', enabled=lambda: edge_kind() == 'ANGLE')

    center_icons = {'BETWEEN': icon_symmetric, 'ON': icon_pixel_line}
    center_labels = dict(EDGE_CENTERS)
    center_order = [kind for kind, _label in EDGE_CENTERS]

    def paint_placement(dc, x, y, size, alpha):
        kind = edge_center()
        captioned(center_icons.get(kind, icon_symmetric), center_labels.get(kind, "Symmetric"))(dc, x, y, size, alpha)

    def placement_options():
        kind = edge_center()
        return len(center_order), center_order.index(kind) if kind in center_order else 0

    button('EXTRAS_EDGE_CENTER', paint_placement, is_tool('EDGES'),
           lambda: a.wm_set('extras_edge_center', 'ON' if edge_center() == 'BETWEEN' else 'BETWEEN'),
           TINT_EXTRAS_OPTIONS, options=placement_options)

    edge_icons = {'ANGLE': icon_angle, 'ALL': icon_all_edges, 'MARKED': icon_marked}
    edge_order = [kind for kind, _label in EDGE_SOURCES]
    edge_labels = dict(EDGE_SOURCES)

    def edge_kind_index():
        kind = edge_kind()
        return edge_order.index(kind) if kind in edge_order else 0

    def paint_edge_kind(dc, x, y, size, alpha):
        kind = edge_kind()
        captioned(edge_icons.get(kind, icon_angle), edge_labels.get(kind, "Angle"))(dc, x, y, size, alpha)

    button('EXTRAS_EDGE_KIND', paint_edge_kind, is_tool('EDGES'),
           lambda: a.wm_set('extras_edge_source', edge_order[(edge_kind_index() + 1) % len(edge_order)]),
           TINT_EXTRAS_EDGES, options=lambda: (len(edge_order), edge_kind_index()))
    knob("Rays", "Rays", 'extras_ao_samples', 8, 128, count, is_tool('AO'), key='EXTRAS_EXTRAS_AO_SAMPLES')
    knob("Distance", "Dist", 'extras_ao_distance', 0.02, 1.0, percent, is_tool('AO'),
         key='EXTRAS_EXTRAS_AO_DISTANCE', integer=False)

    # The special brushes (no option is shared between them).
    knob("Count", "Count", 'particle_count', 1, 24, count, is_tool('PARTICLES'))
    knob("Bounces", "Bounce", 'particle_bounces', 0, 6, count, is_tool('PARTICLES'))
    knob("Size", "Size", 'particle_size', 0, 8, px, is_tool('PARTICLES'))
    knob("Amount", "Amount", 'particle_amount', 0.0, 1.0, percent, is_tool('PARTICLES'), integer=False)
    knob("Scale", "Scale", 'rust_scale', 2, 48, px, is_tool('RUST'))
    knob("Coverage", "Cover", 'rust_coverage', 0.0, 1.0, percent, is_tool('RUST'), integer=False)
    knob("Scatter", "Scatter", 'noise_scatter', 1, 16, px, is_tool('NOISE_BLUR'))
    knob("Grain", "Grain", 'noise_grain', 0.0, 1.0, percent, is_tool('NOISE_BLUR'), integer=False)

    # Pull: Pixel <-> Smooth, Drag -> Pinch -> Push (a tap steps, dots show which).
    smooth = lambda: bool(a.wm_get('pull_smooth', False))

    def paint_pull_mode(dc, x, y, size, alpha):
        captioned(icon_smooth if smooth() else icon_pixels, "Smooth" if smooth() else "Pixel")(dc, x, y, size, alpha)

    button('BRUSHES_PULL_SMOOTH', paint_pull_mode, is_tool('PULL'), lambda: a.wm_set('pull_smooth', not smooth()),
           TINT_CUSTOM, options=lambda: (2, 1 if smooth() else 0))
    pull_modes = (('DRAG', "Drag", icon_drag), ('PINCH', "Pinch", icon_pinch), ('PUSH', "Push", icon_push))
    pull_order = [m for m, _label, _icon in pull_modes]

    def pull_index():
        mode = a.wm_get('pull_mode', 'DRAG')
        return pull_order.index(mode) if mode in pull_order else 0

    def paint_pull_kind(dc, x, y, size, alpha):
        _mode, label, icon = pull_modes[pull_index()]
        captioned(icon, label)(dc, x, y, size, alpha)

    button('BRUSHES_PULL_MODE', paint_pull_kind, is_tool('PULL'),
           lambda: a.wm_set('pull_mode', pull_order[(pull_index() + 1) % len(pull_order)]),
           TINT_CUSTOM, options=lambda: (len(pull_order), pull_index()))

    # Repair: Auto <-> Source, Texture.
    source = lambda: a.repair_mode() == 'SOURCE'

    def paint_repair_mode(dc, x, y, size, alpha):
        captioned(icon_source if source() else icon_auto, "Source" if source() else "Auto")(dc, x, y, size, alpha)

    button('BRUSHES_REPAIR_MODE', paint_repair_mode, is_tool('REPAIR'), a.toggle_repair_mode, TINT_CUSTOM,
           options=lambda: (2, 1 if source() else 0))
    knob("Texture", "Texture", 'repair_texture', 0.0, 1.0, percent, is_tool('REPAIR'), integer=False)

    settings = ShownColumnGrid(items, shown=expanded)
    body = Row([tool_grid, expand, settings], gap=SECTION_GAP, align='top')

    def status_lines():
        tool_id = shown_tool()
        if tool_id in EXTRAS_TOOLS:
            text = a.extras_status()
            if text:
                return [text]
            if a.extras_mode() is None:
                return ["Arm Fill, Edges or AO."]
            return ["Tap an island / part on the canvas."]
        if tool_id == 'REPAIR' and source() and not a.repair_has_source():
            return ["Right click on the canvas: set the source."]
        return [HINTS.get(tool_id, "")]

    status = ShownText(status_lines, size=HELP_SIZE, width=STATUS_WIDTH, key='BRUSHES_STATUS',
                       shown=lambda: bar.log_shown('brushes'))   # only with the log button on
    content = Column([body, status], gap=ROW_GAP)
    return WindowGroup("Special", content, tint=TINT_BRUSHES, painter=paint_brushes_title(colors),
                       title_indent=TITLE_INDENT)
