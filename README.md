# APU Pixel Painter

A Blender 4.2 addon for painting low-resolution, pixel-art textures **directly on 3D models**.

Paint in the 3D Viewport (Texture Paint mode) with pixel-exact brushes: every stroke snaps to the texel grid of the model's texture, without anti-aliasing or blur. The Image Editor is supported as well, with the same tools and settings.

<!-- Screenshot: pixel-art model being painted in the 3D Viewport, pen menu open -->
<img width="1994" height="951" alt="2026-11-27 00-56-41" src="https://github.com/user-attachments/assets/2d39f9cf-42b8-4ea1-9562-470df0ffe442" />


> DISCLAIMER: Coded primarily with Claude, partially by hand. The main goal was a drawing tool and UI that is easier to use, especially for the niche use case of pixel art.

## Pixel Art on 3D Models

- **Paints on the mesh**: the hovered texel comes from a raycast on the active mesh, so you paint where you point, at the texture's real resolution.
- **UV mode**: each stamp is clipped to the UV island under the cursor. Brushes near an island edge do not spill onto neighbouring islands or the padding.
- **Edge mode**: strokes continue across UV seams by unfolding the surface around the brush. Smooth and Smear also read and write across seams.
- **Pixel grid on the mesh**: a texel-border overlay drawn on the model; it fades out when texels get too small to read.
- **View window**: axis views, orbit / roll steps, Fit, Center, Zoom and Persp / Ortho, so you can navigate with a pen alone.
- **Paint Selected Faces**: fills the UV area of the selected faces with the primary color.
- **Save button**: saves or packs the painted image and packs its layers and masks into the .blend; a popup beside the menu lists what was saved. *Also save the project* (Settings > Pen, default off) saves the .blend too. A dot shows while the image or one of its layers has unsaved changes.

## Tools

Circle, Square, Line, Spray, Eraser, Smooth, Smear, Select (copy / paste) and Mask. Per tool falloff, strength, alpha and blend mode. Distance or Time spacing per tool (each with an optional *Constant* toggle: every pixel once per stroke, no build-up), and Alpha Lock (protects transparent pixels).

<!-- Screenshot: tools / brush outline on a model -->
<img width="307" height="231" alt="image" src="https://github.com/user-attachments/assets/78204197-4436-4759-b0dc-7952801d390b" />

## Pen Menu

An on-canvas dial for pens and tablets (enable **Pen Bar** in the tool header).

<!-- Screenshot: pen menu -->
<img width="366" height="349" alt="image" src="https://github.com/user-attachments/assets/74e23180-088b-44e3-9cbb-024f5c95b114" />

