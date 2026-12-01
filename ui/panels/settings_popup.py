"""Settings popup: rarely changed options, grouped in tabs (tab bar at the bottom).

Opened by ``image.pixel_painter_open_settings`` (the pen bar's *Settings*
button, the N-panel and the tool header). It is a popover panel, so it works
in the Image Editor and the 3D Viewport alike and redraws when a tab changes.
The selected tab is ``pixel_painter_settings_tab`` (remembered).

To add a category: add an item to ``SETTINGS_TABS`` and a ``_draw_<id>``
function to ``_TAB_DRAWERS``.
"""

import bpy
from bpy.types import Operator, Panel

from ...model import blend_modes
from ...tools.catalog import TOOLS, falloff_property_for
from ...utils.blender_utils import redraw_editors
from .tool_settings import draw_falloff_section

SETTINGS_PANEL_ID = "IMAGE_PT_pixel_painter_settings"

# (id, label, icon) -- order = order in the header bar.
SETTINGS_TABS = (
    ('COLOR', "Color Selector", 'COLOR'),
    ('TOOLS', "Tools", 'TOOL_SETTINGS'),
    ('BLENDING', "Blending", 'OVERLAY'),
    ('FALLOFF', "Falloff", 'SMOOTHCURVE'),
    ('PEN', "Pen", 'GREASEPENCIL'),
    ('DISPLAY', "Display", 'HIDE_OFF'),
    ('PERFORMANCE', "Performance", 'MEMORY'),
    ('BACKUP', "Backup", 'FILE_BACKUP'),
    ('SHORTCUTS', "Shortcuts", 'INFO'),
)


def tab_enum_items():
    return [(tab_id, label, f"{label} settings", icon, i) for i, (tab_id, label, icon) in enumerate(SETTINGS_TABS)]


def _hints(layout, lines):
    col = layout.column(align=True)
    col.scale_y = 0.8
    for line in lines:
        col.label(text=line)


# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------

def _draw_color(layout, context):
    wm = context.window_manager
    layout.label(text="Layout")
    row = layout.row(align=True)
    row.scale_y = 1.2
    row.prop(wm, "pixel_painter_color_selector_layout", expand=True)
    row = layout.row(align=True)
    row.label(text="Color Model")
    row.prop(wm, "pixel_painter_color_selector_model", expand=True)
    row = layout.row(align=True)
    row.label(text="Sliders")
    sliders = row.row(align=True)
    sliders.operator("image.pixel_painter_color_sliders_none", text="None",
                     depress=not wm.pixel_painter_color_selector_sliders)
    sliders.prop(wm, "pixel_painter_color_selector_sliders", expand=True)
    _hints(layout, (
        "Used by the pen bar color pad and the E color selector.",
        "Every part is swiped like a touchpad (pen friendly); a tap jumps.",
        "Sliders: RGB / HSV / HSL channel bars under the selector (any combination).",
    ))
    row = layout.row(align=True)
    row.label(text="E Menu")
    row.prop(wm, "pixel_painter_color_pick_mode", expand=True)
    _hints(layout, (
        "Quick: hue / brightness sheet (the hue loops around), saturation bar above it.",
        "Tab inside the E menu switches.",
    ))

    layout.separator()
    layout.label(text="Pen Color Selector")
    layout.prop(wm, "pixel_painter_pen_color_preview", text="Preview", toggle=True, icon='HIDE_OFF')
    _hints(layout, (
        "On: the pad only previews; the brush keeps its color",
        "until the old / new bubble is tapped (applies it).",
        "Off: the pad color applies when the pen is lifted;",
        "tapping the bubble makes it the new reference.",
    ))


_CHANNELS = (("size", "Size", False), ("strength", "Strength", True),
             ("alpha", "Alpha", True), ("modifier", "Modifier", True))


