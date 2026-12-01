"""Help mode texts of the pen UI, by widget key (``kit.help.HelpCatalog``).

Entries are ``(title, description, notes...)`` tuples. Keys are the widgets' ``key``s
(``'UNDO'``), ``fnmatch`` patterns for numbered / per-window widgets (``'PALETTE_*'``,
``'*_LOCK'``) or resolvers for keys built from data: the tools (``TOOL_<id>``), blend
modes, falloff presets and the Settings window's buttons (``SET_<property>[_<item>]``,
explained by the Blender property's own description).

A control without its own entry is explained by its container: the window's background
(``<NAME>_PANEL``) explains the whole window. To document a new control, give it a
``key`` and add an entry here (or pass ``help=`` to the widget).
"""

from ...kit import HelpCatalog, HelpEntry
from ....model import blend_modes
from ....model import falloff as falloff_model

# ---- windows (their background) ----------------------------------------------------------

WINDOWS = {
    'BAR_PANEL': ("Pen Menu",
                  "Everything for painting with a pen in one dial: size in the middle, tools, "
                  "sliders, colors, falloff and the windows around it.",
                  "Drag the empty background to move the menu; the triangle bottom right resizes it.",
                  "End help mode with the Help mode toggle in the Help window (the ? next to the padlock)."),
    'COLOR_PANEL': ("Color Selector",
                    "Picks the color the pen paints (the primary, or the secondary while the RMB "
                    "lock is on).",
                    "Every part is swiped like a touchpad; a tap jumps to where it lands.",
                    "The change applies when the pen lifts."),
    'MASK_PANEL': ("Mask",
                   "Limits painting to chosen UV islands or mesh parts; everything else is protected.",
                   "Works for every tool, also the Filling tools of the Special window."),
    'VIEW_PANEL': ("View",
                   "Turns the 3D view with taps instead of the mouse wheel / middle button.",
                   "In the Image Editor only Fit, Center, zoom and 1:1 apply."),
    'SETTINGS_PANEL': ("Settings",
                       "The add-on's settings, by category (the icons on top); the same as the "
                       "settings popup in the N-panel."),
    'LIBRARY_PANEL': ("Palettes",
                      "The palette library: palettes stored for every project (palettes.json), "
                      "copied in and out of the project's 24 palettes.",
                      "Drag palettes between the library list and the palette band."),
    'BRUSHES_PANEL': ("Special",
                      "Top line: brushes with their own behavior -- Particles, Rust, Noise Blur, Pull, Repair. "
                      "Bottom line: the Filling tools, acting on a whole UV island or mesh part at once -- "
                      "Fill, Edges, Ambient Occlusion.",
                      "The button on the right opens the Tool Settings window.",
                      "Size, strength, alpha, M and the falloff stay on the pen menu, per tool."),
    'FXSETTINGS_PANEL': ("FX Settings",
                         "The settings of the active FX layer: the texture updates while you change them.",
                         "Open it with an FX layer's settings button in the Layers list (where other layers "
                         "have their padlock; tapped again: closes it) or its row's ... menu. Choose another FX "
                         "layer and it follows.",
                         "The FX layers' colors and icons show their kind: Color, Tone, Pixel Art, Detail, Edges."),
    'FXSET_HOOK': ("Apply Only to Layer Below",
                   "Puts the FX layer on the pixel layer right below it, as its child (listed indented under "
                   "it): it filters only that layer -- before the layer's opacity and mask. Tapped again "
                   "(Apply to All Below): out of it, filtering every layer below again.",
                   "Several FX layers can sit on one layer; they move, hide and duplicate with it. You can also "
                   "drag an FX row onto the middle of a layer's row."),
    'FXSET_RESET': ("Reset to Defaults", "The filter's settings back to their defaults (undoable)."),
    'FXSET_*': ("FX Setting", "A setting of the active FX layer: the texture updates while you change it.",
                "A color: tap to take the brush color. Quantize: Use Active Palette takes the palette's colors."),
    'ANIMATION_PANEL': ("Animation",
                        "Plays the animated layers of the shown texture and sets the frame shown -- painting goes "
                        "to that frame.",
                        "Make a layer animated in the Layers window: its Layer button > 2x2 / 3x3 / 4x4 ..."),
    'ANIM_PREV': ("Previous Frame", "Shows the frame before (from the first: the last)."),
    'ANIM_NEXT': ("Next Frame", "Shows the next frame (after the last: the first)."),
    'ANIM_PLAY': ("Play / Pause", "Plays the animation in a loop; tap again to stop on the frame shown."),
    'ANIM_FRAME': ("Frame", "The frame shown (and painted). Tap the ring to jump, drag for fine steps."),
    'ANIM_FPS': ("Speed", "Frames per second while playing (stored with the texture)."),
    'ANIM_FRAMES': ("Frames", "Every frame, laid out like the N x N sheet: tap one to show it, drag across to scrub."),
    'MODIFIERS_PANEL': ("Modifiers",
                        "What changes from stamp to stamp (and stroke to stroke), for every brush. On the left "
                        "the modifiers by group -- Stroke, Shape, Color, Random -- a tap shows one's settings "
                        "on the right; a green dot: it is on.",
                        "The amount is the tool's M value (0: off); the general spacing and the pen pressure "
                        "are not scaled.", "Only stamp brushes use them (Square, Circle, Spray, Eraser)."),
    'MOD_PAGE_SPACING': ("Spacing", "When the stroke stamps (not scaled by M)."),
    'MOD_PAGE_PATTERN': ("Pattern", "Size / Strength / Alpha / M follow a curve along the stroke, repeating."),
    'MOD_PAGE_FADE': ("Fade In / Out", "The stroke ramps up at its start and down after a length."),
    'MOD_PAGE_SPEED': ("By Speed", "Size / Strength / Alpha / M by the stroke's speed, each with its own curve."),
    'MOD_PAGE_PRESSURE': ("Pen Pressure", "What the pen's pressure scales: Size, Strength, Alpha, M."),
    'MOD_PAGE_JITTER': ("Jitter", "Random per stamp: its place (Scatter: several per step), size, strength, "
                                  "alpha, hue, saturation, brightness -- each on / off with its range and its own "
                                  "distribution."),
    'MOD_PAGE_DITHER': ("Dither", "Stamps paint only the pixels of a checker / Bayer pattern."),
    'MOD_PAGE_EDGE': ("Edge Color", "Inside every stamp the color shifts toward the other color at its edge."),
    'MOD_PAGE_STEP': ("Step", "Every stroke paints the tertiary color, then the tertiary point moves on."),
    'MOD_PAGE_PALETTE': ("Palette Cycling", "Stamps take the active palette's colors."),
    'MOD_PAGE_RANDOM': ("Random", "Every stroke starts with random color / size / strength / alpha offsets."),
    'MOD_*_STATE': ("On / Off", "Green: the modifier is on; red: it is off."),
    'MOD_SPACING_MODE_*': ("Spacing Mode", "Distance: a stamp every N pixels. Time: a stamp every N ms while "
                                           "held."),
    'MOD_DITHER_PATTERN_*': ("Dither Pattern", "Checker: every other pixel. Bayer: an ordered 4 x 4 pattern, the "
                                               "Level sets how many pixels."),
    'MOD_PALETTE_MODE_*': ("Palette Mode", "Along: the next color every N pixels. Stroke: one color per stroke, "
                                           "the next each stroke. Random: a color per stamp."),
    'MOD_SPACING_VALUE': ("Spacing", "The distance (px) or interval (ms) between stamps. Not scaled by M."),
    'MOD_SPACING_CONSTANT': ("Constant", "Every pixel once per stroke, no build-up."),
    'MOD_PATTERN': ("Pattern On", "Stamps follow the pattern's curve, repeating every Length pixels."),
    'MOD_PATTERN_CURVE': ("Pattern Curve", "Opens the pattern's curve with presets (Pulse, Dash, Dots ...)."),
    'MOD_PATTERN_LENGTH': ("Pattern Length", "Pixels of stroke one repeat of the pattern spans."),
    'MOD_FADE': ("Fade On", "The stroke ramps up over In pixels; after After pixels it ramps down over Out."),
    'MOD_FADE_IN': ("Fade In", "Pixels of stroke over which it ramps up (0: none)."),
    'MOD_FADE_OUT_AFTER': ("Fade Out After", "Pixels of stroke before the fade out starts."),
    'MOD_FADE_OUT': ("Fade Out", "Pixels of stroke over which it ramps down to nothing (0: none)."),
    'MOD_SPEED': ("By Speed On", "The stroke's speed changes the targets switched on below, each by its curve."),
    'MOD_SPEED_MAX': ("Full Effect Speed", "Pixels per second at which the effect is complete."),
    'MOD_SPEED_*_CURVE': ("By Speed Curve", "This target's curve (a preview): x = the speed (0 at rest, 1 at Full "
                                            "effect), y = the factor. Falling: faster = less; rising: faster = more. "
                                            "Tap to edit it."),
    'MOD_PRESSURE_MIN': ("Minimum Pressure", "The multiplier at the lightest touch (0: pressure is the "
                                             "multiplier)."),
    'MOD_JIT_*_CURVE': ("Jitter Distribution", "This channel's distribution (a preview): tap to edit it in the "
                                               "jitter's curve window -- how big the shifts are, mostly small / even / "
                                               "mostly big."),
    'MOD_JIT_*_RANGE': ("Jitter Range", "How far this channel shifts at most, either way (x M)."),
    'MOD_JIT_PLACE': ("Jitter: Place", "Stamps land at random around the stroke, within the Radius (per tool, x M)."),
    'MOD_JIT_SIZE': ("Jitter: Size", "Every stamp a random size around the brush size."),
    'MOD_JIT_STRENGTH': ("Jitter: Strength", "Every stamp a random strength around the tool's."),
    'MOD_JIT_ALPHA': ("Jitter: Alpha", "Every stamp a random alpha around the tool's."),
    'MOD_JIT_HUE': ("Jitter: Hue", "Every stamp shifts its hue at random."),
    'MOD_JIT_SATURATION': ("Jitter: Saturation", "Every stamp shifts its saturation at random."),
    'MOD_JIT_VALUE': ("Jitter: Brightness", "Every stamp shifts its brightness at random."),
    'MOD_JITTER_RADIUS': ("Jitter Radius", "Stamps land at random within this many pixels of the stroke (x M)."),
    'MOD_SCATTER': ("Scatter", "Stamps per spacing step, each jittered on its own (needs a jitter radius)."),
    'MOD_DITHER': ("Dither On", "Stamps paint only the pixels of the pattern."),
    'MOD_DITHER_PATTERN': ("Dither Pattern", "Checker (every other pixel) or Bayer (an ordered 4 x 4 pattern, "
                                             "Level sets how many pixels). A tap steps."),
    'MOD_DITHER_SIZE': ("Dither Pixel Size", "How big the pattern's cells are: 1 = single pixels, 2 = 2 x 2 "
                                             "blocks, ..."),
    'MOD_DITHER_LEVEL': ("Dither Level", "Bayer: the share of pixels painted."),
    'MOD_DITHER_INVERT': ("Invert", "The other pixels of the pattern."),
    'MOD_EDGE': ("Edge Color On", "Inside every stamp the color shifts from its center toward the other color "
                                  "at the outer pixels (left button: toward the secondary, right: the primary).",
                 "The Gradient's distribution curve shapes it (x = center .. edge)."),
    'MOD_EDGE_GRADIENT': ("Edit the Gradient", "Opens the Gradient window with Edge Color's gradient."),
    'MOD_STEP': ("Step On", "Every stroke paints the tertiary color, and the tertiary point on the pen menu's "
                            "gradient moves on by 1 / x after it (its marker shows the step)."),
    'MOD_STEP_COUNT': ("Step Size", "1 / x of the gradient per stroke."),
    'MOD_STEP_FLIP': ("Flip", "Start at the secondary color and step toward the primary."),
    'MOD_STEP_MODE_*': ("At the End", "Clip: stops at the end of the gradient. Repeat: starts over at the other "
                                      "end. Ping-Pong: turns around."),
    'MOD_STEP_RESET': ("Reset", "The tertiary point back to the start; the dot shows the next stroke's color."),
    'MOD_PALETTE': ("Palette On", "Stamps take the active palette's colors."),
    'MOD_PALETTE_MODE': ("Palette Mode", "Along: the next color every Length pixels. Stroke: one color per "
                                         "stroke, the next each stroke. Random: per stamp. A tap steps."),
    'MOD_PALETTE_LENGTH': ("Palette Length", "Pixels of stroke per color (Along)."),
    'MOD_RANDOM': ("Random On", "Every stroke starts with random offsets, up to the ranges below (x M)."),
    'MOD_RANDOM_HUE': ("Random Hue", "Each stroke shifts its hue by up to this many degrees."),
    'MOD_RANDOM_SATURATION': ("Random Saturation", "Each stroke shifts its saturation by up to this much."),
    'MOD_RANDOM_VALUE': ("Random Brightness", "Each stroke shifts its brightness by up to this much."),
    'MOD_RANDOM_SIZE': ("Random Size", "Each stroke changes its size by up to this share."),
    'MOD_RANDOM_STRENGTH': ("Random Strength", "Each stroke changes its strength by up to this share."),
    'MOD_RANDOM_ALPHA': ("Random Alpha", "Each stroke changes its alpha by up to this share."),
    **{f'MOD_{group}_{t}': (f"{label}: {t.title()}", f"{label} changes the stamps' {t.lower()}.")
       for group, label in (('PATTERN', "The pattern"), ('FADE', "The fade"), ('SPEED', "The speed"),
                            ('PRESSURE', "The pen pressure"))
       for t in ('SIZE', 'STRENGTH', 'ALPHA', 'MODIFIER')},
    'GRADIENT_PANEL': ("Gradient",
                       "A gradient editor like a color ramp: color stops along the bar, each with its color "
                       "(custom, or the stamp's / the other button's / primary / secondary / tertiary color), "
                       "alpha, and how it blends to the next one.",
                       "Today it is Edge Color's (the active tool's): from a stamp's center to its edge."),
    'GRADIENT_BAR': ("Gradient", "Press a marker to choose a stop and drag it along; drag it into the trash (above "
                                 "the bar) to remove it."),
    'GRADIENT_WELL': ("New Stop", "Drag a new stop out of here onto the bar (let go off the bar: none is added)."),
    'GRADIENT_TRASH': ("Trash", "Drop a stop's marker here to remove it (two stay at least)."),
    'GRADIENT_INTERP': ("To the Next Point", "Opens the list: how the chosen stop blends on to the next one."),
    'GRADIENT_FLIP': ("Flip", "Mirrors the gradient (left <-> right)."),
    'GRADIENT_SPACE_*': ("Color Space", "RGB mixes red, green and blue; HSV mixes hue (the short way around), "
                                        "saturation and value."),
    'GRADIENT_SOURCE_*': ("Its Color", "Where the chosen stop's color comes from: the stamp's own color, the other "
                                       "button's, the primary, secondary or tertiary color -- or a custom one."),
    'GRADIENT_SOURCE': ("Its Color", "Opens the list: where the chosen stop's color comes from."),
    'GRADIENT_SWATCH': ("Color", "The chosen stop's color now. Tap: Edit."),
    'GRADIENT_EDIT': ("Edit / Exit", "The stop becomes custom (in the color it has) and its color goes on the main "
                                     "color: the color wheel edits the stop. Choosing another custom stop edits "
                                     "that one; Exit -- or choosing a stop that is not custom, closing the window -- "
                                     "puts the old main color back."),
    'GRADIENT_POSITION': ("Position", "Where the chosen stop sits on the gradient, in percent: type a number."),
    'GRADIENT_ALPHA': ("Alpha", "How opaque the gradient is at the chosen stop."),
    'GRADIENT_INTERP_*': ("Blend", "How the chosen stop goes on to the next: Linear, Ease, Smooth -- or Constant: "
                                   "its color up to the next stop."),
    'GRADIENT_MID': ("Midpoint", "Where between the chosen stop and the next the mix is half way."),
    'GRADIENT_PRESET_*': ("Gradient Preset", "Tap to use it. The built-ins, and your own (kept for every project)."),
    'GRADIENT_SAVE': ("Save as Preset", "Keeps this gradient in gradient_presets.json (every project)."),
    'GRADIENT_DELETE_PRESET': ("Delete Preset", "Removes the chosen preset of yours (asks first)."),
    'TOOLSETTINGS_PANEL': ("Tool Settings",
                           "The options of the selected tool -- or of the Filling tool tapped last in the "
                           "Special window -- shared ones first.",
                           "Knobs: tap the ring to set a value, drag for fine control (farther out = finer)."),
    'TOOLSETTINGS_EMPTY': ("Tool Settings", "This tool has no options here yet: its size, strength and "
                                            "falloff are on the pen menu."),
    'HELP_PANEL': ("Help",
                   "Its Help mode toggle switches the explanations on / off -- they stay on when you "
                   "close the window: point at anything to see what it does.",
                   "Placement, size and opacity of the help box are set here."),
    'BRUSHLIB_PANEL': ("Brushes",
                       "The brushes: every painting tool and your custom brushes. Tap one to paint with it.",
                       "A custom brush is a tool with all its settings stored (size, values, spacing, "
                       "falloff, blend, color shift ...) and its own icon.",
                       "Custom brushes are kept in custom_brushes.json in the add-on folder (every project)."),
    'BRUSHEDIT_PANEL': ("Brush Edit",
                        "The current brush's settings. Reset goes back to the saved values, Save stores "
                        "the current ones (gray until something changed).",
                        "Per value: Global / Own (the shared value or this brush's), the value, and the "
                        "reset arrow (crossed out: Reset leaves it alone; a dot: changed).",
                        "Built-in tools show the settings they have; name, icon and color shift are "
                        "custom brushes only."),
    'LAYERS_PANEL': ("Layers",
                     "Paint on layers above the texture, to work without destroying what is below "
                     "or to keep details apart. The texture always shows the merged result.",
                     "Each layer has its blend mode, opacity, lock and an optional mask -- and can be an "
                     "N x N tiled animation (its Layer button): play it in the Animation window.",
                     "Apply keeps the merged texture and removes the layers."),
    'LOG_PANEL': ("Log",
                  "The messages of the window whose log button opened it (the Layers window: "
                  "everything it reported), newest first.",
                  "Gray: info, orange: warning (a request refused), red: error (something went wrong).",
                  "x3: the same message came three times in a row."),
    'BACKUP_PANEL': ("Backup",
                     "A helper program keeps the unsaved textures in memory and writes them to disk "
                     "when Blender closes or crashes.",
                     "Restore lists the saves; a texture comes back undoable."),
    'CURVE_FALLOFF_PANEL': ("Falloff Curve",
                            "The active tool's custom falloff: x = distance from the brush center, "
                            "y = strength.",
                            "Opening it selects the Custom falloff."),
    'CURVE_JITTER_PANEL': ("Jitter Distribution",
                           "How far jittered stamps land from the stroke: x = random number, y = "
                           "share of the jitter radius."),
    'CURVE_PATTERN_PANEL': ("Spacing Pattern",
                            "The pattern along the stroke: x = along one repeat (its length in the Modifiers "
                            "window), y = the factor for Strength / Alpha / M."),
    'CURVE_SPEED_PANEL': ("By Speed Curve", "x = the stroke's speed (0 at rest, 1 at Full effect), y = the factor "
                                            "of the target (its name in the title)."),
    'CURVE_EXTRAS_PANEL': ("Filling Curve",
                           "The curve of the tool shown in the Special window: Fill's fade-out, "
                           "the Edges falloff or the AO occlusion curve."),
    'CURVE_FX_PANEL': ("Gradation Curves",
                       "The curve of the active Gradation Curves FX layer: x = the value below it (dark to light), "
                       "y = the value it becomes.",
                       "Opened with Edit Curve in the FX Settings window; the channel (RGB, Red, Green, Blue, "
                       "Alpha) is set there."),
    'FX_PANEL': ("FX",
                 "Every filter, by kind (Color, Tone, Pixel Art, Detail, Edges): tap a kind's title to fold it.",
                 "Tap a filter: a new FX layer above the active layer. Drag it into the Layers list: it lands "
                 "where the line shows -- on the middle of a pixel layer's row: only on that layer.",
                 "Open it with FX Window at the bottom of the Layers window."),
}

