"""WindowManager properties for Pixel Painter.

Per-tool properties (``pixel_painter_<TOOL>_<channel>[_rmb]`` and their
``use_global`` toggles) are generated from the tool registry, so a newly
registered tool gets its settings automatically.
"""

import bpy

from .model import blend_modes
from .model import falloff
from .model import jitter as jitter_model
from .model import modifiers as modifier_model
from .model import spacing as spacing_model
from .tools.catalog import TOOLS
from .tools.registry import SETTING_CHANNELS
from .utils import persistence_settings
from .utils import settings_service
from .ui.panels import settings_popup as settings_menu
from .ui.kit import color_selector


PREFIX = 'pixel_painter_'

# Defaults of the per-tool value properties.
CHANNEL_VALUE_DEFAULTS = {'size': 1, 'modifier': 0.5, 'strength': 1.0, 'alpha': 1.0}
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
    try:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type in {'IMAGE_EDITOR', 'VIEW_3D'}:
                    area.tag_redraw()
    except Exception:
        pass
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
            from .core import operator as core
            return bool(core._state.get(key))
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


def _modifier_properties():
    """The stroke modifiers (model/modifiers.py) and the gradient's distribution curve: shared
    by every tool, scaled by the tool's Modifier value (M)."""
    m = modifier_model

    def flag(name, description, default=False):
        return bpy.props.BoolProperty(name=name, description=description, default=default, update=_persist)

    def count(name, description, lo, hi, default):
        return bpy.props.IntProperty(name=name, description=description, min=lo, max=hi, default=default,
                                     update=_persist)

    def factor(name, description, default=0.0):
        return _factor(name, default, description=description, update=_persist)

    def curve(name, description, default):
        return bpy.props.StringProperty(name=name, description=description + ' ("x,y;x,y")', default=default,
                                        update=_persist)

    def choice(name, items, default):
        return bpy.props.EnumProperty(name=name, items=[(i, label, desc) for i, label, desc in items],
                                      default=default, update=_persist)

    props = {
        'gradient_curve': curve("Gradient Distribution", "The mix from the primary (0) to the secondary color (1): "
                                "Step along the gradient, Edge Color from a stamp's center to its edge",
                                m.DEFAULT_GRADIENT_TEXT),
        # pattern
        'mod_pattern': flag("Pattern", "Stamps follow a pattern along the stroke"),
        'mod_pattern_curve': curve("Pattern", "The pattern over its length: x = along it, y = the factor",
                                   m.DEFAULT_PATTERN_TEXT),
        'mod_pattern_length': count("Pattern Length", "Pixels of stroke the pattern spans (then repeats)",
                                    *m.PATTERN_LENGTH, 16),
        # fade
        'mod_fade': flag("Fade", "The stroke ramps up at its start and down after a length"),
        'mod_fade_in': count("Fade In", "Pixels of stroke over which it ramps up (0 = none)", *m.FADE_LENGTH, 24),
        'mod_fade_out_after': count("Fade Out After", "Pixels of stroke before it starts to fade out",
                                    *m.FADE_LENGTH, 96),
        'mod_fade_out': count("Fade Out", "Pixels of stroke over which it ramps down (0 = none)", *m.FADE_LENGTH, 0),
        # by speed
        'mod_speed': flag("By Speed", "Faster strokes get less size / strength / alpha / M"),
        'mod_speed_max': count("Speed", "Pixels per second at which the effect is complete", *m.SPEED_RANGE, 2000),
        'mod_speed_invert': flag("Speed: Inverted", "Faster strokes get more instead of less"),
        # shape and place
        'mod_scatter': count("Scatter", "Stamps per spacing step, each jittered on its own (needs a jitter "
                                        "radius)", 1, 8, 1),
        'mod_dither': flag("Dither", "Stamps paint only the pixels of a dither pattern"),
        'mod_dither_pattern': choice("Dither Pattern", m.DITHER_PATTERNS, 'CHECKER'),
        'mod_dither_level': factor("Dither Level", "The share of pixels the Bayer pattern keeps", 0.5),
        'mod_dither_invert': flag("Dither: Inverted", "The other pixels of the pattern"),
        # color
        'mod_edge': flag("Edge Color", "Inside every stamp the color shifts toward the other color at its outer "
                                       "pixels (the gradient's distribution)"),
        'mod_step': flag("Step", "Every stroke paints the gradient's color at a position that moves on after it"),
        'mod_step_count': count("Step Size 1 / x", "The position moves on by 1 / x of the gradient per stroke",
                                *m.STEP_COUNT, 4),
        'mod_step_pingpong': flag("Step: Ping-Pong", "Back and forth instead of starting over"),
        'mod_step_flip': flag("Step: Flip", "Start at the secondary color instead of the primary"),
        'mod_palette': flag("Palette", "Stamps take the active palette's colors"),
        'mod_palette_mode': choice("Palette Mode", m.PALETTE_MODES, 'ALONG'),
        'mod_palette_length': count("Palette Length", "Pixels of stroke per palette color (Along)",
                                    *m.PALETTE_LENGTH, 8),
        # random per stroke
        'mod_random': flag("Random", "Every stroke starts with random offsets of its color, size, strength, "
                                     "alpha"),
        'mod_random_hue': bpy.props.FloatProperty(
            name="Random Hue", description="Each stroke shifts its hue by up to this many degrees",
            min=0.0, max=m.HUE_RANGE, default=0.0, update=_persist),
    }
    # Jitter per channel: on / off, its range, its distribution curve (the place: its radius is
    # per tool, only the switch here).
    props['mod_jit_place'] = flag("Jitter: Place", "Stamps land at random around the stroke (the radius)", True)
    even = jitter_model.format_points(m.COLOR_CURVE_DEFAULT)
    for channel in m.JITTER_CHANNELS:
        label = m.JITTER_LABELS[channel]
        props[f'mod_jit_{channel}'] = flag(f"Jitter: {label}", f"Every stamp shifts its {label.lower()} at random")
        if channel == 'hue':
            props['mod_jit_hue_range'] = bpy.props.FloatProperty(
                name="Hue Jitter", description="Stamps shift their hue by up to this many degrees",
                min=0.0, max=m.HUE_RANGE, default=30.0, update=_persist)
        else:
            props[f'mod_jit_{channel}_range'] = factor(f"{label} Jitter",
                                                       f"Stamps shift their {label.lower()} by up to this much", 0.25)
        props[f'mod_jit_{channel}_curve'] = curve(f"{label} Jitter Distribution",
                                                  "How big the shifts are: x = the shift's size, y = how likely", even)
    for target in m.PATTERN_TARGETS:
        props[f'mod_pattern_{target}'] = flag(f"Pattern: {target.title()}", f"The pattern scales the {target}",
                                              target == 'strength')
    for target in m.FADE_TARGETS:
        props[f'mod_fade_{target}'] = flag(f"Fade: {target.title()}", f"The fade scales the {target}",
                                           target == 'strength')
    for target in m.SPEED_TARGETS:
        props[f'mod_speed_{target}'] = flag(f"By Speed: {target.title()}", f"The speed scales the {target}",
                                            target == 'size')
    for channel in ('saturation', 'value', 'size', 'strength', 'alpha'):
        props[f'mod_random_{channel}'] = factor(f"Random {channel.title()}",
                                                f"Each stroke changes its {channel} by up to this much")
    return props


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


