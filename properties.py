"""WindowManager properties for Pixel Painter.

Per-tool properties (``pixel_painter_<TOOL>_<channel>[_rmb]`` and their
``use_global`` toggles) are generated from the tool registry, so a newly
registered tool gets its settings automatically.
"""

import bpy

from .model import blend_modes
from .model import falloff
from .model import jitter as jitter_model
from .model import spacing as spacing_model
from .tools.catalog import TOOLS
from .tools.registry import SETTING_CHANNELS
from .utils import persistence_settings
from .utils.blender_utils import redraw_editors
from .utils import settings_service
from .ui.panels import settings_popup as settings_menu
from .ui.kit import color_selector


PREFIX = 'pixel_painter_'

# Defaults of the per-tool value properties.
CHANNEL_VALUE_DEFAULTS = settings_service.CHANNEL_DEFAULTS
# Channels that exist per mouse button (size is shared by LMB and RMB).
BUTTON_CHANNELS = ('modifier', 'strength', 'alpha')


# ---------------------------------------------------------------------------
# Update callbacks
# ---------------------------------------------------------------------------

def _persist(self, context):
    persistence_settings.on_property_update(self, context)


def _apply_curve_preset(context, preset_id):
    preset = falloff.get(preset_id)
    if preset is None or preset.curve_preset is None:
        return
    try:
        brush = context.tool_settings.image_paint.brush
        if brush and hasattr(brush, 'curve_preset'):
            brush.curve_preset = preset.curve_preset
    except Exception:
        pass


def _falloff_updater(prop_name):
    def _update(self, context):
        _apply_curve_preset(context, getattr(self, prop_name))
        _persist(self, context)
    return _update


def _update_mode(self, context):
    """Load the effective settings of the newly selected tool."""
    try:
        from .core import operator as core
        core.apply_active_tool_settings(context)
    except Exception:
        pass
    _persist(self, context)


def _backup_config(self, context):
    """Keep / days / autosave changed: the helper learns them, old backups go now."""
    try:
        from .backup.service import SERVICE
        SERVICE.config_changed()
    except Exception:
        pass
    _persist(self, context)


def _update_pen_color_preview(self, context):
    """Switching Preview discards a pad color that was not applied yet."""
    try:
        from .core.state import STATE
        STATE['pen_color_pending'] = None
    except Exception:
        pass
    _persist(self, context)


def _redraw_mask(self, context):
    """Mask / grid settings: redraw the editors (the overlay changes); persist."""
    redraw_editors(context)
    _persist(self, context)


# ---------------------------------------------------------------------------
# "Active" proxies: read/write whichever value (global or per-tool) is in effect
# ---------------------------------------------------------------------------

def _active_proxy(channel, cast, fallback):
    svc = settings_service.PixelPainterSettingsService()
    getter_fn = getattr(svc, f'get_tool_{channel}')
    setter_fn = getattr(svc, f'set_tool_{channel}')

    def _force_global(wm):
        return bool(wm.pixel_painter_mode == 'SMOOTH' and getattr(wm, 'pixel_painter_temp_smooth_force_global', False))

    def _get(self):
        try:
            return cast(getter_fn(bpy.context, self.pixel_painter_mode, force_global=_force_global(self)))
        except Exception:
            return fallback(self)

    def _set(self, value):
        try:
            setter_fn(bpy.context, self.pixel_painter_mode, value, force_global=_force_global(self))
            from .core import operator as core
            core.apply_active_tool_settings(bpy.context)
        except Exception:
            pass

    return _get, _set


def _selection_state_flag(key):
    def _get(self):
        try:
            from .core.state import STATE
            return bool(STATE.get(key))
        except Exception:
            return False
    return _get


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------

def _factor(name, default, **kwargs):
    return bpy.props.FloatProperty(name=name, min=0.0, max=1.0, default=default, subtype='FACTOR', **kwargs)


# Numbers 1 / 2 as before ('PIXEL' = 0 is gone: Distance with Constant on, model/spacing.migrate).
SPACING_ITEMS = [
    ('FREE', "Distance", "A stamp every Distance pixels along the stroke", 'SNAP_INCREMENT', 1),
    ('TIME', "Time", "A stamp every Interval milliseconds while held, also standing still (airbrush)", 'TEMP', 2),
]


def _spacing_mode_property(name):
    return bpy.props.EnumProperty(name=name, description="When a stroke stamps", items=SPACING_ITEMS,
                                  default=spacing_model.DEFAULT_MODE, update=_persist)


