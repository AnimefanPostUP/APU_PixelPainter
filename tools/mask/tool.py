"""MaskTool: the global tool behind the Mask window's selection tools (while state
``mask_picking`` is on) -- it also keeps the mask data fresh.

Selection tools (state ``mask_tool``):

* ``'PICK'`` -- a press toggles the element under the cursor, a drag sets every element it
  passes to that state;
* ``'ADD'`` / ``'REMOVE'`` -- a screen brush (a circle of ``pixel_painter_mask_brush_size``
  region px; ``[`` / ``]`` resize it) turning the faces under it on / off (:mod:`.brush`).

(The third way, Blender's Edit Mode, is ``ui/operators/mask.py``'s modal operator.)
Everything goes through :func:`.target.current`: the paint mask, or the active layer's
model mask while Edit Mask is on for it. A press .. release is one undo step.
"""


from ...core.framework import Shortcut, ToolFrame
from ...core.view3d import elements
from ...overlays import element_outline
from ...overlays.cursor import draw_pick_cursor
from ...utils.blender_utils import redraw_editors
from .. import pickers
from . import brush
from . import target as mask_target
from .data import active, element_at, is_chosen, refresh
from .overlay import draw_edit_frame, draw_hint


# ---------------------------------------------------------------------------
# Picking tool
# ---------------------------------------------------------------------------

HOVER_COLOR = (1.0, 0.55, 0.15, 1.0)   # the edit frame's orange (ui/viewport_frame.MASK_EDIT_COLOR)
ADD_COLOR = (0.45, 0.90, 0.45, 1.0)
REMOVE_COLOR = (1.0, 0.35, 0.35, 1.0)
TOOLS = ('PICK', 'ADD', 'REMOVE')
HINTS = {
    'PICK': "Mask: tap islands / parts to toggle them  ·  Esc: done",
    'ADD': "Mask: paint faces on  ·  [ / ]: size  ·  Esc: done",
    'REMOVE': "Mask: paint faces off  ·  [ / ]: size  ·  Esc: done",
}
SIZE_STEP = 1.15        # [ / ] scale the brush circle by this


def _picking(state):
    return bool(state.get('mask_picking'))


def tool_of(state):
    """The selection tool in use (None: none)."""
    if not _picking(state):
        return None
    tool = state.get('mask_tool') or 'PICK'
    return tool if tool in TOOLS else 'PICK'


def _source(wm):
    source = getattr(wm, 'pixel_painter_mask_source', 'UV_ISLAND')
    return source if source in elements.SOURCES else None


def update_hover(ctx):
    """Outline the element under the cursor (the mask's source; not for single faces); True
    when it changed."""
    source = _source(ctx.wm)
    emap = None
    if source is not None and tool_of(ctx.state) == 'PICK':
        try:
            emap = elements.element_map(ctx.context, ctx.image, source)
        except Exception:
            import traceback
            traceback.print_exc()
    label = elements.label_under(ctx, emap) if emap is not None else None
    return element_outline.set_hover('MASK', _picking, emap, label, HOVER_COLOR)


def release(state):
    """Stop the selection tools (also when another canvas picker starts, tools/pickers.py)."""
    state['mask_picking'] = False
    state['mask_pick_value'] = None
    state['mask_brush_last'] = None
    element_outline.clear('MASK')


pickers.register('MASK', release)


def set_tool(state, context, tool):
    """Start the selection tool ``tool`` (``'PICK'`` / ``'ADD'`` / ``'REMOVE'``), or stop
    (None). Starting stops the other canvas pickers and -- editing the paint mask -- turns
    the mask on."""
    if tool not in TOOLS:
        release(state)
    else:
        pickers.claim(state, 'MASK')
        state['mask_picking'] = True
        state['mask_tool'] = tool
        state['mask_pick_value'] = None
        state['mask_brush_last'] = None
        wm = context.window_manager
        if not active(wm) and mask_target.current(context) is mask_target.PAINT:
            wm.pixel_painter_mask_enabled = True
    redraw_editors(context)


def set_picking(state, context, on):
    """Start / stop choosing elements by tapping them (the *Pick* tool)."""
    set_tool(state, context, 'PICK' if on else None)