# ---- window frame ------------------------------------------------------------------------

FRAME = {
    '*_LOCK': ("Lock",
               "Locks the window in place: no moving, no resizing (the triangle disappears).",
               "Tap again to unlock."),
    '*_RESIZE': ("Resize",
                 "Drag to make the window larger or smaller.",
                 "ESC / right click while dragging: back to the size before."),
    '*_CLOSE': ("Close", "Closes the window. Open it again from the Windows ring."),
    '*_LENGTH': ("Length",
                 "Drag down to make the window longer (more rows), up to make it shorter.",
                 "ESC / right click while dragging: back to the length before."),
    'HIDE': ("Collapse", "Folds the pen menu into a small Pen tab; tap the tab to bring it back."),
    'PEN_TAB': ("Pen", "Opens the pen menu again."),
    'HELP_MODE': ("Help",
                  "Opens / closes the Help window. While its Help mode toggle is on (window open or "
                  "not), whatever is under the pointer is explained in a box like this one.",
                  "Everything keeps working meanwhile, so you can try a control while reading."),
    'CRASH_NOTICE': ("Blender Crashed",
                     "A session ended without closing normally (a crash or a power cut) and left "
                     "texture backups you have not looked at yet.",
                     "Tap: opens the Backup window with the newest of them chosen; the '?' comes back."),
    'HELP_HINT': ("Help", "Point at any control or window; switch Help mode off to end it (closing the "
                          "window keeps it on)."),
    'SET_HELP_ENABLED': ("Help Mode",
                         "Switches the explanations on / off; they stay on after closing the window."),
    'SET_HELP_PLACEMENT_FIXED': ("Fixed",
                                 "The box stays in one spot per window: underneath it, or another side "
                                 "with room -- the same side for all of that window's controls."),
    'SET_HELP_PLACEMENT_DYNAMIC': ("Dynamic",
                                   "The box goes beside the window, level with the control under the pointer."),
    'SET_HELP_PLACEMENT_CORNER': ("Corner", "The box is always in the editor's bottom-right corner."),
    'SET_HELP_SIZE': ("Size", "How large the help box's text is."),
    'SET_HELP_OPACITY': ("Opacity", "How opaque the help box's background is (lower: see the canvas through it)."),
    'LAYERS_LOG': ("Log",
                   "Opens the Log window with the Layers window's messages.",
                   "The dot: blinks orange on a warning (then stays orange), red on an error; "
                   "opening the log clears it until the next one."),
    'LOG_PREV': ("Newer", "The page of newer messages."),
    'LOG_NEXT': ("Older", "The page of older messages."),
    'LOG_CLEAR': ("Clear", "Deletes every message of this log (asks first)."),
    'LOG_ENTRY': ("Message", "Time, kind (info / warning / error), how often it came, and the text."),
    'BRUSHES_LOG': ("Log", "Shows / hides the status line under the tools: a hint for the shown brush, "
                           "or the result of the last Filling run."),
    'BRUSHES_STATUS': ("Status", "A hint for the shown brush, or the result of the last Filling run / what to do next."),
    'CONFIRM_YES': ("Confirm", "Does what the question above asks."),
    'CONFIRM_NO': ("Cancel", "Keeps everything as it is (ESC, right click or a tap outside do the same)."),
}