def _draw_tools(layout, context):
    wm = context.window_manager
    mode = wm.pixel_painter_mode

    layout.label(text="Tool")
    grid = layout.grid_flow(row_major=True, columns=4, even_columns=True, align=True)
    for tool in TOOLS:
        grid.prop_enum(wm, "pixel_painter_mode", tool.tool_id)

    layout.separator()
    layout.label(text=f"Per-Tool Settings: {TOOLS.get(mode).label}")
    box = layout.box().column(align=True)
    for channel, label, slider in _CHANNELS:
        row = box.row(align=True)
        use_global = f'pixel_painter_{mode}_use_global_{channel}'
        row.prop(wm, use_global, text=f"Global {label}", toggle=True)
        sub = row.row(align=True)
        sub.enabled = not getattr(wm, use_global, True)
        sub.prop(wm, f'pixel_painter_{mode}_{channel}', text=label, slider=slider)
    _hints(layout, ("Global: the tool uses the shared value.",))

    layout.separator()
    layout.label(text="Spacing")
    box = layout.box().column(align=True)
    box.prop(wm, "pixel_painter_spacing_per_tool", toggle=True)
    from ...core.state import SETTINGS
    mode_prop, value_prop = SETTINGS.spacing_props(wm, mode)
    row = box.row(align=True)
    row.prop(wm, mode_prop, expand=True)
    box.prop(wm, value_prop)
    box.prop(wm, SETTINGS.spacing_constant_prop(wm, mode), toggle=True, icon='NOCURVE')
    _hints(layout, ("Distance: a stamp every N px along the stroke.",
                    "Time: a stamp every Interval ms while held.",
                    "Constant (both modes): every pixel once, no build-up.",
                    "Per tool: every tool keeps its own spacing."))

    layout.separator()
    layout.operator("image.pixel_painter_reset_tool_settings", text="Reset Tool Settings", icon='LOOP_BACK')

    layout.separator()
    _draw_mask(layout, context)


def _draw_mask(layout, context):
    from ...core.state import STATE
    wm = context.window_manager
    layout.label(text="Paint Mask (pen menu, top right)", icon='MOD_MASK')
    row = layout.row(align=True)
    row.prop(wm, "pixel_painter_mask_enabled", text="Mask", toggle=True)
    row.prop(wm, "pixel_painter_mask_invert", text="Invert", toggle=True, icon='ARROW_LEFTRIGHT')
    row.prop(wm, "pixel_painter_mask_show", text="Show", toggle=True, icon='HIDE_OFF')
    sub = layout.row()
    sub.enabled = wm.pixel_painter_mask_show
    sub.prop(wm, "pixel_painter_mask_opacity", text="Mask Opacity", slider=True)
    row = layout.row(align=True)
    row.prop(wm, "pixel_painter_mask_source", expand=True)
    if wm.pixel_painter_mask_source == 'SHARP':
        layout.prop(wm, "pixel_painter_sharp_angle", text="Sharp Angle")
    layout.prop(wm, "pixel_painter_mask_grow", text="Grow (px)")
    row = layout.row(align=True)
    picking = bool(STATE.get('mask_picking'))
    row.operator("image.pixel_painter_mask_pick", text="Done Editing" if picking else "Edit on Canvas",
                 icon='RESTRICT_SELECT_OFF', depress=picking)
    row.operator("image.pixel_painter_mask_clear", text="Clear", icon='X')
    layout.operator("object.pixel_painter_mask_edit_mode", text="Select in Edit Mode", icon='EDITMODE_HLT')
    _hints(layout, (
        "Edit: tap islands / parts on the canvas to toggle them (drag: several);",
        "Select in Edit Mode: choose faces with Blender's tools, then Finish.",
        "Only the chosen ones are painted; Invert protects them instead.",
        "Uses the active and the selected mesh objects. Chosen parts are saved",
        "in the .blend. Grow: extra pixels around each island (edge pixels).",
    ))


def _draw_blending(layout, context):
    wm = context.window_manager
    brush = context.tool_settings.image_paint.brush
    if brush:
        row = layout.row(align=True)
        row.label(text="Blend Mode")
        row.prop(brush, "blend", text="")
        layout.separator()

    layout.label(text="Favorites (Shift+W pie, pen menu beside Redo)")
    split = layout.box().split(factor=0.5, align=True)
    columns = (
        (split.column(align=True), (("Common", 'COMMON'), ("Contrast", 'CONTRAST'))),
        (split.column(align=True), (("Math", 'MATH'), ("HSL/HSV", 'HSL'))),
    )
    for col, groups in columns:
        for i, (title, group) in enumerate(groups):
            if i:
                col.separator()
            col.label(text=title)
            for blend in blend_modes.ids(group):
                col.prop_enum(wm, "pixel_painter_blend_favorites", blend)


