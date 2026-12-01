"""Pen menu metrics: the dial's rings and arcs (degrees, counter-clockwise from the
right), sizes in unscaled px, category tints, window and drag constants.
"""

import math




BAR_SCALE = 1.5          # everything (menu, color selector, flyouts) is this much larger than the kit default
# Each element's own size (resize triangle), relative to BAR_SCALE.
SCALE_LIMITS = {'bar': (0.2, 2.0), 'color': (0.5, 2.0), 'mask': (0.4, 2.0), 'view': (0.4, 2.0),
                'settings': (0.4, 2.0), 'library': (0.4, 2.0),
                'brushes': (0.4, 2.0), 'toolsettings': (0.4, 2.0), 'animation': (0.4, 2.0), 'modifiers': (0.4, 2.0),
                'gradient': (0.4, 2.0), 'backup': (0.4, 2.0), 'help': (0.4, 2.0),
                'layers': (0.4, 2.0), 'fxsettings': (0.4, 2.0), 'fx': (0.4, 2.0), 'log': (0.4, 2.0), 'brushlib': (0.4, 2.0), 'brushedit': (0.4, 2.0)}
# The curve windows (ui/pen/windows/curve.py): one per menu that edits a curve -- the brush's
# custom falloff (the pen menu's Curve), the jitter distribution, the Extras window's curve.
CURVE_WINDOWS = ('curve_falloff', 'curve_jitter', 'curve_extras', 'curve_pattern', 'curve_speed', 'curve_fx')
SCALE_LIMITS.update({name: (0.4, 2.0) for name in CURVE_WINDOWS})
# Tool state keys holding the elements' size and position; Reset Pen UI restores these.
LAYOUT_STATE = {
    'pen_bar_scale': 1.0, 'pen_bar_pos': None,       # pos: (x0, y1) top-left in region px, None = default
    'pen_tool_slots': None,                          # the tool rings' items (tools/pen/actions/tool_slots.py)
    'pen_color_scale': 1.0, 'pen_color_pos': None,
    'pen_mask_scale': 0.8, 'pen_mask_pos': None,
    'pen_view_scale': 0.8, 'pen_view_pos': None,
    'pen_settings_scale': 0.8, 'pen_settings_pos': None,
    'pen_library_scale': 0.8, 'pen_library_pos': None,
    'pen_brushes_scale': 0.8, 'pen_brushes_pos': None,
    'pen_toolsettings_scale': 0.8, 'pen_toolsettings_pos': None,
    'pen_animation_scale': 0.8, 'pen_animation_pos': None,
    'pen_modifiers_scale': 0.8, 'pen_modifiers_pos': None,
    'pen_gradient_scale': 0.8, 'pen_gradient_pos': None,
    'pen_backup_scale': 0.8, 'pen_backup_pos': None,
    'pen_layers_scale': 0.8, 'pen_layers_pos': None,
    'pen_fxsettings_scale': 0.8, 'pen_fxsettings_pos': None,
    'pen_fx_scale': 0.8, 'pen_fx_pos': None,
    'pen_help_scale': 0.8, 'pen_help_pos': None,
    'pen_log_scale': 0.8, 'pen_log_pos': None,
    'pen_brushlib_scale': 0.8, 'pen_brushlib_pos': None,
    'pen_brushedit_scale': 0.8, 'pen_brushedit_pos': None,
    **{key: value for name in CURVE_WINDOWS for key, value in ((f'pen_{name}_scale', 0.8), (f'pen_{name}_pos', None))},
}
# Windows besides the menu and the color selector, opened from the Windows ring
# (content: ui/pen/windows/, ui/pen/windows/settings.py, ui/pen/windows/palettes.py); shown while
# the state 'pen_<name>_panel' is set. Movable, resizable, lockable; kept per project.
TOOL_WINDOWS = ('mask', 'view', 'settings', 'library', 'brushes', 'toolsettings', 'backup', 'layers', 'fx', 'fxsettings', 'animation', 'modifiers', 'gradient', 'help', 'log',
                'brushlib', 'brushedit', *CURVE_WINDOWS)
POINTER_TYPES = {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE',
                  'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TIMER'}
