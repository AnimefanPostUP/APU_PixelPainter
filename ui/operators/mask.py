"""Paint mask operators (settings popup; the pen menu calls tools/mask/ directly).

* ``image.pixel_painter_mask_pick``: start / stop choosing islands / parts on
  the canvas (needs a running Pixel Painter session; turns the mask on).
* ``image.pixel_painter_mask_clear``: forget the chosen islands / parts.
* ``object.pixel_painter_mask_edit_mode``: choose faces in Edit Mode (``tools/mask/editmode.py``).
* ``mesh.pixel_painter_mask`` + the 3D Viewport sidebar panel: the mask from / to the selection
  while already in Edit Mode (``tools/mask/editmesh.py``).
"""

from bpy.types import Operator

from ...core.state import STATE
from ...tools.mask import data as mask_data
from ...tools.mask import editmesh as mask_editmesh
from ...tools.mask import editmode as mask_editmode
from ...tools.mask import tool as mask_tool
from ...utils.blender_utils import redraw_editors


class PixelPainterMaskPickOperator(Operator):
    """Start / stop choosing UV islands or mesh parts on the canvas (tap to toggle, Esc: done)"""
    bl_idname = "image.pixel_painter_mask_pick"
    bl_label = "Edit Mask"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        mask_tool.set_picking(STATE, context, not STATE.get('mask_picking'))
        return {'FINISHED'}


class PixelPainterMaskClearOperator(Operator):
    """Forget the chosen UV islands / mesh parts of this project"""
    bl_idname = "image.pixel_painter_mask_clear"
    bl_label = "Clear Mask"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mask_data.clear(context)
        redraw_editors(context)
        return {'FINISHED'}


classes = (PixelPainterMaskPickOperator, PixelPainterMaskClearOperator, *mask_editmode.classes,
           *mask_editmesh.classes)