# ---- the pen menu ------------------------------------------------------------------------

MENU = {
    'TOOL_SLOT_EMPTY': ("Empty Tool Slot",
                        "Drag a tool here: from another slot, the Special window or the Brushes window."),
    'TOOL_SLOT_CUSTOM': ("Custom Brush", "A custom brush: tap to paint with it.",
                         "Drag it onto another slot to swap them, off the menu to empty the slot."),
    'KNOB_size': ("Size",
                  "The brush size. Press and drag up / down; the change is relative to where you "
                  "pressed.",
                  "While dragging, a preview of the brush at the current zoom shows beside the menu."),
    'SLIDER_strength': ("Strength",
                        "How strongly a stamp covers: the opacity per stamp. Press sets the value "
                        "from the distance to the center; drag keeps setting it."),
    'SLIDER_alpha': ("Alpha", "The alpha the brush writes (transparency of the painted pixels)."),
    'SLIDER_modifier': ("M (Modifier)",
                        "The tool's extra value: e.g. the spread of Smooth / Smear or the spray "
                        "density. What it does depends on the tool."),
    'UNDO': ("Undo", "Undoes the last stroke (Blender's undo, Ctrl+Z)."),
    'REDO': ("Redo", "Redoes what Undo took back (Ctrl+Shift+Z)."),
    'FALLOFF_FIELD': ("Falloff Shape",
                      "Swipe to shape the brush edge: toward the center = harder, outward = softer; "
                      "up = linear fade, down = sharp.",
                      "Touching it selects the Shape falloff for the active tool.",
                      "A tap jumps; ESC restores the shape from before."),
    'FALLOFF_CUSTOM': ("Custom Falloff", "Uses the tool's own falloff curve (edit it with Curve)."),
    'CURVE': ("Curve", "Opens the falloff curve window: draw or edit the active tool's custom falloff."),
    'ALPHA_LOCK': ("Alphalock", "Protects transparent pixels: only pixels that already have alpha get paint."),
    'SPACING_CONSTANT': ("Constant",
                         "Every pixel gets paint once per stroke: no build-up where stamps overlap.",
                         "Works with both spacing modes."),
    'SPACING': ("Spacing Mode",
                "Distance: a stamp every N pixels along the stroke. Time: a stamp every N "
                "milliseconds while the pen is down. A tap switches."),
    'SPACING_VALUE': ("Spacing",
                      "The distance (px) or time (ms) between stamps. Drag to open the radial slider."),
    'JITTER_VALUE': ("Jitter",
                     "Moves every stamp randomly up to this radius from the stroke. Drag to open "
                     "the radial slider."),
    'JITTER_CURVE': ("Modifiers",
                     "Opens the Modifiers window: the jitter, the spacing pattern, color modifiers, "
                     "random and more."),
    'MENU_MODIFIERS': ("Modifiers",
                       "Opens the Modifiers window: pattern, fade, speed, pressure, jitter, size, dither, color, "
                       "edge color, step, palette, random -- "
                       "what changes from stamp to stamp.", "Their amount is the tool's M value."),
    'MENU_GRADIENT': ("Gradient", "Opens the Gradient window: the gradient editor (Edge Color's gradient)."),
    'GRADIENT': ("Tertiary Color",
                 "A third color between primary and secondary: press / drag along the bar picks it "
                 "and the pen paints with it.",
                 "Tap the primary or secondary color to go back."),
    'PRIMARY': ("Primary Color",
                "The color the pen paints. Tap: paint with it (ends the RMB lock).",
                "With Drag Colors on, drag it onto a palette slot to store it."),
    'SECONDARY': ("Secondary Color",
                  "The right-button color. Tap: the pen paints with it (the RMB lock: the pen tip "
                  "acts as the right button)."),
    'PICKER_PRIMARY': ("Pick Primary", "Eyedropper: the next tap on the canvas picks the primary color."),
    'PICKER_SECONDARY': ("Pick Secondary", "Eyedropper: the next tap on the canvas picks the secondary color."),
    'TERTIARY': ("Tertiary Bubble",
                 "Shows the tertiary color. Tap: paint with it; tap again: back to the color before."),
    'SWAP': ("Swap", "Swaps the primary and the secondary color."),
    'HISTORY_*': ("Color History",
                  "The last painted colors, newest at the top. Tap one to paint with it."),
    'PALETTE_*': ("Palette Slot",
                  "Tap a color to paint with it; tap an empty slot to store the current color.",
                  "Drag a color onto a slot to store it; drag it off the menu to remove it.",
                  "In the palette view a slot holds a whole palette."),
    'PALETTE_DIVIDER': ("Palette", "Left of the line: the color history; right: the active palette."),
    'PALETTES': ("Palettes",
                 "Switches the band between the active palette's colors and the project's 24 "
                 "palettes (tap one to make it active)."),
    'BLEND': ("Blend Mode",
              "How paint mixes with the pixels below (Normal, Multiply, ...). Opens the list of "
              "all modes.",
              "Star a mode in the list to put it on the menu."),
    'SAVE_IMAGE': ("Save Image",
                   "Saves / packs the painted image (Settings > Pen > Save Image decides how) and packs "
                   "its layers and masks; a popup lists what was saved.",
                   "With 'Also save the project' on (Settings > Pen) the .blend is saved too.",
                   "A dot shows while the image or one of its layers has unsaved changes."),
    'GRID': ("Pixel Grid",
             "Tap: grid on / off. Drag up / down: its opacity.",
             "The number is the opacity in percent."),
    'WINDOWS': ("Windows",
                "Opens the Windows ring: Settings, Mask, View, Color, Palettes, Special, Tool Settings, Animation, "
                "Backup and Layers.",
                "Keep the pen down, slide onto an entry and lift -- or lift and tap one."),
    'WINDOW_RING': ("Windows Ring", "Tap a window to open / close it; tap outside to close the ring."),
    'RING_SETTINGS': ("Settings", "Opens the settings window."),
    'RING_MASK': ("Mask", "Opens the Mask window (paint only on chosen islands / parts). A dot: the mask is on."),
    'RING_VIEW': ("View", "Opens the View window: turn the 3D view with taps."),
    'RING_COLOR': ("Color", "Shows / hides the color selector."),
    'RING_PALETTES': ("Palettes", "Opens the palette library."),
    'RING_ANIMATION': ("Animation", "Opens the Animation window: play the animated layers, choose the frame."),
    'RING_TOOLSETTINGS': ("Tool Settings", "Opens the Tool Settings window: the options of the selected tool."),
    'RING_BRUSHES': ("Special", "Opens the Special window: the special brushes (Particles, Rust, Noise Blur, "
                                "Pull, Repair) and the Filling tools (Fill, Edges, AO on whole islands / parts)."),
    'RING_BACKUP': ("Backup", "Opens the texture backup window."),
    'RING_LAYERS': ("Layers", "Opens the Layers window: paint on layers, merge them into the texture."),
    'RING_BRUSHLIB': ("Brushes", "Opens the Brushes window: every tool and your custom brushes, Edit and "
                                 "Save as Preset."),
}

