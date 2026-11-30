"""Stroke tools: press-drag-release painting plus the standard modifier subtools."""

import dataclasses
import math
import time

from ..core import history
from ..layers import service as layers
from ..core.view3d import footprint, islands as v3d_islands, patch, stroke_path
from ..core.framework import Shortcut
from ..utils import blender_utils, math_utils, pixel_io
from ..utils.settings_service import set_if_changed
from ..model import color_history, jitter as jitter_model, spacing as spacing_model, tertiary_color
from ..model import modifiers as modifier_model
from .mask import data as mask_data
from .mask import guard as mask_guard
from .pen import pressure as pen_pressure
from .base import DrawEnvironment, ToolBase
from .subtools.color_pick import ColorPickTool
from .subtools.eyedropper import EyedropperTool
from .subtools.strength import StrengthTool
from .subtools.tool_switch import ShiftToolSwitch, TemporaryToolSwitch


REGION_MARGIN = 2        # px added around a step's stamps for its written region
_ANYWHERE = object()     # _stroke_region: some step could write anywhere


def _edge_colors(edge, center, radius):
    """Edge Color: ``(x, y) -> (rgb, d, alpha)`` of a stamp at ``center`` -- its gradient at
    the distance ``d`` from the center (0) to the edge (1) -- or None."""
    if edge is None:
        return None
    cx, cy = center
    reach = max(1.0, radius + 0.5)

    def color(x, y):
        d = min(1.0, math.hypot(x - cx, y - cy) / reach)
        rgb, alpha = edge(d)
        return rgb, d, alpha
    return color


def _memoize_steps(env):
    """Compute ``env.interpolation_steps`` once per draw step (the tool and the
    written region both need them); returns the memoized function."""
    compute = env.interpolation_steps
    cache = []

    def steps():
        if not cache:
            cache.append(list(compute()))
        return list(cache[0])

    env.interpolation_steps = steps
    return steps


def _refresh_viewport_texture(img):
    """3D Viewport: make it re-render with the changed texture. A plain redraw only shows
    its last render (Workbench / EEVEE keep their accumulated samples until something in
    the depsgraph changes) -- while the cursor moves, other updates do that anyway, a timed
    stamp with the pen standing still has none: tag the image."""
    if img is None:
        return
    try:
        img.update_tag()
    except Exception:
        pass


