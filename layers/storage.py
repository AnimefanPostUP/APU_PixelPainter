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
            tiles    N of an N x N tiled animation (0: still)
            frames[] frames 1 .. N x N - 1: uid, image -> the frame's image
            kind     'PIXEL' / 'GROUP' / 'FX' (groups and FX layers: no image)
            parent   the uid of the group the layer is in ("": the top level)
            fx, fx_params   FX layers: the filter's id, its settings (JSON)
            expanded, passthrough   groups: listed open, merged onto the layers below
            hooked   older files only: an FX hooked onto the layer below (read: its child)
            mask_model   a model mask: its faces, grow, invert (JSON; "": an image mask)
        frame, fps   the animation frame shown, the playback speed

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

import json

from ..model import layer_fx
from ..model import layer_stack as ls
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
            frames = [str(f.uid or "") or _uid_of(f.image) for f in _frames(ref)]
            layers.append(Layer.from_dict({
                'uid': uid, 'name': ref.name, 'opacity': ref.opacity, 'blend': ref.blend,
                'visible': ref.visible, 'locked': ref.locked, 'mask': mask_uid,
                'mask_enabled': ref.mask_enabled, 'tiles': _attr(ref, 'tiles', 0), 'frames': frames,
                'kind': _attr(ref, 'kind', 'PIXEL'), 'parent': _attr(ref, 'parent', ""),
                'fx': _attr(ref, 'fx', ""), 'params': _params(_attr(ref, 'fx_params', "")),
                'expanded': _attr(ref, 'expanded', True), 'passthrough': _attr(ref, 'passthrough', False),
                'hooked': _attr(ref, 'hooked', False), 'mask_model': _attr(ref, 'mask_model', "")}))
        stack = LayerStack(layers=layers, edit_mask=bool(g.edit_mask), uid=stack_uid,
                           frame=int(_attr(g, 'frame', 0) or 0), fps=int(_attr(g, 'fps', 8) or 8))
        stack.active = stack.clamp(g.active)
        stack.normalize()        # older files: hooked FX become children of their layer
        return stack
    raw = legacy(img)
    return LayerStack.from_json(raw) if raw else None


def _attr(obj, name, default):
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _params(text):
    try:
        value = json.loads(text) if text else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def params_text(params):
    """An FX layer's settings as the JSON the property group keeps."""
    return json.dumps(layer_fx.storable(params), separators=(',', ':'), sort_keys=True) if params else ""


def _frames(ref):
    try:
        return list(ref.frames)
    except Exception:
        return []


def images(img):
    """``[(layer image or None, mask image or None), ...]`` -- the references, bottom to
    top ([] without the property group)."""
    g = group(img)
    if not _count(g):
        return []
    return [(ref.image, ref.mask) for ref in g.layers]


def frame_images(img):
    """``[[frame 1 image or None, ...], ...]`` per layer, bottom to top: the frame references."""
    g = group(img)
    if not _count(g):
        return []
    return [[f.image for f in _frames(ref)] for ref in g.layers]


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
            _set(ref, 'image', resolve(layer.uid) if layer.is_pixel else None)
            _set_if(ref, 'kind', layer.kind)
            _set_if(ref, 'parent', layer.parent)
            _set_if(ref, 'fx', layer.fx)
            _set_if(ref, 'fx_params', params_text(layer.params))
            _set_if(ref, 'expanded', bool(layer.expanded))
            _set_if(ref, 'passthrough', bool(layer.passthrough))
            _set_if(ref, 'hooked', bool(layer.hooked))
            _set_if(ref, 'mask_model', ls.model_mask_text(layer.mask_model) if layer.mask else "")
            _set(ref, 'mask', resolve(layer.mask) if layer.mask else None)
            _write_frames(ref, layer, resolve)
        _set(g, 'active', int(stack.active))
        _set(g, 'edit_mask', bool(stack.edit_mask))
        _set_if(g, 'frame', int(stack.frame))
        _set_if(g, 'fps', int(stack.fps))
        g.revision = int(g.revision) + 1
    _drop_legacy(img)


def _set_if(obj, attr, value):
    """``_set`` for properties older registrations may lack."""
    if hasattr(obj, attr):
        _set(obj, attr, value)


def _write_frames(ref, layer, resolve):
    if not hasattr(ref, 'frames'):
        return
    frames = layer.frames if layer.animated else []
    _set(ref, 'tiles', int(layer.tiles) if layer.animated else 0)
    refs = ref.frames
    while len(refs) > len(frames):
        refs.remove(len(refs) - 1)
    while len(refs) < len(frames):
        refs.add()
    for fref, uid in zip(refs, frames):
        _set(fref, 'uid', uid)
        _set(fref, 'image', resolve(uid))


def set_frame(img, frame, fps=None):
    """The animation frame shown (and the speed): no new revision (playback writes it)."""
    g = group(img)
    if not _count(g) or not hasattr(g, 'frame'):
        return
    with _Writing():
        _set(g, 'frame', max(0, int(frame)))
        if fps is not None:
            _set(g, 'fps', int(fps))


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
