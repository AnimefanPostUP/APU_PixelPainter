"""ColorSelector: pen-friendly color selector with interchangeable layouts.

Classes
-------
ColorSelector   the widget: drag / tap handling, commit, color model, the
                original-color marker and optional channel sliders underneath
ColorShape      base of the main area -- one per layout:
  SheetShape      hue across / tone up, plus hue, tone and saturation bars
  SquareShape     saturation across / tone up, plus a vertical hue bar
  TriangleShape   hue ring around a hue / white / black triangle
  WheelShape      hue around / saturation outward disc, plus a tone bar

"Tone" is the model's third channel: Value (HSV) or Lightness (HSL). The
selector works in its model (``model``: 'HSV' / 'HSL'); ``get_hsv`` /
``set_hsv`` always speak HSV, so hosts do not care which model is shown.

Interaction (every part of every layout) works like a touchpad, so pens
without hover can steer precisely: press anywhere on a part and drag -- the
selection moves by the drag (times ``gain``) instead of jumping under the pen.
2D parts (sheet, square, triangle, disc) move their cursor point, the hue
ring follows the pointer's rotation around its center, bars and sliders
move along their length. Hue wraps, the rest clamps. A tap (press + release
without dragging) jumps to the tapped spot. The selector shows the swipe live
and commits it on release (``set_hsv``); with ``live`` true it also commits
every step while the pen is down. ESC / right-click during a drag discard it.

Sliders (``sliders``: any of 'RGB', 'HSV', 'HSL') add three horizontal
channel bars per color space under the main area, swiped the same way. With
``fields`` each slider's value is an input field (tap, type, Enter): hue in
degrees, RGB 0..255, the rest in percent.

``layout``, ``model`` and ``sliders`` may be callables: they are re-read on
every layout pass (never during a drag), so settings apply immediately.

``original()`` (optional, HSV) is marked with a faint cross and bar ticks
(e.g. the applied color while a previewed change is pending); during a drag
without one, the color from before the drag is marked.
"""

import math

from . import draw
from .color_models import CHANNELS, HSL, HSV, RGB, clamp01, convert, to_rgb, wraps
from .color_shapes import SHAPES, SheetShape, _faint, _grid, _outline, _tick_h
from .geometry import Rect
from .textfield import NUMBER_CHARS, TextField
from .theme import with_alpha
from .widget import Widget, _resolve


TAP_TRAVEL = 4.0   # unscaled px; less pointer travel than this = a tap
REST_TIME = 0.18   # s: hover selection -- a pause this long marks the color to keep
_SAME_EPS = 1e-5

# (id, label, description) -- used for settings enums by hosts.
LAYOUTS = (
    ('SHEET', "Sheet", "Hue across, value / lightness up; hue, value and saturation bars around it"),
    ('SQUARE', "Square", "Saturation across, value / lightness up; hue bar beside it"),
    ('TRIANGLE', "Triangle", "Hue ring around a saturation / value triangle"),
    ('WHEEL', "Wheel", "Hue around, saturation outward; value / lightness bar beside it"),
)
SELECTOR_MODELS = (
    (HSV, "HSV", "Hue, Saturation, Value: full value is the brightest version of a hue"),
    (HSL, "HSL", "Hue, Saturation, Lightness: half lightness is the pure hue, full is white"),
)
SLIDER_SPACES = (
    (RGB, "RGB", "Red, green and blue sliders"),
    (HSV, "HSV", "Hue, saturation and value sliders"),
    (HSL, "HSL", "Hue, saturation and lightness sliders"),
)

_LABEL_W = 12.0            # slider letter column, unscaled px
_VALUE_W = 28.0            # slider value column, unscaled px
_FIELD_W = 36.0            # the value column with input fields (``fields``)
_SLIDER_GAP = 3.0          # between the sliders of one space
_GROUP_GAP = 6.0           # between spaces
_TOP_GAP = 12.0            # between the main area and the first slider
_PLATE_PAD = 5.0           # the sliders' plate reaches this far past them
_PLATE_ROUND = 8.0
_SLIDER_FONT = 8.0         # slider letters / values, unscaled px


