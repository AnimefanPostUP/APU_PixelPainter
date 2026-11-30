"""Changes made in Blender's UI (the N-panel shows the property group itself)."""

import bpy

from ..model import layer_stack as ls
from ..utils import pixel_io
from . import storage
from .core import (composite_of, find_image, refresh, remerge, set_status, set_warning, uid_of, _frame_name,
                   _image_name, _index, _Op, _orphan, _peek, _raw, _selection)
from .focus import follow_focus
from .bundles import adopt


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
