"""Choosing mask faces in Blender's Edit Mode (the Mask window's *Edit Mode* tool).

:class:`MaskEditModeOperator` (``object.pixel_painter_mask_edit_mode``):

1. remembers what it edits (:func:`.target.current`: the paint mask, or a layer's model
   mask), the object mode, the mesh select mode and every mesh's own selection;
2. selects exactly the faces the mask has chosen and enters Edit
   Mode with face select -- every Blender selection tool works (box, circle, lasso, L,
   Select Linked, by material ...);
3. *Finish* (a button drawn at the top of every 3D Viewport / Image Editor) stores the
   selected faces in the target; *Cancel* drops them. Both put the mesh's own selection,
   the select mode and the object mode back. **Leaving Edit Mode any other way** (Tab, the
   mode menu, back to Texture Paint) also takes the selected faces -- the mode stays as
   chosen. A timer (:func:`_watch`) notices that even when the modal operator is gone.

While it runs (:func:`running`: this module's :data:`_session` -- not the shared ``STATE``,
which a Pixel Painter session resets when it ends) the Pixel Painter session does not
start: clicks belong to Edit Mode.
"""

import traceback

import blf
import bpy
import numpy as np

from . import data
from . import geometry as geo
from . import target as mask_target

BUTTONS = (('FINISH', "Finish"), ('CANCEL', "Cancel"))
BUTTON_W = 84.0          # unscaled px
BUTTON_H = 26.0
BUTTON_GAP = 8.0
TOP = 44.0               # unscaled px from the region's top to the buttons' top
FINISH_COLOR = (0.30, 0.62, 0.30, 0.95)
CANCEL_COLOR = (0.32, 0.32, 0.32, 0.95)
HINT = "Mask: select faces (any Edit Mode tool), then Finish -- or just leave Edit Mode"
LABEL = "Pixelpainter - Mask in Edit Mode"


WATCH_INTERVAL = 0.25    # seconds between checks whether Edit Mode was left

_session = None          # the running choice (_EditSession), or None


def running():
    return _session is not None


def blocking(context):
    """True while faces are chosen in Edit Mode: the Pixel Painter session keeps out. Once
    the active object has left Edit Mode the choice is finished (the selected faces taken)."""
    if _session is None:
        return False
    try:
        obj = context.view_layer.objects.active
    except Exception:
        obj = None
    if obj is not None and obj.mode == 'EDIT':
        return True
    finish(context, apply=True, left=True)
    return False


def _objects(context):
    return [o for o in data._objects(context) if o.data is not None]


def _read_select(me):
    out = {}
    for name, items in (('verts', me.vertices), ('edges', me.edges), ('polys', me.polygons)):
        arr = np.zeros(len(items), dtype=bool)
        items.foreach_get('select', arr)
        out[name] = arr
    return out


def _write_select(me, sel):
    for name, items in (('verts', me.vertices), ('edges', me.edges), ('polys', me.polygons)):
        arr = sel.get(name)
        if arr is not None and len(arr) == len(items):
            items.foreach_set('select', arr)


def select_from_faces(me, polys):
    """Select exactly the polygons ``polys`` (bool per polygon) with their edges and vertices."""
    n_loops = len(me.loops)
    loop_start = np.zeros(len(me.polygons), dtype=np.int32)
    me.polygons.foreach_get('loop_start', loop_start)
    loop_total = np.zeros(len(me.polygons), dtype=np.int32)
    me.polygons.foreach_get('loop_total', loop_total)
    loop_vert = np.zeros(n_loops, dtype=np.int32)
    me.loops.foreach_get('vertex_index', loop_vert)
    loop_edge = np.zeros(n_loops, dtype=np.int32)
    me.loops.foreach_get('edge_index', loop_edge)
    loop_on = np.repeat(np.asarray(polys, dtype=bool), loop_total)
    verts = np.zeros(len(me.vertices), dtype=bool)
    verts[loop_vert[loop_on]] = True
    edges = np.zeros(len(me.edges), dtype=bool)
    edges[loop_edge[loop_on]] = True
    _write_select(me, {'verts': verts, 'edges': edges, 'polys': np.asarray(polys, dtype=bool)})


