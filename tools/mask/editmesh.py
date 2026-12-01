"""The mask in the 3D Viewport's own Edit Mode (no Pixel Painter session needed).

A sidebar panel (*Pixel Painter* tab, ``VIEW3D_PT_pixel_painter_mask``, only in mesh Edit
Mode) and the operator ``mesh.pixel_painter_mask`` work on the mesh selection of every
object in Edit Mode:

* ``SET`` -- the mask becomes the selected faces;
* ``ADD`` / ``REMOVE`` -- the selected faces are added / dropped;
* ``SELECT`` -- select the mask's faces (deselect the rest), e.g. to see or grow them;
* ``CLEAR`` -- forget all chosen faces.

What they edit is :func:`.target.current` -- the paint mask, or the active layer's model
mask while Edit Mask is on for it -- the same as the Mask window's tools. Both take the
selected faces 1:1.
"""

import bpy
import numpy as np

from . import data
from . import geometry as geo
from . import target as mask_target

ACTIONS = (
    ('SET', "Set to Selection", "The mask becomes the selected faces"),
    ('ADD', "Add Selection", "Add the selected faces to the mask"),
    ('REMOVE', "Remove Selection", "Drop the selected faces from the mask"),
    ('SELECT', "Select Mask Faces", "Select the mask's faces (everything else is deselected)"),
    ('CLEAR', "Clear Mask", "Forget all faces chosen for the mask"),
)


def edit_objects(context):
    """Mesh objects in Edit Mode (each mesh once)."""
    objs = getattr(context, 'objects_in_mode_unique_data', None)
    if objs is None:            # not every context has it: the active + selected meshes in Edit Mode
        objs = [o for o in data._objects(context) if o.mode == 'EDIT']
    return [o for o in objs if o.type == 'MESH']


def selected_faces(obj):
    """Indices of the selected faces of ``obj`` (its Edit Mode selection, synced first)."""
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    me = obj.data
    sel = np.zeros(len(me.polygons), dtype=bool)
    me.polygons.foreach_get('select', sel)
    return np.flatnonzero(sel)


def _labels(context, obj, target):
    """Element per polygon for the paint mask (None: exact faces)."""
    if not target.expand:
        return None
    m = data.obj_mesh(context, obj, data.source_key(context.window_manager))
    return m.poly_label if m is not None and m.n_polys == len(obj.data.polygons) else None


def select_faces(obj, polys):
    """Select exactly ``polys`` (bool per face) in Edit Mode (bmesh, flushed to edges / vertices)."""
    import bmesh
    bm = bmesh.from_edit_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    for items in (bm.faces, bm.edges, bm.verts):
        for item in items:
            item.select = False
    for f, on in zip(bm.faces, polys):
        if on:
            f.select_set(True)              # with its edges and vertices
    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)


def run(context, action):
    """Run ``action`` (see :data:`ACTIONS`) on the current target; returns a status text."""
    target = mask_target.current(context)
    objs = edit_objects(context)
    if action == 'CLEAR':
        target.clear(context)
        return f"{target.label()}: cleared"
    if not objs:
        return "No mesh in Edit Mode"
    data.meshes_named(context, [o.name for o in objs])     # an older file's faces widen with these
    sel = target.selection(context)
    if action == 'SELECT':
        count = 0
        for obj in objs:
            faces = sel.get(obj.name)
            polys = geo.chosen_polys(len(obj.data.polygons), faces or (), _labels(context, obj, target))
            select_faces(obj, polys)
            count += int(polys.sum())
        return f"{target.label()}: {count} faces selected"
    for obj in objs:
        faces = selected_faces(obj)
        if action == 'SET':
            sel[obj.name] = set(faces.tolist())
        elif action == 'ADD':
            sel.setdefault(obj.name, set()).update(faces.tolist())
        elif action == 'REMOVE':
            sel.setdefault(obj.name, set()).difference_update(faces.tolist())
    if action == 'SET':
        names = {o.name for o in objs}
        sel = {k: v for k, v in sel.items() if v or k in names}
    target.set_selection(context, sel, f"Mask: {action.title()}")
    total = sum(len(v) for k, v in sel.items() if k in {o.name for o in objs})
    return f"{target.label()}: {total} faces chosen"


