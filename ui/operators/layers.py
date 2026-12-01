"""Texture layer operators and the N-panel's Layers block (``layers/service.py``; the pen
UI's Layers window calls the service directly).

* ``image.pixel_painter_layer``: one operator for every layer action (``action``, the
  layer ``index``; -1 = the active one). The service pushes its own undo steps.
* ``WindowManager.pixel_painter_layer_opacity`` / ``_blend``: the active layer's opacity and
  blend mode (not stored, not persisted: they read / write the shown texture's stack).
* ``PIXELPAINTER_UL_layers``: the N-panel's layer list -- the texture's property group
  ``Image.pixel_painter_stack`` itself (``layers/properties.py``), top layer first; below
  it the active layer's own properties, its image / mask references and IDs. Changes
  made there go through the service's ``on_user_*`` callbacks. Groups list their layers
  indented below them (the arrow folds them); a group shows *Pass Through*, an FX layer
  its filter (its settings are edited in the pen menu's Layers window).
"""

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty
from bpy.types import Operator, UIList

from ...layers import service as layers
from ...layers import storage
from ...model import blend_modes, layer_fx
from ...utils import blender_utils

_DESCRIPTIONS = {a: d for a, _l, d in layers.ACTIONS}


def shown_target(context):
    img = blender_utils.get_display_image(context)
    return layers.target_for(img) if img is not None else None


class PixelPainterLayerOperator(Operator):
    """Texture layer action"""
    bl_idname = "image.pixel_painter_layer"
    bl_label = "Layer"
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[(a, label, desc) for a, label, desc in layers.ACTIONS])
    index: IntProperty(default=-1)

    @classmethod
    def description(cls, context, properties):
        return _DESCRIPTIONS.get(properties.action, "")

    @classmethod
    def poll(cls, context):
        return blender_utils.get_display_image(context) is not None

    def invoke(self, context, event):
        target = shown_target(context)
        if self.action in ('ENABLE', 'ADD', 'LOCAL_COPY') and layers.peek(target) is None \
                and layers.is_protected(target):
            # A protected (linked) texture cannot hold layers: offer a local copy instead.
            self.action = 'LOCAL_COPY'
            message = (f"'{target.name}' is protected (linked from another file). "
                       f"Read its pixels into a local copy, use the copy in its place "
                       f"and give the copy layers? The original stays unchanged.")
            try:
                return context.window_manager.invoke_confirm(
                    self, event, title="Protected Texture", message=message,
                    confirm_text="Make Local Copy", icon='WARNING')
            except TypeError:   # before Blender 4.1: no title / message
                return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def execute(self, context):
        layers.run(shown_target(context), self.action, self.index)
        blender_utils.redraw_editors(context)
        return {'FINISHED'}


# ---- helper properties (the active layer of the shown texture) -----------------------------

_BLEND_IDS = blend_modes.ids()


def _active():
    target = shown_target(bpy.context)
    return target, layers.peek(target)


def _get_opacity(_self):
    _target, stack = _active()
    return stack.active_layer.opacity if stack is not None else 1.0


def _set_opacity(_self, value):
    target, stack = _active()
    if stack is not None:
        layers.set_property(target, stack.active, 'opacity', round(float(value), 3), "Layer Opacity", later=True)


def _get_blend(_self):
    _target, stack = _active()
    blend = stack.active_layer.blend if stack is not None else 'MIX'
    return _BLEND_IDS.index(blend) if blend in _BLEND_IDS else 0


def _set_blend(_self, value):
    target, stack = _active()
    if stack is not None and 0 <= value < len(_BLEND_IDS):
        layers.set_property(target, stack.active, 'blend', _BLEND_IDS[value], "Layer Blend Mode")


def _get_add_fx(_self):
    return 0


def _set_add_fx(_self, value):
    ids = layer_fx.ids()
    if 0 <= value < len(ids):
        target = shown_target(bpy.context)
        layers.run(target, f'FX_{ids[value]}')
        blender_utils.redraw_editors(bpy.context)


