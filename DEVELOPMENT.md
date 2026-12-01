# Pixel Painter — Developer Guide

## Layout

Folders group code by **type**; inside a folder every module holds **one concern**
(usually one class, or a family of similar small classes), so the file a class lives
in follows from what it is. Package `__init__.py` files are side-effect free (a
docstring that lists the package's modules): import the concrete module, e.g.
`from ..tools.mask import data as mask_data`, `from .brushes.circle import CircleBrushTool`.

```
__init__.py            bl_info, register / unregister (purges the add-on's modules first: no reload list)
paths.py               add-on folder, textures/, settings.json, palettes.json, native/runtimes
properties.py          all WindowManager + Scene properties (per-tool ones generated from the registry)
core/                  manages tools, knows nothing about what they do
  framework.py         ToolFrame, Shortcut, InputEvent, HoldTool, FunctionTool, ToolManager (no bpy)
  operator.py          the modal operator: guards, cursor tracking, MANAGER.dispatch; settings sync
  context.py           ToolContext -- the `ctx` every tool callback receives
  state.py             STATE (shared blackboard read by overlays), SETTINGS service
  history.py           pixel undo integrated with Blender's undo
  view3d/              3D Viewport: mesh (cache), raycast (mouse -> pixel), islands (UV island
                       clipping), elements (texel -> island / part map, hover, outlines),
                       stroke_path, frames, surface_path, footprint, patch (Edge mode)
model/                 pure domain data (no bpy): falloff, blend_modes, color_history,
                       color_palette, tertiary_color, value_curve (AO curve + presets),
                       curve_presets (every curve window's presets, JSON library),
                       custom_brushes (brush settings, records, library, pixel icons, icon color),
                       numeric (clamp01), text (plural, fit, clean_name), layer_stack (the layers
                       of a texture: kinds, groups as blocks), layer_fx (the FX catalog: ids,
                       parameters, defaults)
paint/                 pixel kernels, no tool logic: pixels (write / alpha), blending, smooth, special
                       (the special brushes: rust noise, noise blur, pull warp, heal, particle dents),
                       native_paths (C# fast paths of whole draw steps), region_paint (per-texel
                       colors), edge_ramp (Edges band math), layer_composite (merging the layer
                       tree), layer_fx (the FX layers' filters)
overlays/              canvas drawing in the draw handlers: handler (add / remove), gpu_prims
                       (shared primitives), brush_outline, cursor, sub_modes (E / Shift+E / Ctrl
                       HUDs), selection, grid, view3d_outline, element_outline (hovered island / part)
tools/                 all tool behaviour
  base.py              ToolBase (a ToolFrame + registry metadata), DrawEnvironment, SettingDefaults
  stroke.py            StrokeTool / BrushTool: press-drag-release painting + standard subtools
  registry.py          ToolRegistry
  catalog.py           TOOLS (order = enum / pie / Shift+number order) and global_tools()
  brushes/             one module per tool: square, circle, spray (weighted: falloff base), line,
                       eraser; common (paint a footprint)
  filters/             smooth, smear; edge (Edge-mode surface filtering), common
  selection/           tool (SelectionTool), operators (Apply / Copy / Cancel / Stencil), geometry
  mask/                data (meshes as arrays, chosen faces, allowed()), geometry (pure numpy), guard
                       (enforcement during strokes), overlay (drawing), tool (MaskTool: Pick, Add /
                       Remove), target (paint mask / a layer's model mask), brush (the screen circle),
                       editmode (choosing in Blender's Edit Mode: Finish / Cancel), editmesh (the
                       mask from / to the selection while already in Edit Mode: sidebar panel)
  extras/              the Special window's Filling tools: tool (ExtrasTool, global), operations (Fill /
                       Edges / Ambient Occlusion), ao (per-texel ray casting)
  special/             the Special window's brushes (group 'SPECIAL'): particles, rust, noise_blur,
                       pull, repair, watercolor; common (SpecialBrush base, island clip of pixel arrays)
  pen/                 tool (PenBarTool: lifecycle, events, drawing), actions/ (its actions by
                       concern: colors, settings, palettes, falloff, windows, mask, extras,
                       brushes), layout
                       (per-project window layout), pressure, view_nav, eyedropper
  subtools/            color_pick (E), strength (Shift+E), eyedropper (hold Ctrl),
                       tool_switch (hold Alt -> Line, hold Shift -> Smooth/Eraser, Shift+1..9)
ui/
  kit/                 generic UI kit (no Pixel Painter knowledge) -- see below
  pen/                 the pen UI (built from the kit)
    bar.py             PenBar: construction, handle(), draw(); combines menu/
    metrics.py         the dial's rings, arcs, sizes and tints
    style.py           the shared pen look (PenButton, DangerButton, PlainGroup, ...)
    menu/              PenBar's concerns: dial, flyouts, drag_drop, window_layout, readouts
    widgets/           the dial's widgets: color, blend, falloff_field, grid_corner, window_ring,
                       tool_slots (the tool rings' slots, dragging tools in); knob (the round
                       slider of the windows)
    help/              help mode: mode (HelpMode: hovered control, callout), window (the Help window's
                       options), texts
    windows/           frame (Window: move / lock / resize / extra corner button), parts (shared pieces, Pager),
                       mask, view, settings,
                       palettes, brushes (the Special window), tool_settings (the tool's options),
                       animation (animated layers), curve (the curve windows), dialog (ConfirmDialog),
                       layers (the Layers window) + layer_list (its rows, scroll bar, thumbnails) +
                       layer_fx (the FX window -- filters to tap / drag into the list --, the active FX layer's settings),
                       shapes (window backgrounds), custom_brushes (Brushes + Brush Edit)
    icons/             icon painters: menu, settings, palettes, windows, extras, brushes, custom_brushes,
                       animation, modifiers; common (ink_color, glyph_size)
  panels/              tool_settings (header / N-panel), settings_popup (tabbed settings popup)
  menus/               pie_menu (ToolPie / FalloffPie / FalloffPicker), native_menus (blend / mode
                       pies), selection_actions (buttons under the selection box)
  operators/           image_save, palette, mask, paint_selected_faces_uv
  icons/               tool_icons (ICONS), falloff_icons (procedural)
  workspace_tool.py    the WorkSpaceTools (Image Editor, 3D Viewport) and their keymaps
  viewport_frame.py    the "special mode" frame around the editor
utils/                 blender_utils (incl. redraw_editors, is_view3d), math_utils, native (C# loader),
                       pixel_io, settings_service, persistence_settings, file_io (library files: read,
                       atomic write), palette_library / curve_library / gradient_library, palette_image,
                       blender_icons (Blender's tool icons, .dat triangles)
native/                the C# backend (see below)
backup/                texture backup: helper (separate process), protocol, store (stdlib only),
                       service (Blender side), restore -- see below
layers/                texture layers: service (the entry point: actions by name, re-exports the API of
                       core (status, uid index, stacks, merging, undo, layer images), operations,
                       focus, frames (animated layers), repair (IDs), bundles, user_edits, handlers),
                       storage + properties (the Image.pixel_painter_stack
                       group), animation (playing a texture's animation: a timer)
brushes/               custom brushes: service (active brush, live values, Save / Reset, swap of
                       shared values), storage (custom_brushes.json), icon_mode (an icon painted
                       with the real tools)
tests/                 pure-Python unit tests (python -m unittest discover -s tests)
```

Where new code goes: a tool -> its own module in the matching `tools/` folder (and an
entry in `tools/catalog.py`); pixel math -> `paint/`; something drawn on the canvas ->
`overlays/`; pure data / rules without Blender -> `model/`; a pen UI widget ->
`ui/pen/widgets/`, an icon -> `ui/pen/icons/`. When a module grows a second concern,
give that concern its own module.

## Tools and input

The core does not know what tools do. `core/operator.py` guards the session,
tracks the hovered pixel and hands every event to `MANAGER`
(`core.framework.ToolManager`). The manager offers it to every active root
tool -- the global tools, then the selected tool -- until one **consumes** it
(`event.consume()`, Unity's `Event.Use()`). Unconsumed events pass through to
Blender.

Every tool, subtool and key binding is a `ToolFrame`. Inside a tool, an event
goes to:

1. its **active subtools** (latest first). An `exclusive` active subtool
   hides the event from its parent even if it doesn't consume it;
2. its **idle subtools** in registration order -- the first whose shortcut
   matches is activated (`bind()` bindings just call their function);
3. `on_event()`.

Subtools are reached only through their parent, so their shortcuts only work
while the parent tool is in use.

| Hook | When |
|---|---|
| `on_register()` | once: `bind()` shortcuts, `add_subtool()` subtools |
| `on_activate(ctx, event)` | tool selected / subtool triggered (`event` = trigger or `None`) |
| `on_deactivate(ctx)` | tool switched away / subtool ended (`self.deactivate(ctx)`) |
| `on_interrupt(ctx)` | abort running work (cursor left the image, a blocking subtool took over) |
| `on_event(ctx, event)` | catch-all after subtools |
| `draw_overlay(ctx)` | POST_PIXEL drawing while active |
| `on_session_end(ctx)` | the modal operator stopped |

Flags: `exclusive` (block the parent while active), `captures_input` (core
skips its cursor-over-image gating, e.g. the color picker), `is_global` +
`priority` (root tools active for the whole session).

**Secondary tool.** A tool that uses the mouse *instead of* the selected tool
(mask editing, an armed Extras tool, E / Shift+E, the eyedroppers) sets
`secondary = True` (active subtools) or overrides `holds_mouse(ctx)` (global
tools armed by state). `ToolManager.secondary_tool(ctx)` returns it (usually
None). While it is set, the selected tool's brush outline is not drawn (2D, 3D
surface, off-mesh ring) -- the secondary tool draws its own cursor in
`draw_overlay` (the pickers: `overlays.cursor.draw_pick_cursor` plus the element
outline) -- and the selected tool's pen menu button shows a dotted outline
instead of its band (`RingSegment(suspended=...)`). Alt / Shift tool switches
are not secondary tools: the stand-in really paints with its own outline.

Building blocks:

```python
self.bind(Shortcut('C', ctrl=True), self.copy)          # function; return False = don't consume
self.add_subtool(ColorPickTool(), Shortcut('E'))         # full subtool, trigger override
self.fine = self.add_subtool(HoldTool('SHIFT',           # active while Shift is held
                                      on_hold=self.sync, on_release=self.sync))
self.add_subtool(TemporaryToolSwitch('LINE', 'ALT'))     # another tool stands in while Alt is held
```

`Shortcut('SHIFT')` matches both shift keys; modifier arguments are
`True` (held) / `False` (not held) / `None` (don't care); `value=None`
matches any value (use it for `MOUSEMOVE`).

## Adding a tool

1. Subclass a tool base in a new module of the matching `tools/` folder
   (e.g. `tools/brushes/dither.py`):
   * `BrushTool` / `StrokeTool` (`tools/stroke.py`) for painting: LMB/RMB
     strokes plus the standard subtools (Ctrl eyedropper, Alt line, Shift
     smooth/eraser, E color pick, Shift+E strength) come for free.
     Override `register_modifier_subtools()` to change that set, and
     `on_press` / `on_release` / `on_cancel` for special strokes (see `LineBrushTool`).
   * `ToolBase` for tools with their own interaction (see `SelectionTool`).

   ```python
   class DitherTool(BrushTool):
       tool_id = 'DITHER'
       label = "Dither"
       description = "Checkerboard dither"
       icon = "Tool_Dither.png"           # in textures/, optional
       outline_color = (0.2, 0.9, 1.0, 0.9)
       defaults = SettingDefaults(size=True, modifier=False, strength=False, alpha=False)

       def on_register(self):
           super().on_register()          # standard subtools + stroke bindings
           self.bind(Shortcut('D'), self.flip_phase)   # only while Dither is in use

       def flip_phase(self, ctx, event):
           ...

       def on_draw(self, env):
           ...                             # paint into env.img at env.cursor_x/y
           env.mark_painted()

       def draw_settings(self, context, layout):
           ...                             # optional extra header controls
   ```

2. Add an instance to the list in `tools/catalog.py` (or to `global_tools()`
   for a tool that is always active).

That's it: the mode enum, per-tool size/strength/modifier/alpha properties and
their defaults, persistence, the reset operator, the tool pie, Shift+number
shortcuts, the settings panel buttons and the cursor outline all come from the
registry. Set `falloff_property` to get the falloff section and picker binding.

## UI kit (`ui/kit`)

Retained-mode widgets for POST_PIXEL overlays. Compose widgets, the kit handles
layout, hit-testing, hover/press/click, keyboard, animation, DPI scaling and drawing.

| Module | Contents |
|---|---|
| `widget.py` | `Widget` base, `Row`, `Column`, `Grid`, `DrawContext`. **Bindings**: `selected=`, `enabled=` and `visible=` take a value or a zero-arg callable read on every use (`visible=lambda: page() == 'COLOR'`: shown only on that page; assigning `widget.visible` replaces the binding). **Culling**: `DrawContext.clip` (a screen `Rect`; `Overlay.clip`, the pen UI sets the editor region) -- a leaf widget wholly outside it is not drawn (long lists); a container with `clips_children = True` narrows the clip to its own rect for its children (a scrolled list) |
| `widgets.py` | `Label`, `Button`, `BubbleButton`, `RoundButton`, `DragBubble`, `ColorBubble` (old / new), `Panel` |
| `radial.py` | `RadialMenu` (arc or explicit directions, `attach_below`, number keys) |
| `form.py` | `Group` (titled, tinted block of controls), `Slider` (tap: value where it lands; drag: the radial slider), `IconButton` (painted icon + label), `TextBlock`, `Spacer` |
| `radial_slider.py` | `RadialDrag` -- the 360 degree radial slider a slider opens while dragged: centered on the press point, past a dead zone the pointer's *direction* sets the value (top = min, clockwise to max; the ring keeps its size, a line runs from the center to the pointer -- farther out = finer), the top seam pins to the end it came from. Drawn by the dragged widget's `draw_drag_layer(dc)`, which `Overlay.draw` calls after the tree (`draw(drag_layer=False)` + `draw_drag_layer()` lets a host draw it above every layer, as `PenBar.draw` does) |
| `curve.py` | `CurveEditor` (anchors of a 0..1 curve by pen: Edit -- drag dots, drag a new one out of the tray's dot well, drop one on the tray's trash; Draw -- `stroke_to_curve` fits a freehand stroke) |
| `ring.py` | `Dial` (center widget + rings of pie segments; each `add_arc` is a category with its own `tint`, separated by `group_gap` and a divider line; `gap` between segments; `add_corner` fills the enclosing square's corners with `CornerSegment`s), `RingSegment` (icon / label / painter), `RingSlider` (radial slider: press / drag sets the value from the distance to the center) |
| `color_selector.py` | `ColorSelector` — pen-friendly color selector, every part swiped like a touchpad (pure Python layout / input); model HSV / HSL; optional RGB / HSV / HSL channel sliders underneath |
| `color_shapes.py` | the selector's layouts, `ColorShape` variants: `SheetShape`, `SquareShape`, `TriangleShape`, `WheelShape` (layout, drawing, swipe -> color) |
| `color_models.py` | HSV / HSL / RGB conversions that keep hue / saturation through grey, black and white |
| `color_pad.py` | `ColorPad` (the selector with the Sheet layout), `hsv_for_rgb` |
| `overlay.py` | `Overlay` — interaction controller (pure Python, unit-tested). A dragged widget with `drag_wheel(event)` gets the mouse wheel during its drag (a dragged row scrolls its list) |
| `modal.py` | `OverlayOperator` mixin — draw handler, timer, modal wiring |
| `draw.py`, `icons.py`, `theme.py` | GPU primitives (also `checker`: a checkerboard behind transparent colors), image icons, colors/metrics/timings. Every shape becomes `SMOOTH_COLOR` triangle arrays, cached at their position and relative to an integer origin (a moved shape is a cache hit); inside `draw.batched()` (`Overlay.draw`) they are drawn as one batch per run. Text and icons call `draw.flush()` first -- anything else drawing with raw `gpu` / `blf` inside an overlay must too, or it lands under shapes issued before it. `draw.clipped(rect)`: a GPU scissor -- what is drawn inside is cut off at `rect` (a scrolled list's partly shown rows) |
| `frame_cache.py` | retained drawing: `FrameCache` keeps what an overlay UI drew in a region-sized GPU offscreen and shows it again as one quad while nothing changed (the 3D Viewport redraws for every cursor move / orbit / dab). The pen bar draws anew when its key changes (`PenBarTool._frame_key`: editor layout, UI scale, knob values, color, scene frame; 10x a second while a stroke paints), on events (`PenBar._note_event`: anything used or not a pointer move, and moves over or just off an element; the session modal calls `invalidate_all()` for every non-move event), while the last picture animated (`anim.request_frame`) and when it is older than `MAX_AGE` (0.5 s; `settle_due()` makes the session redraw once after a reused picture got that old). A value the bar shows that changes without an event and is not in the key is at most `MAX_AGE` late -- add it to `_frame_key` if that matters. Kit shape meshes are memoized (`draw._cached`; `rounded_grid` only with a `key` naming what `color_at` reads), as are ring segment outlines (`geometry.ring_segment_points`, `RingSegment.points`) and the dial silhouette (`shapes.dial_star`) |
| `anim.py` | easing helpers; `request_frame()`: an animation that has not reached its end asks for another frame. The Pixel Painter session redraws on its timer only while one is requested (no idle redraws), so every time-based animation must call it |
| `aa.py` | geometric anti-aliasing for `draw.py` (no MSAA in overlays): a coverage ramp centered on every fill edge (0.5 px in / out, the solid part shrunk to meet it: sloped edges smooth, grid-aligned ones crisp; rects snap to whole pixels), lines as soft-edged triangle strips (any width, any GPU backend), vertex counts by on-screen size; meshes are memoized. `ring_segment` / `circle` / `sector` / `triangle` take `rim=` (a 1 px line: `theme.edge_for(fill)`, a darker shade of the fill -- never plain black). Draw through `draw.py`, not raw `gpu` lines, to keep it |

A modal pie is a subclass plus an operator:

```python
class MyPie(RadialMenu):
    def __init__(self):
        super().__init__()
        self.add_item(BubbleButton("A", on_click=do_a, selected=lambda: is_a()))
        self.attach_below(Panel(Grid([Button("x", on_click=do_x)], columns=3), title="Extras"))

class MY_OT_pie(OverlayOperator, bpy.types.Operator):
    bl_idname = "image.my_pie"
    bl_label = "My Pie"
    def build_overlay(self, context, event):
        return MyPie()
```

A widget layer inside another modal operator (like the selection buttons) uses
`Overlay(root, modal=False, animate=False)`: forward events with `handle()`;
it returns `RUNNING_MODAL` only for events it consumed.

Interaction rules (see `overlay.py`): one widget under the pointer at a time;
click = press + release on the same widget; radial items also accept
drag-release; Enter/Space confirm; holding the opening key and releasing it
confirms; ESC/RMB cancel; actions run after the close animation.

## Pen / tablet

* **Pressure** (`tools/pen/pressure.py`): the core stores the pressure of the
  last pointer event in `STATE['pen_pressure']` (1.0 for a mouse; releases are
  skipped). `StrokeTool.paint` scales size (by diameter), strength, alpha and
  modifier for the channels enabled in `pixel_painter_pen_pressure_*`.
  Tools that commit on release set `uses_pen_pressure = False` (Line).
  Tools read the modifier from `env.modifier`, not the WindowManager.
* **Pen bar** (`tools/pen/tool.py` + `ui/pen/bar.py`): a global tool with
  `screen_space = True`. The core calls `MANAGER.dispatch_screen()` *before*
  its cursor-over-image gating, so on-screen UI works anywhere in the editor;
  `dispatch()` then skips screen-space tools. Pens may have no hover and no
  wheel, so the bar uses only press / drag / release: `DragBubble` knobs
  (`draggable`), flyout openers (`activate_on_press`) and flyout entries
  (`drag_release`). `ui/pen/bar.PenBar` holds two floating elements, each its
  own non-modal `Overlay` with its own theme scale: the pen menu and the color
  selector. Each is a `Window`: a `MovePanel` (drag the background to move),
  a padlock (no moving / resizing; top left, the pen menu's bottom left:
  `Window(lock_bottom=True)`), an X (top right) and a resize
  triangle (bottom right). Size and position live in tool state
  (`pen_bar_scale` / `pen_bar_pos`, `pen_color_scale` / `pen_color_pos`,
  `ui.pen.metrics.LAYOUT_STATE`; scale limits `SCALE_LIMITS`); both are clipped to
  the editor (`kit.geometry.clamp_box`) and shrunk while it is too small.
  `image.pixel_painter_reset_pen_ui` (settings popup > Pen, N-panel) restores
  the defaults. The menu is the dial (`kit.Dial`): the Size knob in the center,
  S / A / M radial sliders top right (shortened to `SLIDER_OUTER`), the tools top left (two rings), the
  bottom Undo / Redo (inner ring, `HISTORY_ARC`) with the favorite blend modes
  outside them (outer ring), bottom right
  the falloff controls (the arcs and radii are the `*_ARC` / `*_RING` constants). The
  corners of its enclosing square hold `kit.CornerSegment` buttons
  (`Dial.add_corner`: inner edge on the circle, outer edges on the square, the
  extreme corners cut for the lock / X / resize triangle, except top left): top
  left the color section -- the gradient slider (`GradientSlider`, primary at
  the left end, secondary at the top), the secondary / primary color each with its own picker (arm kinds
  `EYEDROPPER_PRIMARY` / `_SECONDARY`; the press sets state `pen_pick_target`
  for `PenEyedropperTool`), and between them Swap with the tertiary bubble
  (`TertiaryBubble`: the largest circle in its corner slot, `kit.geometry.best_circle`)
  behind it; these buttons have round
  corners (`RingSegment(round=...)`, `kit.geometry.round_strip`, `COLOR_ROUND`);
  top right, outside S / A / M, the color history band (`HISTORY_RING` / `HISTORY_BAND_ARC`,
  `model/color_history.py`, recorded by `StrokeTool.begin_stroke` for tools with `paints_color`),
  a thin divider line (`BandDivider`, in the `PALETTE_DIVIDER` gap) and the palette band
  (24 slots in `PALETTE_ROWS` bands from `PALETTE_INNER` out to the square; each row listed
  reversed so slot 0 is at the top-left end), with the Palettes drop hanging from it on the
  top-right diagonal (`PALETTES_DROP_ANGLE`). Capsules (`_add_capsule`: a band whose two outer
  ends are rounded, via `RingSegment(round=..., round_ends=...)` and
  `kit.geometry.round_strip(ends=...)`) sit bottom right: jitter, spacing, Alphalock.
  The optional tertiary color (`model/tertiary_color.py`, pure) is a point `t` on
  the primary -> secondary gradient (state `pen_tertiary_t`); while selected
  (`pen_tertiary`, set by the slider / bubble) `StrokeTool` paints left-button
  strokes with it (no RMB lock meanwhile). The color selector, pickers and history
  still edit primary / secondary: `PenBarTool._target` (state `pen_color_target`
  while the tertiary color is selected, else the RMB lock); that color gets a dotted
  outline (`kit.draw.ring_segment_dashed_outline`, `kit.geometry.dash_runs`);
  bottom left Windows, Save, Grid and Blend as a capsule (`BOTTOM_LEFT_RING` /
  `BOTTOM_LEFT_ARC`; Blend is a `BlendButton`: a `BLEND_GRADIENT` dark-to-light
  gray fill with the mode's name).
  Palettes (`model/color_palette.py`, pure): a project holds 24 palettes of 24
  colors, stored as JSON in the scene property `pixel_painter_palettes` (saved in
  the .blend); the band shows the active palette's colors or, in the palette view
  (`pen_palette_view`), the palettes. The library (`utils/palette_library.py`,
  `palettes.json` in the add-on folder) is not synced with projects: the Library
  flyout (`ui/pen/windows/palettes.py`) copies palettes in / out and to / from the
  clipboard (JSON with hex colors; pasting also takes any `#rrggbb` list).
  *From image* (`image.pixel_painter_palette_from_image`, `ui/operators/palette.py`):
  an image's distinct pixel colors in reading order (more than 24: median cut,
  `utils/palette_image.py`) become a new palette in the first empty project slot
  (all taken: the library); messages go to state `pen_palette_status`.
  Drag & drop (`ColorDrag` mixin, setting `pen_color_drag`): payloads
  `('color' | 'palette', value, origin)`; a short press stays a tap; targets
  define `accepts(payload)` / `accept_drop(payload, source)` (an ancestor may
  take it, e.g. the library list); `PenBar.drop`. Deleting or replacing a
  palette goes through `PenBar.confirm` (`ConfirmDialog`, modal over the menu). The
  falloff controls sit bottom right (`FALLOFF_FIELD_ARC`): the falloff field
  (`FalloffField`; swipes map through `motion_delta`: two fixed straight axes along /
  across the field's middle ray, so a straight swipe changes one value; the marker
  may reach `FIELD_EDGE_MARGIN` of its radius over the edges) in the outer ring,
  reaching in through the inner ring's outer half (`FALLOFF_SPLIT`, no gap), and
  Custom | Curve in the inner ring's inner half. Outside Undo / Redo (`FAVORITES_ARC`,
  outer ring) `BlendFavorites`: the favorite blend modes (one `BlendFavorite`
  per mode) split evenly into `FAVORITE_ROWS` rings (the outer ring takes the odd one);
  re-placed on draw when `pixel_painter_blend_favorites` changes; labels run along
  the circle, kept upright, two-word names on two lines, via `draw.text_along`). `PenBarTool.blend_favorites` may be empty (the defaults only while the
  property is missing). The Blend flyout: Common / Contrast / Math / HSL/HSV,
  favorites check-marked, *Edit Favorites* (`PenBar.blend_fav_edit`) makes taps
  toggle favorites (`wm_toggle_flag`). Bottom left, first of its corner buttons,
  Windows (`activate_on_press`). It opens the Windows ring
  (`WindowRing`, `WINDOW_RING` = the inner ring's radii): Settings / Mask / View /
  Color / Palettes (library) as `drag_release` `RingSegment`s over the full circle
  from `WINDOW_RING_START`. The ring is the dial's last child (drawn on top, picked
  first), paints an opaque backdrop from the inner ring out to `WINDOW_RING_COVER`
  (the outer ring's edge: the tools are hidden too) and blocks the pointer there;
  these are the only buttons for Settings / Mask / View / Color / Library. Its outer ring
  (`WindowRing.add_outer_entries`, `WINDOW_OUTER_RING` / `_START` / `_STEP`) holds further
  windows at fixed angles (the rest is backdrop): Brushes, right outside Extras; it is handled as the open flyout (`toggle_flyout` / `close_flyout`),
  so a tap outside, ESC / RMB or Windows again close it. The field sets the
  *Shape* falloff (`falloff.SHAPE_*`, `math_utils.shape_falloff`): global
  `pixel_painter_falloff_hardness` (radial: inner edge = 1 = constant, outer = 0)
  and `_sharpness` (along the circle: top = 0 = linear fade, bottom = 1 =
  `(1 - u) ** SHAPE_MAX_POWER`); touching it selects Shape for the active tool.
  `DrawEnvironment.falloff` turns Shape into the hashable key
  `('SHAPE', hardness, sharpness)` (rounded to `SHAPE_DECIMALS`), so the C#
  kernel cache keys on the values. It is swiped like the color selector
  (relative, `gain` 0.5; a tap jumps; ESC restores) and shows a readout plus a
  preview disc while dragged. While pressed it hides the OS cursor (state
  `cursor_hidden`, honored by the core's modal cursor) and warps it onto the marker
  after every swipe step (`PenBarTool.warp_cursor`), so motion is measured from the
  marker. Its corners show quarter preview discs (`IconSet.draw_quad`). The curve button
  toggles the falloff *curve window* on the brush's falloff curve
  (`PenBarTool.set_custom_curve_points`; see *Curve windows* below). Anchors
  that stay in place keep their handle type while others are edited.
  Settings (Windows ring) opens the settings flyout (`ui/pen/windows/settings.py`): icon tabs
  and the tab's page of `kit.Group`s (one tint per tab), the same settings and
  remembered tab as the Blender settings popup, read / written through
  `PenBarTool.wm_get` / `wm_set` / `wm_toggle_flag` / `wm_range`. *Color* toggles the
  color selector element (a `ColorSelector` with the old / new bubble above it, `COLOR_WIDTH` wide):
  every part moves relative to the swipe (`gain` 0.5), a tap jumps. Layout
  (`pixel_painter_color_selector_layout`: Sheet / Square / Triangle / Wheel), model
  (`..._model`: HSV / HSL) and sliders (`..._sliders`: RGB / HSV / HSL, any combination)
  are set in the settings popup > Color Selector and apply immediately;
  the E-key color pick subtool (`tools/subtools/color_pick.py`) shows the same
  selector at the cursor (a non-modal `Overlay` layer) in hover mode
  (`ColorSelector.follow`): the main area follows the mouse, a click on it applies and
  closes; a little past its edge (`follow_margin`, the bars sit farther away: `BAR_GAP`) it
  still picks the color on the edge, so the edges are easy to reach; leaving it further
  restores the color where the mouse last paused; bars / sliders are
  clicked or swiped; the wheel (`ColorSelector.wheel`) changes the bar under the mouse or
  the channel the main area does not set; Shift slows the mouse (the cursor is warped to
  the slowed point, so picking, drags and taps all get precise); RMB / Esc restore,
  Tab = Full / Quick mode (`pixel_painter_color_pick_mode`; Quick: the kit's
  `QuickSheetShape`, a hue / brightness sheet and a thin saturation bar above it that
  follows the hover too (`ColorShape.hover_bars`), the hue looping as the cursor is
  warped around the sheet's ends -- the E menu only, not the pen bar's selector),
  E = primary / secondary; it commits once, on release. It edits
  the color the pen paints. With *Preview* on (`pixel_painter_pen_color_preview`,
  settings popup > Color Selector) the pad is `live` (commits every step).
  *Settings* opens the settings popup. *Save* (bottom-right corner, `BOTTOM_RIGHT_ARC`)
  runs `image.pixel_painter_save_image` (`ui/operators/image_save.py`) on the painted
  image; a dot shows while `image.is_dirty`. How it saves comes from settings >
  Pen > Save Image: `pixel_painter_save_image_method` (`AUTO`: repack packed,
  save to its file, else pack / `PACK` / `FILE`: write a file, images without
  one go to `pixel_painter_save_image_folder`/`<name>.png`) and
  `pixel_painter_save_image_blend` (*Also save the project*, default off: save the .blend
  afterwards). A texture with layers: its layer / mask images are packed too
  (`layers.service.pack_layers`, only the changed ones). What was saved pops up beside the
  menu at Save for `SAVE_REPORT` seconds (state `pen_save_report` = `(time, lines)`, text from
  `model/save_report.py`, drawn by `Readouts._draw_save_report`); the dot also shows while a
  layer is unsaved (`layers.service.bundle_unsaved`).
  *Grid* (bottom-right corner, first before Save and Windows, `GridCorner`) shows `pixel_painter_grid_opacity` in percent:
  a tap toggles `pixel_painter_grid_show` (a grid at 0 % comes on at
  `GRID_DEFAULT_OPACITY`), a vertical drag sets the opacity (`GRID_DRAG_PX` for
  0 -> 100 %, ESC restores it). In the 3D Viewport `draw_pixel_grid_overlay_3d`
  (`overlays/grid.py`) draws the cached mesh with a texel-border shader
  (lines via `fwidth`, faded out below ~2-5 px per texel, small clip-space depth bias).
  *Mask* and *View* (Windows ring) open floating windows
  (`TOOL_WINDOWS`, content in `ui/pen/windows/`): movable / lockable /
  resizable like the color selector (state `pen_<name>_panel`, `_locked`,
  `_scale`, `_pos`; default spot beside the menu, tops level). Mask: the paint
  mask controls (a dot on the ring entry while the mask is on). View
  (`tools/pen/view_nav.py`, numpy math in `tests/test_view_nav.py`): axis views,
  15 degree orbit / roll, *Level* (world up is up on screen), *Fit* (pivot on the
  object, distance so every vertex is inside `FIT_MARGIN` of the view, from
  `rv3d.window_matrix`), *Center*, zoom, Persp / Ortho; *Auto Fit*
  (`pen_view_autofit`) re-fits after orient / orbit / roll. Works on the
  `RegionView3D` (a camera view switches to a free view); in the Image Editor
  only Fit / Center / zoom / 1:1 apply (image operators, deferred).
  Layout: compact icon buttons (`WindowButton`: 1 px outline, 10 px labels); View has two
  3x3 pads -- Orient (Front in the middle, Top / Bottom / Left / Right around it,
  roll in the top corners, Level and a differently styled Back at the bottom) and
  Orbit (arrows around Fit; zoom, Center, Persp / Ortho in the corners). The
  explanations are in help mode (see *Help mode* below). Kit hooks used: `Button.outline`,
  `Group(title_indent=)`.
  Per project: `PenBarTool.layout_keys` (every window's open / collapsed state,
  position, scale, lock, log, Auto Fit) are stored as JSON in the scene property
  `pixel_painter_pen_layout` (`tools/pen/layout.py`, `tests/test_pen_layout.py`).
  `LayoutStore.load_if_needed` (from `_layout`, also in draw callbacks: it only
  updates the Python state) loads it when the file / scene changes;
  `save_if_changed` (from `on_event`, not while dragging) writes it after a change.
  A project without a stored layout keeps the current one until its first change. The color from before (`pen_color_original`) stays marked and
  shows in the old / new `ColorBubble` until it is tapped;
  `PenBarTool.pen_hsv` remembers the pad's HSV (`kit.hsv_for_rgb`) so hue and
  saturation survive grey / black. *Picker* arms `PenEyedropperTool`
  (`tools/pen/eyedropper.py`) for the next canvas press; the RMB lock rewrites
  pen-tip LMB events to RMB for every tool after the bar.
  Each element renders at `BAR_SCALE` x the UI scale x its own scale.

## Help mode (`ui/kit/help.py`, `ui/pen/help/`)

One global switch instead of a '?' per window: the round *?* in the pen menu's bottom-left
corner (a pen-style `DialCenter`, `TINT_HELP`, on the diagonal between the Windows / Save /
Grid capsule and the padlock: `HELP_BUTTON_*` in `metrics.py`, placed through
`Window(extra=..., extra_anchor=PenBar._help_anchor)`) opens the **Help window** (`help` in
`TOOL_WINDOWS`, movable / lockable / resizable, state `pen_help_panel`); while its *Help mode*
toggle (`pixel_painter_help_enabled`, default off) is on -- with the window open or closed,
the pen menu not collapsed -- the control or window under the pointer is explained in a callout. Controls keep working (it
does not touch event handling). The window (`ui/pen/help/window.py`) sets the box's
placement, size and opacity -- WindowManager properties `pixel_painter_help_placement`
(`FIXED` / `DYNAMIC` / `CORNER`), `_help_size` (default 70 %), `_help_opacity` (settings.json).

* **Kit** (`ui/kit/help.py`, generic, unit-tested): `HelpEntry` (title -- drawn bold and
  larger --, description, notes), `HelpCatalog` (texts by widget `key`: exact keys, `fnmatch`
  patterns such as `'PALETTE_*'` / `'*_LOCK'`, resolver functions for keys built from data;
  `Widget(help=...)` -- an entry, a tuple, another key or a callable -- overrides the key's
  text). `lookup(widget)` walks up the parents: a control without a text is explained by its
  container, a window's background (`<NAME>_PANEL`) by the window's text. `callout_layout`
  puts the box on the side of the control's *window* nearest to the control that has room
  (inside the editor bounds, i.e. not too close to the border; other windows are ignored),
  else the side with the most room (*Dynamic*). *Fixed*: `fixed_side` picks one side per
  window from a reference size (`Callout.REF_HEIGHT`, so every control of the window gets the
  same side) -- underneath, else toward the editor's middle, above, the other side --
  and `fixed_layout` a spot that does not depend on the control (the edge facing the window
  stays put; the box is always `Callout.WIDTH` wide). *Corner*: `corner_layout`, the editor's
  bottom-right corner. `Callout` draws the box with a line to the control (a ring segment's
  `middle()`, else the nearest point of its rect) routed by `leader_path`: straight and 45
  degree parts, entering the box straight (`Callout.STUB`).
* **Pen** (`ui/pen/help/`): `mode.HelpMode` (owned by `PenBar` as `bar.help`; `track()` from
  `PenBar.handle` keeps the pointer, `draw()` runs last in `PenBar.draw`; the window is the
  overlay root, or in the menu layer the menu / flyout / dialog holding the control);
  `texts.py` holds every text and the resolvers: tools (`TOOL_<id>`, `BRUSHES_<id>`,
  `SET_TOOL_<id>`: the tool's label / description), blend modes, falloff presets and the
  Settings window's controls (`SET_<property>[_<item>]`: the Blender property's name and
  description via `SettingsActions.prop_help`; window sliders named after their property
  fall back to it too).
* **A new control**: give it a `key` and add its text to `texts.py` (or pass `help=`).
  `tests/test_help.py` fails for any literal `key='...'` in `ui/pen` without a text.
* **Logs**: the Special window's status line has its own corner button left of
  the X (`CornerButton('LOG')`, `Window(extra=...)`, state `pen_brushes_log`, `PenBar.log_shown` / `toggle_log`).

## Message logs and the Log window (`model/message_log.py`, `ui/pen/windows/log.py`)

Made to be shared by any window; the Layers window is the first to use it.

* **Model** (pure): `message_log.get(channel, title)` -> `MessageLog`; `add(level, text)`
  with `INFO` / `WARNING` / `ERROR` (the same text within `REPEAT_WINDOW` s counts up the
  last entry, shown `x3`; at most `MAX_ENTRIES`). `indicator(now)` -> `(level, lit,
  animating)`: a warning blinks `BLINKS` (2) times in `BLINK_TIME` (2 s), then stays orange;
  an error is red (a later warning does not cover it); infos leave the dot alone.
  `mark_read()` clears it until the next warning / error. `listeners` hear every add (the
  UI requests a frame, so a blink starts even when nothing else draws).
* **Log button** (`LogButton(bar, channel)`, a `CornerButton('LOG')` with the dot; key
  `<CHANNEL>_LOG`): a window gets it by naming the channel as the last field of its builder
  entry in `PenBar.__init__` (`True` still means the old status-line toggle). Tap:
  `PenBar.open_log(channel)` -- the one shared Log window (`'log'` in `TOOL_WINDOWS`, state
  `pen_log_panel`, `pen_log_channel`, `pen_log_page`) on that channel; tapped again: closed.
  While the Log window is drawn its channel counts as read.
* **Log window** (`LogMenu`): newest first, `ROWS` per page (Newer / Older), per message a
  dot (gray / orange / red), time, level, count and two word-wrapped lines; *Clear* asks.
* **Layers**: `layers.service.set_status(text, level)` (and `set_warning` / `set_error`)
  writes the `layers` log (the Layers window's log button). Warnings: refused requests (locked / hidden
  layer, no texture, layer limit, nothing to merge, ...); errors: missing / unreadable layer
  images, pixels not saved, a failed pack, failed actions.

## Crash notice (the pen menu's '!')

While a crash left backups the user has not looked at, the red **!** (`CRASH_NOTICE`)
replaces the **?** on the menu's bottom-left diagonal (`CornerSwitch` holding two
`ShownDialCenter`s; `PenBar._build_help_button`). `backup.store.crashed`: saves of reason
`crash`, or `auto` whose Blender (`pid`, recorded in every save; `store.pid_alive`) is gone
-- a power cut -- but not this session's. `BackupService.crash_notice()` leaves out the ids
in `seen.json` (`Store.seen` / `mark_seen`), re-checked when `index.json` / `seen.json`
change. Tap: `PenBar.open_crash_backups` -- the Backup window on *All* with the newest
crash backup chosen; opening the Backup window at all (`BackupMenu.opened`) acknowledges
(`SERVICE.acknowledge()`), so the '?' is back and stays back after a restart.

## Curve windows (`ui/pen/windows/curve.py`, `model/curve_presets.py`)

Every curve the pen UI edits uses the same window code; each menu gets its own instance
(`CurveWindow`, built from a `CurveTarget`: kind, title, icon, points getter / setter,
sampler, tint). `metrics.CURVE_WINDOWS`: `curve_falloff` (the pen menu's Curve, settings >
Edit Custom Curve; title "<tool> Falloff" with the tool's icon; opening selects Custom),
`curve_jitter` (the jitter capsule's distribution button) and `curve_extras` (the Extras
window's Curve; follows the shown tool), `curve_pattern`, `curve_speed`. They are ordinary
`TOOL_WINDOWS` (movable, lockable, resizable, kept open, saved in the project layout).
Every window has Invert X / Y (`curve_presets.flip_points`); every kind's built-ins end with
the same basic shapes (`COMMON`). The row under the curve shows a chosen *set*
(`pen_<window>_quickset`, the window's own kind until another is chosen); *Presets* opens the
browser: every group (`curve_presets.groups`: each kind's presets, Basic, Custom -- the user's
of every kind) on the left, the chosen one's presets on the right (loading fits them to the
window's kind), *Show Underneath*, *Save / Delete...*. User presets: `curve_presets.json`
(every project). Tests: `tests/test_curve_window.py`.

* Top: *Edit* | *Draw* (grouped), a small red *Reset* (back to the preset chosen last --
  state `pen_curve_preset_<kind>` -- or the kind's `linear` without one) and the chosen
  preset's name in the top-right corner ("*" once edited, "Custom" without one).
* The `kit.CurveEditor` (with its tray), then the first `QUICK_COUNT` built-ins as
  curve-only buttons and *Presets*: the window's own popup (a flyout of the menu layer,
  `below_opener`) with every preset and *Save / Delete...*.
* `CurvePresetManager`: one popup for all windows (`PenBar.curve_manager`), serving the
  window it was opened from: name field + Save / Overwrite, the kind's saved presets with
  a two-tap delete.
* Presets (`model/curve_presets.py`, pure): built-ins per kind (`KINDS`: falloff with
  handle types, jitter, edge, fill, ao) plus the user's (`Library`), stored as JSON in
  `curve_presets.json` in the add-on folder (`utils/curve_library.py`; not in git). A user
  preset with a built-in's name overrides it in place; deleting it restores the built-in.
  Editing a curve never writes a preset. Tests: `tests/test_curve_presets.py`.

## Stroke spacing (`model/spacing.py`)

When a stroke stamps, per tool (`pixel_painter_<TOOL>_spacing` + `_spacing_distance` /
`_spacing_interval` + the `_spacing_constant` toggle; with `pixel_painter_spacing_per_tool`
off the global `pixel_painter_spacing` / ... instead). `SettingsService.get_tool_spacing` /
`set_tool_spacing` / `spacing_props` / `get_tool_spacing_constant` /
`spacing_constant_prop` resolve which properties apply. Two modes and one toggle:

* `FREE` (*Distance*): a stamp every N px along the path; default 1 px. Values above 1:
  `StrokeTool.paint` thins the step's path with `spacing.thin` (the walked rest carries
  over in state `spacing_carry`); no stamp due: only `mark_painted`.
* *Constant* (`_spacing_constant`, both modes; `DrawEnvironment.constant`): every pixel
  once per stroke, no build-up -- the brushes keep the stroke's strongest weight per pixel
  (`stroke_weight_map` / `stroke_painted`, repainted from `stroke_back_buffer`; the native
  path's stroke grid). With Distance, `spacing.thin_metric` counts path pixels walked (a
  diagonal step = 1) and a cursor that stays on its pixel does not stamp; with Time the
  timed stamps come as usual but do not stack.
* The old third mode `PIXEL` ("Constant") is gone: `spacing.migrate` (run by
  `utils/persistence_settings.load_window_manager_settings`) turns a saved `'PIXEL'` into
  Distance with Constant on, its `_spacing_step` becoming the distance. The enum keeps the
  numbers 1 / 2 for `FREE` / `TIME`.
* `TIME`: `continue_stroke` does not paint; `StrokeTool.on_tick` (the session timer,
  ~60 Hz: the operator's TIMER -> `ToolManager.tick` -> `ToolFrame.tick` /
  `on_tick`, forwarded to stand-ins by `TemporaryToolSwitch`) stamps at the cursor
  whenever `spacing.due` (state `spacing_last_time`), no path between stamps.
* Tools with `respects_pixel_spacing = False` (Line) ignore distance / time (Constant still
  applies to their stamps).
* Shown as *Distance* (`FREE`) and *Time* (`TIME`): `spacing.MODE_LABELS`; the ids stay
  (saved settings). The N-panel row: Distance | Time | value | Constant.
* Pen menu, bottom right outside the falloff (where the palette used to be), from the bottom
  up: the jitter capsule (`JITTER_ARC`), the spacing capsule (`SPACING_ARC`), then two round
  buttons of the same shape (`TOGGLE_DEG`, `TOGGLE_GAP` apart, not connected): Constant
  (`CONSTANT_ARC`) and above it Alphalock (`ALPHA_LOCK_ARC`); all from `CORNER_INNER`
  (`SPACING_RING`, `CONSTANT_RING` = `ALPHA_LOCK_RING`) and inside the square. Sizes are px at the capsules' middle radius turned
  into degrees (`_deg`): each button `CAPSULE_BUTTON_DEG`, each value `CAPSULE_VALUE_DEG` (the
  spacing and jitter values equally wide; the arcs include the capsules' group-gap end
  insets, `_CAPSULE_ENDS`). Spacing, left to right: `ui/pen/widgets/spacing.SpacingModeButton`
  (Distance / Time as an icon, a tap switches; a readout names the mode), `SpacingSlider` (*plain*, `ArcSlider(plain=True)`: only the value
  "4 px" / "100 ms", centered along the arc and shrunk to fit, no band fill; dragging opens the
  radial slider; range and scale follow the mode, Time two-part via `spacing.slider_value` /
  `slider_fraction`, through `ArcSlider.apply_fraction`). The jitter capsule's `JitterSlider`
  is plain too.
* The Constant toggle (`SpacingConstantButton`, its own round button below Alphalock):
  Blender's NOCURVE lookalike, bright while on; a readout says On / Off. Jitter, left to right: the distribution button, the value.
* Capsule ends: `kit.geometry.round_strip` keeps a sliver (`_KEEP_EDGE`) of straight edge
  between the fillets, so a radius about as long as a short segment's edge still rounds
  (before, the corners silently came back sharp).
* Every small slider -- `kit.Slider` (Settings, Backup) and the pen `ArcSlider`s (Mask,
  Filling, Special, spacing, jitter) -- opens the radial slider (`kit.RadialDrag`) while
  dragged; a tap still sets the value where it lands (plain ones: nothing). Not the S / A / M
  `RingSlider`s, the tertiary gradient or the color selector's sliders.

## Paint mask (`tools/mask/`, `tools/mask/geometry.py`)

Limits painting to chosen UV islands, mesh parts, sharp areas or single faces
(`pixel_painter_mask_enabled` / `_source` `UV_ISLAND` | `MESH_PART` | `SHARP` | `FACE` /
`_invert` / `_grow` / `_show` / `_opacity` / `_brush_size`).

* `mask_geometry` (pure numpy, `tests/test_mask.py`, `tests/test_model_mask.py`): faces ->
  islands (edge with equal UVs on both sides) or parts (vertex-connected), rasterized by
  pixel center (`grow` pushes the edges out); `triangle_distance` (picking, the Image
  Editor brush), `chosen_polys` (faces -> whole elements), `circle_samples`.
* `mask.data.refresh()` builds one `ObjMesh` per active + selected mesh object (base
  mesh, the paint UV map): per polygon its element label (the source; `FACE`: itself),
  per loop triangle its polygon, UVs and object-space corners. A selection rasterizes
  in **one** `raster_triangles` call (`raster_selection`; `expand`: whole elements), so
  thousands of single faces cost no more than a few islands. It syncs edit-mode meshes,
  so it is only called from modal code (stroke start, picking, hover; mesh changes
  checked every `CHECK_INTERVAL`); draw callbacks read the cache only.
* Masked faces: scene property `pixel_painter_mask_selection` (JSON `{object: [faces]}`)
  -- exactly those faces (Edit Mode selections are masked 1:1). The source only says what
  Pick / Add / Remove take per click: choosing an element stores all its faces. Older
  files stored one face per element: with the scene flag `pixel_painter_mask_exact` off,
  `data.selection` widens them to their elements (from the meshes read so far,
  `meshes_named` first) and `allowed` rasterizes whole elements; the next `store` writes
  the faces and turns the flag on. `mask.data.allowed()` = masked pixels (inverted with
  *invert*); with no mesh / UVs there is no masking.
* **Selection tools** (Mask window, bottom line; state `mask_picking` = one runs,
  `mask_tool` = which): *Pick* (below), *Add* / *Remove* -- `mask.brush`: a circle of
  `_brush_size` region px (`[` / `]` resize); in the 3D Viewport rays spread over the
  circle (`circle_samples`, at most `MAX_RAYS`) hit the base meshes (`ObjMesh.bvh()`;
  nearest hit over all objects), so only visible faces change; in the Image Editor every
  UV triangle the circle touches. Hits widen to their elements (`brush.widen`); a drag
  fills the gaps between events (`stroke_points`, half the radius) and changes the
  target once per event (`change_many`). *Edit Mode* -- `mask.editmode`
  (`object.pixel_painter_mask_edit_mode`, modal): saves the meshes' own selection, the
  select mode and the object mode, selects the chosen faces (the paint mask: whole
  elements), enters Edit Mode (face select) and draws Finish / Cancel at the top of every
  3D Viewport / Image Editor. Finish stores the selected faces, Cancel drops them; both
  put selection, select mode and mode back. Leaving Edit Mode any other way (Tab, the
  mode menu, back to Texture Paint) also stores them and keeps the chosen mode -- noticed
  by the modal operator, a timer (`_watch`, so it works even without the operator) or the
  Pixel Painter session starting (`blocking`). While it runs (`editmode._session`: module
  state on purpose -- a Pixel Painter session that ends resets the shared `STATE`, which
  once switched the choice off and made Finish disappear) the Pixel Painter session
  neither starts nor keeps running: clicks belong to Edit Mode.
* **In Blender's own Edit Mode** (`mask.editmesh`, no Pixel Painter session needed): the 3D
  Viewport sidebar's *Pixel Painter* tab shows a Mask panel in mesh Edit Mode, and
  `mesh.pixel_painter_mask` (`SET` / `ADD` / `REMOVE` the selected faces, `SELECT` the
  mask's faces -- also in the Select menu -- `CLEAR`) works on every mesh in Edit Mode and
  the current target, always with the selected faces 1:1.
  Edit Mode hides a mesh's UV data (`uv_layers` and the attribute read empty), so
  `data._read_mesh` reads a temporary copy (`update_from_editmode` first, removed after
  the build).
* **Targets** (`mask.target.current`): the paint mask (`PAINT`), or -- while Edit Mask is
  on for a layer with a model mask -- that layer (`LayerTarget`). Tools call
  `begin` / `change(_many)` / `end`; the Mask window's Reset, Grow and Invert act on the
  target too, its title names the layer. The overlay then stripes what the layer's mask
  hides (`target.update_view` from modal code reads the mask image once per stack
  revision; `view_for_draw` for the draw callbacks).
* Enforcement (`tools/mask/guard.py`, `tests/test_mask_guard.py`): `StrokeTool.paint`
  wraps every `on_draw` in `mask_guard.GUARD` (`StrokeMaskGuard`), so every tool is
  masked without knowing about it. (Selection paste is not masked.) The guard copies
  the image once per stroke (protected pixels keep that value for the whole stroke)
  and after each step restores protected pixels only inside the step's written
  region: `StrokeTool.step_region` (default: the steps' stamps grown by the radius;
  `LineBrushTool`: start to cursor; `None` = the whole image, e.g. Edge mode). Tools
  whose step rewrites earlier stamps (Circle / Spray in Pixel spacing) return True
  from `rewrites_stroke`, and the region is the union over the stroke. A tool that
  writes outside its stamps must override `step_region`.
* `MaskTool` (global, priority 150): while state `mask_picking` is on, a
  canvas press toggles the element under the cursor, a drag sets the ones it
  passes to the same state; Esc / RMB end it. The pen bar does not remap the
  RMB lock while picking.
* Overlay: `mask.overlay.draw_2d` (red / light red stripes at `pixel_painter_mask_opacity`, default 15%, via `stripe_colors`; Mask window: a round `Knob(knee=(0.5, 0.1))` beside Show: its first half covers 0 .. 10 %; a small GPU shader; Image Editor: blocked pixel runs, drawn by the core
  before tool overlays) and `mask.overlay.draw_3d` (POST_VIEW, triangles whose UV
  center is blocked).

## Filling tools ("Extras" in code: `tools/extras/`; in the Special window)

Tools that act on a whole *element* -- a UV island or a connected mesh part
(`pixel_painter_extras_source`) -- the second line of the Special window.

* **Element map** (`core/view3d/elements.py`): built from the evaluated mesh cache
  (the active object, modifiers included). Triangles get element labels (UV islands:
  `islands._tri_island_labels`; mesh parts: shared vertices), texels get them through
  the UV rasterizer (`native.raster_labels`, merged where elements share texels),
  then dilated by one texel (the half-covered edge texels). Cached per source and
  mesh cache version. `label_under(ctx, emap)`: in the 3D Viewport the element of the
  hit triangle, in the Image Editor the one of the hovered texel.
* **Hover outline** (`overlays/element_outline.py`): `set_hover(owner, active, emap,
  label, color)` from modal code; the core's draw callbacks draw it (3D: the
  element's border edges -- edges only one of its triangles uses -- faint through
  geometry, full in front; 2D: its texel contour). It disappears once `active(state)`
  is false. Used by `ExtrasTool` (cyan) and `MaskTool` while picking (orange).
* **ExtrasTool** (global, priority 140): while state `extras_mode` is `FILL` /
  `EDGES` / `AO`, a canvas press runs it on the hovered element (LMB: primary color
  first, RMB: secondary), Esc disarms. Arming disarms mask picking and vice versa.
  *All* (in the window's settings) runs it with `label=None` (every element).
* **Operations** (`tools/extras/operations.py`): per-texel colors and opacities go
  through `paint.region_paint.blend_texels` with the brush's blend mode and the
  active tool's strength / alpha, filtered by `mask.data.allowed` and Alphalock; one
  `history.begin` / `commit` per run. Edges: model edges only (`edge_ramp.model_edges`:
  by angle / all / marked sharp; the mesh cache keeps the real edges, `cache.edges`,
  so triangulation diagonals never count, and `cache.edge_marked`), drawn in the UV
  space of each triangle beside the edge onto that triangle's element. The band is
  the true distance from texel centers to the edge (`segment_distance`), so both
  sides get the same width: `'BETWEEN'` (Symmetric; an edge on a texel border gets
  both columns beside it) or `'ON'` (Pixel Line: the edge snapped to texel centers,
  `snap_segments`, an odd band), then `band` and `ramp` through the Edges falloff
  curve (`pixel_painter_extras_edge_curve`, kind `'edge'` in `model/value_curve.py`:
  x = steps / width, weight f -> color `1 - f`, opacity `f` with Fade). AO (`tools/extras/ao.py`): texels placed on
  their triangle (`texel_surface`, vectorized barycentrics; uncovered edge texels take
  a neighbour's point), cosine-weighted Hammersley rays spun per texel, cast with
  `cache.bvh.ray_cast` (Python calls: texels x samples), occlusion = hit share, shaped
  by the AO curve (`model/value_curve.py`: monotone cubic, presets `AO_PRESETS`,
  stored as JSON in `pixel_painter_extras_ao_curve`).
* Window: see *Special window*. *Curve* toggles the Extras curve window (the shown tool's
  curve, `ExtrasActions.extras_curve_kind`; see *Curve windows*). Tints by category
  (`TINT_EXTRAS_*` in `ui/pen/metrics.py`).
* Tests: `tests/test_extras.py` (curve, edge math, texel blending, AO placement).

## Stroke modifiers and the gradient (`model/modifiers.py`, `ui/pen/windows/modifiers.py`)

What changes from stamp to stamp, **per tool**: every tool keeps its values (and its pen
pressure) as JSON in `pixel_painter_<TOOL>_modifiers` -- only those differing from
`model/modifiers.DEFAULTS`; the pen pressure falls back to the shared `pen_pressure_*` until a
tool sets its own (`settings_service.get_tool_mod_value` / `set_tool_mod_value`; the pen
UI's `ModifierActions.mod_get` / `mod_set`: the active tool's). A custom brush keeps them
as its `modifiers` setting (kind `TOOL`, page `MODIFIERS`: the Brush Edit window's *Mods*
tab lists what is on -- `model/modifiers.summary`). Scaled by the tool's Modifier value M -- the *amount*
(`Settings.amount`; the general spacing is not scaled). `settings_service.get_modifiers`
reads them per draw step; `StrokeTool.paint` (tools with `supports_modifiers`: the stamp
brushes, not Line / filters / special brushes) computes each stamp's stroke distance
(`stamp_distances`, state `modifier_distance` / `modifier_last`, before jitter) and, while
`Settings.active`, calls `on_draw` once per stamp with `Settings.stamp(...)`'s color,
strength, alpha and M (`dataclasses.replace(env, ...)`). The jitter radius is scaled by M
too. Constant spacing still never builds up: each pixel keeps the stamp that reached it
strongest -- with its color (the Python weighted path repaints only the pixels whose weight
rose, from the snapshot: `_restore`, like the native kernel). `uses_value('modifier')` is
on for those tools (M is their amount).

* **The modifiers** (`model/modifiers.py`, `Settings.stamp` -> a `Stamp`: color, strength,
  alpha, M, a size factor, per pixel the Edge Color function): Pattern (`curve_pattern`; Size /
  Strength / Alpha / M), Fade (in / out by stroke distance), By Speed (`mod_speed`: the running
  speed in state, `measure_speed`; per target its switch and curve `mod_speed_<t>_curve`, x =
  the speed / Full effect, edited in `curve_speed`, which shows the target last tapped), Pen Pressure (its properties, shown here), Jitter (per
  channel -- Place (`mod_jit_place` + the tool's radius; `mod_scatter` repeats each stamp before
  jittering), Size, Strength, Alpha, Hue, Saturation, Brightness (`JITTER_CHANNELS`,
  `mod_jit_<channel>` / `_range` / `_curve`, `jitter_shift`) -- each with its own distribution,
  edited in the one curve window `curve_jitter`, which shows the channel last tapped
  (`ModifierActions.jitter_channel` / `open_jitter_curve`)), Dither (`env.pixel_keep`), Edge Color (the tool's gradient `mod_edge_ramp`,
  `model/gradient_ramp.py`, from the stamp's center to its edge; `env.pixel_color`: `(rgb, d,
  alpha)`; `paint_pixels` gives each pixel the nearest stamp's color -- `mod_edge_best` -- and
  scales its weight by the alpha), Step (strokes paint the tertiary color; after a stroke that painted the tertiary point --
  `tertiary_color.T_KEY` -- moves on by 1 / x, Clip / Repeat / Ping-Pong at the end, Flip from
  the secondary end: `StrokeTool._advance_modifiers`, `step_next`; the gradient slider's marker
  shows it), Palette (the active palette;
  Along / Stroke -- `mod_palette_index` -- / Random), Random (`random_offsets` drawn at
  `begin_stroke`). Per-pixel modifiers take the Python paths (`native_paths.usable`).
* **Gradients** (`model/gradient_ramp.py`, the window `ui/pen/windows/gradient.py`): color stops
  -- each with its color's source (fixed, or the stamp's / the other button's / primary /
  secondary / tertiary color, resolved when used), alpha, position, the blend to the next stop
  (Linear / Ease / Smooth / Constant) and the midpoint -- mixed in RGB or HSV. `GradientWindow`
  edits any `GradientTarget` (title, ramp getter / setter, the preview's colors); today
  `edge_gradient_target` (the active tool's Edge Color). Presets: `BUILTINS` and the user's in
  `gradient_presets.json` (`utils/gradient_library.py`, every project). The window, in three sections split by
  `Divider`s: Flip, "k/n", the well and the trash above the bar (`TrayField`s -- a drag begun
  in the well is the bar's, `RampBar.begin_new`; markers drop into the trash), the bar, the
  blend dropdown and Midpoint; the source dropdown, color field, *Edit* and RGB / HSV, then the
  position field and Alpha (dropdowns: `GradientWindow._dropdown`, their panels in `.flyouts`,
  registered with the menu layer in `PenBar`). *Edit* makes the stop fixed (`begin_edit`
  caches the main color and puts the stop's on it, `sync` -- called from the bar's draw --
  copies main-color changes into the stop, `end_edit` puts the cached color back: Exit,
  a stop that is not custom chosen (a custom one goes on being edited), a preset loaded, the source changed, the window
  opened or closed); then the borderless preset tiles (`PresetButton`). Tests:
  `tests/test_gradient_ramp.py`, `tests/test_gradient_window.py`.
* UI: the Modifiers window -- the modifiers' icons on the left, two columns by group (Stroke,
  Shape, Color, Random -- `GROUPS`, each in its tint; grayed out while off, a green dot while
  on), the tapped one's settings on the right: its title with the On / Off switch
  (`SwitchButton`) and the green / red line, full-width sliders, single and multiple choices as
  connected switches (`ui/pen/widgets/segmented.py`)
  (`pen_modifiers_page`) -- and the Gradient window. Their round buttons are the pen menu's
  `extra` with the '?' (`PenBar._build_corner_buttons`, `frame.AnchorCluster`): Modifiers right
  outside the palette band (`MODIFIERS_BUTTON_*`), Gradient right above the Windows button
  (`GRADIENT_BUTTON_*`), the X (collapse) beside the '?' at the bottom left, as far from the menu as the '?' (`CLOSE_BUTTON_*`); the jitter capsule's button opens the Modifiers window.
* Tests: `tests/test_modifiers.py` (model), `tests/test_native.py` (`StrokeModifierTest`:
  a stroke through `StrokeTool.paint`; per-stamp colors with Constant, native = Python).

## Tool slots (`tools/pen/actions/tool_slots.py`, `ui/pen/widgets/tool_slots.py`)

The pen menu's tool rings are slots (`ToolSlot`), each holding an *item*: a tool id, a
custom brush id or a Filling tool (tapping it arms it), or nothing. State `pen_tool_slots`
(in `LAYOUT_STATE`: saved per project, *Reset Pen UI* restores the main tools). Dragging
(`ItemDrag`: payload `('tool', item, origin)`, preview `draw_item_drag`) from a slot onto
another swaps them, off the menu empties it (`PenBar.drop` / `_removes`); the Special
window's tools and the Brushes window's tiles (`DragButton`) drop their item into a slot
(an item is in one slot at most). Tests: `tests/test_tool_slots.py`.

## Tool Settings window (`ui/pen/windows/tool_settings.py`)

The options of the tool last touched (`BrushesActions.settings_tool`: the selected tool,
or a Filling tool tapped in the Special window while the selected tool stays the same --
`special_shown` / `special_shown_at`), opened from the Special window's settings button and
the Windows ring. Square buttons and `Knob`s in a `ColumnGrid` two cells high, filled
column by column: options several tools share first. A tool without options says so; add
a tool's options as items shown with `is_tool(<id>)`.

## Special window ("Brushes" in code: `tools/special/`, `ui/pen/windows/brushes.py`)

The special brushes and the Filling tools (above), opened from the Windows ring. The brushes are ordinary
`StrokeTool`s in `TOOLS` (per-tool size / strength / alpha / M, falloff, pen pressure,
mask, undo all as usual) with `group = 'SPECIAL'`: the pen menu's tool ring and the tool
pie list only `group == 'MAIN'` (`ToolRegistry.in_group`), they sit past Shift+9.
`SpecialBrush` (`tools/special/common.py`) spaces stamps (`stamp_spacing`) and clips
whole pixel arrays to the UV island (`island_keep`). The pixel math is pure NumPy in
`paint/special.py` (`tests/test_special_brushes.py`).

* **Rust**: fractal value noise anchored to the texture (`rust_texels`: color mix `t`
  plus a patchy `presence`); per stroke a max-weight buffer, repainted from the stroke
  snapshot (no pile-up). LMB primary cores, RMB swapped. `rust_scale`, `rust_coverage`.
* **Particles**: 3D -- `tools/special/particle_sim.py` (only `mathutils`): bodies launched
  from `LIFT` x size in front of the brush along the view ray (`launch_speed`), integrated
  under world gravity (`DT`), collisions by `cache.bvh.ray_cast` per step. A hit with more
  than `BOUNCE_SPEED` into the face bounces while bounces are left (`RESTITUTION` of the
  speed into it, `GLANCE` of the speed along it: small hops); otherwise it slides: gravity
  along the face minus friction (`FRICTION`, only where pressed on), a ray back onto the
  surface every step (follows bends), a wall ahead turns it (hits on the face it slides on
  -- `SAME_FACE` -- are ignored), over an edge it wraps onto the next face when slower than
  `WRAP_SPEED` (`_wrap`: a ray back from just past the edge) else flies off; it clings to
  walls / slight overhangs (`ADHESION`). Dies outside the bounding box x `BOUNDS_SCALE`
  once it touched the mesh or while flying away (`gone`), at rest, or after `MAX_STEPS`.
  `ParticlesTool._paint_points`: contacts -> pixels (`raycast.hit_at`), consecutive slide
  contacts joined by pixel lines unless the jump is a UV seam (`SEAM_SLACK` x the 3D
  distance / texel). Dents via `special.chips` (slide contacts weigh `SLIDE_WEIGHT`: a
  thinner streak). Image Editor -- `scatter_2d`. `step_region` = the dents' box.
  `particle_count`, `particle_bounces`, `particle_size` (dent radius, px), `particle_amount`
  (dent opacity x strength). Display: each body's path and hits go into
  `model/particle_trails.Trails` (fade over `LIFE`); `draw_overlay` ->
  `overlays/special.draw_particle_trails` projects them and requests frames while fading.
  Tests: `tests/test_particle_sim.py` -- real BVH meshes, so they run in Blender only
  (skipped elsewhere): `blender -b --python-expr` with `unittest discover -p test_particle_sim.py`.
* **Noise Blur**: `noise_blur`: each pixel = mean of `noise_samples(grain)` random
  pixels within `noise_scatter`.
* **Pull**: liquify. A (H, W, 2) displacement field per stroke; `pull_mode` DRAG:
  `pull_field_step` (the cursor move), PINCH / PUSH: `pinch_field_step` per spaced stamp
  (radial, `PINCH_RATE` x the distance to the center; RMB the opposite); both compose with
  the earlier field (`_compose`), `warp` resamples the stroke snapshot (nearest;
  `pull_smooth`: bilinear).
* **Repair**: healing. `heal` adds the Shepard-interpolated border difference
  (destination - source) to the source patch; `repair_texture` blends toward the pure
  membrane fill. `repair_mode` AUTO: `best_offset` per stamp (border SSD over
  `candidate_offsets`); SOURCE: RMB sets state `repair_source`, the next stroke fixes
  `repair_offset` (aligned), read from the stroke snapshot; `overlays/special.py` marks
  the source (Image Editor).
* **Watercolor**: wet paint. State `watercolor_load` (straight RGBA, reset to the brush
  color + alpha by `on_stroke_begin`) is the paint the brush carries. Per spaced stamp:
  `wet_under` (weighted premultiplied mean under the stamp + its coverage), `wet_deposit`
  (lay the load down, thinner with `watercolor_wetness`: `WET_THIN`), `wet_load` (pick up
  `under` by wetness x `WET_PICKUP` x coverage, refill toward the brush color by
  `watercolor_load`), `wet_bleed` (3x3 box blur over `wet_bleed_radius`, blended by
  `watercolor_bleed` x wetness). All mixing is premultiplied, so transparent pixels add no
  color. Ignores the blend mode; Python only (no C# path).
* Window: one rectangular body (`body_shapes`). Left a `Grid` of square `PenButton`s on
  two lines -- the six brushes (`BrushesActions.toggle_special`: tapping the selected one
  returns to state `brushes_return`), then Fill / Edges / AO (`toggle_extras_mode`). A
  tall button (`BRUSHES_EXPAND`, state `pen_brushes_expanded`) extends it to the right by
  the settings: a `ColumnGrid` two cells high, filled column by column with the visible
  options of the shown tool (`BrushesActions.special_window_tool`, state `special_shown`:
  the tool last tapped; a selected special brush wins unless a Filling tool is armed) --
  options several tools share first, those of one tool last. Sliders are `Knob`s
  (`ui/pen/widgets/knob.py`: a 270 degree track, a tap on it sets the value, a drag opens
  the `RadialDrag`). Tests: `tests/test_special_window.py`. Edge mode: the brushes work in
  image space (no seam crossing).

## Custom brushes (`brushes/`, `model/custom_brushes.py`, `ui/pen/windows/custom_brushes.py`)

A *brush* is a built-in tool (id = tool id) or a **custom brush** (`Brush`: id `CB<n>`, name,
base tool, icon, settings). Library: `custom_brushes.json` in the add-on folder (shared by
every project, gitignored), read / written by `brushes/storage.py`; it also keeps the built-in
tools' saved values (`Library.builtin`), the active custom brush and its `stash`.

* **Settings** (`model.custom_brushes.SETTINGS`): every value a brush stores, as
  `[value, global]`. Kinds: `native` (per tool property + `_use_global_` toggle: size, S / A / M
  per button, jitter, spacing -- one `pixel_painter_<TOOL>_use_global_spacing` for the spacing
  group, honored by `SettingsService.spacing_prefix`), `tool` (the falloff type), `shared` (one
  property for all tools: Shape hardness / sharpness, the brush curve, blend mode, Alphalock, the
  special brushes' settings). Which ones a brush has: `applies(spec, traits)` (`ToolTraits` from
  the tool: stroke tool, `uses_values`, own falloff, `paints_color`).
* **Live values** are always on the WindowManager properties the tools read: `BrushService.live`
  / `set_value` / `set_global`. A custom brush's own value of a `shared` setting is written into
  the shared property while it is active; the shared value waits in `Library.stash`.
* **Switching** (`activate`): leaving a custom brush stores its live values in
  `Brush.settings` (kept unsaved changes) and writes the stash back; entering one stashes every
  property it writes (the tool's own values too; the brush curve before a falloff type, whose
  update callback replaces the curve) and writes its values. `ToolManager.select_listeners` calls
  `on_tool_picked`: picking any tool ends the custom brush; temporary switches (Alt / Shift) are
  not picks. `PenBarTool.on_activate` -> `validate` at session start.
* **Save / Reset**: Save stores the live entries as `Brush.saved` (built-ins:
  `Library.builtin[tool].saved`; before that their saved values are the defaults); Reset sets the
  toggle and value of every saved entry -- a global entry sets the *shared* value -- except the
  brush's `ignore` set. `changed()` lights Save / Reset.
* **Icons** (`Brush.icon`, changed at once, not part of Save / Reset): `{'kind': 'tool'}` (the
  tool's icon), `'pixels'` (a 64 x 64 `PixelIcon`, base64 RGBA, drawn as one quad per run:
  `icons.custom_brushes.pixel_runs`, cached per brush revision; *From Tool Icon* scales the tool's
  PNG into it) or `'blender'` (`utils/blender_icons.py`: Blender's toolbar icons, the `.dat`
  triangle files in `datafiles/icons` -- Blender's UI icons are not reachable from a GPU
  overlay). `hue` / `saturation` / `value` keys: the icon's color adjustment
  (`model.custom_brushes.icon_adjustment`, applied to pixel and Blender icons by
  `icons.custom_brushes.shift_colors`, NumPy HSV).
* **Icon draw mode** (`brushes/icon_mode.py`): *Draw with Tools* writes the pixel icon into the
  hidden image `.Pixel Painter Brush Icon` (64 x 64, reused, left without users) and shows it in the
  session's Image Editor (the image before is remembered, with the space); every tool paints it.
  The core's 2D draw callback calls `icon_mode.tick` (copies the image back into the brush icon,
  `SYNC_INTERVAL`) and `draw_frame` (yellow `viewport_frame.ICON_EDIT_COLOR` frame while the editor
  shows it). `mask.data.allowed` skips the image. The mode belongs to a brush id, not to the
  active brush: picking tools meanwhile does not end it; *Done* (`stop`: a last copy, the library
  written, the image before shown again) -- in the Icon page and as a banner in both windows.
  Clear / From Tool Icon reach the image through `icon_mode.load`.
* **Windows** (`TOOL_WINDOWS` `brushlib` / `brushedit`; Windows ring, outer ring outside Color):
  Brushes -- the tools and the custom brushes (`SLOTS` per page), each a `FoldoutGroup` (the
  title strip folds it; `pen_brushlib_tools_open` / `pen_brushlib_custom_open`, in `layout_keys`:
  kept with the project), Edit, Save as Preset; Brush
  Edit -- icon / name, Reset, Save, move, Delete, the pages Values / Stroke / Color / Tool / Icon,
  per row Global / Own, the value, the reset toggle (`ignore`, a dot while changed). Popups
  (flyouts of the menu layer): falloff types, blend modes, Blender icons.
* Tests: `tests/test_custom_brushes.py` (model, and the service over a fake WindowManager).

## Settings popup (`ui/panels/settings_popup.py`)

The N-panel / tool header keep only the controls used while painting; options
that are set once and rarely touched live in the settings popup, a popover
panel (`IMAGE_PT_pixel_painter_settings`) with a header bar of categories
(`pixel_painter_settings_tab`, remembered). Open it with
`image.pixel_painter_open_settings` (optional `tab=`) or the Settings button in
the N-panel / header; the pen menu has its own version of it (`ui/pen/windows/settings.py`):
a setting added here should be added there too.
To add a category, add an entry to `SETTINGS_TABS` and a drawer to `_TAB_DRAWERS`.

## Texture layers (`layers/service.py`, `layers/storage.py`, `layers/properties.py`, `model/layer_stack.py`, `paint/layer_composite.py`)

Native (numpy), no shader nodes: layers belong to the texture, not to a material (one
texture in several materials -- or in none, painted in the Image Editor -- has one stack).
A texture with layers -- the *composite* -- keeps its stack in the property group
`Image.pixel_painter_stack` (`layers/properties.py`; read / written only through
`layers/storage.py`, which turns it into a `model.layer_stack.LayerStack` and back):
`uid`, `version`, `active`, `edit_mask`, a `revision` counter and `layers[]` bottom to
top, each with `uid`, name, opacity, blend mode, visible, locked, `mask_uid`, mask
enabled -- and **real ID references** `image` / `mask`. Blender therefore counts the
layer images as used, appending / linking the texture brings them along, and the user sees
and edits the stack in the N-panel. Every layer and every mask is its own image (same size
/ color space / depth, a fake user) carrying the ID property `pixel_painter_layer_uid`
(renaming images is safe; layer / mask images also carry `pixel_painter_layer_of` = the
composite's uid, which is also the composite's own `pixel_painter_layer_uid`);
`find_image(uid)` finds them. The composite's pixels are always the merged result, so
materials, the Image Editor, saving and the backup keep using the texture unchanged:
*Apply* just drops the stack.

* **Storage**: `storage.read` / `write` / `clear`; `peek` caches by `storage.signature`
  (the revision). Without the registered group (the tests' fake `bpy`) `write` keeps the
  JSON ID property `pixel_painter_layers` -- the format of older files, which `read`
  still understands.
* **IDs** (`service.repair`: on load, after the add-on is enabled, on *Refresh*, and for
  textures that appear without a load -- `depsgraph_update_post` notices more images,
  `check_new_composites` looks at composites not seen yet, e.g. appended ones): stacks of
  older files move from JSON into the group; every texture / layer / mask uid ends up on
  exactly one image -- a second composite with a taken uid (appended twice, copied) gets
  new ones, a layer image two textures (or two layers) share is copied for the second,
  other images with a taken uid get a new one; a reference without its image finds it by
  uid. `ensure_image_uid` gives any texture a uid (the backup does it for what it sends).
* **Editing in Blender**: the N-panel (`ui/operators/layers.py`) draws the group itself
  (`PIXELPAINTER_UL_layers`, top layer first; the active layer's mode, opacity, image and
  mask references, its IDs). Property update callbacks (inactive while `storage` writes)
  call `service.on_user_edit` (merge again; the active layer becomes the session's),
  `on_user_rename` (the images follow) and `on_user_reference`: another image as a layer's
  image / mask is accepted when it has the texture's size and belongs to no other stack
  (adopted: uid, owner, fake user; the old image orphaned), else the reference is put back
  and the status line says why. Blender records these undo steps itself.

* **Paint target**: `blender_utils.get_paint_image` = `layers.paint_target(get_display_image)`:
  the active layer, or its mask while *Edit Mask* is on. Every tool, the Filling window,
  selection copy / paste and Paint Selected Faces paint the layer without knowing about
  layers. Code that needs the *shown* texture uses `get_display_image` (Save Image, the
  Ctrl eyedropper's color). A locked / hidden layer is refused by
  `layers.check_paintable` (`StrokeTool.paint`, `extras.operations._paint`,
  `selection.geometry._blit_pending`; the reason goes to the `layers` log).
* **Merging** (`paint/layer_composite.py`, pure): separable blend modes with alpha (W3C
  model) using `paint.blending.blend_pixel_arrays`; opacity and mask (gray x alpha) scale
  the layer's alpha; uncovered texels keep the RGB below. `pixel_io._upload` calls the
  service's listener (`pixel_io.set_upload_listener`): for a layer / mask image it compares
  the new pixels with the cached ones (`_Cache`: one composite's layers at a time), merges
  only the changed box and uploads the composite (+ `update_tag` for the 3D Viewport).
  Structural edits re-merge everything (`refresh`); property edits re-merge from the cache
  (`remerge`).
* **Model masks** (`Layer.mask_model`, `layer_stack.model_mask`; stored as JSON in the
  layer's `mask_model` property): a layer mask made of mesh faces -- `{'faces': {object:
  [faces]}, 'grow', 'invert'}`. The mask is still an ordinary mask image (white on the
  faces, black elsewhere), so merging, packing, the backup, Apply Mask and duplicating
  (the copy gets its own faces) treat it like any mask. `ADD_MODEL_MASK` (Layers window
  *New* > Model Mask, a row's menu, the N-panel; `mask.target.add_model_mask`) starts
  with the paint mask's faces (1:1), else every face of the active / selected
  meshes. With Edit Mask on, the Mask window's selection tools edit it
  (`mask.target.LayerTarget`): a drag writes the mask image directly (merged live) with
  one history step and one `set_model_mask` undo step at its end. Painting it by hand is
  refused (`block_reason`, `MODEL_MASK_BLOCK`). `INVERT_MASK` also flips its `invert`;
  `UPDATE_MODEL_MASK` draws it again from its faces (after mesh / UV edits);
  `BAKE_MODEL_MASK` forgets the faces -- a texture mask, painted from then on. The mask
  chip shows an orange corner; Edit (or a tap on the chip) opens the Mask window.
* **Groups and FX layers** (`model/layer_stack.py`, `model/layer_fx.py`, `paint/layer_fx.py`):
  `Layer.kind` is `PIXEL`, `GROUP` or `FX`; only pixel layers own images (`frame_uids()` is
  empty for the others, so everything that walks images -- cache, repair, bundles, packing
  -- skips them), all kinds may have a mask. Groups stay a flat list: `Layer.parent` names
  the group, a group's members lie contiguously right below it (its *block*,
  `block_start(i) .. i`); `LayerStack.normalize` restores that shape after every edit and on
  load. Editing moves blocks: `step` (Up / Down: into open neighbour groups, out at a group's
  end), `move_to(src, gap, into)` (drag & drop: a gap lands in the group of the layer below
  it; `into` = top member of a group), `group` / `ungroup` / `remove_block`. `rows()` is the
  list the windows show (folded groups' members left out). Merging builds a tree of
  `layer_composite.Part`s (`core._parts`): a group merges its parts from transparent and
  blends the result like a layer, or -- *Pass Through*, the default for new groups --
  merges them right onto what lies below, the change mixed in by opacity x mask; an FX
  layer filters what lies below it in its scope and mixes the result in by blend mode,
  opacity and mask. Filters anchor their patterns (dither, noise, pixelate blocks) to the
  texture (`origin`), and a box merge takes in the sum of the shown FX layers' `reach`
  around the box -- both the region read and the region written grow -- so a stroke merges
  exactly what a whole merge would. FX settings are a dict (`Layer.params`, stored as JSON
  in `fx_params`), always read through `layer_fx.normalize` (defaults, clamping).
  FX layers have no lock (`from_dict` clears it, `set_property` ignores it); their row's
  padlock column opens the FX Settings window (`ui/pen/windows/layer_fx.py`, tool window
  `fxsettings`, always the active layer), so the row draws no picture. New FX layers come
  from the FX window (tool window `fx`, `FxLibrary`; folded kinds: state `pen_fx_closed`):
  a tap runs `FX_<id>`, a drag carries the payload `('fx', id, None)` onto `LayerList`
  (`accepts` / `accept_drop`; the release point: `PenBar.drop_point`) -- `layer_add_fx` ->
  `operations.add_fx(gap=, into=)` inserts it on top, then `move_to` the drop place. A
  Curves FX's `CURVE` parameter is edited in the curve window `curve_fx` (kind `tone`).
  A row dragged onto the toolbar's Delete (`LayersMenu.drag_delete`) deletes that layer. A pixel layer can hold FX layers as children
  (`parent` = its uid; only FX -- `_container_ok`; they do not count as a group level): they
  filter only it, merged as `Part('HOOKED', (layer, [fx parts]))` -- the layer's own pixels
  filtered, then blended with its mode, opacity and mask. Elsewhere an FX filters all below
  it in its scope. `owner(i)`, `has_members(i)`, `attach(i)` (*Apply Only to Layer Below* /
  *Apply to All Below*); a drop among a layer's FX that is no FX lands below the layer;
  Merge Down of the lowest child bakes it into its layer (`_bake_fx_into_owner`), a layer
  with children merges down with them applied. Older files stored `hooked` FX above their
  layer: `normalize` (`_adopt_hooked`) makes them children. FX categories (`layer_fx.CATEGORIES`) give the UI
  its icons (`icons/layers.icon_fx_category`) and colors (`metrics.FX_TINTS`).
  Group / FX layers are never painted: `paint_target` gives their mask (`editing_mask()` is
  on for them whenever they have one) or the composite, which `block_reason` refuses with
  a reason; hidden / locked groups block their members (`shown`, `locked_by`).
* **Undo**: layer pixels are ordinary history steps of the layer images. Structural edits
  push a global undo step (`history.push_undo`), which restores the property group; sliders push
  one step after `PUSH_DELAY` without changes. Removed layers' images are only orphaned (no
  fake user), so undoing a removal finds them; they disappear after saving and reopening.
  The active layer / Edit Mask is session state (`_selection`, by layer uid): undo does not
  switch layers (after an undo the group's `active` is set back to it, so the N-panel
  agrees). `undo_post` / `redo_post` (registered after `core.history`'s) and
  `load_post` re-merge (on load only when the texture differs: no false "modified").
* **Saving**: `save_pre` packs every layer / mask image that is not packed or is dirty
  (PNG, or OpenEXR for float images); a failed pack goes to the status line.
* **Data safety**:
  - *Never merge an incomplete stack*: `_cache_for` lists shown layers whose image (or
    enabled mask) is missing / another size / unreadable in `_Cache.missing`; `_upload` then
    does **not** write the texture (it keeps its pixels), `merged_pixels` returns None, Merge
    Visible / Flatten / Apply refuse. After loading a file, layer images that are generated
    and not packed (their pixels were never saved) are `_suspect` and count as missing.
    *Refresh* accepts the stack: suspects are cleared, layers still missing are hidden
    (undoable) and the rest is merged.
  - *Texture file newer than the layers*: `save_pre` (`_stamp_files`) stores the composite's
    file as `size:crc32` in the ID property `pixel_painter_file_stamp`. On load
    (`_recover_drifted`, before the merge) a changed file whose pixels do not match the
    merged layers (saved again without the .blend, or edited in another program) becomes
    the top layer *Recovered* instead of being overwritten; with no room for a layer
    (`MAX_LAYERS`) the texture is left unmerged. Packed / generated composites have no
    stamp (their pixels are saved with the layers).
  - *Redo of created images*: Blender rebuilds an image a redo re-creates from its creation
    settings (blank). `_new_image` (and backup restore) therefore create images blank and
    write their content as a history step (`history.record_new`); `history` marks images an
    undo removed as `GONE` and, when one comes back, replays its whole chain from the
    creation (`transition`). Uniform boxes (a new image's blank "before") are stored as one
    broadcast pixel (`history._compact`), so these steps cost one copy of the content.
  - *Undo / redo of images created in this session* (verified in Blender 4.2, headless): every
    stroke changes the image's history stamp, so an undo / redo re-reads the image ID -- and
    an image created in this session (a new layer, a New Image texture; packed or not) comes
    back with its *creation-time* pixels, while one loaded from a file keeps its pixels. The
    boxes of the undone steps alone then left the rest blank (one Ctrl+Z cleared a new layer;
    redo brought back only one stroke). `history._current` keeps each image's full pixels at
    its applied stamp; `_base_pixels` uses them as the base when the buffer differs from them
    inside any box the image's steps painted (= Blender reset it), else the buffer (so edits
    by Blender's own brushes elsewhere survive). Layer images are also packed when created.
  - Undo / Redo buttons record a slider's waiting step first (`flush_pending_undo`);
    Ctrl+Z drops it (`undo_pre`), so nothing is pushed after an undo (that would wipe redo).
* **Show Layer Image** (`pixel_painter_layers_show_image`, settings.json; the Layers
  window's *More* popup and the N-panel): a tap on a row's picture (`LayerItem.on_picture`)
  runs `FOCUS` instead of `SELECT` -- `service.focus_layer` selects the layer and shows its
  own image in every Image Editor showing the texture or one of its images (tapped again:
  the texture; the N-panel's eye next to *Image* does the same). The editor then shows a
  layer image, which `target_for` maps back to the texture, and painting goes into what is
  shown. So that this stays the layer painted on, `service.run` / `on_user_edit` end with
  `follow_focus`: editors showing one of the texture's images switch to `paint_target`
  (another layer chosen, Edit Mask, a deleted layer, Apply -> the texture).
* **UI**: the pen window `ui/pen/windows/layers.py` (`LayersMenu`: rows with eye, padlock,
  the layer -- thumbnail via `gpu.texture.from_image`, tap selects, a drag reorders through
  `LayerStack.drop_index` -- and the mask chip; the blend popup is a flyout of the menu
  layer), actions in `tools/pen/actions/layers.py`; the operator
  `image.pixel_painter_layer` (`action`, `index`) and the N-panel block in
  `ui/operators/layers.py`. Actions by name: `layers.service.run` / `ACTIONS`.
* **Animated layers** (`model/layer_stack.py`: `Layer.tiles` / `frames`, `LayerStack.frame` /
  `fps`): a layer with `tiles` N is an N x N tiled animation. Every frame is an image of its
  own at the texture's size (so painting, undo, packing and merging stay per image): frame
  0 is the layer's image (`uid`), `frames` the uids of frames 1 .. N x N - 1, kept as real
  ID references in the layer's `frames` collection (`PixelPainterFrameRef`). Frame images
  carry the layer IDs plus `pixel_painter_anim` ("4x4"), `pixel_painter_frame` (index) and
  `pixel_painter_frame_of` (the layer's uid). `LayerStack.shown_uid(layer)` -- the frame
  shown (`frame % its frame count`) -- is what `_parts` merges, `paint_target` paints and the
  thumbnails show; the merge cache holds every frame, so `set_frame` only re-merges. The
  frame shown is session state (`_frames`, like `_selection`); `set_frame(store=True)` /
  `animation.stop()` write it to the group without a new revision (`storage.set_frame`).
  `set_animation` (`ANIM_<N>` / `ANIM_STILL`: new frames copy the last one; fewer frames /
  still: dropped frames are orphaned, kept for undo -- still keeps the frame shown),
  `duplicate_layer(frames=)` (`DUPLICATE` / `DUPLICATE_FRAME`), `copy_frame` (`COPY_FRAME`),
  `export_layer` (`EXPORT`: a plain image -- an animated layer's `sheet_pixels`: frames left
  to right, top to bottom). Merge Down refuses animated layers; Merge Visible / Flatten
  keep the frame shown (the kept layer becomes still); Apply Mask bakes into every frame.
  `repair` treats frames like layer / mask images (uids, owner, copies, lost references).
  UI: the Layers window's *Layer* popup (`layer_flyout`) with *Animation...* (its own popup,
  `anim_flyout`: Still / N x N, the Animation window) and *Duplicate* -- for an animated
  layer, like the toolbar's Duplicate, a popup (`duplicate_flyout`): the whole layer or only the
  current frame (`DUPLICATE` / `DUPLICATE_FRAME`; the pen window no longer offers `COPY_FRAME`,
  the N-panel still does) --, the Animation window (`ui/pen/windows/animation.py`: previous / play / next, Frame
  and FPS knobs, `FrameGrid` laid out like the sheet), the N-panel's animation rows.
* **Layers window**: the bar on the window's bottom edge (`frame.LengthHandle`,
  `WindowLayout._window(length=)`: `LayersMenu.length_begin / length_drag / length_end /
  length_enabled`) sets the rows shown (`pen_layers_rows`, 3 .. `ROWS_LIMIT`); the wheel
  scrolls over the whole layers group (`wheel_area`); an eye / padlock pressed and dragged
  up / down sets every toggle it passes to the same state (`SweepToggle`, `sweep_begin` /
  `sweep_over`).
  - *Smooth scrolling*: `pen_layers_scroll` is the scroll position (rows, may be a fraction);
    the list shows `LayersMenu.view_offset()`, eased toward it by `advance_scroll` (called by
    `FrameColumn.arrange` before the frame's reads, asks for frames while it moves:
    `SCROLL_SPEED`). `scroll_pos()` = (first row, fraction): `slot_layer` maps the slots from
    the first row (one extra slot -- `ROWS_LIMIT + 1` rows are built -- while a fraction is
    shown), `LayerList.arrange` moves the rows up by the fraction, `LayerList.draw` cuts them
    off at its rect (`draw.clipped`) and `LayerList.pick` ignores what is cut off. The wheel
    glides by whole rows; the scrollbar's thumb moves the list at once (`immediate=True`) and
    glides onto a whole row when let go.
  - *Dragging a row*: the layer pressed is kept (`LayerItem._src`, `drag_start`), so the list
    may scroll under it: the wheel (`LayerItem.drag_wheel`, via the overlay) and holding it
    within `AUTO_MARGIN` of the list's top / bottom edge or past it (`_auto_speed`: `AUTO_MIN`
    rows / s at the margin plus `AUTO_GAIN` per px farther, at most `AUTO_MAX`); after every
    layout `refresh_drag` recomputes where it lands.
  - *Selection* (session state of the window, by uid: `_sel`; reset when another layer
    becomes active elsewhere -- `_sel_active`): plain tap = that layer only, Shift+tap
    adds / removes (on the active one: off, the nearest selected one becomes active), Ctrl+tap
    selects the rows from the active one to it (`tap_select`; the modifiers come from
    `PenBar.modifiers`, the last event's). Selected rows are highlighted (`is_selected`), the
    active one keeps its band. Several selected: they drag together (`drag_set` =
    `LayerStack.roots` of the selection -> `layer_drop_many` -> `layers.drop_layers` ->
    `LayerStack.move_many`, order kept, a group with its layers) and the *Selection* group /
    the row menu's *Put N Layers into a New Group* group them (`layer_group_many` ->
    `layers.group_layers` -> `LayerStack.group_many`: the group takes the topmost one's
    place). A '...' on a selected row keeps the selection.
  - *Renaming*: no name field on top any more; a double tap (`DOUBLE_TAP` s, `double_tap`)
    on a row's name shows the row's own `TextField` (`LayerItem.field`, a child laid over the
    name) with the keyboard focus (`begin_rename` -> `Overlay.set_focus`); its commit calls
    `layer_rename(text, index)`.
* Tests: `tests/test_layers.py` (stack, merging), `tests/test_layer_service.py` (the service
  against a fake `bpy` whose images have a fake property group: storage, migration, ID
  repair, N-panel edits, animated layers, playback), `tests/test_layers_window.py` (the
  window without drawing: rows, sweeps, the bottom bar, smooth / auto scrolling with a fake
  clock, rename, selection, the popups), `tests/test_animated_layers.py`
  (frames in the model, bundles). The RNA side (update callbacks, ID references, save /
  reopen, undo, append twice, migration; animated layers: frame references, save / reopen,
  undo, the bundle) was checked in Blender 4.2 headless.

## Texture backup (`backup/`, `ui/pen/windows/backup.py`, `ui/operators/backup.py`)

A helper process keeps the project's unsaved textures in RAM and writes them to disk
when Blender closes or crashes, and every `pixel_painter_backup_autosave` minutes while
it runs (`pixel_painter_backup_enabled`, default on).

* **Helper** (`backup/helper.py`, stdlib only, started as `python -I helper.py --root
  <cache> --pid <blender>` with Blender's Python, `service.python_executable`; Windows:
  no console, out of Blender's job object): holds the textures zlib-compressed in RAM.
  Blender is gone when its stdin pipe ends or the pid stops (`ParentWatch`); then it
  writes one save, prunes and exits. `detach` (sent by `service.unregister`, which
  Blender also runs on a normal exit) marks the save `closed`, otherwise `crash`; after
  `detach` / end of the pipe with Blender still alive for `GRACE` s (Reload Scripts,
  add-on disabled) it quits without saving. `quit` (backup switched off): no save.
  `save` (*Backup now*, `image.pixel_painter_backup_now` after a forced sync) writes a
  `manual` save at once and keeps running; on exit no new save when nothing changed since.
  **Auto save** (`--autosave` / config `autosave`, seconds; 0 = off): when something
  changed and that long passed since the last write, an `auto` save -- one per session,
  each replacing the last (`write_save(replaces=...)`); the exit save and *Backup now*
  replace it too, it is deleted when nothing is unsaved any more or the backup is switched
  off. A power cut / OS crash (both processes die) leaves the last auto save.
* **Protocol** (`backup/protocol.py`): a JSON header line + `nbytes` raw bytes; ops
  `config` (`keep`, `days`, `autosave`), `image`, `forget`, `save`, `detach`, `quit`.
* **Store** (`backup/store.py`): `<Blender config>/apu_pixel_painter/backup/` with
  `index.json` (every save and its files: name, size, dtype, crc, colorspace, uids, ...;
  newest first), `saves/<id>/NNN.png` (8-bit textures: a plain RGBA PNG, rows top to
  bottom, filter 0, written by the stdlib -- `encode` builds the image data when the
  helper receives the bytes, `png_bytes` wraps it) or `NNN.bin` + `NNN.json` (float
  textures: zlib float32, Blender's row order), `helper.log`. **Every file describes
  itself**: the PNG's `iTXt` chunk `pixel_painter` / the `.json` holds its index entry
  (`format` 2, name, `image_uid`, bundle fields, size, color space, ...) plus `save` (id,
  time, reason, .blend). So `load_index` rebuilds a missing / unreadable `index.json` from
  the folders (written back by `saves()`), and `prune` adopts an unlisted folder older than
  `ORPHAN_AGE` that describes a save (else removes it) -- a broken index never deletes the
  backups. Chunk CRCs are checked on reading. Saves of format 1 (`.bin` only) still read.
  Index writes are atomic and go through a lock file (several Blender instances share the
  cache). `prune(keep, days)`: at most `keep` (1..5), none older than `days` (0 = no
  limit); over the limit the oldest `closed` / `manual` save goes first, `crash` / `auto`
  (`PROTECTED`) only when no other is left and never the newest -- *Backup now* never
  pushes a crash backup out.
* **Service** (`backup/service.py`, `SERVICE`): a persistent 1 s timer follows the
  setting (starts / restarts / stops the helper) and every `pixel_painter_backup_interval`
  s syncs: images `wants()` (type IMAGE / UV_TEST, `is_dirty`, or packed while the
  .blend is dirty) whose history stamp (`core.history.STAMP_KEY`) or size changed are
  read (`pixel_io.read`) and queued -- 8-bit textures as exact bytes, top row first
  (`encode_pixels`: Blender stores them as bytes), float ones as float32; each with its
  `image_uid` (`layers.service.ensure_image_uid`) and `format`; every `RECHECK_EVERY`-th sync compares the crc of
  the rest (Blender's own brushes). Saved / removed images are `forget`-ed. A `_Sender`
  thread writes the pipe (latest message per image wins); no sync during a stroke.
  A second timer (`pixel_painter_backup_active_interval`, default 5 s, 0 = off) runs
  `sync_active`: only `active_images()` (Image Editor images, Texture Paint canvases) and
  their bundles; `focus_names()` (those images, their composite, the painted layer / mask)
  are always checksummed, the other bundle members only by history stamp; never forgets.
  Keep / days changes prune after `PRUNE_DELAY` (a dragged slider passes smaller values).
* **Layer bundles** (`backup/bundle.py`, stdlib only; `layers.service.bundle`): a texture
  with layers is backed up as a bundle -- the composite plus every layer and mask image,
  each an ordinary `image` message whose metadata adds `bundle`, `bundle_uid`, `role`
  (`composite` / `layer` / `mask`), `uid`, `layer` and, on the composite, `stack` (the
  layer JSON); the helper and the store keep them like any metadata. `_collect` keeps
  every member while any one of them `wants()` backing up (a save never holds half a
  bundle), so `sync_active` sends the whole bundle of the texture being painted; the
  bundle metadata is part of the change token (a stack edit resends the composite).
  Layer images of deleted layers (`layers.service.is_orphan`, kept only for undo) are
  skipped. `bundle.group` turns a save's entries into rows (one per bundle, members in
  stack order), used by the Backup window, the settings popup and restore.
* **Restore** (`backup/restore.py`): the target is found by uid (`find_target`: the image
  carrying `image_uid` / the bundle's uid -- a renamed texture is found; old backups and
  images without a uid by name; same name but another uid = another texture, left alone).
  Found with the same size (and not *as copy*): pixels replaced through `history.begin` /
  `commit` (undoable); otherwise a new image (the saved name, or `<name> (backup <time>)`;
  new images get a fake user, are packed at once and record their pixels as a history
  step -- safe across saving and undo / redo). A texture that is gone comes back under its
  saved uid(s) unless restored as a copy (and no image has them). A plain
  backup of a texture that has layers now is restored as a copy (the next merge would replace
  it). A bundle restores as a whole
  (`restore_bundle`): in place, layer images are found by uid (replaced) or created, and
  the saved stack is installed (`layers.service.adopt` / `install_stack`, then merged); as
  a copy, every layer / mask gets a fresh uid (`bundle.remap_stack`), so the copy never
  shares layer images with the original. A layer image of another size is released
  (`layers.service.release`: no uid / owner / fake user) before its replacement is made, so
  no two images share a uid; images of the replaced stack the restored one does not use are
  orphaned (`install_stack`). A bundle without its layer list is refused (an error). Operators `image.pixel_painter_backup_restore`
  / `_delete` / `_clear` / `_sync`.
* **UI**: the Backup window (Windows ring, outer ring after Brushes; `BackupMenu`, a body
  window like Palettes; actions in `tools/pen/actions/backup.py`) and the settings
  popup's *Backup* tab. Three section tabs on top (`pen_backup_section`, default
  *Actions*) show one part at a time: *Actions* (the program), *Backups* (Show / saves /
  images; the crash '!' opens this one) and *Settings* (Options). The window's *Show* tabs (session state `pen_backup_tab`, default
  *All*) filter the saves and their images: *Current* -- the textures of the current
  object (`service.current_images`: the active object's Image Texture nodes, node groups
  included, its paint slots and the open images; a layer image stands for its texture),
  matched by name or uid (`backup/views.py`); a save's *Restore* then restores only those
  (operator `image_names`). *All* -- every save. *By Day* -- one sub tab per day with saves
  (`views.days`, "Today" / "Yesterday" / "Nov 27"; `pen_backup_day`).
* Tests: `tests/test_backup_views.py` (days, labels, matching rows),
  `tests/test_backup.py` (protocol, store, PNG files and their metadata, index
  rebuild, adopting folders, the helper end to end with a stand-in parent process),
  `tests/test_backup_bundle.py` (bundle rows, stack remap), `tests/test_layer_service.py`
  (collecting bundles, restoring in place / as a copy / by uid after a rename, PNG saves).

## Native backend (C#)

Pixel-heavy work runs in a C# library when it is available and the setting
**Use C# Backend** (`pixel_painter_use_native`, default on; settings popup and
pen menu > *Performance*) is enabled. Every Python implementation stays in
place as the fallback, so the addon works without the library.

```
native/
  PixelPainterNative/   C# project (NativeAOT -> plain native library, no .NET runtime needed)
    Exports.cs          C ABI entry points (pp_*), ApiVersion
    Blend.cs            blend modes (mirrors paint/blending.py)
    Paint.cs            brush paint, alpha, erase, mask restore
    Filters.cs          smooth (summed-area table), smear
    Stamps.cs           brush footprints: kernel / spray stamps, max-merge, stroke grid
    Regions.cs          selection region blend / blit
    Raster.cs           UV triangle rasterization (mask, Paint Selected Faces)
  build.ps1             build -> native/runtimes/<rid>/PixelPainterNative.{dll,so,dylib}
  runtimes/<rid>/       the built library (committed)
utils/native.py         ctypes loader + NumPy wrappers, enabled(), status()
utils/pixel_io.py       image pixel access shared by both backends
paint/native_paths.py   tool-level fast paths (footprint + paint of a whole draw step)
```

* **Build**: `powershell -ExecutionPolicy Bypass -File native/build.ps1` (.NET 10
  SDK + MSVC Build Tools on Windows). NativeAOT does not cross-compile between
  operating systems: build Linux / macOS libraries there. Blender keeps the
  library loaded: restart Blender after rebuilding.
* **Two layers**: the pixel kernels (`paint.pixels.write_pixels_to_image`,
  `set_pixels_alpha`, `paint.smooth.*`, `mask_guard.restore_all`,
  `selection.geometry.blit_region`, `paint.blending.blend_region_pixels`,
  `mask.geometry.raster_triangles`, Paint Selected Faces) each start with an
  `if native.enabled():` branch. On top of that, the stroke tools' `on_draw`
  build the whole footprint in C# via `paint/native_paths.py` (not in the 3D
  Viewport's Edge mode, where `env.expand` maps stamps over seams in Python).
* **3D Viewport, UV mode**: every stamp is clipped to the UV island under its
  center (`core.view3d.islands.island_map` / `IslandClip`, set as `env.islands` by
  `StrokeTool.paint`), so a brush near an island's edge never spills onto
  neighbouring islands or the padding. Python footprints go through
  `env.expand` / `env.clip`; the C# stamps take `env.island_labels(centers)`.
  Edge mode drops texels its unfold does not cover (`expand_footprint`).
* **3D Viewport, Edge mode filters**: Smooth and Smear read neighbouring
  pixels, so mapping the stamp alone is not enough. `env.edge_patch`
  (`core.view3d.patch.edge_patch` -> `EdgePatch`) unfolds the surface around each
  stamp (padded by the blur radius / smear reach), gathers it from the image,
  filters it with a `valid` mask (only on-surface texels are read: `pp_smooth`
  / `pp_smear` and the `paint.smooth.*_buffer` fallbacks take it) and
  scatters the result back over the seams (`tools/filters/edge.edge_smooth` /
  `edge_smear`). Smear measures its drag direction on the unfolded surface.
* **Same results**: the C# code mirrors the Python math (float32 where NumPy
  uses float32, colorsys in double, Python rounding). `tests/test_native.py`
  runs both paths on the same images; keep it passing when changing either side.
* **Adding a function**: export it in `Exports.cs` (catch everything, return a
  negative value on failure), add the signature to `_SIGNATURES` and a wrapper
  in `utils/native.py`, call it behind `native.enabled()` with the Python code as
  fallback, add a parity test. Bump `ApiVersion` / `API_VERSION` when a
  signature changes.

### Pixel access (`utils/pixel_io.py`)

Never read `img.pixels` with `np.array(img.pixels)` / `img.pixels[i]` (both copy
the whole image, the first element by element in Python) or write it directly
in painting code. Use `pixel_io`:

```python
arr = pixel_io.read(img)      # private copy (safe to keep, e.g. a back buffer)
buf = pixel_io.buffer(img)    # buffer to edit in place ...
pixel_io.write(img, buf)      # ... then always write it back
```

A stroke (`StrokeTool.begin_stroke` .. `end_stroke`) keeps the image in a
working buffer, read once; `StrokeTool.paint` wraps each draw step in
`pixel_io.deferred(img)`, so the step uploads once after the paint mask.
Code that writes `img.pixels` some other way must call `pixel_io.invalidate()`.

## Undo

Pixel changes go through Blender's own undo (`core/history.py`), so Ctrl+Z
works with any tool active. Anything that writes pixels must bracket the
change:

```python
from ..core import history
history.begin(img)         # before modifying img.pixels
...                        # modify
history.commit(img, "My Edit")   # records + pushes one Blender undo step
```

`commit` stamps the image with an ID property and pushes a global undo step;
undo/redo handlers restore the matching pixels. Operators with their own
`UNDO` flag call `commit(img, push=False)` instead. A step stores only the
bounding box of the changed pixels (before and after); `begin` / `commit` read
through `utils/pixel_io`, so call them while a stroke's working buffer is
active (`pixel_io.begin_stroke` before `begin`, `commit` before `end_stroke`).

Per-event code must not write add-on properties unconditionally: every write
sends a window-wide redraw notifier, even for an unchanged value. Use
`utils.settings_service.set_if_changed`.

## Tests

```
python -m unittest discover -s tests -v
```