COLOR_SHAPES = (('SHEET', "Sheet"), ('SQUARE', "Square"), ('TRIANGLE', "Triangle"), ('WHEEL', "Wheel"))
COLOR_WIDTH = 220.0      # the color selector's width at scale 1, unscaled px
HANDLE_SIZE = 18.0      # resize triangle legs, unscaled px (follows the UI scale, not the element's)
WINDOW_MARGIN = 4.0      # elements keep this far from the editor borders, unscaled px
FLYOUT_GAP = 10.0        # unscaled px between the menu and flyouts / readouts
SIZE_STEP_PX = 12.0      # drag distance per size step
MAX_SIZE = 64

CHANNEL_LABELS = {'size': "Size", 'strength': "Strength", 'alpha': "Alpha", 'modifier': "Modifier"}
# Pens cannot scroll: these sliders replace the wheel controls of the strength bubble.
# Listed counter-clockwise (Modifier lowest, Strength next to the top).
SLIDERS = (('modifier', "M", (0.84, 0.95, 0.36, 1.0)),
           ('alpha', "A", (0.80, 0.83, 0.90, 1.0)),
           ('strength', "S", (0.96, 0.38, 0.47, 1.0)))
SPACING_FLASH = (1.0, 0.4)            # the mode readout after a tap: seconds shown, then fading
SAVE_REPORT = (3.5, 0.6)              # the Save popup (what was saved): seconds shown, then fading
ARM_HINTS = {'EYEDROPPER_PRIMARY': "Tap canvas: pick the primary color",
             'EYEDROPPER_SECONDARY': "Tap canvas: pick the secondary color"}
# Blend flyout columns after Favorites (titles as in the Shift+W pie).
BLEND_GROUPS = (("Contrast", 'CONTRAST'), ("Math", 'MATH'), ("HSL/HSV", 'HSL'))

# Dial (unscaled px; angles in degrees counter-clockwise from +x, 90 = up).
DIAL_GAP = 2.5                 # spacing between segments of a category / rings / the Size knob
GROUP_GAP = 14.0               # spacing between categories (a divider line runs through it)
SQUARE_HALF = 172.0                  # half size of the enclosing square
HISTORY_DEPTH = 14.0                 # the gradient slider / color history band / each palette band
PALETTE_ROWS = 2                     # palette bands; color_palette.PALETTE_SIZE slots split between them
PALETTE_DEPTH = PALETTE_ROWS * HISTORY_DEPTH + (PALETTE_ROWS - 1) * DIAL_GAP
CORNER_GAP = 4.0                     # circle -> first band (divider lines end in the bands' end gaps)
# The circle fills the square except for the palette bands' depth on each side;
# the rings keep their original proportions (designed for an outer radius of 115).
DIAL_RADIUS = SQUARE_HALF - CORNER_GAP - PALETTE_DEPTH
_RING_SCALE = DIAL_RADIUS / 115.0
SIZE_RADIUS = 30.0 * _RING_SCALE
INNER_RING = (SIZE_RADIUS + DIAL_GAP, 72.5 * _RING_SCALE)
OUTER_RING = (INNER_RING[1] + DIAL_GAP, DIAL_RADIUS)
SLIDER_ARC = (15.0, 90.0)      # S / A / M: the inner ring and part of the outer one (SLIDER_OUTER)
TOOL_ARC = (90.0, 210.0)       # tools, half in each ring
# Bottom: Undo / Redo in the inner ring; outside them (outer ring) the favorite blend
# modes in rows, the Blend drop hanging below them; right of them the falloff.
HISTORY_ARC = (210.0, 322.5)   # Undo / Redo (inner ring)
FAVORITES_ARC = HISTORY_ARC    # the favorite blend modes (outer ring)
FAVORITE_ROWS = 2              # the favorites split into this many rings (the outer one takes the odd one)

