"""Where a texture's layer stack lives in the .blend: the property group
``Image.pixel_painter_stack`` (``layers/properties.py``) of the composite.

::

    Image.pixel_painter_stack      (on the composite)
        uid          the texture's uid (= its ID property ``pixel_painter_layer_uid``)
        version      2
        active, edit_mask
        revision     +1 on every change (what :func:`signature` compares)
        layers[]     bottom to top, each:
            uid, name, opacity, blend, visible, locked, mask_enabled
            image    -> the layer's image (a real ID reference)
            mask_uid
            mask     -> the mask's image (None: no mask)

The image references make the layers ordinary Blender data: appending / linking the
texture brings its layer images along, Blender counts them as used, and the user sees
(and may change) them in the N-panel. The uids stay as well: every layer / mask image
carries its uid as an ID property, which is how the add-on finds it
(``service.find_image``) and how the texture backup names it. ``service.repair`` keeps
both in agreement.

Files written before (stack as JSON in the ID property ``pixel_painter_layers``,
``model.layer_stack.STACK_KEY``) are read the same way and moved into the property group
the first time it is written (``service.repair`` does that on load).

No ``bpy`` import: when the property group is not registered (the tests' fake ``bpy``
has no RNA) :func:`write` keeps the JSON property, so everything works either way.
"""

from ..model.layer_stack import STACK_KEY, UID_KEY, Layer, LayerStack

ATTR = "pixel_painter_stack"
VERSION = 2

_writing = [0]     # > 0: this module writes the group (its update callbacks do nothing)


def writing():
    return _writing[0] > 0


class _Writing:
    def __enter__(self):
        _writing[0] += 1
        return self

    def __exit__(self, *exc):
        _writing[0] -= 1
        return False


def group(img):
    """The property group of ``img`` (None when it is not registered)."""
    try:
        return getattr(img, ATTR, None)
    except Exception:
        return None


def _count(g):
    try:
        return len(g.layers) if g is not None else 0
    except Exception:
        return 0


def legacy(img):
    """The stack JSON of a file written before the property group (or None)."""
    try:
        raw = img.get(STACK_KEY)
    except Exception:
        return None
    return raw if isinstance(raw, str) and raw else None


def _uid_of(img):
    if img is None:
        return ""
    try:
        return str(img.get(UID_KEY) or "")
    except Exception:
        return ""


def present(img):
    """``img`` holds a layer stack."""
    if img is None:
        return False
    return _count(group(img)) > 0 or legacy(img) is not None


def signature(img):
    """A value that changes whenever the stored stack changes (None: no stack)."""
    g = group(img)
    n = _count(g)
    if n:
        try:
            return ('group', int(g.revision), n)
        except Exception:
            return ('group', None, n)
    raw = legacy(img)
    return ('json', raw) if raw else None


def read(img):
    """A new :class:`LayerStack` of what ``img`` stores, or None."""
    g = group(img)
    if _count(g):
        stack_uid = str(g.uid or "") or _uid_of(img)
        layers = []
        for i, ref in enumerate(g.layers):
            uid = str(ref.uid or "") or _uid_of(ref.image) or f"{stack_uid}-{i}"
            mask_uid = str(ref.mask_uid or "") or _uid_of(ref.mask)
            layers.append(Layer.from_dict({
                'uid': uid, 'name': ref.name, 'opacity': ref.opacity, 'blend': ref.blend,
                'visible': ref.visible, 'locked': ref.locked, 'mask': mask_uid,
                'mask_enabled': ref.mask_enabled}))
        stack = LayerStack(layers=layers, edit_mask=bool(g.edit_mask), uid=stack_uid)
        stack.active = stack.clamp(g.active)
        return stack
    raw = legacy(img)
    return LayerStack.from_json(raw) if raw else None


def images(img):
    """``[(layer image or None, mask image or None), ...]`` -- the references, bottom to
    top ([] without the property group)."""
    g = group(img)
    if not _count(g):
        return []
    return [(ref.image, ref.mask) for ref in g.layers]


def _set(obj, attr, value):
    try:
        if getattr(obj, attr) == value:
            return
    except Exception:
        pass
    setattr(obj, attr, value)


def _drop_legacy(img):
    try:
        if STACK_KEY in img:
            del img[STACK_KEY]
    except Exception:
        pass


def write(img, stack, resolve):
    """Store ``stack`` on ``img``; ``resolve(uid)`` gives the image of a layer / mask uid
    (or None) for the references."""
    g = group(img)
    if g is None:
        img[STACK_KEY] = stack.to_json()
        return
    with _Writing():
        _set(g, 'version', VERSION)
        _set(g, 'uid', stack.uid)
        refs = g.layers
        while len(refs) > len(stack.layers):
            refs.remove(len(refs) - 1)
        while len(refs) < len(stack.layers):
            refs.add()
        for ref, layer in zip(refs, stack.layers):
            _set(ref, 'uid', layer.uid)
            _set(ref, 'name', layer.name)
            _set(ref, 'opacity', float(layer.opacity))
            _set(ref, 'blend', layer.blend)
            _set(ref, 'visible', bool(layer.visible))
            _set(ref, 'locked', bool(layer.locked))
            _set(ref, 'mask_uid', layer.mask or "")
            _set(ref, 'mask_enabled', bool(layer.mask_enabled))
            _set(ref, 'image', resolve(layer.uid))
            _set(ref, 'mask', resolve(layer.mask) if layer.mask else None)
        _set(g, 'active', int(stack.active))
        _set(g, 'edit_mask', bool(stack.edit_mask))
        g.revision = int(g.revision) + 1
    _drop_legacy(img)


def clear(img):
    """``img`` keeps no stack any more."""
    g = group(img)
    if g is not None:
        with _Writing():
            g.layers.clear()
            g.uid = ""
            g.active = 0
            g.edit_mask = False
            g.revision = int(g.revision) + 1
    _drop_legacy(img)


def touch(img):
    """The stack was changed from outside (the N-panel): a new revision."""
    g = group(img)
    if g is not None:
        with _Writing():
            g.revision = int(g.revision) + 1


def set_selection(img, active, edit_mask):
    g = group(img)
    if not _count(g):
        return
    with _Writing():
        _set(g, 'active', int(active))
        _set(g, 'edit_mask', bool(edit_mask))


def set_reference(ref, is_mask, image, uid=None):
    """Point a layer's image (or mask) at ``image``; ``uid``: its new uid too."""
    with _Writing():
        _set(ref, 'mask' if is_mask else 'image', image)
        if uid is not None:
            _set(ref, 'mask_uid' if is_mask else 'uid', uid)