class MaskEditMeshOperator(bpy.types.Operator):
    """Edit the Pixel Painter mask from the Edit Mode selection (the paint mask, or the active
    layer's model mask while Edit Mask is on)"""
    bl_idname = "mesh.pixel_painter_mask"
    bl_label = "Pixel Painter Mask"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.EnumProperty(items=ACTIONS, name="Action")

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH'

    @classmethod
    def description(cls, context, properties):
        return next((d for a, _l, d in ACTIONS if a == properties.action), cls.__doc__)

    def execute(self, context):
        try:
            text = run(context, self.action)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.report({'ERROR'}, f"Mask: {exc}")
            return {'CANCELLED'}
        self.report({'INFO'}, text)
        for area in context.screen.areas if context.screen else ():
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR'}:
                area.tag_redraw()
        return {'FINISHED'}


class VIEW3D_PT_pixel_painter_mask(bpy.types.Panel):
    """The mask while in Edit Mode: from / to the mesh selection"""
    bl_label = "Mask"
    bl_idname = "VIEW3D_PT_pixel_painter_mask"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Pixel Painter"

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH'

    def draw(self, context):
        layout = self.layout
        wm = context.window_manager
        target = mask_target.current(context)
        objs = edit_objects(context)
        sel = target.selection(context)
        chosen = sum(len(sel.get(o.name, ())) for o in objs)
        box = layout.box()
        box.label(text=target.label(), icon='MESH_DATA' if target.kind == 'LAYER' else 'MOD_MASK')
        box.label(text=f"{chosen} faces chosen on the meshes in Edit Mode")
        if target.kind == 'PAINT':
            row = layout.row(align=True)
            row.prop(wm, "pixel_painter_mask_enabled", text="Mask", toggle=True)
            row.prop(wm, "pixel_painter_mask_invert", text="Invert", toggle=True, icon='ARROW_LEFTRIGHT')
            layout.prop(wm, "pixel_painter_mask_source", text="")
        op = MaskEditMeshOperator.bl_idname
        col = layout.column(align=True)
        col.operator(op, text="Set to Selection", icon='CHECKMARK').action = 'SET'
        row = col.row(align=True)
        row.operator(op, text="Add", icon='ADD').action = 'ADD'
        row.operator(op, text="Remove", icon='REMOVE').action = 'REMOVE'
        col.operator(op, text="Select Mask Faces", icon='RESTRICT_SELECT_OFF').action = 'SELECT'
        col.operator(op, text="Clear", icon='X').action = 'CLEAR'


def draw_select_menu(self, context):
    """Edit Mode's Select menu: select the mask's faces."""
    self.layout.separator()
    self.layout.operator(MaskEditMeshOperator.bl_idname, text="Pixel Painter Mask Faces").action = 'SELECT'


def register():
    unregister()
    bpy.types.VIEW3D_MT_select_edit_mesh.append(draw_select_menu)


def unregister():
    """Remove the menu entry -- also one a previous load of the add-on appended (a reload
    makes a new function)."""
    menu = bpy.types.VIEW3D_MT_select_edit_mesh
    funcs = getattr(getattr(menu, 'draw', None), '_draw_funcs', None) or ()
    for fn in list(funcs):
        if getattr(fn, '__name__', None) == draw_select_menu.__name__ \
                and getattr(fn, '__module__', None) == draw_select_menu.__module__:
            try:
                menu.remove(fn)
            except Exception:
                pass


classes = (MaskEditMeshOperator, VIEW3D_PT_pixel_painter_mask)
