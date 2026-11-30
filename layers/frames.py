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
    else only the frame shown now, as a still layer."""
    stack = load(target)
    if stack is None or not stack.can_add():
        return
    index = stack.active if index is None else index
    _duplicate(target, stack, index, frames)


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
                      visible=src.visible, mask_enabled=src.mask_enabled)
        if len(new_uids) > 1:
            layer.frames, layer.tiles = new_uids[1:], src.tiles
        mask_img = find_image(src.mask) if src.mask else None
        if mask_img is not None:
            m = _new_image(target, stack, _image_name(target, name, True), pixels=pixel_io.read(mask_img),
                           fill=(1.0, 1.0, 1.0, 1.0))
            layer.mask = uid_of(m)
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
