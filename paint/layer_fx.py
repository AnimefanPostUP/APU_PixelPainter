"""The FX layers' filters (pure numpy; what they are: ``model/layer_fx.py``).

:func:`apply` filters an ``(h, w, 4)`` float32 RGBA array -- what lies below the FX
layer -- and returns a new one. ``origin`` ``(y0, x0)`` is where the array lies in the
texture: the patterns (dithering, noise, pixelate blocks) are anchored to the texture, so
merging only a box of it (a stroke) gives the same pixels as merging all of it.

Filters that look at neighbours (blur, outline, ...) reach :func:`reach` px; a box merge
adds that much around the box. Outside the array the image is transparent (outline,
shadow) or repeats its edge (blur, sharpen, pixelate).
"""

import numpy as np

from ..model import layer_fx, value_curve

_LUMA = np.array((0.2126, 0.7152, 0.0722), dtype=np.float32)
_BAYER = (np.array(((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5)),
                   dtype=np.float32) + 0.5) / 16.0 - 0.5      # -0.5 .. 0.5
_CHUNK = 1 << 18      # pixels per chunk of the palette search


def reach(fx_id, params):
    """How far (px) the filter looks at neighbouring pixels (0: per pixel)."""
    p = layer_fx.normalize(fx_id, params)
    if fx_id == 'BLUR':
        return p['radius']
    if fx_id == 'SHARPEN':
        return 1
    if fx_id == 'PIXELATE':
        return p['size']
    if fx_id == 'OUTLINE':
        return p['width']
    if fx_id == 'SHADOW':
        return max(abs(p['offset_x']), abs(p['offset_y']))
    return 0


def apply(fx_id, rgba, params, origin=(0, 0)):
    """``rgba`` filtered by ``fx_id`` (an unknown id: unchanged)."""
    src = np.asarray(rgba, dtype=np.float32)
    fn = _FILTERS.get(fx_id)
    if fn is None or src.size == 0:
        return src.copy()
    out = fn(src, layer_fx.normalize(fx_id, params), origin)
    return np.ascontiguousarray(out, dtype=np.float32)


# ---- helpers ---------------------------------------------------------------------------

def _with_rgb(src, rgb):
    out = src.copy()
    out[..., :3] = np.clip(rgb, 0.0, 1.0)
    return out


def _luma(rgb):
    return rgb @ _LUMA


def _bayer(shape, origin):
    """The 4 x 4 Bayer threshold (-0.5 .. 0.5) at every pixel of an array at ``origin``."""
    h, w = shape[:2]
    ys = (np.arange(h) + int(origin[0])) % 4
    xs = (np.arange(w) + int(origin[1])) % 4
    return _BAYER[ys][:, xs]


def rgb_to_hsl(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    l = (mx + mn) * 0.5
    d = mx - mn
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d > 1e-7, d / np.maximum(1e-7, 1.0 - np.abs(2.0 * l - 1.0)), 0.0)
        safe = np.where(d > 1e-7, d, 1.0)
        h = np.where(mx == r, ((g - b) / safe) % 6.0,
                     np.where(mx == g, (b - r) / safe + 2.0, (r - g) / safe + 4.0))
    h = np.where(d > 1e-7, h / 6.0, 0.0)
    return h, np.clip(s, 0.0, 1.0), l


def hsl_to_rgb(h, s, l):
    c = (1.0 - np.abs(2.0 * l - 1.0)) * s
    hp = (h % 1.0) * 6.0
    x = c * (1.0 - np.abs(hp % 2.0 - 1.0))
    m = l - c * 0.5
    sector = np.floor(hp).astype(np.int64) % 6
    zero = np.zeros_like(c)
    r = np.choose(sector, (c, x, zero, zero, x, c))
    g = np.choose(sector, (x, c, c, x, zero, zero))
    b = np.choose(sector, (zero, zero, x, c, c, x))
    return np.stack((r + m, g + m, b + m), axis=-1)


def _toward(v, amount):
    """``amount`` -1 .. 1: scale ``v`` (0..1) toward 0 (negative) or toward 1 (positive)."""
    return np.where(amount < 0.0, v * (1.0 + amount), v + (1.0 - v) * amount) if np.ndim(amount) else \
        (v * (1.0 + amount) if amount < 0.0 else v + (1.0 - v) * amount)


def _pad(arr, r, mode):
    pad = ((r, r), (r, r)) + ((0, 0),) * (arr.ndim - 2)
    return np.pad(arr, pad, mode=mode)


def _box_blur(arr, r):
    """Box blur of radius ``r`` (separable, the edges repeated)."""
    if r <= 0:
        return arr.copy()
    k = 2 * r + 1
    p = _pad(arr, r, 'edge').astype(np.float64)
    c = np.cumsum(p, axis=0)
    c = np.concatenate((np.zeros_like(c[:1]), c), axis=0)
    p = (c[k:] - c[:-k]) / k
    c = np.cumsum(p, axis=1)
    c = np.concatenate((np.zeros_like(c[:, :1]), c), axis=1)
    p = (c[:, k:] - c[:, :-k]) / k
    return p.astype(np.float32)


