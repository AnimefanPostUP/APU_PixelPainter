"""Texture layer operations on a composite (``target``; ``index`` = position in the
stack, 0 = bottom): layers, groups, FX layers, masks, merging.
"""

import bpy
import numpy as np

from ..model import layer_fx, layer_stack as ls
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
    """Delete the layer -- a group with every layer in it."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    if not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    with _Op():
        removed = stack.remove_block(index)
        if removed is None:
            set_warning("The last layer cannot be deleted (Apply removes the layers)")
            return
        for gone in removed:
            for uid in (*gone.frame_uids(), gone.mask):
                if uid:
                    _orphan(uid)
        _commit(target, stack, "Delete Group" if layer.is_group else "Delete Layer")
    inner = len(removed) - 1
    set_status(f"Deleted '{layer.name}'" + (f" with its {inner} layer(s)" if inner else ""))


def move_layer(target, src, dst):
    stack = load(target)
    if stack is None or not stack.move(src, dst):
        return
    with _Op():
        _commit(target, stack, "Move Layer", pixels_changed=False)


def step_layer(target, index, direction):
    """Move Up / Down: past the neighbour, into an open group next to it, out of the group
    at its end (a group moves with its layers)."""
    stack = load(target)
    if stack is None or not stack.step(index, direction):
        return
    with _Op():
        _commit(target, stack, "Move Layer", pixels_changed=False)


def drop_layer(target, src, gap, into=None):
    """The Layers window's drag & drop: the layer (a group: with its layers) into ``gap`` --
    0 = below the lowest layer -- or as the top layer ``into`` a group."""
    stack = load(target)
    if stack is None or not stack.move_to(src, gap, into):
        return
    with _Op():
        _commit(target, stack, "Move Layer", pixels_changed=False)


def drop_layers(target, indices, gap, into=None):
    """Drag & drop of several selected layers: they land together (their order kept) in
    ``gap`` or as the top layers ``into`` a group."""
    stack = load(target)
    if stack is None or not stack.move_many(indices, gap, into):
        return
    with _Op():
        _commit(target, stack, "Move Layers", pixels_changed=False)


# ---- groups ---------------------------------------------------------------------------------

def _group_name(stack):
    n = sum(1 for layer in stack.layers if layer.is_group) + 1
    return stack.unique_name(f"Group {n}")


def add_group(target):
    """A new empty group above the active layer (in its group)."""
    stack = load(target)
    if stack is None:
        stack = enable(target)
        stack = load(target) if stack is not None else None
    if stack is None or not _editable(target):
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    name = _group_name(stack)
    with _Op():
        stack.insert(Layer(uid=ls.new_uid(), name=name, kind='GROUP', passthrough=True))
        _commit(target, stack, "Add Group", pixels_changed=False)
    set_status(f"Added the group '{name}': drag layers into it")


def group_layer(target, index=None):
    """Put the layer (a group: with its layers) into a new group in its place."""
    stack = load(target)
    if stack is None:
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    name = _group_name(stack)
    with _Op():
        if not stack.group(index, Layer(uid=ls.new_uid(), name=name, kind='GROUP', passthrough=True)):
            set_warning(f"Groups nest at most {ls.MAX_DEPTH} deep")
            return
        _commit(target, stack, "Group Layer", pixels_changed=False)
    set_status(f"'{layer.name}' is in the new group '{name}'")


def group_layers(target, indices):
    """Put several layers (groups with their layers) into one new group, their order kept;
    it takes the place of the topmost one."""
    stack = load(target)
    if stack is None:
        return
    roots = stack.roots(indices)
    if len(roots) <= 1:
        group_layer(target, roots[0] if roots else None)
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    name = _group_name(stack)
    with _Op():
        if not stack.group_many(roots, Layer(uid=ls.new_uid(), name=name, kind='GROUP', passthrough=True)):
            set_warning(f"Groups nest at most {ls.MAX_DEPTH} deep")
            return
        _commit(target, stack, "Group Layers", pixels_changed=False)
    set_status(f"{len(roots)} layers are in the new group '{name}'")


def ungroup(target, index=None):
    """Remove the group; its layers stay where they are (its mask, mode and opacity go)."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not layer.is_group:
        set_warning(f"'{layer.name}' is not a group")
        return
    with _Op():
        stack.ungroup(index)
        if layer.mask:
            _orphan(layer.mask)
        _commit(target, stack, "Ungroup")
    set_status(f"Ungrouped '{layer.name}'")


