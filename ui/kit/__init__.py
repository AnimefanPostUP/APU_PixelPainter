"""APU UI kit: small retained-mode widget toolkit for Blender POST_PIXEL overlays.

The kit is addon-agnostic: it knows nothing about Pixel Painter. Compose
widgets, hand the root to an :class:`Overlay` (or subclass
:class:`~.modal.OverlayOperator`) and the kit handles layout, hit-testing,
hover/press/click, keyboard, animation and drawing.

Modules
-------
geometry  Rect and 2D helpers                    (pure Python)
anim      easing and timing helpers              (pure Python)
theme     colors, metrics, timings, UI scaling   (pure Python)
events    UIEvent and result constants           (pure Python)
widget    Widget base, DrawContext, Row/Column/Grid layouts
widgets   Label, Button, BubbleButton, Panel
color_models  HSV / HSL / RGB conversions           (pure Python)
color_selector ColorSelector: swipeable color selector, layouts
              Sheet / Square / Triangle / Wheel, HSV / HSL, sliders (pens)
color_pad ColorPad: the selector with the Sheet layout
radial    RadialMenu (pie)
form      Group, Slider, IconButton, TextBlock, Spacer: settings-style panels
textfield TextField: single-line input (keyboard focus via the Overlay)
clipboard system clipboard text (bpy when available)
curve     CurveEditor: anchors of a 0..1 curve, moved / added / drawn by pen
radial_slider RadialDrag: the 360 degree radial slider sliders open while dragged
ring      Dial, RingSegment, RingSlider, CornerSegment, DropSegment: center widget + rings of pie segments
overlay   Overlay interaction controller         (no bpy)
help      HelpEntry, HelpCatalog, Callout: help mode texts and their callout
draw      GPU primitives (the only gpu/blf user)
icons     IconSet: image icons for layouts and overlays
modal     OverlayOperator mixin + draw handler/timer session (bpy)

``modal`` and ``icons`` need ``bpy`` and are imported explicitly by callers.
"""

from .geometry import Rect
from .theme import Theme
from .events import UIEvent
from .widget import MENU, Column, DrawContext, Grid, Row, Widget
from .widgets import BubbleButton, Button, ColorBubble, DragBubble, Label, Panel, RoundButton
from .radial import RadialMenu
from .curve import CurveEditor
from .radial_slider import RadialDrag
from .form import Group, IconButton, Slider, Spacer, TextBlock
from .textfield import TextField
from .ring import CornerSegment, Dial, DropSegment, RingSegment, RingSlider
from .color_selector import ColorSelector
from .color_shapes import ColorShape
from .color_pad import ColorPad, hsv_for_rgb
from .overlay import Overlay
from .help import Callout, HelpCatalog, HelpEntry

__all__ = (
    'Rect', 'Theme', 'UIEvent',
    'Widget', 'DrawContext', 'Row', 'Column', 'Grid',
    'Label', 'Button', 'BubbleButton', 'RoundButton', 'DragBubble', 'ColorBubble', 'Panel',
    'RadialMenu', 'RadialDrag', 'CurveEditor', 'Group', 'IconButton', 'Slider', 'Spacer', 'TextBlock', 'TextField', 'Dial', 'RingSegment', 'CornerSegment', 'DropSegment', 'RingSlider', 'ColorSelector', 'ColorShape', 'ColorPad', 'hsv_for_rgb', 'Overlay', 'Callout', 'HelpCatalog', 'HelpEntry',
)