_PROPS = {
    'pixel_painter_layer_add_fx': lambda: EnumProperty(
        name="Add FX Layer", description="Add an FX layer above the active layer",
        items=[(fx.id, fx.label, fx.description) for fx in layer_fx.CATALOG], get=_get_add_fx, set=_set_add_fx),
    'pixel_painter_layer_opacity': lambda: FloatProperty(
        name="Opacity", description="Opacity of the active layer", min=0.0, max=1.0, subtype='FACTOR',
        get=_get_opacity, set=_set_opacity),
    'pixel_painter_layer_blend': lambda: EnumProperty(
        name="Mode", description="Blend mode of the active layer", items=blend_modes.enum_items(),
        get=_get_blend, set=_set_blend),
}


def register():
    unregister()
    for name, make in _PROPS.items():
        setattr(bpy.types.WindowManager, name, make())


def unregister():
    for name in _PROPS:
        if hasattr(bpy.types.WindowManager, name):
            try:
                delattr(bpy.types.WindowManager, name)
            except Exception:
                pass


# ---- N-panel ---------------------------------------------------------------------------------

class PIXELPAINTER_UL_layers(UIList):
    """The layers of the shown texture, top layer first"""
    bl_idname = "PIXELPAINTER_UL_layers"

    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0, flt_flag=0):
        row = layout.row(align=True)
        for _ in range(_depth(data.layers, item)):
            row.label(text="", icon='BLANK1')
        kind = getattr(item, 'kind', 'PIXEL')
        if kind == 'GROUP':
            op = row.operator(PixelPainterLayerOperator.bl_idname, text="", emboss=False,
                              icon='DISCLOSURE_TRI_DOWN' if item.expanded else 'DISCLOSURE_TRI_RIGHT')
            op.action, op.index = 'EXPAND', index
            row.prop(item, "name", text="", emboss=False, icon='FILE_FOLDER')
        elif kind == 'FX':
            row.prop(item, "name", text="", emboss=False, icon='SHADERFX')
        else:
            missing = item.image is None
            row.prop(item, "name", text="", emboss=False, icon='ERROR' if missing else 'IMAGE_RGB_ALPHA')
        if item.mask is not None or item.mask_uid:
            row.prop(item, "mask_enabled", text="", emboss=False,
                     icon='MOD_MASK' if item.mask_enabled else 'GHOST_DISABLED')
        row.prop(item, "visible", text="", emboss=False, icon='HIDE_OFF' if item.visible else 'HIDE_ON')
        if kind == 'FX':          # no lock: on a layer (this layer only) or not
            op = row.operator(PixelPainterLayerOperator.bl_idname, text="", emboss=False,
                              icon='LINKED' if _on_pixel(data.layers, item) else 'UNLINKED')
            op.action, op.index = 'HOOK', index
        else:
            row.prop(item, "locked", text="", emboss=False, icon='LOCKED' if item.locked else 'UNLOCKED')

    def filter_items(self, context, data, propname):
        refs = getattr(data, propname)
        n = len(refs)
        by_uid = {r.uid: r for r in refs if getattr(r, 'kind', 'PIXEL') != 'FX'}
        flags = []
        for ref in refs:            # members of folded groups: left out
            shown, p, seen = True, getattr(ref, 'parent', ""), set()
            while p and p in by_uid and p not in seen:
                seen.add(p)
                shown = shown and by_uid[p].expanded
                p = by_uid[p].parent
            flags.append(self.bitflag_filter_item if shown else 0)
        return flags, [n - 1 - i for i in range(n)]


def _on_pixel(refs, item):
    """The FX layer ``item`` is a child of a pixel layer (filters only that one)."""
    parent = getattr(item, 'parent', "")
    return bool(parent) and any(r.uid == parent and getattr(r, 'kind', 'PIXEL') == 'PIXEL' for r in refs)


def _depth(refs, item):
    """How many groups ``item`` (a layer of the property group) is in."""
    by_uid = {r.uid: r for r in refs if getattr(r, 'kind', 'PIXEL') != 'FX'}
    depth, p, seen = 0, getattr(item, 'parent', ""), set()
    while p and p in by_uid and p not in seen:
        seen.add(p)
        depth += 1
        p = by_uid[p].parent
    return depth