def toggle_expanded(target, index=None):
    """Show / hide a group's layers in the lists (no undo step, nothing merged)."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not (layer.is_group or stack.has_members(index)):
        return
    layer.expanded = not layer.expanded
    if not layer.expanded and stack.is_inside(stack.active, index):
        stack.active = index                   # the active layer folded away: the group
        stack.edit_mask = False
    _store(target, stack)


def group_pixels(target, stack, index):
    """``(h, w, 4)``: the layers of the group ``index`` merged on their own (its mode,
    opacity and mask not applied); None when an image is missing (the status says so)."""
    from .core import _cache_for, _parts
    invalidate()
    cache, _built = _cache_for(target, peek(target))
    if cache.missing:
        set_error("A layer image is missing: Refresh first")
        return None
    w, h = target.size
    parts = _parts(stack, cache, None, stack.layers[index].uid)
    return lc.composite_parts(parts, (h, w, 4)) if parts else np.zeros((h, w, 4), dtype=np.float32)


def merge_group(target, index=None):
    """The group becomes one pixel layer: its layers merged on their own, its mode, opacity
    and mask kept."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    group = stack.layers[index]
    if not group.is_group:
        set_warning(f"'{group.name}' is not a group")
        return
    if stack.locked_by(index) is not None:
        set_warning(f"'{group.name}' is locked")
        return
    if any(stack.layers[i].animated for i in stack.block(index)):
        set_warning("A group with animated layers is not merged (it would lose frames)")
        return
    pixels = group_pixels(target, stack, index)
    if pixels is None:
        return
    with _Op():
        img = _new_image(target, stack, _image_name(target, group.name), pixels=pixels)
        start = stack.block_start(index)
        merged = Layer(uid=uid_of(img), name=group.name, opacity=group.opacity, blend=group.blend,
                       visible=group.visible, mask=group.mask, mask_enabled=group.mask_enabled,
                       parent=group.parent, mask_model=dict(group.mask_model))
        removed = stack.layers[start:index + 1]
        stack.layers[start:index + 1] = [merged]
        for gone in removed:
            for uid in (*gone.frame_uids(), gone.mask if gone is not group else ""):
                if uid:
                    _orphan(uid)
        stack.normalize()
        stack.active = stack.index_of(merged.uid)
        stack.edit_mask = False
        _commit(target, stack, "Merge Group")
    note = " (Pass Through: merged on its own)" if group.passthrough else ""
    set_status(f"Merged the group '{group.name}' into one layer{note}")


# ---- FX layers ------------------------------------------------------------------------------

def _own_fx_applied(target, stack, index, pixels):
    """``pixels`` (the layer ``index``'s) with its own (child) FX layers applied, as the merge
    shows them; None when an image is missing."""
    from .core import _cache_for, _parts
    invalidate()
    cache, _built = _cache_for(target, peek(target))
    if cache.missing:
        set_error("A layer image is missing: Refresh first")
        return None
    out = pixels
    for part in _parts(stack, cache, None, stack.layers[index].uid):
        fx_id, params = part.data
        out = lc.apply_fx(out, fx_id, params, part.blend, part.opacity, part.mask)
    return out


