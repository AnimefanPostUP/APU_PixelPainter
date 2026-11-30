"""Showing a layer's own image in the Image Editor (the Layers window's picture tap)."""

import bpy

from ..model.layer_stack import OWNER_KEY
from .core import find_image, paint_target, peek, set_error, set_status, set_warning, uid_of
from .operations import select_layer


# ---------------------------------------------------------------------------
# Showing a layer's own image in the Image Editor (the Layers window's picture tap)
# ---------------------------------------------------------------------------

def _image_editors():
    """``(area, space)`` of every Image Editor in every window."""
    wm = getattr(bpy.context, 'window_manager', None)
    for window in getattr(wm, 'windows', ()):
        try:
            areas = window.screen.areas
        except Exception:
            continue
        for area in areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            space = area.spaces.active
            if getattr(space, 'type', None) == 'IMAGE_EDITOR':
                yield area, space


def _belongs(img, target):
    """``img`` is a layer / mask image of ``target`` (also one of a deleted layer)."""
    if img is None or img == target:
        return False
    try:
        owner = img.get(OWNER_KEY)
    except Exception:
        return False
    return bool(owner) and str(owner) == uid_of(target)


def _show(target, img, only_members=False):
    """Show ``img`` in every Image Editor showing ``target`` or one of its images
    (``only_members``: not those showing ``target`` itself). Returns their number."""
    count = 0
    for area, space in _image_editors():
        current = space.image
        if not (_belongs(current, target) or (current == target and not only_members)):
            continue
        count += 1
        if current != img:
            try:
                space.image = img
                area.tag_redraw()
            except Exception:
                count -= 1
    return count


def shown_somewhere(img):
    return img is not None and any(space.image == img for _area, space in _image_editors())


def focus_layer(target, index=None):
    """Paint on the layer ``index`` and show its own image wherever the texture (or one
    of its images) is shown; when that image is shown already, show the texture again."""
    stack = peek(target)
    if stack is None:
        return
    index = stack.active if index is None or not 0 <= index < len(stack) else index
    layer = stack.layers[index]
    if not layer.is_pixel:
        select_layer(target, index)
        set_status(f"'{layer.name}' is {'a group' if layer.is_group else 'an FX layer'}: it has no image of its own")
        return
    img = find_image(stack.shown_uid(layer))
    if img is None:
        set_error(f"The image of '{layer.name}' is missing")
        return
    back = shown_somewhere(img)
    select_layer(target, index, edit_mask=False)
    if back:
        _show(target, target)
        set_status(f"Showing the texture '{target.name}'")
        return
    if _show(target, img):
        set_status(f"Showing layer '{layer.name}' ({img.name}): tap its picture again for the texture")
    else:
        set_warning(f"No Image Editor shows '{target.name}': open one to see the layer's image")


def follow_focus(target):
    """Image Editors showing one of ``target``'s layer / mask images show the image painted
    on now (another layer chosen, Edit Mask, the layer deleted) -- or the texture when it
    has no layers any more -- so what is painted is what is seen."""
    want = paint_target(target)
    if want is not None:
        _show(target, want, only_members=True)
