"""Helpers shared by the icon painters: the ink color and the glyph size."""

from ...kit.theme import with_alpha


def ink_color(dc, alpha, amount=0.92):
    """The icons' line / fill color: the theme's text color at ``amount * alpha``."""
    return with_alpha(dc.theme.text, amount * alpha)


def glyph_size(dc, size, cap=9.0):
    """Half the drawn extent of a small glyph in a ``size`` cell (at most ``cap`` px)."""
    return min(size * 0.3, dc.theme.px(cap))