# ---- color selector ----------------------------------------------------------------------

COLOR = {
    'COLOR_PAD': ("Color Selector",
                  "Swipe any part like a touchpad: the field sets two values, the bars one.",
                  "A tap jumps to where it lands. The old color stays marked with a cross."),
    'COLOR_BUBBLE': ("Old / New",
                     "Left: the color before editing, right: the new one. Tap to accept the new "
                     "color (with Preview: to apply it)."),
    'COLOR_SHAPE': ("Layout", "Chooses the selector's shape: Sheet, Square, Triangle or Wheel."),
    'COLOR_SHAPE_*': ("Layout", "Use this shape for the color selector."),
    'COLOR_SLIDERS': ("Sliders", "Shows / hides the channel sliders, the hex field and Copy / Paste."),
    'COLOR_SPACE_*': ("Channels", "Shows / hides the sliders of this color model."),
    'COLOR_HEX': ("Hex", "The color as #rrggbb; tap to type a new one."),
    'COLOR_COPY': ("Copy", "Copies the color as hex to the clipboard."),
    'COLOR_PASTE': ("Paste", "Sets the color from a hex value in the clipboard."),
    'FIELD_*': ("Value", "Tap to type the channel's value."),
    'BLEND_STAR_*': ("Favorite",
                     "Stars the mode: favorites sit on the pen menu below Undo / Redo."),
}

# ---- Mask --------------------------------------------------------------------------------

MODEL_MASK_TEXT = ("A mask made of mesh faces: the layer shows on the chosen faces only. It starts with "
                   "the paint mask's choice (or every face).")
MODEL_MASK_NOTE = ("Edit Mask on: the Mask window's Pick, Add / Remove and Edit Mode tools change its faces. "
                   "Bake to Texture turns it into a mask you paint.")

MASK = {
    'MASKWIN_EDIT': ("Pick",
                     "Choose islands / parts: tap them on the canvas, drag across several.",
                     "ESC or right click ends choosing. While a layer's model mask is edited (Edit Mask), "
                     "every tool here changes that mask instead of the paint mask."),
    'MASKWIN_ADD': ("Add Brush",
                    "Paint faces on: every face under the circle (on screen) is chosen -- with the source, "
                    "its whole island / part.",
                    "Only faces you can see. [ / ] or Size: the circle's size. ESC ends."),
    'MASKWIN_REMOVE': ("Remove Brush",
                       "Paint faces off: every face under the circle (on screen) is dropped -- with the source, "
                       "its whole island / part.",
                       "Only faces you can see. [ / ] or Size: the circle's size. ESC ends."),
    'MASKWIN_BRUSH_SIZE': ("Brush Size", "Radius of the Add / Remove circle in screen pixels.",
                           "Its first half covers up to about 80 px for fine control."),
    'MASKWIN_EDIT_MODE': ("Edit Mode",
                          "Switches the mesh to Edit Mode with the mask's faces selected: choose faces with any "
                          "Blender selection tool, then press Finish (top of the viewport) to come back.",
                          "Cancel drops the change. Your own mesh selection and mode are put back."),
    'MASKWIN_MASK': ("Mask On / Off", "Only the chosen islands / parts get paint while it is on."),
    'MASKWIN_OPACITY': ("Stripe Opacity",
                        "How visible the red stripes over protected pixels are.",
                        "Its first half covers 0 .. 10 % for fine control."),
    'MASKWIN_SHOW': ("Show", "Red stripes over the protected pixels."),
    'MASKWIN_INVERT': ("Invert", "Protects the chosen islands / parts instead of the others."),
    'MASKWIN_GROW': ("Grow", "Extra pixels around each chosen island / part (covers seams)."),
    'MASKWIN_CLEAR': ("Reset", "Forgets all chosen islands / parts (asks first)."),
    'MASKWIN_SOURCE': ("Source",
                       "What you choose: UV islands, connected mesh parts, sharp areas (split at "
                       "edges sharper than the Sharp angle) or single faces. A tap steps."),
    'MASKWIN_SHARP_ANGLE': ("Sharp Angle", "Edges sharper than this split the mesh into sharp areas."),
}

# ---- View --------------------------------------------------------------------------------

