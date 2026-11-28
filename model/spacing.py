"""Stroke spacing (pure, no Blender): when a stroke stamps. Two modes -- *Distance*
(``FREE``) and *Time* (``TIME``); the ids stay as they were (saved settings) -- and the
*Constant* toggle, which works with both:

* ``FREE`` (Distance): a stamp every ``value`` pixels along the path (1 = every pixel).
* ``TIME``: a stamp at the cursor every ``value`` milliseconds while the button is held,
  also when the cursor stands still (airbrush); moving does not stamp in between.
* *Constant* on: every pixel once per stroke, no build-up (the brushes keep the strongest
  weight per pixel); Distance then counts path pixels walked (a diagonal step = 1) and a
  cursor that stays on its pixel does not stamp again. Off: stamps build up.

The old third mode ``PIXEL`` ("Constant") is Distance with Constant on (:func:`migrate`).

Each tool has its own mode, values and toggle (``pixel_painter_<TOOL>_spacing`` /
``_spacing_distance`` / ``_spacing_interval`` / ``_spacing_constant``) unless
``pixel_painter_spacing_per_tool`` is off: then every tool uses the global
``pixel_painter_spacing`` / ... ones.
"""

import math

MODES = ('FREE', 'TIME')
DEFAULT_MODE = 'FREE'
# The mode's value: property suffix, default, (min, max), label, unit.
VALUE_PROP = {'FREE': 'spacing_distance', 'TIME': 'spacing_interval'}
DEFAULTS = {'FREE': 1, 'TIME': 100}
RANGES = {'FREE': (1, 64), 'TIME': (5, 1000)}   # Time: below a timer tick, due_count catches up
LABELS = {'FREE': "Distance", 'TIME': "Interval"}
UNITS = {'FREE': "px", 'TIME': "ms"}
MODE_LABELS = {'FREE': "Distance", 'TIME': "Time"}
# Blender's icons for the modes and the toggle (the panels; the pen menu paints lookalikes).
MODE_ICONS = {'FREE': 'SNAP_INCREMENT', 'TIME': 'TEMP'}
# The Constant toggle (no build-up), for both modes.
CONSTANT_PROP = 'spacing_constant'
CONSTANT_DEFAULT = False
CONSTANT_LABEL = "Constant"
CONSTANT_ICON = 'NOCURVE'
LEGACY_PIXEL = 'PIXEL'                 # the old Constant mode (saved settings)
LEGACY_STEP_PROP = 'spacing_step'      # its value


def next_mode(mode):
    """Distance <-> Time."""
    return MODES[(MODES.index(mode) + 1) % len(MODES)] if mode in MODES else DEFAULT_MODE


def thin_metric(constant):
    """How Distance measures the path: Constant counts path pixels walked, else the true
    distance (see :func:`thin`)."""
    return 'PIXEL' if constant else 'FREE'


def migrate(data, prefixes):
    """Saved settings (``{property: value}``) from before the Constant toggle: a spacing
    mode ``'PIXEL'`` becomes Distance with Constant on and its step as the distance.
    ``prefixes``: the property prefixes holding a spacing (``'pixel_painter_'``, ...).
    Changes ``data`` in place; returns it."""
    for prefix in prefixes:
        key = f'{prefix}spacing'
        if data.get(key) != LEGACY_PIXEL:
            continue
        data[key] = 'FREE'
        data.setdefault(f'{prefix}{CONSTANT_PROP}', True)
        step = data.get(f'{prefix}{LEGACY_STEP_PROP}')
        if step is not None:
            data[f'{prefix}{VALUE_PROP["FREE"]}'] = clamp_value('FREE', step)
    return data


def clamp_value(mode, value):
    lo, hi = RANGES.get(mode, (1, 64))
    try:
        return max(lo, min(hi, int(round(float(value)))))
    except (TypeError, ValueError):
        return DEFAULTS.get(mode, 1)