def _knob(r, f, rgba, grabbed, alpha, theme):
    """A channel slider's handle: a round knob in the slider's color (like the cursor)."""
    x = r.x0 + f * r.width
    radius = r.height * (0.72 if grabbed else 0.62)
    draw.circle(x, r.cy, radius, rgba, segments=20)
    draw.circle_outline(x, r.cy, radius, (0.0, 0.0, 0.0, 0.9 * alpha), width=theme.px(2.5), segments=20)
    draw.circle_outline(x, r.cy, radius, (1.0, 1.0, 1.0, alpha), width=theme.px(1.2), segments=20)


# ---------------------------------------------------------------------------
# The widget
# ---------------------------------------------------------------------------

class ColorSelector(Widget):
    """``get_hsv()`` -> (h, s, v) of the edited color; ``set_hsv(h, s, v)`` commits it.

    ``layout``: 'SHEET' / 'SQUARE' / 'TRIANGLE' / 'WHEEL'; ``model``: 'HSV' / 'HSL';
    ``sliders``: iterable of 'RGB' / 'HSV' / 'HSL' -- each a value or a callable.
    ``area``: unscaled size of the sheet (the other layouts derive their size from it);
    ``bar`` / ``gap``: bar thickness and spacing; ``slider_bar``: the channel sliders'
    thickness; ``fields``: input fields for the slider values; ``gain``: swipe speed;
    ``follow_margin``: unscaled px around the main part where the pointer still sets the color
    (onto the edge) during hover selection -- unless it is over a bar / slider.
    """

    interactive = True
    draggable = True

    def __init__(self, get_hsv, set_hsv, *, original=None, live=False, layout='SHEET', model=HSV,
                 sliders=(), area=(150.0, 96.0), bar=14.0, gap=5.0, gain=0.5, slider_bar=10.0,
                 fields=False, follow_margin=0.0, **kwargs):
        super().__init__(**kwargs)
        self.get_hsv = get_hsv
        self.set_hsv = set_hsv
        self.original = original
        self.live = live              # bool or () -> bool: commit while dragging too
        self.layout_binding = layout
        self.model_binding = model
        self.sliders_binding = sliders
        self.fit_width = None         # screen px: scale the whole selector uniformly to this width
        self.fit_factor = 1.0
        self.area = area
        self.bar = bar
        self.gap = gap
        self.gain = gain
        self.slider_bar = slider_bar
        self.fields = fields
        self.follow_margin = follow_margin
        self._follow_px = 0.0         # follow_margin in screen px (set by arrange)
        self.value_fields = {}        # slider part key -> TextField (with ``fields``)

        self.model = HSV
        self.shape = None
        self.slider_spaces = ()
        self.sliders = []             # (part key, space, channel index), top to bottom
        self.main_rect = Rect()
        self.parts = {}               # part -> Rect (set by arrange)
        self.drag = None              # running drag: part, start, color, last point, travel, data
        self._config = None
        self._memo = None             # (model, hsv written, model color): survives grey / black
        self._tap_travel = TAP_TRAVEL
        self._follow = None           # hover selection state (follow_begin)
        self.sync_config()

    # ---- configuration -------------------------------------------------------

    def sync_config(self):
        """Re-read layout / model / sliders (not during a drag)."""
        if self.drag is not None:
            return
        layout = _resolve(self.layout_binding, 'SHEET')
        model = _resolve(self.model_binding, HSV)
        if model not in (HSV, HSL):
            model = HSV
        wanted = set(_resolve(self.sliders_binding, ()) or ())
        sliders = tuple(space for space, _label, _desc in SLIDER_SPACES if space in wanted)
        config = (SHAPES.get(layout, SheetShape), model, sliders)
        if config == self._config:
            return
        self._config = config
        self.shape = config[0](self)
        self.model = model
        self.slider_spaces = sliders
        self.sliders = [(f"{space}_{letter}", space, i)
                        for space in sliders for i, letter in enumerate(CHANNELS[space])]
        self.parts = {}
        self.children = []
        self.value_fields = {}
        if self.fields:
            for key, space, index in self.sliders:
                self.value_fields[key] = self.add(TextField(
                    lambda s=space, i=index: self._field_text(s, i),
                    lambda text, s=space, i=index: self.set_channel_text(s, i, text),
                    font_size=_SLIDER_FONT, allowed=NUMBER_CHARS, max_length=8, key=f"FIELD_{key}"))

    @property
    def layout_id(self):
        return self.shape.id

    # ---- layout --------------------------------------------------------------

    def _sliders_height(self):
        """Unscaled height of the slider block (0 without sliders)."""
        if not self.slider_spaces:
            return 0.0
        groups = len(self.slider_spaces)
        return (_TOP_GAP + _PLATE_PAD + (groups - 1) * _GROUP_GAP
                + groups * (3.0 * self.slider_bar + 2.0 * _SLIDER_GAP))

    def _value_w(self):
        return _FIELD_W if self.fields else _VALUE_W

    def _natural_size(self, theme):
        w, h = self.shape.natural_size()
        return theme.px(w), theme.px(h + self._sliders_height())

    def _fit(self, theme):
        """Uniform scale factor that makes the selector ``fit_width`` wide (1 without one)."""
        if not self.fit_width:
            return 1.0
        return max(0.1, self.fit_width / max(1.0, self._natural_size(theme)[0]))

    def measure(self, theme):
        self.sync_config()
        w, h = self._natural_size(theme)
        f = self._fit(theme)
        return w * f, h * f

    def arrange(self, rect, theme):
        """The main area takes what the sliders leave."""
        self.sync_config()
        self.rect = rect
        f = self.fit_factor = self._fit(theme)
        self._tap_travel = theme.px(TAP_TRAVEL)
        self._follow_px = theme.px(self.follow_margin) * f

        def px(value):
            return theme.px(value) * f

        main = Rect(rect.x0, rect.y0 + px(self._sliders_height()), rect.x1, rect.y1)
        self.main_rect = main
        parts = dict(self.shape.arrange(main, theme))
        y = main.y0
        space = None
        bar = px(self.slider_bar)
        for key, slider_space, _i in self.sliders:
            if space is None:
                y -= px(_TOP_GAP)
            else:
                y -= px(_GROUP_GAP if slider_space != space else _SLIDER_GAP)
            space = slider_space
            r = parts[key] = Rect(rect.x0 + px(_LABEL_W), y - bar, rect.x1 - px(self._value_w()), y)
            field = self.value_fields.get(key)
            if field is not None:
                field.scale = f
                fh = bar + px(_SLIDER_GAP) * 0.8
                field.arrange(Rect(r.x1 + px(4.0), r.cy - fh * 0.5, rect.x1, r.cy + fh * 0.5), theme)
            y -= bar
        self.parts = parts

    def part_at(self, x, y):
        """The part a press at ``x``/``y`` grabs (nearest, so gaps and corners count)."""
        if self.sliders and y < self.main_rect.y0:
            return min((key for key, _s, _i in self.sliders),
                       key=lambda k: abs(y - self.parts[k].cy))
        return self.shape.part_at(x, y)

    def _slider(self, part):
        for key, space, index in self.sliders:
            if key == part:
                return space, index
        return None

    # ---- color ---------------------------------------------------------------

    def _current(self):
        """The edited color in the selector's model."""
        hsv = tuple(float(c) for c in _resolve(self.get_hsv, (0.0, 0.0, 0.0)))
        memo = self._memo
        if memo is not None and memo[0] == self.model:
            if all(abs(a - b) <= _SAME_EPS for a, b in zip(hsv, memo[1])):
                return memo[2]
            return convert(hsv, HSV, self.model, hint=memo[2])
        return convert(hsv, HSV, self.model, hint=hsv)

    def _commit(self, color):
        hsv = convert(color, self.model, HSV, hint=color)
        self._memo = (self.model, hsv, tuple(color))
        self.set_hsv(*hsv)

    def _original(self):
        original = _resolve(self.original, None)
        if original is not None:
            return convert(original, HSV, self.model, hint=original)
        return self.drag['start'] if self.drag is not None else None

    def rgb(self):
        """The edited color as RGB (0..1)."""
        return tuple(to_rgb(self.model, self._current()))

    def set_rgb(self, rgb):
        """Commit ``rgb`` (0..1); hue / saturation survive greys. Ignored during a drag."""
        if self.drag is not None:
            return
        self._commit(convert(tuple(rgb), RGB, self.model, hint=self._current()))
        self._rested()

    def _field_text(self, space, index):
        color = self.drag['color'] if self.drag is not None else self._current()
        return _format(space, index, self._slider_values(space, color)[index])

    def set_channel_text(self, space, index, text):
        """An input field's text: channel ``index`` of ``space`` in display units (hue
        degrees, RGB 0..255, else percent). Unreadable text is ignored."""
        value = _parse_number(text)
        if value is None or self.drag is not None:
            return
        if wraps(space, index):
            value = (value % 360.0) / 360.0
        else:
            value = clamp01(value / (255.0 if space == RGB else 100.0))
        color = self._current()
        values = self._slider_values(space, color)
        values[index] = value
        self._commit(convert(values, space, self.model, hint=color))
        self._rested()

    # ---- pointer following (mouse hosts, e.g. the E key selector) -------------

    @property
    def follow_px(self):
        """The follow margin in screen px (as laid out)."""
        return self._follow_px

    def follows(self, x, y):
        """Whether the pointer at ``x``/``y`` sets the main part's color (hover selection):
        over the main part, or within ``follow_margin`` of it and over no other part (the
        color then comes from the nearest spot on its edge, so the edges are easy to reach)."""
        if not self.parts:
            return False
        if self.shape.follows(x, y):
            return True
        margin = self._follow_px
        if margin <= 0.0 or (self.sliders and y < self.main_rect.y0):
            return False
        if any(r.contains(x, y) for key, r in self.parts.items() if key != self.shape.main):
            return False
        return self.shape.near_main(x, y, margin)

    def follow_begin(self, now):
        """Start hover selection; the pointer is expected on the current color's spot."""
        self._follow = {'rest': self._current(), 'last': now, 'inside': True}

    def follow(self, x, y, now):
        """The main part follows the pointer (commits). Leaving the main part restores
        the color from where the pointer last rested (``REST_TIME``), so moving over to
        a bar does not change the picked color. True when the color changed."""
        f = self._follow
        if f is None or self.drag is not None or not self.parts:
            return False
        current = self._current()
        if self.follows(x, y):
            if not f['inside'] or now - f['last'] >= REST_TIME:
                f['rest'] = current       # entered / rested on the previous spot
            f['inside'] = True
            f['last'] = now
            color = tuple(self.shape.tap(self.shape.main, x, y, current))
            if self._same_color(color, current):
                return False   # same spot (float noise): keep the color exactly
            self._commit(color)
            return True
        bar = self._hover_bar(x, y)
        if bar is not None:
            # A bar that follows too (shape.hover_bars): coming from the main part, the color
            # from where the pointer rested there; the bar sets only its own channel.
            base = f['rest'] if f['inside'] else current
            f['inside'] = False
            color = tuple(self.shape.tap(bar, x, y, base))
            f['rest'] = color              # deliberate: kept when the pointer moves on
            if self._same_color(color, current):
                return False
            self._commit(color)
            return True
        if not f['inside']:
            return False
        f['inside'] = False
        if f['rest'] == current:
            return False
        self._commit(f['rest'])
        return True

    def _hover_bar(self, x, y):
        """The hover bar (``shape.hover_bars``) under ``x``/``y``, its ends and outer side
        extended by the follow margin (its values clamp there), or None."""
        m = self._follow_px
        for part in self.shape.hover_bars:
            r = self.parts.get(part)
            if r is not None and r.x0 - m <= x <= r.x1 + m and r.y0 - m <= y <= r.y1 + m:
                return part
        return None

    def _same_color(self, a, b):
        """Equal but for float noise (hue compared around the circle: 0 == 1)."""
        for index, (p, q) in enumerate(zip(a, b)):
            d = abs(p - q)
            if wraps(self.model, index):
                d = min(d, 1.0 - d)
            if d > _SAME_EPS:
                return False
        return True

    def main_point(self, color=None):
        """Screen point of ``color`` (default: the current one) on the main part."""
        return self.shape.main_point(self._current() if color is None else color)

    def _rested(self):
        """A wheel / bar change is deliberate: keep it when the pointer leaves the main part."""
        if self._follow is not None:
            self._follow['rest'] = self._current()

    def wheel(self, x, y, delta):
        """Mouse wheel at ``x``/``y``: over a bar / slider its channel, elsewhere the
        channel the main part does not set. Ignored during a drag."""
        if self.drag is not None or not self.parts:
            return
        part = self.part_at(x, y) if self.rect.contains(x, y) else None
        slider = self._slider(part)
        if slider is None:
            self.nudge(self.shape.channel_of(part), delta)
        else:
            space, index = slider
            color = self._current()
            values = self._slider_values(space, color)
            if wraps(space, index):
                values[index] = (values[index] + delta) % 1.0
            else:
                values[index] = clamp01(values[index] + delta)
            self._commit(convert(values, space, self.model, hint=color))
        self._rested()

    def nudge(self, index, delta):
        """Shift channel ``index`` of the model (0 hue, 1 saturation, 2 tone) by
        ``delta`` and commit (e.g. the mouse wheel). Ignored during a drag."""
        if self.drag is not None:
            return
        color = list(self._current())
        if wraps(self.model, index):
            color[index] = (color[index] + delta) % 1.0
        else:
            color[index] = clamp01(color[index] + delta)
        self._commit(tuple(color))

    def _slider_values(self, space, color):
        hint = color if space in (HSV, HSL) else None
        return list(convert(color, self.model, space, hint=hint))

    # ---- drag ----------------------------------------------------------------

    def drag_begin(self, x, y):
        color = self._current()
        part = self.part_at(x, y)
        slider = self._slider(part)
        if slider is not None:
            data = {'values': self._slider_values(slider[0], color)}
        else:
            data = self.shape.begin(part, color, x, y)
        self.drag = {'part': part, 'start': color, 'color': color, 'last': (x, y),
                     'travel': 0.0, 'data': data}

    def _swipe(self, x, y, dx, dy):
        drag = self.drag
        part, color, data = drag['part'], drag['color'], drag['data']
        slider = self._slider(part)
        if slider is None:
            return self.shape.swipe(part, color, x, y, dx, dy, data, self.gain)
        space, index = slider
        values = data['values']
        step = dx * self.gain / max(1.0, self.parts[part].width)
        if wraps(space, index):
            values[index] = (values[index] + step) % 1.0
        else:
            values[index] = clamp01(values[index] + step)
        return convert(values, space, self.model, hint=color)

    def _tap(self, part, x, y, color):
        slider = self._slider(part)
        if slider is None:
            return self.shape.tap(part, x, y, color)
        space, index = slider
        r = self.parts[part]
        f = clamp01((x - r.x0) / max(1.0, r.width))
        values = self._slider_values(space, color)
        values[index] = 0.0 if wraps(space, index) and f >= 1.0 else f
        return convert(values, space, self.model, hint=color)

    def drag_update(self, x, y):
        drag = self.drag
        if drag is None:
            return
        lx, ly = drag['last']
        dx, dy = x - lx, y - ly
        drag['last'] = (x, y)
        drag['travel'] += math.hypot(dx, dy)
        if drag['travel'] < self._tap_travel:
            return  # might still be a tap
        drag['color'] = tuple(self._swipe(x, y, dx, dy))
        if _resolve(self.live, False):
            drag['live'] = True
            self._commit(drag['color'])

    def drag_end(self, x, y, cancelled=False):
        drag, self.drag = self.drag, None
        if drag is None:
            return
        if cancelled:
            if drag.get('live'):
                self._commit(drag['start'])  # undo the live steps
            return
        if drag['travel'] < self._tap_travel:
            if x is not None:
                self._commit(self._tap(drag['part'], x, y, drag['color']))
        else:
            self._commit(drag['color'])
        if self._follow is not None:
            self._rested()
            self._follow['inside'] = False

    # ---- drawing ---------------------------------------------------------------

    def draw_self(self, dc):
        if not self.parts:
            return
        color = self.drag['color'] if self.drag is not None else self._current()
        grabbed = self.drag['part'] if self.drag is not None else None
        original = self._original()
        self.shape.draw(dc, color, grabbed, original)
        if self.sliders:
            self._draw_sliders(dc, color, grabbed, original)

    def _draw_sliders(self, dc, color, grabbed, original):
        theme, alpha = dc.theme, dc.alpha
        f = self.fit_factor
        size = max(6.0, theme.px(_SLIDER_FONT) * f)
        label_color = with_alpha(theme.text_muted, alpha)
        # A soft plate behind the slider block (letters, bars, values).
        first, last = self.parts[self.sliders[0][0]], self.parts[self.sliders[-1][0]]
        pad = theme.px(_PLATE_PAD) * f
        plate = Rect(self.rect.x0, last.y0 - pad, self.rect.x1, first.y1 + pad)
        draw.rounded_rect(plate, theme.px(_PLATE_ROUND) * f, with_alpha(theme.surface_dark, 0.55 * alpha),
                          rim=theme.edge_for(theme.surface_dark, 0.55 * alpha))
        value_color = with_alpha(theme.text, 0.9 * alpha)
        faint = _faint(alpha)
        for key, space, index in self.sliders:
            r = self.parts[key]
            if grabbed == key:
                values = self.drag['data']['values']
            else:
                values = self._slider_values(space, color)

            def color_at(fx, _fy, values=values, space=space, index=index):
                c = list(values)
                c[index] = fx
                return (*to_rgb(space, c), alpha)

            _grid(r, color_at, 24 if wraps(space, index) else 4, 1,
                  key=('slider', space, index, tuple(values), alpha))
            _outline(r, grabbed == key, alpha, theme)
            if original is not None:
                _tick_h(r, self._slider_values(space, original)[index], faint, theme)
            _knob(r, values[index], (*to_rgb(space, values), alpha), grabbed == key, alpha, theme)

            draw.text_centered(CHANNELS[space][index], r.x0 - theme.px(_LABEL_W) * f * 0.5, r.cy,
                               size, label_color)
            if key not in self.value_fields:
                draw.text_centered(_format(space, index, values[index]),
                                   r.x1 + theme.px(_VALUE_W) * f * 0.5, r.cy, size, value_color)


def _format(space, index, value):
    if wraps(space, index):
        return f"{round(value * 360) % 360}°"
    if space == RGB:
        return str(int(round(value * 255)))
    return str(int(round(value * 100)))


def _parse_number(text):
    """The number in an input field's text (``°`` / ``%`` and spaces ignored, a comma
    counts as the decimal point), or None."""
    t = (text or "").replace("°", "").replace("%", "").replace(",", ".").strip()
    try:
        value = float(t)
    except ValueError:
        return None
    return value if value == value and abs(value) != float('inf') else None