def _draw_falloff(layout, context):
    wm = context.window_manager
    layout.label(text="Falloff per Tool")
    box = layout.box().column(align=True)
    for tool in TOOLS:
        if not tool.falloff_property:
            continue
        row = box.split(factor=0.35, align=True)
        row.label(text=tool.label)
        row.prop(wm, tool.falloff_property, text="")

    layout.separator()
    prop_name = falloff_property_for(wm.pixel_painter_mode)
    layout.label(text=f"Active Tool: {TOOLS.get(wm.pixel_painter_mode).label}")
    draw_falloff_section(layout, context, prop_name)
    if getattr(wm, prop_name) != 'CUSTOM':
        _hints(layout, ("Pick 'Custom' to edit the falloff curve.",))


_PRESSURE_CHANNELS = (("size", "Size"), ("strength", "Strength"), ("alpha", "Alpha"), ("modifier", "Modifier"))


def _draw_pen(layout, context):
    wm = context.window_manager
    layout.prop(wm, "pixel_painter_pen_bar", text="Pen Bar", toggle=True, icon='GREASEPENCIL')
    row = layout.row(align=True)
    row.label(text="Default Side")
    row.prop_enum(wm, "pixel_painter_pen_bar_side", 'LEFT', text="Left")
    row.prop_enum(wm, "pixel_painter_pen_bar_side", 'RIGHT', text="Right")
    layout.operator(RESET_PEN_UI_OPERATOR, icon='LOOP_BACK')

    layout.separator()
    layout.label(text="Pen Pressure Affects", icon='STYLUS_PRESSURE')
    row = layout.row(align=True)
    for channel, text in _PRESSURE_CHANNELS:
        row.prop(wm, f"pixel_painter_pen_pressure_{channel}", text=text, toggle=True)
    layout.prop(wm, "pixel_painter_pen_pressure_min", text="Minimum Pressure", slider=True)

    layout.separator()
    layout.label(text="Save Image (pen menu, top right)", icon='FILE_TICK')
    row = layout.row(align=True)
    row.prop(wm, "pixel_painter_save_image_method", expand=True)
    folder = layout.row(align=True)
    folder.enabled = wm.pixel_painter_save_image_method == 'FILE'
    folder.prop(wm, "pixel_painter_save_image_folder", text="Folder")
    layout.prop(wm, "pixel_painter_save_image_blend", text="Also Save Project (.blend)", toggle=True, icon='BLENDER')
    _hints(layout, (
        "Auto: repack packed images, save images with a file, pack new ones.",
        "Pack: always pack into the .blend. File: always write a file;",
        "images without one go to the folder (// = next to the .blend).",
        "Packed pixels only reach the disk when the .blend is saved.",
    ))
    layout.operator("image.pixel_painter_save_image", text="Save Image Now", icon='FILE_TICK')

    layout.separator()
    layout.label(text="Pen Bar Usage")
    _hints(layout.box(), (
        "Size: press and drag up/down; S / A / M: press or drag",
        "Background: drag to move the menu / color selector",
        "Corner triangle: drag to resize; padlock: lock both",
        "Reset Pen UI: default size and position",
        "Color: shows the color selector (swipe, tap jumps)",
        "Bubble: old/new color (tap: accept new)",
        "Colors: tap to paint with it, arrows swap them",
        "Color history (along the circle): tap to paint with it",
        "Falloff field (beside Redo): in = hard, out = soft; top = linear, bottom = sharp",
        "Curve (beside Custom falloff): edit / draw the curve, load presets",
        "Settings: opens this menu",
        "Save (top right): saves the image; dot = unsaved",
        "Picker: arm, then tap the canvas",
        "Blend: press, drag onto entry, lift",
        "RMB: pen paints the secondary color",
    ))


def _draw_display(layout, context):
    wm = context.window_manager
    row = layout.row(align=True)
    row.prop(wm, "pixel_painter_grid_show", text="", icon='MESH_GRID')
    row.prop(wm, "pixel_painter_grid_opacity", text="Grid Opacity", slider=True)


