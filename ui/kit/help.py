"""Help mode for overlays: explanations of the widget under the pointer, shown in a
*callout* -- a box beside the widget's window with a line to the widget.

Generic (no Pixel Painter knowledge). The host decides when help mode is on, which
widget is hovered and which window (``frame``) it belongs to; this module finds the
text and lays out / draws the callout.

* :class:`HelpEntry` -- a title, a short description and optional notes.
* :class:`HelpCatalog` -- the texts, by widget ``key``: exact keys, ``fnmatch``
  patterns (``'PALETTE_*'``) and resolver functions (``key -> entry or None``) for keys
  built from data (tool ids, property names). A widget may also carry its own text in
  ``Widget.help`` (a :class:`HelpEntry`, a tuple, another key, or a callable returning
  one). :meth:`HelpCatalog.lookup` walks up the parents: a widget without a text of its
  own is explained by its container (a window's background explains the window).
* :func:`callout_layout` (pure) -- where the box goes: on the side of the frame
  nearest to the widget that has room for it (not too close to the region's border;
  other windows are ignored), else on the side with the most room.
* :func:`wrap_text` (pure) and :class:`Callout` -- the box's text layout and drawing:
  the title bold and slightly larger, the description, the notes muted underneath.
"""

from fnmatch import fnmatchcase

from .geometry import Rect, clamp_box
from .theme import with_alpha
from .widget import _resolve

SIDES = ('RIGHT', 'LEFT', 'TOP', 'BOTTOM')


class HelpEntry:
    """``title`` (bold), ``description`` (one or two sentences), ``notes`` (details,
    tips: a sequence of short paragraphs)."""

    __slots__ = ('title', 'description', 'notes')

    def __init__(self, title, description="", notes=()):
        self.title = str(title or "")
        self.description = str(description or "")
        self.notes = (notes,) if isinstance(notes, str) else tuple(n for n in (notes or ()) if n)

    @classmethod
    def of(cls, value):
        """A :class:`HelpEntry` from an entry or a ``(title, description, notes...)`` tuple
        (notes may also be one sequence); None for anything else / empty."""
        if isinstance(value, HelpEntry):
            return value if value.title or value.description else None
        if isinstance(value, (tuple, list)) and value:
            title = value[0]
            description = value[1] if len(value) > 1 else ""
            rest = value[2:]
            notes = rest[0] if len(rest) == 1 and not isinstance(rest[0], str) else rest
            return cls(title, description, notes)
        return None

    def __eq__(self, other):
        return (isinstance(other, HelpEntry)
                and (self.title, self.description, self.notes) == (other.title, other.description, other.notes))

    def __repr__(self):
        return f"HelpEntry({self.title!r}, {self.description!r}, {self.notes!r})"


class HelpCatalog:
    """Help texts by widget key. ``entries``: ``{key or pattern: entry}`` where an entry is
    a :class:`HelpEntry`, a ``(title, description, notes...)`` tuple or a callable
    ``key -> entry`` (texts that depend on the current state / the key's data)."""

    def __init__(self, entries=None, resolvers=()):
        self._exact = {}
        self._patterns = []
        self._resolvers = list(resolvers)
        self.update(entries or {})

    def update(self, entries):
        for key, entry in entries.items():
            if any(c in key for c in '*?['):
                self._patterns.append((key, entry))
            else:
                self._exact[key] = entry

    def add_resolver(self, resolver):
        """``resolver(key)`` -> entry or None, asked after the keys and patterns."""
        self._resolvers.append(resolver)

    def get(self, key):
        """The :class:`HelpEntry` for ``key``, or None."""
        if not key:
            return None
        found = self._exact.get(key)
        if found is None:
            found = next((entry for pattern, entry in self._patterns if fnmatchcase(key, pattern)), None)
        if found is not None:
            if callable(found):
                try:
                    found = found(key)
                except Exception:
                    found = None
            entry = HelpEntry.of(found)
            if entry is not None:
                return entry
        for resolver in self._resolvers:
            try:
                entry = HelpEntry.of(resolver(key))
            except Exception:
                entry = None
            if entry is not None:
                return entry
        return None

    def entry_for(self, widget):
        """The widget's own text (``widget.help``, else its key's), or None."""
        own = getattr(widget, 'help', None)
        if own is not None:
            value = _resolve(own, None)
            if isinstance(value, str):
                return self.get(value)
            entry = HelpEntry.of(value)
            if entry is not None:
                return entry
        return self.get(getattr(widget, 'key', None))

    def lookup(self, widget):
        """``(owner, entry)``: the first of ``widget`` and its ancestors that has a text,
        or ``(None, None)``."""
        while widget is not None:
            entry = self.entry_for(widget)
            if entry is not None:
                return widget, entry
            widget = widget.parent
        return None, None