def _jitter_property(name):
    return bpy.props.IntProperty(
        name=name, description="Stamps land at random within this many pixels of the stroke (0 = off)",
        min=0, max=jitter_model.MAX_RADIUS, soft_max=jitter_model.SLIDER_MAX, default=0, update=_persist)


def _spacing_value_properties(prefix, name):
    """``{prefix}spacing_distance`` / ``_interval`` and the ``_spacing_constant`` toggle
    (model/spacing.py)."""
    out = {f'{prefix}{spacing_model.CONSTANT_PROP}': bpy.props.BoolProperty(
        name=f"{name} {spacing_model.CONSTANT_LABEL}",
        description="Every pixel once per stroke, no build-up (Distance and Time)",
        default=spacing_model.CONSTANT_DEFAULT, update=_persist)}
    for mode, suffix in spacing_model.VALUE_PROP.items():
        lo, hi = spacing_model.RANGES[mode]
        out[f'{prefix}{suffix}'] = bpy.props.IntProperty(
            name=f"{name} {spacing_model.LABELS[mode]}",
            description=f"{spacing_model.MODE_LABELS[mode]} spacing: {spacing_model.LABELS[mode].lower()} "
                        f"({spacing_model.UNITS[mode]})",
            min=lo, max=hi, default=spacing_model.DEFAULTS[mode], update=_persist)
    return out


# The falloff of every brush that has one: its property prefix and default preset.
FALLOFF_DEFAULTS = {
    'circle': 'CONSTANT', 'smooth': 'CONSTANT', 'smear': 'CONSTANT', 'spray': 'LINEAR',
    'rust': 'SMOOTH', 'noise_blur': 'SMOOTH', 'pull': 'SMOOTH', 'repair': 'PLATEAU',
    'watercolor': 'SMOOTH',
}

PEN_PRESSURE_DESCRIPTIONS = {
    'size': "Pen pressure scales the brush size",
    'strength': "Pen pressure scales the strength",
    'alpha': "Pen pressure scales the alpha (opacity) written to the canvas",
    'modifier': "Pen pressure scales the modifier (smooth / smear spread)",
}


def _brush_properties():
    """The brush: size, tool, falloffs, spacing, jitter, Modifier, 3D mode."""
    falloffs = {
        f'{key}_falloff': bpy.props.EnumProperty(
            name=f"{key.replace('_', ' ').title()} Falloff", items=falloff.enum_items(), default=default,
            update=_falloff_updater(f'pixel_painter_{key}_falloff'))
        for key, default in FALLOFF_DEFAULTS.items()}
    return {
        'radius': bpy.props.IntProperty(
            name="Radius", description="Brush radius in pixels", min=0, max=64, default=1, update=_persist),
        'mode': bpy.props.EnumProperty(
            name="Mode", items=TOOLS.enum_items(), default=TOOLS.default_id, update=_update_mode),
        **falloffs,
        'falloff_hardness': _factor(
            "Falloff Hardness", falloff.SHAPE_DEFAULT[0],
            description="Shape falloff: full strength out to this part of the radius (1 = hard edge)",
            update=_persist),
        'falloff_sharpness': _factor(
            "Falloff Sharpness", falloff.SHAPE_DEFAULT[1],
            description="Shape falloff: how sharply the fade drops (0 = linear, 1 = sharp)",
            update=_persist),
        'spray_strength': bpy.props.FloatProperty(
            name="Spray Density",
            description="Fraction of the circle area painted per frame (0 = sparse, 1 = full fill)",
            min=0.01, max=1.0, default=0.1, subtype='FACTOR', update=_persist),
        'spacing': _spacing_mode_property("Spacing"),
        **_spacing_value_properties('', "Spacing"),
        'jitter': _jitter_property("Jitter"),
        'jitter_curve': bpy.props.StringProperty(
            name="Jitter Distribution",
            description="Where jittered stamps land: x = distance from the path, y = how likely (\"x,y;x,y\")",
            default=jitter_model.DEFAULT_TEXT, update=_persist),
        'spacing_per_tool': bpy.props.BoolProperty(
            name="Spacing per Tool",
            description="Every tool keeps its own spacing mode, values and Constant toggle (off: all tools share one)",
            default=True, update=_persist),
        'modifier': _factor("Modifier", 0.5, description="Generic modifier value (currently used as Spread)",
                            update=_persist),
        'protect_transparent': bpy.props.BoolProperty(
            name="Protect Transparent", description="Prevent painting on fully transparent pixels (alpha = 0)",
            default=False, update=_persist),
        'view3d_mode': bpy.props.EnumProperty(
            name="3D Mode", description="How brushes map onto the mesh in the 3D Viewport",
            items=[
                ('UV', "UV", "Brushes stay inside the UV island (stop at UV seams)"),
                ('EDGE', "Edge", "Brushes continue over mesh edges onto the connected face, even across UV seams"),
            ],
            default='UV', update=_persist),
    }