def _premultiplied_blur(src, r):
    pre = src.copy()
    pre[..., :3] *= src[..., 3:4]
    blurred = _box_blur(pre, r)
    a = blurred[..., 3:4]
    out = blurred.copy()
    with np.errstate(divide='ignore', invalid='ignore'):
        out[..., :3] = np.where(a > 1e-6, blurred[..., :3] / np.maximum(a, 1e-6), src[..., :3])
    return out


def _shifted(mask, dy, dx):
    """``mask`` moved by ``dy`` rows / ``dx`` columns (what moves in from outside: False / 0)."""
    h, w = mask.shape[:2]
    out = np.zeros_like(mask)
    if abs(dy) >= h or abs(dx) >= w:
        return out
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = mask[ys, xs]
    return out


def _dilate(mask, width, corners):
    """``mask`` grown by ``width`` px (4-neighbours; ``corners``: 8-neighbours)."""
    steps = ((1, 0), (-1, 0), (0, 1), (0, -1))
    if corners:
        steps += ((1, 1), (1, -1), (-1, 1), (-1, -1))
    out = mask.copy()
    for _ in range(int(width)):
        grown = out.copy()
        for dy, dx in steps:
            grown |= _shifted(out, dy, dx)
        out = grown
    return out


# ---- the filters ---------------------------------------------------------------------------

def _hsl(src, p, _origin):
    rgb = np.clip(src[..., :3], 0.0, 1.0)
    h, s, l = rgb_to_hsl(rgb)
    if p['colorize']:
        h = np.full_like(h, (p['hue'] % 360.0) / 360.0)
        s = np.full_like(s, 0.5 + 0.5 * p['saturation'])
    else:
        h = (h + p['hue'] / 360.0) % 1.0
        s = _toward(s, p['saturation'])
    l = _toward(l, p['lightness'])
    return _with_rgb(src, hsl_to_rgb(h, np.clip(s, 0.0, 1.0), np.clip(l, 0.0, 1.0)))


def _bright_contrast(src, p, _origin):
    c = max(-1.0, min(0.98, p['contrast']))
    factor = float(np.tan((c + 1.0) * np.pi / 4.0))      # -1: flat gray, 0: as is, ~1: very hard
    return _with_rgb(src, (src[..., :3] - 0.5) * factor + 0.5 + p['brightness'])


def _levels(src, p, _origin):
    lo, hi = p['in_black'], max(p['in_black'] + 1e-4, p['in_white'])
    v = np.clip((src[..., :3] - lo) / (hi - lo), 0.0, 1.0) ** (1.0 / p['gamma'])
    return _with_rgb(src, p['out_black'] + v * (p['out_white'] - p['out_black']))


_CURVE_STEPS = 1024
_CHANNEL_INDEX = {'RGB': (0, 1, 2), 'R': (0,), 'G': (1,), 'B': (2,), 'A': (3,)}


def _curves(src, p, _origin):
    """Gradation curves: every value of the chosen channel(s) mapped through the curve
    (a lookup table of the smooth curve, ``model/value_curve.sample``)."""
    lut = np.asarray(value_curve.sample(p['curve'], np.linspace(0.0, 1.0, _CURVE_STEPS)), dtype=np.float32)
    out = src.copy()
    for c in _CHANNEL_INDEX.get(p['channel'], (0, 1, 2)):
        v = np.clip(src[..., c], 0.0, 1.0)
        out[..., c] = lut[np.rint(v * (_CURVE_STEPS - 1)).astype(np.int32)]
    return out


def _posterize(src, p, origin):
    n = p['levels'] - 1
    v = np.clip(src[..., :3], 0.0, 1.0) * n
    if p['dither'] > 0.0:
        v = v + _bayer(src.shape, origin)[..., None] * p['dither']
    return _with_rgb(src, np.clip(np.round(v), 0, n) / n)


def _quantize(src, p, origin):
    colors = np.asarray(p['palette'], dtype=np.float32).reshape(-1, 3)
    if len(colors) == 0:
        return src.copy()
    rgb = np.clip(src[..., :3], 0.0, 1.0)
    if p['dither'] > 0.0:
        spread = p['dither'] / max(1.0, len(colors) ** (1.0 / 3.0))
        rgb = rgb + _bayer(src.shape, origin)[..., None] * spread
    flat = rgb.reshape(-1, 3)
    weights = np.sqrt(np.array((0.299, 0.587, 0.114), dtype=np.float32))
    wc = colors * weights
    out = np.empty_like(flat)
    for start in range(0, len(flat), _CHUNK):
        part = flat[start:start + _CHUNK] * weights
        d = (part * part).sum(axis=1)[:, None] - 2.0 * part @ wc.T + (wc * wc).sum(axis=1)[None, :]
        out[start:start + _CHUNK] = colors[np.argmin(d, axis=1)]
    return _with_rgb(src, out.reshape(rgb.shape))


def _invert(src, _p, _origin):
    return _with_rgb(src, 1.0 - src[..., :3])


def _threshold(src, p, _origin):
    light = _luma(np.clip(src[..., :3], 0.0, 1.0)) >= p['level']
    rgb = np.where(light[..., None], np.asarray(p['light'], np.float32), np.asarray(p['dark'], np.float32))
    return _with_rgb(src, rgb)