def _static_properties():
    size_get, size_set = _active_proxy('size', int, lambda wm: int(getattr(wm, 'pixel_painter_radius', 1)))
    strength_get, strength_set = _active_proxy('strength', float, lambda wm: 1.0)
    modifier_get, modifier_set = _active_proxy('modifier', float, lambda wm: 0.5)
    alpha_get, alpha_set = _active_proxy('alpha', float, lambda wm: 1.0)

    return {
        'radius': bpy.props.IntProperty(
            name="Radius", description="Brush radius in pixels", min=0, max=64, default=1, update=_persist),
        'mode': bpy.props.EnumProperty(
            name="Mode", items=TOOLS.enum_items(), default=TOOLS.default_id, update=_update_mode),
        'circle_falloff': bpy.props.EnumProperty(
            name="Circle Falloff", items=falloff.enum_items(), default='CONSTANT',
            update=_falloff_updater('pixel_painter_circle_falloff')),
        'smooth_falloff': bpy.props.EnumProperty(
            name="Smooth Falloff", items=falloff.enum_items(), default='CONSTANT',
            update=_falloff_updater('pixel_painter_smooth_falloff')),
        'smear_falloff': bpy.props.EnumProperty(
            name="Smear Falloff", items=falloff.enum_items(), default='CONSTANT',
            update=_falloff_updater('pixel_painter_smear_falloff')),
        'rust_falloff': bpy.props.EnumProperty(
            name="Rust Falloff", items=falloff.enum_items(), default='SMOOTH',
            update=_falloff_updater('pixel_painter_rust_falloff')),
        'noise_blur_falloff': bpy.props.EnumProperty(
            name="Noise Blur Falloff", items=falloff.enum_items(), default='SMOOTH',
            update=_falloff_updater('pixel_painter_noise_blur_falloff')),
        'pull_falloff': bpy.props.EnumProperty(
            name="Pull Falloff", items=falloff.enum_items(), default='SMOOTH',
            update=_falloff_updater('pixel_painter_pull_falloff')),
        'repair_falloff': bpy.props.EnumProperty(
            name="Repair Falloff", items=falloff.enum_items(), default='PLATEAU',
            update=_falloff_updater('pixel_painter_repair_falloff')),
        'spray_falloff': bpy.props.EnumProperty(
            name="Spray Falloff", items=falloff.enum_items(), default='LINEAR',
            update=_falloff_updater('pixel_painter_spray_falloff')),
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
        **_modifier_properties(),
        'spacing_per_tool': bpy.props.BoolProperty(
            name="Spacing per Tool",
            description="Every tool keeps its own spacing mode, values and Constant toggle (off: all tools share one)",
            default=True, update=_persist),
        'modifier': _factor("Modifier", 0.5, description="Generic modifier value (currently used as Spread)",
                            update=_persist),
        'global_modifier': _factor("Global Modifier", 0.5, options={'HIDDEN'}, update=_persist),
        'global_strength': _factor("Global Strength", 1.0, options={'HIDDEN'}, update=_persist),
        'global_alpha': _factor("Global Alpha", 1.0, options={'HIDDEN'}, update=_persist),
        'global_strength_rmb': _factor("Global Strength RMB", 1.0, options={'HIDDEN'}, update=_persist),
        'global_modifier_rmb': _factor("Global Modifier RMB", 0.5, options={'HIDDEN'}, update=_persist),
        'global_alpha_rmb': _factor("Global Alpha RMB", 1.0, options={'HIDDEN'}, update=_persist),
        'temp_smooth_force_global': bpy.props.BoolProperty(
            name="Temp Smooth Force Global", default=False, options={'HIDDEN'}),
        'active_size': bpy.props.IntProperty(
            name="Size", description="Active size setter routing to global or local value for current tool",
            min=0, max=64, get=size_get, set=size_set),
        'active_strength': _factor(
            "Strength", 1.0, description="Active strength setter routing to global or local value for current tool",
            get=strength_get, set=strength_set),
        'active_modifier': _factor(
            "Modifier", 0.5, description="Active modifier setter routing to global or local value for current tool",
            get=modifier_get, set=modifier_set),
        'active_alpha': _factor(
            "Alpha", 1.0, description="Active alpha setter routing to global or local value for current tool",
            get=alpha_get, set=alpha_set),
        'view3d_mode': bpy.props.EnumProperty(
            name="3D Mode", description="How brushes map onto the mesh in the 3D Viewport",
            items=[
                ('UV', "UV", "Brushes stay inside the UV island (stop at UV seams)"),
                ('EDGE', "Edge", "Brushes continue over mesh edges onto the connected face, even across UV seams"),
            ],
            default='UV', update=_persist),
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
        'protect_transparent': bpy.props.BoolProperty(
            name="Protect Transparent", description="Prevent painting on fully transparent pixels (alpha = 0)",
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
        # ---- pen / tablet ----
        'pen_pressure_size': bpy.props.BoolProperty(
            name="Pressure Size", description="Pen pressure scales the brush size", default=False,
            update=_persist),
        'pen_pressure_strength': bpy.props.BoolProperty(
            name="Pressure Strength", description="Pen pressure scales the strength", default=False,
            update=_persist),
        'pen_pressure_alpha': bpy.props.BoolProperty(
            name="Pressure Alpha", description="Pen pressure scales the alpha (opacity) written to the canvas",
            default=False, update=_persist),
        'pen_pressure_modifier': bpy.props.BoolProperty(
            name="Pressure Modifier", description="Pen pressure scales the modifier (smooth / smear spread)",
            default=False, update=_persist),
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
        # ---- help mode (the pen menu's Help window, ui/pen/help/) ----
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
        # ---- saving the painted image (pen menu Save button, ui/operators/image_save.py) ----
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
        # ---- texture backup (backup/: a helper process keeps unsaved textures in RAM) ----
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
        # ---- paint mask (tools/mask/) ----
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
        # ---- Extras window (tools/extras/) ----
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
        # ---- Brushes window (tools/special/) ----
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
        # ---- color selector (pen bar color pad) ----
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
    }


def tool_property_names(tool_id):
    """All per-tool property names of ``tool_id`` (``pixel_painter_`` prefixed)."""
    names = []
    for channel in SETTING_CHANNELS:
        suffixes = ('', '_rmb') if channel in BUTTON_CHANNELS else ('',)
        for suffix in suffixes:
            names.append(f'{PREFIX}{tool_id}_{channel}{suffix}')
            names.append(f'{PREFIX}{tool_id}_use_global_{channel}{suffix}')
    names += [f'{PREFIX}{tool_id}_jitter', f'{PREFIX}{tool_id}_use_global_jitter',
              f'{PREFIX}{tool_id}_use_global_spacing']
    return names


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
        name="Pixel Painter Mask", description="Chosen mask islands / parts (JSON, see tools/mask.py)",
        default="", options={'HIDDEN'}),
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


