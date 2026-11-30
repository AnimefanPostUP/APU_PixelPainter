"""Merging layers (pure numpy): every layer is blended over the result of the layers
below it, bottom to top, with its blend mode, opacity and mask.

Separable compositing with alpha (as in the W3C / Photoshop model): the layer's color
``Cs`` is first mixed with the blend result where something lies below it::

    Cs' = (1 - ab) * Cs + ab * B(Cb, Cs)
    co  = as * Cs' + ab * (1 - as) * Cb        (premultiplied)
    ao  = as + ab * (1 - as)

with ``as`` = layer alpha x opacity x mask and ``ab`` the alpha below. A Normal layer over
an opaque one is the plain mix, a single Normal layer at full opacity reproduces itself.
Where nothing is covered (``ao == 0``) the color below is kept, so the hidden RGB of
transparent texels survives a round trip through the layers.

Arrays are ``(h, w, 4)`` float32 (or a box of them); masks ``(h, w)`` in 0..1.

**Groups and FX layers** (:func:`composite_parts`): a stack is a tree of parts --

* ``Part('PIXEL', rgba, blend, opacity, mask)``: a layer's pixels, blended over (above);
* ``Part('FX', (fx id, params), blend, opacity, mask)``: filters what lies below it in its
  scope (``paint/layer_fx.py``); the filtered result is mixed in by the blend mode, then
  by opacity x mask (where it is 0 nothing changes, alpha included);
* ``Part('GROUP', [parts], blend, opacity, mask, passthrough)``: its parts merged on their
  own (from transparent) and that blended over like a layer -- or, *pass through*, merged
  right onto what lies below, the change mixed in by opacity x mask (FX inside a pass
  through group reach the layers below the group);
* ``Part('HOOKED', (base part, [FX parts]), blend, opacity, mask)``: a layer with FX layers
  of its own (its children): the layer's own pixels (a group: merged on its own) filtered
  by them, then blended over with the layer's mode, opacity and mask.
"""

from collections import namedtuple

import numpy as np

from . import layer_fx
from .blending import blend_pixel_arrays

_EPS = 1e-6


def mask_values(mask_rgba):
    """``(h, w)`` visibility of a mask image's pixels: gray value x alpha (white = shown)."""
    m = np.asarray(mask_rgba, dtype=np.float32)
    return np.clip(m[..., :3].mean(axis=-1) * m[..., 3], 0.0, 1.0)


def blend_over(dst, src, blend='MIX', opacity=1.0, mask=None):
    """``src`` (a layer) blended over ``dst`` (what lies below); a new array, same shape."""
    dst = np.asarray(dst, dtype=np.float32)
    src = np.asarray(src, dtype=np.float32)
    shape = dst.shape
    a_s = src[..., 3] * float(opacity)
    if mask is not None:
        a_s = a_s * np.asarray(mask, dtype=np.float32)
    a_s = np.clip(a_s, 0.0, 1.0).reshape(-1)
    d = dst.reshape(-1, 4)
    s = src.reshape(-1, 4)
    a_b = np.clip(d[:, 3], 0.0, 1.0)
    cb = d[:, :3]
    cs = s[:, :3]
    if blend == 'MIX':
        mixed = cs
    else:
        blended = np.clip(blend_pixel_arrays(cb, cs, blend, 1.0), 0.0, None)
        mixed = cs + (blended - cs) * a_b[:, None]
    a_o = a_s + a_b * (1.0 - a_s)
    co = mixed * a_s[:, None] + cb * (a_b * (1.0 - a_s))[:, None]
    covered = a_o > _EPS
    out = np.empty_like(d)
    with np.errstate(divide='ignore', invalid='ignore'):
        rgb = co / np.where(covered, a_o, 1.0)[:, None]
    out[:, :3] = np.where(covered[:, None], rgb, cb)
    out[:, 3] = a_o
    return out.reshape(shape)


def composite(layers, base=None):
    """Merge ``layers`` -- ``(rgba, blend, opacity, mask)`` tuples, bottom to top, hidden
    ones left out -- into one RGBA array. ``base`` is what lies below the lowest layer
    (default: transparent, keeping the lowest layer's RGB under its transparent texels)."""
    layers = list(layers)
    if not layers and base is None:
        raise ValueError("nothing to composite")
    if base is None:
        first = np.asarray(layers[0][0], dtype=np.float32)
        out = np.zeros_like(first)
        out[..., :3] = first[..., :3]
    else:
        out = np.array(base, dtype=np.float32, copy=True)
    for rgba, blend, opacity, mask in layers:
        out = blend_over(out, rgba, blend, opacity, mask)
    return out


Part = namedtuple('Part', 'kind data blend opacity mask passthrough')
Part.__new__.__defaults__ = (False,)


