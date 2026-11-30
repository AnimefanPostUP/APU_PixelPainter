"""Texture layers, Blender side.

A texture with layers (the *composite*) stores its :class:`~model.layer_stack.LayerStack`
in the property group ``Image.pixel_painter_stack`` (``layers/storage.py``,
``layers/properties.py``): every layer with real references to its image and mask, and
their uids. Every layer -- and every layer mask -- is an image of its own (same size and
color space, a fake user, packed into the .blend on save), carrying its uid as an ID
property. The composite's pixels are always the merged result, so materials, the Image
Editor and saving keep using the texture as before: the finished texture.

* **IDs**: :func:`repair` (on load, on *Refresh*, after enabling the add-on) moves stacks
  of older files (JSON) into the property group and makes uids and references agree:
  every texture / layer / mask uid belongs to exactly one image (an appended or copied
  texture gets its own uids, a layer image two textures share is copied), a reference
  that lost its image finds it by uid again. :func:`ensure_image_uid` gives any texture
  a uid (the backup does, so a restore finds it after a rename).
* **Editing in Blender**: the N-panel shows the property group itself; a change made
  there calls :func:`on_user_edit` / :func:`on_user_rename` / :func:`on_user_reference`
  (a layer's image swapped for another one of the same size), which check it and merge.

* **Painting**: :func:`paint_target` turns the shown texture into the image the tools
  paint (the active layer, or its mask while *Edit Mask* is on); ``get_paint_image``
  (``utils/blender_utils.py``) goes through it, so every tool paints on the active layer
  without knowing about layers. A locked or hidden layer cannot be painted
  (:func:`block_reason`, checked by the stroke / Filling / selection paths).
* **Merging**: every upload of a layer's pixels (``utils/pixel_io.py`` calls
  :func:`on_upload`) re-merges only the box that changed: the layers' pixels are cached
  (one composite at a time), the changed box is found by comparing with the cache.
  Structural edits, undo / redo and file loads re-merge the whole texture (:func:`refresh`).
* **Undo**: pixel edits of layers are ordinary history steps of the layer images
  (``core/history.py``). Structural edits (add, delete, order, opacity, modes, merges)
  push a global undo step, which restores the stack JSON; images of removed layers are
  only orphaned (no fake user), so undoing a removal finds them again. The active layer
  and Edit Mask are session state (:data:`_selection`): undo does not jump between layers.
  Images a layer edit creates record their first pixels as a history step
  (``history.record_new``), so a redo that re-creates them gets their pixels back.
* **Never merge an incomplete stack**: when a shown layer's (or an enabled mask's) image is
  missing, has another size, cannot be read -- or after loading a file is an unpacked
  generated image (its pixels were never saved: :data:`_suspect`) -- the texture is *not*
  overwritten (it keeps its pixels) and merges / Apply / Flatten refuse; the status line
  names the layer. *Refresh* accepts the stack as it is.
* **Texture file newer than the layers**: the layers live in the .blend, the texture may
  have its own file. Saving the .blend records the file (:data:`FILE_STAMP_KEY`, size +
  crc). When a load finds the file changed since then (saved without the .blend, or
  edited elsewhere) and it does not show the merged layers, the merge would throw that
  work away: its pixels become the top layer *Recovered* instead (:func:`_recover_drifted`).
"""

import time
import zlib

import bpy
import numpy as np
from bpy.app.handlers import persistent

from ..model import layer_stack as ls
from ..model import message_log
from ..model.layer_stack import (ANIM_KEY, FRAME_KEY, FRAME_OF_KEY, OWNER_KEY, UID_KEY, Layer,
                                 LayerStack)
from ..paint import layer_composite as lc
from ..utils import pixel_io
from ..utils.blender_utils import redraw_editors
from . import storage

FILE_STAMP_KEY = "pixel_painter_file_stamp"   # on a composite: its file when the .blend was saved
RECOVERED_NAME = "Recovered"
STATUS = {'text': "", 'time': 0.0, 'level': 'INFO'}   # last message (the Layers window's status line)
LOG = message_log.get('layers', "Layers")             # every message (the Layers window's log button)
PUSH_DELAY = 0.5                     # seconds without changes before a slider's undo step


def set_status(text, level=message_log.INFO):
    """The Layers window's status line, and an entry of the ``layers`` log (its log
    button: a warning blinks it orange, an error turns it red)."""
    STATUS['text'] = str(text or "")
    STATUS['time'] = time.time()
    STATUS['level'] = level
    if STATUS['text']:
        LOG.add(level, STATUS['text'])


def set_warning(text):
    """A request that was refused (a locked layer, no texture, ...)."""
    set_status(text, message_log.WARNING)


def set_error(text):
    """Something went wrong: pixels missing / not saved, an image that cannot be read."""
    set_status(text, message_log.ERROR)


# ---------------------------------------------------------------------------
# Images by uid
# ---------------------------------------------------------------------------

_index = {}            # uid -> image name
_index_count = [-1]    # len(bpy.data.images) at the last rebuild (missing uids: no rebuild meanwhile)


def uid_of(img):
    try:
        value = img.get(UID_KEY)
    except Exception:
        return None
    return str(value) if value else None


def _rebuild_index():
    _index.clear()
    for img in bpy.data.images:
        uid = uid_of(img)
        if uid:
            _index[uid] = img.name
    _index_count[0] = len(bpy.data.images)


def find_image(uid):
    """The image carrying ``uid``, or None."""
    if not uid:
        return None
    name = _index.get(uid)
    if name is not None:
        img = bpy.data.images.get(name)
        if img is not None and uid_of(img) == uid:
            return img
    elif _index_count[0] == len(bpy.data.images):
        return None      # known missing, no image added / removed since
    _rebuild_index()
    name = _index.get(uid)
    return bpy.data.images.get(name) if name else None


def _ensure_uid(img):
    uid = uid_of(img)
    if not uid:
        uid = ls.new_uid()
        img[UID_KEY] = uid
    _index[uid] = img.name
    return uid


# ---------------------------------------------------------------------------
# Stacks
# ---------------------------------------------------------------------------

def ensure_image_uid(img):
    """The uid of ``img`` -- any texture -- given to it when it has none (None for an
    image that cannot be changed: linked)."""
    uid = uid_of(img)
    if uid:
        return uid
    if is_protected(img):
        return None
    uid = ls.new_uid()
    img[UID_KEY] = uid
    _index[uid] = img.name
    return uid


def set_image_uid(img, uid):
    img[UID_KEY] = uid
    _index[uid] = img.name