def _gradient_map(src, p, _origin):
    t = _luma(np.clip(src[..., :3], 0.0, 1.0))[..., None]
    dark, light = np.asarray(p['dark'], np.float32), np.asarray(p['light'], np.float32)
    return _with_rgb(src, dark + (light - dark) * t)


def _color_overlay(src, p, _origin):
    return _with_rgb(src, np.broadcast_to(np.asarray(p['color'], np.float32), src[..., :3].shape))


def _blur(src, p, _origin):
    return _premultiplied_blur(src, p['radius'])


def _sharpen(src, p, _origin):
    soft = _premultiplied_blur(src, 1)
    return _with_rgb(src, src[..., :3] + p['amount'] * (src[..., :3] - soft[..., :3]))


def _block_bounds(start, length, size):
    """Start offsets (in the array) of the texture-anchored blocks of ``size`` px."""
    first = (-int(start)) % size
    starts = list(range(first, length, size))
    if not starts or starts[0] != 0:
        starts.insert(0, 0)
    return np.asarray(starts, dtype=np.int64)


def _pixelate(src, p, origin):
    size = p['size']
    h, w = src.shape[:2]
    pre = src.astype(np.float64)
    pre[..., :3] *= pre[..., 3:4]
    ys, xs = _block_bounds(origin[0], h, size), _block_bounds(origin[1], w, size)
    sums = np.add.reduceat(np.add.reduceat(pre, ys, axis=0), xs, axis=1)
    counts = np.outer(np.diff(np.append(ys, h)), np.diff(np.append(xs, w)))[..., None]
    mean = sums / counts
    a = mean[..., 3:4]
    rgb = np.where(a > 1e-6, mean[..., :3] / np.maximum(a, 1e-6), mean[..., :3])
    blocks = np.concatenate((rgb, a), axis=-1)
    out = np.repeat(np.repeat(blocks, np.diff(np.append(ys, h)), axis=0), np.diff(np.append(xs, w)), axis=1)
    return out.astype(np.float32)


def _outline(src, p, _origin):
    solid = src[..., 3] >= 0.5
    if p['side'] == 'INSIDE':
        ring = solid & _dilate(~solid, p['width'], p['corners'])
    else:
        ring = ~solid & _dilate(solid, p['width'], p['corners'])
    out = src.copy()
    out[ring, :3] = np.asarray(p['color'], np.float32)
    out[ring, 3] = 1.0
    return out


def _shadow(src, p, _origin):
    # Rows go bottom-up: a positive Offset Y moves the shadow down (fewer rows).
    a = _shifted(src[..., 3], -p['offset_y'], p['offset_x']) * p['opacity']
    color = np.asarray(p['color'], np.float32)
    top = src[..., 3]
    out_a = top + a * (1.0 - top)
    out = src.copy()
    with np.errstate(divide='ignore', invalid='ignore'):
        rgb = (src[..., :3] * top[..., None] + color * (a * (1.0 - top))[..., None]) / np.maximum(out_a, 1e-6)[..., None]
    out[..., :3] = np.where(out_a[..., None] > 1e-6, rgb, src[..., :3])
    out[..., 3] = out_a
    return out


def _hash(ys, xs, seed):
    """A repeatable value 0..1 per (row, column, seed) (integer hashing)."""
    with np.errstate(over='ignore'):
        v = (ys.astype(np.uint32) * np.uint32(73856093)) ^ (xs.astype(np.uint32) * np.uint32(19349663)) \
            ^ np.uint32((int(seed) * 83492791) & 0xFFFFFFFF)
        v ^= v >> np.uint32(13)
        v *= np.uint32(0x5BD1E995)
        v ^= v >> np.uint32(15)
    return v.astype(np.float32) / np.float32(4294967295.0)


def _noise(src, p, origin):
    h, w = src.shape[:2]
    ys = (np.arange(h) + int(origin[0]))[:, None] + np.zeros((1, w), dtype=np.int64)
    xs = (np.arange(w) + int(origin[1]))[None, :] + np.zeros((h, 1), dtype=np.int64)
    if p['mono']:
        n = (_hash(ys, xs, p['seed']) - 0.5)[..., None]
    else:
        n = np.stack([_hash(ys, xs, p['seed'] * 3 + k + 1) - 0.5 for k in range(3)], axis=-1)
    return _with_rgb(src, src[..., :3] + n * p['amount'])


_FILTERS = {
    'HSL': _hsl, 'BRIGHT_CONTRAST': _bright_contrast, 'LEVELS': _levels, 'CURVES': _curves, 'POSTERIZE': _posterize,
    'QUANTIZE': _quantize, 'INVERT': _invert, 'THRESHOLD': _threshold, 'GRADIENT_MAP': _gradient_map,
    'COLOR_OVERLAY': _color_overlay, 'BLUR': _blur, 'SHARPEN': _sharpen, 'PIXELATE': _pixelate,
    'OUTLINE': _outline, 'SHADOW': _shadow, 'NOISE': _noise,
}
