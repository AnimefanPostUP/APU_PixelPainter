"""HUDs of the sub-modes at the cursor: the strength (Shift+E) rings and the text HUD of the
color pick (E) / strength, and the Ctrl eyedropper preview.
"""

import colorsys
import math

import blf
import gpu

from ..core.state import SETTINGS
from .gpu_prims import (draw_precision_pixel_guide, draw_sector, draw_uniform, draw_wide_circle_outline,
                        overlay_state)

CURSOR_RADIUS = 38           # the circle at the sub-mode's start (and the Ctrl preview)
ARC_RADIUS = 156.0           # the Strength (left) / Modifier (right) arcs: their middle ...
ARC_THICKNESS = 8.0          # ... their width ...
ARC_SPAN = math.radians(50.0)   # ... and their length
ALPHA_RADIUS = 24.0          # the Alpha disc in the middle
ARC_BACK, ARC_BACK_HOT = (0.26, 0.26, 0.26, 0.55), (0.34, 0.34, 0.34, 0.70)
STRENGTH_FILL = (0.95, 0.84, 0.22, 0.95)
MODIFIER_FILL = (0.66, 0.44, 0.92, 0.95)
ALPHA_BACK, ALPHA_BACK_HOT = (0.14, 0.14, 0.14, 0.72), (0.2, 0.2, 0.2, 0.85)
ALPHA_FILL = (0.2, 0.9, 0.95, 0.92)
OUTLINE = (0.0, 0.0, 0.0, 0.85)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

def _draw_ring_sector(cx, cy, inner_r, outer_r, a0, a1, rgba, steps=28):
    """An annulus sector between the angles ``a0`` .. ``a1`` (radians)."""
    if a1 < a0:
        a0, a1 = a1, a0
    steps = max(2, int(steps))
    tris = []
    for i in range(steps):
        aa = a0 + (a1 - a0) * i / steps
        ab = a0 + (a1 - a0) * (i + 1) / steps
        i0 = (cx + inner_r * math.cos(aa), cy + inner_r * math.sin(aa))
        o0 = (cx + outer_r * math.cos(aa), cy + outer_r * math.sin(aa))
        i1 = (cx + inner_r * math.cos(ab), cy + inner_r * math.sin(ab))
        o1 = (cx + outer_r * math.cos(ab), cy + outer_r * math.sin(ab))
        tris += [i0, o0, o1, i0, o1, i1]
    draw_uniform('TRIS', tris, rgba)


def _draw_rounded_arc_bar(cx, cy, mid_r, thickness, center_a, span_a, value, bg_rgba, fill_rgba,
                          invert_fill=False):
    """A rounded arc bar filled to ``value`` (0..1) from its start: ``a0`` -- or ``a1`` with
    ``invert_fill``."""
    a0, a1 = center_a - span_a * 0.5, center_a + span_a * 0.5
    inner_r = max(1.0, mid_r - thickness * 0.5)
    outer_r = inner_r + thickness
    cap_r = thickness * 0.5
    cap = lambda a, rgba: draw_sector(cx + mid_r * math.cos(a), cy + mid_r * math.sin(a), cap_r, rgba)

    _draw_ring_sector(cx, cy, inner_r, outer_r, a0, a1, bg_rgba)
    cap(a0, bg_rgba)
    cap(a1, bg_rgba)
    t = max(0.0, min(1.0, value))
    if t > 0.0:
        start = a1 if invert_fill else a0
        end = start + (a0 - a1 if invert_fill else a1 - a0) * t
        _draw_ring_sector(cx, cy, inner_r, outer_r, start, end, fill_rgba)
        cap(start, fill_rgba)
        cap(end, fill_rgba)


def _draw_text(text, x, y, rgb):
    blf.color(0, *rgb, 1.0)
    blf.position(0, x, y, 0)
    blf.draw(0, text)


# ---------------------------------------------------------------------------
# Strength (Shift+E)
# ---------------------------------------------------------------------------