BLEND_GRADIENT = ((0.16, 0.16, 0.16), (0.47, 0.47, 0.47))   # the Blend button: dark gray -> mid gray
INNER_FILL = (0.26, 0.26, 0.26, 0.95)   # the inner ring is a bit lighter than the outer
# Category tints (mixed lightly into the segment fills).
TINT_TOOLS = (0.35, 0.58, 1.00)
TINT_MODES = (1.00, 0.62, 0.25)
TINT_SPACING = (0.70, 0.45, 1.00)   # the spacing group (mode button + slider): purple
TINT_ALPHA_LOCK = (0.60, 0.60, 0.60) # Alphalock: gray
TINT_HISTORY = (0.95, 0.40, 0.45)
TINT_FALLOFF = (1.00, 0.55, 0.15)    # orange
TINT_CUSTOM = (1.00, 0.80, 0.20)     # the Custom falloff and its curve button stand out
CUSTOM_TINT_AMOUNT = 0.45
# Falloff (bottom right): the Shape field in the outer ring, reaching in through the
# outer half of the inner ring (no gap), and in the inner half Custom | Curve.
FALLOFF_FIELD_ARC = (322.5, 375.0)
FALLOFF_SPLIT = (INNER_RING[0] + INNER_RING[1]) * 0.5   # Custom / Curve end here, the field starts here
FAVORITE_FONT = 16.0                 # favorite blend modes: largest label size
FAVORITE_TEXT_PAD = 2.0              # their labels keep this far from the segment's side edges
FAVORITE_CAPS_LETTERS = 4            # names this short (or shorter) are written in capitals
# One label size for all: made so the widest of these fits (five letters / four capitals).
FAVORITE_SIZE_TEXTS = ("Dodge", "LUMI", "NORM")
FAVORITE_TEXT_COLOR = (0.80, 0.80, 0.80)   # light gray
FIELD_MARKER_RADIUS = 9.0
FIELD_EDGE_MARGIN = 0.5              # the marker's center keeps this much of its radius from the field's edges
FIELD_PREVIEW_SCALE = 1.6            # corner preview discs (a quarter shows), relative to a quadrant icon
FIELD_GUIDE_GRAY = (0.55, 0.55, 0.55)
FIELD_GUIDE_ALPHA = 0.8
FIELD_CROSS_ARM = 0.9                # the marker cross: arm length relative to FIELD_MARKER_RADIUS
FIELD_CURVE_SAMPLES = 32             # points of the falloff curve drawn in the field
FIELD_CURVE_FILL = (0.30, 0.30, 0.30)   # between the curve and the field's inner edge (field: theme surface)
# Corner buttons: between the dial's circle and its enclosing square (angles as above).
CORNER_INNER = OUTER_RING[1] + CORNER_GAP
CORNER_CHAMFER = 30.0                # the square's corners are cut: room for the lock / X / resize triangle
# Top left: the gradient slider (tertiary color) along the circle; then secondary's
# Picker | secondary | Swap + tertiary bubble | primary | primary's Picker (the colors
# toward the corner; all with round corners). Swap sits by the circle, the tertiary
# bubble behind it toward the square's corner (not cut: the menu's lock is bottom left).
COLORS_ARC = (90.0, 180.0)
# Top right, outside S / A / M (shortened for them: SLIDER_OUTER): the color history, a thin
# divider line, then the palette (PALETTE_ROWS bands) out to the square's edge.
HISTORY_BAND_ARC = SLIDER_ARC
PALETTE_DIVIDER = 6.0                # between the history and the palette; a thin line runs through it
HISTORY_RING = (SQUARE_HALF - PALETTE_DEPTH - PALETTE_DIVIDER - HISTORY_DEPTH,
                SQUARE_HALF - PALETTE_DEPTH - PALETTE_DIVIDER)