_peek = {}         # composite key -> (storage signature, stack)
_selection = {}    # stack uid -> (active layer uid, edit mask): session state, survives undo
_frames = {}       # stack uid -> the animation frame shown (session state: playback changes it)


def _raw(img):
    """``img`` stores a layer stack (kept under its old name: many callers)."""
    return storage.present(img)


def _apply_selection(stack):
    frame = _frames.get(stack.uid)
    if frame is not None:
        stack.frame = frame % stack.frame_count()
    sel = _selection.get(stack.uid)
    if sel is None:
        return stack
    index = stack.index_of(sel[0])
    if index is not None:
        stack.active = index
        stack.edit_mask = bool(sel[1]) and stack.layers[index].has_mask
    return stack


def has_layers(img):
    return img is not None and bool(_raw(img))


def peek(img):
    """The stack of the composite ``img`` (shared, read only), or None."""
    if img is None:
        return None
    sig = storage.signature(img)
    if sig is None:
        return None
    key = pixel_io.image_key(img)
    hit = _peek.get(key)
    if hit is None or hit[0] != sig:
        hit = (sig, storage.read(img))
        _peek[key] = hit
    stack = hit[1]
    return _apply_selection(stack) if stack is not None else None


def load(img):
    """A private copy of ``img``'s stack to edit (then :func:`_store`), or None."""
    stack = storage.read(img) if img is not None else None
    return _apply_selection(stack) if stack is not None else None


def _store(img, stack):
    storage.write(img, stack, find_image)
    _peek.pop(pixel_io.image_key(img), None)
    _known.add(pixel_io.image_key(img))
    layer = stack.active_layer
    if layer is not None:
        _selection[stack.uid] = (layer.uid, stack.edit_mask)


def composite_of(img):
    """The composite ``img`` belongs to: itself for a composite, the owner for a layer or
    mask image, else None."""
    if img is None:
        return None
    if _raw(img):
        return img
    try:
        owner = img.get(OWNER_KEY)
    except Exception:
        return None
    if not owner:
        return None
    target = find_image(str(owner))
    stack = peek(target)
    if stack is None or uid_of(img) not in stack.image_uids():
        return None
    return target


def layer_of(img):
    """``(composite, stack, index, is_mask)`` of a layer / mask image, or None."""
    target = composite_of(img)
    if target is None or target is img:
        return None
    stack = peek(target)
    uid = uid_of(img)
    for i, layer in enumerate(stack.layers):
        if layer.frame_index_of(uid) is not None:     # the layer's image or one of its frames
            return target, stack, i, False
        if uid == layer.mask:
            return target, stack, i, True
    return None


def paint_target(img):
    """The image the tools paint when ``img`` is shown: its active layer (or that layer's
    mask while editing it); ``img`` itself without layers."""
    stack = peek(img)
    if stack is None:
        return img
    layer = stack.active_layer
    uid = layer.mask if stack.editing_mask() else stack.shown_uid(layer)   # animated: its frame
    return find_image(uid) or img


def block_reason(img):
    """Why ``img`` may not be painted (a locked / hidden layer, or a composite whose layer
    image is missing), or None."""
    if img is None:
        return None
    if _raw(img):
        return "This texture's layer image is missing (use Refresh / Apply in Layers)"
    found = layer_of(img)
    if found is None:
        return None
    _target, stack, index, _is_mask = found
    layer = stack.layers[index]
    if layer.locked:
        return f"Layer '{layer.name}' is locked"
    if not layer.visible:
        return f"Layer '{layer.name}' is hidden"
    return None


def check_paintable(img):
    """True when ``img`` may be painted; else the reason goes to the status line."""
    reason = block_reason(img)
    if reason:
        set_warning(reason)
        return False
    return True


# ---------------------------------------------------------------------------
# Merging into the composite
# ---------------------------------------------------------------------------

class _Cache:
    """The layer / mask pixels of one composite (``(h, w, 4)`` float32 each), the mask
    values and the merged result."""

    def __init__(self, key, size):
        self.key = key
        self.size = size
        self.pixels = {}     # uid -> rgba (layers and masks)
        self.masks = {}      # mask uid -> (h, w) visibility
        self.result = None
        self.missing = []    # names of shown layers whose image (or enabled mask) is unusable
        self.unsaved = False  # ... because the loaded file did not hold their pixels


_cache = None
_busy = [0]   # > 0: pixel writes of a running layer operation (no incremental merge)
_suspect = set()   # uids of layer / mask images whose pixels were not in the loaded file


def invalidate():
    global _cache
    _cache = None


def _read(img, w, h):
    arr = pixel_io.read(img)
    return arr.reshape(h, w, 4) if arr.size == w * h * 4 else None


def _parts(stack, cache, box=None):
    sl = (slice(box[0], box[1]), slice(box[2], box[3])) if box else (slice(None), slice(None))
    parts = []
    for layer in stack.layers:
        if not layer.visible or layer.opacity <= 0.0:
            continue
        px = cache.pixels.get(stack.shown_uid(layer))
        if px is None:
            continue
        mask = cache.masks.get(layer.mask) if (layer.mask and layer.mask_enabled) else None
        parts.append((px[sl], layer.blend, layer.opacity, None if mask is None else mask[sl]))
    return parts


def _merge(stack, cache, box=None):
    parts = _parts(stack, cache, box)
    if not parts:
        w, h = cache.size
        shape = (box[1] - box[0], box[3] - box[2], 4) if box else (h, w, 4)
        return np.zeros(shape, dtype=np.float32)
    return lc.composite(parts)


def _cache_for(target, stack):
    """``(cache, built)`` for ``target`` (rebuilt when it was another texture / size)."""
    global _cache
    key, size = pixel_io.image_key(target), tuple(target.size)
    if _cache is not None and _cache.key == key and _cache.size == size:
        return _cache, False
    cache = _Cache(key, size)
    w, h = size
    for layer in stack.layers:
        for uid in (*layer.frame_uids(), layer.mask):   # every frame: a frame switch only re-merges
            if not uid:
                continue
            img = find_image(uid)
            px = None
            if img is not None and tuple(img.size) == size and uid not in _suspect:
                try:
                    px = _read(img, w, h)
                except Exception:
                    px = None
            if px is None:
                needed = layer.visible and (uid != layer.mask or layer.mask_enabled)
                if needed and layer.name not in cache.missing:
                    cache.missing.append(layer.name)
                    cache.unsaved = cache.unsaved or uid in _suspect
                continue
            cache.pixels[uid] = px
            if uid == layer.mask:
                cache.masks[uid] = lc.mask_values(px)
    cache.result = _merge(stack, cache)
    _cache = cache
    return cache, True


