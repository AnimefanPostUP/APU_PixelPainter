"""The pen menu's dial: building its rings, knobs, sliders and corner buttons, and
dragging the knobs (size / strength / alpha / modifier).
"""

import math

from ...kit import MENU, Dial, DragBubble, CornerSegment, DropSegment, RingSegment, RingSlider
from ...kit import draw
from ...kit.theme import with_alpha
from ....model import blend_modes, color_history, color_palette, falloff
from ..widgets.blend import BlendButton, BlendFavorite, BlendFavorites
from ..widgets.color import ColorCorner, GradientSlider, PaletteSlot, Swatch, TertiaryBubble
from ..widgets.falloff_field import FalloffField
from ..widgets.grid_corner import GridCorner
from ..icons.menu import captioned, paint_alpha_lock, paint_arrow, paint_color_wheel, paint_curve, paint_gear, paint_mask_menu, paint_save, paint_swap, paint_target_picker, paint_view, paint_windows
from ..metrics import BOTTOM_LEFT_ARC, BOTTOM_LEFT_RING, ALPHA_LOCK_ARC, ALPHA_LOCK_RING, CONSTANT_ARC, CONSTANT_RING, BRUSH_MODE_RING, HISTORY_RING, PALETTE_DIVIDER, PALETTE_INNER, SLIDER_OUTER, JITTER_ARC, JITTER_WEIGHTS, TINT_JITTER, SPACING_ARC, SPACING_RING, SPACING_WEIGHTS, FALLOFF_FIELD_GAIN, CAPSULE_ROUND, COLORS_ARC, COLORS_WEIGHTS, COLOR_CORNER_INNER, COLOR_ROUND, COLOR_WHEEL_ARC, CORNER_INNER, BLEND_DROP_ANGLE, BLEND_DROP_RADIUS, DROP_FILLET, DROP_TOP, PALETTES_DROP_ANGLE, PALETTES_DROP_RADIUS, PALETTES_DROP_TOP, CUSTOM_TINT_AMOUNT, DIAL_GAP, FALLOFF_FIELD_ARC, FALLOFF_SPLIT, FAVORITES_ARC, FAVORITE_FONT, GROUP_GAP, HISTORY_ARC, HISTORY_BAND_ARC, HISTORY_DEPTH, INNER_RING, MAX_SIZE, OUTER_RING, PALETTE_ROWS, SIZE_RADIUS, SIZE_STEP_PX, SLIDERS, SLIDER_ARC, SQUARE_HALF, SWAP_DEPTH, TINT_CUSTOM, TINT_EXTRAS, TINT_FALLOFF, TINT_GRID, TINT_HISTORY, TINT_MASK, TINT_SPACING, TINT_ALPHA_LOCK, TINT_SAVE, TINT_TOOLS, TINT_VIEW, TINT_WINDOWS, TOOL_ARC, WINDOW_RING, WINDOW_RING_COVER, WINDOW_RING_START, INNER_FILL, TINT_BRUSHES, TINT_BACKUP, WINDOW_OUTER_RING, WINDOW_OUTER_START, WINDOW_OUTER_STEP, TINT_LAYERS, WINDOW_LAYERS_START, WINDOW_BRUSHLIB_START
from ..widgets.window_ring import WindowRing
from ..widgets.tool_slots import ToolSlot
from ..widgets.spacing import JitterSlider, SpacingConstantButton, SpacingModeButton, SpacingSlider, paint_jitter
from ..icons.brushes import paint_brushes_menu
from ..icons.windows import paint_tool_settings
from ..metrics import TINT_ANIMATION, TINT_TOOL_SETTINGS, WINDOW_ANIMATION_START
from ..icons.animation import paint_animation
from ..icons.windows import paint_backup
from ..icons.layers import paint_layers
from ..icons.palettes import paint_library, paint_palettes
from ..icons.settings import icon_brush


def _add_capsule(dial, segments, r0, r1, a0, a1, round=None, **kwargs):
    """``segments`` as one capsule: a band ``r0 .. r1`` along ``a0 .. a1`` (split like
    :meth:`Dial.add_band`) whose two outer ends are half circles (``round``: a smaller
    corner radius instead, for narrow end segments)."""
    segments = dial.add_band(segments, r0, r1, a0, a1, **kwargs)
    for i, segment in enumerate(segments):
        segment.round = (r1 - r0) * 0.5 if round is None else round
        segment.round_ends = (i == 0, i == len(segments) - 1)
        if len(segments) == 1:
            segment.edge_extra = (0.0, 0.0)   # its round ends set it apart; keep the room
    return segments


