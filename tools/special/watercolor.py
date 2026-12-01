"""Watercolor: wet paint that mixes with what is already on the canvas.

The brush carries a *load* of paint (an RGBA color) through the stroke. Every stamp
first lets the canvas under it flow together (wet-on-wet: a blur that grows with the
brush size and the Wetness), lays the load down, then the load picks up the colors under the brush (Wetness) and
refills toward the brush color (Load): dragging through other colors smears them into
the stroke and tints the paint, and with little Load the brush runs dry into a pure
color mix. Bleed lets the fresh paint run softly past the brush's edge. Left button:
the primary (or tertiary) color, right button: the secondary. Strength scales how much
paint goes on per stamp, Alpha the paint's opacity. Wetness, Load and Bleed come from
the Tool Settings window.
"""

import numpy as np

from ...paint import special
from ..base import SettingDefaults
from .common import SpecialBrush, commit, falloff_lut, image_view, island_keep, opaque_keep, wm_value


class WatercolorTool(SpecialBrush):
    tool_id = 'WATERCOLOR'
    label = "Watercolor"
    description = "Wet paint that picks up and mixes the colors under it (Tool Settings: Wetness, Load, Bleed)"
    outline_color = (0.35, 0.7, 1.0, 0.9)
    defaults = SettingDefaults(size=False, modifier=False, strength=False, alpha=True)
    falloff_property = 'pixel_painter_watercolor_falloff'
    paints_color = True
    uses_values = frozenset({'strength', 'alpha'})

    def stamp_spacing(self, env):
        return max(1.0, env.radius * 0.2)

    def _brush_rgba(self, env):
        return np.array([*tuple(env.color)[:3], env.alpha_opacity], dtype=np.float32)

    def on_stroke_begin(self, env):
        super().on_stroke_begin(env)
        env.state['watercolor_load'] = self._brush_rgba(env)    # a freshly dipped brush

    def on_draw(self, env):
        w, h = env.img.size
        centers = self.spaced_steps(env)
        if not centers:
            env.mark_painted()
            return
        flat, view = image_view(env)
        lut = falloff_lut(env, self.falloff_property)
        wetness = float(wm_value(env, 'watercolor_wetness', 0.6))
        refill = float(wm_value(env, 'watercolor_load', 0.3))
        bleed = float(wm_value(env, 'watercolor_bleed', 0.4))
        brush = self._brush_rgba(env)
        load = env.state.get('watercolor_load')
        if load is None:
            load = brush
        protect = env.protect_transparent
        for cx, cy in centers:
            xs, ys, wts, _d = special.disk(cx, cy, env.radius, lut, w, h)
            keep = island_keep(env, cx, cy, xs, ys)
            if protect:
                keep &= opaque_keep(view, xs, ys)
            xs, ys, wts = xs[keep], ys[keep], wts[keep]
            if len(xs) == 0:
                continue
            keep_fn = self._keep_fn(env, view, cx, cy)
            blur = special.wet_blur_radius(env.radius, wetness)
            special.wet_soften(view, cx, cy, env.radius, blur, wetness * special.WET_MIX,
                               keep=keep_fn, keep_alpha=protect)
            dst = view[ys, xs]
            under, coverage = special.wet_under(dst, wts)
            view[ys, xs] = special.wet_deposit(dst, load, wts * env.opacity, wetness, keep_alpha=protect)
            load = special.wet_load(load, under, coverage, brush, wetness, refill)
            if bleed > 0.0:     # the fresh paint runs past the edge
                special.wet_soften(view, cx, cy, special.wet_bleed_radius(env.radius, bleed), blur,
                                   bleed * wetness * special.WET_BLEED, keep=keep_fn, keep_alpha=protect)
        env.state['watercolor_load'] = load
        commit(env, flat)
        env.mark_painted()

    @staticmethod
    def _keep_fn(env, view, cx, cy):
        def keep(xs, ys):
            mask = island_keep(env, cx, cy, xs, ys)
            if env.protect_transparent:
                mask &= opaque_keep(view, xs, ys)
            return mask
        return keep
