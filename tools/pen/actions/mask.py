"""Paint mask actions of the Mask window (picking, source, invert, grow, clear).
"""

import traceback

import bpy

from ...mask import brush as mask_brush
from ...mask import target as mask_target
from ...mask import tool as mask_tool


SOURCE_CYCLE = ('UV_ISLAND', 'MESH_PART', 'SHARP')
MASK_SOURCE_CYCLE = SOURCE_CYCLE + ('FACE',)       # the mask also chooses single faces


def next_source(source, cycle=SOURCE_CYCLE):
    """The source a tap on the source arc switches to: UV Islands -> Mesh Parts ->
    Sharp Areas (-> Faces, the Mask window) -> UV Islands (the Mask and Extras windows)."""
    try:
        return cycle[(cycle.index(source) + 1) % len(cycle)]
    except ValueError:
        return cycle[0]


class MaskActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

    # ---- paint mask (tools/mask/) ---------------------------------------------------

    def mask_enabled(self):
        return bool(self.wm_get('mask_enabled', False))

    def toggle_mask(self):
        on = not self.mask_enabled()
        self.wm_set('mask_enabled', on)
        if not on and self.mask_picking():
            mask_tool.set_picking(self._c().state, self._c().context, False)

    def mask_source(self):
        return self.wm_get('mask_source', 'UV_ISLAND')

    def toggle_mask_source(self):
        self.wm_set('mask_source', next_source(self.mask_source(), MASK_SOURCE_CYCLE))

    # ---- what the window edits: the paint mask, or the active layer's model mask ----

    def mask_target(self):
        try:
            return mask_target.current(self._c().context)
        except Exception:
            traceback.print_exc()
            return mask_target.PAINT

    def mask_target_is_layer(self):
        return self.mask_target().kind == 'LAYER'

    def mask_target_label(self):
        return self.mask_target().label()

    def mask_inverted(self):
        return bool(self.mask_target().inverted(self._c().context))

    def toggle_mask_invert(self):
        target = self.mask_target()
        target.set_inverted(self._c().context, not target.inverted(self._c().context))

    def mask_grow(self):
        return int(self.mask_target().grow(self._c().context))

    def set_mask_grow(self, value):
        self.mask_target().set_grow(self._c().context, int(round(value)))

    def mask_grow_range(self):
        if self.mask_target_is_layer():
            from ....model.layer_stack import MAX_MODEL_GROW
            return 0, MAX_MODEL_GROW
        return tuple(self.wm_range('mask_grow')[:2])

    # ---- selection tools ----

    def mask_picking(self):
        return bool(self._c().state.get('mask_picking'))

    def mask_tool(self):
        """The selection tool in use: 'PICK' / 'ADD' / 'REMOVE', or None."""
        return mask_tool.tool_of(self._c().state)

    def toggle_mask_tool(self, tool):
        ctx = self._c()
        mask_tool.set_tool(ctx.state, ctx.context, None if self.mask_tool() == tool else tool)

    def toggle_mask_pick(self):
        self.toggle_mask_tool('PICK')

    def mask_brush_size(self):
        return mask_brush.size(self._c().context.window_manager)

    def set_mask_brush_size(self, value):
        mask_brush.set_size(self._c().context.window_manager, value)

    def mask_editmode_running(self):
        from ...mask import editmode
        return editmode.running()

    def start_mask_editmode(self):
        """Choose the faces in Blender's Edit Mode (Finish / Cancel on the viewport)."""
        from ...mask import editmode
        ctx = self._c()
        mask_tool.set_tool(ctx.state, ctx.context, None)
        self._run_deferred(lambda: editmode.start(bpy.context))

    def clear_mask(self):
        self.mask_target().clear(self._c().context)

    def save_image(self):
        """Save the painted image (how: settings > Pen > Save Image, ui/operators/image_save.py)."""
        self._run_deferred(lambda: bpy.ops.image.pixel_painter_save_image())

    def image_unsaved(self):
        """The shown texture -- or one of its layer / mask images -- has changes that are not
        saved / packed yet."""
        from ....layers import service as layers
        from ....utils import blender_utils
        try:
            image = blender_utils.get_display_image(self._c().context)
            if image is None:
                return False
            image = layers.target_for(image)
            return bool(image.is_dirty or layers.bundle_unsaved(image))
        except Exception:
            return False

    def undo(self):
        self._run_deferred(lambda: self._history_step(bpy.ops.ed.undo))

    def redo(self):
        self._run_deferred(lambda: self._history_step(bpy.ops.ed.redo))

    @staticmethod
    def _history_step(op):
        """Undo / Redo: a layer slider's waiting undo step is recorded first (so Undo takes
        back exactly that change)."""
        from ....layers import service as layers
        try:
            layers.flush_pending_undo()
        except Exception:
            traceback.print_exc()
        op()

    def _run_deferred(self, fn):
        """Call ``fn`` (an operator call) on the next tick, outside the modal event handler."""
        ctx = self._c()
        window, area, region = ctx.context.window, ctx.area, ctx.region

        def _run():
            try:
                with bpy.context.temp_override(window=window, area=area, region=region):
                    fn()
            except Exception:
                traceback.print_exc()
            return None

        bpy.app.timers.register(_run, first_interval=0.0)