def _set_mode(context, mode):
    obj = context.view_layer.objects.active
    if obj is None or obj.mode == mode:
        return
    bpy.ops.object.mode_set(mode=mode)


# ---------------------------------------------------------------------------
# Buttons (drawn in every 3D Viewport / Image Editor while it runs)
# ---------------------------------------------------------------------------

def _scale():
    try:
        return bpy.context.preferences.system.ui_scale
    except Exception:
        return 1.0


def button_rects(region_w, region_h, scale=1.0):
    """``[(id, label, (x0, y0, x1, y1))]`` in region px: centered near the top."""
    w, h, gap = BUTTON_W * scale, BUTTON_H * scale, BUTTON_GAP * scale
    total = len(BUTTONS) * w + (len(BUTTONS) - 1) * gap
    x = (region_w - total) * 0.5
    y1 = region_h - TOP * scale
    out = []
    for key, label in BUTTONS:
        out.append((key, label, (x, y1 - h, x + w, y1)))
        x += w + gap
    return out


def button_at(screen, mouse_x, mouse_y):
    """The button under the window point ``(mouse_x, mouse_y)``, or None."""
    scale = _scale()
    for area in getattr(screen, 'areas', ()):
        if area.type not in {'VIEW_3D', 'IMAGE_EDITOR'}:
            continue
        for region in area.regions:
            if region.type != 'WINDOW':
                continue
            rx, ry = mouse_x - region.x, mouse_y - region.y
            if not (0 <= rx < region.width and 0 <= ry < region.height):
                continue
            for key, _label, (x0, y0, x1, y1) in button_rects(region.width, region.height, scale):
                if x0 <= rx <= x1 and y0 <= ry <= y1:
                    return key
    return None


def _draw():
    if not running():
        return
    context = bpy.context
    region = getattr(context, 'region', None)
    if region is None:
        return
    try:
        from ...overlays.gpu_prims import draw_uniform, overlay_state
        from ...ui import viewport_frame
        from ...ui.kit.theme import Theme
        theme = Theme.for_context(context)
        viewport_frame.draw_frame(region.width, region.height, viewport_frame.MASK_EDIT_COLOR, LABEL, theme,
                                  top=viewport_frame.top_cover(getattr(context, 'area', None), region))
        scale = _scale()
        font = 0
        rects = button_rects(region.width, region.height, scale)
        with overlay_state():
            for key, label, (x0, y0, x1, y1) in rects:
                color = FINISH_COLOR if key == 'FINISH' else CANCEL_COLOR
                draw_uniform('TRI_FAN', [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], color)
                blf.size(font, int(12 * scale))
                tw, th = blf.dimensions(font, label)
                blf.position(font, (x0 + x1 - tw) * 0.5, (y0 + y1 - th) * 0.5, 0)
                blf.color(font, 1.0, 1.0, 1.0, 1.0)
                blf.draw(font, label)
            blf.size(font, int(11 * scale))
            tw, th = blf.dimensions(font, HINT)
            y = rects[0][2][1] - th - 10.0 * scale
            pad = 5.0 * scale
            x = (region.width - tw) * 0.5
            draw_uniform('TRI_FAN', [(x - pad, y - pad), (x + tw + pad, y - pad), (x + tw + pad, y + th + pad),
                                     (x - pad, y + th + pad)], (0.1, 0.1, 0.1, 0.8))
            blf.position(font, x, y, 0)
            blf.color(font, 1.0, 1.0, 1.0, 1.0)
            blf.draw(font, HINT)
    except Exception:
        traceback.print_exc()


_handlers = []