def _strength_values(context, state):
    """``(button, strength, modifier, alpha)`` being edited: the values of the button the
    strength sub-mode edits, for the active tool (as the sub-mode reads / writes them)."""
    button = state.get('sub_edit_button', 'LMB')
    try:
        mode = context.window_manager.pixel_painter_mode
        return (button, SETTINGS.get_tool_strength(context, mode, button=button),
                SETTINGS.get_tool_modifier(context, mode, button=button),
                SETTINGS.get_tool_alpha(context, mode, button=button))
    except Exception:
        return button, 1.0, 0.5, 1.0


def _draw_strength_rings(context, state):
    """At the sub-mode's start: the left arc = strength, the right arc = modifier, the disc
    in the middle = alpha (each lighter while the pointer is over it), with their labels."""
    rx, ry = state.get('sub_start_region_x'), state.get('sub_start_region_y')
    if rx is None or ry is None:
        return
    _button, strength, modifier, alpha = _strength_values(context, state)
    hover = state.get('sub_strength_hover_target')
    with overlay_state():
        _draw_rounded_arc_bar(rx, ry, ARC_RADIUS, ARC_THICKNESS, math.pi, ARC_SPAN, strength,
                              ARC_BACK_HOT if hover == 'STRENGTH' else ARC_BACK, STRENGTH_FILL, invert_fill=True)
        _draw_rounded_arc_bar(rx, ry, ARC_RADIUS, ARC_THICKNESS, 0.0, ARC_SPAN, modifier,
                              ARC_BACK_HOT if hover == 'MODIFIER' else ARC_BACK, MODIFIER_FILL)
        draw_sector(rx, ry, ALPHA_RADIUS, ALPHA_BACK_HOT if hover == 'ALPHA' else ALPHA_BACK)
        draw_sector(rx, ry, max(2.0, (ALPHA_RADIUS - 2.0) * alpha), ALPHA_FILL)
        draw_wide_circle_outline(rx, ry, ALPHA_RADIUS, OUTLINE, width=1.4, steps=42)
        draw_wide_circle_outline(rx, ry, ARC_RADIUS + ARC_THICKNESS * 0.9, (0.0, 0.0, 0.0, 0.35), width=1.2,
                                 steps=72)

    blf.size(0, 12)
    left, right = f"Strength  {strength * 100:.0f}%", f"Modifier  {modifier * 100:.0f}%"
    center = f"Alpha  {alpha * 100:.0f}%"
    lw, lh = blf.dimensions(0, left)
    _rw, rh = blf.dimensions(0, right)
    cw, ch = blf.dimensions(0, center)
    _draw_text(left, rx - ARC_RADIUS - lw - 14, ry - lh * 0.5, (1.0, 0.95, 0.5))
    _draw_text(right, rx + ARC_RADIUS + 14, ry - rh * 0.5, (0.86, 0.76, 0.98))
    _draw_text(center, rx - cw * 0.5, ry - ALPHA_RADIUS - ch - 8, (0.55, 0.97, 1.0))

    with overlay_state():
        draw_wide_circle_outline(rx, ry, CURSOR_RADIUS, OUTLINE)
    gpu.state.line_width_set(1.0)


def _draw_fake_cursor(state):
    """A circle-only stand-in cursor at the tracked sub-mode position."""
    x, y = state.get('sub_fake_cursor_x'), state.get('sub_fake_cursor_y')
    if x is None or y is None:
        x, y = state.get('sub_last_x'), state.get('sub_last_y')
    if x is None or y is None:
        return
    with overlay_state():
        draw_wide_circle_outline(x, y, 6.0, (0.0, 0.0, 0.0, 0.92), width=2.5, steps=24)
        draw_wide_circle_outline(x, y, 4.5, (1.0, 1.0, 1.0, 0.95), width=1.4, steps=24)
    gpu.state.line_width_set(1.0)


# ---------------------------------------------------------------------------
# Sub-mode HUD
# ---------------------------------------------------------------------------

