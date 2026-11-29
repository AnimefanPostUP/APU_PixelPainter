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
        """Bi-Color's gradient color at ``x`` (0 primary .. 1 secondary), by its distribution."""
        primary, secondary = self.colors()
        return modifier_model.mix(primary, secondary,
                                  modifier_model.gradient_factor(x, self.gradient_curve_points()))

    # ---- Bi-Color mode --------------------------------------------------------------------

    def bicolor_mode(self):
        mode = self.wm_get('mod_bicolor_mode', 'PINGPONG')
        return mode if mode in modifier_model.BICOLOR_MODE_IDS else 'PINGPONG'

    def next_bicolor_mode(self):
        ids = modifier_model.BICOLOR_MODE_IDS
        self.wm_set('mod_bicolor_mode', ids[(ids.index(self.bicolor_mode()) + 1) % len(ids)])