def _draw_performance(layout, context):
    from ...utils import native
    wm = context.window_manager
    available = native.available()
    row = layout.row()
    row.enabled = available
    row.prop(wm, "pixel_painter_use_native", toggle=True)
    box = layout.box()
    if not available:
        box.label(text=native.status(), icon='ERROR')
        box.label(text="Using the Python implementation.")
    elif wm.pixel_painter_use_native:
        box.label(text=native.status() + ": painting, filters, masks and selections run in C#.", icon='CHECKMARK')
    else:
        box.label(text=native.status() + ", but disabled: using the Python implementation.", icon='INFO')
    _hints(layout, ("Both backends give the same result; the C# one is much faster on large textures",
                    "and large brushes. Rebuild with native/build.ps1, then restart Blender."))



def _draw_backup(layout, context):
    """The texture backup (backup/); the pen menu's Backup window has the same controls."""
    import time
    from ...backup.service import SERVICE
    wm = context.window_manager
    layout.prop(wm, "pixel_painter_backup_enabled", toggle=True, icon='FILE_BACKUP')
    st = SERVICE.status()
    box = layout.box()
    if st['running']:
        row = box.row()
        row.label(text=f"Running (pid {st['pid']}): {st['images']} texture(s), "
                       f"{st['bytes'] / 1048576.0:.1f} MB in RAM", icon='CHECKMARK')
        row = box.row(align=True)
        row.operator("image.pixel_painter_backup_sync", text="Sync Now", icon='FILE_REFRESH')
        row.operator("image.pixel_painter_backup_now", text="Backup Now", icon='FILE_TICK')
    elif wm.pixel_painter_backup_enabled:
        box.label(text=st['error'] or "Starting...", icon='TIME')
    else:
        box.label(text="Off: textures are not backed up.", icon='INFO')
        if st['error']:
            box.label(text=st['error'], icon='ERROR')
    col = layout.column(align=True)
    col.prop(wm, "pixel_painter_backup_keep")
    col.prop(wm, "pixel_painter_backup_days")
    col.prop(wm, "pixel_painter_backup_autosave")
    col.prop(wm, "pixel_painter_backup_interval")
    col.prop(wm, "pixel_painter_backup_active_interval")
    layout.prop(wm, "pixel_painter_backup_restore_copy")
    saves = SERVICE.saves()
    box = layout.box()
    if not saves:
        box.label(text="No backups in the cache.")
    for save in saves:
        when = time.strftime("%b %d %H:%M", time.localtime(float(save.get('timestamp', 0.0))))
        reason = {'crash': "crashed", 'closed': "closed", 'manual': "manual",
                  'auto': "auto"}.get(save.get('reason'), save.get('reason', ""))
        blend = bpy.path.basename(save.get('blend') or "") or "(unsaved file)"
        row = box.row(align=True)
        from ...backup import bundle as bundle_mod
        row.label(text=f"{when}  {reason}  {blend}  ({len(bundle_mod.group(save.get('images', [])))} textures)")
        op = row.operator("image.pixel_painter_backup_restore", text="Restore", icon='RECOVER_LAST')
        op.save_id = save['id']
        op.as_copy = wm.pixel_painter_backup_restore_copy
        row.operator("image.pixel_painter_backup_delete", text="", icon='TRASH').save_id = save['id']
    row = layout.row()
    row.operator("image.pixel_painter_backup_clear", text="Clear Cache", icon='TRASH')
    row.operator("wm.path_open", text="Open Folder", icon='FILE_FOLDER').filepath = SERVICE.root()
    _hints(layout, ("A separate program keeps unsaved textures in RAM and writes them to disk every few",
                    "minutes and when Blender closes or crashes. Restore them here after a restart."))


_SHORTCUTS = (
    ("LMB", "Paint with primary color"),
    ("RMB", "Paint with secondary color"),
    ("Select: Drag LMB", "Create or move selection"),
    ("Select: Edge/Corner Drag", "Resize selection box"),
    ("Select: RMB", "Clear selection box"),
    ("Select: Ctrl+C / Ctrl+V", "Copy and paste selection"),
    ("Hold Shift", "Smooth while held"),
    ("Hold Alt", "Line draw while held"),
    ("Hold Ctrl", "Pick image color"),
    ("Shift+1..9", "Select tool"),
    ("E", "Open color selector (selected layout)"),
    ("Shift+E", "Open strength/alpha bubble"),
    ("W", "Open brush type menu"),
    ("Shift+W", "Open blend mode pie"),
    ("Ctrl+Z", "Undo"),
    ("Ctrl+Shift+Z", "Redo"),
    ("Q / Esc", "Exit tool"),
)