def _bake_fx_into_owner(target, stack, index, owner_index):
    """Merge Down of an FX layer on a layer (its lowest one): the filter baked into that
    layer's own pixels (every frame shown keeps its mode, opacity and mask)."""
    fx_layer, owner = stack.layers[index], stack.layers[owner_index]
    if owner.animated:
        set_warning("Animated layers are not baked (it would change only one frame)")
        return
    if not fx_layer.visible:
        set_warning("Show the FX layer to merge it")
        return
    w, h = target.size
    img = find_image(owner.uid)
    if img is None:
        set_error("A layer image is missing")
        return
    mask = None
    if fx_layer.mask and fx_layer.mask_enabled:
        mask_img = find_image(fx_layer.mask)
        if mask_img is not None:
            mask = lc.mask_values(pixel_io.read(mask_img).reshape(h, w, 4))
    with _Op():
        px = pixel_io.read(img).reshape(h, w, 4)
        baked = lc.apply_fx(px, fx_layer.fx, fx_layer.params, fx_layer.blend, fx_layer.opacity, mask)
        _write_history(img, baked, "Merge FX into Layer")
        _drop(stack, index)
        stack.active = stack.index_of(owner.uid)
        stack.edit_mask = False
        _commit(target, stack, "Merge FX into Layer")
    set_status(f"Baked '{fx_layer.name}' into '{owner.name}'")

def add_fx(target, fx_id, gap=None, into=None):
    """A new FX layer above the active layer (in its group) -- or, dropped from the FX window,
    into ``gap`` (0 = below the lowest layer) / onto the layer ``into`` (a group: its top
    member; a pixel layer: an FX of that layer only)."""
    if layer_fx.get(fx_id) is None:
        set_warning(f"Unknown filter '{fx_id}'")
        return
    stack = load(target)
    if stack is None:
        stack = enable(target)
        stack = load(target) if stack is not None else None
    if stack is None or not _editable(target):
        return
    if not stack.can_add():
        set_warning(f"At most {ls.MAX_LAYERS} layers")
        return
    name = stack.unique_name(layer_fx.label(fx_id))
    layer = Layer(uid=ls.new_uid(), name=name, kind='FX', fx=fx_id, params=layer_fx.storable(layer_fx.defaults(fx_id)))
    with _Op():
        if gap is None and into is None:
            stack.insert(layer)
        else:                            # on top first (nothing below moves), then to the drop place
            stack.insert(layer, len(stack.layers))
            stack.move_to(stack.index_of(layer.uid), len(stack.layers) - 1 if gap is None else gap, into)
            stack.active = stack.index_of(layer.uid)
        _commit(target, stack, "Add FX Layer", pixels_changed=False)
    set_status(f"Added the FX layer '{name}': it changes the layers below it")


def attach_fx(target, index=None):
    """*Apply Only to Layer Below*: the FX layer becomes a child of the pixel layer right
    below it (it filters only that layer) -- or, already on a layer, *Apply to All Below*:
    out of it, right above it."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not layer.is_fx:
        set_warning(f"'{layer.name}' is no FX layer")
        return
    was_on = stack.owner(index)
    owner_name = stack.layers[was_on].name if was_on is not None else None
    if not stack.attach(index):
        set_warning(f"'{layer.name}': no pixel layer right below it to apply it to")
        return
    with _Op():
        _commit(target, stack, "Apply FX to All Below" if owner_name else "Apply FX to Layer", pixels_changed=False)
    if owner_name:
        set_status(f"'{layer.name}' applies to all layers below it again")
    else:
        owner = stack.owner(stack.index_of(layer.uid))
        set_status(f"'{layer.name}' applies only to '{stack.layers[owner].name}'")


def reset_fx(target, index=None):
    """The FX layer's settings back to the filter's defaults (one undo step)."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not layer.is_fx:
        return
    if stack.locked_by(index) is not None:
        set_warning(f"'{layer.name}' is in a locked group")
        return
    defaults = layer_fx.storable(layer_fx.defaults(layer.fx))
    if layer_fx.storable(layer.fx_params()) == defaults:
        return
    layer.params = defaults
    with _Op():
        _commit(target, stack, "Reset FX", pixels_changed=False)
    set_status(f"'{layer.name}': the filter's defaults")