def _missing_text(cache, target=None):
    """Why ``target`` was not merged -- naming the texture: after an undo / a load every
    texture with layers is merged again, so the message may be about another one."""
    names = ", ".join(f"'{n}'" for n in cache.missing[:3]) + (" ..." if len(cache.missing) > 3 else "")
    tex = f"'{target.name}': " if target is not None else ""
    if cache.unsaved:
        return (f"{tex}the pixels of layer {names} were not saved in this file. The texture keeps its "
                f"pixels (nothing merged); Refresh merges without them")
    return (f"{tex}the image of layer {names} is missing / unreadable. The texture keeps its pixels "
            f"(nothing merged); Refresh merges without it")


def _upload(target, cache):
    """Write the merged result into the texture -- never an incomplete one (a layer's
    image missing): then the texture keeps its pixels. True when written."""
    if cache.missing:
        set_error(_missing_text(cache, target))
        return False
    try:
        target.pixels.foreach_set(cache.result.reshape(-1))
        target.update()
        target.update_tag()   # the 3D Viewport re-renders (EEVEE / Workbench keep old samples)
    except Exception:
        return False
    return True


_SAME = 0.6 / 255.0   # 8-bit textures store the merged floats rounded


def _matches(target, cache):
    """The texture already holds the merged result (a file just loaded)."""
    try:
        current = pixel_io.read(target)
    except Exception:
        return False
    return current.size == cache.result.size and np.allclose(current, cache.result.reshape(-1), atol=_SAME)


def on_upload(img, arr):
    """``pixel_io`` uploaded ``arr`` into ``img``: re-merge the box that changed when
    ``img`` is a layer or a mask."""
    if _busy[0]:
        return
    found = layer_of(img)
    if found is None:
        return
    target, stack, _index_, _is_mask = found
    w, h = target.size
    if tuple(img.size) != (w, h) or arr.size != w * h * 4:
        return
    cache, built = _cache_for(target, stack)
    uid = uid_of(img)
    old = cache.pixels.get(uid)
    if old is None:
        invalidate()
        cache, built = _cache_for(target, stack)
        _upload(target, cache)
        return
    new = arr.reshape(h, w, 4)
    box = lc.changed_box(old, new)
    if box is not None:
        sl = (slice(box[0], box[1]), slice(box[2], box[3]))
        old[sl] = new[sl]
        if uid in cache.masks:
            cache.masks[uid][sl] = lc.mask_values(new[sl])
        cache.result[sl] = _merge(stack, cache, box)
    if box is not None or built:
        _upload(target, cache)


def refresh(target, only_if_changed=False):
    """Merge the whole texture again (after structural edits, undo, loading).
    ``only_if_changed``: leave a texture that already shows the result untouched (so a
    freshly loaded file does not count as modified)."""
    invalidate()
    stack = peek(target)
    if stack is None:
        return
    cache, _built = _cache_for(target, stack)
    if only_if_changed and _matches(target, cache):
        return
    _upload(target, cache)
    redraw_editors()


def remerge(target):
    """Merge again from the cached layer pixels (only the stack's settings changed)."""
    stack = peek(target)
    if stack is None:
        return
    cache, built = _cache_for(target, stack)
    if not built:
        cache.result = _merge(stack, cache)
    _upload(target, cache)
    redraw_editors()


def refresh_all(only_if_changed=True, skip=()):
    """Merge every texture with layers (``skip``: keys of textures to leave as they are)."""
    for img in list(bpy.data.images):
        if _raw(img) and pixel_io.image_key(img) not in skip:
            try:
                refresh(img, only_if_changed)
            except Exception:
                pass


def merged_pixels(target):
    """The merged ``(h, w, 4)`` result of ``target`` (a copy); None while a layer's image
    is missing (the merge would drop it)."""
    stack = peek(target)
    if stack is None:
        return None
    cache, _built = _cache_for(target, stack)
    if cache.missing:
        set_error(_missing_text(cache, target))
        return None
    return cache.result.copy()


def missing_layers(target):
    """Names of shown layers whose image (or enabled mask) cannot be used (checked afresh:
    before Apply / Refresh)."""
    stack = peek(target)
    if stack is None:
        return []
    invalidate()
    cache, _built = _cache_for(target, stack)
    return list(cache.missing)


# ---------------------------------------------------------------------------
# Undo
# ---------------------------------------------------------------------------

_later = {'message': None, 'time': 0.0}


def _push_now(message):
    from ..core import history
    _later['message'] = None
    history.push_undo(message)


def _flush_later():
    message = _later['message']
    if message is None:
        return None
    if time.monotonic() - _later['time'] < PUSH_DELAY:
        return 0.15
    _push_now(message)
    return None


def flush_pending_undo():
    """Record a slider's waiting undo step now (before Undo / Redo run, so the undo goes
    back exactly that change). True when one was waiting."""
    message = _later['message']
    if message is None:
        return False
    _push_now(message)
    return True


def _push_later(message):
    """One undo step after a run of changes (a dragged slider)."""
    _later['message'] = message
    _later['time'] = time.monotonic()
    if not bpy.app.timers.is_registered(_flush_later):
        bpy.app.timers.register(_flush_later, first_interval=PUSH_DELAY)


def _commit(target, stack, message, later=False, pixels_changed=True):
    _store(target, stack)
    if pixels_changed:
        refresh(target)
    else:
        remerge(target)
    if later:
        _push_later(message)
    else:
        _push_now(message)


def _write_history(img, arr, message):
    """Write ``arr`` (flat) into a layer / mask image as its own pixel history step (the
    Blender step is pushed by the structural edit)."""
    from ..core import history
    history.begin(img)
    pixel_io.write(img, arr)
    history.commit(img, message, push=False)


# ---------------------------------------------------------------------------
# Images of layers
# ---------------------------------------------------------------------------

def _image_name(target, layer_name, mask=False):
    return f"{target.name}.{layer_name}{'.mask' if mask else ''}"


def _frame_name(target, layer_name, frame):
    """Frame 0 is the layer's own image (its usual name); frame k: ``.f<k>``."""
    return _image_name(target, layer_name) + (f".f{frame}" if frame else "")