VIEW = {
    'VIEW_FRONT': ("Front", "View from the front."),
    'VIEW_TOP': ("Top", "View from above."),
    'VIEW_BOTTOM': ("Bottom", "View from below."),
    'VIEW_LEFT': ("Left", "View from the left."),
    'VIEW_RIGHT': ("Right", "View from the right."),
    'VIEW_BACK': ("Back", "View from behind (the face behind Front)."),
    'VIEW_ROLL_LEFT': ("Roll Left", "Rolls the view 15 degrees."),
    'VIEW_ROLL_RIGHT': ("Roll Right", "Rolls the view 15 degrees the other way."),
    'VIEW_LEVEL': ("Level", "Removes the roll: world up is up on screen."),
    'VIEW_FIT': ("Fit", "Zooms until the object fills the view, centered on it."),
    'VIEW_ORBIT_*': ("Orbit", "Turns the view 15 degrees around the object."),
    'VIEW_ZOOM_IN': ("Zoom In", "Zooms in one step."),
    'VIEW_ZOOM_OUT': ("Zoom Out", "Zooms out one step."),
    'VIEW_CENTER': ("Center", "Centers the view on the object without zooming."),
    'VIEW_PERSPECTIVE': ("Perspective / Ortho", "Switches between perspective and orthographic view."),
    'VIEW_COMPACT': ("Compact", "Hides / shows the right dial (orbit and zoom)."),
    'VIEW_AUTOFIT': ("Auto Fit", "Re-fits the object after every orient, orbit or roll."),
    'VIEW_ONE_TO_ONE': ("1:1", "Image Editor: one image pixel per screen pixel."),
}

# ---- Filling -----------------------------------------------------------------------------

FILLING = {
    'EXTRAS_SOURCE': ("Source",
                      "What one run covers: a UV island, a connected mesh part or a sharp area. "
                      "A tap steps."),
    'EXTRAS_ALL': ("All", "Runs the shown tool on every island / part at once."),
    'EXTRAS_FILL': ("Fill",
                    "Arms Fill: tap an island / part on the canvas to fill it with one color.",
                    "Left button: primary, right: secondary. Tap Fill again to disarm."),
    'EXTRAS_EDGES': ("Edges",
                     "Arms Edges: paints primary along the model's edges, fading into secondary.",
                     "The band is equally wide on both sides of an edge."),
    'EXTRAS_AO': ("Ambient Occlusion",
                  "Arms AO: secondary in the open, primary in corners and crevices (ray traced)."),
    'EXTRAS_FILL_FADE': ("Fade", "The fill color also runs past the island / part into its neighbours, "
                                 "fading out (Fade width: how far)."),
    'EXTRAS_EDGE_FADE': ("Fade", "The edge band fades out toward its inner side instead of mixing into "
                                 "the secondary color."),
    'EXTRAS_AO_FADE': ("Fade", "Open areas keep their pixels: the opacity follows the AO curve."),
    'EXTRAS_*_CURVE_OPEN': ("Curve", "Opens the shown tool's curve with presets."),
    'EXTRAS_EXTRAS_FILL_WIDTH': ("Fade Width", "How far Fill's fade reaches past the island, in pixels."),
    'EXTRAS_EXTRAS_EDGE_WIDTH': ("Width", "Width of the edge band in pixels."),
    'EXTRAS_EXTRAS_EDGE_ANGLE': ("Angle", "Only edges sharper than this angle get a band (edge type Angle)."),
    'EXTRAS_EXTRAS_AO_SAMPLES': ("Rays", "Rays per pixel: more = smoother, slower."),
    'EXTRAS_EXTRAS_AO_DISTANCE': ("Distance", "How far occluders count, as a share of the mesh's size."),
    'EXTRAS_EDGE_CENTER': ("Placement",
                           "Symmetric: the band on both sides of the edge. Pixel line: a 1-texel "
                           "line right on the edge."),
    'EXTRAS_EDGE_KIND': ("Edge Type",
                         "Which edges count: sharper than the Angle, All, or those marked sharp. "
                         "A tap steps."),
    'EXTRAS_SHARP_ANGLE': ("Sharp Angle", "Edges sharper than this split the mesh into sharp areas."),
}

# ---- Special brushes ---------------------------------------------------------------------

SPECIAL = {
    'BRUSHES_SETTINGS': ("Tool Settings",
                         "Opens / closes the Tool Settings window: the options of the selected tool, or of "
                         "the Filling tool tapped last."),
    'BRUSHES_RUST_SCALE': ("Scale", "Size of the rust patches."),
    'BRUSHES_RUST_COVERAGE': ("Coverage", "How much of the area rusts: low = scattered patches."),
    'BRUSHES_PARTICLE_COUNT': ("Count", "Bodies thrown per stamp."),
    'BRUSHES_PARTICLE_BOUNCES': ("Bounces", "How often a body may bounce before it slides."),
    'BRUSHES_PARTICLE_SIZE': ("Size", "Radius of each dent in pixels."),
    'BRUSHES_PARTICLE_AMOUNT': ("Amount", "How strong the dents are."),
    'BRUSHES_NOISE_SCATTER': ("Scatter", "How far pixels jump."),
    'BRUSHES_NOISE_GRAIN': ("Grain", "Fewer samples: a noisier blur."),
    'BRUSHES_WATERCOLOR_WETNESS': ("Wetness",
                                   "How much the brush picks up and mixes the colors under it. Wetter paint "
                                   "also goes on thinner and runs more."),
    'BRUSHES_WATERCOLOR_LOAD': ("Load",
                                "How fast the brush refills with its color: 0 = runs dry and only smears "
                                "the colors along, 1 = always fresh paint."),
    'BRUSHES_WATERCOLOR_BLEED': ("Bleed", "How far the wet paint runs softly past the brush's edge."),
    'BRUSHES_REPAIR_TEXTURE': ("Texture",
                               "How much of the source's texture comes along; 0 = only a smooth fill."),
    'BRUSHES_PULL_SMOOTH': ("Pixel / Smooth", "Pixel keeps moved pixels crisp; Smooth resamples them."),
    'BRUSHES_PULL_MODE': ("Pull Mode",
                          "Drag moves pixels along; Pinch sucks them into the center, Push away "
                          "(right button: the opposite). A tap steps."),
    'BRUSHES_REPAIR_MODE': ("Repair Mode",
                            "Auto finds a matching patch nearby. Source: right click sets the source, "
                            "strokes copy from it (aligned)."),
}

# ---- Curve windows (CURVE_FALLOFF_*, CURVE_JITTER_*, CURVE_EXTRAS_*) and their popups -----

CURVES = {
    'CURVE_*_EDITOR': ("Curve",
                       "The curve from left (x = 0) to right (x = 1).",
                       "Edit: drag the dots. Drag a new dot from the well (top right) onto the "
                       "curve; drop a dot on the trash (bottom right) to delete it.",
                       "Draw: draw the curve from left to right; it becomes dots when the pen lifts."),
    'CURVE_*_EDIT': ("Edit", "Move, add and delete the curve's dots."),
    'CURVE_*_DRAW': ("Draw", "Draw the curve freehand from left to right."),
    'CURVE_*_RESET': ("Reset", "Back to the preset chosen last (or linear)."),
    'CURVE_*_GROUP_*': ("Preset Group", "Shows this group's presets on the right: a curve kind's, the Basic "
                                         "shapes or all of your own (Custom)."),
    'CURVE_*_SHOW_UNDER': ("Show Underneath", "The row under the curve shows this group's first presets."),
    'CURVE_*_FLIP_X': ("Invert X", "Mirrors the curve left <-> right."),
    'CURVE_*_FLIP_Y': ("Invert Y", "Mirrors the curve up <-> down."),
    'CURVE_*_QUICK_*': ("Preset", "Loads this preset (the row shows the set chosen in the Presets browser)."),
    'CURVE_*_PRESETS': ("Presets", "The preset browser: every group of presets -- each curve kind's, the Basic "
                                   "shapes, your own -- and Save / Delete your own (kept for every project)."),
    'CURVE_*_PRESET_*': ("Preset", "Loads this preset."),
    'CURVE_*_MANAGE': ("Save / Delete", "Store the current curve as a preset, or delete your own."),
    'CURVE_MANAGER': ("Save / Delete Presets",
                      "Store the current curve under a name, or delete presets you saved before.",
                      "Presets are shared by every project (curve_presets.json)."),
    'CURVE_MANAGER_NAME': ("Name", "The name to save the curve under."),
    'CURVE_MANAGER_SAVE': ("Save", "Saves the curve as a preset (Overwrite: replaces one with this name)."),
    'CURVE_MANAGER_LOAD_*': ("Preset", "Loads this saved preset."),
    'CURVE_MANAGER_DELETE_*': ("Delete", "Deletes this preset (tap twice)."),
}

# ---- Palettes library --------------------------------------------------------------------