def _draw_shortcuts(layout, context):
    col = layout.column(align=True)
    for key_text, action_text in _SHORTCUTS:
        row = col.split(factor=0.4, align=True)
        row.label(text=key_text)
        row.label(text=action_text)


_TAB_DRAWERS = {
    'COLOR': _draw_color,
    'TOOLS': _draw_tools,
    'BLENDING': _draw_blending,
    'FALLOFF': _draw_falloff,
    'PEN': _draw_pen,
    'DISPLAY': _draw_display,
    'PERFORMANCE': _draw_performance,
    'BACKUP': _draw_backup,
    'SHORTCUTS': _draw_shortcuts,
}


# ---------------------------------------------------------------------------
# Popup
# ---------------------------------------------------------------------------

class IMAGE_PT_pixel_painter_settings(Panel):
    """Pixel Painter settings: the selected category, with the category bar below it."""
    bl_idname = SETTINGS_PANEL_ID
    bl_space_type = 'IMAGE_EDITOR'
    bl_region_type = 'HEADER'
    bl_label = "Pixel Painter Settings"
    bl_ui_units_x = 30

    def draw(self, context):
        wm = context.window_manager
        layout = self.layout
        layout.use_property_split = False
        layout.use_property_decorate = False

        layout.label(text="Pixel Painter Settings", icon='PREFERENCES')

        drawer = _TAB_DRAWERS.get(wm.pixel_painter_settings_tab)
        if drawer is not None:
            drawer(layout.column(), context)

        # Tab bar at the bottom, so switching tabs only resizes the content
        # above it and the bar itself doesn't jump.
        layout.separator()
        tabs = layout.row(align=True)
        tabs.scale_y = 1.25
        tabs.prop(wm, "pixel_painter_settings_tab", expand=True)


class PixelPainterOpenSettingsOperator(Operator):
    """Open the Pixel Painter settings"""
    bl_idname = "image.pixel_painter_open_settings"
    bl_label = "Pixel Painter Settings"

    tab: bpy.props.EnumProperty(
        name="Tab", items=[('KEEP', "Keep", "Open the last used tab")]
        + [(t, label, "") for t, label, _icon in SETTINGS_TABS],
        default='KEEP', options={'SKIP_SAVE'})

    def execute(self, context):
        if self.tab != 'KEEP':
            context.window_manager.pixel_painter_settings_tab = self.tab
        bpy.ops.wm.call_panel(name=SETTINGS_PANEL_ID, keep_open=True)
        return {'FINISHED'}


class PixelPainterColorSlidersNoneOperator(Operator):
    """Hide all channel sliders under the color selector"""
    bl_idname = "image.pixel_painter_color_sliders_none"
    bl_label = "No Sliders"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        context.window_manager.pixel_painter_color_selector_sliders = set()
        return {'FINISHED'}


RESET_PEN_UI_OPERATOR = "image.pixel_painter_reset_pen_ui"


class PixelPainterResetPenUIOperator(Operator):
    """Reset the size and position of the pen menu and the color selector"""
    bl_idname = RESET_PEN_UI_OPERATOR
    bl_label = "Reset Pen UI"

    def execute(self, context):
        from ...core.state import STATE
        from ..pen.metrics import LAYOUT_STATE
        STATE.update(LAYOUT_STATE)
        redraw_editors(context)
        return {'FINISHED'}


def draw_settings_button(layout, text="Settings"):
    """Button opening the settings popup (N-panel / header)."""
    layout.popover(panel=SETTINGS_PANEL_ID, text=text, icon='PREFERENCES')


classes = (
    IMAGE_PT_pixel_painter_settings,
    PixelPainterOpenSettingsOperator,
    PixelPainterColorSlidersNoneOperator,
    PixelPainterResetPenUIOperator,
)