def _new_image(target, stack, name, pixels=None, fill=(0.0, 0.0, 0.0, 0.0)):
    """A layer / mask image for ``target`` (same size, color space and depth)."""
    w, h = target.size
    img = bpy.data.images.new(name, w, h, alpha=True, float_buffer=bool(target.is_float))
    try:
        img.colorspace_settings.name = target.colorspace_settings.name
    except Exception:
        pass
    try:
        img.generated_color = fill     # what a regenerated buffer would be
    except Exception:
        pass
    blank = np.tile(np.asarray(fill, dtype=np.float32), w * h)
    img.pixels.foreach_set(blank)          # what Blender regenerates it to (generated_color)
    img.update()
    img.use_fake_user = True
    img[OWNER_KEY] = stack.uid
    uid = ls.new_uid()
    img[UID_KEY] = uid
    _index[uid] = img.name
    if pixels is not None:
        # Its content as a history step from the blank pixels: a redo that re-creates the
        # image (after undoing its creation) gets the content back.
        from ..core import history
        history.record_new(img, np.ascontiguousarray(pixels, dtype=np.float32).reshape(-1), "New Layer")
    # Packed at once, like a layer after saving. Every stroke changes the image's history
    # stamp, so an undo re-reads the image; Blender rebuilds an unpacked *generated* image
    # from its creation settings then (blank), and the stroke history only restores the
    # last stroke's box: everything else painted on a new layer was cleared by one Ctrl+Z.
    # A packed image keeps its pixels when it is re-read.
    try:
        pack_image(img)
    except Exception as exc:
        print(f"Pixel Painter: could not pack the new layer image {img.name!r}: {exc}")
    return img


def _orphan(uid):
    """Drop an image the stack no longer uses: no fake user (gone after saving and
    reopening), but still there for undo."""
    img = find_image(uid)
    if img is not None:
        try:
            img.use_fake_user = False
        except Exception:
            pass


class _Op:
    """A layer operation: no incremental merge while it writes pixels, no stroke buffer."""

    def __enter__(self):
        pixel_io.end_stroke()
        _busy[0] += 1
        return self

    def __exit__(self, *exc):
        _busy[0] -= 1
        return False


def is_protected(img):
    """``img`` cannot be changed here (linked from another .blend file, a library override
    or otherwise not editable): it cannot have layers, but a local copy of it can
    (:func:`make_local_copy`)."""
    if img is None:
        return False
    try:
        if getattr(img, 'library', None) is not None:
            return True
        if getattr(img, 'override_library', None) is not None:
            return True
        return not getattr(img, 'is_editable', True)
    except Exception:
        return False


def _protected_text(name):
    return (f"'{name}' is protected (linked from another file): make a local copy "
            f"to give it layers")


def _editable(target):
    if target is None:
        set_warning("No texture")
        return False
    name = getattr(target, 'name', "?")
    if is_protected(target):
        set_warning(_protected_text(name))
        return False
    kind = getattr(target, 'type', 'IMAGE')
    if kind not in _IMAGE_TYPES:
        set_warning(f"'{name}' is a {kind.replace('_', ' ').lower()}, not a texture: open a texture to paint on")
        return False
    w, h = target.size          # reading the size loads the image if it can be loaded
    if w == 0 or h == 0:
        set_error(_no_pixels_reason(target))
        return False
    return True


def _no_pixels_reason(img):
    """Why ``img`` has no pixels (0 x 0): its file is missing / unreadable, or nothing was
    loaded (e.g. a packed image that failed to decode)."""
    name = getattr(img, 'name', "?")
    try:
        import os
        source = img.source
        path = img.filepath_raw
        packed = img.packed_file is not None
    except Exception:
        return f"'{name}' has no pixels"
    if source == 'TILED':
        return f"'{name}' is a UDIM (tiled) image: layers need a single image"
    if packed:
        return f"'{name}' is packed but its pixels could not be read"
    if path:
        absolute = bpy.path.abspath(path)
        if not os.path.exists(absolute):
            return f"'{name}': its file is missing ({absolute})"
        return f"'{name}': its file could not be read ({absolute})"
    return f"'{name}' has no pixels (source: {source.lower()})"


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


_IMAGE_TYPES = {'IMAGE', 'UV_TEST'}   # image files and generated images (not render results)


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


# ---------------------------------------------------------------------------
# Handlers: undo / redo, load, save
# ---------------------------------------------------------------------------

def _sync_selection():
    """After an undo the stored active layer is the one of that step, the painted one is
    the session's (:data:`_selection`): store that, so the N-panel shows it."""
    for img in list(bpy.data.images):
        if not _raw(img) or is_protected(img):
            continue
        stack = peek(img)
        if stack is None:
            continue
        try:
            storage.set_selection(img, stack.active, stack.edit_mask)
        except Exception:
            pass


def _refresh_soon():
    refresh_all()
    _sync_selection()
    return None


@persistent
def _on_undo_redo_pre(*_args):
    # A slider's waiting step can no longer be recorded (Ctrl+Z came first): drop it, or it
    # would be pushed after the undo and wipe the redo history.
    _later['message'] = None


@persistent
def _on_undo_redo_post(*_args):
    # After core.history restored the layer pixels (registered after it).
    invalidate()
    _peek.clear()
    _index_count[0] = -1      # images may have come back (redo): look again
    if not bpy.app.timers.is_registered(_refresh_soon):
        bpy.app.timers.register(_refresh_soon, first_interval=0.0)


def _find_suspects():
    """Layer / mask images of the loaded file whose pixels were not saved: generated and
    not packed (packing failed, or the file was saved without this add-on). Merging them
    would overwrite the texture with blank layers."""
    _suspect.clear()
    for img in list(bpy.data.images):
        stack = peek(img) if _raw(img) else None
        if stack is None:
            continue
        for uid in stack.image_uids():
            member = find_image(uid)
            try:
                if member is not None and member.source == 'GENERATED' and member.packed_file is None:
                    _suspect.add(uid)
            except Exception:
                pass
    if _suspect:
        set_error("Some layer images were not saved in this file: the textures keep their pixels "
                   "(Layers > Refresh merges anyway)")


_known = set()          # keys of the composites checked since the file was loaded
_image_count = [-1]     # len(bpy.data.images) the last time the depsgraph handler looked


def _remember_composites():
    _known.clear()
    for img in list(bpy.data.images):
        if _raw(img):
            _known.add(pixel_io.image_key(img))


def _file_stamp(img):
    """``"<size>:<crc32>"`` of the file ``img`` is loaded from, or None (packed, generated,
    no file / unreadable)."""
    try:
        if img.packed_file is not None or img.source != 'FILE' or not img.filepath_raw:
            return None
        path = bpy.path.abspath(img.filepath_raw)
        crc, size = 0, 0
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                crc = zlib.crc32(chunk, crc)
                size += len(chunk)
        return f"{size}:{crc & 0xFFFFFFFF:08x}"
    except Exception:
        return None


