"""Save the painted image (the pen menu's *Save* button).

``image.pixel_painter_save_image`` saves the image being painted (the Image
Editor's image or the 3D Viewport's paint canvas) the way the settings say
(settings popup > Pen > Save Image):

* ``pixel_painter_save_image_method``

  - ``AUTO``: a packed image is repacked, an image with a file is saved to it,
    anything else (e.g. a new, generated image) is packed;
  - ``PACK``: always packed into the .blend;
  - ``FILE``: always written to a file -- its own, else
    ``pixel_painter_save_image_folder`` / ``<image name>.png`` (relative paths
    need a saved .blend; a packed image is unpacked to that file).

* ``pixel_painter_save_image_blend`` (default off): also save the .blend afterwards
  (packed pixels only reach the disk with the .blend).

A texture with layers (``layers/service.py``): the texture holds the merged result and is
saved as above; its layer and mask images are packed into the .blend (only the changed
ones). What was saved goes to the pen menu's popup beside Save (state
``pen_save_report``: ``(time, lines)``, lines from ``model/save_report.py``) and the
status bar.
"""

import os
import time

import bpy
from bpy.types import Operator

from ...core.state import STATE
from ...layers import service as layers
from ...model import save_report
from ...utils import blender_utils

REPORT_KEY = 'pen_save_report'


def _pack(image):
    """Pack the current pixels (a modified image is packed as PNG from memory)."""
    image.pack()
    return "packed into the .blend"


def _save_to_own_file(image):
    image.save()
    return f"saved to {image.filepath}"


def _target_path(image, folder):
    """Absolute path for an image without a file: ``folder`` / ``<name>.png``."""
    if folder.startswith('//') and not bpy.data.is_saved:
        raise RuntimeError("save the .blend first (the folder is relative to it)")
    name = bpy.path.clean_name(os.path.splitext(image.name)[0]) or "image"
    return os.path.join(bpy.path.abspath(folder), name + ".png")


def _save_as_file(image, folder):
    """Write ``image`` to a file: its own path, else one in ``folder``."""
    has_path = bool(image.filepath_raw)
    if image.packed_file is not None:
        image.pack()                                   # the current pixels, not the old packed ones
        if not has_path:
            image.filepath_raw = _target_path(image, folder)
        os.makedirs(os.path.dirname(bpy.path.abspath(image.filepath_raw)), exist_ok=True)
        image.unpack(method='WRITE_ORIGINAL')
        return f"unpacked to {image.filepath}"
    if not has_path or image.source == 'GENERATED':
        path = _target_path(image, folder)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        image.filepath_raw = path
        image.file_format = 'PNG'
    return _save_to_own_file(image)


def save_image(image, method, folder):
    """Save ``image`` with ``method`` ('AUTO' / 'PACK' / 'FILE'); returns what happened."""
    if method == 'PACK':
        return _pack(image)
    if method == 'FILE':
        return _save_as_file(image, folder)
    if image.packed_file is not None:
        return _pack(image)
    if image.filepath_raw and image.source == 'FILE':
        return _save_to_own_file(image)
    return _pack(image)


class PixelPainterSaveImageOperator(Operator):
    """Save the painted image (how: settings > Pen > Save Image)"""
    bl_idname = "image.pixel_painter_save_image"
    bl_label = "Save Image"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        return blender_utils.get_display_image(context) is not None

    def execute(self, context):
        wm = context.window_manager
        image = blender_utils.get_display_image(context)   # with layers: the merged texture
        if image is None:
            self.report({'WARNING'}, "No image to save")
            return {'CANCELLED'}
        image = layers.target_for(image)                    # a layer image shown: its texture
        method = getattr(wm, 'pixel_painter_save_image_method', 'AUTO')
        folder = getattr(wm, 'pixel_painter_save_image_folder', "//textures/") or "//"
        report = {'texture': image.name, 'texture_done': None, 'texture_error': None,
                  'layers': (0, 0), 'masks': (0, 0), 'blend': None, 'errors': []}
        try:
            report['texture_done'] = _short(save_image(image, method, folder))
        except Exception as exc:
            report['texture_error'] = f"not saved: {exc}"
        if layers.has_layers(image):
            packed = layers.pack_layers(image)
            report['layers'], report['masks'] = tuple(packed['layers']), tuple(packed['masks'])
            report['errors'] += packed['errors']
        if getattr(wm, 'pixel_painter_save_image_blend', False):
            if not bpy.data.is_saved:
                report['blend'] = 'unsaved'
            else:
                try:
                    bpy.ops.wm.save_mainfile()
                    report['blend'] = 'saved'
                except Exception as exc:
                    report['blend'] = 'failed'
                    report['errors'].append(str(exc))
        lines = save_report.lines(report)
        STATE[REPORT_KEY] = (time.perf_counter(), lines)
        failed = report['texture_error'] or report['errors'] or report['blend'] == 'failed'
        self.report({'WARNING' if failed else 'INFO'}, "; ".join(lines))
        for area in context.screen.areas if context.screen else ():
            area.tag_redraw()
        return {'FINISHED'} if save_report.count(report) else {'CANCELLED'}


def _short(what):
    """``saved to C:/long/path/tex.png`` -> ``saved to tex.png`` (the popup is narrow)."""
    for prefix in ("saved to ", "unpacked to "):
        if what.startswith(prefix):
            return prefix + os.path.basename(what[len(prefix):]) or what
    return what


classes = (PixelPainterSaveImageOperator,)
