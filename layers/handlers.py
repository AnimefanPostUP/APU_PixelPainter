"""Blender handlers of the texture layers: undo / redo, load, save; register."""

import zlib

import bpy
from bpy.app.handlers import persistent

from ..model.layer_stack import Layer
from ..utils import pixel_io
from . import storage
from .core import (FILE_STAMP_KEY, find_image, invalidate, is_protected, load, needs_pack, on_upload,
                   pack_image, peek, RECOVERED_NAME, refresh, refresh_all, set_error, set_warning, uid_of,
                   _cache_for, _image_name, _index, _index_count, _known, _later, _matches, _new_image, _Op,
                   _peek, _raw, _selection, _store, _suspect)
from .repair import repair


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
