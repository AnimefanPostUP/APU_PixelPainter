"""Actions of the Modifiers and Gradient windows (``model/modifiers.py``): the stroke
modifiers' settings (shared WindowManager properties ``pixel_painter_mod_*``), their
curves and Edge Color's gradient -- all per tool (``pixel_painter_<TOOL>_modifiers``: the
active tool's) -- and the amount
(the active tool's Modifier value).
"""

from ....model import jitter as jitter_model
from ....model import modifiers as modifier_model
from ....model import gradient_ramp, tertiary_color


class ModifierActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

    # ---- the active tool's values (per tool: ``pixel_painter_<TOOL>_modifiers``) ----------------

    def mod_get(self, name, default=None):
        """A modifier value of the active tool (others -- the gradient -- from the shared property)."""
        if modifier_model.is_tool_value(name):
            ctx = self._c()
            value = ctx.settings.get_tool_mod_value(ctx.context, self.active_tool(), name)
            return default if value is None else value
        return self.wm_get(name, default)

    def mod_set(self, name, value):
        if modifier_model.is_tool_value(name):
            ctx = self._c()
            ctx.settings.set_tool_mod_value(ctx.context, self.active_tool(), name, value)
            ctx.redraw()
            return
        self.wm_set(name, value)

    def modifier_summary(self, get=None):
        """``[(name, details), ...]`` of the modifiers on (``get``: a value getter; default: the
        active tool's)."""
        return modifier_model.summary(get or (lambda n: self.mod_get(n)))

    # ---- the amount -----------------------------------------------------------------------

    def modifier_amount(self):
        """The active tool's Modifier value (M): how much of the modifiers it applies."""
        try:
            return float(self.get_value('modifier'))
        except Exception:
            return 0.5

    def modifiers_supported(self):
        """The active tool paints stamp by stamp (the modifiers vary its stamps)."""
        try:
            return bool(getattr(self.registry.get(self.active_tool()), 'supports_modifiers', False))
        except Exception:
            return False

    # ---- curves ---------------------------------------------------------------------------

    def _curve(self, name, default):
        return jitter_model.parse(self.mod_get(name, jitter_model.format_points(default)))

    def _set_curve(self, name, points):
        if len(points) >= 2:
            self.mod_set(name, jitter_model.format_points([tuple(p[:2]) for p in points]))

    def pattern_curve_points(self):
        return self._curve('mod_pattern_curve', modifier_model.DEFAULT_PATTERN)

    def set_pattern_curve_points(self, points):
        self._set_curve('mod_pattern_curve', points)

    # ---- jitter: every channel its own distribution, one curve window (``curve_jitter``) ----

    def jitter_channel(self):
        """The channel whose distribution the jitter's curve window shows ('place', 'size' ...)."""
        channel = self._c().state.get('mod_jitter_channel') or 'place'
        return channel if channel == 'place' or channel in modifier_model.JITTER_CHANNELS else 'place'

    def jitter_channel_points(self, channel=None):
        channel = channel or self.jitter_channel()
        if channel == 'place':
            return self.jitter_curve_points()
        return self._curve(f'mod_jit_{channel}_curve', modifier_model.COLOR_CURVE_DEFAULT)

    def set_jitter_channel_points(self, points):
        channel = self.jitter_channel()
        if channel == 'place':
            self.set_jitter_curve_points(points)
        else:
            self._set_curve(f'mod_jit_{channel}_curve', points)

    def jitter_curve_kind(self, channel=None):
        return 'jitter' if (channel or self.jitter_channel()) == 'place' else 'colorjit'

    def jitter_curve_title(self):
        return f"Jitter Distribution: {modifier_model.JITTER_LABELS[self.jitter_channel()]}"

    def open_jitter_curve(self, channel):
        """Show ``channel``'s distribution in the jitter's curve window (tapping the shown one
        again closes it)."""
        shown = self.panel_open('curve_jitter') and self.jitter_channel() == channel
        self._c().state['mod_jitter_channel'] = channel
        if shown or not self.panel_open('curve_jitter'):
            self.bar.toggle_window('curve_jitter')
        else:
            self.bar.curve_windows['curve_jitter'].opened()      # the new channel's curve
            self.bar._relayout()

    # ---- by speed: every target its own curve, one curve window (``curve_speed``) ------------

    def speed_channel(self):
        channel = self._c().state.get('mod_speed_channel') or 'size'
        return channel if channel in modifier_model.SPEED_TARGETS else 'size'

    def speed_channel_points(self, channel=None):
        return self._curve(f'mod_speed_{channel or self.speed_channel()}_curve', modifier_model.DEFAULT_SPEED_CURVE)

    def set_speed_channel_points(self, points):
        self._set_curve(f'mod_speed_{self.speed_channel()}_curve', points)

    def speed_curve_title(self):
        labels = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "M"}
        return f"By Speed: {labels[self.speed_channel()]}"

    def open_speed_curve(self, channel):
        shown = self.panel_open('curve_speed') and self.speed_channel() == channel
        self._c().state['mod_speed_channel'] = channel
        if shown or not self.panel_open('curve_speed'):
            self.bar.toggle_window('curve_speed')
        else:
            self.bar.curve_windows['curve_speed'].opened()
            self.bar._relayout()

    def jitter_channel_on(self, channel):
        if channel == 'place':
            return bool(self.mod_get('mod_jit_place', True)) and (self.jitter() or 0) > 0
        return bool(self.mod_get(f'mod_jit_{channel}', False))

    # ---- the gradient's distribution -------------------------------------------------------

    def edge_ramp(self):
        """Edge Color's gradient of the active tool (``model/gradient_ramp.Ramp``)."""
        return gradient_ramp.decode(self.mod_get('mod_edge_ramp', gradient_ramp.DEFAULT_TEXT))

    def set_edge_ramp(self, ramp):
        self.mod_set('mod_edge_ramp', gradient_ramp.encode(ramp))

    def gradient_colors(self):
        """How the stops' sources look in the Gradient window's preview: the stamp = the
        primary, the other button's color = the secondary."""
        primary, secondary = self.colors()
        tertiary = tertiary_color.color(self._c().state, primary, secondary)
        return {'STAMP': primary, 'OTHER': secondary, 'PRIMARY': primary, 'SECONDARY': secondary,
                'TERTIARY': tertiary}

    # ---- choices that step with a tap -------------------------------------------------------

    def wm_choice(self, name, ids, default):
        value = self.mod_get(name, default)
        return value if value in ids else default

    def next_wm_choice(self, name, ids, default):
        current = self.wm_choice(name, ids, default)
        self.mod_set(name, ids[(ids.index(current) + 1) % len(ids)])

    # ---- Step: the gradient position that moves on after each stroke -------------------------

    def step_text(self):
        count = int(self.mod_get('mod_step_count', 4) or 4)
        t = tertiary_color.position(self._c().state)
        return f"The tertiary point: {t * 100:.0f}%  (step {int(round(t * count))} of {count})"

    def step_reset(self):
        """The tertiary point back to the start (the primary end; with Flip the secondary one)."""
        state = self._c().state
        t, direction = modifier_model.step_start(bool(self.mod_get('mod_step_flip', False)))
        state[tertiary_color.T_KEY], state['mod_step_dir'] = t, direction
        self._c().redraw()

    def step_rgb(self):
        """The color the next stroke paints with Step: the tertiary color."""
        primary, secondary = self.colors()
        return tertiary_color.color(self._c().state, primary, secondary)

    # ---- pen pressure (moved here from the Settings window) ----------------------------------

    def pressure_on(self):
        return any(self.mod_get(f'pen_pressure_{c}', False) for c in ('size', 'strength', 'alpha', 'modifier'))
