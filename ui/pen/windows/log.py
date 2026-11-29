"""The Log window and the log button (``model/message_log.py``), made to be used by any
window: a window shows a :class:`LogButton` for its *channel* (the Layers window: the
``layers`` log) in its title plate; the button opens the one shared Log window
(``'log'``) on that channel (state ``pen_log_channel``).

* **Log button**: the log glyph with a dot in its corner -- blinks orange twice in two
  seconds on a warning, then stays orange; red on an error. Opening the log (or having it
  open on that channel) clears the dot until the next warning / error.
* **Log window**: the channel's messages, newest first (``ROWS`` at a time, paged): per
  message a colored dot (gray info, orange warning, red error), the time, the level and how
  often it came (``x3``), and the text (two lines). *Clear* empties the log (asks first).

Another window gets a log by adding ``LogButton(bar, '<channel>')`` (``bar.py``: the
window's builder entry names the channel) and writing to ``message_log.get('<channel>')``.
"""

import time

from ...kit import Column, Row, TextBlock, Widget
from ...kit import anim, draw
from ...kit.form import text_left
from ...kit.theme import with_alpha
from ....model import message_log
from ..style import DangerButton, PenButton, PlainGroup
from .frame import CornerButton

PAGE_WIDTH = 300.0
INNER = PAGE_WIDTH - 20.0
ROWS = 8
ROW_H = 30.0
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
MUTED = (1.0, 1.0, 1.0, 0.55)
LEVEL_COLORS = {
    message_log.INFO: (0.62, 0.62, 0.62, 1.0),
    message_log.WARNING: (1.0, 0.62, 0.15, 1.0),     # orange
    message_log.ERROR: (0.95, 0.24, 0.20, 1.0),      # red
}
LEVEL_NAMES = {message_log.INFO: "Info", message_log.WARNING: "Warning", message_log.ERROR: "Error"}
TEXT_CHARS = 52          # per text line of a message (two lines)
DEFAULT_CHANNEL = 'layers'


def _redraw_on_message(_log):
    """A new message: draw again (a blink starts even when nothing else is drawn)."""
    anim.request_frame()


if _redraw_on_message not in message_log.listeners:
    message_log.listeners.append(_redraw_on_message)


def _lines(text, chars, count=2):
    """``text`` in at most ``count`` lines of ``chars`` (word wrapped; the last cut with …)."""
    words = str(text).split()
    lines, line, i = [], "", 0
    while i < len(words) and len(lines) < count:
        candidate = f"{line} {words[i]}" if line else words[i]
        if len(candidate) <= chars:
            line, i = candidate, i + 1
            continue
        if not line:                       # one word longer than a line (a path): it goes on
            line, words[i] = words[i][:chars], words[i][chars:]
        lines.append(line)
        line = ""
    if line and len(lines) < count:
        lines.append(line)
    if i < len(words) and lines:           # more than fits: the last line ends with …
        lines[-1] = lines[-1][:chars - 1] + "…"
    return lines or [""]


def draw_dot(cx, cy, r, level, alpha):
    color = LEVEL_COLORS.get(level, LEVEL_COLORS[message_log.INFO])
    draw.circle(cx, cy, r, with_alpha(color, alpha))
    draw.circle_outline(cx, cy, r, with_alpha((0.0, 0.0, 0.0, 1.0), 0.55 * alpha), width=max(1.0, r * 0.3))


class LogButton(CornerButton):
    """A window's log button (the corner button left of its X): opens the Log window on
    ``channel``; a dot shows unread warnings (blinking, then orange) / errors (red)."""

    def __init__(self, bar, channel, **kwargs):
        kwargs.setdefault('key', f"{channel.upper()}_LOG")
        super().__init__('LOG', selected=lambda: bar.log_window_shows(channel),
                         on_click=lambda: bar.open_log(channel), **kwargs)
        self.channel = channel

    def draw_self(self, dc):
        super().draw_self(dc)
        level, lit, animating = message_log.get(self.channel).indicator()
        if animating:
            anim.request_frame()
        if level is None or not lit:
            return
        r = self.rect.width * 0.5
        dot = max(2.0, r * 0.42)
        draw_dot(self.rect.cx + r * 0.72, self.rect.cy + r * 0.72, dot, level, dc.alpha)