def set_fx_param(target, index, key, value, push=True, later=False):
    """Change a setting of the FX layer ``index`` and merge again. ``push=False``: no undo
    step yet (a dragged slider: :func:`flush_pending_undo` once it is let go)."""
    stack = load(target)
    if stack is None or not 0 <= index < len(stack):
        return
    layer = stack.layers[index]
    fx = layer_fx.get(layer.fx) if layer.is_fx else None
    param = fx.param(key) if fx is not None else None
    if param is None:
        return
    if stack.locked_by(index) is not None:
        set_warning(f"Layer '{layer.name}' is locked")
        return
    value = layer_fx.clean_value(param, value)
    current = layer.fx_params()
    if current.get(key) == value:
        return
    current[key] = value
    layer.params = layer_fx.storable(current)
    message = f"FX {param.label}"
    with _Op():
        if push:
            _commit(target, stack, message, later=later, pixels_changed=False)
        else:
            _store(target, stack)
            remerge(target)
            _later['message'] = message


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
    if name == 'locked' and layer.is_fx:
        return                       # FX layers have no lock (their row button opens the settings)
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
        layer.mask_model = {}
        if index == stack.active:
            stack.edit_mask = False
        _commit(target, stack, "Delete Layer Mask")


def add_model_mask(target, index=None, model=None, pixels=None):
    """A *model mask* on the layer: the mask image holds ``pixels`` (flat RGBA, white on
    the chosen faces -- ``tools/mask/target.py`` draws them), ``model`` its faces / grow /
    invert (:func:`model.layer_stack.model_mask`). Edit Mask turns on: the Mask window's
    selection tools then edit it. Returns True when it was added."""
    stack = load(target)
    if stack is None:
        return False
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if layer.has_mask:
        set_warning(f"'{layer.name}' already has a mask")
        return False
    with _Op():
        img = _new_image(target, stack, _image_name(target, layer.name, True), pixels=pixels,
                         fill=(1.0, 1.0, 1.0, 1.0))
        layer.mask = uid_of(img)
        layer.mask_enabled = True
        layer.mask_model = ls.model_mask(model or {}) or ls.model_mask({'faces': {}})
        stack.select(index)
        stack.edit_mask = True
        _commit(target, stack, "Add Model Mask")
    set_status("Model mask added: choose its faces with the Mask window's selection tools")
    return True


def set_model_mask(target, index, model, message="Edit Model Mask", pixels=None, later=False):
    """Store the model mask's new settings (``pixels``: its new image content, recorded as
    a history step; None: already written by the caller)."""
    stack = load(target)
    if stack is None:
        return False
    layer = stack.layers[index] if 0 <= index < len(stack.layers) else None
    if layer is None or not layer.has_mask:
        return False
    with _Op():
        if pixels is not None:
            img = find_image(layer.mask)
            if img is not None:
                _write_history(img, pixels, message)
        layer.mask_model = ls.model_mask(model) or ls.model_mask({'faces': {}})
        _commit(target, stack, message, later=later)
    return True


def bake_model_mask(target, index=None):
    """The model mask becomes a texture mask: its image stays, its faces are forgotten --
    it is painted by hand from now on."""
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    if not layer.has_model_mask:
        set_warning(f"'{layer.name}' has no model mask")
        return
    with _Op():
        layer.mask_model = {}
        _commit(target, stack, "Bake Model Mask", pixels_changed=False)
    set_status("Baked to a texture mask: paint it (black hides, white shows)")


def set_edit_mask(target, on):
    stack = load(target)
    if stack is None:
        return
    stack.edit_mask = bool(on) and stack.active_layer.has_mask
    _store(target, stack)
    if stack.edit_mask and stack.active_layer.has_model_mask:
        set_status("Editing the model mask: choose faces with the Mask window's selection tools")
    else:
        set_status("Painting the mask (black hides, white shows)" if stack.edit_mask else "Painting the layer")


