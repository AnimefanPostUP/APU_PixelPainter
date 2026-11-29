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
"""

import numpy as np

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