def _stamp_files():
    """Saving the .blend: remember the file of every texture with layers as it is now
    (:data:`FILE_STAMP_KEY`), so a load can tell that it was saved again later."""
    for img in list(bpy.data.images):
        if not _raw(img) or is_protected(img):
            continue
        try:
            stamp = _file_stamp(img)
            if stamp:
                img[FILE_STAMP_KEY] = stamp
            elif FILE_STAMP_KEY in img:
                del img[FILE_STAMP_KEY]
        except Exception:
            pass


def _recover_drifted():
    """After loading: a texture whose file changed since the .blend (and its layers) was
    saved -- saved again without the .blend, or edited in another program -- and no longer
    shows what its layers merge to would be overwritten by the merge. Its pixels become a
    new top layer *Recovered* instead (nothing is lost; the texture looks as its file).
    Returns the keys of textures to leave unmerged (no room for another layer)."""
    held, recovered = set(), []
    for target in list(bpy.data.images):
        if not _raw(target) or is_protected(target):
            continue
        try:
            stored = target.get(FILE_STAMP_KEY)
        except Exception:
            stored = None
        current = _file_stamp(target) if stored else None
        if current is None or current == str(stored):
            continue
        stack = load(target)
        if stack is None:
            continue
        invalidate()
        cache, _built = _cache_for(target, stack)
        if cache.missing:
            continue                    # never merged anyway (the texture keeps its pixels)
        if _matches(target, cache):
            target[FILE_STAMP_KEY] = current
            continue
        if not stack.can_add():
            held.add(pixel_io.image_key(target))
            set_warning(f"'{target.name}': its file is newer than its layers and there is no room for "
                       f"another layer: the texture keeps its pixels (Refresh merges the layers)")
            continue
        w, h = target.size
        with _Op():
            pixels = pixel_io.read(target).reshape(h, w, 4)
            name = stack.unique_name(RECOVERED_NAME)
            img = _new_image(target, stack, _image_name(target, name), pixels=pixels)
            stack.insert(Layer(uid=uid_of(img), name=name), len(stack.layers))
            _store(target, stack)
        target[FILE_STAMP_KEY] = current
        recovered.append(target.name)
    invalidate()
    if recovered:
        names = ", ".join(f"'{n}'" for n in recovered[:3]) + (" ..." if len(recovered) > 3 else "")
        set_warning(f"{names}: the texture file is newer than the layers in this .blend -- kept as the "
                   f"top layer '{RECOVERED_NAME}'")
    return held


def _load_refresh():
    try:
        repair()
    except Exception:
        import traceback
        traceback.print_exc()
    _find_suspects()
    held = set()
    try:
        held = _recover_drifted()
    except Exception:
        import traceback
        traceback.print_exc()
    refresh_all(skip=held)
    _remember_composites()
    return None


def check_new_composites():
    """Textures with layers that came in since the last look (appended / linked from
    another file -- Blender has no handler for that): repair their IDs, merge them."""
    fresh = [img for img in list(bpy.data.images) if _raw(img) and pixel_io.image_key(img) not in _known]
    if fresh:
        try:
            repair()
        except Exception:
            import traceback
            traceback.print_exc()
        for img in fresh:
            try:
                refresh(img, only_if_changed=True)
            except Exception:
                pass
    _remember_composites()
    return None


@persistent
def _on_depsgraph_update(*_args):
    try:
        n = len(bpy.data.images)
    except Exception:
        return
    grew = _image_count[0] >= 0 and n > _image_count[0]
    _image_count[0] = n
    if grew and not bpy.app.timers.is_registered(check_new_composites):
        bpy.app.timers.register(check_new_composites, first_interval=0.2)


@persistent
def _on_load_post(*_args):
    invalidate()
    _peek.clear()
    _selection.clear()
    _index.clear()
    _index_count[0] = -1
    _suspect.clear()
    _known.clear()
    _image_count[0] = -1
    if not bpy.app.timers.is_registered(_load_refresh):
        bpy.app.timers.register(_load_refresh, first_interval=0.1)


def needs_pack(img):
    """The image's pixels are not in the .blend's packed data yet (new or changed)."""
    return img.packed_file is None or bool(img.is_dirty)


def pack_image(img):
    """Pack a layer / mask image (PNG; OpenEXR for float images); True when it was packed."""
    img.use_fake_user = True
    if not needs_pack(img):
        return False
    img.file_format = 'OPEN_EXR' if img.is_float else 'PNG'
    img.pack()
    return True


def bundle_unsaved(target):
    """A layer / mask image of the composite ``target`` is not packed / has changes."""
    stack = peek(target)
    if stack is None:
        return False
    for uid in stack.image_uids():
        img = find_image(uid)
        try:
            if img is not None and needs_pack(img):
                return True
        except Exception:
            pass
    return False


def pack_layers(target):
    """Pack every layer and mask image of ``target`` that needs it (the pen menu's Save).
    Returns ``{'layers': (packed, total), 'masks': (packed, total), 'errors': [...]}``."""
    result = {'layers': [0, 0], 'masks': [0, 0], 'errors': []}
    stack = peek(target)
    if stack is None:
        return result
    pixel_io.flush()
    for layer in stack.layers:
        for uid, kind in [(u, 'layers') for u in layer.frame_uids()] + [(layer.mask, 'masks')]:
            img = find_image(uid) if uid else None
            if img is None:
                continue
            result[kind][1] += 1
            try:
                result[kind][0] += bool(pack_image(img))
            except Exception as exc:
                result['errors'].append(f"{layer.name}: {exc}")
    return result


@persistent
def _on_save_pre(*_args):
    """Pack every layer / mask image whose pixels are not in the .blend yet; remember the
    textures' files (:func:`_stamp_files`)."""
    _stamp_files()
    for img in list(bpy.data.images):
        if not _raw(img):
            continue
        stack = peek(img)
        if stack is None:
            continue
        for uid in stack.image_uids():
            layer_img = find_image(uid)
            if layer_img is None:
                continue
            try:
                pack_image(layer_img)
                _suspect.discard(uid)
            except Exception as exc:   # keep saving the others
                print(f"Pixel Painter: could not pack layer image {layer_img.name!r}: {exc}")
                set_error(f"Layer image '{layer_img.name}' could not be packed: its pixels are NOT "
                           f"in the saved file ({exc})")