LIBRARY = {
    'LIB_ACTIVE_PREVIEW': ("Active Palette", "The project's active palette."),
    'LIB_ACTIVE_COPY': ("Copy", "Copies the active palette to the clipboard (JSON with hex colors)."),
    'LIB_ACTIVE_PASTE': ("Paste", "Replaces the active palette from the clipboard (any #rrggbb list works)."),
    'LIB_ACTIVE_SAVE': ("Save to Library", "Stores the active palette in the library."),
    'LIB_PREV': ("Previous Page", "Shows the previous page of the library."),
    'LIB_NEXT': ("Next Page", "Shows the next page of the library."),
    'LIB_PASTE_NEW': ("Paste as New", "A new library palette from the clipboard."),
    'LIB_FROM_IMAGE': ("From Image",
                       "An image file's colors become a new project palette (more than 24: reduced)."),
    'LIB_ROW_*': ("Library Palette", "Tap: load it into the active slot. Drag it onto a palette slot."),
    'LIB_COPY_*': ("Copy", "Copies this library palette to the clipboard."),
    'LIB_DELETE_*': ("Delete", "Removes this palette from the library (asks first)."),
}

# ---- Layers ------------------------------------------------------------------------------

LAYERS = {
    'LAYERS_ENABLE': ("Enable Layers",
                      "Gives the texture layers: its pixels become the Background layer, new layers "
                      "go above it.", "The texture keeps showing (and saving) the merged result. "
                                      "A protected (linked) texture asks first, then uses a local "
                                      "copy of it with layers instead."),
    'LAYERS_ADD': ("New", "Opens a popup: a new Pixel Layer, a Group, a Mask Layer on the active "
                          "layer, or an existing image as a layer.", "FX layers come from the FX window."),
    'LAYERS_FX_WINDOW': ("FX Window", "Opens the FX window: every filter, to tap or to drag into the layer list."),
    'FX_FOLD_*': ("FX Kind", "Folds / unfolds this kind of filters."),
    'LAYERS_NEW_GROUP': ("Group", "Adds an empty group above the active layer.",
                         "Drag layers into it (onto the middle of its row), or use Layer > Put into a New Group. "
                         "A group's mode, opacity and mask apply to all its layers."),
    'LAYERS_FX_*': ("FX Layer", "Tap: adds this filter as an FX layer above the active layer. Drag it into the "
                                "Layers list: it lands where the line shows (on a pixel layer's row: only on it).",
                    "By kind, each with its color and icon: Color (Hue / Saturation, Color Overlay, ...), Tone "
                    "(Brightness / Contrast, Levels, Gradation Curves, Threshold), Pixel Art (Posterize, Quantize to a palette, "
                    "Pixelate), Detail (Blur, Sharpen, Noise), Edges (Outline, Drop Shadow)."),
    'LAYERS_GROUP': ("Put into a New Group", "The layer (a group with its layers) goes into a new group.",
                     "With several layers selected: all of them, together, in their order."),
    'LAYERS_GROUP_SELECTED': ("Group the Selection",
                              "Puts every selected layer into one new group, in their order; the group takes "
                              "the place of the topmost one."),
    'LAYERS_DESELECT': ("Deselect", "Only the active layer stays selected."),
    'LAYERS_PASSTHROUGH': ("Pass Through",
                           "On (new groups): the group's layers merge right onto the layers below it, so FX layers in the group "
                           "change those too. Off: the group is merged on its own first.",
                           "Either way the group's mask and opacity limit it."),
    'LAYERS_UNGROUP': ("Ungroup", "Removes the group; its layers stay where they are (its mask goes)."),
    'LAYERS_MERGE_GROUP': ("Merge Group", "The group becomes one pixel layer with what its layers show.",
                           "Its mode, opacity and mask stay on the new layer."),
    'LAYERS_NEW_IMAGE': ("Image as Layer", "Lists the project's images: tap one to add a copy of it as a "
                                           "new layer.", "Images of the texture's size come first, the ones open in an editor "
                                                         "first; other sizes are scaled (nearest neighbour). "
                                                         "Names starting with '.' are left out."),
    'LAYERS_IMAGE_*': ("Image", "Tap to add a copy of this image as a new layer above the active one.",
                       "The image itself stays as it is."),
    'LAYERS_IMAGE_PREV': ("Previous Page", "The previous page of images."),
    'LAYERS_IMAGE_NEXT': ("Next Page", "The next page of images."),
    'LAYERS_NEW_PIXEL': ("Pixel Layer", "Adds an empty layer above the active one and paints on it."),
    'LAYERS_NEW_MASK': ("Mask Layer",
                        "Adds a mask to the active layer and paints it: black hides, white shows.",
                        "Grayed out while the layer already has one."),
    'LAYERS_MORE': ("More", "Opens a popup: Merge Visible, Flatten and Apply Layers."),
    'LAYERS_DUPLICATE': ("Duplicate", "Copies the active layer (with its mask) above it.",
                         "An animated layer asks first (the dots): the whole layer, or only the frame shown."),
    'LAYERS_MENU_DUPLICATE': ("Duplicate", "Copies this layer (with its mask; a group with its layers) above it.",
                              "An animated layer asks first: the whole layer with every frame, or only the "
                              "current frame as a still layer."),
    'LAYERS_DUPLICATE_ANIMATION': ("Whole Layer", "A copy of the animated layer with all its frames."),
    'LAYERS_DUPLICATE_FRAME': ("Current Frame", "Only the frame shown now, as a new still layer above."),
    'LAYERS_MENU_ANIMATION': ("Animation", "Opens a popup: make the layer still or an N x N tiled animation, "
                                           "or open the Animation window."),
    'LAYERS_ANIM_STILL': ("Still", "A still layer (no animation). An animated layer keeps only the frame shown "
                                   "(asks first; undo brings the frames back)."),
    'LAYERS_ANIM_*': ("Animated Layer",
                      "Makes the layer an N x N tiled animation: N x N frames, each an image of the texture's "
                      "size. New frames start as copies of the last one; fewer frames ask first.",
                      "Play it and choose the frame in the Animation window; painting goes to the frame shown."),
    'LAYERS_EXPORT': ("Export", "A new image of the layer -- of an animated layer its sprite sheet: the frames as "
                                "N x N tiles, left to right, top to bottom.",
                      "It is not a layer: save it with Image > Save As."),
    'LAYERS_OPEN_ANIMATION': ("Animation Window", "Opens the Animation window: play the animated layers, choose "
                                                  "the frame shown."),
    'LAYERS_UP': ("Move Up", "Moves the active layer one step up.",
                  "Next to an open group it goes into it; at the top of its group it leaves it. A group moves "
                  "with its layers."),
    'LAYERS_DOWN': ("Move Down", "Moves the active layer one step down.",
                    "Next to an open group it goes into it; at the bottom of its group it leaves it."),
    'LAYERS_MERGE_DOWN': ("Merge Down",
                          "Merges the active layer into the one below (its mode, opacity and mask applied)."),
    'LAYERS_DELETE': ("Delete Layer", "Deletes the active layer (asks first; undoable).",
                      "Drag a layer's row onto it to delete that layer."),
    'LAYERS_RENAME_*': ("Rename", "Type the layer's new name: Enter or a tap elsewhere keeps it, Esc cancels."),
    'LAYERS_BLEND': ("Layer Mode", "How the active layer mixes with the layers below it. Tap for the list."),
    'LAYERS_BLEND_*': ("Layer Mode", "Tap to use this blend mode for the active layer.",
                       "Hovering a mode previews it on the texture; moving away puts the layer's "
                       "own mode back."),
    'LAYERS_OPACITY': ("Layer Opacity", "How strongly the active layer shows."),
    'LAYERS_SCROLL': ("Scroll", "Drag the thumb (or tap the track) to scroll the layer list.",
                      "The mouse wheel over the layers' group scrolls it too (also while a layer is dragged; "
                      "holding a dragged layer near or past the list's top / bottom edge scrolls it, the "
                      "faster the farther out); the bar on the window's bottom edge shows more / fewer rows."),
    'LAYERS_VISIBLE_*': ("Show / Hide", "Shows or hides the layer in the texture.",
                         "Hidden layers cannot be painted.",
                         "Press and drag up / down across other eyes: they all show / hide alike."),
    'LAYERS_ROW_*': ("Layer", "Tap to paint on this layer (a group / FX layer: its mask). Double tap: rename it.",
                     "Shift+tap adds it to the selection (on the active layer: removes it), Ctrl+tap selects every "
                     "layer from the active one to it. Selected layers move together and can be grouped. "
                     "Drag it up or down to change the order: a line shows where it lands -- in the group of the "
                     "layer below the line. Drop it on the middle of a group's row to put it into that group; drop "
                     "an FX layer on the middle of a pixel layer's row to apply it only to that layer. A group's "
                     "arrow (and a layer's, when it has FX layers) shows / hides what is in it. Drop it on Delete (the "
                     "trash in the toolbar) to delete it."),
    'LAYERS_LOCK_*': ("Lock / FX Settings", "Locks the layer's pixels: nothing paints on it.",
                      "An FX layer has its settings button here instead (its kind's icon): it opens the FX "
                      "Settings window on that layer.",
                      "Press and drag up / down across other padlocks: they all lock / unlock alike."),
    'LAYERS_MASK_*': ("Layer Mask",
                      "Tap to paint the mask (black hides, white shows); tap again to paint the layer.",
                      "Empty while the layer has no mask: its ... menu > Add Mask adds one."),
    'LAYERS_ROWMENU_*': ("Layer Menu",
                         "This layer's menu: Add Mask, FX Settings and Apply Only to Layer Below (FX layers), Put "
                         "into a New Group, Duplicate, Animation... (2x2 / 3x3 ..., the Animation window), Export.",
                         "Opening it makes the layer active."),
    'LAYERS_MENU_ADD_MASK': ("Add Mask", "Adds a mask to the layer and paints it: black hides, white shows.",
                             "A group's mask hides the whole group, an FX layer's limits its filter."),
    'LAYERS_MENU_FX': ("FX Settings", "Opens the FX Settings window on this FX layer."),
    'LAYERS_MENU_HOOK': ("Apply Only to Layer Below",
                         "The FX layer becomes a child of the pixel layer right below it and filters only that "
                         "layer; on a layer already: Apply to All Below (out of it again)."),
    'LAYERS_MENU_ADD_MODEL_MASK': ("Add Model Mask", MODEL_MASK_TEXT, MODEL_MASK_NOTE),
    'LAYERS_NEW_MODEL_MASK': ("Model Mask", MODEL_MASK_TEXT, MODEL_MASK_NOTE),
    'LAYERS_BAKE_MODEL_MASK': ("Bake to Texture",
                               "The model mask becomes an ordinary mask image: its faces are forgotten and you "
                               "paint it by hand (black hides, white shows)."),
    'LAYERS_UPDATE_MODEL_MASK': ("Update", "Draws the model mask again from its faces -- after you changed the "
                                           "mesh or its UVs."),
    'LAYERS_EDIT_MASK': ("Edit Mask", "Paint the mask instead of the layer: black hides, white shows.",
                         "A model mask is edited with the Mask window's selection tools instead (it opens)."),
    'LAYERS_USE_MASK': ("Use Mask", "Turns the mask on / off without deleting it."),
    'LAYERS_INVERT_MASK': ("Invert Mask", "Swaps shown and hidden parts."),
    'LAYERS_APPLY_MASK': ("Apply Mask", "Bakes the mask into the layer's transparency and removes it."),
    'LAYERS_DELETE_MASK': ("Delete Mask", "Removes the mask: the whole layer shows again."),
    'LAYERS_MERGE_VISIBLE': ("Merge Visible", "Merges every visible layer into one; hidden layers stay."),
    'LAYERS_FLATTEN': ("Flatten", "Merges everything into a single layer (hidden layers are dropped; asks first)."),
    'LAYERS_APPLY': ("Apply Layers",
                     "Finishes: the texture keeps the merged result, the layers are removed (asks first).",
                     "Undo brings the layers back."),
}

