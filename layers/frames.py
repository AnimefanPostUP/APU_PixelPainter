"""Animated layers: N x N tiled animations, one image per frame."""

import bpy
import numpy as np

from ..model import layer_stack as ls
from ..model.layer_stack import ANIM_KEY, FRAME_KEY, FRAME_OF_KEY, Layer
from ..utils import pixel_io
from . import storage
from .core import (find_image, is_protected, load, peek, remerge, set_error, set_status, set_warning, uid_of,
                   _commit, _frame_name, _frames, _image_name, _new_image, _Op, _orphan, _peek,
                   _write_history)
from .focus import follow_focus


# ---------------------------------------------------------------------------
# Animated layers (N x N tiled animations: one image per frame)
# ---------------------------------------------------------------------------

def _mark_frames(layer):
    """Every frame image of ``layer`` carries what it is (``ANIM_KEY`` "4x4", its index,
    the layer's uid) -- like the uid, on the image itself; a still layer's image none."""
    _mark_frames_with(layer, find_image)


def _mark_frames_with(layer, resolve):
    for k, uid in enumerate(layer.frame_uids()):
        img = resolve(uid)
        if img is None or is_protected(img):
            continue
        try:
            if layer.animated:
                label = layer.anim_label()
                if img.get(ANIM_KEY) != label:
                    img[ANIM_KEY] = label
                if img.get(FRAME_KEY) != k:
                    img[FRAME_KEY] = k
                if img.get(FRAME_OF_KEY) != layer.uid:
                    img[FRAME_OF_KEY] = layer.uid
            else:
                for key in (ANIM_KEY, FRAME_KEY, FRAME_OF_KEY):
                    if key in img:
                        del img[key]
        except Exception:
            pass


def set_animation(target, index, tiles):
    """Make layer ``index`` an N x N tiled animation (``tiles`` N; frames added are copies
    of its last frame, frames past the new count are dropped -- kept for undo), or a still
    layer again (``tiles`` < 2: the frame shown now stays)."""
    stack = load(target)
    if stack is None or not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    if not layer.is_pixel:
        set_warning(f"'{layer.name}' is {'a group' if layer.is_group else 'an FX layer'}: only pixel "
                    f"layers are animated")
        return
    if layer.locked:
        set_warning(f"Layer '{layer.name}' is locked")
        return
    tiles = int(tiles) if int(tiles) >= 2 else 0
    if tiles == (layer.tiles if layer.animated else 0):
        return
    w, h = target.size
    with _Op():
        uids = layer.frame_uids()
        if tiles == 0:
            shown = stack.shown_uid(layer)
            base, frame_img = find_image(layer.uid), find_image(shown)
            if shown != layer.uid and base is not None and frame_img is not None:
                _write_history(base, pixel_io.read(frame_img), "Make Layer Still")
            for uid in layer.frames:
                _orphan(uid)
            layer.frames, layer.tiles = [], 0
            message = f"'{layer.name}' is a still layer again"
        else:
            count = ls.tile_count(tiles)
            if count > len(uids):
                src = find_image(uids[-1])
                pixels = pixel_io.read(src) if src is not None and tuple(src.size) == (w, h) else None
                for k in range(len(uids), count):
                    img = _new_image(target, stack, _frame_name(target, layer.name, k), pixels=pixels)
                    uids.append(uid_of(img))
            else:
                for uid in uids[count:]:
                    _orphan(uid)
                uids = uids[:count]
            layer.frames, layer.tiles = uids[1:], tiles
            message = f"'{layer.name}' is a {tiles} x {tiles} animation ({count} frames)"
        _mark_frames(layer)
        stack.frame %= stack.frame_count()
        _frames[stack.uid] = stack.frame
        _commit(target, stack, "Animate Layer" if tiles else "Make Layer Still")
    set_status(message)


def frame_info(target):
    """``(frame shown, frame count, fps)`` of ``target``'s animation, or None without one."""
    stack = peek(target)
    if stack is None or not stack.animated():
        return None
    return stack.frame, stack.frame_count(), stack.fps


def set_frame(target, frame, store=True):
    """Show animation frame ``frame`` (wrapped) of ``target``: every animated layer shows
    its frame, painting goes there. ``store``: also into the file (not while playing).
    True when the texture has an animation."""
    stack = peek(target)
    if stack is None or not stack.animated():
        return False
    frame = int(frame) % stack.frame_count()
    _frames[stack.uid] = frame
    stack.frame = frame
    if store:
        storage.set_frame(target, frame)
    with _Op():
        remerge(target)
    try:
        follow_focus(target)          # an editor showing a frame shows the new one
    except Exception:
        pass
    return True


