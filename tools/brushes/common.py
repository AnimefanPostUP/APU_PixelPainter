"""Shared by the brush tools: paint a footprint with the brush color.
"""

from ...paint.pixels import write_pixels_to_image


def paint_pixels(env, pixels, base_buffer=None, weights=None):
    """Paint ``pixels`` (with ``weights``) in the brush color -- per pixel, the stroke
    modifiers' Dither (``env.pixel_keep``) and Edge Color (``env.pixel_color``: ``(rgb, d, alpha)``,
    the alpha scaling the pixel's weight;
    a pixel takes the color of the stamp whose center is nearest to it in the stroke, so
    dense stamps keep the stroke's middle in its color and its rim in the other)."""
    keep, color_of = getattr(env, 'pixel_keep', None), getattr(env, 'pixel_color', None)
    if keep is not None or color_of is not None:
        pixels = list(pixels)
        weights = list(weights) if weights is not None else [1.0] * len(pixels)
        if keep is not None:
            kept = [(p, w) for p, w in zip(pixels, weights) if keep(p[0], p[1])]
            pixels, weights = [p for p, _w in kept], [w for _p, w in kept]
        if not pixels:
            return
        if color_of is not None:
            best = env.state.setdefault('mod_edge_best', {})
            groups = {}          # one write per color (rounded to 8 bits)
            for p, w in zip(pixels, weights):
                rgb, d, alpha = color_of(p[0], p[1])
                if d >= best.get(p, 2.0):
                    continue     # a nearer stamp already gave this pixel its color
                best[p] = d
                w = w * alpha
                rgb = tuple(int(round(c * 255.0)) for c in rgb[:3])
                groups.setdefault(rgb, ([], []))
                groups[rgb][0].append(p)
                groups[rgb][1].append(w)
            for rgb, (px, pw) in groups.items():
                _write(env, px, tuple(c / 255.0 for c in rgb), base_buffer, pw)
            return
    _write(env, pixels, env.color, base_buffer, weights)


def _write(env, pixels, color, base_buffer, weights):
    write_pixels_to_image(
        env.img,
        pixels,
        color,
        base_buffer=base_buffer,
        blend=env.blend,
        opacity=env.opacity,
        alpha_opacity=env.alpha_opacity,
        pixel_weights=weights,
        protect_transparent=env.protect_transparent,
    )
