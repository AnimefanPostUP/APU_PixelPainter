"""Texture layers (Blender side): service (stacks on images, the paint target, merging into
the composite, undo / save / load handlers, ID repair), storage (the stack in the property
group ``Image.pixel_painter_stack``) and properties (that group's RNA classes). Data:
``model/layer_stack.py``; pixel math: ``paint/layer_composite.py``; the window:
``ui/pen/windows/layers.py``."""
