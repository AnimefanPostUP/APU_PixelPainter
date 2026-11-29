"""Custom brushes, Blender side: which brush is active and how its settings live on the
WindowManager properties the tools read (``model/custom_brushes.py`` describes them).

* **The current brush** is the active custom brush (``Library.active``) or, without one,
  the selected tool itself (a *built-in brush*, its id is the tool id).
* **Live values.** The painting code reads the tools' own properties, so the current
  brush's values are always *on* them: ``live(key)`` reads them, ``set_value`` /
  ``set_global`` write them. Per kind:

  - ``native`` (size, strength, alpha, modifier per button, jitter, spacing): the tool's
    ``pixel_painter_<TOOL>_<x>`` value and its ``_use_global_<x>`` toggle; a global value
    is the shared ``pixel_painter_radius`` / ``_global_strength`` / ... one;
  - ``tool`` (the falloff type): the tool's falloff property;
  - ``shared`` (Shape hardness / sharpness, the custom curve, blend mode, Alphalock, the
    special brushes' settings): one property for all tools. Built-in brushes always use it;
    a custom brush may keep its *own* value: while it is active its value is written into
    the property and the shared one is kept in ``Library.stash``;
  - ``brush`` (the color shift): only in the custom brush's record.

* **Switching.** Activating a custom brush selects its tool, keeps every property it
  writes in the stash (the tool's own values too) and writes its working values
  (``Brush.settings``). Leaving it (another brush or tool is picked: the manager's select
  listener, :meth:`BrushService.on_tool_picked`) stores the live values back into
  ``Brush.settings`` and restores the stash -- the tool and the shared values are as they
  were. Temporary tool switches (Alt / Shift) are not picks: the brush stays active.
* **Save / Reset.** *Save* stores the live values as the brush's saved values (built-in
  tools: ``Library.builtin``); *Reset* writes them back -- for a setting that uses the
  shared value it sets the shared value -- except the ignored ones.
"""

import traceback

from ..model import custom_brushes as cb
from ..model import falloff as falloff_model
from ..model import spacing as spacing_model
from . import storage

PREFIX = 'pixel_painter_'

# native: key -> (channel, button suffix) of the S / A / M / size channels
CHANNELS = {
    'size': ('size', ''),
    'strength': ('strength', ''), 'strength_rmb': ('strength', '_rmb'),
    'alpha': ('alpha', ''), 'alpha_rmb': ('alpha', '_rmb'),
    'modifier': ('modifier', ''), 'modifier_rmb': ('modifier', '_rmb'),
}
GLOBAL_CHANNEL_PROPS = {'size': 'radius', 'strength': 'global_strength', 'alpha': 'global_alpha',
                        'modifier': 'global_modifier'}
SPACING_SUFFIX = {'spacing_mode': 'spacing', 'spacing_distance': 'spacing_distance',
                  'spacing_interval': 'spacing_interval', 'spacing_constant': spacing_model.CONSTANT_PROP}
# shared settings without their own WindowManager property: the brush's blend mode / curve
BLEND_ACCESS = '@blend'
CURVE_ACCESS = '@curve'
SHARED_PROPS = {'blend': BLEND_ACCESS, 'falloff_curve': CURVE_ACCESS,
                'falloff_hardness': 'pixel_painter_falloff_hardness',
                'falloff_sharpness': 'pixel_painter_falloff_sharpness'}


def _brush(context):
    try:
        return context.tool_settings.image_paint.brush
    except Exception:
        return None


def curve_points(context):
    """The brush falloff curve's anchors ``(x, y, handle_type)`` (None without a brush)."""
    brush = _brush(context)
    mapping = getattr(brush, 'curve', None) if brush is not None else None
    try:
        if mapping is None or not len(mapping.curves):
            return None
        return [(round(p.location[0], 5), round(p.location[1], 5), p.handle_type) for p in mapping.curves[0].points]
    except Exception:
        return None


def set_curve_points(context, points):
    """Replace the brush falloff curve's anchors (``(x, y[, handle_type])``, at least 2)."""
    points = sorted(tuple(p) for p in points or ())
    brush = _brush(context)
    mapping = getattr(brush, 'curve', None) if brush is not None else None
    if len(points) < 2 or mapping is None or not len(mapping.curves):
        return
    try:
        pts = mapping.curves[0].points
        while len(pts) > len(points):
            pts.remove(pts[len(pts) - 1])
        while len(pts) < len(points):
            pts.new(0.5, 0.5)
        for point, p in zip(pts, points):
            point.location = (float(p[0]), float(p[1]))
            point.handle_type = p[2] if len(p) > 2 else 'AUTO'
        mapping.update()
    except Exception:
        traceback.print_exc()