class MaskTool(ToolFrame):
    """Global tool: the mask's selection tools on the canvas, keeps the mask data fresh."""

    label = "Mask"
    is_global = True
    priority = 150              # after the pen bar (its buttons win), before tool shortcuts

    state_defaults = {
        'mask_picking': False,     # a selection tool runs (canvas presses edit the mask)
        'mask_tool': 'PICK',       # which one: 'PICK' / 'ADD' / 'REMOVE'
        'mask_pick_value': None,   # True / False while a pick drag sets elements to it
        'mask_brush_last': None,   # region point of the brush while it is dragged
    }

    def __init__(self):
        super().__init__()
        self._target = None     # what the running press .. release edits

    def on_register(self):
        self.bind(Shortcut('LEFTMOUSE'), self._press)
        self.bind(Shortcut('LEFTMOUSE', 'RELEASE'), self._release)
        self.bind(Shortcut(('ESC', 'RIGHTMOUSE')), self._stop)
        self.bind(Shortcut(('LEFT_BRACKET', 'RIGHT_BRACKET')), self._resize)

    def holds_mouse(self, ctx):
        return _picking(ctx.state)     # secondary tool while editing the mask

    def on_interrupt(self, ctx):
        self._finish(ctx)

    def on_session_end(self, ctx):
        self._finish(ctx)
        release(ctx.state)

    # ---- one press .. release ----

    def _begin(self, ctx):
        self._target = mask_target.current(ctx.context)
        self._target.begin(ctx.context)
        return self._target

    def _finish(self, ctx):
        ctx.state['mask_pick_value'] = None
        ctx.state['mask_brush_last'] = None
        target, self._target = self._target, None
        if target is not None:
            try:
                target.end(ctx.context)
            except Exception:
                import traceback
                traceback.print_exc()

    def _pick(self, ctx, value=None):
        """Toggle (``value`` None) or set the element under the cursor; returns its new state."""
        target = self._target or mask_target.current(ctx.context)
        mask_data = refresh(ctx.context, ctx.image, force=value is None)
        element = element_at(mask_data, *ctx.cursor)
        if element is None:
            return None
        chosen = is_chosen(element, target.selection(ctx.context))
        wanted = (not chosen) if value is None else value
        if wanted != chosen:
            target.change(ctx.context, element.obj, element.faces, wanted)
            redraw_editors(ctx.context)
        return wanted

    def _paint(self, ctx, point):
        """The brush at ``point`` (region px) and on the way from its last point."""
        target = self._target or mask_target.current(ctx.context)
        on = tool_of(ctx.state) == 'ADD'
        radius = float(brush.size(ctx.wm))
        mask_data = refresh(ctx.context, ctx.image)
        hits = {}
        for p in brush_points(ctx.state.get('mask_brush_last'), point, radius):
            for obj, faces in brush.faces_under(ctx, mask_data, p, radius).items():
                hits.setdefault(obj, set()).update(int(f) for f in faces)
        ctx.state['mask_brush_last'] = tuple(point)
        if any(hits.values()):
            target.change_many(ctx.context, hits, on)      # one redraw of a model mask per move
            redraw_editors(ctx.context)

    def _press(self, ctx, event):
        tool = tool_of(ctx.state)
        if tool is None:
            return False
        self._begin(ctx)
        if tool == 'PICK':
            ctx.state['mask_pick_value'] = self._pick(ctx)
        else:
            point = ctx.mouse_region(event)
            if point is not None:
                self._paint(ctx, point)
        return True

    def _release(self, ctx, event):
        if not _picking(ctx.state):
            return False
        self._finish(ctx)
        return True

    def _stop(self, ctx, event):
        if not _picking(ctx.state) or not event.is_press:
            return False
        self._finish(ctx)
        set_tool(ctx.state, ctx.context, None)
        return True

    def _resize(self, ctx, event):
        if tool_of(ctx.state) not in ('ADD', 'REMOVE') or not event.is_press:
            return False
        old = brush.size(ctx.wm)
        if event.type == 'RIGHT_BRACKET':
            brush.set_size(ctx.wm, max(old * SIZE_STEP, old + 1))
        else:
            brush.set_size(ctx.wm, min(old / SIZE_STEP, old - 1))
        ctx.redraw()
        return True

    def on_event(self, ctx, event):
        if event.type != 'MOUSEMOVE':
            return
        picking = _picking(ctx.state)
        if picking:
            mask_target.update_view(ctx.context)
            if update_hover(ctx):
                ctx.redraw()
        tool = tool_of(ctx.state)
        if tool == 'PICK' and ctx.state.get('mask_pick_value') is not None:
            self._pick(ctx, ctx.state['mask_pick_value'])
            event.consume()
        elif tool in ('ADD', 'REMOVE') and self._target is not None:
            point = ctx.mouse_region(event)
            if point is not None:
                self._paint(ctx, point)
            event.consume()
        elif picking or active(ctx.wm):
            refresh(ctx.context, ctx.image)
        if tool in ('ADD', 'REMOVE'):
            ctx.redraw()        # the circle follows the mouse

    def draw_overlay(self, ctx):
        # The shading itself is drawn by the core under all tool overlays (draw_2d / draw_3d).
        tool = tool_of(ctx.state)
        if tool is None:
            return
        if tool == 'PICK':
            draw_pick_cursor(ctx.context, ctx.state, HOVER_COLOR)   # its own cursor (secondary tool)
        else:
            brush.draw_circle(ctx.state.get('mouse_region'), float(brush.size(ctx.wm)),
                              ADD_COLOR if tool == 'ADD' else REMOVE_COLOR)
        draw_edit_frame(ctx.context)
        if not getattr(ctx.wm, 'pixel_painter_pen_bar', False):
            draw_hint(ctx.context, HINTS[tool])


def brush_points(last, point, radius):
    """Where the brush is applied for a move from ``last`` to ``point``: spaced by half its
    radius, so a fast drag leaves no gaps."""
    from .geometry import stroke_points
    return stroke_points(last, point, max(1.0, radius * 0.5))
