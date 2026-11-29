"""Message logs (pure, no bpy): the messages a part of the add-on reports -- the layers'
status line today, other windows later -- kept per *channel*, with an unread indicator
for the log button that opens them (``ui/pen/windows/log.py``).

* :func:`get` ``(channel, title)`` -- the channel's :class:`MessageLog` (made on first use).
* :meth:`MessageLog.add` ``(level, text)`` -- ``INFO``, ``WARNING`` or ``ERROR``. The
  same text again right after (``REPEAT_WINDOW``) counts up the last entry instead of
  adding one (a stroke refused on every dab).
* **Indicator** (:meth:`MessageLog.indicator`): a warning makes the button's dot blink
  orange ``BLINKS`` times during ``BLINK_TIME`` seconds, then stay orange; an error turns
  it red (and stays red until read -- a later warning does not cover it). Infos leave it
  as it is. :meth:`MessageLog.mark_read` (the log was opened / is shown) clears it until
  the next warning / error.
* ``listeners``: called with the log after every :meth:`MessageLog.add` (the UI asks for
  a redraw, so a blink starts even when nothing else draws).
"""

import collections
import time

INFO, WARNING, ERROR = 'INFO', 'WARNING', 'ERROR'
LEVELS = (INFO, WARNING, ERROR)
MAX_ENTRIES = 200
REPEAT_WINDOW = 3.0      # seconds: the same message again counts up the last entry
BLINK_TIME = 2.0         # seconds a warning blinks ...
BLINKS = 2               # ... this many times, then the dot stays on

listeners = []


class Entry:
    __slots__ = ('time', 'level', 'text', 'count', 'mono')

    def __init__(self, level, text, wall, mono):
        self.level = level
        self.text = text
        self.time = wall          # wall clock (shown)
        self.mono = mono          # monotonic (repeats)
        self.count = 1


class MessageLog:
    def __init__(self, channel, title="", max_entries=MAX_ENTRIES):
        self.channel = channel
        self.title = title or channel.title()
        self.entries = collections.deque(maxlen=max_entries)   # oldest first
        self.unread = None          # None, WARNING or ERROR: what the dot shows
        self.blink_start = None     # monotonic time the last warning arrived
        self.version = 0            # +1 on every change (views redraw)

    def add(self, level, text, now=None, wall=None):
        """Log ``text`` at ``level``; returns its entry."""
        level = level if level in LEVELS else INFO
        text = str(text or "")
        now = time.monotonic() if now is None else now
        wall = time.time() if wall is None else wall
        last = self.entries[-1] if self.entries else None
        if last is not None and last.text == text and last.level == level and now - last.mono <= REPEAT_WINDOW:
            last.count += 1
            last.time, last.mono = wall, now
            entry = last
        else:
            entry = Entry(level, text, wall, now)
            self.entries.append(entry)
        if level == ERROR:
            self.unread = ERROR
        elif level == WARNING and self.unread != ERROR:
            self.unread = WARNING
            self.blink_start = now
        self.version += 1
        for listener in list(listeners):
            try:
                listener(self)
            except Exception:
                pass
        return entry

    def info(self, text):
        return self.add(INFO, text)

    def warning(self, text):
        return self.add(WARNING, text)

    def error(self, text):
        return self.add(ERROR, text)

    def indicator(self, now=None):
        """``(level, lit, animating)``: the dot's color (None: no dot, WARNING: orange,
        ERROR: red), whether it is drawn right now (off between blinks) and whether it
        still changes (the caller keeps redrawing)."""
        if self.unread == ERROR:
            return ERROR, True, False
        if self.unread == WARNING:
            now = time.monotonic() if now is None else now
            t = now - (self.blink_start if self.blink_start is not None else now)
            if 0.0 <= t < BLINK_TIME:
                period = BLINK_TIME / BLINKS
                return WARNING, (t % period) < period * 0.5, True
            return WARNING, True, False
        return None, False, False

    def mark_read(self):
        if self.unread is not None:
            self.unread = None
            self.blink_start = None
            self.version += 1

    def clear(self):
        """Forget every message (and the indicator)."""
        self.entries.clear()
        self.unread = None
        self.blink_start = None
        self.version += 1

    def newest_first(self):
        return list(reversed(self.entries))

    def counts(self):
        """``{level: number of entries}``."""
        out = {level: 0 for level in LEVELS}
        for entry in self.entries:
            out[entry.level] += 1
        return out


_logs = {}


def get(channel, title=""):
    """The log of ``channel`` (made on first use; ``title`` names it in the Log window)."""
    log = _logs.get(channel)
    if log is None:
        log = _logs[channel] = MessageLog(channel, title)
    elif title and log.title != title:
        log.title = title
    return log


def channels():
    return list(_logs)