def _channel_properties():
    """Size / Strength / Alpha / Modifier: the global values (per mouse button) and the
    ``active_*`` proxies reading / writing whichever value is in effect for the tool."""
    props = {}
    for channel in BUTTON_CHANNELS:
        for suffix in ('', '_rmb'):
            props[f'global_{channel}{suffix}'] = _factor(
                f"Global {channel.title()}{suffix.replace('_rmb', ' RMB')}", CHANNEL_VALUE_DEFAULTS[channel],
                options={'HIDDEN'}, update=_persist)
    props['temp_smooth_force_global'] = bpy.props.BoolProperty(
        name="Temp Smooth Force Global", default=False, options={'HIDDEN'})
    for channel, default in CHANNEL_VALUE_DEFAULTS.items():
        description = f"Active {channel} setter routing to global or local value for current tool"
        if channel == 'size':
            get, set_ = _active_proxy('size', int, lambda wm: int(getattr(wm, 'pixel_painter_radius', 1)))
            props['active_size'] = bpy.props.IntProperty(name="Size", description=description, min=0, max=64,
                                                         get=get, set=set_)
        else:
            get, set_ = _active_proxy(channel, float, lambda wm, d=default: d)
            props[f'active_{channel}'] = _factor(channel.title(), default, description=description,
                                                 get=get, set=set_)
    return props


def _editor_properties():
    """Editor and overlay options: C# backend, layers, selection flags, blend favorites, grid."""
    return {
        'use_native': bpy.props.BoolProperty(
            name="Use C# Backend",
            description="Run pixel-heavy work (painting, smooth / smear, masks, selections) in the compiled "
                        "C# library (native/). Off, or when the library is missing: the Python / NumPy "
                        "implementation",
            default=True, update=_persist),
        'layers_show_image': bpy.props.BoolProperty(
            name="Show Layer Image",
            description="Tapping a layer's picture in the Layers window also shows that layer's own image "
                        "in the Image Editor (tap it again: the texture). While a layer is shown, the "
                        "editor follows the layer you paint on",
            default=False, update=_persist),
        'selection_has_pending': bpy.props.BoolProperty(
            name="Selection Has Pending Preview", options={'HIDDEN'},
            get=_selection_state_flag('selection_pending_action')),
        'selection_stencil_mode': bpy.props.BoolProperty(
            name="Selection Stencil Mode", options={'HIDDEN'},
            get=_selection_state_flag('selection_stencil_mode')),
        'blend_favorites': bpy.props.EnumProperty(
            name="Blend Favorites", description="Select blend modes shown in the Favorites block",
            items=blend_modes.enum_items(), options={'ENUM_FLAG'}, default=set(blend_modes.DEFAULT_FAVORITES),
            update=_persist),
        'settings_tab': bpy.props.EnumProperty(
            name="Settings Category", description="Category shown in the settings popup",
            items=settings_menu.tab_enum_items(), default=settings_menu.SETTINGS_TABS[0][0], update=_persist),
        'grid_opacity': _factor(
            "Grid Opacity", 0.0, description="Opacity of the pixel grid overlay (0 = hidden, 1 = fully opaque)",
            update=_redraw_mask),
        'grid_show': bpy.props.BoolProperty(
            name="Show Grid", description="Show the pixel grid overlay (at Grid Opacity)", default=True,
            update=_redraw_mask),
    }