_HANDLERS = (
    ('undo_pre', _on_undo_redo_pre),
    ('redo_pre', _on_undo_redo_pre),
    ('undo_post', _on_undo_redo_post),
    ('redo_post', _on_undo_redo_post),
    ('load_post', _on_load_post),
    ('save_pre', _on_save_pre),
    ('depsgraph_update_post', _on_depsgraph_update),
)


def register():
    unregister()
    for attr, fn in _HANDLERS:
        getattr(bpy.app.handlers, attr).append(fn)
    pixel_io.set_upload_listener(on_upload)
    if not bpy.app.timers.is_registered(_load_refresh):      # the file open now (add-on enabled)
        bpy.app.timers.register(_load_refresh, first_interval=0.5)


def unregister():
    pixel_io.set_upload_listener(None)
    try:
        from . import animation
        animation.stop()              # no timer left behind (disable / reload)
    except Exception:
        pass
    for attr, fn in _HANDLERS:
        handlers = getattr(bpy.app.handlers, attr)
        for h in list(handlers):
            if h is fn or (getattr(h, '__module__', None) == __name__ and h.__name__ == fn.__name__):
                handlers.remove(h)
    invalidate()


# ---------------------------------------------------------------------------
# Actions by name (the operator, the N-panel and the pen window)
# ---------------------------------------------------------------------------

ACTIONS = (   # (id, label, description)
    ('ENABLE', "Enable Layers", "Give the texture layers: its pixels become the Background layer"),
    ('LOCAL_COPY', "Local Copy with Layers",
     "The texture is protected (linked): use a local copy of it instead and give that layers"),
    ('ADD', "New Layer", "Add an empty layer above the active one"),
    ('DUPLICATE', "Duplicate", "Copy the active layer (with its mask)"),
    ('DELETE', "Delete", "Delete the layer"),
    ('UP', "Move Up", "Move the layer one step up"),
    ('DOWN', "Move Down", "Move the layer one step down"),
    ('SELECT', "Select", "Paint on this layer"),
    ('VISIBLE', "Visibility", "Show / hide the layer"),
    ('LOCK', "Lock", "Lock / unlock the layer's pixels"),
    ('MERGE_DOWN', "Merge Down", "Merge the layer into the one below"),
    ('MERGE_VISIBLE', "Merge Visible", "Merge every visible layer into one"),
    ('FLATTEN', "Flatten", "Merge everything into a single layer (hidden layers are dropped)"),
    ('APPLY', "Apply Layers", "Keep the merged result as the texture and remove the layers"),
    ('ADD_MASK', "Add Mask", "Add a mask to the layer (white shows, black hides)"),
    ('EDIT_MASK', "Edit Mask", "Paint the layer's mask instead of its pixels"),
    ('MASK_ENABLED', "Use Mask", "Turn the layer's mask on / off"),
    ('INVERT_MASK', "Invert Mask", "Invert the layer's mask"),
    ('APPLY_MASK', "Apply Mask", "Bake the mask into the layer's transparency and remove it"),
    ('DELETE_MASK', "Delete Mask", "Remove the layer's mask"),
    ('REFRESH', "Refresh", "Merge the layers into the texture again"),
    ('FOCUS', "Show Layer Image",
     "Paint on this layer and show its own image in the Image Editor (again: the texture)"),
    ('DUPLICATE_FRAME', "Duplicate Frame", "Copy the frame of the animated layer shown now as a still layer"),
    ('COPY_FRAME', "Copy Frame as Layer", "The frame of the animated layer shown now as a new still layer"),
    ('EXPORT', "Export Layer",
     "A new image of the layer's pixels (an animated layer: its frames as an N x N sprite sheet)"),
    ('ANIM_STILL', "Make Still", "The animated layer becomes a still layer (the frame shown now stays)"),
    *((f'ANIM_{n}', f"Animate {n} x {n}", f"Make the layer a {n} x {n} tiled animation ({n * n} frames)")
      for n in ls.TILE_CHOICES),
    ('NEXT_FRAME', "Next Frame", "Show the next animation frame"),
    ('PREV_FRAME', "Previous Frame", "Show the previous animation frame"),
)


def run(target, action, index=None):
    """Run ``action`` (an :data:`ACTIONS` id) on the composite ``target``; ``index``:
    the layer (None / < 0: the active one). Image Editors showing one of the texture's
    layer images follow the layer painted on afterwards (:func:`follow_focus`)."""
    _run(target, action, index)
    if target is not None:
        try:
            follow_focus(target)
        except Exception:
            pass


# Actions on the texture itself (it needs no layers yet).
_TEXTURE_ACTIONS = {'LOCAL_COPY': make_local_copy, 'ENABLE': enable, 'ADD': add_layer}

# Actions on one layer: ``fn(target, index)``.
_LAYER_ACTIONS = {
    'DUPLICATE': duplicate_layer,
    'DUPLICATE_FRAME': lambda target, index: duplicate_layer(target, index, frames=False),
    'COPY_FRAME': copy_frame,
    'EXPORT': export_layer,
    'ANIM_STILL': lambda target, index: set_animation(target, index, 0),
    'DELETE': delete_layer,
    'UP': lambda target, index: move_layer(target, index, index + 1),
    'DOWN': lambda target, index: move_layer(target, index, index - 1),
    'SELECT': select_layer,
    'VISIBLE': lambda target, index: toggle_property(target, index, 'visible'),
    'LOCK': lambda target, index: toggle_property(target, index, 'locked'),
    'MERGE_DOWN': merge_down,
    'MERGE_VISIBLE': lambda target, index: merge_visible(target),
    'FLATTEN': lambda target, index: merge_visible(target, discard_hidden=True),
    'APPLY': lambda target, index: apply_layers(target),
    'ADD_MASK': add_mask,
    'MASK_ENABLED': lambda target, index: toggle_property(target, index, 'mask_enabled'),
    'INVERT_MASK': invert_mask,
    'APPLY_MASK': apply_mask,
    'DELETE_MASK': delete_mask,
    'FOCUS': lambda target, index: focus_layer(target, index),    # (defined further down)
}


def _run(target, action, index=None):
    if target is None:
        set_warning("No texture")
        return
    if action in _TEXTURE_ACTIONS:
        _TEXTURE_ACTIONS[action](target)
        return
    stack = peek(target)
    if stack is None:
        set_warning("The texture has no layers")
        return
    if index is None or index < 0 or index >= len(stack):
        index = stack.active
    if action in _LAYER_ACTIONS:
        _LAYER_ACTIONS[action](target, index)
    elif action.startswith('ANIM_') and action[5:].isdigit():
        set_animation(target, index, int(action[5:]))
    elif action in ('NEXT_FRAME', 'PREV_FRAME'):
        set_frame(target, stack.frame + (1 if action == 'NEXT_FRAME' else -1))
    elif action == 'EDIT_MASK':
        if index != stack.active:
            select_layer(target, index, edit_mask=True)
        else:
            set_edit_mask(target, not stack.edit_mask)
    elif action == 'REFRESH':
        _refresh_action(target)