def _as_part(item):
    """A :class:`Part`, also from the plain ``(rgba, blend, opacity, mask)`` tuple."""
    if isinstance(item, Part):
        return item
    rgba, blend, opacity, mask = item
    return Part('PIXEL', rgba, blend, opacity, mask)


def apply_fx(dst, fx_id, params, blend='MIX', opacity=1.0, mask=None, origin=(0, 0)):
    """``dst`` with the FX ``fx_id`` applied (an FX layer over what lies below it)."""
    dst = np.asarray(dst, dtype=np.float32)
    res = layer_fx.apply(fx_id, dst, params, origin)
    k = np.full(dst.shape[:2], float(opacity), dtype=np.float32)
    if mask is not None:
        k = k * np.asarray(mask, dtype=np.float32)
    k = np.clip(k, 0.0, 1.0)[..., None]
    rgb = res[..., :3]
    if blend != 'MIX':
        cb = dst[..., :3].reshape(-1, 3)
        rgb = np.clip(blend_pixel_arrays(cb, rgb.reshape(-1, 3), blend, 1.0), 0.0, None).reshape(rgb.shape)
    out = np.empty_like(dst)
    out[..., :3] = dst[..., :3] + (rgb - dst[..., :3]) * k
    out[..., 3:] = dst[..., 3:] + (res[..., 3:] - dst[..., 3:]) * k
    return out


def _mix_by(before, after, opacity, mask):
    """``before`` -> ``after`` by opacity x mask (a pass through group's change)."""
    k = np.full(before.shape[:2], float(opacity), dtype=np.float32)
    if mask is not None:
        k = k * np.asarray(mask, dtype=np.float32)
    k = np.clip(k, 0.0, 1.0)[..., None]
    return before + (after - before) * k


def _composite_onto(out, parts, origin):
    for item in parts:
        part = _as_part(item)
        if part.kind == 'PIXEL':
            out = blend_over(out, part.data, part.blend, part.opacity, part.mask)
        elif part.kind == 'FX':
            fx_id, params = part.data
            out = apply_fx(out, fx_id, params, part.blend, part.opacity, part.mask, origin)
        elif part.kind == 'HOOKED':
            base, hooks = part.data
            base = _as_part(base)
            if base.kind == 'GROUP':
                own = _composite_onto(np.zeros_like(out), base.data, origin)
            else:
                own = np.asarray(base.data, dtype=np.float32)
            for hook in hooks:
                fx_id, params = hook.data
                own = apply_fx(own, fx_id, params, hook.blend, hook.opacity, hook.mask, origin)
            out = blend_over(out, own, part.blend, part.opacity, part.mask)
        elif part.kind == 'GROUP':
            if part.passthrough:
                out = _mix_by(out, _composite_onto(out, part.data, origin), part.opacity, part.mask)
            else:
                inner = _composite_onto(np.zeros_like(out), part.data, origin)
                out = blend_over(out, inner, part.blend, part.opacity, part.mask)
    return out


def composite_parts(parts, shape, origin=(0, 0)):
    """Merge the tree ``parts`` (bottom to top, hidden ones left out) into an ``shape``
    ``(h, w, 4)`` array at ``origin`` ``(y0, x0)`` of the texture. Under transparent texels
    the lowest pixel layer's RGB is kept (as :func:`composite` does)."""
    parts = [_as_part(p) for p in parts]
    out = np.zeros(shape, dtype=np.float32)
    if parts and parts[0].kind == 'PIXEL':
        out[..., :3] = np.asarray(parts[0].data, dtype=np.float32)[..., :3]
    return _composite_onto(out, parts, origin)


def bake_layer(rgba, opacity=1.0, mask=None):
    """A layer with its opacity and mask applied to its alpha (Normal mode merges)."""
    out = np.array(rgba, dtype=np.float32, copy=True)
    a = out[..., 3] * float(opacity)
    if mask is not None:
        a = a * np.asarray(mask, dtype=np.float32)
    out[..., 3] = np.clip(a, 0.0, 1.0)
    return out


def changed_box(before, after):
    """``(y0, y1, x0, x1)`` end-exclusive box where two ``(h, w, 4)`` arrays differ, or None."""
    changed = np.any(before != after, axis=2)
    rows = np.flatnonzero(changed.any(axis=1))
    if len(rows) == 0:
        return None
    cols = np.flatnonzero(changed.any(axis=0))
    return int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1


def resize_nearest(rgba, width, height):
    """``rgba`` ``(h, w, 4)`` scaled to ``(height, width, 4)`` by nearest neighbour (pixel art
    stays crisp; texel centers map onto texel centers)."""
    src = np.asarray(rgba, dtype=np.float32)
    h, w = src.shape[:2]
    if (w, h) == (width, height):
        return src.copy()
    ys = np.minimum(((np.arange(height) + 0.5) * h / height).astype(np.int64), h - 1)
    xs = np.minimum(((np.arange(width) + 0.5) * w / width).astype(np.int64), w - 1)
    return src[ys][:, xs].copy()