# ---- layout (pure) ---------------------------------------------------------------------

def _room(frame, bounds, gap):
    bx0, by0, bx1, by1 = bounds
    return {'RIGHT': bx1 - frame.x1 - gap, 'LEFT': frame.x0 - gap - bx0,
            'TOP': by1 - frame.y1 - gap, 'BOTTOM': frame.y0 - gap - by0}


def callout_layout(target, frame, bounds, size, gap):
    """``(side, box)``: where a callout of ``size`` (w, h) explaining ``target`` (a Rect
    inside ``frame``, the widget's window) goes. ``bounds`` (x0, y0, x1, y1): the usable
    region (already shrunk by its margin). Sides are tried nearest to the target first
    (left / right before top / bottom on a tie); the first with room wins, else the one
    with the most room. The box faces the target (level with it beside the frame,
    centered above / below it) and is kept inside ``bounds``."""
    w, h = size
    room = _room(frame, bounds, gap)
    need = {'RIGHT': w, 'LEFT': w, 'TOP': h, 'BOTTOM': h}
    fx = (target.cx - frame.x0) / max(1.0, frame.width)
    fy = (target.cy - frame.y0) / max(1.0, frame.height)
    near = {'RIGHT': 1.0 - fx, 'LEFT': fx, 'TOP': 1.0 - fy + 0.25, 'BOTTOM': fy + 0.25}
    order = sorted(SIDES, key=lambda s: (near[s], SIDES.index(s)))
    fitting = [s for s in order if room[s] >= need[s]]
    side = fitting[0] if fitting else max(order, key=lambda s: room[s] - need[s])
    if side == 'RIGHT':
        x0, y0 = frame.x1 + gap, target.cy - h * 0.5
    elif side == 'LEFT':
        x0, y0 = frame.x0 - gap - w, target.cy - h * 0.5
    elif side == 'TOP':
        x0, y0 = target.cx - w * 0.5, frame.y1 + gap
    else:
        x0, y0 = target.cx - w * 0.5, frame.y0 - gap - h
    x0, y0 = clamp_box(x0, y0, w, h, bounds)
    return side, Rect.from_size(x0, y0, w, h)


def leader_line(side, box, target_point, inset):
    """End of the line on ``box``: on the edge facing the target (``side`` from
    :func:`callout_layout`), level with ``target_point`` where the edge allows (``inset``:
    kept from the box's corners)."""
    tx, ty = target_point

    def along(v, lo, hi):
        lo, hi = lo + inset, hi - inset
        return (lo + hi) * 0.5 if lo > hi else max(lo, min(hi, v))
    if side == 'RIGHT':
        return box.x0, along(ty, box.y0, box.y1)
    if side == 'LEFT':
        return box.x1, along(ty, box.y0, box.y1)
    if side == 'TOP':
        return along(tx, box.x0, box.x1), box.y0
    return along(tx, box.x0, box.x1), box.y1


def target_point(widget, toward):
    """Where the line meets ``widget``: the middle of a ring segment (``middle()``),
    else the point of its rect nearest to ``toward``."""
    middle = getattr(widget, 'middle', None)
    if callable(middle):
        try:
            return middle()
        except Exception:
            pass
    r = widget.rect
    return max(r.x0, min(r.x1, toward[0])), max(r.y0, min(r.y1, toward[1]))


def wrap_text(text, width, measure):
    """``text`` broken into lines no wider than ``width`` (``measure(s)`` -> width; a
    single word wider than that gets a line of its own). Explicit newlines are kept."""
    lines = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word
            if not line or measure(candidate) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


# ---- drawing -----------------------------------------------------------------------------