def _add_handlers():
    _remove_handlers()
    for space in (bpy.types.SpaceView3D, bpy.types.SpaceImageEditor):
        _handlers.append((space, space.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')))


def _remove_handlers():
    while _handlers:
        space, handle = _handlers.pop()
        try:
            space.draw_handler_remove(handle, 'WINDOW')
        except Exception:
            pass


def _redraw_all():
    wm = bpy.context.window_manager
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR'}:
                area.tag_redraw()


# ---------------------------------------------------------------------------
# The operator
# ---------------------------------------------------------------------------

class _EditSession:
    """What a running choice remembers: the target, the modes and every mesh's own selection."""

    def __init__(self, target, mode, select_mode, names, saved):
        self.target = target
        self.mode = mode
        self.select_mode = select_mode
        self.names = names
        self.saved = saved

    def read_faces(self):
        sel = {}
        for name in self.names:
            obj = bpy.data.objects.get(name)
            if obj is None or obj.type != 'MESH':
                continue
            if obj.mode == 'EDIT':
                obj.update_from_editmode()
            me = obj.data
            polys = np.zeros(len(me.polygons), dtype=bool)
            me.polygons.foreach_get('select', polys)
            sel[name] = set(np.flatnonzero(polys).tolist())
        return sel

    def restore_selection(self, only_outside_edit=False):
        for name, saved in self.saved.items():
            obj = bpy.data.objects.get(name)
            if obj is None or obj.type != 'MESH' or (only_outside_edit and obj.mode == 'EDIT'):
                continue
            try:
                _write_select(obj.data, saved)
            except Exception:
                traceback.print_exc()

    def restore_select_mode(self, context):
        try:
            context.scene.tool_settings.mesh_select_mode = self.select_mode
        except Exception:
            pass

    def restore(self, context):
        """Back to the object mode it started in, the meshes' own selection put back."""
        try:
            _set_mode(context, 'OBJECT')
        except Exception:
            traceback.print_exc()
        self.restore_selection()
        self.restore_select_mode(context)
        try:
            _set_mode(context, self.mode)
        except Exception:
            traceback.print_exc()


def _status(text, warning=False):
    print(f"Pixel Painter: {text}")
    try:
        from ...layers import service as layers
        (layers.set_warning if warning else layers.set_status)(text)
    except Exception:
        pass


def finish(context, apply, left=False):
    """End the choice: ``apply`` takes the selected faces into the target; ``left``: Edit
    Mode was left by hand (the mode the user chose stays). True when faces were taken."""
    global _session
    session, _session = _session, None
    _remove_handlers()
    _stop_watch()
    if session is None:
        return False
    sel = None
    try:
        if apply:
            sel = session.read_faces()
    except Exception:
        traceback.print_exc()
    if left:
        session.restore_select_mode(context)
        session.restore_selection(only_outside_edit=True)
    else:
        session.restore(context)
    if sel is not None:
        target = session.target
        if target.valid():
            kept = target.selection(context)
            for name in session.names:        # objects not in Edit Mode keep their choice
                kept.pop(name, None)
            kept.update(sel)
            try:
                target.set_selection(context, kept, "Mask: Edit Mode")
            except Exception:
                traceback.print_exc()
                _status("Mask: could not store the selected faces", warning=True)
                sel = None
            else:
                count = sum(len(v) for v in sel.values())
                _status(f"Mask: {count} face{'s' if count != 1 else ''} chosen in Edit Mode")
        else:
            _status("Mask: the layer's model mask is gone; nothing changed", warning=True)
            sel = None
    try:
        _redraw_all()
    except Exception:
        pass
    return sel is not None


def _watch():
    """Timer: the active object left Edit Mode (Tab, the mode menu ...) -> take the faces."""
    if _session is None:
        return None
    try:
        context = bpy.context
        obj = context.view_layer.objects.active
        if obj is None or obj.mode != 'EDIT':
            finish(context, apply=True, left=True)
            return None
    except Exception:
        traceback.print_exc()
    return WATCH_INTERVAL


def _start_watch():
    if not bpy.app.timers.is_registered(_watch):
        bpy.app.timers.register(_watch, first_interval=WATCH_INTERVAL)


def _stop_watch():
    try:
        if bpy.app.timers.is_registered(_watch):
            bpy.app.timers.unregister(_watch)
    except Exception:
        pass


def begin(context):
    """Select the target's faces and enter Edit Mode; True when it runs (:func:`finish` ends it)."""
    global _session
    if _session is not None:
        return False
    objs = _objects(context)
    if not objs:
        _status("Mask: select a mesh object first", warning=True)
        return False
    active = context.view_layer.objects.active
    target = mask_target.current(context)
    tool_settings = context.scene.tool_settings
    session = _EditSession(target, active.mode, tuple(tool_settings.mesh_select_mode),
                           [o.name for o in objs], {})
    try:
        if active.mode == 'EDIT':
            _set_mode(context, 'OBJECT')
        data.meshes_named(context, [o.name for o in objs])     # an older file's faces widen with these
        chosen = target.selection(context)
        source = data.source_key(context.window_manager)
        for obj in objs:
            me = obj.data
            session.saved[obj.name] = _read_select(me)
            faces = chosen.get(obj.name)
            polys = np.zeros(len(me.polygons), dtype=bool)
            if faces:
                labels = None
                if target.expand:
                    m = data.obj_mesh(context, obj, source)
                    labels = m.poly_label if m is not None and m.n_polys == len(me.polygons) else None
                polys = geo.chosen_polys(len(me.polygons), faces, labels)
            select_from_faces(me, polys)
        _set_mode(context, 'EDIT')
        tool_settings.mesh_select_mode = (False, False, True)
    except Exception as exc:
        traceback.print_exc()
        session.restore(context)
        _status(f"Mask: could not enter Edit Mode ({exc})", warning=True)
        return False
    _session = session
    _add_handlers()
    _start_watch()
    _redraw_all()
    return True


class MaskEditModeOperator(bpy.types.Operator):
    """Choose the mask's faces in Edit Mode with Blender's own selection tools; Finish (or
    leaving Edit Mode) takes the selected faces into the mask (the paint mask, or the
    layer's model mask while editing it)"""
    bl_idname = "object.pixel_painter_mask_edit_mode"
    bl_label = "Mask: Select in Edit Mode"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        obj = context.view_layer.objects.active if context.view_layer else None
        return obj is not None and obj.type == 'MESH' and not running()

    def invoke(self, context, event):
        if not begin(context):
            return {'CANCELLED'}
        context.window_manager.modal_handler_add(self)      # the Finish / Cancel buttons
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if _session is None:                    # finished elsewhere (the watch timer)
            return {'CANCELLED', 'PASS_THROUGH'}
        try:
            active = context.view_layer.objects.active
            if active is None or active.mode != 'EDIT':
                finish(context, apply=True, left=True)      # left Edit Mode by hand: keep it
                return {'FINISHED', 'PASS_THROUGH'}
            if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
                key = button_at(context.window.screen, event.mouse_x, event.mouse_y)
                if key is not None:
                    finish(context, apply=(key == 'FINISH'))
                    return {'FINISHED'}
            if event.type == 'LEFTMOUSE' and event.value == 'RELEASE' \
                    and button_at(context.window.screen, event.mouse_x, event.mouse_y) is not None:
                return {'RUNNING_MODAL'}
        except Exception:
            traceback.print_exc()
        return {'PASS_THROUGH'}

    def cancel(self, context):
        # Blender dropped the operator (a file load, the window closed): the watch timer
        # keeps going, so leaving Edit Mode still takes the faces.
        pass


def start(context):
    """Start choosing in Edit Mode (the Mask window's button); False when it cannot."""
    if running():
        return False
    try:
        return 'RUNNING_MODAL' in bpy.ops.object.pixel_painter_mask_edit_mode('INVOKE_DEFAULT')
    except Exception:
        traceback.print_exc()
        return False


def unregister():
    global _session
    _session = None
    _stop_watch()
    _remove_handlers()


classes = (MaskEditModeOperator,)
