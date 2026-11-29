"""Brush and tool-setting access helpers for Pixel Painter.

Writing a property from Python always runs its RNA update and sends a notifier
(for add-on properties: a redraw of the whole window), even when the value is
unchanged. Code that runs per event writes through :func:`set_if_changed`.
"""


def set_if_changed(owner, attr, value):
    """``setattr(owner, attr, value)`` unless it already holds ``value`` (floats compared
    at float32 precision, the precision RNA stores). True when written."""
    current = getattr(owner, attr)
    if isinstance(value, float) and isinstance(current, float):
        if abs(current - value) <= 1e-7 * max(1.0, abs(value)):
            return False
    elif current == value:
        return False
    setattr(owner, attr, value)
    return True


def _persist_window_manager_settings(context):
    """Best-effort JSON persistence flush after runtime setting writes."""
    try:
        from . import persistence_settings
        persistence_settings.request_save()
    except Exception:
        pass


class PixelPainterSettingsService:
    """Read/write brush and modal setting values outside core operator logic."""

    @staticmethod
    def _is_shift_smooth_global(context, tool_mode):
        try:
            wm = context.window_manager
            return bool(tool_mode == 'SMOOTH' and getattr(wm, 'pixel_painter_temp_smooth_force_global', False))
        except Exception:
            return False

    def get_brush_strength(self, context):
        """Return active strength respecting unified paint strength."""
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            return ups.strength if ups.use_unified_strength else (brush.strength if brush else 1.0)
        except Exception:
            return 1.0

    def set_brush_strength(self, context, value):
        """Set active strength with [0,1] clamping and unified fallback."""
        value = max(0.0, min(1.0, value))
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            if ups.use_unified_strength:
                set_if_changed(ups, 'strength', value)
            elif brush:
                set_if_changed(brush, 'strength', value)
        except Exception:
            pass

    def get_brush_rgb(self, context):
        """Return brush primary RGB as a tuple."""
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            if ups.use_unified_color:
                return tuple(ups.color[:3])
            return tuple(brush.color[:3]) if brush else (1.0, 1.0, 1.0)
        except Exception:
            return (1.0, 1.0, 1.0)

    def get_brush_secondary_rgb(self, context):
        """Return brush secondary RGB as a tuple."""
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            if ups.use_unified_color:
                return tuple(ups.secondary_color[:3])
            return tuple(brush.secondary_color[:3]) if brush else (0.0, 0.0, 0.0)
        except Exception:
            return (0.0, 0.0, 0.0)

    def get_modifier(self, context):
        """Return the Pixel Painter modifier slider value."""
        try:
            wm = context.window_manager
            return getattr(wm, 'pixel_painter_global_modifier', wm.pixel_painter_modifier)
        except Exception:
            return 0.5

    def set_modifier(self, context, value):
        """Set modifier slider with [0,1] clamping."""
        try:
            v = max(0.0, min(1.0, value))
            wm = context.window_manager
            wm.pixel_painter_modifier = v
            if hasattr(wm, 'pixel_painter_global_modifier'):
                wm.pixel_painter_global_modifier = v
            _persist_window_manager_settings(context)
        except Exception:
            pass

    def set_brush_rgb(self, context, r, g, b):
        """Set brush primary RGB color."""
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            if ups.use_unified_color:
                ups.color = (r, g, b)
            elif brush:
                brush.color = (r, g, b)
        except Exception:
            pass

    def set_brush_secondary_rgb(self, context, r, g, b):
        """Set brush secondary RGB color."""
        try:
            ups = context.tool_settings.unified_paint_settings
            brush = context.tool_settings.image_paint.brush
            if ups.use_unified_color:
                ups.secondary_color = (r, g, b)
            elif brush:
                brush.secondary_color = (r, g, b)
        except Exception:
            pass

    def get_falloff_curve_sampler(self, context):
        """Return callable `t -> weight` sampled from the active brush curve."""
        try:
            brush = context.tool_settings.image_paint.brush
            curve = getattr(brush, 'curve', None) if brush else None
            if curve is None:
                return None

            try:
                curve.initialize()
            except Exception:
                pass

            def _sample(t):
                t = max(0.0, min(1.0, float(t)))
                try:
                    curves = getattr(curve, 'curves', None)
                    if curves and len(curves) > 0:
                        try:
                            return max(0.0, min(1.0, float(curves[0].evaluate(t))))
                        except Exception:
                            pass
                        try:
                            return max(0.0, min(1.0, float(curve.evaluate(curves[0], t))))
                        except Exception:
                            pass
                    try:
                        return max(0.0, min(1.0, float(curve.evaluate(0, t))))
                    except Exception:
                        return max(0.0, min(1.0, float(curve.evaluate(t))))
                except Exception:
                    return 1.0

            return _sample
        except Exception:
            return None

    def get_image_pixel_color(self, context, cx, cy):
        """Read RGB from image pixel coordinates and return `(r,g,b)` or None."""
        try:
            from . import blender_utils
            img = blender_utils.get_display_image(context)   # with layers: the merged color
            if img is None:
                return None
            from . import pixel_io
            rgba = pixel_io.pixel(img, cx, cy)
            return None if rgba is None else rgba[:3]
        except Exception:
            return None

    # ---- Per-tool settings with global/per-tool toggle logic ----

    def get_tool_size(self, context, tool_mode, force_global=False):
        """Get brush size for the tool, respecting global vs per-tool toggle."""
        try:
            wm = context.window_manager
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                return wm.pixel_painter_radius
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_size', True)
            if use_global:
                return wm.pixel_painter_radius
            return getattr(wm, f'pixel_painter_{tool_mode}_size', 1)
        except Exception:
            return 1

    def set_tool_size(self, context, tool_mode, value, force_global=False):
        """Set brush size for the tool (updates the active per-tool or global value)."""
        value = max(0, min(64, int(value)))
        try:
            wm = context.window_manager
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                wm.pixel_painter_radius = value
                return
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_size', True)
            if use_global:
                wm.pixel_painter_radius = value
            else:
                setattr(wm, f'pixel_painter_{tool_mode}_size', value)
            _persist_window_manager_settings(context)
        except Exception:
            pass

    def get_tool_modifier(self, context, tool_mode, force_global=False, button='LMB'):
        """Get modifier value for the tool, respecting global vs per-tool toggle."""
        suffix = '_rmb' if button == 'RMB' else ''
        try:
            wm = context.window_manager
            global_key = f'pixel_painter_global_modifier{suffix}'
            if not hasattr(wm, global_key):
                base_global = wm.pixel_painter_modifier
            else:
                base_global = getattr(wm, global_key)
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                return base_global
            use_global_key = f'pixel_painter_{tool_mode}_use_global_modifier{suffix}'
            use_global = getattr(wm, use_global_key, True)
            if use_global:
                return base_global
            return getattr(wm, f'pixel_painter_{tool_mode}_modifier{suffix}', 0.5)
        except Exception:
            return 0.5

    def set_tool_modifier(self, context, tool_mode, value, force_global=False, button='LMB'):
        """Set modifier value for the tool (updates the active per-tool or global value)."""
        suffix = '_rmb' if button == 'RMB' else ''
        value = max(0.0, min(1.0, float(value)))
        try:
            wm = context.window_manager
            global_key = f'pixel_painter_global_modifier{suffix}'
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
                if suffix == '':
                    wm.pixel_painter_modifier = value
                return
            use_global_key = f'pixel_painter_{tool_mode}_use_global_modifier{suffix}'
            use_global = getattr(wm, use_global_key, True)
            if use_global:
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
                if suffix == '':
                    wm.pixel_painter_modifier = value
            else:
                setattr(wm, f'pixel_painter_{tool_mode}_modifier{suffix}', value)
            _persist_window_manager_settings(context)
        except Exception:
            pass

    def get_tool_strength(self, context, tool_mode, force_global=False, button='LMB'):
        """Get strength (brush strength) for the tool, respecting global vs per-tool toggle."""
        suffix = '_rmb' if button == 'RMB' else ''
        try:
            wm = context.window_manager
            base_global = getattr(wm, f'pixel_painter_global_strength{suffix}',
                                   self.get_brush_strength(context))
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                return base_global
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_strength{suffix}', True)
            if use_global:
                return base_global
            return getattr(wm, f'pixel_painter_{tool_mode}_strength{suffix}', 1.0)
        except Exception:
            return 1.0

    def set_tool_strength(self, context, tool_mode, value, force_global=False, button='LMB'):
        """Set strength (brush strength) for the tool (updates the active per-tool or global value)."""
        suffix = '_rmb' if button == 'RMB' else ''
        value = max(0.0, min(1.0, float(value)))
        try:
            wm = context.window_manager
            global_key = f'pixel_painter_global_strength{suffix}'
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
                if suffix == '':
                    self.set_brush_strength(context, value)
                return
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_strength{suffix}', True)
            if use_global:
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
                if suffix == '':
                    self.set_brush_strength(context, value)
            else:
                setattr(wm, f'pixel_painter_{tool_mode}_strength{suffix}', value)
            _persist_window_manager_settings(context)
        except Exception:
            pass

    def get_tool_alpha(self, context, tool_mode, force_global=False, button='LMB'):
        """Get canvas alpha for the tool (global/per-tool aware)."""
        suffix = '_rmb' if button == 'RMB' else ''
        try:
            wm = context.window_manager
            base_global = getattr(wm, f'pixel_painter_global_alpha{suffix}', 1.0)
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                return base_global
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_alpha{suffix}', True)
            if use_global:
                return base_global
            return getattr(wm, f'pixel_painter_{tool_mode}_alpha{suffix}', 1.0)
        except Exception:
            return 1.0

    def set_tool_alpha(self, context, tool_mode, value, force_global=False, button='LMB'):
        """Set canvas alpha for the tool (global/per-tool aware)."""
        suffix = '_rmb' if button == 'RMB' else ''
        value = max(0.0, min(1.0, float(value)))
        try:
            wm = context.window_manager
            global_key = f'pixel_painter_global_alpha{suffix}'
            if force_global or self._is_shift_smooth_global(context, tool_mode):
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
                return
            use_global = getattr(wm, f'pixel_painter_{tool_mode}_use_global_alpha{suffix}', True)
            if use_global:
                if hasattr(wm, global_key):
                    setattr(wm, global_key, value)
            else:
                setattr(wm, f'pixel_painter_{tool_mode}_alpha{suffix}', value)
            _persist_window_manager_settings(context)
        except Exception:
            pass

    # ---- spacing (model/spacing.py): per tool unless pixel_painter_spacing_per_tool is off ----

    @staticmethod
    def spacing_prefix(wm, tool_mode):
        """Property prefix holding ``tool_mode``'s spacing: its own or the global one (Spacing
        per Tool off, or the tool's ``_use_global_spacing`` on)."""
        if tool_mode and getattr(wm, 'pixel_painter_spacing_per_tool', True) \
                and not getattr(wm, f'pixel_painter_{tool_mode}_use_global_spacing', False) \
                and hasattr(wm, f'pixel_painter_{tool_mode}_spacing'):
            return f'pixel_painter_{tool_mode}_'
        return 'pixel_painter_'

    def spacing_props(self, wm, tool_mode):
        """``(mode_property, value_property)`` names of the tool's spacing (the value of
        its current mode)."""
        from ..model import spacing as spacing_model
        prefix = self.spacing_prefix(wm, tool_mode)
        mode = getattr(wm, f'{prefix}spacing', spacing_model.DEFAULT_MODE)
        return f'{prefix}spacing', f'{prefix}{spacing_model.VALUE_PROP.get(mode, "spacing_distance")}'

    def spacing_constant_prop(self, wm, tool_mode):
        """Name of the tool's Constant toggle property (its own or the global one)."""
        from ..model import spacing as spacing_model
        return f'{self.spacing_prefix(wm, tool_mode)}{spacing_model.CONSTANT_PROP}'

    def get_tool_spacing_constant(self, context, tool_mode):
        """The tool's Constant toggle (no build-up; with either mode)."""
        from ..model import spacing as spacing_model
        try:
            wm = context.window_manager
            return bool(getattr(wm, self.spacing_constant_prop(wm, tool_mode), spacing_model.CONSTANT_DEFAULT))
        except Exception:
            return spacing_model.CONSTANT_DEFAULT

    def set_tool_spacing_constant(self, context, tool_mode, constant):
        try:
            wm = context.window_manager
            set_if_changed(wm, self.spacing_constant_prop(wm, tool_mode), bool(constant))
        except Exception:
            pass

    def get_tool_spacing(self, context, tool_mode):
        """``(mode, value)``: 'FREE' (Distance) / 'TIME' and its distance / interval."""
        from ..model import spacing as spacing_model
        try:
            wm = context.window_manager
            mode_prop, value_prop = self.spacing_props(wm, tool_mode)
            mode = getattr(wm, mode_prop, spacing_model.DEFAULT_MODE)
            return mode, spacing_model.clamp_value(mode, getattr(wm, value_prop, spacing_model.DEFAULTS.get(mode, 1)))
        except Exception:
            return spacing_model.DEFAULT_MODE, 1

    def set_tool_spacing(self, context, tool_mode, mode=None, value=None):
        """Set the tool's spacing mode and / or the current mode's value."""
        from ..model import spacing as spacing_model
        try:
            wm = context.window_manager
            if mode is not None:
                set_if_changed(wm, self.spacing_props(wm, tool_mode)[0], mode)
            if value is not None:
                current, _old = self.get_tool_spacing(context, tool_mode)
                set_if_changed(wm, self.spacing_props(wm, tool_mode)[1], spacing_model.clamp_value(current, value))
        except Exception:
            pass

    # ---- jitter (model/jitter.py): the global radius unless the tool uses its own ----

    @staticmethod
    def jitter_property(wm, tool_mode):
        """Name (without the prefix) of the property holding ``tool_mode``'s jitter radius."""
        if tool_mode and not getattr(wm, f'pixel_painter_{tool_mode}_use_global_jitter', True) \
                and hasattr(wm, f'pixel_painter_{tool_mode}_jitter'):
            return f'{tool_mode}_jitter'
        return 'jitter'

    def get_tool_jitter(self, context, tool_mode):
        """The tool's jitter radius in pixels (0 = off)."""
        try:
            wm = context.window_manager
            return max(0, int(getattr(wm, 'pixel_painter_' + self.jitter_property(wm, tool_mode), 0)))
        except Exception:
            return 0

    def set_tool_jitter(self, context, tool_mode, value):
        from ..model import jitter as jitter_model
        try:
            wm = context.window_manager
            value = max(0, min(jitter_model.MAX_RADIUS, int(round(float(value)))))
            set_if_changed(wm, 'pixel_painter_' + self.jitter_property(wm, tool_mode), value)
        except Exception:
            pass

    def get_gradient_curve(self, context):
        """The gradient's distribution curve (model/modifiers.py)."""
        from ..model import jitter as jitter_model
        from ..model import modifiers
        return jitter_model.parse(getattr(context.window_manager, 'pixel_painter_gradient_curve',
                                          modifiers.DEFAULT_GRADIENT_TEXT))

    def get_palette_colors(self, context):
        """The active palette's colors (the scene's palettes; [] without)."""
        from ..model import color_palette
        try:
            project = color_palette.decode_project(getattr(context.scene, 'pixel_painter_palettes', "") or "")
            active = color_palette.active_palette(project)
            return [c for c in (active["colors"] if active else ()) if c is not None]
        except Exception:
            return []

    # ---- the stroke modifiers: per tool (``pixel_painter_<TOOL>_modifiers``, JSON) ----------

    _decoded = {}      # text -> values (the text changes only when a value does)

    def tool_modifiers(self, context, tool_id):
        """The modifier values ``tool_id`` stores (those that differ from the defaults)."""
        from ..model import modifiers
        text = getattr(context.window_manager, f'pixel_painter_{tool_id}_modifiers', "") or ""
        values = self._decoded.get(text)
        if values is None:
            if len(self._decoded) > 256:
                self._decoded.clear()
            values = self._decoded[text] = modifiers.decode(text)
        return values

    def get_tool_mod_value(self, context, tool_id, name):
        """One modifier value of ``tool_id``: its own, else the shared property (the pen
        pressure's, from before it was per tool), else the default."""
        from ..model import modifiers
        values = self.tool_modifiers(context, tool_id)
        if name in values:
            return values[name]
        shared = getattr(context.window_manager, f'pixel_painter_{name}', None)
        return shared if shared is not None else modifiers.DEFAULTS.get(name)

    def set_tool_mod_value(self, context, tool_id, name, value):
        """Store one modifier value of ``tool_id``. Values equal to the default are dropped --
        but the pen pressure's are kept (their fallback is the shared setting, not the default)."""
        import json
        from ..model import modifiers
        values = dict(self.tool_modifiers(context, tool_id))
        values[name] = value
        kept = {k: v for k, v in sorted(values.items())
                if k in modifiers.DEFAULTS and (v != modifiers.DEFAULTS[k] or k.startswith('pen_pressure_'))}
        try:
            setattr(context.window_manager, f'pixel_painter_{tool_id}_modifiers',
                    json.dumps(kept, separators=(',', ':')) if kept else "")
        except Exception:
            pass

    def pressure_settings(self, context, tool_id):
        """A stand-in for the WindowManager that ``tools/pen/pressure.from_settings`` reads:
        the pen pressure of ``tool_id``."""
        svc = self

        class _Pressure:
            def __getattr__(self, attr):
                if attr.startswith('pixel_painter_pen_pressure_'):
                    return svc.get_tool_mod_value(context, tool_id, attr[len('pixel_painter_'):])
                raise AttributeError(attr)
        return _Pressure()

    def get_modifiers(self, context, amount, primary, secondary, state, tool_id=None):
        """The stroke modifiers for one step (:class:`model.modifiers.Settings`); ``amount``:
        the tool's Modifier value; ``state``: the stroke's (step / palette counters, the
        per-stroke random draw, the running speed)."""
        from ..model import jitter as jitter_model
        from ..model import modifiers as m
        def g(name, default=None):
            value = self.get_tool_mod_value(context, tool_id, name) if tool_id else None
            return default if value is None else value
        targets = lambda prefix, names, default: [t for t in names if g(f'{prefix}_{t}', t == default)]
        pattern = jitter_model.parse(g('mod_pattern_curve', m.DEFAULT_PATTERN_TEXT)) if g('mod_pattern', False)             else None
        step = bool(g('mod_step', False))
        count = g('mod_step_count', 4)
        random_ranges = {}
        if g('mod_random', False):
            random_ranges = {c: g(f'mod_random_{c}', 0.0) for c in m.RANDOM_CHANNELS}
        return m.Settings(
            amount=amount, pattern=pattern, pattern_length=g('mod_pattern_length', 16),
            pattern_targets=targets('mod_pattern', m.PATTERN_TARGETS, 'strength'),
            jitters={c: (g(f'mod_jit_{c}_range', 0.0), jitter_model.parse(g(f'mod_jit_{c}_curve', '')))
                     for c in m.JITTER_CHANNELS if g(f'mod_jit_{c}', False)},
            edge=g('mod_edge', False),
            gradient=(tuple(primary)[:3], tuple(secondary)[:3], self.get_gradient_curve(context)),
            step=step, step_position=m.step_position(state.get('mod_step_index', 0), count, g('mod_step_flip', False)),
            fade=g('mod_fade', False), fade_in=g('mod_fade_in', 0), fade_out_after=g('mod_fade_out_after', 0),
            fade_out=g('mod_fade_out', 0), fade_targets=targets('mod_fade', m.FADE_TARGETS, 'strength'),
            speed=g('mod_speed', False), speed_value=state.get('mod_speed') or 0.0,
            speed_max=g('mod_speed_max', 2000), speed_invert=g('mod_speed_invert', False),
            speed_targets=targets('mod_speed', m.SPEED_TARGETS, 'size'),
            dither=g('mod_dither', False), dither_pattern=g('mod_dither_pattern', 'CHECKER'),
            dither_level=g('mod_dither_level', 0.5), dither_invert=g('mod_dither_invert', False),
            palette=self.get_palette_colors(context) if g('mod_palette', False) else None,
            palette_mode=g('mod_palette_mode', 'ALONG'), palette_length=g('mod_palette_length', 8),
            palette_stroke=state.get('mod_palette_index', 0),
            random_ranges=random_ranges, random_draw=state.get('mod_random_draw') or {})

    def get_jitter_curve(self, context):
        """The shared distribution curve's anchors (model/jitter.py)."""
        from ..model import jitter as jitter_model
        try:
            return jitter_model.parse(getattr(context.window_manager, 'pixel_painter_jitter_curve', ''))
        except Exception:
            return list(jitter_model.DEFAULT_CURVE)

    def set_jitter_curve(self, context, points):
        from ..model import jitter as jitter_model
        try:
            set_if_changed(context.window_manager, 'pixel_painter_jitter_curve', jitter_model.format_points(points))
        except Exception:
            pass

    def apply_tool_runtime_settings(self, context, tool_mode, force_global=False):
        """Load effective tool settings into runtime globals used by drawing paths."""
        try:
            wm = context.window_manager
            set_if_changed(wm, 'pixel_painter_modifier',
                           float(self.get_tool_modifier(context, tool_mode, force_global=force_global)))
            self.set_brush_strength(context, self.get_tool_strength(context, tool_mode, force_global=force_global))
        except Exception:
            pass
