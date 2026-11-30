"""Outline and visual overlay primitives separated from paint core logic."""

import math
import time


from ..core.state import declare as declare_state
from ..ui.kit import anim
from ..utils import blender_utils
from .gpu_prims import draw_lines, draw_precision_pixel_guide, segments_to_screen_verts


# Brush outline position tween: points (x, y) in pixels.
declare_state({
    'outline_display':    None,   # where the outline is drawn
    'outline_from':       None,   # the tween's start ...
    'outline_to':         None,   # ... and end (the cursor pixel)
    'outline_anim_start': 0.0,
})
TWEEN_SECONDS = 0.018    # the outline glides to a neighbouring pixel in this time ...
JUMP_DISTANCE2 = 4.0     # ... and jumps when the cursor moved farther (squared px)


_segments_key = None
_segments = None


def _outline_segments(tool, state, x, y, radius):
    """``tool.outline_segments``, reused while nothing it depends on changed."""
    global _segments_key, _segments
    key = (tool.tool_id, x, y, radius, state.get('start_position'), state.get('last_shape'))
    if key != _segments_key:
        _segments = tool.outline_segments(state, x, y, radius)
        _segments_key = key
    return _segments


def _tween_position(state, cx, cy):
    """Where to draw the outline for the cursor pixel ``(cx, cy)``: it glides there from where
    it was drawn (a smoothstep), or jumps (cursor moved far, ``outline_immediate``, first draw)."""
    target = (float(cx), float(cy))
    now = time.perf_counter()
    display = state.get('outline_display')
    if state.get('outline_immediate') or display is None:
        state['outline_display'] = state['outline_from'] = state['outline_to'] = target
        state['outline_anim_start'] = now
        return target
    if state.get('outline_to') != target:
        near = (target[0] - display[0]) ** 2 + (target[1] - display[1]) ** 2 < JUMP_DISTANCE2
        state['outline_from'] = display if near else target
        state['outline_to'] = target
        state['outline_anim_start'] = now
    (fx, fy), (tx, ty) = state['outline_from'], state['outline_to']
    t = (now - state.get('outline_anim_start', now)) / TWEEN_SECONDS
    if t < 1.0:
        anim.request_frame()   # the tween still runs: the session timer redraws
    te = anim.ease_in_out(t)
    state['outline_display'] = (fx + (tx - fx) * te, fy + (ty - fy) * te)
    return state['outline_display']


def draw_brush_outline(context, state):
    """Draw the brush outline (tweened to the cursor pixel) and the precision pixel guide."""
    if state.get('sub_mode') or state.get('ctrl_pick_active'):
        return

    cx, cy = state['current_cx'], state['current_cy']
    if cx is None or cy is None:
        state['outline_display'] = state['outline_from'] = state['outline_to'] = None
        return
    cx, cy = _tween_position(state, cx, cy)

    space = context.space_data
    if not space or not space.image:
        return

    from ..tools.catalog import TOOLS

    wm = context.window_manager
    radius = blender_utils.get_brush_image_radius(context)
    tool = TOOLS.get(wm.pixel_painter_mode)
    if not tool.shows_brush_outline:
        return
    w, h = space.image.size
    if w == 0 or h == 0:
        return

    area = context.area
    if not area:
        return
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    if not region:
        return
    v2d = region.view2d

    outline_color = tool.outline_color

    if state.get('outline_immediate'):
        base_ix = round(cx)
        base_iy = round(cy)
        frac_x = 0.0
        frac_y = 0.0
    else:
        base_ix = math.floor(cx)
        base_iy = math.floor(cy)
        frac_x = cx - base_ix
        frac_y = cy - base_iy

    segments = _outline_segments(tool, state, base_ix, base_iy, radius)
    if len(segments) == 0:
        return

    vertices = segments_to_screen_verts(segments, v2d, w, h, offset_x=frac_x, offset_y=frac_y)
    draw_lines(vertices, outline_color)

    draw_precision_pixel_guide(context, state['current_cx'], state['current_cy'])