class StrokeTool(ToolBase):
    """A tool that paints while LMB (primary color) or RMB (secondary) is held.

    Subclasses implement :meth:`ToolBase.on_draw`; override
    :meth:`on_press` / :meth:`on_release` / :meth:`on_cancel` for tools
    that need special stroke handling (see ``LineBrushTool``).
    """

    state_defaults = {
        'last_shape':         'SQUARE',  # tip shape used by LINE
        'last_paint_cx':      None,
        'last_paint_cy':      None,
        'last_paint_mouse':   None,  # region mouse at the last paint (3D: screen-space interpolation)
        'stroke_painted':     None,  # set of (px,py) painted this stroke (SQUARE, Constant spacing)
        'stroke_weight_map':  None,  # dict (px,py)->max_weight for CIRCLE/SPRAY, Constant spacing
        'stroke_back_buffer': None,  # pre-stroke snapshot (tools whose uses_stroke_snapshot() is True)
        'native_stroke_grid':   None,  # C# path: w*h max-weight grid of the stroke (paint/native_paths.py)
        'use_secondary':      False,  # True while painting with the secondary color (RMB)
        'outline_immediate':  False,  # outline follows the cursor without tweening
        'spacing_carry':      0.0,    # px walked since the last stamp (Distance > 1)
        'spacing_last_time':  None,   # Time spacing: perf_counter() of the last stamp
        color_history.HISTORY_KEY: (),  # recently painted colors, newest first
    }
    persistent_state = ('last_shape', color_history.HISTORY_KEY)

    def __init__(self):
        super().__init__()
        self._buttons = set()

    @property
    def is_stroking(self):
        return bool(self._buttons)

    # ---- registration ------------------------------------------------------------

    def on_register(self):
        self.register_modifier_subtools()
        self.register_stroke_bindings()

    def register_modifier_subtools(self):
        """Subtools available while this tool is active. Order = priority."""
        self.add_subtool(EyedropperTool())                          # hold Ctrl
        if self.tool_id != 'LINE':
            self.add_subtool(TemporaryToolSwitch('LINE', 'ALT'))    # hold Alt
        self.add_subtool(ShiftToolSwitch(lmb_tool='SMOOTH', rmb_tool='ERASER'))  # hold Shift
        self.add_subtool(ColorPickTool())                           # E
        self.add_subtool(StrengthTool())                            # Shift+E

    def register_stroke_bindings(self):
        self.bind(Shortcut('LEFTMOUSE'), lambda ctx, ev: self.begin_stroke(ctx, ev, 'LMB'))
        self.bind(Shortcut('RIGHTMOUSE'), lambda ctx, ev: self.begin_stroke(ctx, ev, 'RMB'))
        self.bind(Shortcut('MOUSEMOVE', None), self.continue_stroke)
        self.bind(Shortcut('LEFTMOUSE', 'RELEASE'), lambda ctx, ev: self.end_stroke(ctx, 'LMB'))
        self.bind(Shortcut('RIGHTMOUSE', 'RELEASE'), lambda ctx, ev: self.end_stroke(ctx, 'RMB'))

    # ---- lifecycle ---------------------------------------------------------------

    def on_activate(self, ctx, event):
        if self.parent is None and self.host is None and self.usable_as_line_tip:
            ctx.state['last_shape'] = self.tool_id  # selected (not stand-in): Line tip shape

    def on_deactivate(self, ctx):
        self.on_interrupt(ctx)

    def on_interrupt(self, ctx):
        """Cancel the running stroke; whatever was painted stays undoable."""
        if self.is_stroking:
            self.on_cancel(ctx)
        self._buttons.clear()
        self._reset_stroke_state(ctx)
        history.commit_all()     # before end_stroke: reads the working buffer, not the image
        pixel_io.end_stroke()

    # ---- stroke ------------------------------------------------------------------

    def begin_stroke(self, ctx, event, button):
        self._buttons.add(button)
        state = ctx.state
        state['spacing_carry'] = 0.0
        state['spacing_last_time'] = None
        state['modifier_distance'] = 0.0      # stroke distance of the last stamp (model/modifiers.py)
        state['modifier_last'] = None         # ... and where it was
        state['mod_speed'] = None             # the running stroke speed (px / s; By Speed)
        state['mod_speed_time'] = None
        state['mod_painted'] = False          # the stroke painted a stamp (Step / Palette move on after it)
        state['mod_random_draw'] = modifier_model.random_offsets()   # Random: this stroke's draw
        state['mod_edge_best'] = {}           # Edge Color: per pixel the nearest stamp center so far
        state.pop('spacing_due', None)
        state['use_secondary'] = button == 'RMB'
        state['last_paint_cx'] = None
        state['last_paint_cy'] = None
        state['last_paint_mouse'] = None
        state['outline_immediate'] = True
        img = ctx.image
        if img is not None:
            if not pixel_io.in_stroke(img):
                pixel_io.begin_stroke(img)   # working buffer: one image read per stroke
            history.begin(img)               # copies the working buffer (no second read)
            if self.paints_color:
                self._record_color(ctx, button)
        self.on_press(ctx)
        ctx.redraw()

    @staticmethod
    def _record_color(ctx, button):
        try:
            if button == 'RMB':
                rgb = ctx.settings.get_brush_secondary_rgb(ctx.context)
            elif tertiary_color.active(ctx.state):
                rgb = tertiary_color.color(ctx.state, ctx.settings.get_brush_rgb(ctx.context),
                                           ctx.settings.get_brush_secondary_rgb(ctx.context))
            else:
                rgb = ctx.settings.get_brush_rgb(ctx.context)
            color_history.record(ctx.state, rgb)
        except Exception:
            pass

    def continue_stroke(self, ctx, event):
        if not self.is_stroking:
            return False
        if self.time_spacing(ctx):
            self.on_tick(ctx)        # Time: pen moves catch up too, not only the timer
        elif ctx.can_paint:
            self.paint(ctx)
        ctx.redraw()

    # ---- Time spacing ----------------------------------------------------------------

    def time_spacing(self, ctx):
        """``(interval_ms)`` while this tool's spacing is Time, else None."""
        if not self.respects_pixel_spacing:
            return None
        mode, value = ctx.settings.get_tool_spacing(ctx.context, self.tool_id)
        return value if mode == 'TIME' else None

    def on_tick(self, ctx):
        """Time spacing: every stamp due since the last one (also while the cursor stands
        still). Timer events come late and irregularly -- all due stamps are caught up in one
        draw step (spread along the way the cursor went), so short intervals keep their rate."""
        if not self.is_stroking:
            return
        interval = self.time_spacing(ctx)
        if interval is None:
            return
        count, last = spacing_model.due_count(time.perf_counter(), ctx.state.get('spacing_last_time'), interval)
        if count <= 0:
            return
        ctx.state['spacing_last_time'] = last
        if ctx.can_paint:
            ctx.state['spacing_due'] = count
            self.paint(ctx)
            ctx.redraw()
            if ctx.is_3d:
                _refresh_viewport_texture(ctx.image)


    def end_stroke(self, ctx, button):
        if button not in self._buttons:
            return False
        self.on_release(ctx)
        self._buttons.discard(button)
        history.commit_all()  # one Blender undo step per stroke (reads the working buffer)
        self._advance_modifiers(ctx)
        if not self._buttons:
            pixel_io.end_stroke()
            mask_guard.GUARD.reset()   # drop the stroke's reference copy
        self._reset_stroke_state(ctx)
        ctx.redraw()

    def _advance_modifiers(self, ctx):
        """After a stroke that painted: Step moves the tertiary point on, Palette (one color per
        stroke) takes the next color (model/modifiers.py)."""
        state = ctx.state
        if not (self.supports_modifiers and state.get('mod_painted')):
            return
        state['mod_painted'] = False
        g = lambda name: ctx.settings.get_tool_mod_value(ctx.context, self.tool_id, name)   # this tool's
        if g('mod_step'):            # the tertiary point moves on (the gradient slider shows it)
            t, state['mod_step_dir'] = modifier_model.step_next(
                tertiary_color.position(state), state.get('mod_step_dir', 1), g('mod_step_count'),
                g('mod_step_mode'), g('mod_step_flip'))
            state[tertiary_color.T_KEY] = t
        if g('mod_palette') and g('mod_palette_mode') == 'STROKE':
            state['mod_palette_index'] = int(state.get('mod_palette_index', 0)) + 1

    def _reset_stroke_state(self, ctx):
        state = ctx.state
        state['last_paint_cx'] = None
        state['last_paint_cy'] = None
        state['last_paint_mouse'] = None
        state['use_secondary'] = 'RMB' in self._buttons
        state['outline_immediate'] = self.is_stroking

    # ---- stroke hooks --------------------------------------------------------------

    def on_press(self, ctx):
        """Button pressed: paint the first stamp."""
        if ctx.can_paint:
            self.paint(ctx)

    def on_release(self, ctx):
        """Button released (before the undo step is committed)."""

    def on_cancel(self, ctx):
        """Stroke aborted (cursor left the image, tool switched, ...)."""

    # ---- painting --------------------------------------------------------------------

    @staticmethod
    def _brush_color(ctx):
        try:
            brush = ctx.context.tool_settings.image_paint.brush
            if not brush:
                return (1.0, 1.0, 1.0)
            if ctx.state['use_secondary']:
                return brush.secondary_color
            if tertiary_color.active(ctx.state):   # the left button paints the tertiary color
                return tertiary_color.color(ctx.state, tuple(brush.color), tuple(brush.secondary_color))
            return brush.color
        except Exception:
            return (1.0, 1.0, 1.0)

    @staticmethod
    def _interpolation_steps(state, cx, cy):
        """Bresenham walk from the last painted pixel to (cx, cy).

        The start pixel is excluded because it was already painted on the
        previous call -- including it would double-stamp every position.
        """
        px = state['last_paint_cx']
        py = state['last_paint_cy']
        if px is None or py is None or (px == cx and py == cy):
            return [(cx, cy)]
        return math_utils.get_line_pixels(px, py, cx, cy)[1:]

    @staticmethod
    def _interpolation_steps_3d(ctx, img, cx, cy):
        """3D Viewport: follow the mouse on screen so strokes never cross UV seams."""
        state = ctx.state
        start = state.get('last_paint_mouse')
        end = state.get('mouse_region')
        if state['last_paint_cx'] is None or start is None or end is None:
            return [(cx, cy)]
        return stroke_path.pixel_path(ctx.context, start, end, img) or [(cx, cy)]

    def paint(self, ctx):
        """Build the :class:`DrawEnvironment` and run one :meth:`on_draw` step: the spacing,
        the stroke modifiers and the jitter decide where (and how) it stamps."""
        if not self._can_paint(ctx):
            return
        state = ctx.state
        env, spacing_value = self._build_env(ctx)
        if state['last_paint_cx'] is None:          # a stroke's first step: the tool prepares its caches
            self._stroke_region = None
            self.on_stroke_begin(env)
        if self.respects_pixel_spacing and not self._apply_spacing(ctx, env, spacing_value):
            return
        mods, distances = self._stroke_modifiers(ctx, env)
        if self.respects_pixel_spacing:
            distances = self._apply_jitter(ctx, env, distances)
        self._draw_step(ctx, env, mods, distances)

    @staticmethod
    def _can_paint(ctx):
        """A pixel under the cursor, on an image with pixels that is not locked / hidden."""
        img = ctx.image
        if ctx.cursor[0] is None or img is None:
            return False
        w, h = img.size
        return w != 0 and h != 0 and layers.check_paintable(img)

    def _brush_values(self, ctx):
        """``(radius, strength, alpha, modifier)`` of the button painting, pen pressure applied."""
        context, settings, mode, force_global = ctx.context, ctx.settings, self.tool_id, ctx.force_global
        button = 'RMB' if ctx.state.get('use_secondary') else 'LMB'
        radius = settings.get_tool_size(context, mode, force_global=force_global)
        strength = settings.get_tool_strength(context, mode, force_global=force_global, button=button)
        alpha = settings.get_tool_alpha(context, mode, force_global=force_global, button=button)
        modifier = settings.get_tool_modifier(context, mode, force_global=force_global, button=button)
        # Apply the button-specific modifier so tools reading wm.pixel_painter_modifier see it.
        set_if_changed(ctx.wm, 'pixel_painter_modifier', float(modifier))
        if self.uses_pen_pressure:
            radius, strength, alpha, modifier = pen_pressure.from_settings(
                settings.pressure_settings(context, mode), ctx.state).apply(radius, strength, alpha, modifier)
        return radius, strength, alpha, modifier

    def _build_env(self, ctx):
        """The step's :class:`DrawEnvironment` and the spacing value of its mode."""
        state, context, settings, wm, img = ctx.state, ctx.context, ctx.settings, ctx.wm, ctx.image
        cx, cy = ctx.cursor
        mode = self.tool_id
        radius, strength, alpha, modifier = self._brush_values(ctx)
        spacing, spacing_value = settings.get_tool_spacing(context, mode)
        if not self.respects_pixel_spacing and spacing == 'TIME':
            spacing = 'FREE'     # tools that stamp on release (Line) ignore the timing
        env = DrawEnvironment(
            context=context,
            state=state,
            img=img,
            mode=mode,
            color=self._brush_color(ctx),
            blend=blender_utils.get_brush_blend_mode(context),
            opacity=strength,
            alpha_opacity=alpha,
            protect_transparent=getattr(wm, 'pixel_painter_protect_transparent', False),
            radius=radius,
            spacing=spacing,
            constant=settings.get_tool_spacing_constant(context, mode),
            wm=wm,
            cursor_x=cx,
            cursor_y=cy,
            interpolation_steps=(
                (lambda: self._interpolation_steps_3d(ctx, img, cx, cy)) if ctx.is_3d
                else (lambda: self._interpolation_steps(state, cx, cy))),
            curve_sampler_factory=settings.get_falloff_curve_sampler,
            modifier=modifier,
        )
        if ctx.edge_mode:
            self._attach_edge_mode(ctx, env)
        elif ctx.is_3d:
            islands = v3d_islands.island_map(context, img)
            if islands is not None:
                env.islands = v3d_islands.IslandClip(islands, (cx, cy), state.get('view3d_hit_tri'))
        return env, spacing_value

    @staticmethod
    def _attach_edge_mode(ctx, env):
        """3D Edge mode: stamps continue over mesh edges onto the connected faces."""
        context, img, state = ctx.context, ctx.image, ctx.state
        cursor = tuple(ctx.cursor)
        tile = state.get('view3d_uv_tile') or (0, 0)
        hit_tri = state.get('view3d_hit_tri')
        prefer = lambda x, y: hit_tri if (x, y) == cursor else None
        env.edge_mode = True
        env.expand_stamp = lambda x, y, pixels, weights: footprint.edge_expand(
            context, img, x, y, pixels, weights, tile, prefer_tri=prefer(x, y))
        env.edge_patch = lambda x, y, pixels, pad: patch.edge_patch(
            context, img, x, y, pixels, pad, tile, prefer_tri=prefer(x, y))

    @staticmethod
    def _apply_spacing(ctx, env, spacing_value):
        """Where this step stamps by the spacing (model/spacing.py). False: nothing is due."""
        state = ctx.state
        cx, cy = ctx.cursor
        last = None if state['last_paint_cx'] is None else (state['last_paint_cx'], state['last_paint_cy'])
        if env.constant and env.spacing == 'FREE' and last == (cx, cy):
            return False         # Constant Distance: the cursor has not reached a new pixel
        if env.spacing == 'TIME':
            # The stamps due (on_tick), along the way from the last stamp to the cursor;
            # the press stamps once and starts the clock.
            count = state.pop('spacing_due', None)
            if count is None:
                count = 1
                state['spacing_last_time'] = time.perf_counter()
            path = spacing_model.time_path(None if ctx.is_3d else last, (cx, cy), count)
            env.interpolation_steps = lambda: list(path)
        elif spacing_value > 1:
            # Distance > 1: only every N px along the path stamps (Constant: path pixels walked).
            stamps, state['spacing_carry'] = spacing_model.thin(
                spacing_model.thin_metric(env.constant), env.interpolation_steps(), last,
                state.get('spacing_carry', 0.0), spacing_value)
            if not stamps:
                env.mark_painted()      # nothing due yet: the path goes on from here
                return False
            env.interpolation_steps = lambda: list(stamps)
        return True

    def _stroke_modifiers(self, ctx, env):
        """The stroke modifiers of this step (model/modifiers.py; scaled by the tool's Modifier
        value, the general spacing is not) and the stroke distance of every stamp, before
        jitter moves it -- ``(None, None)`` while none is on."""
        if not (self.supports_modifiers and self.respects_pixel_spacing):
            return None, None
        state, context, settings = ctx.state, ctx.context, ctx.settings
        try:
            mods = settings.get_modifiers(context, env.modifier, settings.get_brush_rgb(context),
                                          settings.get_brush_secondary_rgb(context), state, self.tool_id)
        except Exception:
            mods = None
        if mods is None or not mods.active:
            return None, None
        planned = list(env.interpolation_steps())      # computed once (3D: a screen-space walk)
        env.interpolation_steps = lambda: list(planned)
        before = state.get('modifier_distance', 0.0)
        distances, state['modifier_distance'] = modifier_model.stamp_distances(
            planned, state.get('modifier_last'), before)
        if planned:
            state['modifier_last'] = planned[-1]
        # By Speed: the running speed from the distance painted since the last step.
        now = time.perf_counter()
        last = state.get('mod_speed_time')
        if last is not None:
            state['mod_speed'] = modifier_model.measure_speed(state.get('mod_speed'),
                                                              state['modifier_distance'] - before, now - last)
        state['mod_speed_time'] = now
        mods.speed_value = state.get('mod_speed') or 0.0
        return mods, distances

    def _apply_jitter(self, ctx, env, distances):
        """Jitter: every stamp lands at random near its place on the path (model/jitter.py),
        the radius scaled by the Modifier value like every modifier; Scatter repeats each stamp.
        Returns ``distances`` (repeated with the stamps)."""
        context, settings, mode = ctx.context, ctx.settings, self.tool_id
        jitter = settings.get_tool_jitter(context, mode)
        scatter = 1
        if self.supports_modifiers:
            if not settings.get_tool_mod_value(context, mode, 'mod_jit_place'):
                jitter = 0                  # the place jitter switched off (Modifiers > Jitter)
            elif jitter > 0:
                jitter = int(round(jitter * max(0.0, min(1.0, env.modifier))))
            scatter = int(settings.get_tool_mod_value(context, mode, 'mod_scatter') or 1)
        if jitter <= 0:
            return distances
        if scatter > 1:
            many = [p for p in env.interpolation_steps() for _k in range(scatter)]
            env.interpolation_steps = lambda: list(many)
            if distances is not None:
                distances = [d for d in distances for _k in range(scatter)]
        w, h = ctx.image.size
        jittered = jitter_model.jitter_steps(env.interpolation_steps(), jitter, settings.get_jitter_curve(context),
                                             w, h)
        env.interpolation_steps = lambda: list(jittered)
        return distances

    def _draw_step(self, ctx, env, mods, distances):
        """Run :meth:`on_draw`: once, once per timed stamp, or (modifiers) once per stamp with
        its own look. The paint mask puts protected pixels back after the step (every tool
        alike), only inside the region the step can have written (tools/mask/guard.py); the
        writes are uploaded once, after the mask (utils/pixel_io.py)."""
        state, img = ctx.state, ctx.image
        with pixel_io.deferred(img):
            allowed = mask_data.allowed(ctx.context, img)
            steps = _memoize_steps(env)
            if allowed is not None:
                mask_guard.GUARD.before_step(img)
            if mods is not None:
                # Every stamp its own look (color, strength, alpha, M, size; per pixel: Edge
                # Color, Dither): one on_draw each.
                secondary = bool(state.get('use_secondary'))
                base = tuple(env.color)[:3]
                keep = mods.keep_pixel if mods.dither else None
                for i, stamp in enumerate(steps()):
                    d = distances[i] if distances is not None and i < len(distances) else 0.0
                    look = mods.stamp(d, base, env.opacity, env.alpha_opacity, env.modifier, secondary)
                    radius = env.radius if look.size == 1.0 else pen_pressure.scale_radius(env.radius, look.size)
                    self.on_draw(dataclasses.replace(
                        env, color=look.color, opacity=look.strength, alpha_opacity=look.alpha,
                        modifier=look.modifier, radius=radius, interpolation_steps=lambda p=stamp: [p],
                        pixel_color=_edge_colors(look.edge, stamp, radius), pixel_keep=keep))
                state['mod_painted'] = True
                env.mark_painted()
            elif env.spacing == 'TIME' and self.respects_pixel_spacing:
                # Each timed stamp builds up on the ones before (a draw step keeps only the
                # strongest weight per pixel): one on_draw per stamp, one upload for all.
                for stamp in steps():
                    env.interpolation_steps = lambda p=stamp: [p]
                    self.on_draw(env)
                env.interpolation_steps = steps
            else:
                self.on_draw(env)
            if allowed is not None or self.rewrites_stroke(env):   # keeps the stroke union current
                region = self._written_region(ctx, env, steps())
                if allowed is not None:
                    mask_guard.GUARD.after_step(img, allowed, region)

    # ---- written region (paint mask) ------------------------------------------------

    _stroke_region = None   # union of this stroke's step regions (rewrites_stroke tools)

    def rewrites_stroke(self, env):
        """True when a draw step may rewrite pixels of earlier steps of the stroke
        (e.g. re-applying a stroke-wide weight map): the written region then is the
        whole stroke so far."""
        return False

    def step_region(self, ctx, env, steps):
        """End-exclusive ``(x0, y0, x1, y1)`` holding every pixel one draw step can
        write, or None (anywhere). Default: the stamps around ``steps`` (and the
        cursor), grown by the radius. Tools that write elsewhere override this."""
        if env.edge_mode or env.expand_stamp is not None:
            return None   # stamps are carried over UV seams: anywhere in the texture
        return mask_guard.bounds_of(list(steps) + [(env.cursor_x, env.cursor_y)],
                                    max(0, int(env.radius)) + REGION_MARGIN)

    def _written_region(self, ctx, env, steps):
        region = self.step_region(ctx, env, steps)
        if not self.rewrites_stroke(env):
            return region
        previous = self._stroke_region
        if previous is _ANYWHERE or region is None:
            self._stroke_region = _ANYWHERE
            return None
        self._stroke_region = region if previous is None else mask_guard.union(previous, region)
        return self._stroke_region


class BrushTool(StrokeTool):
    """Base class for tools that paint pixels with the brush color."""

    paints_color = True
    supports_modifiers = True      # the stroke modifiers vary its stamps (model/modifiers.py)
