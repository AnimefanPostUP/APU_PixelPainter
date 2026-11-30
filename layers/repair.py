"""IDs and references: older files, copies, appends (on load and on Refresh)."""

import bpy

from ..model import layer_stack as ls
from ..model.layer_stack import LayerStack, OWNER_KEY, UID_KEY
from ..utils import pixel_io
from . import storage
from .core import (find_image, invalidate, is_protected, uid_of, _image_name, _index, _index_count,
                   _new_image, _peek, _raw, _rebuild_index)
from .frames import _mark_frames_with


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


class _Claims:
    """Which image every uid belongs to, and the images that are a layer / mask of a texture."""

    def __init__(self):
        self.taken = {}       # uid -> the one image it belongs to
        self.claimed = set()  # keys of images that are a layer / mask of a texture
        self.copied = 0       # shared layer images copied

    def claim(self, uid, img):
        self.taken[uid] = img
        self.claimed.add(pixel_io.image_key(img))

    def is_claimed(self, img):
        return pixel_io.image_key(img) in self.claimed


def repair():
    """Make the stored stacks and the images' uids agree (see ``layers/service.py``).
    Returns notes of what was changed (for the status line)."""
    notes = []
    images = list(bpy.data.images)
    migrated = _migrate_legacy(images)
    if migrated:
        notes.append(f"{migrated} texture(s) moved to the new layer storage")
    _rebuild_index()
    claims = _Claims()
    for target in images:
        stack = storage.read(target) if _raw(target) else None
        if stack is None:
            continue
        if is_protected(target):              # linked: nothing can change, claim its ids
            _claim_linked(target, stack, claims)
        else:
            _repair_stack(target, stack, claims)
    renamed = _renew_duplicate_uids(images, claims)
    if claims.copied:
        notes.append(f"{claims.copied} shared layer image(s) copied")
    if renamed:
        notes.append(f"{renamed} duplicate ID(s) renewed")
    _index.clear()
    _index_count[0] = -1
    _peek.clear()
    invalidate()
    return notes


def _migrate_legacy(images):
    """Older files: stacks stored as JSON move into the property group. Returns their count."""
    migrated = 0
    for img in images:
        g = storage.group(img)
        raw = storage.legacy(img)
        if g is None or not raw or len(g.layers) or is_protected(img):
            continue
        stack = LayerStack.from_json(raw)
        if stack is not None:
            storage.write(img, stack, find_image)
            migrated += 1
    return migrated


def _claim_linked(target, stack, claims):
    """A linked texture keeps its ids: they (and its member images) are taken."""
    for uid in [stack.uid, *stack.image_uids()]:
        if uid:
            member = find_image(uid)
            claims.taken.setdefault(uid, member if member is not None else target)
            if member is not None and member is not target:
                claims.claimed.add(pixel_io.image_key(member))


def _repair_stack(target, stack, claims):
    """Give a local texture's stack its own uid and every layer / mask / frame image its own
    image and uid (a copy where one is shared); store the stack when anything changed."""
    if target.get(OWNER_KEY) and find_image(str(target.get(OWNER_KEY))) is None:
        del target[OWNER_KEY]                          # its old texture is gone
    changed = False
    if not stack.uid or claims.taken.get(stack.uid, target) is not target:
        stack.uid = ls.new_uid()                       # a copied / appended texture: its own id
        changed = True
    if uid_of(target) != stack.uid:
        target[UID_KEY] = stack.uid
    claims.taken[stack.uid] = target
    resolved = {}      # new uid -> image
    refs = storage.images(target)
    frame_refs = storage.frame_images(target)
    for i, layer in enumerate(stack.layers):
        pointers = refs[i] if i < len(refs) else (None, None)
        frame_pointers = frame_refs[i] if i < len(frame_refs) else []
        # (kind, frame index, uid, pointer): the layer's image, its mask, its frames
        members = [('layer', 0, layer.uid, pointers[0]), ('mask', 0, layer.mask, pointers[1])]
        members += [('frame', k, uid, frame_pointers[k - 1] if k - 1 < len(frame_pointers) else None)
                    for k, uid in enumerate(layer.frames, 1)]
        for kind, k, uid, pointer in members:
            if _repair_member(target, stack, layer, kind, k, uid, pointer, claims, resolved):
                changed = True
        if layer.animated:
            _mark_frames_with(layer, lambda u: resolved.get(u) or find_image(u))
    if changed:
        storage.write(target, stack, lambda u: resolved[u] if u in resolved else find_image(u))


def _repair_member(target, stack, layer, kind, k, uid, pointer, claims, resolved):
    """One image of ``layer`` (``kind``: 'layer' / 'mask' / 'frame' ``k``): its own image and
    uid, owned by the stack. True when the stack changed."""
    is_mask = kind == 'mask'
    if is_mask and not uid and pointer is None:
        return False
    img = pointer if pointer is not None else (find_image(uid) if uid else None)
    if img is None:
        return False                                   # missing: the merge reports it
    if img is target or claims.is_claimed(img):        # shared with another layer / texture
        name = f"{layer.name}.f{k}" if kind == 'frame' else layer.name
        img = _copy_member(target, stack, img, name, is_mask)
        new_uid = uid_of(img)
        claims.copied += 1
    elif uid and claims.taken.get(uid, img) is img:
        new_uid = uid
    else:
        new_uid = ls.new_uid()
    if uid_of(img) != new_uid:
        img[UID_KEY] = new_uid
    if img.get(OWNER_KEY) != stack.uid:
        img[OWNER_KEY] = stack.uid
    if not img.use_fake_user:
        img.use_fake_user = True
    claims.claim(new_uid, img)
    resolved[new_uid] = img
    changed = pointer is not img
    if new_uid != uid:
        if is_mask:
            layer.mask = new_uid
        elif kind == 'frame':
            layer.frames[k - 1] = new_uid
        else:
            layer.uid = new_uid
        changed = True
    return changed


def _renew_duplicate_uids(images, claims):
    """Other images: one uid, one image -- a second image with a taken uid gets a new one.
    Returns how many."""
    renamed = 0
    for img in images:
        uid = uid_of(img)
        if not uid:
            continue
        owner = claims.taken.get(uid)
        if owner is None:
            claims.taken[uid] = img
        elif owner is not img and not claims.is_claimed(img) and not is_protected(img):
            img[UID_KEY] = ls.new_uid()
            renamed += 1
    return renamed