def _refresh_action(target):
    """Refresh: repair IDs and references, accept the layers as they are, merge again (layers
    whose image is missing are hidden first)."""
    notes = repair()
    stack = peek(target)
    if stack is None:
        set_warning("The texture has no layers")
        return
    _suspect.difference_update(set(stack.image_uids()))     # the user accepts the layers as they are
    missing = missing_layers(target)
    if missing:
        set_property_free_missing(target, missing)
    refresh(target)
    if not missing_layers(target):
        set_status("Merged again" + (f" ({'; '.join(notes)})" if notes else ""))


def set_property_free_missing(target, names):
    """Refresh with a layer image missing: hide those layers (undoable) so the rest merges;
    the status says which."""
    stack = load(target)
    if stack is None:
        return
    hidden = []
    for layer in stack.layers:
        if layer.name in names and layer.visible:
            layer.visible = False
            hidden.append(layer.name)
    if hidden:
        with _Op():
            _store(target, stack)
            invalidate()
            _push_now("Hide Missing Layers")
        set_warning(f"Hidden (image missing): {', '.join(hidden)}; the rest is merged")


def target_for(img):
    """The composite to edit when ``img`` is shown (its owner when a layer image is shown)."""
    return composite_of(img) or img


# ---------------------------------------------------------------------------
# Bundles (the texture backup, backup/bundle.py)
# ---------------------------------------------------------------------------

def bundle(img):
    """``(composite, [(image, meta), ...])`` -- the composite first, then every layer and
    mask image in stack order, each with its bundle metadata -- when ``img`` is a texture
    with layers or one of its images; else None."""
    target = composite_of(img)
    stack = peek(target)
    if stack is None:
        return None
    base = {'bundle': target.name, 'bundle_uid': stack.uid}
    members = [(target, dict(base, role='composite', stack=stack.to_json()))]
    for layer in stack.layers:
        entries = [(layer.uid, 'layer', 0)] + [(uid, 'frame', k) for k, uid in enumerate(layer.frames, 1)]
        if layer.mask:
            entries.append((layer.mask, 'mask', 0))
        for uid, role, frame in entries:
            member = find_image(uid) if uid else None
            if member is not None:
                meta = dict(base, role=role, uid=uid, layer=layer.name)
                if role == 'frame':
                    meta['frame'] = frame
                members.append((member, meta))
    return target, members


def is_orphan(img):
    """A layer / mask image no stack uses any more (a deleted layer kept for undo)."""
    try:
        owner = img.get(OWNER_KEY)
    except Exception:
        return False
    return bool(owner) and composite_of(img) is None


def release(img):
    """``img`` is no layer / mask image any more (a restore replaces it): no uid, no owner,
    no fake user -- kept for undo, gone after saving and reopening."""
    for key in (UID_KEY, OWNER_KEY):
        try:
            if key in img:
                del img[key]
        except Exception:
            pass
    try:
        img.use_fake_user = False
    except Exception:
        pass
    _index_count[0] = -1


def adopt(img, uid, stack_uid):
    """Make ``img`` a layer / mask image of the stack ``stack_uid`` (restoring a backup)."""
    img[UID_KEY] = uid
    img[OWNER_KEY] = stack_uid
    img.use_fake_user = True
    _index[uid] = img.name


def install_stack(target, stack_json, stack_uid):
    """Give ``target`` the stack ``stack_json`` (restoring a backup) and merge it. Images
    of the stack it replaces that the new one does not use are orphaned (kept for undo)."""
    previous = peek(target)
    new = LayerStack.from_json(stack_json)
    keep = set(new.image_uids()) if new is not None else set()
    if previous is not None:
        for uid in previous.image_uids():
            if uid not in keep:
                _orphan(uid)
    target[UID_KEY] = stack_uid
    _index[stack_uid] = target.name
    _index_count[0] = -1
    if new is not None:
        new.uid = stack_uid
        storage.write(target, new, find_image)
        for layer in new.layers:          # the restored frame images say what they are again
            if layer.animated:
                _mark_frames(layer)
    _peek.pop(pixel_io.image_key(target), None)
    _selection.pop(stack_uid, None)
    _frames.pop(stack_uid, None)
    refresh(target)


# ---------------------------------------------------------------------------
# IDs and references: older files, copies, appends (load, Refresh)
# ---------------------------------------------------------------------------

def _copy_member(target, stack, src, layer_name, is_mask):
    """A new layer / mask image of ``target`` holding ``src``'s pixels."""
    w, h = target.size
    pixels = None
    try:
        if tuple(src.size) == (w, h):
            pixels = pixel_io.read(src)
    except Exception:
        pixels = None
    fill = (1.0, 1.0, 1.0, 1.0) if is_mask else (0.0, 0.0, 0.0, 0.0)
    return _new_image(target, stack, _image_name(target, layer_name, is_mask), pixels=pixels, fill=fill)


