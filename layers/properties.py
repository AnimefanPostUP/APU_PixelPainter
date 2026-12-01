"""The property group a texture's layer stack is stored in (``Image.pixel_painter_stack``;
reading / writing it: ``layers/storage.py``).

Every property the user can change in the N-panel calls back into the service, which
checks the change (a layer image must have the texture's size, ...) and merges again.
Changes the add-on writes itself happen inside ``storage``'s writing guard: no callback.
"""

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, \
    PointerProperty, StringProperty
from bpy.types import PropertyGroup

from ..model import blend_modes
from . import storage


def _service():
    from . import service
    return service


def _edited(self, _context):
    if not storage.writing():
        _service().on_user_edit(self.id_data)


def _renamed(self, _context):
    if not storage.writing():
        _service().on_user_rename(self.id_data, self)


def _image_changed(self, _context):
    if not storage.writing():
        _service().on_user_reference(self.id_data, self, False)


def _mask_changed(self, _context):
    if not storage.writing():
        _service().on_user_reference(self.id_data, self, True)


def _not_the_texture(self, img):
    return img != self.id_data


class PixelPainterFrameRef(PropertyGroup):
    """One frame of an animated layer (frames 1 .. N x N - 1; frame 0 is the layer's image)"""
    uid: StringProperty(name="Frame ID", description="Identifies the frame's image")
    image: PointerProperty(type=bpy.types.Image, name="Image", poll=_not_the_texture,
                           description="The image holding this frame's pixels (same size as the texture)")


class PixelPainterLayerRef(PropertyGroup):
    """One layer of a texture: its image, mask and how it is merged"""
    uid: StringProperty(
        name="Layer ID", description="Identifies the layer's image (its ID property pixel_painter_layer_uid)")
    name: StringProperty(name="Name", description="Name of the layer", update=_renamed)
    image: PointerProperty(
        type=bpy.types.Image, name="Image", poll=_not_the_texture, update=_image_changed,
        description="The image holding this layer's pixels (same size as the texture)")
    opacity: FloatProperty(
        name="Opacity", description="Opacity of the layer", min=0.0, max=1.0, default=1.0,
        subtype='FACTOR', update=_edited)
    blend: EnumProperty(
        name="Mode", description="Blend mode of the layer", items=blend_modes.enum_items(), default='MIX',
        update=_edited)
    visible: BoolProperty(name="Visible", description="Show the layer", default=True, update=_edited)
    locked: BoolProperty(name="Locked", description="Protect the layer's pixels", default=False, update=_edited)
    mask_uid: StringProperty(name="Mask ID", description="Identifies the mask's image")
    mask: PointerProperty(
        type=bpy.types.Image, name="Mask", poll=_not_the_texture, update=_mask_changed,
        description="The layer's mask (white shows, black hides; same size as the texture)")
    mask_enabled: BoolProperty(name="Use Mask", description="Apply the layer's mask", default=True,
                               update=_edited)
    tiles: IntProperty(name="Animation Tiles", default=0, min=0, max=8, options={'HIDDEN'},
                       description="N of an N x N tiled animation (0: a still layer)")
    frames: CollectionProperty(type=PixelPainterFrameRef, name="Frames")
    kind: StringProperty(name="Kind", default='PIXEL', options={'HIDDEN'},
                         description="PIXEL (an image), GROUP (holds layers) or FX (a filter)")
    parent: StringProperty(name="Group ID", default="", options={'HIDDEN'},
                           description="The uid of the group the layer is in (empty: the top level)")
    fx: StringProperty(name="Filter", default="", options={'HIDDEN'}, description="FX layers: the filter")
    fx_params: StringProperty(name="Filter Settings", default="", options={'HIDDEN'},
                              description="FX layers: the filter's settings (JSON)")
    expanded: BoolProperty(name="Expanded", default=True, options={'HIDDEN'},
                           description="Groups: the layer lists show the group's layers")
    passthrough: BoolProperty(name="Pass Through", default=False, update=_edited,
                              description="Groups: merge the group's layers right onto the layers below "
                                          "(its FX layers reach them too) instead of on their own")
    mask_model: StringProperty(name="Model Mask", default="", options={'HIDDEN'},
                               description="A model mask: the chosen mesh faces drawn into the mask image "
                                           "(JSON; empty: an image mask painted by hand)")
    hooked: BoolProperty(name="Hook to Layer Below", default=False, update=_edited,
                         description="FX layers: filter only the layer right below instead of everything below")


class PixelPainterLayerStack(PropertyGroup):
    """The layers of a texture (Pixel Painter)"""
    version: IntProperty(name="Version", default=0, options={'HIDDEN'})
    uid: StringProperty(
        name="Texture ID", description="Identifies the texture (its ID property pixel_painter_layer_uid)")
    active: IntProperty(name="Active Layer", default=0, min=0, update=_edited)
    edit_mask: BoolProperty(name="Edit Mask", description="Paint the active layer's mask", default=False,
                            update=_edited)
    revision: IntProperty(name="Revision", default=0, options={'HIDDEN'})
    frame: IntProperty(name="Frame", default=0, min=0, options={'HIDDEN'},
                       description="The animation frame shown (animated layers)")
    fps: IntProperty(name="FPS", default=8, min=1, max=60, options={'HIDDEN'},
                     description="Playback speed of the animated layers")
    layers: CollectionProperty(type=PixelPainterLayerRef, name="Layers")


classes = (PixelPainterFrameRef, PixelPainterLayerRef, PixelPainterLayerStack)


def register():
    for cls in classes:
        try:
            bpy.utils.register_class(cls)
        except ValueError:          # already registered (a failed reload)
            bpy.utils.unregister_class(cls)
            bpy.utils.register_class(cls)
    bpy.types.Image.pixel_painter_stack = PointerProperty(type=PixelPainterLayerStack)


def unregister():
    try:
        del bpy.types.Image.pixel_painter_stack
    except AttributeError:
        pass
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