def reset_tool_settings(wm):
    """Reset every tool setting to its registry default (used by the reset operator)."""
    wm.pixel_painter_radius = 1
    wm.pixel_painter_mode = TOOLS.default_id
    wm.pixel_painter_circle_falloff = 'CONSTANT'
    wm.pixel_painter_spray_falloff = 'LINEAR'
    wm.pixel_painter_smooth_falloff = 'CONSTANT'
    wm.pixel_painter_smear_falloff = 'CONSTANT'
    wm.pixel_painter_rust_falloff = 'SMOOTH'
    wm.pixel_painter_noise_blur_falloff = 'SMOOTH'
    wm.pixel_painter_pull_falloff = 'SMOOTH'
    wm.pixel_painter_repair_falloff = 'PLATEAU'
    wm.pixel_painter_falloff_hardness, wm.pixel_painter_falloff_sharpness = falloff.SHAPE_DEFAULT
    wm.pixel_painter_spray_strength = 0.1
    wm.pixel_painter_spacing = spacing_model.DEFAULT_MODE
    wm.pixel_painter_spacing_per_tool = True
    wm.pixel_painter_jitter = 0
    wm.pixel_painter_jitter_curve = jitter_model.DEFAULT_TEXT
    for name, prop in _modifier_properties().items():
        try:
            setattr(wm, f'pixel_painter_{name}', prop.keywords.get('default'))
        except Exception:
            pass
    wm.pixel_painter_modifier = 0.5
    wm.pixel_painter_global_modifier = 0.5
    wm.pixel_painter_global_strength = 1.0
    wm.pixel_painter_global_alpha = 1.0
    wm.pixel_painter_global_strength_rmb = 1.0
    wm.pixel_painter_global_modifier_rmb = 0.5
    wm.pixel_painter_global_alpha_rmb = 1.0
    wm.pixel_painter_temp_smooth_force_global = False
    wm.pixel_painter_protect_transparent = False
    wm.pixel_painter_view3d_mode = 'UV'
    wm.pixel_painter_grid_opacity = 0.0
    wm.pixel_painter_grid_show = True
    wm.pixel_painter_help_placement = 'FIXED'
    wm.pixel_painter_help_enabled = False
    wm.pixel_painter_help_size = 0.7
    wm.pixel_painter_help_opacity = 0.95
    for channel in ('size', 'strength', 'alpha', 'modifier'):
        setattr(wm, f'pixel_painter_pen_pressure_{channel}', False)
    wm.pixel_painter_pen_pressure_min = 0.0
    for tool in TOOLS:
        for name, default in tool_property_defaults(tool.tool_id).items():
            setattr(wm, name, default)
    for prefix in [''] + [f'{tool.tool_id}_' for tool in TOOLS]:
        setattr(wm, f'pixel_painter_{prefix}spacing', spacing_model.DEFAULT_MODE)
        setattr(wm, f'pixel_painter_{prefix}{spacing_model.CONSTANT_PROP}', spacing_model.CONSTANT_DEFAULT)
        for mode, suffix in spacing_model.VALUE_PROP.items():
            setattr(wm, f'pixel_painter_{prefix}{suffix}', spacing_model.DEFAULTS[mode])