def _draw_references(box, target, group):
    """The active layer: its image and mask (real references: may be swapped for another
    image of the texture's size) and the IDs the layers and the backup go by."""
    if not 0 <= group.active < len(group.layers):
        return
    ref = group.layers[group.active]
    col = box.column(align=True)
    col.prop(ref, "blend", text="Mode")
    col.prop(ref, "opacity", slider=True)
    kind = getattr(ref, 'kind', 'PIXEL')
    if kind != 'PIXEL':
        col = box.column(align=True)
        if kind == 'GROUP':
            col.prop(ref, "passthrough")
            row = col.row(align=True)
            op = PixelPainterLayerOperator.bl_idname
            row.operator(op, text="Ungroup").action = 'UNGROUP'
            row.operator(op, text="Merge Group").action = 'MERGE_GROUP'
        else:
            col.label(text=f"FX: {layer_fx.label(ref.fx)} ({layer_fx.category_label(layer_fx.category(ref.fx))})",
                      icon='SHADERFX')
            on_layer = _on_pixel(group.layers, ref)
            col.operator(PixelPainterLayerOperator.bl_idname,
                         text="Apply to All Below" if on_layer else "Apply Only to Layer Below",
                         icon='LINKED' if on_layer else 'UNLINKED').action = 'HOOK'
            col.label(text="Its settings: pen menu > FX Settings window")
        if ref.mask is not None or ref.mask_uid:
            col.prop(ref, "mask", text="Mask")
        sub = box.column(align=True)
        sub.enabled = False
        sub.label(text=f"Layer ID: {ref.uid or '-'}" + (f"   Mask ID: {ref.mask_uid}" if ref.mask_uid else ""))
        return
    col = box.column(align=True)
    row = col.row(align=True)
    row.prop(ref, "image", text="Image")
    focus = row.operator(PixelPainterLayerOperator.bl_idname, text="", icon='HIDE_OFF')
    focus.action, focus.index = 'FOCUS', group.active
    if ref.image is None:
        col.label(text="Image missing: pick it again, or Refresh", icon='ERROR')
    if ref.mask is not None or ref.mask_uid:
        col.prop(ref, "mask", text="Mask")
    sub = box.column(align=True)
    sub.enabled = False
    sub.label(text=f"Texture ID: {group.uid or '-'}")
    sub.label(text=f"Layer ID: {ref.uid or '-'}" + (f"   Mask ID: {ref.mask_uid}" if ref.mask_uid else ""))


def _draw_animation(box, stack, layer, op):
    """The active layer's animation: still / N x N, the frame shown (previous / next), and the
    frame image's ID (frames carry the same IDs as layer images)."""
    col = box.column(align=True)
    row = col.row(align=True)
    row.label(text=f"Animation: {layer.anim_label()} ({layer.frame_count} frames)" if layer.animated
              else "Animation: still layer", icon='RENDER_ANIMATION')
    row = col.row(align=True)
    row.operator(op, text="Still", depress=not layer.animated).action = 'ANIM_STILL'
    for n in layers.ls.TILE_CHOICES:
        row.operator(op, text=f"{n}x{n}", depress=layer.animated and layer.tiles == n).action = f'ANIM_{n}'
    if not stack.animated():
        return
    row = col.row(align=True)
    row.operator(op, text="", icon='FRAME_PREV').action = 'PREV_FRAME'
    row.label(text=f"Frame {stack.shown_frame() + 1} / {stack.frame_count()}")
    row.operator(op, text="", icon='FRAME_NEXT').action = 'NEXT_FRAME'
    if layer.animated:
        row = col.row(align=True)
        row.operator(op, text="Copy Frame as Layer").action = 'COPY_FRAME'
        row.operator(op, text="Export Sheet").action = 'EXPORT'
        sub = col.column(align=True)
        sub.enabled = False
        sub.label(text=f"Frame ID: {stack.shown_uid(layer)}")