PALETTE_INNER = HISTORY_RING[1] + PALETTE_DIVIDER
SLIDER_OUTER = HISTORY_RING[0] - CORNER_GAP   # S / A / M end here
GRADIENT_MARKER = 3.0                # the gradient slider's marker: half width, unscaled px
COLORS_WEIGHTS = (2.0, 1.6, 1.4, 1.6, 2.0)
SWAP_DEPTH = 27.0                    # Swap's radial depth; the Mix bubble sits past it
COLOR_ROUND = 6.0                    # corner radius of the color section's buttons
MIX_BUBBLE_MARGIN = 1.5              # the tertiary bubble keeps this far from its slot's edges
COLOR_WHEEL_ARC = HISTORY_BAND_ARC   # top right: the palette (2 bands along the circle, slot 0 on the left)
# Drops: buttons hanging like water drops from a ceiling (DropSegment): a sphere joined to
# it by two concave half arches. Blend hangs from the circle, centered under the favorite
# blend modes; Palettes (switches the palette band to the project's palettes) from the
# palette band's outer edge, on the bottom-right diagonal.
DROP_TOP = OUTER_RING[1] + DIAL_GAP  # where Blend's arches meet the circle
DROP_FILLET = 10.0                   # the half arches' radius (wide base)
BLEND_DROP_ANGLE = (FAVORITES_ARC[0] + FAVORITES_ARC[1]) * 0.5
BLEND_DROP_RADIUS = 15.0             # room for the mode's name (2 * radius stays inside the square)
PALETTES_DROP_RADIUS = 12.0
COLOR_CORNER_INNER = CORNER_INNER + HISTORY_DEPTH + DIAL_GAP
BRUSH_MODE_RING = (COLOR_CORNER_INNER, COLOR_CORNER_INNER + 26.0)
PALETTES_DROP_TOP = PALETTE_INNER + PALETTE_DEPTH + DIAL_GAP   # the palette band's outer edge
PALETTES_DROP_ANGLE = (COLOR_WHEEL_ARC[0] + COLOR_WHEEL_ARC[1]) * 0.5   # the top-right diagonal
# Bottom right, outside the falloff (where the palette was), from the bottom up: the jitter
# capsule (distribution button | radius), the spacing capsule (Constant | Distance / Time |
# value) and Alphalock (one round button). The buttons sit on each capsule's left (lower)
# end, the values on the right; both values are drawn equally wide. Sizes are in px at the
# capsules' middle radius (turned into degrees below).
SPACING_RING = (CORNER_INNER, CORNER_INNER + 32.5)
_CAPSULE_MID = (SPACING_RING[0] + SPACING_RING[1]) * 0.5


def _deg(px):
    """Degrees along the capsules' middle radius for ``px``."""
    return math.degrees(px / _CAPSULE_MID)


CAPSULE_BUTTON_DEG = _deg(25.0)      # each capsule button (Constant, Distance / Time, distribution)
CAPSULE_VALUE_DEG = _deg(52.0)       # each value (spacing and jitter alike)
# A capsule of several segments loses half the group gap at each outer end (Dial._split):
# its arc includes that, so the segments are drawn exactly as wide as above.
_CAPSULE_ENDS = 2.0 * _deg((GROUP_GAP - DIAL_GAP) * 0.5)
# Between the capsules: their own end insets make a group gap already; the single round
# buttons (Constant, Alphalock: no end insets) keep TOGGLE_GAP from their neighbours.
CAPSULE_GAP_DEG = 0.0
TOGGLE_GAP = _deg(6.0)
TOGGLE_DEG = _deg(36.0)              # Constant and Alphalock: one round button each, alike
BOTTOM_RIGHT_START = 278.0           # right of the Blend drop (the group keeps about as far from the palette)
JITTER_ARC = (BOTTOM_RIGHT_START, BOTTOM_RIGHT_START + CAPSULE_BUTTON_DEG + CAPSULE_VALUE_DEG + _CAPSULE_ENDS)
JITTER_WEIGHTS = (CAPSULE_BUTTON_DEG, CAPSULE_VALUE_DEG)                        # button : value
SPACING_ARC = (JITTER_ARC[1] + CAPSULE_GAP_DEG,
               JITTER_ARC[1] + CAPSULE_GAP_DEG + CAPSULE_BUTTON_DEG + CAPSULE_VALUE_DEG + _CAPSULE_ENDS)