def invert_mask(target, index=None):
    stack = load(target)
    if stack is None:
        return
    index = stack.active if index is None else index
    layer = stack.layers[index]
    img = find_image(layer.mask)
    if img is None:
        return
    with _Op():
        if layer.has_model_mask:      # stays a model mask: drawn inverted from now on
            layer.mask_model = dict(layer.mask_model, invert=not layer.mask_model.get('invert', False))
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
    if not layer.is_pixel:
        set_warning("Only a pixel layer bakes its mask (a group / FX layer keeps it)")
        return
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
        layer.mask_model = {}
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
        set_warning("Nothing below in the same group to merge into")
        return
    upper, lower = stack.layers[index], stack.layers[lower_index]
    if upper.is_group:
        set_warning("Merge the group into one layer first (Merge Group)")
        return
    if upper.is_fx and stack.owner(index) == lower_index:
        _bake_fx_into_owner(target, stack, index, lower_index)
        return
    if lower.is_pixel and stack.has_members(lower_index):
        set_warning(f"'{lower.name}' has FX layers of its own: merge them into it first (or move them out)")
        return
    if not lower.is_pixel:
        set_warning(f"'{lower.name}' is {'a group' if lower.is_group else 'an FX layer'}: nothing to merge into")
        return
    if stack.locked_by(lower_index) is not None:
        set_warning(f"Layer '{lower.name}' is locked")
        return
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
    upper_px = _layer_pixels(upper, w, h, baked=False) if upper.is_pixel else np.zeros((h, w, 4), np.float32)
    base = _layer_pixels(lower, w, h)
    if lower_img is None or upper_px is None or base is None:
        set_error("A layer image is missing")
        return
    upper_mask = None
    if upper.mask and upper.mask_enabled:
        mask_img = find_image(upper.mask)
        if mask_img is not None:
            upper_mask = lc.mask_values(pixel_io.read(mask_img).reshape(h, w, 4))
    if upper.is_pixel and stack.has_members(index):      # its own FX layers: applied first
        upper_px = _own_fx_applied(target, stack, index, upper_px)
        if upper_px is None:
            return
    with _Op():
        for k in reversed(list(stack.members(index)) if upper.is_pixel else []):
            for uid in (stack.layers[k].mask,):
                if uid:
                    _orphan(uid)
            stack.layers.pop(k)
        index = stack.index_of(upper.uid)
        if upper.is_fx:     # the filter baked into the layer below
            merged = lc.apply_fx(base, upper.fx, upper.params, upper.blend, upper.opacity, upper_mask)
        else:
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
    """Merge the visible layers -- groups with everything in them, FX layers -- into one
    pixel layer in the place of the lowest visible one (that layer itself when it is a
    pixel layer). Flatten: also drop the hidden ones, leaving one layer."""
    stack = load(target)
    if stack is None:
        return
    visible = [i for i, layer in enumerate(stack.layers) if layer.visible and not layer.parent]
    if not visible:
        set_warning("No visible layer")
        return
    first = stack.layers[visible[0]]
    keep = first if first.is_pixel else None
    keep_img = None
    if keep is not None:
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
        if keep is None:  # the lowest visible is a group / FX layer: a new layer in its place
            name = stack.unique_name("Merged")
            keep_img = _new_image(target, stack, _image_name(target, name), pixels=merged)
            keep = Layer(uid=uid_of(keep_img), name=name)
            stack.layers.insert(stack.block_start(visible[0]), keep)
        else:
            _write_history(keep_img, merged, "Merge Layers")
            if keep.mask:
                _orphan(keep.mask)
            keep.mask, keep.opacity, keep.blend = "", 1.0, 'MIX'
            for uid in keep.frames:           # the merged frame is all that is left of an animation
                _orphan(uid)
            keep.frames, keep.tiles = [], 0
        for i in reversed(range(len(stack.layers))):
            if i >= len(stack.layers):
                continue
            layer = stack.layers[i]
            if layer is keep or layer.parent:
                continue
            if layer.visible or discard_hidden:
                start = stack.block_start(i)
                for gone in stack.layers[start:i + 1]:
                    for uid in (*gone.frame_uids(), gone.mask):
                        if uid:
                            _orphan(uid)
                del stack.layers[start:i + 1]
        stack.normalize()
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