# The slider: Time is two linear parts -- the first SLIDER_KNEE[0] of the slider covers up to
# SLIDER_KNEE[1] ms (fine control over short intervals), the rest up to the maximum.
SLIDER_KNEE = {'TIME': (0.6, 100.0)}


def slider_value(mode, fraction):
    """The value at ``fraction`` (0..1) of the mode's slider."""
    lo, hi = RANGES.get(mode, (1, 64))
    f = max(0.0, min(1.0, float(fraction)))
    knee = SLIDER_KNEE.get(mode)
    if knee is None:
        return lo + f * (hi - lo)
    kf, kv = knee
    if f <= kf:
        return lo + f / kf * (kv - lo)
    return kv + (f - kf) / (1.0 - kf) * (hi - kv)


def slider_fraction(mode, value):
    """Inverse of :func:`slider_value`: where ``value`` sits on the slider (0..1)."""
    lo, hi = RANGES.get(mode, (1, 64))
    v = max(lo, min(hi, float(value)))
    knee = SLIDER_KNEE.get(mode)
    if knee is None:
        return 0.0 if hi <= lo else (v - lo) / (hi - lo)
    kf, kv = knee
    if v <= kv:
        return kf * (v - lo) / (kv - lo)
    return kf + (1.0 - kf) * (v - kv) / (hi - kv)


def value_text(mode, value):
    return f"{int(value)} {UNITS.get(mode, '')}".strip()


def _distance(mode, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if mode == 'PIXEL':
        return max(abs(dx), abs(dy))      # path pixels walked (Bresenham steps)
    return math.hypot(dx, dy)


def thin(mode, steps, start, carry, every):
    """The stamp centers among ``steps`` (the path's pixels after ``start``, the last
    painted pixel, or None at a stroke's first stamp): one whenever ``every`` px were
    walked since the last stamp. ``carry`` is what was walked since the last stamp
    before this call. Returns ``(stamps, carry)``. ``every`` <= 1 keeps every step."""
    steps = list(steps)
    if every <= 1 or not steps:
        return steps, 0.0
    kept = []
    prev = start
    walked = float(carry)
    for p in steps:
        if prev is None:                 # the stroke's first stamp
            kept.append(p)
            walked = 0.0
        else:
            walked += _distance(mode, prev, p)
            if walked >= every - 1e-9:
                kept.append(p)
                walked = 0.0
        prev = p
    return kept, walked


def due(now, last_stamp, interval_ms):
    """Time mode: is the next stamp due (``last_stamp`` None: right away)?"""
    return last_stamp is None or (now - last_stamp) * 1000.0 >= interval_ms - 1e-6


MAX_BATCH = 128  # Time mode: stamps caught up at most in one go (a longer stall drops the rest)


def due_count(now, last_stamp, interval_ms, max_count=MAX_BATCH):
    """Time mode: ``(count, new_last)`` -- how many stamps are due since ``last_stamp``
    (the UI's timer events come late and irregularly: all of them are caught up at once)
    and the clock of the last one. It moves on by whole intervals, so the rate does not
    drift; behind by more than ``max_count`` it restarts from ``now``."""
    if last_stamp is None:
        return 1, now
    interval = max(1e-3, float(interval_ms) / 1000.0)
    count = int((now - last_stamp) / interval + 1e-6)
    if count <= 0:
        return 0, last_stamp
    if count > max_count:
        return max_count, now
    return count, last_stamp + count * interval


def time_path(start, end, count):
    """Time mode: ``count`` stamp positions for one catch-up -- evenly along the way from the
    last stamp ``start`` to the cursor ``end`` (the last at the cursor; all at the cursor
    while it stands still or without a start)."""
    count = max(1, int(count))
    if start is None or start == end:
        return [end] * count
    (x0, y0), (x1, y1) = start, end
    return [(int(round(x0 + (x1 - x0) * k / count)), int(round(y0 + (y1 - y0) * k / count)))
            for k in range(1, count + 1)]