def _pen_properties():
    """The pen bar: pressure, placement, help mode, color pad and color selector."""
    pressure = {f'pen_pressure_{channel}': bpy.props.BoolProperty(
        name=f"Pressure {channel.title()}", description=description, default=False, update=_persist)
        for channel, description in PEN_PRESSURE_DESCRIPTIONS.items()}
    return {
        **pressure,
        'pen_pressure_min': _factor(
            "Minimum Pressure", 0.0,
            description="Multiplier at the lightest touch (0 = pressure is the multiplier, "
                        "higher = light strokes stay stronger)",
            update=_persist),
        'pen_bar': bpy.props.BoolProperty(
            name="Pen Bar",
            description="On-canvas controls for pens: drag knobs, tap buttons, press-drag-release menus",
            default=False, update=_persist),
        'pen_bar_side': bpy.props.EnumProperty(
            name="Pen Bar Side", description="Bottom corner of the editor the pen bar sits in",
            items=[('LEFT', "Left", "Left edge of the editor"), ('RIGHT', "Right", "Right edge of the editor")],
            default='LEFT', update=_persist),
        'help_enabled': bpy.props.BoolProperty(
            name="Help Mode", description="Explain the control or window under the pointer (also with "
                                          "the Help window closed)", default=False, update=_persist),
        'help_placement': bpy.props.EnumProperty(
            name="Help Placement", description="Where the help box shows",
            items=[('FIXED', "Fixed", "One fixed spot per window: underneath it, or another side with room "
                                      "(the same side for all of its controls)"),
                   ('DYNAMIC', "Dynamic", "Beside the window, level with the control under the pointer"),
                   ('CORNER', "Corner", "Always in the editor's bottom-right corner")],
            default='FIXED', update=_persist),
        'help_size': bpy.props.FloatProperty(
            name="Help Size", description="Size of the help box's text", min=0.5, max=2.0, default=0.7,
            update=_persist),
        'help_opacity': _factor(
            "Help Opacity", 0.95, description="Opacity of the help box's background", update=_persist),
        'pen_color_preview': bpy.props.BoolProperty(
            name="Color Pad Preview",
            description="Pen bar color pad only previews: the brush keeps its color until the "
                        "old / new bubble is tapped (off: the pad color applies when the pen is lifted)",
            default=False, update=_update_pen_color_preview),
        'pen_color_drag': bpy.props.BoolProperty(
            name="Drag Colors",
            description="Pen menu: drag colors (primary / secondary, history, palette, the old / new bubble) "
                        "onto palette slots or the primary / secondary color",
            default=True, update=_persist),
        'color_selector_layout': bpy.props.EnumProperty(
            name="Color Selector Layout", description="Shape of the pen bar color selector",
            items=[(i, label, desc) for i, label, desc in color_selector.LAYOUTS],
            default='SHEET', update=_persist),
        'color_selector_model': bpy.props.EnumProperty(
            name="Color Selector Model", description="Color model the color selector works in",
            items=[(i, label, desc) for i, label, desc in color_selector.SELECTOR_MODELS],
            default='HSV', update=_persist),
        'color_selector_sliders': bpy.props.EnumProperty(
            name="Color Selector Sliders", description="Channel sliders shown under the color selector",
            items=[(i, label, desc) for i, label, desc in color_selector.SLIDER_SPACES],
            options={'ENUM_FLAG'}, default=set(), update=_persist),
        'color_selector_sliders_open': bpy.props.BoolProperty(
            name="Show Color Sliders",
            description="Fold out the channel sliders, their input fields and the hex code under the pen color selector",
            default=False, update=_persist),
        'color_pick_mode': bpy.props.EnumProperty(
            name="E Menu", description="The color selector the E key opens (Tab inside it switches)",
            items=[('FULL', "Full", "The color selector with its layout, bars and channel sliders"),
                   ('QUICK', "Quick", "A hue / brightness sheet whose hue loops (the cursor wraps around its "
                                      "left / right end) and a thin saturation bar above it, set by hovering")],
            default='FULL', update=_persist),
    }