def draw_layers_section(context, layout):
    """The N-panel's Layers block: the shown texture's stack (top layer first)."""
    target = shown_target(context)
    if target is None:
        return
    op = PixelPainterLayerOperator.bl_idname
    box = layout.box()
    stack = layers.peek(target)
    header = box.row(align=True)
    header.label(text="Layers", icon='RENDERLAYERS')
    if stack is None:
        if layers.is_protected(target):
            header.operator(op, text="Local Copy", icon='LIBRARY_DATA_DIRECT').action = 'LOCAL_COPY'
            box.label(text="Protected (linked) texture", icon='LOCKED')
        else:
            header.operator(op, text="Enable", icon='ADD').action = 'ENABLE'
        return
    group = storage.group(target)
    if group is not None and len(group.layers):
        box.template_list(PIXELPAINTER_UL_layers.bl_idname, "", group, "layers", group, "active",
                          rows=4, maxrows=8)
        _draw_references(box, target, group)
    else:                               # not moved to the property group yet (a file just loaded)
        col = box.column(align=True)
        for i in reversed(range(len(stack))):
            layer = stack.layers[i]
            row = col.row(align=True)
            sel = row.operator(op, text=layer.name, depress=(i == stack.active), icon='IMAGE_RGB_ALPHA')
            sel.action, sel.index = 'SELECT', i
            v = row.operator(op, text="", icon='HIDE_OFF' if layer.visible else 'HIDE_ON')
            v.action, v.index = 'VISIBLE', i
            k = row.operator(op, text="", icon='LOCKED' if layer.locked else 'UNLOCKED')
            k.action, k.index = 'LOCK', i
        wm = context.window_manager
        row = box.row(align=True)
        row.prop(wm, "pixel_painter_layer_blend", text="")
        row.prop(wm, "pixel_painter_layer_opacity", text="Opacity", slider=True)
    row = box.row(align=True)
    for action, icon in (('ADD', 'ADD'), ('ADD_GROUP', 'NEWFOLDER'), ('GROUP', 'FILE_FOLDER'),
                         ('DUPLICATE', 'DUPLICATE'), ('DELETE', 'REMOVE'), ('UP', 'TRIA_UP'), ('DOWN', 'TRIA_DOWN')):
        row.operator(op, text="", icon=icon).action = action
    fx_row = box.row(align=True)
    fx_row.label(text="Add FX:")
    fx_row.prop_menu_enum(context.window_manager, "pixel_painter_layer_add_fx", text="Filter", icon='SHADERFX')
    row = box.row(align=True)
    row.operator(op, text="Merge Down").action = 'MERGE_DOWN'
    row.operator(op, text="Merge Visible").action = 'MERGE_VISIBLE'
    row = box.row(align=True)
    row.operator(op, text="Flatten").action = 'FLATTEN'
    row.operator(op, text="Apply", icon='CHECKMARK').action = 'APPLY'
    layer = stack.active_layer
    row = box.row(align=True)
    if not layer.has_mask:
        row.operator(op, text="Add Mask", icon='MOD_MASK').action = 'ADD_MASK'
        row.operator(op, text="Model Mask", icon='MESH_DATA').action = 'ADD_MODEL_MASK'
    else:
        row.operator(op, text="Edit Mask", depress=stack.edit_mask, icon='BRUSH_DATA').action = 'EDIT_MASK'
        row.operator(op, text="", icon='CHECKBOX_HLT' if layer.mask_enabled else 'CHECKBOX_DEHLT').action = \
            'MASK_ENABLED'
        row.operator(op, text="", icon='ARROW_LEFTRIGHT').action = 'INVERT_MASK'
        row.operator(op, text="", icon='CHECKMARK').action = 'APPLY_MASK'
        row.operator(op, text="", icon='X').action = 'DELETE_MASK'
        if layer.has_model_mask:
            faces = sum(len(v) for v in layer.mask_model.get('faces', {}).values())
            row = box.row(align=True)
            row.label(text=f"Model Mask: {faces} faces", icon='MESH_DATA')
            row.operator(op, text="Update", icon='FILE_REFRESH').action = 'UPDATE_MODEL_MASK'
            row.operator(op, text="Bake", icon='TEXTURE').action = 'BAKE_MODEL_MASK'
    if layer.is_pixel:
        _draw_animation(box, stack, layer, op)
    box.prop(context.window_manager, "pixel_painter_layers_show_image")
    box.operator(op, text="Refresh / Repair IDs", icon='FILE_REFRESH').action = 'REFRESH'
    if layers.STATUS['text']:
        box.label(text=layers.STATUS['text'], icon='INFO')


classes = (PixelPainterLayerOperator, PIXELPAINTER_UL_layers)
