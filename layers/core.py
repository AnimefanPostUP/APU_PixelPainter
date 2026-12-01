"""Texture layers, the shared base (``layers/service.py`` describes the whole): the status
line, the uid index of the images, the stacks, merging into the composite, undo and
the layer / mask images.
"""

import time

import bpy
import numpy as np

from ..model import layer_stack as ls, message_log
from ..model.layer_stack import OWNER_KEY, UID_KEY
from ..paint import layer_composite as lc
from ..paint import layer_fx as fx_filters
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
    mask while editing it -- a group / an FX layer: always its mask); ``img`` itself
    without layers, and while the active layer has nothing to paint (a group / an FX layer
    without a mask: :func:`block_reason` says so)."""
    stack = peek(img)
    if stack is None:
        return img
    layer = stack.active_layer
    if stack.editing_mask():
        uid = layer.mask
    elif layer.is_pixel:
        uid = stack.shown_uid(layer)          # animated: its frame
    else:
        return img
    return find_image(uid) or img


def _nothing_to_paint(stack):
    layer = stack.active_layer
    if layer is None or layer.is_pixel or stack.editing_mask():
        return None
    what = "a group" if layer.is_group else "an FX layer"
    return f"'{layer.name}' is {what}: paint a pixel layer, or give it a mask to paint"


MODEL_MASK_BLOCK = ("'{name}' has a Model Mask: choose its faces with the Mask window's selection tools "
                    "(or Bake it to a texture mask to paint it)")


def block_reason(img):
    """Why ``img`` may not be painted (a locked / hidden layer, or a composite whose layer
    image is missing), or None."""
    if img is None:
        return None
    if _raw(img):
        stack = peek(img)
        reason = _nothing_to_paint(stack) if stack is not None else None
        return reason or "This texture's layer image is missing (use Refresh / Apply in Layers)"
    found = layer_of(img)
    if found is None:
        return None
    _target, stack, index, is_mask = found
    layer = stack.layers[index]
    if is_mask and layer.has_model_mask:
        return MODEL_MASK_BLOCK.format(name=layer.name)
    lock = stack.locked_by(index)
    if lock is not None:
        other = stack.layers[lock]
        return f"Layer '{layer.name}' is locked" if lock == index else f"Group '{other.name}' is locked"
    if not layer.visible:
        return f"Layer '{layer.name}' is hidden"
    if not stack.shown(index):
        group = next(stack.layers[g] for g in stack.ancestors(index) if not stack.layers[g].visible)
        return f"Group '{group.name}' is hidden"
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


def _parts(stack, cache, box=None, scope=""):
    """The merge tree (``paint/layer_composite.Part``) of the layers in ``scope`` (a group's
    uid; "" the top level), bottom to top, hidden ones left out."""
    sl = (slice(box[0], box[1]), slice(box[2], box[3])) if box else (slice(None), slice(None))
    parts = []
    for layer in stack.layers:
        if layer.parent != scope or not layer.visible or layer.opacity <= 0.0:
            continue
        mask = cache.masks.get(layer.mask) if (layer.mask and layer.mask_enabled) else None
        mask = None if mask is None else mask[sl]
        if layer.is_group:
            inner = _parts(stack, cache, box, layer.uid)
            part = lc.Part('GROUP', inner, layer.blend, layer.opacity, mask, layer.passthrough)
        elif layer.is_fx:
            part = lc.Part('FX', (layer.fx, layer.params), layer.blend, layer.opacity, mask)
        else:
            px = cache.pixels.get(stack.shown_uid(layer))
            if px is None:
                continue
            part = lc.Part('PIXEL', px[sl], layer.blend, layer.opacity, mask)
            own = _parts(stack, cache, box, layer.uid)        # its FX layers: filter only it
            if own:
                part = lc.Part('HOOKED', (part, own), layer.blend, layer.opacity, mask)
        parts.append(part)
    return parts


def _reach(stack):
    """How far (px) the shown FX layers look at neighbours, all together: what a box merge
    takes in around the box."""
    total = 0
    for i, layer in enumerate(stack.layers):
        if layer.is_fx and stack.shown(i) and layer.opacity > 0.0:
            total += fx_filters.reach(layer.fx, layer.params)
    return total


def _merge(stack, cache, box=None):
    """The merged pixels -- of the whole texture, or of ``box`` (y0, y1, x0, x1): merged
    with the FX layers' reach around it, so filters see the same neighbours as a whole merge."""
    w, h = cache.size
    if box is None:
        outer, origin = None, (0, 0)
    else:
        r = _reach(stack)
        outer = (max(0, box[0] - r), min(h, box[1] + r), max(0, box[2] - r), min(w, box[3] + r))
        origin = (outer[0], outer[2])
    shape = (outer[1] - outer[0], outer[3] - outer[2], 4) if outer else (h, w, 4)
    parts = _parts(stack, cache, outer)
    out = lc.composite_parts(parts, shape, origin) if parts else np.zeros(shape, dtype=np.float32)
    if outer is None:
        return out
    return out[box[0] - outer[0]:box[1] - outer[0], box[2] - outer[2]:box[3] - outer[2]]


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
                needed = needed and all(stack.layers[g].visible for g in stack.ancestors(stack.index_of(layer.uid)))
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
        r = _reach(stack)          # filters spread a change: the merged box grows by their reach
        out = (max(0, box[0] - r), min(h, box[1] + r), max(0, box[2] - r), min(w, box[3] + r))
        cache.result[out[0]:out[1], out[2]:out[3]] = _merge(stack, cache, out)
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


_IMAGE_TYPES = {'IMAGE', 'UV_TEST'}   # image files and generated images (not render results)


_known = set()          # keys of the composites checked since the file was loaded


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
