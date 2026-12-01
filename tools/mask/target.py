"""What the Mask window's selection tools edit: the paint mask, or a layer's model mask.

* :class:`PaintTarget` -- the paint mask (scene property ``pixel_painter_mask_selection``):
  exactly the stored faces.
* :class:`LayerTarget` -- the *model mask* of the active layer while *Edit Mask* is on for
  it (``Layer.mask_model``: its faces, grow, invert). The faces are drawn into the layer's
  mask image (white on them, black elsewhere), so merging, saving and the backup treat it
  as any mask; *Bake* (``layers.bake_model_mask``) forgets the faces and it is painted by
  hand from then on.

:func:`current` picks the target. Every tool goes through the same calls: :meth:`begin`
(a stroke starts), :meth:`change` (faces on / off, at once visible), :meth:`end` (one undo
step). A model mask's drag writes its image directly (merged live) and records a single
history step at :meth:`end`.

:func:`view_for_draw` gives the overlay the pixels a layer target hides (red stripes),
kept fresh by :func:`update_view` from modal code.
"""

import traceback


from ...model import layer_stack as ls
from ...utils import pixel_io
from . import data
from . import geometry as geo


def _layers():
    from ...layers import service as layers
    return layers


def _display_composite(context):
    from ...utils import blender_utils
    try:
        img = blender_utils.get_display_image(context)
    except Exception:
        return None
    return _layers().target_for(img) if img is not None else None


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

def _apply(sel, faces_by_obj, on):
    """Add / remove faces in ``sel`` (in place); True when it changed."""
    changed = False
    for obj, faces in faces_by_obj.items():
        current = sel.setdefault(obj, set())
        before = len(current)
        if on:
            current.update(int(f) for f in faces)
        else:
            current.difference_update(int(f) for f in faces)
        changed = changed or len(current) != before
    return changed


class PaintTarget:
    """The paint mask (one per project)."""

    kind = 'PAINT'
    expand = False       # exactly the chosen faces (the source only says what a tool takes)

    def __eq__(self, other):
        return isinstance(other, PaintTarget)

    def __hash__(self):
        return hash('PAINT')

    def label(self):
        return "Paint Mask"

    def valid(self):
        return True

    def selection(self, context):
        return data.selection(context)

    def begin(self, context):
        pass

    def change(self, context, obj, faces, on):
        self.change_many(context, {obj: faces}, on)

    def change_many(self, context, faces_by_obj, on):
        sel = data.selection(context)
        if _apply(sel, faces_by_obj, on):
            data.store(context, sel)

    def end(self, context, message="Edit Mask"):
        pass

    def set_selection(self, context, sel, message="Edit Mask"):
        data.store(context, sel)

    def clear(self, context):
        data.clear(context)

    def inverted(self, context):
        return bool(getattr(context.window_manager, 'pixel_painter_mask_invert', False))

    def set_inverted(self, context, on):
        context.window_manager.pixel_painter_mask_invert = bool(on)

    def grow(self, context):
        return int(getattr(context.window_manager, 'pixel_painter_mask_grow', 0))

    def set_grow(self, context, value):
        context.window_manager.pixel_painter_mask_grow = int(value)


PAINT = PaintTarget()


