"""WeightedBrushTool: base of brushes whose footprint has per-pixel weights (falloff).
"""

import numpy as np

from ...paint import native_paths as native_paint
from ...utils import pixel_io
from ..stroke import BrushTool
from .common import paint_pixels


def _restore(img, pixels, snapshot):
    """``pixels`` of the image's (working) buffer back to the snapshot's values."""
    if snapshot is None:
        return
    w, h = img.size
    xy = np.asarray(list(pixels), dtype=np.int64).reshape(-1, 2)
    inside = (xy[:, 0] >= 0) & (xy[:, 0] < w) & (xy[:, 1] >= 0) & (xy[:, 1] < h)
    base = ((xy[inside, 1] * w + xy[inside, 0]) * 4)[:, None] + np.arange(4)
    arr = pixel_io.buffer(img)
    arr[base] = snapshot.reshape(-1)[base]
    if not pixel_io.in_stroke(img):
        pixel_io.write(img, arr)


class WeightedBrushTool(BrushTool):
    """Brush whose footprint has per-pixel weights (falloff).

    Subclasses implement :meth:`sample`. Overlapping samples keep the max
    weight; in 'Pixel' spacing the weight map lives for the whole stroke and is
    re-applied onto the pre-stroke snapshot, so revisiting pixels never
    over-darkens them.
    """

    outline_shape = 'CIRCLE'
    line_tip_shape = 'FALLOFF'

    def sample(self, env, x, y, falloff, curve_sampler):
        """Return ``(pixels, weights)`` for one stamp at ``(x, y)``."""
        raise NotImplementedError

    def uses_stroke_snapshot(self, env):
        # Constant spacing repaints the stroke onto the pre-stroke snapshot.
        return env.constant

    def rewrites_stroke(self, env):
        # Constant spacing re-applies the whole stroke's weight map every step.
        return env.constant

    def native_draw(self, env, falloff, curve_sampler):
        """C# version of :meth:`on_draw` (paint/native_paths.py); False = not handled."""
        return native_paint.paint_weighted(env, falloff, curve_sampler)

    def on_draw(self, env):
        falloff, curve_sampler = env.falloff(self.falloff_property)
        if native_paint.usable(env) and self.native_draw(env, falloff, curve_sampler):
            env.mark_painted()
            return
        pixel_spacing = env.constant
        weights = env.state['stroke_weight_map'] if pixel_spacing else {}
        rose = {}     # the pixels whose (stroke) weight rose in this step
        for (sx, sy) in env.interpolation_steps():
            px_list, pw_list = env.expand(sx, sy, *self.sample(env, sx, sy, falloff, curve_sampler))
            for px, w in zip(px_list, pw_list):
                if w > weights.get(px, 0.0):
                    weights[px] = w
                    rose[px] = w
        if rose:
            if pixel_spacing:
                # Constant: those pixels start from the pre-stroke snapshot again (the others
                # already show their final weight -- and keep the color of the stamp that gave
                # it: the stroke modifiers vary it per stamp), like the native path.
                _restore(env.img, rose.keys(), env.state['stroke_back_buffer'])
            paint_pixels(env, list(rose.keys()), weights=list(rose.values()))
        env.mark_painted()