def _save_properties():
    """Saving the painted image (ui/operators/image_save.py) and the texture backup (backup/)."""
    return {
        'save_image_method': bpy.props.EnumProperty(
            name="Save Method", description="How the pen menu's Save button stores the painted image",
            items=[
                ('AUTO', "Auto", "Repack a packed image, save an image with a file to it, pack anything else"),
                ('PACK', "Pack", "Always pack the image into the .blend file"),
                ('FILE', "File", "Always write the image to a file (images without one go to the folder below)"),
            ],
            default='AUTO', update=_persist),
        'save_image_folder': bpy.props.StringProperty(
            name="Save Folder",
            description="Folder for images that have no file yet (File method); // = next to the .blend",
            default="//textures/", subtype='DIR_PATH', update=_persist),
        'save_image_blend': bpy.props.BoolProperty(
            name="Also Save Project",
            description="The pen menu's Save also saves the project (.blend) after the image and its layers "
                        "(packed pixels and layers only reach the disk with the .blend)",
            default=False, update=_persist),
        'backup_enabled': bpy.props.BoolProperty(
            name="Texture Backup",
            description="Run the backup program beside Blender: it keeps the unsaved textures in RAM, "
                        "writes them to disk when Blender closes or crashes, and every few minutes "
                        "while you work (Write To Disk Every)",
            default=True, update=_persist),
        'backup_autosave': bpy.props.IntProperty(
            name="Write To Disk Every (min)",
            description="Minutes between writes of the unsaved textures to disk while Blender runs (only when "
                        "something changed; one backup per session, replaced each time), so a power cut or "
                        "a system crash still leaves a backup. 0 = only when Blender closes or crashes",
            min=0, max=60, soft_max=30, default=5, update=_backup_config),
        'backup_keep': bpy.props.IntProperty(
            name="Keep Backups", description="How many backups (one per closed / crashed session) are kept",
            min=1, max=5, default=3, update=_backup_config),
        'backup_days': bpy.props.IntProperty(
            name="Delete After (Days)", description="Delete backups older than this many days (0 = never)",
            min=0, max=365, soft_max=60, default=7, update=_backup_config),
        'backup_interval': bpy.props.IntProperty(
            name="Sync Every (s)", description="Seconds between sending changed textures to the backup program",
            min=5, max=600, soft_max=300, default=30, update=_persist),
        'backup_active_interval': bpy.props.IntProperty(
            name="Active Image Every (s)",
            description="Seconds between sending the image being worked on (shown in an Image Editor, or the "
                        "texture paint canvas) to the backup program; 0 = only with the regular sync",
            min=0, max=300, soft_max=60, default=5, update=_persist),
        'backup_restore_copy': bpy.props.BoolProperty(
            name="Restore As Copy",
            description="Restore into new images instead of replacing the pixels of the image with the same name",
            default=False, update=_persist),
    }


def _mask_properties():
    """The paint mask (tools/mask/)."""
    return {
        'mask_enabled': bpy.props.BoolProperty(
            name="Mask", description="Only paint on the chosen UV islands / mesh parts",
            default=False, update=_redraw_mask),
        'mask_source': bpy.props.EnumProperty(
            name="Mask Source", description="What the mask chooses",
            items=[
                ('UV_ISLAND', "UV Islands", "Choose UV islands (faces connected in the UV map)"),
                ('MESH_PART', "Mesh Parts", "Choose connected mesh parts (loose parts are separate)"),
                ('SHARP', "Sharp Areas", "Choose areas between sharp edges (faces meeting at more than "
                                         "the Sharp Angle)"),
                ('FACE', "Faces", "Choose single faces"),
            ],
            default='UV_ISLAND', update=_redraw_mask),
        'sharp_angle': bpy.props.FloatProperty(
            name="Sharp Angle", description="Sharp Areas (mask and Filling): faces meeting at more than this "
                                            "angle are split into separate areas (degrees)",
            min=1.0, max=180.0, soft_min=5.0, soft_max=90.0, default=30.0, update=_redraw_mask),
        'mask_invert': bpy.props.BoolProperty(
            name="Invert Mask", description="Protect the chosen islands / parts instead of painting only on them",
            default=False, update=_redraw_mask),
        'mask_grow': bpy.props.IntProperty(
            name="Mask Grow", description="Pixels added around every island / part (covers partly covered edge pixels)",
            min=0, max=8, default=0, update=_redraw_mask),
        'mask_show': bpy.props.BoolProperty(
            name="Show Mask", description="Show red stripes over the protected area", default=True, update=_redraw_mask),
        'mask_opacity': bpy.props.FloatProperty(
            name="Mask Opacity", description="How strongly the red stripes cover the protected area",
            min=0.0, max=1.0, default=0.15, subtype='FACTOR', update=_redraw_mask),
        'mask_brush_size': bpy.props.IntProperty(
            name="Mask Brush Size", description="Radius of the mask's Add / Remove brush circle (screen pixels)",
            min=2, max=400, soft_max=200, default=30, update=_redraw_mask),
    }


