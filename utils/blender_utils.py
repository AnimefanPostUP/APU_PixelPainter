"""Blender-specific helper functions (context, regions, brush settings)."""

EDITOR_TYPES = frozenset({'IMAGE_EDITOR', 'VIEW_3D'})


def redraw_editors(context=None, types=EDITOR_TYPES):
    """Redraw the editors that can show the image (Image Editors, 3D Viewports) in every
    window: only the screens shown in a window (``bpy.data.screens`` also holds every
    workspace's hidden ones)."""
    try:
        if context is None:
            import bpy
            context = bpy.context
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type in types:
                    area.tag_redraw()
    except Exception:
        pass


def is_view3d(context):
    """True when ``context`` runs in a 3D Viewport."""
    space = getattr(context, 'space_data', None)
    return space is not None and space.type == 'VIEW_3D'


def get_space_img(context):
    """Return (space, image) for the active Image Editor, or (None, None)."""
    space = context.space_data
    if not space or space.type != 'IMAGE_EDITOR':
        return None, None
    return space, space.image


def get_paint_image(context):
    """Image being painted: the shown texture (:func:`get_display_image`) -- or, when it
    has layers (``layers/service.py``), its active layer / that layer's mask."""
    img = get_display_image(context)
    if img is None:
        return None
    from ..layers import service as layers   # late import: the service imports utils
    try:
        return layers.paint_target(img)
    except Exception:
        return img


def get_display_image(context):
    """Image shown: the Image Editor's image, or the 3D Viewport's texture paint
    canvas (single-image mode canvas or active material slot). With layers this is the
    composite (the merged result)."""
    space = getattr(context, 'space_data', None)
    if space is None:
        return None
    if space.type == 'IMAGE_EDITOR':
        return space.image
    if space.type != 'VIEW_3D':
        return None
    try:
        ip = context.tool_settings.image_paint
        if ip.mode == 'IMAGE':
            return ip.canvas
        obj = context.active_object
        mat = obj.active_material if obj is not None else None
        if mat is None:
            return None
        images = mat.texture_paint_images
        idx = mat.paint_active_slot
        if 0 <= idx < len(images):
            return images[idx]
    except Exception:
        pass
    return None


def get_window_region_and_v2d(area):
    """Return (region, view2d) for the WINDOW region of an Image Editor area."""
    if not area or area.type != 'IMAGE_EDITOR':
        return None, None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    return region, (region.view2d if region else None)


def get_brush_image_radius(context):
    """Map brush screen-pixel size [1-512] linearly to image pixel radius [0-64]."""
    try:
        wm = context.window_manager
        if hasattr(wm, 'pixel_painter_active_size'):
            return max(0, min(64, int(wm.pixel_painter_active_size)))

        ups   = context.tool_settings.unified_paint_settings
        brush = context.tool_settings.image_paint.brush
        size  = ups.size if ups.use_unified_size else (brush.size if brush else 1)
    except Exception:
        size = 1
    size = max(1, min(512, size))
    return round((size - 1) * 64 / 64)


BRUSH_SIZE_MAX = 5000  # Blender's hard limit for brush / unified size


def get_raw_brush_size(context):
    """Blender brush size (screen-pixel radius), respecting unified size."""
    try:
        ups = context.tool_settings.unified_paint_settings
        brush = context.tool_settings.image_paint.brush
        return int(ups.size if ups.use_unified_size else (brush.size if brush else 1))
    except Exception:
        return 1


def set_raw_brush_size(context, size):
    """Write the Blender brush size (unified or per-brush, whichever is active)."""
    size = max(1, min(BRUSH_SIZE_MAX, int(size)))
    try:
        ups = context.tool_settings.unified_paint_settings
        brush = context.tool_settings.image_paint.brush
        if ups.use_unified_size:
            ups.size = size
        elif brush is not None:
            brush.size = size
    except Exception:
        pass


def get_raw_brush_image_radius(context):
    """Map raw brush/unified size [1-512] to image radius [0-64], ignoring routed tool size."""
    try:
        ups = context.tool_settings.unified_paint_settings
        brush = context.tool_settings.image_paint.brush
        size = ups.size if ups.use_unified_size else (brush.size if brush else 1)
    except Exception:
        size = 1
    size = max(1, min(512, size))
    return round((size - 1) * 64 / 64)


def get_brush_blend_mode(context):
    """Return the active brush blend mode identifier string (e.g. 'MIX', 'ADD')."""
    try:
        brush = context.tool_settings.image_paint.brush
        return brush.blend if brush else 'MIX'
    except Exception:
        return 'MIX'


def get_brush_strength(context):
    """Return the active brush strength [0.0-1.0], respecting unified strength."""
    try:
        ups   = context.tool_settings.unified_paint_settings
        brush = context.tool_settings.image_paint.brush
        if ups.use_unified_strength:
            return ups.strength
        return brush.strength if brush else 1.0
    except Exception:
        return 1.0