# ---- Backup ------------------------------------------------------------------------------

CUSTOM_BRUSHES = {
    'CBLIB_EDIT': ("Edit", "Opens the Brush Edit window: the current brush's settings, Reset and Save."),
    'CBLIB_PRESET': ("Save as Preset",
                     "Stores the current tool (or custom brush) with all its settings as a new custom brush "
                     "and paints with it.", "Give it a name and an icon in Brush Edit."),
    'CBLIB_TOOL_*': ("Tool", "A built-in tool: tap to paint with it (a custom brush in use ends: its "
                             "tool gets its own settings back)."),
    'CBLIB_CUSTOM_*': ("Custom Brush", "Tap to paint with it: its tool with all of its stored settings.",
                       "Switching away keeps its changes; Save in Brush Edit makes them the reset point."),
    'CBLIB_PAGE_*': ("Page", "Shows more custom brushes."),
    'CBEDIT_PREVIEW': ("Brush", "The current brush's icon. Tap: the Brushes window."),
    'CBEDIT_NAME': ("Name", "Tap to rename the custom brush."),
    'CBEDIT_RESET': ("Reset", "Back to the saved values. A value that uses the shared (global) value sets "
                              "the shared value.", "Values whose reset arrow is crossed out are kept."),
    'CBEDIT_SAVE': ("Save", "Stores the current values as the brush's saved values (what Reset goes back to).",
                    "Gray while nothing differs from the saved values."),
    'CBEDIT_MOVE_*': ("Move", "Moves the custom brush left / right in the Brushes window."),
    'CBEDIT_DELETE': ("Delete", "Deletes the custom brush (asks first). Its tool gets its own settings back."),
    'CBEDIT_TAB_MODIFIERS': ("Modifiers", "The brush's stroke modifiers: which are on and what they do. A custom "
                                          "brush keeps its tool's modifiers (Save / Reset like its other settings)."),
    'CBEDIT_VALUE_MODIFIERS': ("Modifiers", "Opens the Modifiers window: it edits this brush's (its tool's) "
                                            "modifiers."),
    'CBEDIT_TAB_*': ("Page", "Shows a group of the brush's settings."),
    'CBEDIT_GLOBAL_*': ("Global / Own",
                        "Global: the brush uses the shared value (changing it changes it for every tool "
                        "that uses it). Own: the brush keeps its own value.",
                        "Gray where it cannot switch (built-in tools keep shared settings shared)."),
    'CBEDIT_IGNORE_*': ("Reset This Value",
                        "On: Reset puts this value back. Off (crossed out): Reset leaves it alone.",
                        "A dot: the value differs from the saved one."),
    'CBEDIT_VALUE_*': ("Value", "The brush's value (or the shared one while Global is on)."),
    'CBEDIT_FALLOFF_*': ("Falloff", "Tap to use this falloff for the brush."),
    'CBEDIT_BLEND_*': ("Blend Mode", "Tap to paint with this blend mode."),
    'CBEDIT_ICON_*': ("Icon", "Which icon the custom brush shows: its tool's, a pixel icon drawn here, "
                              "or one of Blender's tool icons."),
    'CBEDIT_CANVAS': ("Pixel Icon", "The brush's 64 x 64 icon as it shows (with its hue / saturation / "
                                    "brightness).", "Draw with Tools paints it with the real tools."),
    'CBEDIT_PIXEL_DRAW': ("Draw with Tools",
                          "Shows the pixel icon in the Image Editor: paint it with every tool, as any "
                          "texture (a yellow frame marks the mode). Tap again (Done) to finish.",
                          "Needs Pixel Painter running in an Image Editor."),
    'CBEDIT_PIXEL_FROM_TOOL': ("From Tool Icon", "Copies the tool's icon into the pixel icon, to recolor "
                                                 "or draw on it."),
    'CBEDIT_PIXEL_CLEAR': ("Clear", "Empties the pixel icon (asks first)."),
    '*_ICON_DONE': ("Done", "Ends drawing the brush icon with the tools: the Image Editor shows the image "
                            "from before again."),
    'CBEDIT_ICON_ADJUST_*': ("Icon Color", "Hue, saturation and brightness of the brush's icon (pixel and "
                                           "Blender icons)."),
    'CBLIB_TOOLS_FOLD': ("Tools", "Tap the title to fold / unfold the built-in tools (kept with the project)."),
    'CBLIB_CUSTOM_FOLD': ("Custom Brushes", "Tap the title to fold / unfold your custom brushes (kept with the "
                                            "project)."),
    'CBEDIT_BICON_*': ("Blender Icon", "Tap to use this icon for the brush; the arrows turn the pages."),
}

BACKUP = {
    'BACKUP_RUN': ("Backup Program", "Starts / stops the helper program that keeps the backups."),
    'BACKUP_SYNC': ("Sync Now", "Sends the changed textures to the helper now."),
    'BACKUP_NOW': ("Backup Now", "Writes a save to disk right away."),
    'BACKUP_PREV': ("Previous", "The previous page of saves."),
    'BACKUP_NEXT': ("Next", "The next page of saves."),
    'BACKUP_AS_COPY': ("Restore as Copy",
                       "Restored textures become new images instead of replacing the originals."),
    'BACKUP_CLEAR': ("Clear", "Deletes all saves (asks first)."),
    'BACKUP_FOLDER': ("Open Folder", "Opens the backup folder."),
    'BACKUP_SECTION_ACTIONS': ("Actions", "The backup program: start / stop it, sync and back up now."),
    'BACKUP_SECTION_BACKUPS': ("Backups", "The saved backups and their textures, to restore or delete."),
    'BACKUP_SECTION_SETTINGS': ("Settings", "How many backups are kept, sync intervals, clear the cache."),
    'BACKUP_TAB_CURRENT': ("Current",
                           "Only the backups of the current object's textures: its materials' images "
                           "and the images open in an Image Editor. Restore brings back only those."),
    'BACKUP_TAB_ALL': ("All", "Every backup in the cache, newest first."),
    'BACKUP_TAB_DAY': ("By Day", "The backups of one day: pick the day in the row below."),
    'BACKUP_DAY_*': ("Day", "Shows the backups written on this day."),
    'BACKUP_SHOW_*': ("Images", "Lists the textures of this save."),
    'BACKUP_RESTORE_*': ("Restore", "Restores every texture of this save (undoable)."),
    'BACKUP_IMAGE_*': ("Restore", "Restores this texture (undoable); a texture with layers comes back with all of them."),
    'BACKUP_DELETE_*': ("Delete", "Deletes this save (asks first)."),
}