def _extras_properties():
    """The Special window's Filling tools (tools/extras/)."""
    return {
        'extras_source': bpy.props.EnumProperty(
            name="Filling Source", description="What the Filling tools act on",
            items=[
                ('UV_ISLAND', "UV Islands", "One UV island (faces connected in the UV map)"),
                ('MESH_PART', "Mesh Parts", "All faces connected in the mesh (loose parts are separate)"),
                ('SHARP', "Sharp Areas", "Faces between sharp edges (meeting at more than the Sharp Angle)"),
            ],
            default='UV_ISLAND', update=_redraw_mask),
        'extras_fill_fade': bpy.props.BoolProperty(
            name="Fade Fill", description="Fill also runs past the island / part into its neighbours, fading out",
            default=False, update=_persist),
        'extras_fill_width': bpy.props.IntProperty(
            name="Fill Fade Width", description="How far Fill fades out past the island / part, in texels",
            min=1, max=64, soft_max=32, default=4, update=_persist),
        'extras_fill_curve': bpy.props.StringProperty(
            name="Fill Fade Curve", description="Fill fade-out curve anchors (JSON, model/value_curve.py)",
            default="", options={'HIDDEN'}, update=_persist),
        'extras_edge_width': bpy.props.IntProperty(
            name="Edge Width", description="Width of the Edges band in texels (per side)",
            min=1, max=32, soft_max=16, default=3, update=_persist),
        'extras_edge_source': bpy.props.EnumProperty(
            name="Edges", description="Which model edges the Edges tool paints along",
            items=[
                ('ANGLE', "Angle", "Edges whose faces meet at more than the angle"),
                ('ALL', "All", "Every model edge (open borders included)"),
                ('MARKED', "Marked", "Edges marked sharp"),
            ],
            default='ANGLE', update=_persist),
        'extras_edge_center': bpy.props.EnumProperty(
            name="Edge Placement", description="How the band sits on the edge",
            items=[
                ('BETWEEN', "Symmetric", "The band hugs the edge: the same number of texels on both sides"),
                ('ON', "Pixel Line", "A one-texel line on the edge (snapped to texel centers), "
                                     "the band spreads evenly from it"),
            ],
            default='BETWEEN', update=_persist),
        'extras_edge_angle': bpy.props.FloatProperty(
            name="Sharp Angle", description="Faces meeting at more than this angle make a sharp edge (degrees)",
            min=1.0, max=180.0, soft_min=5.0, soft_max=90.0, default=30.0, update=_persist),
        'extras_edge_curve': bpy.props.StringProperty(
            name="Edges Falloff", description="Edges falloff curve anchors (JSON, model/value_curve.py)",
            default="", options={'HIDDEN'}, update=_persist),
        'extras_edge_fade': bpy.props.BoolProperty(
            name="Fade Edges", description="The Edges band fades out toward its inner side",
            default=True, update=_persist),
        'extras_ao_samples': bpy.props.IntProperty(
            name="AO Samples", description="Rays per texel (more: smoother, slower)",
            min=4, max=512, soft_min=8, soft_max=128, default=32, update=_persist),
        'extras_ao_distance': bpy.props.FloatProperty(
            name="AO Distance", description="How far occluders count, as a share of the mesh's size",
            min=0.01, max=2.0, soft_min=0.02, soft_max=1.0, default=0.25, update=_persist),
        'extras_ao_fade': bpy.props.BoolProperty(
            name="Fade AO", description="Open areas keep their pixels (opacity follows the AO curve)",
            default=True, update=_persist),
        'extras_ao_curve': bpy.props.StringProperty(
            name="AO Curve", description="Ambient occlusion curve anchors (JSON, model/value_curve.py)",
            default="", options={'HIDDEN'}, update=_persist),
    }


