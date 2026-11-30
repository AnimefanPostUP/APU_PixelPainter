"""Paint Selected Faces (UV): fill the UV area of the mesh's selected faces (Edit Mode)
with the primary color, on the paint image (with layers: the active layer)."""

import bmesh
import bpy
import numpy as np
from bpy.types import Operator

from ...core import history
from ...core.state import SETTINGS
from ...layers import service as layers
from ...utils import blender_utils, native, pixel_io


def selected_triangles_uv(bm):
    """UVs of the selected faces' triangles (T, 3, 2), from the active UV map (None: no map)."""
    uv_layer = bm.loops.layers.uv.active
    if uv_layer is None:
        return None
    tris = [tri for tri in bm.calc_loop_triangles() if tri[0].face.select]
    return np.array([[loop[uv_layer].uv[:] for loop in tri] for tri in tris],
                    dtype=np.float64).reshape(-1, 3, 2)


def fill_uv_triangles(pixels, w, h, tri_uv, color):
    """NumPy twin of ``native.fill_uv_triangles``: every pixel with any corner inside a UV
    triangle becomes opaque ``color``. ``pixels``: (h, w, 4). Returns the painted count."""
    painted = np.zeros((h, w), dtype=bool)
    for a, b, c in tri_uv * (w, h):                       # pixel units
        lo = np.floor(np.minimum(np.minimum(a, b), c)).astype(int)
        hi = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int)
        x0, y0 = max(lo[0], 0), max(lo[1], 0)
        x1, y1 = min(hi[0], w), min(hi[1], h)
        if x1 <= x0 or y1 <= y0:
            continue
        # Corner grid of the box's pixels: (y1 - y0 + 1, x1 - x0 + 1).
        px, py = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        edges = [(p - q, q) for p, q in ((b, a), (c, b), (a, c))]
        d = [e[0] * (py - q[1]) - e[1] * (px - q[0]) for e, q in edges]
        inside = ~((d[0] < 0) | (d[1] < 0) | (d[2] < 0)) | ~((d[0] > 0) | (d[1] > 0) | (d[2] > 0))
        any_corner = inside[:-1, :-1] | inside[1:, :-1] | inside[:-1, 1:] | inside[1:, 1:]
        painted[y0:y1, x0:x1] |= any_corner
    pixels[painted, :3] = color[:3]
    pixels[painted, 3] = 1.0
    return int(painted.sum())


class APU_OT_PaintSelectedFacesUV(Operator):
    bl_idname = "apu.paint_selected_faces_uv"
    bl_label = "Paint Selected Faces (UV)"
    bl_description = "Paint all selected faces in the LMB color using UVs"
    # Runs in mesh Edit Mode, where Blender's undo uses edit-mesh steps; let the
    # UNDO flag create the step and only record the pixel history here.
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH' or obj.mode != 'EDIT':
            self.report({'WARNING'}, "Active object is not a mesh in Edit Mode.")
            return {'CANCELLED'}
        tri_uv = selected_triangles_uv(bmesh.from_edit_mesh(obj.data))
        if tri_uv is None:
            self.report({'WARNING'}, "No UV map found.")
            return {'CANCELLED'}
        if len(tri_uv) == 0:
            self.report({'WARNING'}, "No selected faces to paint.")
            return {'CANCELLED'}
        image = blender_utils.get_paint_image(context)   # with layers: the active layer
        if image is None:
            self.report({'WARNING'}, "No image found in UV/Image Editor.")
            return {'CANCELLED'}
        reason = layers.block_reason(image)
        if reason:
            self.report({'WARNING'}, reason)
            return {'CANCELLED'}

        color = SETTINGS.get_brush_rgb(context)
        w, h = image.size
        history.begin(image)
        buf = pixel_io.read(image)
        painted = native.fill_uv_triangles(buf, w, h, tri_uv, color) if native.enabled() else None
        if painted is None:
            painted = fill_uv_triangles(buf.reshape(h, w, 4), w, h, tri_uv, color)
        pixel_io.write(image, buf)
        history.commit(image, "Paint Selected Faces", push=False)
        self.report({'INFO'}, f"Painted {painted} pixels on {image.name}.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(APU_OT_PaintSelectedFacesUV)


def unregister():
    bpy.utils.unregister_class(APU_OT_PaintSelectedFacesUV)
