"""Texture layer operations on a composite (``target``; ``index`` = position in the
stack, 0 = bottom): layers, masks, merging.
"""

import bpy
import numpy as np

from ..model import layer_stack as ls
from ..model.layer_stack import Layer, LayerStack, OWNER_KEY
from ..paint import layer_composite as lc
from ..utils import pixel_io
from . import storage
from .core import (composite_of, find_image, has_layers, invalidate, load, merged_pixels, missing_layers,
                   pack_image, peek, refresh, remerge, set_error, set_status, set_warning, uid_of, _commit,
                   _editable, _ensure_uid, _frame_name, _image_name, _IMAGE_TYPES, _index, _later,
                   _new_image, _no_pixels_reason, _Op, _orphan, _peek, _push_now, _raw, _selection, _store,
                   _write_history)


# ---------------------------------------------------------------------------
# Operations (``target`` = the composite; index = position in the stack, 0 = bottom)
# ---------------------------------------------------------------------------

def _drop_stale_owner(img):
    """``img`` was a layer / mask image of a texture that is gone (deleted, or a restored
    copy removed): it is a texture of its own now -- the old owner mark goes."""
    try:
        if img.get(OWNER_KEY) and (composite_of(img) is None or _raw(img)):
            del img[OWNER_KEY]
    except Exception:
        pass


def enable(target):
    """Give ``target`` layers: its pixels become the *Background* layer."""
    if has_layers(target):
        return peek(target)
    if not _editable(target):
        return None
    _drop_stale_owner(target)
    with _Op():
        stack = LayerStack(uid=_ensure_uid(target))
        base = _new_image(target, stack, _image_name(target, ls.BASE_NAME), pixels=pixel_io.read(target))
        stack.insert(Layer(uid=uid_of(base), name=ls.BASE_NAME), 0)
        _commit(target, stack, "Enable Layers")
    set_status("Layers on: paint on the new layers, the texture shows the result")
    return stack


