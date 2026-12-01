"""The Tool Settings window: the options of one tool, opened from the Special window's
settings button or the Windows ring.

It shows the tool last touched (``BrushesActions.settings_tool``): the selected tool, or
a Filling tool tapped in the Special window. Its options are square buttons and round
knobs (:class:`Knob`: a tap on the track sets the value, dragging opens the radial slider
with the full name and value), two elements high, filled column by column: options
several tools use first (Filling: Source, All, Fade, Curve, the Sharp Angle), those of
only one tool last. A tool without options here says so (more tools get theirs later:
add their items below, shown with ``is_tool(<id>)``).
"""

from ...kit import Column, TextBlock
from ..icons.brushes import icon_auto, icon_drag, icon_pinch, icon_pixels, icon_push, icon_smooth, icon_source
from ..icons.extras import (icon_all_edges, icon_angle, icon_curve, icon_fade, icon_marked, icon_pixel_line,
                            icon_symmetric, paint_all)
from ..icons.menu import captioned
from ..icons.windows import paint_source_name, paint_tool_settings, source_options
from ..metrics import (CUSTOM_TINT_AMOUNT, TINT_CUSTOM, TINT_EXTRAS_ALL, TINT_EXTRAS_EDGES, TINT_EXTRAS_OPTIONS,
                       TINT_EXTRAS_SOURCE, TINT_EXTRAS_VALUES, TINT_TOOL_SETTINGS)
from ..style import PenButton, fmt_count, fmt_degrees, fmt_percent, fmt_px
from ..widgets.knob import Knob
from .parts import TITLE_INDENT, ColumnGrid, WindowGroup
from ....tools.pen.actions.brushes import FILLING_TOOLS as EXTRAS_TOOLS

CELL = 38.0              # an option button / knob, unscaled px (as the Special window)
GAP = 4.0
TINT_FADE = TINT_CUSTOM  # the Fade buttons and Fill's fade width: yellow
# The step-through buttons' choices: (value, caption, icon), the first the default.
EDGE_SOURCES = (('ANGLE', "Angle", icon_angle), ('ALL', "All", icon_all_edges), ('MARKED', "Marked", icon_marked))
EDGE_CENTERS = (('BETWEEN', "Symmetric", icon_symmetric), ('ON', "Pixel line", icon_pixel_line))
PULL_SMOOTH = ((False, "Pixel", icon_pixels), (True, "Smooth", icon_smooth))
PULL_MODES = (('DRAG', "Drag", icon_drag), ('PINCH', "Pinch", icon_pinch), ('PUSH', "Push", icon_push))
REPAIR_MODES = (('AUTO', "Auto", icon_auto), ('SOURCE', "Source", icon_source))
NAME_SIZE = 10.0
EMPTY_WIDTH = 2 * CELL + GAP + 80.0


