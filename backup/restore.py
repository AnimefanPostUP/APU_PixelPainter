"""Restore textures from a backup save (``backup/store.py``) into the project.

* An image with the saved name and size exists (and *as copy* is off): its pixels
  are replaced -- one Pixel Painter undo step, so Ctrl+Z brings the current pixels
  back.
* Otherwise a new image gets the pixels: the saved name, or
  ``<name> (backup <time>)`` when that name is taken.

A texture with layers (a bundle, ``backup/bundle.py``) is restored as a whole: the
composite, its layer and mask images and the layer stack.

* The composite exists with the same size (and *as copy* is off): its pixels and those
  of its layer images (found by their layer uid, same size) are replaced (undoable);
  missing layer images are created; the stack comes back as it was saved.
* Otherwise: a new composite (named as above) with new layer / mask images under fresh
  uids, so it never shares layers with an existing texture.

The restored image has unsaved changes; save it as usual. Images restore creates are kept
safe like the user's own: a fake user (never dropped as unused when the .blend is saved),
packed into the .blend at once (a generated image's pixels are not saved otherwise), and
their pixels recorded as a history step (a redo after undoing the restore gets them back).
A plain backup of a texture that has layers by now is restored as a copy (writing it into
the texture would be replaced by the next merge of its layers).
"""

import time
import uuid

import bpy
import numpy as np

from . import bundle as bundle_mod
from .service import PIXEL_TYPES, SERVICE


def _copy_name(name, save):
    stamp = time.strftime("%m-%d %H:%M", time.localtime(float(save.get('timestamp', time.time()))))
    return f"{name} (backup {stamp})"


def _new_image(name, entry, arr, history=None, pixel_io=None):
    """A new image holding ``arr``: fake user, packed, its pixels a history step."""
    w, h = int(entry['width']), int(entry['height'])
    img = bpy.data.images.new(name, w, h, alpha=True, float_buffer=bool(entry.get('is_float', False)))
    for attr, value in ((('colorspace_settings', 'name'), entry.get('colorspace')),
                        (('alpha_mode',), entry.get('alpha_mode'))):
        if not value:
            continue
        try:
            target = img
            for part in attr[:-1]:
                target = getattr(target, part)
            setattr(target, attr[-1], value)
        except Exception:
            pass
    if history is not None and pixel_io is not None:
        history.record_new(img, arr, "Restore Backup")
    else:
        img.pixels.foreach_set(arr)
        img.update()
    img.use_fake_user = True
    try:
        img.file_format = 'OPEN_EXR' if img.is_float else 'PNG'
        img.pack()
    except Exception as exc:
        print(f"Pixel Painter: restored image {img.name!r} could not be packed: {exc}")
    return img


def _replace(img, arr, history, pixel_io):
    history.begin(img)
    pixel_io.write(img, arr)
    history.commit(img, "Restore Backup", push=False)
    try:
        img.update()
    except Exception:
        pass


def _pixels(store, save_id, entry):
    if entry.get('dtype', 'float32') != 'float32' or int(entry.get('channels', 4)) != 4:
        raise ValueError("unknown pixel format")
    arr = np.frombuffer(store.read_pixels(save_id, entry), dtype=np.float32).copy()
    w, h = int(entry['width']), int(entry['height'])
    if arr.size != w * h * 4:
        raise ValueError(f"{arr.size} values for {w} x {h}")
    return arr


def _new_uid():
    return uuid.uuid4().hex[:12]


def restore_bundle(store, save, row, as_copy, history, pixel_io):
    """Restore a texture with its layers (a :func:`bundle_mod.group` row); returns the
    composite."""
    from ..layers import service as layers
    save_id = save['id']
    comp_entry = row['composite']
    size = (int(comp_entry['width']), int(comp_entry['height']))
    arrays = {id(e): _pixels(store, save_id, e) for e in [comp_entry, *row['members']]}
    name = row['name']
    existing = bpy.data.images.get(name)
    in_place = (not as_copy and existing is not None and existing.type in PIXEL_TYPES
                and tuple(existing.size) == size)
    stack_json = comp_entry.get('stack') or ""
    if not stack_json:
        raise ValueError("the backup holds no layer list for it")
    if in_place:
        composite, stack_uid, uid_map = existing, row['uid'], {}
        _replace(composite, arrays[id(comp_entry)], history, pixel_io)
    else:
        composite = _new_image(name if existing is None else _copy_name(name, save), comp_entry,
                               arrays[id(comp_entry)], history, pixel_io)
        stack_uid = _new_uid()
        uid_map = {e['uid']: _new_uid() for e in row['members'] if e.get('uid')}
        stack_json = bundle_mod.remap_stack(stack_json, uid_map, stack_uid)
    for entry in row['members']:
        old_uid = entry.get('uid')
        uid = uid_map.get(old_uid, old_uid)
        arr = arrays[id(entry)]
        img = layers.find_image(uid) if in_place else None
        if img is not None and tuple(img.size) != (int(entry['width']), int(entry['height'])):
            layers.release(img)        # another size now: never two images with one uid
            img = None
        if img is not None:
            _replace(img, arr, history, pixel_io)
        else:
            suffix = ".mask" if entry.get('role') == bundle_mod.ROLE_MASK else ""
            img = _new_image(f"{composite.name}.{entry.get('layer', 'Layer')}{suffix}", entry, arr,
                             history, pixel_io)
        layers.adopt(img, uid, stack_uid)
    layers.install_stack(composite, stack_json, stack_uid)
    return composite


def restore(save_id, image_name="", as_copy=False):
    """Restore one image (``image_name``; a texture with layers: by its name, with its
    layers) or every image of the save. Returns ``(restored images, error messages)`` --
    a texture with layers counts once."""
    from ..core import history
    from ..utils import pixel_io
    store = SERVICE.store()
    save = store.find(save_id)
    if save is None:
        return [], [f"Backup {save_id} not found"]
    restored, errors = [], []
    for row in bundle_mod.group(save.get('images', [])):
        name = row['name']
        if image_name and name != image_name:
            continue
        if row['kind'] == 'bundle':
            try:
                restored.append(restore_bundle(store, save, row, as_copy, history, pixel_io))
            except Exception as exc:
                errors.append(f"{name} (layers): {exc}")
            continue
        entry = row['entry']
        try:
            arr = _pixels(store, save_id, entry)
            w, h = int(entry['width']), int(entry['height'])
            img = bpy.data.images.get(name)
            from ..layers import service as layers
            layered = img is not None and layers.has_layers(img)    # the next merge would replace it
            if (not as_copy and not layered and img is not None and img.type in PIXEL_TYPES
                    and tuple(img.size) == (w, h)):
                _replace(img, arr, history, pixel_io)
            else:
                img = _new_image(name if img is None else _copy_name(name, save), entry, arr, history, pixel_io)
            restored.append(img)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    pixel_io.invalidate()
    return restored, errors