class LayerTarget:
    """The model mask of layer ``uid`` of the texture ``composite``."""

    kind = 'LAYER'
    expand = False       # exactly the chosen faces

    def __init__(self, composite, uid):
        self.composite = composite
        self.uid = uid
        self._pending = None      # the selection while a drag runs
        self._image = None        # the mask image while a drag runs

    def __eq__(self, other):
        return isinstance(other, LayerTarget) and other.uid == self.uid and other.composite == self.composite

    def __hash__(self):
        return hash(('LAYER', self.uid))

    def _find(self):
        """``(stack, index, layer)`` while the layer has its model mask, else None."""
        try:
            stack = _layers().peek(self.composite)
        except Exception:
            return None
        if stack is None:
            return None
        index = stack.index_of(self.uid)
        if index is None:
            return None
        layer = stack.layers[index]
        return (stack, index, layer) if layer.has_model_mask else None

    def valid(self):
        return self._find() is not None

    def label(self):
        found = self._find()
        return f"Model Mask: {found[2].name}" if found else "Model Mask"

    def model(self):
        found = self._find()
        return dict(found[2].mask_model) if found else {}

    def selection(self, context=None):
        if self._pending is not None:
            return {k: set(v) for k, v in self._pending.items()}
        return data.parse_selection(self.model().get('faces'))

    # ---- drawing the mask image ----

    def mask_image(self):
        found = self._find()
        return _layers().find_image(found[2].mask) if found else None

    def render(self, context, sel, model=None):
        """Flat RGBA of the mask image for ``sel`` (None: no image)."""
        model = self.model() if model is None else model
        img = self.mask_image()
        if img is None:
            return None
        w, h = img.size
        meshes = data.meshes_named(context, [k for k, v in sel.items() if v])
        allowed = data.raster_selection(meshes, sel, w, h, int(model.get('grow', 0)), expand=False)
        _set_view(self, allowed if not model.get('invert') else ~allowed)
        return geo.mask_rgba(allowed, invert=bool(model.get('invert', False)))

    # ---- editing ----

    def begin(self, context):
        if self._pending is not None:
            return
        img = self.mask_image()
        if img is None:
            return
        from ...core import history
        self._pending = self.selection(context)
        self._image = img
        history.begin(img)

    def change(self, context, obj, faces, on):
        self.change_many(context, {obj: faces}, on)

    def change_many(self, context, faces_by_obj, on):
        """Faces on / off (``{object name: faces}``); the mask image is drawn once."""
        started = self._pending is None
        if started:
            self.begin(context)
        if self._pending is None:
            return
        if _apply(self._pending, faces_by_obj, on):
            pixels = self.render(context, self._pending)
            if pixels is not None:
                pixel_io.write(self._image, pixels)     # merged into the texture at once
        if started:
            self.end(context)

    def end(self, context, message="Edit Model Mask"):
        if self._pending is None:
            return
        from ...core import history
        sel, img = self._pending, self._image
        self._pending = self._image = None
        changed = history.commit(img, message, push=False)
        found = self._find()
        if found is None:
            return
        stack, index, layer = found
        if changed or data.clean_selection(sel) != layer.mask_model.get('faces', {}):
            _layers().set_model_mask(self.composite, index, dict(layer.mask_model, faces=data.clean_selection(sel)),
                                     message)

    def _store(self, context, model, message, later=False):
        found = self._find()
        if found is None:
            return
        pixels = self.render(context, data.parse_selection(model.get('faces')), model)
        _layers().set_model_mask(self.composite, found[1], model, message, pixels=pixels, later=later)

    def set_selection(self, context, sel, message="Edit Model Mask"):
        self._store(context, dict(self.model(), faces=data.clean_selection(sel)), message)

    def clear(self, context):
        self.set_selection(context, {}, "Clear Model Mask")

    def inverted(self, context=None):
        return bool(self.model().get('invert', False))

    def set_inverted(self, context, on):
        self._store(context, dict(self.model(), invert=bool(on)), "Invert Model Mask")

    def grow(self, context=None):
        return int(self.model().get('grow', 0))

    def set_grow(self, context, value):
        value = max(0, min(ls.MAX_MODEL_GROW, int(value)))
        if value != self.grow():
            self._store(context, dict(self.model(), grow=value), "Model Mask Grow", later=True)

    def update(self, context):
        """Draw the mask again from its faces (after the mesh / its UVs changed)."""
        self._store(context, self.model(), "Update Model Mask")