def set_fps(target, fps):
    stack = peek(target)
    if stack is None:
        return
    fps = max(1, min(ls.MAX_FPS, int(round(fps))))
    storage.set_frame(target, stack.frame, fps)
    _peek.pop(pixel_io.image_key(target), None)


def _frame_label(stack, layer):
    return f"frame {layer.frame_uids().index(stack.shown_uid(layer)) + 1}" if layer.animated else ""


def copy_frame(target, index=None):
    """The frame of an animated layer shown now as a new still layer above it."""
    stack = load(target)
    if stack is None or not stack.can_add():
        set_warning("No room for another layer")
        return
    index = stack.active if index is None else index
    src = stack.layers[index]
    if not src.animated:
        set_warning(f"'{src.name}' is not animated: use Duplicate")
        return
    _duplicate(target, stack, index, frames=False)


def duplicate_layer(target, index=None, frames=True):
    """A copy of the layer above it; of an animated layer with every frame (``frames``),
    else only the frame shown now, as a still layer. A group: with copies of its layers."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    if not 0 <= index < len(stack):
        return
    count = len(stack.block(index))
    if not stack.can_add(count):
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    if stack.layers[index].is_pixel and not stack.has_members(index):
        _duplicate(target, stack, index, frames)
    else:
        _duplicate_block(target, stack, index)


def _copy_one(target, stack, src, name, parent, uid=None):
    """A copy of ``src`` named ``name`` in the group ``parent`` (new images for its frames
    and mask; ``uid``: a group / FX layer's new uid), or None when an image is missing."""
    layer = Layer(uid=uid or ls.new_uid(), name=name, opacity=src.opacity, blend=src.blend, visible=src.visible,
                  locked=src.locked, mask_enabled=src.mask_enabled, kind=src.kind, parent=parent, fx=src.fx,
                  params=dict(src.params), expanded=src.expanded, passthrough=src.passthrough)
    if src.is_pixel:
        new_uids = []
        for k, uid in enumerate(src.frame_uids()):
            img = find_image(uid)
            if img is None:
                return None
            copy = _new_image(target, stack, _frame_name(target, name, k), pixels=pixel_io.read(img))
            new_uids.append(uid_of(copy))
        layer.uid = new_uids[0]
        if len(new_uids) > 1:
            layer.frames, layer.tiles = new_uids[1:], src.tiles
    mask_img = find_image(src.mask) if src.mask else None
    if mask_img is not None:
        m = _new_image(target, stack, _image_name(target, name, True), pixels=pixel_io.read(mask_img),
                       fill=(1.0, 1.0, 1.0, 1.0))
        layer.mask = uid_of(m)
        layer.mask_model = dict(src.mask_model)
    return layer


def _duplicate_block(target, stack, index):
    """A copy of the group / FX layer ``index`` (a group with copies of all its layers) above it."""
    src = stack.layers[index]
    start = stack.block_start(index)
    with _Op():
        uids = {stack.layers[k].uid: ls.new_uid() for k in range(start, index + 1)
                if stack.layers[k].is_group}           # old group uid -> its copy's
        copies = []
        names = {layer.name for layer in stack.layers}
        for k in range(start, index + 1):
            old = stack.layers[k]
            base = f"{old.name} copy"
            name, n = base, 2
            while name in names:
                name, n = f"{base} {n}", n + 1
            names.add(name)
            parent = uids.get(old.parent, old.parent) if k != index else src.parent
            layer = _copy_one(target, stack, old, name, parent, uids.get(old.uid))
            if layer is None:
                set_error(f"The image of '{old.name}' is missing")
                return
            _mark_frames(layer)
            copies.append(layer)
        by_old = {stack.layers[k].uid: copy for k, copy in zip(range(start, index + 1), copies)}
        for k, copy in zip(range(start, index + 1), copies):      # children of a copied pixel layer
            old_parent = stack.layers[k].parent
            if k != index and old_parent in by_old:
                copy.parent = by_old[old_parent].uid
        stack.layers[index + 1:index + 1] = copies
        stack.normalize()
        stack.active = stack.index_of(copies[-1].uid)
        stack.edit_mask = False
        _commit(target, stack, "Duplicate Group" if src.is_group else "Duplicate Layer")
    inner = len(copies) - 1
    set_status(f"Duplicated '{src.name}'" + (f" with its {inner} layer(s)" if inner else ""))


def _duplicate(target, stack, index, frames):
    src = stack.layers[index]
    uids = src.frame_uids() if (frames and src.animated) else [stack.shown_uid(src)]
    sources = [find_image(uid) for uid in uids]
    if any(img is None for img in sources):
        set_error("The layer's image is missing")
        return
    still_frame = not frames and src.animated
    with _Op():
        suffix = _frame_label(stack, src) if still_frame else "copy"
        name = stack.unique_name(f"{src.name} {suffix}")
        new_uids = []
        for k, img in enumerate(sources):
            copy = _new_image(target, stack, _frame_name(target, name, k), pixels=pixel_io.read(img))
            new_uids.append(uid_of(copy))
        layer = Layer(uid=new_uids[0], name=name, opacity=src.opacity, blend=src.blend,
                      visible=src.visible, mask_enabled=src.mask_enabled, parent=src.parent)
        if len(new_uids) > 1:
            layer.frames, layer.tiles = new_uids[1:], src.tiles
        mask_img = find_image(src.mask) if src.mask else None
        if mask_img is not None:
            m = _new_image(target, stack, _image_name(target, name, True), pixels=pixel_io.read(mask_img),
                           fill=(1.0, 1.0, 1.0, 1.0))
            layer.mask = uid_of(m)
            layer.mask_model = dict(src.mask_model)
        stack.insert(layer, index + 1)
        _mark_frames(layer)
        _commit(target, stack, "Copy Frame" if still_frame else "Duplicate Layer")
    if still_frame:
        set_status(f"The {_frame_label(stack, src)} of '{src.name}' is the new layer '{name}'")
    else:
        set_status(f"Duplicated '{src.name}'" + (f" with its {len(new_uids)} frames" if len(new_uids) > 1 else ""))


def sheet_pixels(frames, tiles, w, h):
    """The frames (``(h, w, 4)`` each, frame 0 first) as one N x N sheet ``(N h, N w, 4)``:
    left to right, top to bottom (rows of Blender's pixels go bottom-up)."""
    sheet = np.zeros((tiles * h, tiles * w, 4), dtype=np.float32)
    for k, px in enumerate(frames[:tiles * tiles]):
        col, row = k % tiles, k // tiles
        y0 = (tiles - 1 - row) * h
        sheet[y0:y0 + h, col * w:(col + 1) * w] = px
    return sheet


def export_layer(target, index=None):
    """A new image (not a layer) of the layer's pixels -- of an animated layer the sprite
    sheet: its frames as N x N tiles. Save it with Image > Save As."""
    stack = peek(target)
    if stack is None:
        return None
    index = stack.active if index is None or not 0 <= index < len(stack) else index
    layer = stack.layers[index]
    w, h = target.size
    if layer.is_fx:
        set_warning(f"'{layer.name}' is an FX layer: it has no pixels to export")
        return None
    if layer.is_group:
        from .operations import group_pixels
        pixels = group_pixels(target, stack, index)
        if pixels is None:
            return None
        return _new_export(target, layer, pixels, w, h, "export")
    frames = []
    for uid in layer.frame_uids():
        img = find_image(uid)
        if img is None or tuple(img.size) != (w, h):
            set_error(f"An image of '{layer.name}' is missing")
            return None
        frames.append(pixel_io.read(img).reshape(h, w, 4))
    if layer.animated:
        pixels, (ew, eh), what = sheet_pixels(frames, layer.tiles, w, h), (w * layer.tiles, h * layer.tiles), "sheet"
    else:
        pixels, (ew, eh), what = frames[0], (w, h), "export"
    return _new_export(target, layer, pixels, ew, eh, what)


def _new_export(target, layer, pixels, ew, eh, what):
    out = bpy.data.images.new(f"{target.name}.{layer.name}.{what}", ew, eh, alpha=True,
                              float_buffer=bool(target.is_float))
    try:
        out.colorspace_settings.name = target.colorspace_settings.name
    except Exception:
        pass
    out.pixels.foreach_set(np.ascontiguousarray(pixels, dtype=np.float32).reshape(-1))
    out.update()
    if layer.animated:
        out[ANIM_KEY] = layer.anim_label()   # a sheet, not a layer: no uid / owner
    set_status(f"Exported '{layer.name}' as the image '{out.name}' ({ew} x {eh}"
               + (f", {layer.tiles} x {layer.tiles} frames" if layer.animated else "") + "): Image > Save As writes it")
    return out
