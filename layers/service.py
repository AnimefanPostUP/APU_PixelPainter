"""Texture layers, Blender side.

A texture with layers (the *composite*) stores its :class:`~model.layer_stack.LayerStack`
in the property group ``Image.pixel_painter_stack`` (``layers/storage.py``,
``layers/properties.py``): every layer with real references to its image and mask, and
their uids. Every layer -- and every layer mask -- is an image of its own (same size and
color space, a fake user, packed into the .blend on save), carrying its uid as an ID
property. The composite's pixels are always the merged result, so materials, the Image
Editor and saving keep using the texture as before: the finished texture.

This module runs the layer actions by name (:func:`run`, :data:`ACTIONS`) and is the entry
point of the layer system: the rest of the add-on uses it (``from ..layers import service as
layers``), it re-exports the API of the modules that do the work (each only imports those
above it):

* ``core``: the status line, the uid index of the images, the stacks, merging into the
  composite, undo, the layer / mask images;
* ``operations``: layers, masks, merging; ``focus``: a layer's own image in the Image Editor;
* ``frames``: animated layers; ``repair``: IDs and references; ``bundles``: the texture backup;
* ``user_edits``: changes made in the N-panel; ``handlers``: undo / redo, load, save, register.

* **IDs**: :func:`repair` (on load, on *Refresh*, after enabling the add-on) moves stacks
  of older files (JSON) into the property group and makes uids and references agree:
  every texture / layer / mask uid belongs to exactly one image (an appended or copied
  texture gets its own uids, a layer image two textures share is copied), a reference
  that lost its image finds it by uid again. :func:`ensure_image_uid` gives any texture
  a uid (the backup does, so a restore finds it after a rename).
* **Editing in Blender**: the N-panel shows the property group itself; a change made
  there calls :func:`on_user_edit` / :func:`on_user_rename` / :func:`on_user_reference`
  (a layer's image swapped for another one of the same size), which check it and merge.

* **Groups and FX layers** (``model/layer_stack.py``, ``model/layer_fx.py``): a group holds
  layers (merged on their own, or *Pass Through* right onto the layers below), an FX layer
  filters what lies below it in its group. Neither has an image; both may have a mask (a
  group mask hides the whole group, an FX mask limits the filter). They merge as a tree
  (``paint/layer_composite.composite_parts``); a box merge (a stroke) takes in the FX
  layers' reach around the box, so filters that look at neighbours stay exact.
* **Painting**: :func:`paint_target` turns the shown texture into the image the tools
  paint (the active layer, or its mask while *Edit Mask* is on -- a group / FX layer: only
  its mask); ``get_paint_image``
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

from ..model import layer_fx, layer_stack as ls
from .core import (composite_of, invalidate, load, missing_layers, peek, refresh, set_status, set_warning,
                   _Op, _push_now, _store, _suspect)
from .operations import (add_fx, attach_fx, add_group, add_layer, add_mask, add_model_mask, apply_layers, apply_mask,
                         bake_model_mask, delete_layer, set_model_mask,
                         delete_mask, drop_layer, drop_layers, enable, group_layer, group_layers, invert_mask, make_local_copy, merge_down,
                         merge_group, merge_visible, move_layer, reset_fx, select_layer, set_edit_mask, set_fx_param,
                         step_layer, toggle_expanded, toggle_property, ungroup)
from .focus import focus_layer, follow_focus
from .frames import copy_frame, duplicate_layer, export_layer, set_animation, set_frame
from .repair import repair

# Re-exported for the tests and older callers.
from ..model.layer_stack import ANIM_KEY, FRAME_KEY, FRAME_OF_KEY, OWNER_KEY, UID_KEY

# The layer system's API, used through this module by the rest of the add-on
# (``from ..layers import service as layers``) and the tests.
from .core import (block_reason, check_paintable, ensure_image_uid, FILE_STAMP_KEY, find_image,
                   flush_pending_undo, has_layers, is_protected, layer_of, on_upload, paint_target,
                   set_error, set_image_uid, STATUS, uid_of, _frames, _index, _index_count, _peek, _selection)
from .operations import add_layer_from_image, image_choices, preview_property, rename_layer, set_property
from .frames import frame_info, set_fps
from .bundles import adopt, bundle, install_stack, is_orphan, release
from .user_edits import on_user_edit, on_user_reference, on_user_rename
from .handlers import (bundle_unsaved, pack_layers, register, unregister, _image_count, _on_depsgraph_update,
                       _on_load_post, _on_save_pre, _on_undo_redo_post, _on_undo_redo_pre,
                       _remember_composites)


# ---------------------------------------------------------------------------
# Actions by name (the operator, the N-panel and the pen window)
# ---------------------------------------------------------------------------

ACTIONS = (   # (id, label, description)
    ('ENABLE', "Enable Layers", "Give the texture layers: its pixels become the Background layer"),
    ('LOCAL_COPY', "Local Copy with Layers",
     "The texture is protected (linked): use a local copy of it instead and give that layers"),
    ('ADD', "New Layer", "Add an empty layer above the active one"),
    ('ADD_GROUP', "New Group", "Add an empty group above the active layer"),
    ('GROUP', "Group Layer", "Put the active layer into a new group"),
    ('UNGROUP', "Ungroup", "Remove the group; its layers stay"),
    ('MERGE_GROUP', "Merge Group", "Merge the group's layers into one pixel layer"),
    ('PASSTHROUGH', "Pass Through", "The group's layers merge right onto the layers below (its FX reach them)"),
    ('EXPAND', "Expand", "Show / hide the group's layers in the list"),
    ('HOOK', "Apply Only to Layer Below",
     "The FX layer becomes a child of the layer right below it and filters only that layer (again: all below)"),
    ('RESET_FX', "Reset FX", "The FX layer's settings back to the filter's defaults"),
    *((f'FX_{fx.id}', f"FX: {fx.label}", f"Add an FX layer: {fx.description}") for fx in layer_fx.CATALOG),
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
    ('ADD_MODEL_MASK', "Add Model Mask",
     "Add a mask made of mesh faces: the chosen faces show the layer. It starts with the paint mask's "
     "choice (or every face) and is edited with the Mask window's selection tools"),
    ('BAKE_MODEL_MASK', "Bake to Texture Mask",
     "Turn the model mask into an ordinary mask image that is painted by hand"),
    ('UPDATE_MODEL_MASK', "Update Model Mask", "Draw the model mask again from its faces (after mesh / UV edits)"),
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
_TEXTURE_ACTIONS = {'LOCAL_COPY': make_local_copy, 'ENABLE': enable, 'ADD': add_layer, 'ADD_GROUP': add_group}

# Actions on one layer: ``fn(target, index)``.
_LAYER_ACTIONS = {
    'DUPLICATE': duplicate_layer,
    'DUPLICATE_FRAME': lambda target, index: duplicate_layer(target, index, frames=False),
    'COPY_FRAME': copy_frame,
    'EXPORT': export_layer,
    'ANIM_STILL': lambda target, index: set_animation(target, index, 0),
    'DELETE': delete_layer,
    'UP': lambda target, index: step_layer(target, index, 1),
    'DOWN': lambda target, index: step_layer(target, index, -1),
    'GROUP': group_layer,
    'UNGROUP': ungroup,
    'MERGE_GROUP': merge_group,
    'PASSTHROUGH': lambda target, index: toggle_property(target, index, 'passthrough'),
    'EXPAND': toggle_expanded,
    'HOOK': lambda target, index: attach_fx(target, index),
    'RESET_FX': reset_fx,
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
    'BAKE_MODEL_MASK': bake_model_mask,
    'ADD_MODEL_MASK': lambda target, index: _model_mask_action('ADD', target, index),
    'UPDATE_MODEL_MASK': lambda target, index: _model_mask_action('UPDATE', target, index),
    'FOCUS': lambda target, index: focus_layer(target, index),    # (defined further down)
}


def _model_mask_action(kind, target, index):
    """Model masks are drawn from the mesh (``tools/mask/target.py``, which needs the context)."""
    import bpy
    from ..tools.mask import target as mask_target
    if kind == 'ADD':
        mask_target.add_model_mask(bpy.context, target, index)
    else:
        mask_target.update_model_mask(bpy.context, target, index)


def _run(target, action, index=None):
    if target is None:
        set_warning("No texture")
        return
    if action in _TEXTURE_ACTIONS:
        _TEXTURE_ACTIONS[action](target)
        return
    if action.startswith('FX_') and layer_fx.get(action[3:]) is not None:
        add_fx(target, action[3:])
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