def _special_brush_properties():
    """The Special window's brushes (tools/special/)."""
    return {
        'rust_scale': bpy.props.IntProperty(
            name="Rust Scale", description="Rust: size of the patches, in pixels",
            min=1, max=128, soft_min=2, soft_max=48, default=8, update=_persist),
        'rust_coverage': _factor(
            "Rust Coverage", 0.6, description="Rust: how much of the brush gets rust (1 = all, less = patchy)",
            update=_persist),
        'particle_count': bpy.props.IntProperty(
            name="Particle Count", description="Particles: bodies thrown per stamp",
            min=1, max=64, soft_min=1, soft_max=24, default=6, update=_persist),
        'particle_bounces': bpy.props.IntProperty(
            name="Particle Bounces", description="Particles: how often a body bounces off the model (a dent each time)",
            min=0, max=8, soft_min=0, soft_max=6, default=2, update=_persist),
        'particle_size': bpy.props.IntProperty(
            name="Particle Size", description="Particles: radius of the dent each body paints where it hits, in pixels",
            min=0, max=16, soft_min=0, soft_max=8, default=2, update=_persist),
        'particle_amount': _factor(
            "Particle Amount", 1.0, description="Particles: how strongly each dent paints (times the strength)",
            update=_persist),
        'noise_scatter': bpy.props.IntProperty(
            name="Noise Scatter", description="Noise Blur: how far pixels are taken from, in pixels",
            min=1, max=32, soft_min=1, soft_max=16, default=3, update=_persist),
        'noise_grain': _factor(
            "Noise Grain", 0.5, description="Noise Blur: 1 = one random neighbour per pixel (grainy), "
                                           "0 = the average of several (smoother)", update=_persist),
        'pull_mode': bpy.props.EnumProperty(
            name="Pull Mode", description="What the Pull brush does with the pixels under it",
            items=[
                ('DRAG', "Drag", "The pixels follow the cursor"),
                ('PINCH', "Pinch", "Suck the pixels into the brush's center (right button: push)"),
                ('PUSH', "Push", "Push the pixels away from the brush's center (right button: pinch)"),
            ],
            default='DRAG', update=_persist),
        'pull_smooth': bpy.props.BoolProperty(
            name="Pull Smooth", description="Pull: blend between pixels (bilinear) instead of moving whole pixels",
            default=False, update=_persist),
        'repair_mode': bpy.props.EnumProperty(
            name="Repair Mode", description="Where the Repair brush takes its texture from",
            items=[
                ('AUTO', "Auto", "Spot healing: every stamp finds a matching patch around itself"),
                ('SOURCE', "Source", "Healing from the source set with the right button (aligned)"),
            ],
            default='AUTO', update=_persist),
        'repair_texture': _factor(
            "Repair Texture", 1.0, description="Repair: 1 = the source's full texture, 0 = only a smooth fill "
                                              "from the surrounding colors", update=_persist),
        'watercolor_wetness': _factor(
            "Watercolor Wetness", 0.6, description="Watercolor: how much the brush picks up and mixes the colors "
                                                   "under it (wetter paint also goes on thinner and runs more)",
            update=_persist),
        'watercolor_load': _factor(
            "Watercolor Load", 0.3, description="Watercolor: how fast the brush refills with its own color "
                                                "(0 = runs dry and only smears, 1 = always fresh paint)",
            update=_persist),
        'watercolor_bleed': _factor(
            "Watercolor Bleed", 0.4, description="Watercolor: how far the wet paint runs past the brush's edge",
            update=_persist),
    }


def _static_properties():
    return {**_brush_properties(), **_channel_properties(), **_editor_properties(), **_pen_properties(),
            **_save_properties(), **_mask_properties(), **_extras_properties(), **_special_brush_properties()}


def tool_property_defaults(tool_id):
    """``{property_name: default}`` for every per-tool property of ``tool_id``."""
    defaults = {}
    for channel in SETTING_CHANNELS:
        suffixes = ('', '_rmb') if channel in BUTTON_CHANNELS else ('',)
        use_global = TOOLS.uses_global_default(tool_id, channel)
        for suffix in suffixes:
            defaults[f'{PREFIX}{tool_id}_{channel}{suffix}'] = CHANNEL_VALUE_DEFAULTS[channel]
            defaults[f'{PREFIX}{tool_id}_use_global_{channel}{suffix}'] = use_global
    # Jitter: every tool uses the global radius until its own is switched on.
    defaults[f'{PREFIX}{tool_id}_jitter'] = 0
    defaults[f'{PREFIX}{tool_id}_use_global_jitter'] = True
    # Spacing: the tool's own (with Spacing per Tool on) until it is set to the global one.
    defaults[f'{PREFIX}{tool_id}_use_global_spacing'] = False
    return defaults


def _tool_properties(tool):
    props = {}
    for name, default in tool_property_defaults(tool.tool_id).items():
        short = name[len(PREFIX):]
        nice = short.replace('_', ' ').title().replace('Rmb', 'RMB')
        if '_use_global_' in name:
            props[short] = bpy.props.BoolProperty(name=nice, default=default, update=_persist)
        elif name.endswith('_size'):
            props[short] = bpy.props.IntProperty(name=nice, min=0, max=64, default=default, update=_persist)
        elif name.endswith('_jitter'):
            props[short] = _jitter_property(nice)
        else:
            props[short] = _factor(nice, default, update=_persist)
    # Spacing: its own mode and values per tool (unless 'spacing_per_tool' is off).
    props[f'{tool.tool_id}_spacing'] = _spacing_mode_property(f"{tool.label} Spacing")
    # The stroke modifiers of the tool (model/modifiers.py): its values that differ from the
    # defaults, as JSON (the Modifiers window edits the active tool's; custom brushes keep them).
    props[f'{tool.tool_id}_modifiers'] = bpy.props.StringProperty(
        name=f"{tool.label} Modifiers", description="The tool's stroke modifiers (JSON)", default="",
        update=_persist)
    props.update(_spacing_value_properties(f'{tool.tool_id}_', f"{tool.label}"))
    return props