def current(context):
    """The target of the shown texture: the active layer's model mask while Edit Mask is on
    for it, else the paint mask."""
    composite = _display_composite(context)
    try:
        stack = _layers().peek(composite) if composite is not None else None
    except Exception:
        stack = None
    if stack is not None and stack.editing_mask() and stack.active_layer.has_model_mask:
        return LayerTarget(composite, stack.active_layer.uid)
    return PAINT


# ---------------------------------------------------------------------------
# Layer actions (layers.service runs them by name)
# ---------------------------------------------------------------------------

def _start_selection(context, image):
    """A new model mask's faces: the paint mask's faces (1:1), else every face of the active /
    selected meshes; None without any mesh."""
    mask_data = data.refresh(context, image, force=True)
    if mask_data is None or not mask_data.meshes:
        return None
    chosen = data.selection(context)
    sel = {}
    for m in mask_data.meshes:
        faces = {f for f in chosen.get(m.name, ()) if 0 <= f < m.n_polys}
        if faces:
            sel[m.name] = faces
    if not any(sel.values()):
        sel = {m.name: set(range(m.n_polys)) for m in mask_data.meshes}
    return sel


def add_model_mask(context, composite, index=None):
    layers = _layers()
    stack = layers.peek(composite)
    if stack is None:
        layers.set_warning("The texture has no layers")
        return False
    index = stack.active if index is None or index < 0 else index
    if stack.layers[index].has_mask:
        layers.set_warning(f"'{stack.layers[index].name}' already has a mask")
        return False
    sel = _start_selection(context, composite)
    if sel is None:
        layers.set_warning("A model mask needs a mesh with a UV map (the active / selected objects)")
        return False
    w, h = composite.size
    model = ls.model_mask({'faces': data.clean_selection(sel)})
    meshes = data.meshes_named(context, list(sel))
    allowed = data.raster_selection(meshes, sel, w, h, 0, expand=False)
    return layers.add_model_mask(composite, index, model, geo.mask_rgba(allowed))


def update_model_mask(context, composite, index=None):
    layers = _layers()
    stack = layers.peek(composite)
    if stack is None:
        return
    index = stack.active if index is None or index < 0 else index
    layer = stack.layers[index]
    if not layer.has_model_mask:
        layers.set_warning(f"'{layer.name}' has no model mask")
        return
    LayerTarget(composite, layer.uid).update(context)
    layers.set_status("Model mask drawn again from its faces")


# ---------------------------------------------------------------------------
# Overlay of a layer target (drawn instead of the paint mask while it is edited)
# ---------------------------------------------------------------------------

_view = {'key': None, 'target': None, 'shown': None, 'version': 0}


def _set_view(target, shown, key=None):
    _view['version'] += 1
    _view['target'] = target
    _view['shown'] = shown
    _view['key'] = key


def update_view(context):
    """Keep the layer target's overlay fresh (modal code: may read the mask image)."""
    target = current(context)
    if not isinstance(target, LayerTarget):
        if _view['target'] is not None:
            _set_view(None, None)
        return
    if target._pending is not None:
        return
    try:
        from ...layers import storage
        sig = storage.signature(target.composite)
    except Exception:
        sig = None
    key = (target.composite.name, target.uid, sig)
    if _view['key'] == key and _view['target'] == target:
        return
    img = target.mask_image()
    if img is None:
        _set_view(target, None, key)
        return
    try:
        px = pixel_io.read(img).reshape(-1, 4)
        shown = (px[:, :3].mean(axis=1) * px[:, 3]) >= 0.5
    except Exception:
        traceback.print_exc()
        shown = None
    _set_view(target, shown, key)


def view_for_draw(context, image):
    """``(key, shown pixels)`` while a layer's model mask is edited (draw callbacks: the
    cache only), else None."""
    target, shown = _view['target'], _view['shown']
    if target is None or shown is None or image is None:
        return None
    if len(shown) != image.size[0] * image.size[1]:
        return None
    if current(context) != target:
        return None
    return ('LAYER', _view['version']), shown