# ---- Settings window (fixed ones; the rest comes from the properties) --------------------

SETTINGS = {
    'SETTINGS_TAB_COLOR': ("Color Selector", "Settings page: the color selector's layout, model and sliders."),
    'SETTINGS_TAB_TOOLS': ("Tools", "Settings page: per-tool size / strength / alpha / M and spacing."),
    'SETTINGS_TAB_BLENDING': ("Blending", "Settings page: the favorite blend modes on the pen menu."),
    'SETTINGS_TAB_FALLOFF': ("Falloff", "Settings page: every tool's falloff."),
    'SETTINGS_TAB_PEN': ("Pen", "Settings page: pen pressure, the menu's side, Save Image."),
    'SETTINGS_TAB_DISPLAY': ("Display", "Settings page: the pixel grid."),
    'SETTINGS_TAB_PERFORMANCE': ("Performance", "Settings page: the C# backend."),
    'SETTINGS_TAB_SHORTCUTS': ("Shortcuts", "Settings page: the keyboard shortcuts."),
    'SET_SLIDERS_NONE': ("No Sliders", "Hides every channel slider of the color selector."),
    'SET_COLOR_PICK_MODE_FULL': ("E Menu: Full", "The E key opens the color selector with its layout, bars and "
                                                 "sliders. Tab inside it switches to Quick."),
    'SET_COLOR_PICK_MODE_QUICK': ("E Menu: Quick", "The E key opens a hue / brightness sheet whose hue loops (the "
                                                   "cursor wraps around its ends) and a thin saturation bar "
                                                   "above it, set by hovering. Tab inside it switches to Full."),
    'SET_CLEAR_PALETTE': ("Clear Palette", "Empties the active palette."),
    'SET_GLOBAL_*': ("Global",
                     "On: this value is shared by every tool. Off: the active tool keeps its own."),
    'SET_VALUE_SIZE': ("Size", "The active tool's size (or the shared one with Global)."),
    'SET_VALUE_STRENGTH': ("Strength", "The active tool's strength (or the shared one with Global)."),
    'SET_VALUE_ALPHA': ("Alpha", "The active tool's alpha (or the shared one with Global)."),
    'SET_VALUE_MODIFIER': ("M (Modifier)", "The active tool's extra value (or the shared one with Global)."),
    'SET_VALUE_*': ("Value", "The active tool's value (or the shared one with Global)."),
    'SET_RESET_TOOLS': ("Reset Tool Settings", "Every tool back to its default size, strength, alpha and M."),
    'SET_EDIT_CURVE': ("Edit Custom Curve", "Opens the falloff curve window for the active tool."),
    'SET_RESET_PEN_UI': ("Reset Pen UI", "The pen menu and its windows back to their default size and place."),
}


# ---- resolvers: texts built from data --------------------------------------------------

def _tool(actions, tool_id):
    return next((t for t in actions.tools() if t.tool_id == tool_id), None)


def _tool_entry(actions, tool_id, extra=()):
    tool = _tool(actions, tool_id)
    if tool is None:
        return None
    return HelpEntry(tool.label, getattr(tool, 'description', "") or "", extra)


def build_catalog(actions):
    """The pen UI's :class:`~.kit.HelpCatalog`; ``actions`` is the ``PenBarTool`` (for the
    tool list and the Settings properties)."""
    catalog = HelpCatalog()
    for table in (WINDOWS, FRAME, MENU, COLOR, MASK, VIEW, FILLING, SPECIAL, CURVES, LIBRARY, BACKUP, LAYERS,
                  SETTINGS, CUSTOM_BRUSHES):
        catalog.update(table)

    def tool_key(key):
        """``TOOL_<id>`` (menu), ``BRUSHES_<id>`` (Special), ``SET_TOOL_<id>`` /
        ``SET_FALLOFF_TOOL_<id>`` (Settings)."""
        for prefix, note in (('TOOL_', "Tap to paint with it. Drag it onto another slot to swap them, "
                                       "off the menu to empty its slot."),
                             ('BRUSHES_', "Tap to use it; tap again: back to the tool before. "
                                          "Drag it into a tool slot of the pen menu to keep it there."),
                             ('SET_TOOL_', "Tap to select it."),
                             ('SET_FALLOFF_TOOL_', "Tap to select it; its falloff choices are on the right.")):
            if key.startswith(prefix):
                return _tool_entry(actions, key[len(prefix):], (note,))
        return None

    def blend_key(key):
        """``BLEND_<id>`` (the Blend list), ``FAVORITE_<id>`` (the menu's favorites)."""
        for prefix, note in (('BLEND_', "Tap to paint with this blend mode."),
                             ('FAVORITE_', "A favorite blend mode: tap to paint with it.")):
            if key.startswith(prefix):
                blend = key[len(prefix):]
                if blend in blend_modes.ids():
                    return HelpEntry(blend_modes.label(blend), BLEND_DESCRIPTIONS.get(blend, ""), (note,))
        return None

    def falloff_key(key):
        """``SET_FALLOFF_<tool>_<preset>`` (tool ids may contain '_')."""
        if not key.startswith('SET_FALLOFF_'):
            return None
        rest = key[len('SET_FALLOFF_'):]
        for preset in falloff_model.FALLOFF_PRESETS:
            if rest.endswith('_' + preset.id):
                tool = _tool(actions, rest[:-len(preset.id) - 1])
                where = f" for {tool.label}" if tool is not None else ""
                return HelpEntry(f"{preset.label} Falloff", preset.description, (f"Tap to use it{where}.",))
        return None

    def property_key(key):
        """``SET_<property>`` / ``SET_<property>_<enum item>``: the Blender property's own
        name and description (the Settings window's buttons, toggles and sliders)."""
        if not key.startswith('SET_'):
            return None
        words = key[len('SET_'):].lower().split('_')
        for n in range(len(words), 0, -1):
            prop = '_'.join(words[:n])
            item = '_'.join(words[n:]).upper() or None
            try:
                found = actions.prop_help(prop, item)
            except Exception:
                found = None
            if found:
                title, description = found
                return HelpEntry(title, description)
        return None

    def wm_slider_key(key):
        """A window's slider named after its property (``EXTRAS_<prop>``, ``BRUSHES_<prop>``)
        without its own text: the property's description."""
        for prefix in ('EXTRAS_', 'BRUSHES_', 'MASKWIN_'):
            if key.startswith(prefix):
                return property_key('SET_' + key[len(prefix):])
        return None

    for resolver in (tool_key, blend_key, falloff_key, property_key, wm_slider_key):
        catalog.add_resolver(resolver)
    return catalog


BLEND_DESCRIPTIONS = {
    'MIX': "Paint covers the pixels below by its strength and alpha.",
    'ADD': "Adds the color: brightens, never darkens.",
    'MUL': "Multiplies: darkens; white leaves the pixels as they are.",
    'DARKEN': "Keeps the darker of paint and pixel per channel.",
    'LIGHTEN': "Keeps the lighter of paint and pixel per channel.",
    'COLOR': "Takes the paint's hue and saturation, keeps the pixel's brightness.",
    'SCREEN': "The inverse of Multiply: brightens; black leaves the pixels as they are.",
    'OVERLAY': "Multiply in the darks, Screen in the lights: more contrast.",
    'SOFTLIGHT': "A gentle Overlay: lightens or darkens slightly.",
    'HARDLIGHT': "Overlay driven by the paint: strong contrast.",
    'SUB': "Subtracts the color: darkens.",
    'DIFFERENCE': "The difference of paint and pixel: same colors become black.",
    'EXCLUSION': "Like Difference, with lower contrast.",
    'COLORDODGE': "Brightens the pixels toward the paint color, strongly.",
    'COLORBURN': "Darkens the pixels toward the paint color, strongly.",
    'HUE': "Takes only the paint's hue.",
    'SATURATION': "Takes only the paint's saturation.",
    'VALUE': "Takes only the paint's value (HSV brightness).",
    'LUMINOSITY': "Takes only the paint's luminosity.",
}