def _hud_lines(context, state, sub):
    """The HUD's ``(values, help)`` lines for the sub-mode ``sub`` (None: no HUD)."""
    if sub == 'STRENGTH':
        button, strength, modifier, alpha = _strength_values(context, state)
        return (f"[{button}]  Strength  {strength * 100:.1f}%    Alpha  {alpha * 100:.1f}%    "
                f"Modifier  {modifier * 100:.1f}%",
                "Left arc Strength + right arc Modifier: mouse height   Center Alpha: scroll   "
                "E toggle LMB/RMB   LMB apply   RMB cancel")
    if sub == 'COLOR_PICK':
        brush = context.tool_settings.image_paint.brush
        target = state.get('sub_color_target') or 'PRIMARY'
        if brush and target == 'SECONDARY':
            r, g, b = brush.secondary_color[:3]
        else:
            r, g, b = (brush.color if brush else (0, 0, 0))[:3]
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        return (f"Target {target}   H {h:.3f}   S {s:.3f}   V {v:.3f}",
                "Move: pick   Shift: slow mouse   Click: apply   Bars: click / drag   "
                "Wheel: other channel (over a bar: that bar)   E toggle target   RMB / Esc cancel")
    return None


def draw_sub_mode_overlay(context, state):
    """While a sub-mode is active: a text HUD at the bottom left of the editor (its values and
    keys), and for Strength its rings at the start position. (COLOR_PICK draws its selector
    itself: a UI-kit layer, see subtools.color_pick.)"""
    sub = state.get('sub_mode')
    if not sub:
        return
    if sub == 'STRENGTH':
        _draw_strength_rings(context, state)
        _draw_fake_cursor(state)
    area = context.area
    if not area or not any(r.type == 'WINDOW' for r in area.regions):
        return
    try:
        lines = _hud_lines(context, state, sub)
    except Exception:
        return
    if lines is None:
        return
    values, keys = lines
    blf.size(0, 17)
    pad_x, pad_y = 14, 8
    w1, h1 = blf.dimensions(0, values)
    w2, h2 = blf.dimensions(0, keys)
    x0, y0 = 20, 20
    x1, y1 = x0 + max(w1, w2) + pad_x * 2, y0 + h1 + h2 + pad_y * 3
    with overlay_state():
        draw_uniform('TRI_FAN', [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], (0.1, 0.1, 0.1, 0.75))
    _draw_text(keys, x0 + pad_x, y0 + pad_y, (1.0, 1.0, 1.0))
    _draw_text(values, x0 + pad_x, y0 + pad_y + h2 + pad_y, (1.0, 0.85, 0.2))


# ---------------------------------------------------------------------------
# Hold-Ctrl eyedropper overlay
# ---------------------------------------------------------------------------

def draw_ctrl_pick_overlay(context, state):
    """The split circle above the cursor while the hold-Ctrl eyedropper is active: bottom
    half primary (left) + secondary (right), top half the image color under the cursor
    (above it, so the sampled pixel stays visible)."""
    if not state.get('ctrl_pick_active'):
        return
    hovered = state.get('ctrl_hovered_color')
    rx, ry = state.get('ctrl_region_x'), state.get('ctrl_region_y')
    if hovered is None or rx is None or ry is None:
        return
    try:
        brush = context.tool_settings.image_paint.brush
        prim = tuple(brush.color[:3]) if brush else (1.0, 1.0, 1.0)
        sec = tuple(brush.secondary_color[:3]) if brush else (0.0, 0.0, 0.0)
    except Exception:
        prim, sec = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)
    cx, cy = rx, ry + 50
    with overlay_state():
        draw_sector(cx, cy, CURSOR_RADIUS, (*prim, 1.0), math.pi, math.pi * 1.5, steps=24)
        draw_sector(cx, cy, CURSOR_RADIUS, (*sec, 1.0), math.pi * 1.5, math.tau, steps=24)
        draw_sector(cx, cy, CURSOR_RADIUS, (*hovered, 1.0), 0.0, math.pi)
    px, py = state.get('current_cx'), state.get('current_cy')
    if px is not None and py is not None:
        draw_precision_pixel_guide(context, px, py, color=(1.0, 1.0, 1.0, 0.95))
    with overlay_state():
        draw_wide_circle_outline(cx, cy, CURSOR_RADIUS, OUTLINE)
    gpu.state.line_width_set(1.0)