SPACING_WEIGHTS = (CAPSULE_BUTTON_DEG, CAPSULE_VALUE_DEG)   # mode : value
# Past the spacing, two round buttons of the same shape, not connected: the spacing's Constant
# toggle, then (above it) Alphalock -- below the palette's start (15 degrees).
ALPHA_LOCK_RING = (CORNER_INNER, CORNER_INNER + (BRUSH_MODE_RING[1] - BRUSH_MODE_RING[0]))
CONSTANT_RING = ALPHA_LOCK_RING
CONSTANT_ARC = (SPACING_ARC[1] + TOGGLE_GAP, SPACING_ARC[1] + TOGGLE_GAP + TOGGLE_DEG)
ALPHA_LOCK_ARC = (CONSTANT_ARC[1] + TOGGLE_GAP, CONSTANT_ARC[1] + TOGGLE_GAP + TOGGLE_DEG)
CAPSULE_ROUND = 11.0                 # their ends' corner radius (half the depth is too round for the buttons)
SLIDER_TEXT_SIZE = 10.5              # the spacing / jitter values written along the arc (unscaled px)
CAPSULE_ICON_SIZE = 24.0             # the spacing mode / jitter button icons: at most this big
FALLOFF_FIELD_GAIN = 0.25            # the falloff field's marker moves this fraction of the pointer's motion
TINT_JITTER = (0.95, 0.60, 0.80)     # pink
# Bottom left, a capsule along the circle: Windows, Save, Grid (ending before the Blend drop).
BOTTOM_LEFT_INNER = CORNER_INNER
BOTTOM_LEFT_RING = (BOTTOM_LEFT_INNER, SQUARE_HALF - 2.0)
BOTTOM_LEFT_ARC = (192.0, 252.0)
_BL_SHARE = (BOTTOM_LEFT_ARC[1] - BOTTOM_LEFT_ARC[0]) / 3.0
WINDOWS_ARC = (BOTTOM_LEFT_ARC[0], BOTTOM_LEFT_ARC[0] + _BL_SHARE)   # Windows' share
# The Windows popup: a ring over the dial's inner ring (around the Size knob, hiding the
# inner ring while open). Entries counter-clockwise from WINDOW_RING_START, each the same
# angle; their order roughly follows where the old corner buttons sat.
WINDOW_RING = INNER_RING
WINDOW_RING_COVER = OUTER_RING[1]    # the backdrop reaches this far: hides both rings (the tools too)
WINDOW_RING_START = 165.0            # Settings at the bottom left, by the Windows button
WINDOW_RING_BACKDROP = (0.16, 0.16, 0.16, 0.97)
# Its outer ring (over the dial's outer ring): further windows, WINDOW_OUTER_STEP degrees
# each from WINDOW_OUTER_START -- Tool Settings outside Special, Backup outside Settings.
WINDOW_OUTER_RING = OUTER_RING
WINDOW_OUTER_START = 105.0
WINDOW_OUTER_STEP = 60.0
WINDOW_LAYERS_START = 45.0           # Layers: outside Palettes (top right of the ring)
WINDOW_BRUSHLIB_START = 345.0        # Brushes (custom brushes): outside Color (right of the ring)
WINDOW_ANIMATION_START = 225.0       # Animation: outside Mask (bottom right of the ring)
TINT_WINDOWS = (0.62, 0.70, 0.95)
TINT_HELP = (0.45, 0.78, 1.00)
TINT_ALERT = (1.00, 0.35, 0.25)    # the crash notice '!' (in place of the '?'): red
# The help button ('?', opens the Help window): a round pen-style button in the free pocket of
# the bottom-left corner, on the diagonal between the Windows / Save / Grid capsule and the
# padlock in the square's cut corner. Unscaled px from the dial's center.
HELP_BUTTON_RADIUS = 12.5
HELP_BUTTON_ANGLE = 225.0
MENU_TOP_BUTTONS_GAP = 4.0
# The Modifiers button: a round bubble right outside the palette band, on its right side.
MODIFIERS_BUTTON_ANGLE = 30.0
MODIFIERS_BUTTON_DISTANCE = PALETTE_INNER + PALETTE_DEPTH + DIAL_GAP + HELP_BUTTON_RADIUS
# The X (collapse the menu): bottom left with the '?', past the bottom-left capsule -- as far
# from the capsule's outer edge as the '?' is.
CLOSE_BUTTON_ANGLE = 241.0
# The Gradient button: a round bubble in the free wedge right above the Windows button (between
# the color corner ending at 180 degrees and the bottom-left capsule from 192).
GRADIENT_BUTTON_ANGLE = (COLORS_ARC[1] + BOTTOM_LEFT_ARC[0]) * 0.5
GRADIENT_BUTTON_DISTANCE = (CORNER_INNER + SQUARE_HALF) * 0.5
GRADIENT_BUTTON_RADIUS = 14.0        # a little larger than the '?'
HELP_BUTTON_DISTANCE = (BOTTOM_LEFT_RING[1] + SQUARE_HALF * math.sqrt(2.0) - CORNER_CHAMFER / math.sqrt(2.0)) * 0.5
GRID_DRAG_PX = 120.0                 # unscaled px of vertical drag for 0 -> 100 % grid opacity
TINT_GRID = (0.55, 0.78, 0.95)
TINT_SAVE = (0.45, 0.80, 0.45)
TINT_MASK = (0.78, 0.52, 1.00)
TINT_VIEW = (0.40, 0.85, 0.95)
TINT_EXTRAS = (0.35, 0.95, 0.75)
# The Extras window's categories: tools in the pen menu's tool blue, then one tint per kind of setting.
TINT_EXTRAS_TOOLS = TINT_TOOLS        # Fill / Edges / AO
TINT_EXTRAS_SOURCE = TINT_MASK        # UV Islands / Mesh Parts (what the mask chooses too)
TINT_EXTRAS_EDGES = TINT_MODES        # which model edges: Angle / All / Marked
TINT_EXTRAS_OPTIONS = TINT_CUSTOM     # placement, Fade, Curve
TINT_EXTRAS_VALUES = TINT_EXTRAS      # the sliders
TINT_EXTRAS_ALL = (0.95, 0.30, 0.30)  # All (every island / part at once): red, like the Mask window's Clear
TINT_BRUSHES = (0.95, 0.55, 0.30)   # the Brushes window (special brushes): rust orange
TINT_BACKUP = (0.45, 0.80, 0.55)    # the Backup window (texture backup): green
TINT_TOOL_SETTINGS = (0.70, 0.62, 0.95)   # the Tool Settings window: lavender
TINT_ANIMATION = (0.95, 0.45, 0.70)      # the Animation window (animated layers): pink
TINT_LAYERS = (0.55, 0.75, 1.00)    # the Layers window (texture layers): light blue
# FX layers by category (model/layer_fx.py CATEGORIES): their rows, the FX popup, the FX Settings window.
FX_TINTS = {'COLOR': (0.95, 0.45, 0.85),    # Color: magenta
            'TONE': (0.98, 0.78, 0.30),     # Tone: amber
            'PIXEL': (0.45, 0.90, 0.45),    # Pixel Art: green
            'DETAIL': (0.40, 0.70, 1.00),   # Detail: blue
            'EDGES': (1.00, 0.50, 0.35)}    # Edges: coral