- **No hover required**: everything works with press, drag and release, because pens often cannot move the pointer without touching.
- **Dial layout**: the Size knob in the center, with pie segments in two rings around it. Categories are separated by a wider gap and a divider line.
- **Radial sliders** (Strength, Alpha, Modifier): pressing sets the value from the distance to the center, and dragging keeps setting it.
- **360° sliders**: dragging any of the smaller sliders (the spacing and jitter values, the sliders in the windows and settings) opens a round slider around the pen. The direction you drag in sets the value: straight up is the minimum, going clockwise to the maximum. Move farther out for finer steps. A tap still jumps to where you tapped.
- **Color section**: primary and secondary color, each with its own eyedropper, plus Swap. A gradient slider between the two picks an optional third (tertiary) color.
- **Color history**: the last painted colors along the outer ring; tap one to paint with it.
- **Palette band**: 24 slots. **Palettes** switches the band to the project's 24 palettes.
- **Palettes**: stored per project in the .blend. A library window imports and exports them to `palettes.json` or the clipboard. *From image...* builds a palette from an image's colors.
- **Falloff field**: one 2D swipe sets hardness (toward the center) and sharpness (along the field). A tap jumps. *Curve* opens the custom falloff curve in its own window (Edit: drag dots, drag new ones out of the dot well, drop them on the trash; Draw: draw the curve; presets, and your own saved to `curve_presets.json`).
- **Blend modes**: favorite blend modes as buttons; the Blend flyout holds the rest.
- **Undo / Redo** as buttons on the dial.
- **Grid button**: tap turns the pixel grid on or off; drag up / down sets its opacity.
- **Floating**: drag the background to move the menu, drag the corner triangle to resize it (0.2x–2x), and use the padlock to lock it. The X collapses it to a small *Pen* tab. Position, size and the open windows are stored per project.
- **Windows ring**: opens floating windows (Mask, View, Filling; its outer ring: Special, Backup, Layers, Brushes). They are movable, resizable and lockable like the menu.
- **Help mode**: tap the round *?* in the pen menu's bottom-left corner to open the Help window. Its *Help mode* toggle switches the explanations on / off -- they stay on after you close the window. Then point at any button, slider or window: a box explains it (name, what it does, tips). Everything keeps working while it is on. The Help window sets where the box goes (*Fixed*: one spot per window, underneath it if there is room; *Dynamic*: beside the window, level with the control; *Corner*: the editor's bottom-right corner), its size and its opacity. The Filling and Special windows show their status line with their own log button.
- **Filling window**: tools that work on a whole UV island or a whole connected mesh part (the arc on top switches between the two). Tap a tool, and the island / part under the cursor gets an outline (in the 3D Viewport on the mesh, in the Image Editor around its pixels). Tap the canvas to run the tool on that island / part, or tap *All* to run it on every one. The left button uses the primary color first, the right button the secondary color. All tools use the brush's blend mode, strength and alpha, and respect the mask and Alpha Lock.
  - **Fill**: fills the island / part with one color.
  - **Edges**: a band along the model's edges (edges sharper than an angle, all edges, or edges marked sharp; not the UV borders). It runs from the primary color on the edge to the secondary color and can fade out. *Symmetric* gives the same width on both sides of every edge; *Pixel line* snaps the edge onto a one-pixel line and spreads the band evenly from it. Settings: edge type, angle, placement, width per side, and a falloff curve with presets (Linear, Constant, Smooth, Sphere, Root, Plateau, Stepped, Ring, Inverted).
  - **Ambient Occlusion**: casts rays from every texel of the mesh. The result is a ramp from the secondary color (open) to the primary color (occluded), shaped by an AO curve with presets (Linear, Smooth, Strong, Contact, Hard, Stepped, Inverted). Settings: samples and distance. With *Fade*, open areas keep their pixels.
  - The settings of the armed tool sit around the window's circle like the pen menu: choices as icon buttons in the rings, the sliders on the outer ring's sides, colored by kind (tools blue as in the pen menu). *Placement* swaps between Symmetric and Pixel line; *Curve* opens the tool's curve in a curve window (the same one as the falloff).
- **Mask editing** outlines the island / part under the cursor as well. The *Opacity* slider beside *Show* in the Mask window sets how strong the red stripes over protected areas are (its first half covers 0–10 % for fine control).
- **Special window** (Windows ring, outer ring): special brushes. Tap one to paint with it; tap it again to go back to the tool you used before. Size, strength, alpha, M and the falloff are set on the pen menu as for every tool; the window holds each brush's own two settings. All of them respect the mask, Alpha Lock and undo.
  - **Rust**: mottled patches mixing the primary and secondary color (right button: swapped). The pattern is anchored to the texture, so going over a spot again keeps the same rust. *Scale*: patch size; *Coverage*: how patchy.
  - **Particles**: in the 3D Viewport, small bodies are thrown at the model and fall under gravity. A hard hit bounces (*Bounces* times, small hops), then they **slide down the surface** -- over bends, along walls, wrapping around edges and running down the next face (fast ones fly off edges) -- leaving a dent where they land and a streak where they slide: chipped edges, runs, wear and tear. They stop when they come to rest or once they are well outside the model (its bounding box x2). In the Image Editor they land in the brush and hop downward. *Count* per stamp, *Size* the dent radius, *Amount* how strongly they paint. While you paint, their paths and impacts are drawn over the canvas and fade out.
  - **Noise Blur**: a grainy blur -- pixels take random neighbours. *Scatter*: how far; *Grain*: fewer samples, noisier.
  - **Pull**: liquify. *Drag* moves pixels along with the cursor without smearing; *Pinch* sucks them into the brush's center, *Push* pushes them away from it (the right button does the opposite). *Pixel* keeps pixels crisp, *Smooth* blends between them.
  - **Repair**: a healing brush. *Auto* finds a matching patch around each stamp (spot healing). *Source*: right-click sets the source, then strokes copy from it (aligned) while the colors are matched to the surroundings. *Texture* 0 gives only a smooth fill.