def _swap_image_users(old, new):
    """Show / use ``new`` wherever ``old`` was: Image Editors, texture paint canvases and
    the image nodes of local materials / node groups. Returns (swapped nodes, nodes in
    linked trees that keep ``old``)."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            for space in area.spaces:
                try:
                    if space.type == 'IMAGE_EDITOR' and space.image == old:
                        space.image = new
                except Exception:
                    pass
    for scene in bpy.data.scenes:
        try:
            ip = scene.tool_settings.image_paint
            if ip.canvas == old:
                ip.canvas = new
        except Exception:
            pass
    swapped = kept = 0
    trees = [m.node_tree for m in bpy.data.materials if getattr(m, 'node_tree', None) is not None]
    trees += list(bpy.data.node_groups)
    for tree in trees:
        for node in tree.nodes:
            if getattr(node, 'image', None) != old:
                continue
            owner = getattr(tree, 'id_data', tree)
            if getattr(owner, 'library', None) is not None or getattr(tree, 'library', None) is not None:
                kept += 1
                continue
            try:
                node.image = new
                swapped += 1
            except Exception:
                kept += 1
    return swapped, kept


def make_local_copy(target):
    """A local, packed duplicate of the protected texture ``target`` (its pixels, size,
    depth, color space and alpha mode), used in place of ``target`` everywhere it can be
    (:func:`_swap_image_users`) and given layers (``target``'s pixels become the
    Background layer of the copy). ``target`` itself stays unchanged. Returns the copy."""
    if target is None:
        set_warning("No texture")
        return None
    name = getattr(target, 'name', "?")
    try:
        w, h = target.size
        if w == 0 or h == 0:
            set_error(_no_pixels_reason(target))
            return None
        pixels = pixel_io.read(target)
    except Exception as exc:
        set_error(f"Could not read '{name}': {exc}")
        return None
    with _Op():
        copy = bpy.data.images.new(f"{name}.local", w, h, alpha=True,
                                   float_buffer=bool(target.is_float))
        try:
            copy.alpha_mode = target.alpha_mode
        except Exception:
            pass
        try:
            copy.colorspace_settings.name = target.colorspace_settings.name
        except Exception:
            pass
        copy.pixels.foreach_set(np.ascontiguousarray(pixels, dtype=np.float32).reshape(-1))
        copy.update()
        copy.use_fake_user = True
        try:
            pack_image(copy)   # a generated image would come back blank after reopening / undo
        except Exception as exc:
            print(f"Pixel Painter: could not pack the local copy {copy.name!r}: {exc}")
        swapped, kept = _swap_image_users(target, copy)
    if enable(copy) is None:
        return copy
    text = f"Layers on a local copy of '{name}': '{copy.name}'"
    if kept:
        text += f" ({kept} node(s) in linked materials still use the original)"
    set_status(text)
    return copy


def add_layer(target, name=None):
    stack = load(target)
    if stack is None:
        stack = enable(target)
        stack = load(target) if stack is not None else None
    if stack is None or not _editable(target):
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    with _Op():
        name = stack.unique_name(name) if name else stack.next_name()
        img = _new_image(target, stack, _image_name(target, name))
        stack.insert(Layer(uid=uid_of(img), name=name))
        _commit(target, stack, "Add Layer")
    set_status(f"Added '{name}'")


def open_images():
    """Images open right now: shown in an Image Editor of any window, or the paint canvas of
    an object in Texture Paint mode (the texture backup's ``active_images``)."""
    try:
        from ..backup.service import active_images
        return active_images()
    except Exception:
        return []


def image_choices(target, opened=None):
    """Images that can become a layer of ``target``: every image with pixels except the
    texture itself, layer / mask images (of any texture) and hidden ones (names starting
    with '.'). Order: the texture's size first (no scaling), other sizes after; within
    each, images open right now (``opened``, default :func:`open_images`) first, then the
    rest by name."""
    size = tuple(target.size) if target is not None else None
    out = []
    for img in bpy.data.images:
        try:
            w, h = img.size
            if (img is target or img.type not in _IMAGE_TYPES or img.get(OWNER_KEY)
                    or img.name.startswith('.') or w <= 0 or h <= 0):
                continue
        except Exception:
            continue
        out.append(img)
    opened = open_images() if opened is None else opened
    first = {pixel_io.image_key(img): i for i, img in enumerate(opened)}

    def order(img):
        rank = first.get(pixel_io.image_key(img))
        return (tuple(img.size) != size, rank is None, rank or 0, img.name.lower())
    return sorted(out, key=order)


def add_layer_from_image(target, src):
    """A new layer (above the active one) holding a copy of ``src``'s pixels, scaled to the
    texture's size by nearest neighbour when the sizes differ. ``src`` stays as it is."""
    if src is None:
        return
    stack = load(target)
    if stack is None:
        enable(target)
        stack = load(target)
    if stack is None or not _editable(target):
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    try:
        sw, sh = src.size
        pixels = pixel_io.read(src).reshape(sh, sw, 4)
    except Exception as exc:
        set_error(f"Could not read '{src.name}': {exc}")
        return
    w, h = target.size
    scaled = (sw, sh) != (w, h)
    pixels = lc.resize_nearest(pixels, w, h)
    with _Op():
        name = stack.unique_name(src.name[:40])
        img = _new_image(target, stack, _image_name(target, name), pixels=pixels)
        stack.insert(Layer(uid=uid_of(img), name=name))
        _commit(target, stack, "Add Image Layer")
    set_status(f"Added '{src.name}' as a layer" + (f" (scaled from {sw} x {sh})" if scaled else ""))


def delete_layer(target, index=None):
    stack = load(target)
    if stack is None:
        return
    if len(stack) <= 1:
        set_warning("The last layer cannot be deleted (Apply removes the layers)")
        return
    index = stack.active if index is None else index
    with _Op():
        layer = stack.remove(index)
        if layer is None:
            return
        for uid in (*layer.frame_uids(), layer.mask):
            if uid:
                _orphan(uid)
        _commit(target, stack, "Delete Layer")
    set_status(f"Deleted '{layer.name}'")


def move_layer(target, src, dst):
    stack = load(target)
    if stack is None or not stack.move(src, dst):
        return
    with _Op():
        _commit(target, stack, "Move Layer", pixels_changed=False)


def select_layer(target, index, edit_mask=None):
    """Make the layer at ``index`` active (no undo step: selection is session state)."""
    stack = load(target)
    if stack is None:
        return
    stack.select(index)
    if edit_mask is not None:
        stack.edit_mask = bool(edit_mask) and stack.active_layer.has_mask
    _store(target, stack)


def set_property(target, index, name, value, message=None, later=False, push=True):
    """Set a layer property (``opacity``, ``blend``, ``visible``, ``locked``,
    ``mask_enabled``) and re-merge. ``later``: one undo step once the changes settle (a
    property dragged in the N-panel); ``push=False``: no step yet -- the caller ends the run
    with :func:`flush_pending_undo` (the pen window's slider, when the pen lifts)."""
    stack = load(target)
    if stack is None or not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    if getattr(layer, name) == value:
        return
    setattr(layer, name, value)
    message = message or f"Layer {name.replace('_', ' ').title()}"
    with _Op():
        if push:
            _commit(target, stack, message, later=later, pixels_changed=False)
        else:
            _store(target, stack)
            remerge(target)
            _later['message'] = message     # recorded by flush_pending_undo


def preview_property(target, index, name, value):
    """Set a layer property and re-merge with no undo step at all (a hover preview: the
    caller sets the original value back the same way when the preview ends)."""
    stack = load(target)
    if stack is None or not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    if getattr(layer, name) == value:
        return
    setattr(layer, name, value)
    with _Op():
        _store(target, stack)
        remerge(target)


def toggle_property(target, index, name):
    stack = peek(target)
    if stack is not None and 0 <= index < len(stack):
        set_property(target, index, name, not getattr(stack.layers[index], name))


def rename_layer(target, index, name):
    name = " ".join(str(name or "").split())[:40]
    stack = load(target)
    if stack is None or not name or not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    if name == layer.name:
        return
    layer.name = stack.unique_name(name)
    _name_images(target, layer)
    _commit(target, stack, "Rename Layer")


def _name_images(target, layer):
    """The layer's images (its frames, its mask) named after it."""
    names = [(uid, _frame_name(target, layer.name, k)) for k, uid in enumerate(layer.frame_uids())]
    if layer.mask:
        names.append((layer.mask, _image_name(target, layer.name, True)))
    for uid, name in names:
        img = find_image(uid)
        if img is not None and img.name != name:
            try:
                img.name = name
                _index[uid] = img.name
            except Exception:
                pass


# ---- masks ----------------------------------------------------------------------------

def add_mask(target, index=None):
    """A white (everything shown) mask on the layer; Edit Mask turns on."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if layer.has_mask:
        return
    with _Op():
        img = _new_image(target, stack, _image_name(target, layer.name, True), fill=(1.0, 1.0, 1.0, 1.0))
        layer.mask = uid_of(img)
        layer.mask_enabled = True
        stack.select(index)
        stack.edit_mask = True
        _commit(target, stack, "Add Layer Mask")
    set_status("Mask added: paint black to hide, white to show")


def delete_mask(target, index=None):
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not layer.has_mask:
        return
    with _Op():
        _orphan(layer.mask)
        layer.mask = ""
        if index == stack.active:
            stack.edit_mask = False
        _commit(target, stack, "Delete Layer Mask")


def set_edit_mask(target, on):
    stack = load(target)
    if stack is None:
        return
    stack.edit_mask = bool(on) and stack.active_layer.has_mask
    _store(target, stack)
    set_status("Painting the mask (black hides, white shows)" if stack.edit_mask else "Painting the layer")


def invert_mask(target, index=None):
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    img = find_image(stack.layers[index].mask)
    if img is None:
        return
    with _Op():
        arr = pixel_io.read(img).reshape(-1, 4)
        value = 1.0 - np.clip(arr[:, :3].mean(axis=1) * arr[:, 3], 0.0, 1.0)
        arr[:, 0] = arr[:, 1] = arr[:, 2] = value
        arr[:, 3] = 1.0
        _write_history(img, arr, "Invert Layer Mask")
        _commit(target, stack, "Invert Layer Mask")


def apply_mask(target, index=None):
    """Bake the mask into the layer's alpha and remove it."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    img, mask_img = find_image(layer.uid), find_image(layer.mask)
    if img is None or mask_img is None:
        return
    if layer.locked:
        set_warning(f"Layer '{layer.name}' is locked")
        return
    w, h = target.size
    with _Op():
        if layer.mask_enabled:      # into every frame of an animated layer
            mask = lc.mask_values(pixel_io.read(mask_img).reshape(h, w, 4))
            for uid in layer.frame_uids():
                frame_img = find_image(uid)
                if frame_img is not None:
                    px = pixel_io.read(frame_img).reshape(h, w, 4)
                    _write_history(frame_img, lc.bake_layer(px, 1.0, mask), "Apply Layer Mask")
        _orphan(layer.mask)
        layer.mask = ""
        stack.edit_mask = False
        _commit(target, stack, "Apply Layer Mask")


# ---- merging --------------------------------------------------------------------------

def _layer_pixels(layer, w, h, baked=True, uid=None):
    """``(h, w, 4)`` of a layer (``uid``: one of its frames), its opacity and (enabled) mask
    applied when ``baked``."""
    img = find_image(uid or layer.uid)
    if img is None:
        return None
    px = pixel_io.read(img).reshape(h, w, 4)
    if not baked:
        return px
    mask = None
    if layer.mask and layer.mask_enabled:
        mask_img = find_image(layer.mask)
        if mask_img is not None:
            mask = lc.mask_values(pixel_io.read(mask_img).reshape(h, w, 4))
    return lc.bake_layer(px, layer.opacity, mask)


def _drop(stack, index):
    layer = stack.layers.pop(index)
    for uid in (*layer.frame_uids(), layer.mask):
        if uid:
            _orphan(uid)
    return layer


def merge_down(target, index=None):
    """Merge the layer into the one below it (its mode, opacity and mask applied; the
    lower layer's opacity and mask are baked in, its mode stays)."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    lower_index = stack.merge_down_target(index)
    if lower_index is None:
        set_warning("Nothing below to merge into")
        return
    upper, lower = stack.layers[index], stack.layers[lower_index]
    if upper.animated or lower.animated:
        set_warning("Animated layers are not merged down (it would lose frames): copy the frame as a "
                    "layer, or make the layer still first")
        return
    if lower.locked:
        set_warning(f"Layer '{lower.name}' is locked")
        return
    if not (upper.visible and lower.visible):
        set_warning("Show both layers to merge them")
        return
    w, h = target.size
    lower_img = find_image(lower.uid)
    upper_px = _layer_pixels(upper, w, h, baked=False)
    base = _layer_pixels(lower, w, h)
    if lower_img is None or upper_px is None or base is None:
        set_error("A layer image is missing")
        return
    upper_mask = None
    if upper.mask and upper.mask_enabled:
        mask_img = find_image(upper.mask)
        if mask_img is not None:
            upper_mask = lc.mask_values(pixel_io.read(mask_img).reshape(h, w, 4))
    with _Op():
        merged = lc.blend_over(base, upper_px, upper.blend, upper.opacity, upper_mask)
        _write_history(lower_img, merged, "Merge Down")
        if lower.mask:
            _orphan(lower.mask)
        lower.mask, lower.opacity = "", 1.0
        _drop(stack, index)
        stack.active = stack.index_of(lower.uid)
        stack.edit_mask = False
        _commit(target, stack, "Merge Down")
    set_status(f"Merged '{upper.name}' into '{lower.name}'")


def merge_visible(target, discard_hidden=False):
    """Merge the visible layers into the lowest visible one (Flatten: also drop the hidden
    ones, leaving one layer)."""
    stack = load(target)
    if stack is None:
        return
    visible = [i for i, layer in enumerate(stack.layers) if layer.visible]
    if not visible:
        set_warning("No visible layer")
        return
    keep = stack.layers[visible[0]]
    keep_img = find_image(keep.uid)
    if keep_img is None:
        set_error("A layer image is missing")
        return
    if keep.locked:
        set_warning(f"Layer '{keep.name}' is locked")
        return
    merged = merged_pixels(target)
    if merged is None:
        return            # a layer's image is missing: merging would lose it
    with _Op():
        _write_history(keep_img, merged, "Merge Layers")
        if keep.mask:
            _orphan(keep.mask)
        keep.mask, keep.opacity, keep.blend = "", 1.0, 'MIX'
        for uid in keep.frames:           # the merged frame is all that is left of an animation
            _orphan(uid)
        keep.frames, keep.tiles = [], 0
        for i in reversed(range(len(stack.layers))):
            layer = stack.layers[i]
            if layer is keep:
                continue
            if layer.visible or discard_hidden:
                _drop(stack, i)
        stack.active = stack.index_of(keep.uid)
        stack.edit_mask = False
        _commit(target, stack, "Flatten Layers" if discard_hidden else "Merge Visible")
    set_status("Flattened into one layer" if discard_hidden else "Merged the visible layers")


def apply_layers(target):
    """Finish: keep the merged result as the texture's pixels and remove the layers."""
    stack = load(target)
    if stack is None:
        return
    missing = missing_layers(target)
    if missing:
        set_error(f"Not applied: the image of {', '.join(repr(n) for n in missing[:3])} is missing / "
                   f"unreadable (Refresh first to merge without it)")
        return
    with _Op():
        refresh(target)
        for uid in stack.image_uids():
            _orphan(uid)
        _selection.pop(stack.uid, None)
        storage.clear(target)
        _peek.pop(pixel_io.image_key(target), None)
        invalidate()
        _push_now("Apply Layers")
    set_status("Layers applied: the texture holds the merged result")