TINT_FX = (0.75, 0.55, 1.00)                # FX in general (no category): violet
MASK_PICK_HINT = "Mask: Pick taps, Add / Remove paints faces (tap the tool again: done)"
DRAG_THRESHOLD = 6.0                 # unscaled px a color must be dragged before it counts as a drag (else: tap)
BLEND_ENTRY_SIZE = (84.0, 26.0)      # Blend flyout: a mode ...
BLEND_STAR_SIZE = (24.0, 26.0)       # ... and its favorite star on the right
BLEND_STAR_GAP = 2.0
STAR_COLOR = (1.00, 0.80, 0.25)      # a favorite's star (gold)
FALLOFF_PREVIEW_SIZE = 56.0          # the falloff disc beside the readout while the field is dragged

CORNER_RADIUS = 6.0     # lock / X in the elements' top corners (drawn); taps hit a larger area
CLOSE_BUTTON_DISTANCE = HELP_BUTTON_DISTANCE - HELP_BUTTON_RADIUS + CORNER_RADIUS
CORNER_HIT = 9.0
CORNER_INSET = 4.0
PANEL_PADDING = 4.0
SHAPE_PAD = 5.0          # shaped window backgrounds reach this far past the parts, unscaled px
CORNER_CAP = 0.6       # a window's rounded corners: at most this share of the resize triangle's legs
# The menu's default spot keeps this far from the editor edge (unscaled px; the panel padding is inside it).
EDGE_GAP = 0.3 * 2.0 * 19.0


def clamp_scale(name, scale):
    lo, hi = SCALE_LIMITS[name]
    return max(lo, min(hi, scale))