class BandDivider(RingSegment):
    """A thin line along the circle between two bands (the history and the palette): not
    clickable, drawn as one arc through the middle of its (very thin) band."""

    interactive = False

    def draw_self(self, dc):
        theme = dc.theme
        a0, a1 = self.angles
        r = (self.pr0 + self.pr1) * 0.5
        trim = theme.px(4.0) / max(1.0, r)          # the line stops short of the bands' ends
        if a1 - a0 > 2.0 * trim:
            draw.arc(self.cx, self.cy, r, a0 + trim, a1 - trim, with_alpha(theme.text_muted, 0.55 * dc.alpha),
                     width=max(1.0, theme.px(1.2)), segments=48)


def _add_drop(dial, drop, angle, top=DROP_TOP):
    """``drop`` hanging at ``angle`` from the circle of radius ``top`` (see :class:`DropSegment`)."""
    dial.add_band([drop], top, top + 2.0 * drop.radius, angle - 1.0, angle + 1.0)
    return drop


class DialControls:
    """Part of :class:`.bar.PenBar` (a mixin: uses its state)."""

    def _knob(self, channel, label, radius, font_size, value_font_size):
        if channel == 'size':
            value_text = lambda: str(self._value('size'))
            fraction = lambda: math.sqrt(max(0, self._value('size')) / MAX_SIZE)
        else:
            value_text = lambda: str(int(round(self._value(channel) * 100)))
            fraction = lambda: self._value(channel)
        knob = DragBubble(
            label, radius=radius, font_size=font_size, value_font_size=value_font_size,
            value_text=value_text, fraction=fraction, key=f"KNOB_{channel}",
            on_drag_begin=lambda: self._begin_drag(channel),
            on_drag=self._drag_to,
            on_drag_end=self._end_drag,
        )
        self.knobs[channel] = knob
        return knob

    def _slider(self, channel, label, color):
        slider = RingSlider(
            label, key=f"SLIDER_{channel}", font_size=11.0, fill_color=color,
            value=lambda: self._value(channel),
            enabled=lambda: self.actions.uses_value(channel),   # grayed out: the tool ignores it
            on_drag_begin=lambda: self._begin_drag(channel),
            on_value=lambda v: self.actions.set_value(channel, v),
            on_drag_end=self._end_drag,
        )
        self.knobs[channel] = slider   # the drag readout sits beside it
        return slider

    def _build_dial(self):
        """Size knob in the center, everything else in pie segments around it (see the module docs)."""
        a = self.actions
        dial = Dial(self._knob('size', "Size", SIZE_RADIUS, 11.0, 20.0), gap=DIAL_GAP, group_gap=GROUP_GAP)

        # S / A / M: shortened at the outer end (SLIDER_OUTER), so the color history, a divider
        # and the palette fit between them and the square.
        dial.add_arc([self._slider(*spec) for spec in SLIDERS], INNER_RING[0], SLIDER_OUTER, *SLIDER_ARC)

        # Tool slots: the first half in the outer ring, listed from the bottom up. Each holds
        # an item (a tool, a special brush, a custom brush, a Filling tool) or nothing; drag
        # items in from the slots, the Special and the Brushes windows (widgets/tool_slots.py).
        count = a.tool_slot_count()
        half = (count + 1) // 2
        tools = [
            ToolSlot(self, i, key=f"TOOL_SLOT_{i}", font_size=8.0, fill=INNER_FILL if i >= half else None,
                     suspended=a.tool_suspended)   # dotted while a secondary tool holds the mouse
            for i in range(count)
        ]
        dial.add_arc(reversed(tools[:half]), *OUTER_RING, *TOOL_ARC, tint=TINT_TOOLS)
        dial.add_arc(reversed(tools[half:]), *INNER_RING, *TOOL_ARC, tint=TINT_TOOLS)

        dial.add_arc([
            RingSegment("Undo", key='UNDO', fill=INNER_FILL, painter=paint_arrow('LEFT', "Undo"), on_click=a.undo),
            RingSegment("Redo", key='REDO', fill=INNER_FILL, painter=paint_arrow('RIGHT', "Redo"), on_click=a.redo),
        ], *INNER_RING, *HISTORY_ARC, tint=TINT_HISTORY)
        # Outside Undo / Redo: the favorite blend modes in rows (the Blend drop hangs below them).
        favorites = {
            b: BlendFavorite(blend_modes.short_label(b), key=f"FAVORITE_{b}", font_size=FAVORITE_FONT,
                              selected=lambda b=b: a.active_blend() == b,   # plain gray buttons
                              on_click=lambda b=b: a.set_blend(b))
            for b in blend_modes.ids()
        }
        self.favorites_ring = BlendFavorites(dial, favorites, *OUTER_RING, FAVORITES_ARC,
                                              a.blend_favorites)

        # Bottom right, the falloff: the Shape field in the outer ring (reaching in through
        # the inner ring's outer half: no gap to Custom / Curve), in its inner half Custom | Curve.
        from ...icons.falloff_icons import SHAPE_PREVIEWS, shape_preview_key
        self.falloff_field = FalloffField(
            "Falloff", key='FALLOFF_FIELD', icons=self.icons, value=a.falloff_shape,
            on_value=a.set_falloff_shape, active=lambda: a.active_falloff() == 'SHAPE',
            previews=[(hs, shape_preview_key(*hs)) for hs in SHAPE_PREVIEWS],
            marker_icon=falloff.get('SHAPE').icon_key,
            on_drag_state=a.set_cursor_hidden, warp=a.warp_cursor, gain=FALLOFF_FIELD_GAIN)
        dial.add_arc([self.falloff_field], FALLOFF_SPLIT, OUTER_RING[1], *FALLOFF_FIELD_ARC, tint=TINT_FALLOFF)
        custom_preset = falloff.get('CUSTOM')
        custom = RingSegment(custom_preset.label, key='FALLOFF_CUSTOM', icon=custom_preset.icon_key,
                             icons=self.icons, font_size=8.0, fill=INNER_FILL,
                             tint=TINT_CUSTOM, tint_amount=CUSTOM_TINT_AMOUNT,
                             selected=lambda: a.active_falloff() == 'CUSTOM',
                             on_click=lambda: a.set_falloff('CUSTOM'))
        curve = RingSegment("Curve", key='CURVE', painter=paint_curve, fill=INNER_FILL,
                            tint=TINT_CUSTOM, tint_amount=CUSTOM_TINT_AMOUNT,
                            selected=lambda: a.panel_open('curve_falloff'),
                            on_click=self._open_curve)
        dial.add_arc([custom, curve], INNER_RING[0], FALLOFF_SPLIT, *FALLOFF_FIELD_ARC)
        self._add_corners(dial)
        return dial

    def _add_corners(self, dial):
        """Top left the color section: the gradient slider (tertiary color), secondary's
        Picker / secondary / Swap + tertiary bubble / primary / primary's Picker; top right
        the color history band and past it the spacing and Alphalock capsules; bottom right
        the palette with its Palettes drop hanging from it; bottom the Blend drop below the
        favorites; bottom left the Windows / Save / Grid capsule."""
        a = self.actions

        # Top right, outside S / A / M: the color history, newest at the top end.
        swatches = [Swatch(self, lambda i=i: self._history(i), a.use_history_color, key=f"HISTORY_{i}")
                    for i in range(color_history.HISTORY_SIZE)]
        dial.add_band(reversed(swatches), *HISTORY_RING, *HISTORY_BAND_ARC)
        # A thin line between the history and the palette (outside it).
        divider_r = HISTORY_RING[1] + PALETTE_DIVIDER * 0.5
        dial.add_band([BandDivider(key='PALETTE_DIVIDER')], divider_r - 0.5, divider_r + 0.5, *HISTORY_BAND_ARC)
        # Bottom right, past the spacing: the spacing's Constant toggle (no build-up, both
        # modes; gray like Alphalock) and above it Alphalock -- one round button each,
        # the same shape, not connected.
        spacing_constant = SpacingConstantButton(a, key='SPACING_CONSTANT', enabled=a.spacing_uses_value,
                                                 on_changed=lambda: self.flash_spacing('constant'))
        self.spacing_constant_button = spacing_constant
        _add_capsule(dial, [spacing_constant], *CONSTANT_RING, *CONSTANT_ARC, tint=TINT_ALPHA_LOCK)
        _add_capsule(dial, [RingSegment("Alphalock", key='ALPHA_LOCK', painter=paint_alpha_lock,
                                        selected=a.alpha_lock, on_click=a.toggle_alpha_lock)],
                     *ALPHA_LOCK_RING, *ALPHA_LOCK_ARC, tint=TINT_ALPHA_LOCK)

        # Bottom right, above the jitter: the spacing as one capsule -- on the left the mode
        # button (Distance / Time as an icon; a tap switches, a readout names the new mode), on
        # the right the value ("4 px" / "100 ms").
        self.spacing_slider = SpacingSlider(a, key='SPACING_VALUE', fill_color=(*TINT_SPACING, 1.0),
                                            enabled=a.spacing_uses_value, reverse=True)
        spacing_mode = SpacingModeButton(a, key='SPACING', on_changed=lambda: self.flash_spacing('mode'))
        self.spacing_mode_button = spacing_mode
        _add_capsule(dial, [spacing_mode, self.spacing_slider], *SPACING_RING, *SPACING_ARC,
                     round=CAPSULE_ROUND, weights=SPACING_WEIGHTS, tint=TINT_SPACING)
        for seg in (spacing_mode, self.spacing_slider):
            seg.half = BRUSH_MODE_RING[1]   # the dial's measure: no larger than before
        # Bottom right, below the spacing: the jitter -- on the left the button opening the
        # Modifiers window (Jitter, its distribution, color jitter ...), the radius on the right.
        self.jitter_slider = JitterSlider(a, key='JITTER_VALUE', fill_color=(*TINT_JITTER, 1.0),
                                          enabled=a.spacing_uses_value, reverse=True)
        jitter_curve = RingSegment("Jitter", key='JITTER_CURVE', painter=paint_jitter,
                                   selected=lambda: a.panel_open('modifiers'),
                                   on_click=lambda: self.toggle_window('modifiers'))   # the Jitter lives there
        _add_capsule(dial, [jitter_curve, self.jitter_slider], *SPACING_RING, *JITTER_ARC, round=CAPSULE_ROUND,
                     weights=JITTER_WEIGHTS, tint=TINT_JITTER)
        for seg in (jitter_curve, self.jitter_slider):
            seg.half = BRUSH_MODE_RING[1]   # the dial's measure: no larger than before
        # Top left along the circle: the gradient primary (left) -> secondary (top).
        self.gradient_slider = GradientSlider("Tertiary", key='GRADIENT', colors=a.colors, value=a.tertiary_t,
                                               active=a.tertiary_active, on_value=a.set_tertiary_t)
        dial.add_band([self.gradient_slider], CORNER_INNER, CORNER_INNER + HISTORY_DEPTH, *COLORS_ARC)
        primary = ColorCorner(self, 'PRIMARY', lambda: a.colors()[0], lambda: a.color_role('PRIMARY'),
                               key='PRIMARY', round=COLOR_ROUND, on_click=lambda: a.select_color('PRIMARY'))
        secondary = ColorCorner(self, 'SECONDARY', lambda: a.colors()[1], lambda: a.color_role('SECONDARY'),
                                 key='SECONDARY', round=COLOR_ROUND, on_click=lambda: a.select_color('SECONDARY'))

        def picker(which, rgb, active):
            kind = f'EYEDROPPER_{which}'
            return CornerSegment(f"Pick {which.title()}", key=f'PICKER_{which}',
                                 painter=paint_target_picker(rgb, active), round=COLOR_ROUND,
                                 selected=lambda: a.armed() == kind, on_click=lambda: a.toggle_arm(kind))
        pick_primary = picker('PRIMARY', lambda: a.colors()[0], lambda: a.color_target() == 'PRIMARY')
        pick_secondary = picker('SECONDARY', lambda: a.colors()[1], lambda: a.color_target() == 'SECONDARY')
        self.arm_buttons = {'EYEDROPPER_PRIMARY': pick_primary, 'EYEDROPPER_SECONDARY': pick_secondary}
        mix = TertiaryBubble(self, a.tertiary_color, a.tertiary_active, key='TERTIARY', on_click=a.toggle_tertiary)
        dial.add_corner([pick_secondary, secondary, mix, primary, pick_primary], COLOR_CORNER_INNER, SQUARE_HALF,
                        *COLORS_ARC, weights=COLORS_WEIGHTS, chamfer=0.0)
        # Swap by the circle in the middle; the tertiary bubble behind it, toward the corner.
        swap_outer = COLOR_CORNER_INNER + SWAP_DEPTH
        swap = RingSegment("Swap", key='SWAP', painter=paint_swap, round=COLOR_ROUND, on_click=a.swap_colors)
        dial.add_band([swap], COLOR_CORNER_INNER, swap_outer, mix.a0, mix.a1)
        swap.edge_extra = (0.0, 0.0)      # side edges in line with the Mix slot's
        mix.r0 = swap_outer + DIAL_GAP

        # Hanging from the palette band's outer edge, on the diagonal: Palettes, a drop.
        palettes = DropSegment("Palettes", key='PALETTES', painter=paint_palettes, selected=a.palette_view,
                               on_click=lambda: a.set_palette_view(not a.palette_view()),
                               radius=PALETTES_DROP_RADIUS, fillet=DROP_FILLET)
        _add_drop(dial, palettes, PALETTES_DROP_ANGLE, PALETTES_DROP_TOP)

        # Top right, outside the history and the divider: the palette band -- the active
        # palette's colors, or (palette view) the project's palettes. Slot 0 at the left (the
        # top end: the bands are listed counter-clockwise, so each row is reversed).
        palette = [PaletteSlot(self, i, key=f"PALETTE_{i}") for i in range(color_palette.PALETTE_SIZE)]
        per_row = (len(palette) + PALETTE_ROWS - 1) // PALETTE_ROWS
        for row in range(PALETTE_ROWS):
            r0 = PALETTE_INNER + row * (HISTORY_DEPTH + DIAL_GAP)
            dial.add_band(reversed(palette[row * per_row:(row + 1) * per_row]), r0, r0 + HISTORY_DEPTH,
                          *COLOR_WHEEL_ARC)

        # Below the favorite blend modes, centered: Blend, a drop hanging from the circle
        # (opens the flyout on the press; shows the mode).
        blend = BlendButton("Blend", key='BLEND', mode=lambda: blend_modes.short_label(a.active_blend()),
                             on_click=lambda: self.toggle_flyout(self.blend_flyout, blend),
                             selected=lambda: self.flyout is self.blend_flyout, options=MENU,
                             radius=BLEND_DROP_RADIUS, fillet=DROP_FILLET)
        blend.activate_on_press = True
        _add_drop(dial, blend, BLEND_DROP_ANGLE)
        # Bottom left, a capsule along the circle: Windows (opens the popup ring on
        # the press -- keep the pen down, drag onto an entry, lift), Save, Grid (tap: on /
        # off, drag: opacity).
        save = RingSegment("Save", key='SAVE_IMAGE', painter=paint_save(a.image_unsaved, caption=False),
                           tint=TINT_SAVE, on_click=a.save_image)
        grid = GridCorner("Grid", key='GRID', shown=a.grid_shown, value=a.grid_opacity,
                           on_value=a.set_grid_opacity, on_click=a.toggle_grid, tint=TINT_GRID)
        windows = RingSegment("Windows", key='WINDOWS', painter=paint_windows, tint=TINT_WINDOWS,
                              selected=lambda: self.flyout is self.window_ring,
                              on_click=lambda: self.toggle_flyout(self.window_ring, windows), options=MENU)
        windows.activate_on_press = True
        _add_capsule(dial, [windows, save, grid], *BOTTOM_LEFT_RING, *BOTTOM_LEFT_ARC)
        self.windows_button = windows
        self.save_button = save          # the save report pops up beside it (Readouts)

        # The Windows popup ring (added last: over everything else of the dial).
        self.window_ring = dial.add(WindowRing(*WINDOW_RING, cover=WINDOW_RING_COVER, key='WINDOW_RING'))
        self.window_ring.add_entries(dial, [
            RingSegment("Settings", key='RING_SETTINGS', painter=captioned(paint_gear, "Settings"),
                        tint=TINT_WINDOWS, selected=lambda: a.panel_open('settings'),
                        on_click=self._flyout_action(lambda: self.toggle_window('settings'))),
            RingSegment("Mask", key='RING_MASK', painter=paint_mask_menu(a.mask_enabled), tint=TINT_MASK,
                        selected=lambda: a.panel_open('mask'),
                        on_click=self._flyout_action(lambda: self.toggle_window('mask'))),
            RingSegment("View", key='RING_VIEW', painter=paint_view, tint=TINT_VIEW,
                        selected=lambda: a.panel_open('view'),
                        on_click=self._flyout_action(lambda: self.toggle_window('view'))),
            RingSegment("Color", key='RING_COLOR', painter=captioned(paint_color_wheel(a.pen_rgb), "Color"),
                        tint=TINT_WINDOWS, selected=a.color_panel_open,
                        on_click=self._flyout_action(a.toggle_color_panel)),
            RingSegment("Palettes", key='RING_PALETTES', painter=captioned(paint_library, "Palettes"),
                        tint=TINT_WINDOWS, selected=lambda: a.panel_open('library'),
                        on_click=self._flyout_action(lambda: self.toggle_window('library'))),
            RingSegment("Special", key='RING_BRUSHES', painter=paint_brushes_menu(a.colors), tint=TINT_BRUSHES,
                        selected=lambda: a.panel_open('brushes'),
                        on_click=self._flyout_action(lambda: self.toggle_window('brushes'))),
        ], WINDOW_RING_START)
        # Its outer ring: Tool Settings outside Special, Backup outside Settings.
        self.window_ring.add_outer_entries(dial, [
            RingSegment("Tool Settings", key='RING_TOOLSETTINGS', painter=captioned(paint_tool_settings, "Tool"),
                        tint=TINT_TOOL_SETTINGS, selected=lambda: a.panel_open('toolsettings'),
                        on_click=self._flyout_action(lambda: self.toggle_window('toolsettings'))),
            RingSegment("Backup", key='RING_BACKUP', painter=captioned(paint_backup, "Backup"), tint=TINT_BACKUP,
                        selected=lambda: a.panel_open('backup'),
                        on_click=self._flyout_action(lambda: self.toggle_window('backup'))),
        ], *WINDOW_OUTER_RING, WINDOW_OUTER_START, WINDOW_OUTER_STEP)
        # ... and Layers outside Palettes.
        self.window_ring.add_outer_entries(dial, [
            RingSegment("Layers", key='RING_LAYERS', painter=captioned(paint_layers, "Layers"), tint=TINT_LAYERS,
                        selected=lambda: a.panel_open('layers'),
                        on_click=self._flyout_action(lambda: self.toggle_window('layers'))),
        ], *WINDOW_OUTER_RING, WINDOW_LAYERS_START, WINDOW_OUTER_STEP)
        # ... Animation outside Mask ...
        self.window_ring.add_outer_entries(dial, [
            RingSegment("Animation", key='RING_ANIMATION', painter=captioned(paint_animation, "Animation"),
                        tint=TINT_ANIMATION, selected=lambda: a.panel_open('animation'),
                        on_click=self._flyout_action(lambda: self.toggle_window('animation'))),
        ], *WINDOW_OUTER_RING, WINDOW_ANIMATION_START, WINDOW_OUTER_STEP)
        # ... and Brushes (the custom brushes) outside Color.
        self.window_ring.add_outer_entries(dial, [
            RingSegment("Brushes", key='RING_BRUSHLIB', painter=captioned(icon_brush, "Brushes"), tint=TINT_TOOLS,
                        selected=lambda: a.panel_open('brushlib'),
                        on_click=self._flyout_action(lambda: self.toggle_window('brushlib'))),
        ], *WINDOW_OUTER_RING, WINDOW_BRUSHLIB_START, WINDOW_OUTER_STEP)

    def _history(self, index):
        colors = self.actions.color_history()
        return colors[index] if index < len(colors) else None

    def dragging(self):
        """Something is being dragged (an element moved / resized, a value or a color)."""
        return any(ov.dragging is not None for _w, ov in self.windows.values())

    def end_drag(self):
        """The host lost the pointer: keep the dragged value (a carried color is dropped nowhere)."""
        self.drag_preview = None
        for _window, overlay in self.windows.values():
            if overlay.dragging is not None:
                overlay.end_drag()

    # ---- knob / slider drags -----------------------------------------------------------

    def _begin_drag(self, channel):
        self._drag = (channel, self._value(channel))

    def _drag_to(self, dx, dy):
        if self._drag is None:
            return
        channel, start = self._drag
        value = start + int(round(dy / self.overlay.theme.px(SIZE_STEP_PX)))
        self.actions.set_value(channel, value)

    def _end_drag(self, cancelled):
        if cancelled and self._drag is not None:
            self.actions.set_value(*self._drag)  # restore the value from before the drag
        self._drag = None
