"""Actions of the Brushes window and the Brush Edit window (custom brushes,
``brushes/service.py``)."""

from ....brushes import service as brush_service
from ....model import custom_brushes as cb


class CustomBrushActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

    @staticmethod
    def cb():
        return brush_service.service()

    def _cb_select(self, tool_id):
        self.select_tool(tool_id)

    # ---- the brushes ----------------------------------------------------------------

    def cb_brushes(self):
        """The custom brushes, in the library's order."""
        return list(self.cb().library.brushes)

    def cb_brush(self, brush_id):
        return self.cb().library.get(brush_id)

    def cb_current(self):
        """``(custom brush or None, tool id)`` of the current brush."""
        return self.cb().current(self._c().context)

    def cb_current_id(self):
        return self.cb().current_id(self._c().context)

    def cb_is_custom(self):
        return self.cb().active_brush() is not None

    def cb_tool_brushes(self):
        """Every tool usable as a brush (the tool ring's and the Special window's)."""
        return [t for t in self.registry if cb.traits_of(t).stroke]

    def cb_label(self, brush_id=None):
        brush_id = self.cb_current_id() if brush_id is None else brush_id
        brush = self.cb_brush(brush_id)
        if brush is not None:
            return brush.name
        return self.registry.get(brush_id).label

    def cb_tool_label(self, tool_id=None):
        tool_id = self.cb_current()[1] if tool_id is None else tool_id
        return self.registry.get(tool_id).label

    def cb_activate(self, brush_id):
        """Tap a brush: make it the current one (a custom brush: its tool and values)."""
        ctx = self._c()
        self.cb().activate(ctx.context, brush_id, self._cb_select)
        ctx.apply_tool_settings()

    def cb_create(self):
        """Save as Preset: the current brush with all its values as a new custom brush."""
        ctx = self._c()
        tool_id = self.cb_current()[1]
        if not cb.traits_of(self.registry.get(tool_id)).stroke:
            return None
        brush = self.cb().create_from_current(ctx.context, self._cb_select)
        ctx.apply_tool_settings()
        return brush

    def cb_delete(self, brush_id):
        ctx = self._c()
        from ....brushes import icon_mode
        if icon_mode.brush_id() == brush_id:
            icon_mode.stop(ctx.context)
        self.cb().delete(ctx.context, brush_id)
        ctx.apply_tool_settings()

    def cb_move(self, brush_id, step):
        self.cb().move(brush_id, step)

    def cb_rename(self, name):
        brush = self.cb().active_brush()
        if brush is not None:
            self.cb().rename(brush.id, name)

    def cb_name(self):
        return self.cb_label()

    # ---- settings of the current brush ------------------------------------------------

    def cb_keys(self, page=None):
        return self.cb().keys(self._c().context, page)

    def cb_has(self, key):
        return self.cb().has(self._c().context, key)

    def cb_value(self, key):
        try:
            return self.cb().value(self._c().context, key)
        except Exception:
            return None

    def cb_set_value(self, key, value, write=False):
        ctx = self._c()
        self.cb().set_value(ctx.context, key, value, write=write)
        ctx.apply_tool_settings()

    def cb_end_edit(self):
        """A slider was released: write what changed."""
        self.cb().flush()

    def cb_global(self, key):
        try:
            return self.cb().is_global(self._c().context, key)
        except Exception:
            return False

    def cb_can_global(self, key):
        try:
            return self.cb().can_toggle_global(self._c().context, key)
        except Exception:
            return False

    def cb_toggle_global(self, key):
        ctx = self._c()
        self.cb().toggle_global(ctx.context, key)
        ctx.apply_tool_settings()

    def cb_changed(self):
        try:
            return self.cb().changed(self._c().context)
        except Exception:
            return False

    def cb_key_changed(self, key):
        try:
            return self.cb().key_changed(self._c().context, key)
        except Exception:
            return False

    def cb_save(self):
        self.cb().save(self._c().context)

    def cb_reset(self):
        ctx = self._c()
        self.cb().reset(ctx.context)
        ctx.apply_tool_settings()

    def cb_ignored(self, key):
        return self.cb().is_ignored(self._c().context, key)

    def cb_toggle_ignore(self, key):
        self.cb().toggle_ignore(self._c().context, key)

    # ---- icons ----------------------------------------------------------------------------

    def cb_icon(self, brush_id=None):
        """The icon record of a custom brush (``{'kind': 'tool'}`` for built-in ones)."""
        brush = self.cb_brush(self.cb_current_id() if brush_id is None else brush_id)
        return dict(brush.icon) if brush is not None else {'kind': 'tool'}

    def cb_set_icon_kind(self, kind):
        brush = self.cb().active_brush()
        if brush is None:
            return
        icon = dict(brush.icon)
        icon['kind'] = kind
        self.cb().set_icon(brush.id, icon)

    def cb_set_blender_icon(self, name):
        brush = self.cb().active_brush()
        if brush is not None:
            self.cb().set_icon(brush.id, {**brush.icon, 'kind': 'blender', 'name': name})

    def cb_pixels(self, brush_id=None):
        """The pixel icon of a custom brush (a copy decoded from its record), or None."""
        brush = self.cb_brush(self.cb_current_id() if brush_id is None else brush_id)
        if brush is None:
            return None
        cache = self.__dict__.setdefault('_cb_pixel_cache', {})
        key = (brush.id, brush.revision)
        icon = cache.get(brush.id)
        if icon is None or icon[0] != key:
            data = brush.icon.get('data')
            icon = cache[brush.id] = (key, cb.PixelIcon.decode(data) if data else cb.PixelIcon())
        return icon[1]

    def cb_store_pixels(self, pixels, write=True):
        """Store an edited pixel icon in the active custom brush (shown as its icon)."""
        brush = self.cb().active_brush()
        if brush is None:
            return
        self.cb().set_icon(brush.id, {**brush.icon, 'kind': 'pixels', 'data': pixels.encode()}, write=write)
        cache = self.__dict__.setdefault('_cb_pixel_cache', {})
        cache[brush.id] = ((brush.id, brush.revision), pixels)
        from ....brushes import icon_mode
        icon_mode.load(brush.id, pixels)      # drawn in the Image Editor right now: show it there too

    def cb_flush(self):
        self.cb().flush()

    # ---- the icon's hue / saturation / brightness -----------------------------------------

    def cb_icon_adjust(self, key):
        return dict(zip((k for k, _l, _r in cb.ICON_ADJUSTMENTS), cb.icon_adjustment(self.cb_icon())))[key]

    def cb_set_icon_adjust(self, key, value):
        brush = self.cb().active_brush()
        if brush is not None:
            self.cb().set_icon_adjustment(brush.id, key, value)

    # ---- a pixel icon from the tool's icon -----------------------------------------------

    def _tool_icon_path(self, tool_id):
        from ....ui.icons.tool_icons import ICONS    # late import: ui.icons imports the tool catalog
        return ICONS.path(tool_id) if self.registry.get(tool_id).icon else None

    def cb_has_tool_icon(self):
        brush = self.cb().active_brush()
        return brush is not None and self._tool_icon_path(brush.tool) is not None

    def cb_pixels_from_tool(self):
        """The base tool's icon image, scaled to the pixel icon (nearest), as the brush's
        pixel icon -- to recolor or draw on."""
        import bpy
        import numpy as np
        brush = self.cb().active_brush()
        path = self._tool_icon_path(brush.tool) if brush is not None else None
        if path is None:
            return
        img = bpy.data.images.load(path, check_existing=True)
        w, h = img.size
        if w <= 0 or h <= 0:
            return
        arr = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(arr)
        arr = arr.reshape(h, w, 4)
        n = cb.ICON_SIZE
        rows = (np.arange(n) * h // n).clip(0, h - 1)
        cols = (np.arange(n) * w // n).clip(0, w - 1)
        small = arr[rows][:, cols]
        data = (np.clip(small, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).tobytes()
        self.cb_store_pixels(cb.PixelIcon(data))

    # ---- icon draw mode (brushes/icon_mode.py) ------------------------------------------

    def cb_icon_mode(self):
        """The custom brush whose icon is being drawn with the tools, or None."""
        from ....brushes import icon_mode
        return self.cb_brush(icon_mode.brush_id()) if icon_mode.active() else None

    def cb_toggle_icon_mode(self):
        """Draw with Tools: start drawing the current custom brush's icon -- or Done."""
        from ....brushes import icon_mode
        ctx = self._c()
        if icon_mode.active():
            icon_mode.stop(ctx.context)
            ctx.state['pen_brushedit_icon_status'] = None
            return
        brush = self.cb().active_brush()
        if brush is None:
            return
        message = icon_mode.start(ctx.context, brush.id, self.cb_pixels(brush.id))
        ctx.state['pen_brushedit_icon_status'] = message
        if message is None:
            self.cb().set_icon(brush.id, {**brush.icon, 'kind': 'pixels'})

    def cb_icon_status(self):
        return self._c().state.get('pen_brushedit_icon_status')

    def cb_in_image_editor(self):
        """The pen UI runs in an Image Editor (Draw with Tools works only there)."""
        space = getattr(self._c().context, 'space_data', None)
        return getattr(space, 'type', None) == 'IMAGE_EDITOR'
