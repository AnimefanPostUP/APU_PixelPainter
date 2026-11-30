"""Bundles of a texture with layers for the texture backup (``backup/bundle.py``)."""

from ..model.layer_stack import LayerStack, OWNER_KEY, UID_KEY
from ..utils import pixel_io
from . import storage
from .core import (composite_of, find_image, peek, refresh, _frames, _index, _index_count, _orphan, _peek,
                   _selection)
from .frames import _mark_frames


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