class BrushService:
    """The custom brush logic over a ``registry`` (``tools.registry.ToolRegistry``) and a
    settings service (``utils.settings_service.PixelPainterSettingsService``). ``context``
    arguments are Blender contexts (``window_manager``, ``tool_settings``)."""

    def __init__(self, registry, settings, library=storage.library, save=storage.save):
        self.registry = registry
        self.settings = settings
        self._library = library
        self._save = save
        self._activating = False
        self._dirty = False

    # ---- the library ------------------------------------------------------------------

    @property
    def library(self):
        return self._library()

    def flush(self):
        """Write the library when something changed (slider drags only mark it)."""
        if self._dirty:
            self._dirty = False
            self._save()

    def _changed(self, write=True):
        self._dirty = True
        if write:
            self.flush()

    # ---- the current brush --------------------------------------------------------------

    @staticmethod
    def _wm(context):
        return context.window_manager

    def _mode(self, context):
        return getattr(self._wm(context), 'pixel_painter_mode', self.registry.default_id)

    def active_brush(self):
        """The active custom brush, or None."""
        return self.library.active_brush()

    def current(self, context):
        """``(custom brush or None, tool id)`` of the brush the edit window shows."""
        brush = self.active_brush()
        if brush is not None:
            return brush, brush.tool
        return None, self._mode(context)

    def current_id(self, context):
        brush, tool_id = self.current(context)
        return brush.id if brush is not None else tool_id

    def traits(self, tool_id):
        return cb.traits_of(self.registry.get(tool_id))

    def keys(self, context, page=None):
        """The settings the current brush has (on ``page``), in display order."""
        brush, tool_id = self.current(context)
        return cb.keys_for(self.traits(tool_id), brush is not None, page)

    def has(self, context, key):
        return key in self.keys(context)

    # ---- raw property access (WindowManager names, '@blend', '@curve') -------------------

    def _get(self, context, name):
        if name == BLEND_ACCESS:
            brush = _brush(context)
            return getattr(brush, 'blend', 'MIX') if brush is not None else 'MIX'
        if name == CURVE_ACCESS:
            return curve_points(context)
        return getattr(self._wm(context), name, None)

    def _set(self, context, name, value):
        if value is None:
            return
        try:
            if name == BLEND_ACCESS:
                brush = _brush(context)
                if brush is not None and brush.blend != value:
                    brush.blend = value
            elif name == CURVE_ACCESS:
                if not cb.same_value(curve_points(context), value):
                    set_curve_points(context, value)
            else:
                wm = self._wm(context)
                if hasattr(wm, name):
                    current = getattr(wm, name)
                    if isinstance(current, float):
                        value = float(value)
                    elif isinstance(current, bool):
                        value = bool(value)
                    elif isinstance(current, int):
                        value = int(round(float(value)))
                    if not cb.same_value(current, value):
                        setattr(wm, name, value)
        except Exception:
            traceback.print_exc()

    # ---- property names per kind ---------------------------------------------------------

    @staticmethod
    def flag_prop(tool_id, key):
        """The ``use_global`` toggle of a native setting."""
        spec = cb.setting(key)
        if spec.group == 'spacing':
            return f'{PREFIX}{tool_id}_use_global_spacing'
        if key == 'jitter':
            return f'{PREFIX}{tool_id}_use_global_jitter'
        channel, suffix = CHANNELS[key]
        return f'{PREFIX}{tool_id}_use_global_{channel}{suffix}'

    @staticmethod
    def own_prop(tool_id, key):
        """The tool's own property of a native setting."""
        if key in SPACING_SUFFIX:
            return f'{PREFIX}{tool_id}_{SPACING_SUFFIX[key]}'
        if key == 'jitter':
            return f'{PREFIX}{tool_id}_jitter'
        channel, suffix = CHANNELS[key]
        return f'{PREFIX}{tool_id}_{channel}{suffix}'

    @staticmethod
    def global_prop(key):
        """The shared property of a native setting."""
        if key in SPACING_SUFFIX:
            return f'{PREFIX}{SPACING_SUFFIX[key]}'
        if key == 'jitter':
            return f'{PREFIX}jitter'
        channel, suffix = CHANNELS[key]
        return f'{PREFIX}{GLOBAL_CHANNEL_PROPS[channel]}{suffix}'

    def tool_prop(self, tool_id, key):
        """The property of a ``tool`` setting (the falloff type)."""
        return self.registry.get(tool_id).falloff_property or falloff_model.DEFAULT_FALLOFF_PROPERTY

    @staticmethod
    def shared_prop(key):
        return SHARED_PROPS.get(key, f'{PREFIX}{key}')

    def _native_global(self, context, tool_id, key):
        wm = self._wm(context)
        if cb.setting(key).group == 'spacing' and not getattr(wm, f'{PREFIX}spacing_per_tool', True):
            return True       # Spacing per Tool is off: every tool uses the shared spacing
        return bool(getattr(wm, self.flag_prop(tool_id, key), True))

    # ---- live values ------------------------------------------------------------------------

    def live(self, context, key):
        """``[value, global]`` of the current brush's setting ``key`` as it is now."""
        spec = cb.setting(key)
        brush, tool_id = self.current(context)
        if spec.kind == cb.NATIVE:
            is_global = self._native_global(context, tool_id, key)
            name = self.global_prop(key) if is_global else self.own_prop(tool_id, key)
            return [cb.clean_value(spec, self._get(context, name)), is_global]
        if spec.kind == cb.TOOL:
            return [cb.clean_value(spec, self._get(context, self.tool_prop(tool_id, key))), False]
        if spec.kind == cb.SHARED:
            is_global = True if brush is None else bool(self._entry(brush, key)[1])
            return [cb.clean_value(spec, self._get(context, self.shared_prop(key))), is_global]
        entry = self._entry(brush, key) if brush is not None else [spec.default, False]
        return [cb.clean_value(spec, entry[0]), False]

    def value(self, context, key):
        return self.live(context, key)[0]

    def is_global(self, context, key):
        return self.live(context, key)[1]

    def can_toggle_global(self, context, key):
        """The Global / Own toggle works (built-in brushes: only the native settings;
        the spacing's while Spacing per Tool is on)."""
        spec = cb.setting(key)
        brush, _tool_id = self.current(context)
        if spec.kind == cb.NATIVE:
            if spec.group == 'spacing':
                return bool(getattr(self._wm(context), f'{PREFIX}spacing_per_tool', True))
            return True
        return spec.kind == cb.SHARED and brush is not None

    def set_value(self, context, key, value, write=False):
        """Set the current brush's ``key`` (its own or the shared value, whichever it uses).
        ``write``: also write the library file now (sliders write it when released)."""
        spec = cb.setting(key)
        value = cb.clean_value(spec, value)
        if value is None:
            return
        brush, tool_id = self.current(context)
        if spec.kind == cb.NATIVE:
            self._set_native(context, tool_id, key, value)
        elif spec.kind == cb.TOOL:
            self._set(context, self.tool_prop(tool_id, key), value)
        elif spec.kind == cb.SHARED:
            self._set(context, self.shared_prop(key), value)
        elif brush is not None:
            brush.settings[key] = [value, False]
            self._changed(write)

    def _set_native(self, context, tool_id, key, value):
        svc = self.settings
        if key in CHANNELS:
            channel, suffix = CHANNELS[key]
            setter = getattr(svc, f'set_tool_{channel}')
            if channel == 'size':
                setter(context, tool_id, value)
            else:
                setter(context, tool_id, value, button='RMB' if suffix else 'LMB')
        elif key == 'jitter':
            svc.set_tool_jitter(context, tool_id, value)
        else:
            is_global = self._native_global(context, tool_id, key)
            self._set(context, self.global_prop(key) if is_global else self.own_prop(tool_id, key), value)

    def set_global(self, context, key, use_global, write=True):
        """Switch ``key`` between the shared value and the brush's own."""
        if not self.can_toggle_global(context, key):
            return
        spec = cb.setting(key)
        use_global = bool(use_global)
        brush, tool_id = self.current(context)
        if spec.kind == cb.NATIVE:
            self._set(context, self.flag_prop(tool_id, key), use_global)
            return
        entry = self._entry(brush, key)
        if bool(entry[1]) == use_global:
            return
        name = self.shared_prop(key)
        stash = self.library.stash
        if use_global:
            brush.settings[key] = [cb.clean_value(spec, self._get(context, name)), True]
            if name in stash:
                self._set(context, name, stash.pop(name))
        else:
            shared = self._get(context, name)
            stash.setdefault(name, shared)
            brush.settings[key] = [cb.clean_value(spec, shared), False]   # own: starts at the shared value
        self._changed(write)

    def toggle_global(self, context, key):
        self.set_global(context, key, not self.is_global(context, key))

    # ---- saved values, Save / Reset ---------------------------------------------------------

    def _default_entry(self, tool_id, key):
        spec = cb.setting(key)
        if spec.kind == cb.NATIVE:
            if spec.group == 'spacing':
                use_global = False
            elif key == 'jitter':
                use_global = True
            else:
                use_global = self.registry.uses_global_default(tool_id, CHANNELS[key][0])
            return [spec.default, use_global]
        if spec.kind == cb.TOOL:
            return [self._property_default(self.tool_prop(tool_id, key)), False]
        if spec.kind == cb.SHARED:
            return [spec.default, True]
        return [spec.default, False]

    @staticmethod
    def _property_default(name):
        try:
            import bpy
            return bpy.types.WindowManager.bl_rna.properties[name].default
        except Exception:
            return 'CONSTANT'

    def _entry(self, brush, key):
        """A custom brush's working entry (the default when it has none)."""
        entry = brush.settings.get(key)
        if entry is None:
            entry = brush.settings[key] = self._default_entry(brush.tool, key)
        return entry

    def saved(self, context):
        """``{key: [value, global]}`` the current brush resets to."""
        brush, tool_id = self.current(context)
        stored = brush.saved if brush is not None else self.library.builtin.get(tool_id, cb.BuiltinRecord()).saved
        out = {}
        for key in self.keys(context):
            entry = stored.get(key)
            out[key] = list(entry) if entry is not None else self._default_entry(tool_id, key)
        return out

    def key_changed(self, context, key, saved=None):
        saved = (saved or self.saved(context)).get(key)
        if saved is None:
            return False
        live = self.live(context, key)
        if saved[0] is None:                 # unknown default (the curve): only the toggle
            return bool(live[1]) != bool(saved[1])
        return not cb.same_entry(live, saved)

    def changed(self, context):
        """Something differs from the saved values (the edit window's Save lights up)."""
        saved = self.saved(context)
        return any(self.key_changed(context, key, saved) for key in saved)

    def save(self, context):
        """Store the live values as the current brush's saved values."""
        entries = {key: self.live(context, key) for key in self.keys(context)}
        brush, tool_id = self.current(context)
        if brush is not None:
            brush.saved = cb.copy_entries(entries)
            brush.settings = cb.copy_entries(entries)
        else:
            self.library.builtin_record(tool_id).saved = cb.copy_entries(entries)
        self._changed()

    def reset(self, context):
        """Back to the saved values (shared ones are set too), except the ignored settings."""
        ignore = self.ignored_keys(context)
        for key, (value, use_global) in self.saved(context).items():
            if key in ignore:
                continue
            if self.can_toggle_global(context, key):
                self.set_global(context, key, use_global, write=False)
            if value is not None:
                self.set_value(context, key, value)
        self._changed()

    def ignored_keys(self, context):
        brush, tool_id = self.current(context)
        if brush is not None:
            return brush.ignore
        record = self.library.builtin.get(tool_id)
        return record.ignore if record is not None else set()

    def is_ignored(self, context, key):
        return key in self.ignored_keys(context)

    def toggle_ignore(self, context, key):
        brush, tool_id = self.current(context)
        ignore = brush.ignore if brush is not None else self.library.builtin_record(tool_id).ignore
        ignore ^= {key}
        self._changed()

    # ---- switching brushes -------------------------------------------------------------------

    def _enter(self, context, brush):
        """Write ``brush``'s working values onto the properties (keeping theirs in the stash)."""
        stash = self.library.stash
        tool_id = brush.tool
        for key in cb.keys_for(self.traits(tool_id), True):
            spec = cb.setting(key)
            value, use_global = self._entry(brush, key)
            if spec.kind == cb.NATIVE:
                flag = self.flag_prop(tool_id, key)
                own = self.own_prop(tool_id, key)
                for name in (flag, own):
                    stash.setdefault(name, self._get(context, name))
                self._set(context, flag, bool(use_global))
                if not use_global:
                    self._set(context, own, value)
            elif spec.kind == cb.TOOL:
                name = self.tool_prop(tool_id, key)
                stash.setdefault(name, self._get(context, name))
                # A falloff type sets the brush curve to its preset (properties._falloff_updater):
                # keep the curve too, restored after the type (the stash keeps this order).
                stash.setdefault(CURVE_ACCESS, self._get(context, CURVE_ACCESS))
                self._set(context, name, value)
            elif spec.kind == cb.SHARED and not use_global and value is not None:
                name = self.shared_prop(key)
                stash.setdefault(name, self._get(context, name))
                self._set(context, name, value)

    def leave(self, context, write=True):
        """Leave the active custom brush: its live values go into its record, the stash
        back onto the properties."""
        library = self.library
        brush = library.active_brush()
        if brush is not None:
            brush.settings = {key: self.live(context, key)
                              for key in cb.keys_for(self.traits(brush.tool), True)}
        for name, value in list(library.stash.items()):
            self._set(context, name, tuple(tuple(p) for p in value) if name == CURVE_ACCESS and value else value)
        library.stash = {}
        library.active = None
        self._changed(write)

    def activate(self, context, brush_id, select_tool):
        """Make ``brush_id`` (a custom brush id or a tool id) the current brush.
        ``select_tool(tool_id)`` selects a tool (the manager's select)."""
        library = self.library
        if library.active is not None:
            if library.active == brush_id:
                return
            self.leave(context, write=False)
        brush = library.get(brush_id)
        if brush is None:
            select_tool(brush_id)
            self._changed()
            return
        self._activating = True
        try:
            select_tool(brush.tool)
        finally:
            self._activating = False
        self._enter(context, brush)
        library.active = brush.id
        self._changed()

    def on_tool_picked(self, context, _tool_id=None):
        """The user picked a tool (``ToolManager.select_listeners``): the custom brush ends."""
        if self._activating or self.library.active is None:
            return
        self.leave(context)

    def validate(self, context):
        """Session start: a custom brush whose tool is no longer selected ends."""
        brush = self.active_brush()
        if brush is None:
            if self.library.active is not None or self.library.stash:
                self.library.active = None
                self.library.stash = {}
                self._changed()
            return
        if self._mode(context) != brush.tool:
            self.leave(context)

    # ---- creating / editing custom brushes ------------------------------------------------

    def create_from_current(self, context, select_tool, name=None):
        """Save the current brush with all its live values as a new custom brush (and make
        it the current one)."""
        brush, tool_id = self.current(context)
        entries = {key: self.live(context, key) for key in cb.keys_for(self.traits(tool_id), True)}
        label = brush.name if brush is not None else self.registry.get(tool_id).label
        icon = dict(brush.icon) if brush is not None else {'kind': 'tool'}
        new = self.library.add(name or label, tool_id, entries, icon)
        new.ignore = set(brush.ignore) if brush is not None else set()
        self.activate(context, new.id, select_tool)
        return new

    def delete(self, context, brush_id):
        if self.library.active == brush_id:
            self.leave(context, write=False)
        self.library.remove(brush_id)
        self._changed()

    def rename(self, brush_id, name):
        brush = self.library.get(brush_id)
        name = cb.clean_name(name)
        if brush is None or not name or name == brush.name:
            return
        others = {b.name.lower() for b in self.library.brushes if b is not brush}
        brush.name = name if name.lower() not in others else self.library.unique_name(name)
        self._changed()

    def set_icon(self, brush_id, icon, write=True):
        brush = self.library.get(brush_id)
        if brush is None:
            return
        brush.icon = dict(icon)
        brush.revision += 1
        self._changed(write)

    def move(self, brush_id, step):
        if self.library.move(brush_id, step):
            self._changed()

    # ---- painting --------------------------------------------------------------------------

    def color_shift(self, tool_id):
        """``(hue degrees, saturation, value)`` the active custom brush shifts its color by
        while ``tool_id`` paints, or None."""
        brush = self.active_brush()
        if brush is None or brush.tool != tool_id:
            return None
        shift = tuple(float((brush.settings.get(k) or (0, False))[0] or 0.0)
                      for k in ('hue_shift', 'saturation_shift', 'value_shift'))
        return shift if any(shift) else None


_SERVICE = None


def service():
    """The add-on's shared :class:`BrushService` (built on first use)."""
    global _SERVICE
    if _SERVICE is None:
        from ..tools.catalog import TOOLS
        from ..utils.settings_service import PixelPainterSettingsService
        _SERVICE = BrushService(TOOLS, PixelPainterSettingsService())
    return _SERVICE


def shifted_color(tool_id, rgb):
    """``rgb`` with the active custom brush's color shift for ``tool_id`` (unchanged without)."""
    try:
        shift = service().color_shift(tool_id)
    except Exception:
        return rgb
    return rgb if shift is None else cb.shift_color(rgb, *shift)
