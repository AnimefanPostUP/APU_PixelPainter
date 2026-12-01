"""The Layers window's actions (texture layers, ``layers/service.py``): the stack of the
shown texture (its owner while a layer image itself is shown)."""

from ....layers import service as layers
from ....utils import blender_utils


class LayerActions:
    """Part of :class:`.bar.PenBarTool` (a mixin: uses its state)."""

    def layer_target(self):
        img = blender_utils.get_display_image(self._c().context)
        return layers.target_for(img) if img is not None else None

    def layer_texture_name(self):
        img = self.layer_target()
        return img.name if img is not None else "(no texture)"

    def layer_needs_copy(self):
        """The shown texture is protected (linked) and has no layers: Enable makes a local
        copy (``layers.make_local_copy``)."""
        try:
            target = self.layer_target()
            return layers.peek(target) is None and layers.is_protected(target)
        except Exception:
            return False

    def layer_stack(self):
        try:
            return layers.peek(self.layer_target())
        except Exception:
            return None

    def layer_count(self):
        stack = self.layer_stack()
        return len(stack) if stack is not None else 0

    def layer_active(self):
        stack = self.layer_stack()
        return stack.active if stack is not None else -1

    def layer(self, index):
        """The :class:`~model.layer_stack.Layer` at ``index`` (0 = bottom), or None."""
        stack = self.layer_stack()
        if stack is None or index is None or not 0 <= index < len(stack):
            return None
        return stack.layers[index]

    def layer_image(self, index, mask=False):
        """The layer's image (an animated layer: the frame shown) or its mask."""
        layer = self.layer(index)
        if layer is None:
            return None
        return layers.find_image(layer.mask if mask else self.layer_stack().shown_uid(layer))

    # ---- animated layers / the Animation window --------------------------------------------

    def anim_info(self):
        """``(frame shown, frame count, fps)`` of the shown texture's animation, or None."""
        try:
            return layers.frame_info(self.layer_target())
        except Exception:
            return None

    def anim_set_frame(self, frame):
        try:
            layers.set_frame(self.layer_target(), int(round(frame)), store=not self.anim_playing())
        except Exception as exc:
            layers.set_error(f"Frame change failed: {exc}")
        self._c().redraw()

    def anim_step(self, step):
        info = self.anim_info()
        if info is not None:
            self.anim_set_frame(info[0] + step)

    def anim_playing(self):
        try:
            from ....layers import animation
            return animation.playing(self.layer_target())
        except Exception:
            return False

    def anim_toggle_play(self):
        from ....layers import animation
        target = self.layer_target()
        if not animation.toggle(target) and not animation.playing(target) and self.anim_info() is None:
            layers.set_warning("No animated layer: Layers > the Layer button > 2x2 / 3x3 / 4x4 ...")
        self._c().redraw()

    def anim_set_fps(self, fps):
        try:
            layers.set_fps(self.layer_target(), fps)
        except Exception:
            pass
        self._c().redraw()

    def anim_tiles(self):
        """N of the stack's longest N x N animation (0 without one): the frame grid's columns."""
        stack = self.layer_stack()
        if stack is None:
            return 0
        return max((layer.tiles for layer in stack.layers if layer.animated), default=0)

    def layer_show_image_enabled(self):
        """The setting *Show Layer Image* (``pixel_painter_layers_show_image``)."""
        wm = getattr(self._c().context, 'window_manager', None)
        return bool(getattr(wm, 'pixel_painter_layers_show_image', False))

    def toggle_layer_show_image(self):
        wm = getattr(self._c().context, 'window_manager', None)
        if wm is not None:
            wm.pixel_painter_layers_show_image = not self.layer_show_image_enabled()
        self._c().redraw()

    def layer_tap_picture(self, index):
        """A row's picture was tapped: paint on the layer -- and with *Show Layer Image*
        on, show its image in the Image Editor (again: the texture)."""
        self.layer_run('FOCUS' if self.layer_show_image_enabled() else 'SELECT', index)

    def layer_status(self):
        return layers.STATUS['text']

    def _layers_changed(self):
        self._c().redraw()
        if self.bar is not None:
            self.bar._relayout()

    def layer_run(self, action, index=None):
        try:
            layers.run(self.layer_target(), action, index)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"Layer action failed: {exc}")
        self._layers_changed()

    def layer_image_choices(self):
        """Images that can be added as a layer (``layers.image_choices``)."""
        try:
            return layers.image_choices(self.layer_target())
        except Exception:
            return []

    def layer_add_image(self, img):
        try:
            layers.add_layer_from_image(self.layer_target(), img)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"Could not add the image: {exc}")
        self._layers_changed()

    def layer_move(self, src, dst):
        layers.move_layer(self.layer_target(), src, dst)
        self._layers_changed()

    def set_layer_opacity(self, value):
        """While the opacity slider is dragged: no undo step yet (:meth:`end_layer_opacity`)."""
        target, stack = self.layer_target(), self.layer_stack()
        if stack is not None:
            layers.set_property(target, stack.active, 'opacity', round(max(0.0, min(1.0, float(value))), 3),
                                "Layer Opacity", push=False)

    def end_layer_opacity(self):
        """The pen lifted off the opacity slider: one undo step for the whole drag."""
        layers.flush_pending_undo()

    def set_layer_blend(self, blend):
        target, stack = self.layer_target(), self.layer_stack()
        if stack is not None:
            layers.set_property(target, stack.active, 'blend', blend, "Layer Blend Mode")
        self._layers_changed()

    def preview_layer_blend(self, blend, index):
        """Show layer ``index`` merged with ``blend`` (hover preview, no undo step)."""
        try:
            layers.preview_property(self.layer_target(), index, 'blend', blend)
        except Exception as exc:
            layers.set_error(f"Blend preview failed: {exc}")
        self._c().redraw()

    def layer_drop(self, src, gap, into=None):
        """Drag & drop of a row: into ``gap`` (0 = below the lowest layer) or ``into`` a group."""
        layers.drop_layer(self.layer_target(), src, gap, into)
        self._layers_changed()

    def layer_drop_many(self, indices, gap, into=None):
        """Drag & drop of the selected rows together (their order kept)."""
        try:
            layers.drop_layers(self.layer_target(), list(indices), gap, into)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"Moving the layers failed: {exc}")
        self._layers_changed()

    def layer_group_many(self, indices):
        """Put the selected layers into one new group."""
        try:
            layers.group_layers(self.layer_target(), list(indices))
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"Grouping the layers failed: {exc}")
        self._layers_changed()

    # ---- FX layers ---------------------------------------------------------------------

    def layer_fx_value(self, key):
        """A setting of the active FX layer (None: no FX layer / no such setting)."""
        stack = self.layer_stack()
        layer = stack.active_layer if stack is not None else None
        if layer is None or not layer.is_fx:
            return None
        return layer.fx_params().get(key)

    def set_layer_fx_value(self, key, value, push=True):
        """Change a setting of the active FX layer (``push=False``: a dragged slider, its undo
        step comes with :meth:`end_layer_fx_value`)."""
        target, stack = self.layer_target(), self.layer_stack()
        if stack is None:
            return
        try:
            layers.set_fx_param(target, stack.active, key, value, push=push)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"FX change failed: {exc}")
        self._c().redraw()

    def end_layer_fx_value(self):
        layers.flush_pending_undo()

    def layer_add_fx(self, fx_id, gap=None, into=None):
        """A new FX layer ``fx_id``: dropped into ``gap`` (0 = below the lowest layer) or onto
        the layer ``into`` (a group: its top; a pixel layer: on it) -- None: above the active one."""
        try:
            layers.add_fx(self.layer_target(), fx_id, gap=gap, into=into)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            layers.set_error(f"Could not add the FX layer: {exc}")
        self._layers_changed()

    # ---- the Curves FX: its curve in the curve window ``curve_fx`` ----------------------------

    def _fx_curve_layer(self):
        stack = self.layer_stack()
        layer = stack.active_layer if stack is not None else None
        return layer if layer is not None and layer.is_fx and layer.fx == 'CURVES' else None

    def layer_fx_curve_title(self):
        layer = self._fx_curve_layer()
        return f"Curves: {layer.name}" if layer is not None else "Curves (no Curves FX active)"

    def layer_fx_curve_points(self):
        layer = self._fx_curve_layer()
        points = layer.fx_params().get('curve') if layer is not None else None
        return [tuple(p) for p in points] if points else [(0.0, 0.0), (1.0, 1.0)]

    def set_layer_fx_curve_points(self, points):
        if self._fx_curve_layer() is None:
            layers.set_warning("Select a Gradation Curves FX layer to edit its curve")
            return
        self.set_layer_fx_value('curve', [tuple(p[:2]) for p in points])

    def layer_fx_reset(self):
        self.layer_run('RESET_FX')

    def layer_fx_brush_color(self, key):
        """The FX color setting ``key`` takes the brush (primary) color."""
        ctx = self._c()
        try:
            rgb = tuple(ctx.settings.get_brush_rgb(ctx.context))[:3]
        except Exception:
            return
        self.set_layer_fx_value(key, rgb)

    def layer_fx_use_palette(self, key='palette'):
        """The FX palette setting ``key`` takes the active palette's colors."""
        try:
            palette = self.active_palette()
        except Exception:
            palette = None
        colors = [c for c in (palette or {}).get('colors', ()) if c is not None]
        if not colors:
            layers.set_warning("The active palette is empty")
            return
        self.set_layer_fx_value(key, colors)
        layers.set_status(f"Quantize uses {len(colors)} colors of '{palette.get('name', 'Palette')}'")

    def layer_rename(self, text, index=None):
        """Rename the layer ``index`` (default: the active one)."""
        target, stack = self.layer_target(), self.layer_stack()
        if stack is not None:
            layers.rename_layer(target, stack.active if index is None else index, text)
        self._layers_changed()