class _EntryRow(Widget):
    """One message of the shown page (``entry()`` -> the entry or None)."""

    blocks_pointer = True

    def __init__(self, entry, **kwargs):
        super().__init__(**kwargs)
        self.entry = entry

    def measure(self, theme):
        return theme.px(INNER), theme.px(ROW_H)

    def draw_self(self, dc):
        entry = self.entry()
        if entry is None:
            return
        theme, r, alpha = dc.theme, self.rect, dc.alpha
        dot = theme.px(4.0)
        top = r.y1 - theme.px(7.0)
        draw_dot(r.x0 + dot + theme.px(2.0), top, dot, entry.level, alpha)
        x = r.x0 + dot * 2.0 + theme.px(8.0)
        head = f"{time.strftime('%H:%M:%S', time.localtime(entry.time))}  {LEVEL_NAMES.get(entry.level, '')}"
        if entry.count > 1:
            head += f"  x{entry.count}"
        size = theme.px(8.0)
        text_left(head, x, top, size, with_alpha(MUTED, alpha), theme.font_id)
        line_h = theme.px(9.5)
        for i, line in enumerate(_lines(entry.text, TEXT_CHARS, 2)):
            text_left(line, x, top - line_h * (i + 1), theme.px(8.5), with_alpha(TEXT_COLOR, alpha), theme.font_id)


class _Seen(Column):
    """The window's body: while it is drawn, the shown channel counts as read."""

    def __init__(self, children, menu, **kwargs):
        super().__init__(children, **kwargs)
        self.menu = menu

    def draw(self, dc):
        if self.visible:
            self.menu.log().mark_read()
        super().draw(dc)


class LogMenu:
    """Builds the Log window's body (``self.content``) for a :class:`ui.pen.bar.PenBar`."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        rows = [_EntryRow(lambda k=k: self._entry(k), key='LOG_ENTRY') for k in range(ROWS)]
        half = (INNER - 2 * 6.0 - 90.0) * 0.5
        pager = Row([
            PenButton("Newer", layout='row', size=(half, 26.0), key='LOG_PREV',
                      enabled=lambda: self._page() > 0, on_click=lambda: self.turn(-1)),
            PenButton("Older", layout='row', size=(half, 26.0), key='LOG_NEXT',
                      enabled=lambda: self._page() < self.pages() - 1, on_click=lambda: self.turn(1)),
            DangerButton("Clear", layout='row', size=(90.0, 26.0), key='LOG_CLEAR', on_click=self.clear),
        ], gap=6.0)
        messages = PlainGroup(self._title, Column([
            TextBlock(lambda: [self._summary()], size=9.0, width=INNER, color=TEXT_COLOR),
            *rows, pager], gap=4.0), width=PAGE_WIDTH)
        self.content = _Seen([messages], self, gap=8.0)

    # ---- the channel ---------------------------------------------------------------

    def channel(self):
        return self.a.get_state('pen_log_channel') or DEFAULT_CHANNEL

    def log(self):
        return message_log.get(self.channel())

    def _title(self):
        return f"{self.log().title}: messages"

    def _summary(self):
        log = self.log()
        if not log.entries:
            return "No messages yet."
        counts = log.counts()
        parts = [f"{counts[level]} {LEVEL_NAMES[level].lower()}{'s' if counts[level] != 1 else ''}"
                 for level in (message_log.ERROR, message_log.WARNING, message_log.INFO) if counts[level]]
        return f"Newest first -- " + ", ".join(parts)

    # ---- pages ---------------------------------------------------------------------

    def pages(self):
        return max(1, (len(self.log().entries) + ROWS - 1) // ROWS)

    def _page(self):
        return max(0, min(self.pages() - 1, int(self.a.get_state('pen_log_page') or 0)))

    def turn(self, step):
        self.a.set_state('pen_log_page', max(0, min(self.pages() - 1, self._page() + step)))

    def _entry(self, k):
        entries = self.log().newest_first()
        i = self._page() * ROWS + k
        return entries[i] if i < len(entries) else None

    # ---- actions -------------------------------------------------------------------

    def clear(self):
        log = self.log()
        if not log.entries:
            return
        self.bar.confirm([f"Clear the {log.title} log", f"({len(log.entries)} messages)?"], self._clear, "Clear")

    def _clear(self):
        self.log().clear()
        self.a.set_state('pen_log_page', 0)
