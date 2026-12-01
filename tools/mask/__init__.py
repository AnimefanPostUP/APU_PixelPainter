"""Paint mask: limit painting to chosen UV islands, mesh parts, sharp areas or faces --
and layer *model masks*, edited with the same tools.

Settings (WindowManager, ``pixel_painter_mask_*``): *enabled*, *source*
(``UV_ISLAND`` / ``MESH_PART`` / ``SHARP`` -- areas between edges sharper than the
shared ``pixel_painter_sharp_angle`` -- / ``FACE``), *invert*, *grow* (pixels added around
each island), *show* (red stripes over the blocked area) and *brush_size* (the Add /
Remove circle). The masked faces are stored per project in the scene property
``pixel_painter_mask_selection`` (JSON ``{object name: [face index, ...]}``) -- exactly
those faces; the source only decides what Pick / Add / Remove take per click (a whole
island, part, area, or one face). Older files stored one face per element
(``pixel_painter_mask_exact`` off): they are widened once (:func:`.data.selection`).

Modules: :mod:`.data` (meshes as arrays, the chosen faces, :func:`~.data.allowed`),
:mod:`.geometry` (pure numpy grouping / rasterizing / hit tests), :mod:`.guard`
(enforcement during strokes), :mod:`.overlay` (drawing), :mod:`.target` (paint mask or
a layer's model mask), :mod:`.tool` (``MaskTool``: Pick, Add / Remove), :mod:`.brush`
(the screen circle's faces), :mod:`.editmode` (choosing in Blender's Edit Mode).

* Meshes come from the active mesh object and the other selected mesh objects (base
  mesh, the paint UV map), kept as arrays (:class:`.data.ObjMesh`) and rasterized for
  the painted image's size in one call. They are rebuilt when the mesh, its UVs, the
  image size or a setting changes -- checked from modal events only (never while drawing).
* Painting: chosen elements are paintable, everything else is protected
  (*invert* swaps that). :func:`allowed` gives the paintable pixels;
  ``StrokeTool.paint`` puts protected pixels back after every draw step
  (:mod:`tools.mask_guard`), so every tool is masked the same way.
* Choosing (state ``mask_picking`` + ``mask_tool``; the Mask window): *Pick* -- a press on
  the canvas toggles the element under the cursor, dragging sets every element it passes
  to the same state; *Add* / *Remove* -- a screen circle sets the faces under it (only the
  ones you see); *Edit Mode* -- Blender's own selection tools, then Finish. Esc / right
  click end Pick / Add / Remove. Meanwhile an orange frame runs around the editor
  (``ui/viewport_frame.py``).
* Model masks: while Edit Mask is on for a layer with a model mask, every tool edits that
  layer's faces instead (:func:`.target.current`); its mask image is drawn from them.
"""