class Callout:
    """The callout's look (unscaled px) and drawing. ``layout_text`` / ``measure`` are
    pure given a ``text_width(text, size)`` function."""

    TITLE_SIZE = 13.0
    TEXT_SIZE = 11.0
    NOTE_SIZE = 10.0
    WIDTH = 250.0            # text width
    PAD = 9.0
    LINE_GAP = 1.3           # line height / font size
    PARA_GAP = 5.0           # between title, description and notes
    NOTE_BULLET = "• "
    ROUND = 7.0
    GAP = 26.0               # between the window and the box (the line runs across)
    DOT = 3.0                # the dot on the widget

    def __init__(self, theme, text_width):
        self.theme = theme
        self.text_width = text_width

    def layout_text(self, entry):
        """``[(text, size, style)]`` rows, ``style`` 'title' / 'text' / 'note' / 'gap'."""
        px = self.theme.px
        width = px(self.WIDTH)
        rows = []

        def add(text, size, style, indent=""):
            measure = lambda s: self.text_width(s, px(size))
            for i, line in enumerate(wrap_text(text, width - self.text_width(indent, px(size)), measure)):
                rows.append(((indent if i == 0 else " " * len(indent)) + line if indent else line, size, style))
        if entry.title:
            add(entry.title, self.TITLE_SIZE, 'title')
        if entry.description:
            if rows:
                rows.append(("", self.PARA_GAP, 'gap'))
            add(entry.description, self.TEXT_SIZE, 'text')
        if entry.notes:
            rows.append(("", self.PARA_GAP, 'gap'))
            for note in entry.notes:
                add(note, self.NOTE_SIZE, 'note', self.NOTE_BULLET)
        return rows

    def row_height(self, size, style):
        px = self.theme.px
        return px(size) if style == 'gap' else px(size) * self.LINE_GAP

    def measure(self, rows):
        px = self.theme.px
        pad = px(self.PAD)
        widest = max((self.text_width(t, px(s)) * (1.03 if st == 'title' else 1.0)
                      for t, s, st in rows if st != 'gap'), default=0.0)
        height = sum(self.row_height(s, st) for _t, s, st in rows)
        return widest + pad * 2.0, height + pad * 2.0

    def draw(self, entry, widget, frame, bounds, alpha=1.0, tint=None):
        """Draw the callout for ``widget`` (inside ``frame``). Returns the box."""
        from . import draw
        from .form import text_left
        theme = self.theme
        px = theme.px
        rows = self.layout_text(entry)
        size = self.measure(rows)
        side, box = callout_layout(widget.rect, frame, bounds, size, px(self.GAP))
        start = target_point(widget, (box.cx, box.cy))
        end = leader_line(side, box, start, px(self.ROUND) + px(2.0))
        accent = tint or theme.accent
        line_color = with_alpha(accent, 0.9 * alpha)
        draw.polyline([start, end], with_alpha((0.0, 0.0, 0.0, 1.0), 0.35 * alpha), px(3.5))
        draw.polyline([start, end], line_color, px(1.5))
        draw.circle(start[0], start[1], px(self.DOT) + px(1.5), with_alpha((0.0, 0.0, 0.0, 1.0), 0.45 * alpha))
        draw.circle(start[0], start[1], px(self.DOT), line_color)
        fill = with_alpha(theme.surface_dark, max(0.0, min(1.0, 0.96 * alpha)))
        draw.rounded_rect(box, px(self.ROUND), fill)
        draw.rounded_rect_outline(box, px(self.ROUND), with_alpha(accent, 0.8 * alpha), width=px(1.2))
        draw.circle(end[0], end[1], px(2.0), line_color)
        pad = px(self.PAD)
        x, y = box.x0 + pad, box.y1 - pad
        for text, s, style in rows:
            h = self.row_height(s, style)
            if style != 'gap' and text:
                cy = y - h * 0.5
                if style == 'title':
                    color = with_alpha(theme.text, alpha)
                    # Bold: the text twice, a fraction of a pixel apart.
                    text_left(text, x, cy, px(s), color, theme.font_id)
                    text_left(text, x + max(0.6, px(0.55)), cy, px(s), color, theme.font_id)
                elif style == 'note':
                    text_left(text, x, cy, px(s), with_alpha(theme.text_muted, 0.95 * alpha), theme.font_id)
                else:
                    text_left(text, x, cy, px(s), with_alpha(theme.text, 0.92 * alpha), theme.font_id)
            y -= h
        return box