def build_tool_settings_window(bar):
    """The Tool Settings window's content (a Group)."""
    a = bar.actions
    shown_tool = a.settings_tool

    def is_tool(tool_id):
        return lambda: shown_tool() == tool_id

    is_filling = lambda: shown_tool() in EXTRAS_TOOLS

    # ---- shared options first, then those of one tool only.
    items = []

    def button(key, painter, shown, on_click, tint, selected=None, caption=None, **kwargs):
        if caption is not None:
            painter = captioned(painter, caption)
        items.append(PenButton("", visible=shown, painter=painter, icon_only=True, size=(CELL, CELL), key=key,
                                 tint=tint, selected=selected, on_click=on_click, **kwargs))

    def knob(label, tag, name, lo, hi, fmt, shown, key=None, integer=True, color=TINT_EXTRAS_VALUES,
             enabled=True, value_range=None):
        def set_value(v):
            a.wm_set(name, int(round(v)) if integer else round(float(v), 2))
        items.append(Knob(label, visible=shown, tag=tag, value=lambda: a.wm_get(name, lo), on_value=set_value,
                               value_range=value_range or (lo, hi), fmt=fmt, integer=integer, size=CELL,
                               tint=color, fill_color=(*color, 1.0), enabled=enabled,
                               key=key or f'BRUSHES_{name.upper()}'))

    def cycle(key, prop, choices, shown, tint, current=None):
        """A button stepping through ``choices`` (``(value, label, icon)``, the first the default)
        of the property ``prop``: it shows the current one, its dots which of them it is."""
        values = [value for value, _label, _icon in choices]
        current = current or (lambda: a.wm_get(prop, values[0]))

        def index():
            value = current()
            return values.index(value) if value in values else 0

        def paint(dc, x, y, size, alpha):
            _value, label, icon = choices[index()]
            captioned(icon, label)(dc, x, y, size, alpha)

        button(key, paint, shown, lambda: a.wm_set(prop, values[(index() + 1) % len(values)]), tint,
               options=lambda: (len(values), index()))

    px, count, percent, degrees = fmt_px, fmt_count, fmt_percent, fmt_degrees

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
    knob("Fade width", "Fade", 'extras_fill_width', 1, 32, px, is_tool('FILL'), key='EXTRAS_EXTRAS_FILL_WIDTH',
         color=TINT_FADE, enabled=fill_fade)
    knob("Width", "Width", 'extras_edge_width', 1, 16, px, is_tool('EDGES'), key='EXTRAS_EXTRAS_EDGE_WIDTH')
    knob("Angle", "Angle", 'extras_edge_angle', 5.0, 90.0, degrees, is_tool('EDGES'),
         key='EXTRAS_EXTRAS_EDGE_ANGLE', enabled=lambda: a.wm_get('extras_edge_source', 'ANGLE') == 'ANGLE')
    cycle('EXTRAS_EDGE_CENTER', 'extras_edge_center', EDGE_CENTERS, is_tool('EDGES'), TINT_EXTRAS_OPTIONS)
    cycle('EXTRAS_EDGE_KIND', 'extras_edge_source', EDGE_SOURCES, is_tool('EDGES'), TINT_EXTRAS_EDGES)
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
    cycle('BRUSHES_PULL_SMOOTH', 'pull_smooth', PULL_SMOOTH, is_tool('PULL'), TINT_CUSTOM,
          current=lambda: bool(a.wm_get('pull_smooth', False)))
    cycle('BRUSHES_PULL_MODE', 'pull_mode', PULL_MODES, is_tool('PULL'), TINT_CUSTOM)

    # Repair: Auto <-> Source, Texture.
    cycle('BRUSHES_REPAIR_MODE', 'repair_mode', REPAIR_MODES, is_tool('REPAIR'), TINT_CUSTOM)
    knob("Texture", "Texture", 'repair_texture', 0.0, 1.0, percent, is_tool('REPAIR'), integer=False)

    # Watercolor: Wetness, Load, Bleed.
    knob("Wetness", "Wet", 'watercolor_wetness', 0.0, 1.0, percent, is_tool('WATERCOLOR'), integer=False)
    knob("Load", "Load", 'watercolor_load', 0.0, 1.0, percent, is_tool('WATERCOLOR'), integer=False)
    knob("Bleed", "Bleed", 'watercolor_bleed', 0.0, 1.0, percent, is_tool('WATERCOLOR'), integer=False)

    grid = ColumnGrid(items, cell=CELL, gap=GAP)
    name = TextBlock(lambda: [a.settings_tool_label()], size=NAME_SIZE, color=(1.0, 1.0, 1.0, 0.92))
    empty = TextBlock(["No settings here for this tool yet."], size=9.0, width=EMPTY_WIDTH,
                      visible=lambda: not any(item.visible for item in items), key='TOOLSETTINGS_EMPTY')
    content = Column([name, grid, empty], gap=6.0)
    return WindowGroup("Tool Settings", content, tint=TINT_TOOL_SETTINGS, painter=paint_tool_settings,
                       title_indent=TITLE_INDENT)