def repair():
    """Make the stored stacks and the images' uids agree (see the module docstring).
    Returns notes of what was changed (for the status line)."""
    notes = []
    images = list(bpy.data.images)
    migrated = 0
    for img in images:                                    # older files: JSON -> property group
        g = storage.group(img)
        raw = storage.legacy(img)
        if g is None or not raw or len(g.layers) or is_protected(img):
            continue
        stack = LayerStack.from_json(raw)
        if stack is not None:
            storage.write(img, stack, find_image)
            migrated += 1
    if migrated:
        notes.append(f"{migrated} texture(s) moved to the new layer storage")
    _rebuild_index()
    taken = {}       # uid -> the one image it belongs to
    claimed = set()  # keys of images that are a layer / mask of a texture
    copied = 0
    for target in images:
        stack = storage.read(target) if _raw(target) else None
        if stack is None:
            continue
        refs = storage.images(target)
        if not is_protected(target) and target.get(OWNER_KEY) and find_image(str(target.get(OWNER_KEY))) is None:
            del target[OWNER_KEY]                          # its old texture is gone
        if is_protected(target):                          # linked: nothing can change, claim its ids
            for uid in [stack.uid, *stack.image_uids()]:
                if uid:
                    member = find_image(uid)
                    taken.setdefault(uid, member if member is not None else target)
                    if member is not None and member is not target:
                        claimed.add(pixel_io.image_key(member))
            continue
        changed = False
        if not stack.uid or taken.get(stack.uid, target) is not target:
            stack.uid = ls.new_uid()                       # a copied / appended texture: its own id
            changed = True
        if uid_of(target) != stack.uid:
            target[UID_KEY] = stack.uid
        taken[stack.uid] = target
        resolved = {}
        frame_refs = storage.frame_images(target)
        for i, layer in enumerate(stack.layers):
            pointers = refs[i] if i < len(refs) else (None, None)
            frame_pointers = frame_refs[i] if i < len(frame_refs) else []
            # (kind, frame index, uid, pointer): the layer's image, its mask, its frames
            members = [('layer', 0, layer.uid, pointers[0]), ('mask', 0, layer.mask, pointers[1])]
            members += [('frame', k, uid, frame_pointers[k - 1] if k - 1 < len(frame_pointers) else None)
                        for k, uid in enumerate(layer.frames, 1)]
            for kind, k, uid, pointer in members:
                is_mask = kind == 'mask'
                if is_mask and not uid and pointer is None:
                    continue
                img = pointer if pointer is not None else (find_image(uid) if uid else None)
                if img is None:
                    continue                               # missing: the merge reports it
                if img is target or pixel_io.image_key(img) in claimed:  # shared with another layer / texture
                    name = f"{layer.name}.f{k}" if kind == 'frame' else layer.name
                    img = _copy_member(target, stack, img, name, is_mask)
                    new_uid = uid_of(img)
                    copied += 1
                elif uid and taken.get(uid, img) is img:
                    new_uid = uid
                else:
                    new_uid = ls.new_uid()
                if uid_of(img) != new_uid:
                    img[UID_KEY] = new_uid
                if img.get(OWNER_KEY) != stack.uid:
                    img[OWNER_KEY] = stack.uid
                if not img.use_fake_user:
                    img.use_fake_user = True
                taken[new_uid] = img
                claimed.add(pixel_io.image_key(img))
                resolved[new_uid] = img
                if new_uid != uid:
                    if is_mask:
                        layer.mask = new_uid
                    elif kind == 'frame':
                        layer.frames[k - 1] = new_uid
                    else:
                        layer.uid = new_uid
                    changed = True
                if pointer is not img:
                    changed = True
            if layer.animated:
                _mark_frames_with(layer, lambda u: resolved.get(u) or find_image(u))
        if changed:
            storage.write(target, stack, lambda u: resolved[u] if u in resolved else find_image(u))
    renamed = 0
    for img in images:                                    # other images: one uid, one image
        uid = uid_of(img)
        if not uid:
            continue
        owner = taken.get(uid)
        if owner is None:
            taken[uid] = img
        elif owner is not img and pixel_io.image_key(img) not in claimed and not is_protected(img):
            img[UID_KEY] = ls.new_uid()
            renamed += 1
    if copied:
        notes.append(f"{copied} shared layer image(s) copied")
    if renamed:
        notes.append(f"{renamed} duplicate ID(s) renewed")
    _index.clear()
    _index_count[0] = -1
    _peek.clear()
    invalidate()
    return notes


# ---------------------------------------------------------------------------
# Changes made in Blender's UI (the N-panel shows the property group)
# ---------------------------------------------------------------------------

def _user_changed(target):
    _peek.pop(pixel_io.image_key(target), None)
    storage.touch(target)
    raw = storage.read(target)            # the group as the user left it (its own selection)
    if raw is not None and raw.active_layer is not None:
        _selection[raw.uid] = (raw.active_layer.uid, raw.edit_mask and raw.active_layer.has_mask)


def on_user_edit(target):
    """A layer's opacity / mode / visibility / lock / mask switch, or the active layer,
    was changed in the N-panel: merge again (Blender records the undo step itself)."""
    if storage.writing() or not _raw(target):
        return
    _user_changed(target)
    with _Op():
        remerge(target)
    try:
        follow_focus(target)
    except Exception:
        pass


def on_user_rename(target, ref):
    """A layer was renamed in the N-panel: its images follow."""
    if storage.writing() or not _raw(target):
        return
    name = " ".join(str(ref.name or "").split())[:40]
    names = [(ref.uid, _image_name(target, name)), (ref.mask_uid, _image_name(target, name, True))]
    names += [(f.uid, _frame_name(target, name, k)) for k, f in enumerate(getattr(ref, 'frames', ()), 1)]
    for uid, new_name in names:
        img = find_image(uid) if uid else None
        if img is not None and name:
            try:
                img.name = new_name
                _index[uid] = img.name
            except Exception:
                pass
    _user_changed(target)


def _uid_in_use(uid, img):
    return any(other is not img and uid_of(other) == uid for other in bpy.data.images)


def on_user_reference(target, ref, is_mask):
    """A layer's image (or mask) was swapped for another image in the N-panel. Accepted
    when that image has the texture's size and is no other layer's / texture's: it
    becomes the layer's image (the old one is orphaned, kept for undo). Else the
    reference goes back and the status line says why."""
    if storage.writing() or not _raw(target):
        return
    new = ref.mask if is_mask else ref.image
    old_uid = ref.mask_uid if is_mask else ref.uid
    old = find_image(old_uid) if old_uid else None
    what = "mask" if is_mask else "image"

    def refuse(reason):
        storage.set_reference(ref, is_mask, old)
        set_warning(reason)

    if new == old:
        return
    if new is None:
        refuse(f"Remove the layer's {what} with " + ("Delete Mask" if is_mask else "Delete") + ", not here")
        return
    if new == target or _raw(new):
        refuse(f"'{new.name}' is a texture with layers: it cannot be a layer")
        return
    w, h = target.size
    if tuple(new.size) != (w, h):
        refuse(f"'{new.name}' is {new.size[0]} x {new.size[1]}: a layer must be {w} x {h} like the texture")
        return
    owner = composite_of(new)
    if owner is not None:
        refuse(f"'{new.name}' already belongs to '{owner.name}'")
        return
    stack = storage.read(target)
    uid = uid_of(new)
    if not uid or _uid_in_use(uid, new):
        uid = ls.new_uid()
    with _Op():
        adopt(new, uid, stack.uid)
        if old_uid and old is not None:
            _orphan(old_uid)
        storage.set_reference(ref, is_mask, new, uid)
        _user_changed(target)
        refresh(target)
    set_status(f"'{new.name}' is now the {what} of layer '{ref.name}'")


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
