"""Actions of the Modifiers and Gradient windows (``model/modifiers.py``): the stroke
modifiers' settings (shared WindowManager properties ``pixel_painter_mod_*``), their
curves, the gradient's distribution curve (``pixel_painter_gradient_curve``) and the amount
(the active tool's Modifier value).
"""

from ....model import jitter as jitter_model
from ....model import modifiers as modifier_model


class ModifierActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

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
        return jitter_model.parse(self.wm_get(name, jitter_model.format_points(default)))

    def _set_curve(self, name, points):
        if len(points) >= 2:
            self.wm_set(name, jitter_model.format_points([tuple(p[:2]) for p in points]))

    def pattern_curve_points(self):
        return self._curve('mod_pattern_curve', modifier_model.DEFAULT_PATTERN)

    def set_pattern_curve_points(self, points):
        self._set_curve('mod_pattern_curve', points)

    def color_curve_points(self):
        return self._curve('mod_color_curve', modifier_model.COLOR_CURVE_DEFAULT)

    def set_color_curve_points(self, points):
        self._set_curve('mod_color_curve', points)

    # ---- the gradient's distribution -------------------------------------------------------

    def gradient_curve_points(self):
        return self._curve('gradient_curve', modifier_model.DEFAULT_GRADIENT)

    def set_gradient_curve_points(self, points):
        self._set_curve('gradient_curve', points)

    def gradient_rgb(self, x):
        """The gradient color at ``x`` (0 primary .. 1 secondary), by its distribution curve."""
        primary, secondary = self.colors()
        return modifier_model.mix(primary, secondary,
                                  modifier_model.gradient_factor(x, self.gradient_curve_points()))

    # ---- choices that step with a tap -------------------------------------------------------

    def wm_choice(self, name, ids, default):
        value = self.wm_get(name, default)
        return value if value in ids else default

    def next_wm_choice(self, name, ids, default):
        current = self.wm_choice(name, ids, default)
        self.wm_set(name, ids[(ids.index(current) + 1) % len(ids)])

    # ---- Step: the gradient position that moves on after each stroke -------------------------

    def step_index(self):
        return int(self._c().state.get('mod_step_index', 0) or 0)

    def step_text(self):
        count = int(self.wm_get('mod_step_count', 4) or 4)
        index = min(self.step_index(), count)
        position = modifier_model.step_position(index, count, bool(self.wm_get('mod_step_flip', False)))
        return f"Step {index} / {count}: {position * 100:.0f}% of the gradient"

    def step_reset(self):
        """Back to the start (the primary end; with Flip the secondary one)."""
        state = self._c().state
        state['mod_step_index'], state['mod_step_dir'] = 0, 1
        self._c().redraw()

    def step_rgb(self):
        """The color the next stroke paints with Step."""
        count = int(self.wm_get('mod_step_count', 4) or 4)
        x = modifier_model.step_position(min(self.step_index(), count), count, bool(self.wm_get('mod_step_flip', False)))
        return self.gradient_rgb(x)

    # ---- pen pressure (moved here from the Settings window) ----------------------------------

    def pressure_on(self):
        return any(self.wm_get(f'pen_pressure_{c}', False) for c in ('size', 'strength', 'alpha', 'modifier'))