- **Backup window** (Windows ring, outer ring, beside Settings): an optional texture backup. *Run backup program* starts a small program next to Blender (Blender's own Python, no extra install). It keeps every texture with unsaved changes in RAM -- nothing is written while you work -- and only when Blender closes or crashes does it write them to disk, then it quits itself. Textures you saved are dropped from it, so closing with everything saved leaves no backup.
  - **Sync now** sends the changed textures to its RAM right away (nothing on disk); **Backup now** also writes them to disk at once as a *manual* backup (it counts toward the kept backups; if nothing changes afterwards, closing adds no second copy).
  - **Layers**: a texture with layers is backed up as one bundle -- the texture, every layer and mask, and the whole layer order: groups (with their masks and Pass Through), FX layers with their settings (also which layer they belong to), every layer's mode, opacity, visibility and lock. When any part of it changes, the whole bundle is kept, and *Sync active image* sends the whole bundle of the texture you are painting. In the image list it is one row ("+ 3 layers, 1 group, 2 FX"); restoring brings back the texture with all its layers (*Restore as copy*: a new texture with its own copies of the layers).
  - **Backups**: the last 1-5 backups (*Keep backups*), each with date, *crashed* / *closed*, the .blend and its textures. *Images* lists a backup's textures, *Restore* restores one or all of them: an image with the same name and size gets its pixels back (undoable), otherwise a new image is created (*Restore as copy*: always a new image).
  - **Options**: *Delete after* N days (0 = never), *Sync all every* N seconds (every unsaved texture), *Sync active image every* N seconds (default 5, 0 = off: only the image open in an Image Editor or the texture paint canvas, sent more often), *Clear cache*, *Open folder*. The cache lives in Blender's config folder (`config/apu_pixel_painter/backup`), documented by `index.json`. The same controls are in the settings popup's *Backup* tab.
- **Layers window** (Windows ring, outer ring, beside Palettes; more than 8 layers: scroll the list with the mouse wheel or the scrollbar beside it): paint on layers above the texture -- to work non-destructively or to keep details on their own sheet. *Enable Layers* turns the texture's pixels into the *Background* layer; the texture itself always shows the merged result, so materials, saving and exporting keep working as before.
  - **List** (top layer first): the eye shows / hides a layer, the padlock locks its pixels (locked and hidden layers cannot be painted), tap a layer to paint on it, **drag it up or down to change the order** (a line shows where it lands). Each row has a thumbnail, its mask (if it has one) and **...**: the layer's menu (Add Mask, Put into a New Group, animation, Copy Frame, Export; FX layers: FX Settings, Apply Only to Layer Below).
  - **Active layer**: name (tap to rename), blend mode (all brush blend modes) and opacity. **New** opens a popup: *Pixel Layer* (a new empty layer), *Group*, *Mask Layer* (a mask on the active layer) or *Image...* (a list of the project's images with thumbnails: images of the texture's size first, the ones open in an editor first; other sizes are scaled to the texture, nearest neighbour; names starting with "." left out; tap one to add a copy of it as a new layer). Duplicate, Move Up / Down, Merge Down, Delete (asks first; or drag a layer's row onto it). *FX Window* at the bottom opens the FX window.
  - **Masks**: the chip at the right of a row adds a mask or switches between painting the layer and its mask (black hides, white shows). *Use* turns it off without deleting it; *Invert*, *Apply* (bakes it into the layer's transparency), *Delete*.
  - **Groups**: *New > Group*, or *Layer > Put into a New Group*. A group's layers are listed indented below it; its arrow folds them. Drag a layer onto the middle of a group's row to put it in; Up / Down move into and out of groups. A group has its own mode, opacity and **group mask** (hides the whole group). *Pass Through* (on for new groups) merges its layers right onto the layers below, so FX layers in it change those too; off, the group is merged on its own first. *Ungroup*, *Merge* (one pixel layer).
  - **FX layers** (the **FX window**: *FX Window* at the bottom of the Layers window -- every filter by kind, two columns, each kind folds; tap a filter to add it above the active layer, or drag it into the layer list: it lands where the line shows, onto the middle of a pixel layer's row it goes on that layer only): non-destructive filters of the layers below them (in their group), in five kinds -- each with its own icon and color, which also tints the FX rows: **Color** (Hue / Saturation with Colorize, Color Overlay, Gradient Map, Invert), **Tone** (Brightness / Contrast, Levels, **Gradation Curves** -- RGB or one channel, the curve edited in its own curve window with presets --, Threshold), **Pixel Art** (Posterize and Quantize to Palette -- *Use Active Palette* -- both with ordered dithering, Pixelate), **Detail** (Blur, Sharpen, Noise), **Edges** (Outline inside / outside, Drop Shadow). An FX layer has no lock and no picture: its button there (its kind's icon) opens the **FX Settings** window on it -- tapped again, closes it (also *...* > FX Settings); the window follows the active FX layer and has *Reset to Defaults*. Opacity, mode and a mask (painted directly) set how much and where an FX applies. An FX layer filters every layer below it (in its group) -- unless it is a **child of a pixel layer**: then it filters only that layer, e.g. an Outline or Drop Shadow of just that layer. Make it one with *Apply Only to Layer Below* (*...* menu or the window; again: *Apply to All Below*) or by dragging the FX row onto the middle of the layer's row. A layer's FX are listed indented under it (its arrow folds them) and move, hide, delete and duplicate with it. *Merge Down* bakes an FX into the layer below -- an FX on a layer (the lowest one) into that layer; a layer with FX merges down with them applied.
  - **...** (bottom right): *Merge Visible*, *Flatten* (one layer) and *Apply Layers* (keep the merged texture and remove the layers). Everything is undoable.
  - Every tool paints on the active layer (or its mask); the Ctrl eyedropper picks the merged color. Layers are separate images packed into the .blend when you save it. The same controls are in the N-panel's *Layers* box.
- **Brushes window** (Windows ring, outer ring, outside Color): your brushes -- every painting tool and your **custom brushes**. Tap one to paint with it.
  - **Save as Preset** stores the current tool with all its settings as a new custom brush: size, strength / alpha / M (both mouse buttons), spacing, jitter, falloff (type, Shape values, custom curve), blend mode, Alpha Lock and the tool's own settings. The *Tools* group folds away with a tap on its title.
  - **Edit** opens the **Brush Edit** window for the current brush. Each value has *Global* / *Own* (the shared value every tool uses, or this brush's own -- a custom brush can keep its own blend mode, falloff shape or curve too; the shared one comes back when you switch away), the value and a reset arrow (cross it out and *Reset* leaves that value alone; a dot shows it changed).
  - **Save** (gray until something changed) stores the current values; **Reset** goes back to them -- for a value that uses the shared one, it sets the shared value. Changes you did not save stay with the brush when you switch to another one.
  - Custom brushes get a name and an icon: the tool's icon, a **64 x 64 pixel icon** or one of Blender's tool icons, with its own hue, saturation and brightness. **Draw with Tools** shows the pixel icon in the Image Editor and you paint it with every tool, like any texture (a yellow frame marks the mode; *Done* ends it and shows your texture again). *From Tool Icon* starts from the tool's icon, *Clear* empties it. Built-in tools use the same window for the settings they have (Save / Reset work for them too). Custom brushes are kept in `custom_brushes.json` in the add-on folder, for every project.

### Color Selector

<!-- Screenshot: color selector -->
<img width="221" height="187" alt="image" src="https://github.com/user-attachments/assets/c260a375-53ed-4f8a-bdca-96132b7f6276" />

- **Relative swipes**: press anywhere on a part and drag. The selection moves by the drag distance instead of jumping under the pen; a tap jumps.
- **Shift** slows the movement for fine adjustments. RMB / Esc restores the previous color.
- **Hue and saturation survive** dragging through grey or black.
- **Old / new bubble**: compares the new color with the previous one. With *Preview* on, the brush keeps its color until you tap the bubble.

### Color Dragging

<!-- Screenshot / GIF: dragging a color onto a palette slot -->
<img width="205" height="116" alt="image" src="https://github.com/user-attachments/assets/3b5f104e-93e4-4efd-ba81-1765be8e001d" />

Colors can be dragged between the pen menu's widgets (setting: *Drag Colors*). A short press still counts as a tap.

- **Drag sources**: primary / secondary color, the tertiary bubble, history colors, palette colors, and the color selector's old / new bubble.
- **Drop on a palette slot**: stores the color there; palette onto palette swaps the two.
- **Drop on primary / secondary**: sets that color.
- **Drop a palette color off the menu**: removes it from the palette.
- **Whole palettes**: in the palette view, palettes are dragged the same way: slot to slot (swap), into the library (save), or from the library onto a slot (load). Dropping a palette off the menu deletes it after a confirmation.
- **Empty slots**: tap an empty slot to store the current color.

## Shortcuts

| Key | Action |
| --- | --- |
| Ctrl | Color picker |
| Alt | Line drawer |
| Shift | Smoothing (LMB) / Eraser (RMB) |
| W | Tool menu |
| Shift + W | Blend modes |
| E | Color select |
| Shift + E | Strength, Modifier, Alpha menu |
| Shift + 1–7 | Quick tool selection |

In Selection mode:

| Key | Action |
| --- | --- |
| Ctrl + C / Ctrl + V | Copy / paste |
| Shift | Mirrored scaling of the selection rectangle |

## Settings

The N-panel and the settings popup contain:

- **Spacing** (bottom right, per tool; *Spacing per tool* off in the settings: one for all): the mode button (an icon: *Distance* ↔ *Time*; a readout beside the menu names the new mode) and the value (drag it: the 360° slider); the *Constant* toggle is its own round button past it, below *Alpha Lock*. *Distance* stamps every N pixels (1 = every pixel); *Time* stamps every N ms while held, also standing still (airbrush; the first 60 % of the slider cover up to 100 ms). *Constant* (both modes) paints every pixel once per stroke, no build-up. Below it the *Jitter* capsule. The palette and the color history sit top right, outside S / A / M, divided by a thin line.
- **Jitter** (top right, below the spacing): every stamp lands at random within the radius (the slider; 0 = off) of its place on the stroke. Every tool uses the global radius until its *Global* switch (settings > Tools) is turned off. The button left of the slider opens the distribution curve: left = on the stroke, right = at the radius, up = more stamps there (presets: Even, Center, Edge, Ring).
- **Shared settings**: whether tools share global Size, Strength, Alpha and Modifier, or keep their own.
- **Pen UI**: menu side, Reset Pen UI, color preview, Drag Colors, pressure mapping.
- **Saving**: Auto / Pack / File, optionally saving the .blend afterwards.
- **Performance**: an optional C# backend (Windows, `native/`) for pixel-heavy operations. The NumPy fallback produces the same results.
- **Backup**: the texture backup program (see the Backup window above).

## Requirements

Blender 4.2.

<details>
<summary>Older screenshots</summary>

<img width="646" height="661" alt="2026-04-19 19-19-18" src="https://github.com/user-attachments/assets/2ec504ea-4fdd-437b-adf3-cc16e735dbda" />
<img width="397" height="356" alt="2026-04-19 19-19-08" src="https://github.com/user-attachments/assets/36a1daf2-6d37-47a4-b109-8bd883d385bb" />
<img width="558" height="409" alt="2026-04-19 19-18-48" src="https://github.com/user-attachments/assets/16031655-11cc-4d79-864a-54554d6e9ff6" />
<img width="606" height="352" alt="2026-04-19 19-18-36" src="https://github.com/user-attachments/assets/e91eead1-4363-46be-8cab-adadd8a89a83" />
<img width="724" height="439" alt="2026-04-19 19-18-25" src="https://github.com/user-attachments/assets/e02ee9d2-d529-49b4-a94d-4b91e4528ee2" />
<img width="582" height="578" alt="2026-04-19 19-18-11" src="https://github.com/user-attachments/assets/74f07c28-0011-4827-b3fd-963e0021a2a4" />
<img width="437" height="1052" alt="2026-04-19 19-19-32" src="https://github.com/user-attachments/assets/9ee75fb7-4359-492e-bfe1-8387523bf534" />
<img width="708" height="712" alt="image" src="https://github.com/user-attachments/assets/179a7d98-a869-4b81-853a-3e6933fc55f7" />

</details>