def all_properties():
    props = _static_properties()
    for tool in TOOLS:
        props.update(_tool_properties(tool))
    return props


# Names of properties that hold settings (not runtime proxies/flags) - persisted to disk.
NON_PERSISTED = {
    'temp_smooth_force_global', 'active_size', 'active_strength', 'active_modifier',
    'active_alpha', 'selection_has_pending', 'selection_stencil_mode',
    'mask_enabled',   # starts off: a forgotten mask must not block painting after a restart
}


def spacing_prefixes():
    """Property prefixes holding a spacing: the global one and every tool's."""
    return [PREFIX] + [f'{PREFIX}{tool.tool_id}_' for tool in TOOLS]


def persisted_property_names():
    return [PREFIX + name for name in all_properties() if name not in NON_PERSISTED]


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_registered = []


# Saved in the .blend file (per project), not in settings.json.
SCENE_PROPERTIES = {
    'palettes': lambda: bpy.props.StringProperty(
        name="Pixel Painter Palettes", description="The project's color palettes (JSON, see tools/color_palette.py)",
        default="", options={'HIDDEN'}),
    'mask_selection': lambda: bpy.props.StringProperty(
        name="Pixel Painter Mask", description="Chosen mask faces (JSON, see tools/mask/data.py)",
        default="", options={'HIDDEN'}),
    'mask_exact': lambda: bpy.props.BoolProperty(
        name="Pixel Painter Mask Exact",
        description="The mask's faces are exactly the chosen ones (older files: one face per island)",
        default=False, options={'HIDDEN'}),
    'pen_layout': lambda: bpy.props.StringProperty(
        name="Pixel Painter Pen Layout",
        description="Pen menu windows: open, position, scale, lock (JSON, see tools/pen_layout.py)",
        default="", options={'HIDDEN'}),
}


def register():
    unregister()
    for name, prop in all_properties().items():
        setattr(bpy.types.WindowManager, PREFIX + name, prop)
        _registered.append(PREFIX + name)
    for name, make in SCENE_PROPERTIES.items():
        setattr(bpy.types.Scene, PREFIX + name, make())


def unregister():
    names = list(_registered) or [PREFIX + n for n in all_properties()]
    for full in names:
        if hasattr(bpy.types.WindowManager, full):
            try:
                delattr(bpy.types.WindowManager, full)
            except Exception:
                pass
    _registered.clear()
    for name in SCENE_PROPERTIES:
        if hasattr(bpy.types.Scene, PREFIX + name):
            try:
                delattr(bpy.types.Scene, PREFIX + name)
            except Exception:
                pass


# What Reset Tool Settings puts back (besides every tool's own values, modifiers and spacing):
# the brush and tool settings -- not the pen bar, backup, mask or window options.
RESET_PROPERTIES = (
    'radius', 'mode', *(f'{key}_falloff' for key in FALLOFF_DEFAULTS), 'falloff_hardness', 'falloff_sharpness',
    'spray_strength', 'spacing_per_tool', 'jitter', 'jitter_curve', 'modifier',
    *(f'global_{channel}{suffix}' for channel in BUTTON_CHANNELS for suffix in ('', '_rmb')),
    'temp_smooth_force_global', 'protect_transparent', 'view3d_mode', 'grid_opacity', 'grid_show',
    'help_placement', 'help_enabled', 'help_size', 'help_opacity',
    *(f'pen_pressure_{channel}' for channel in PEN_PRESSURE_DESCRIPTIONS), 'pen_pressure_min',
)


def _spacing_property_names():
    """The spacing mode, Constant toggle and values: the global ones and every tool's."""
    for prefix in spacing_prefixes():
        yield f'{prefix}spacing'
        yield f'{prefix}{spacing_model.CONSTANT_PROP}'
        for suffix in spacing_model.VALUE_PROP.values():
            yield f'{prefix}{suffix}'


def reset_tool_settings(wm):
    """Reset every tool setting to its default (the Reset Tool Settings operator). The values
    are written (not unset), so their update callbacks run as for a change in the UI."""
    names = [PREFIX + name for name in RESET_PROPERTIES]
    for tool in TOOLS:
        names.append(f'{PREFIX}{tool.tool_id}_modifiers')
        names += tool_property_defaults(tool.tool_id)
    names += _spacing_property_names()
    rna = wm.bl_rna.properties
    for name in names:
        if name in rna:
            setattr(wm, name, rna[name].default)
