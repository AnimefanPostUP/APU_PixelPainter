"""Ways to look at the backup saves (stdlib only, no Blender): the Backup window's tabs
*Current* (the textures of the current object), *All* and *By Day* (one sub tab per day).

* :func:`day_of` / :func:`days` / :func:`day_label` -- the local calendar day a save was
  written on, the days that have saves (newest first), and a short name for one.
* :func:`row_matches` / :func:`matching_rows` -- the rows of a save (``bundle.group``)
  that belong to a set of images, by name or by uid (a renamed texture still matches; a
  texture with layers matches by its composite).
"""

import time

from . import bundle as bundle_mod


def day_of(save):
    """``'YYYY-MM-DD'`` (local time) the save was written on."""
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(save.get('timestamp'))))
    except (TypeError, ValueError, OverflowError):
        return str(save.get('created', ""))[:10] or "?"


def days(saves):
    """The days that have saves, newest first (``saves`` newest first, as the store lists them)."""
    out = []
    for save in saves:
        day = day_of(save)
        if day not in out:
            out.append(day)
    return sorted(out, reverse=True)


def on_day(saves, day):
    return [s for s in saves if day_of(s) == day]


def day_label(day, today=None):
    """``'Today'``, ``'Yesterday'`` or ``'Nov 27'`` (``today``: ``'YYYY-MM-DD'``, default now)."""
    now = time.time()
    today = today or time.strftime("%Y-%m-%d", time.localtime(now))
    if day == today:
        return "Today"
    try:
        t = time.strptime(day, "%Y-%m-%d")
        yesterday = time.strftime("%Y-%m-%d", time.localtime(time.mktime(time.strptime(today, "%Y-%m-%d")) - 43200))
    except ValueError:
        return day
    if day == yesterday:
        return "Yesterday"
    return time.strftime("%b %d", t).replace(" 0", " ")


def _row_uids(row):
    if row['kind'] == 'bundle':
        return {row.get('uid'), (row.get('composite') or {}).get('image_uid')} - {None, ""}
    return {(row.get('entry') or {}).get('image_uid')} - {None, ""}


def row_matches(row, names, uids):
    """``row`` belongs to one of the images named ``names`` / carrying ``uids``."""
    return row.get('name') in names or bool(_row_uids(row) & set(uids))


def matching_rows(save, names, uids):
    """The rows of ``save`` that belong to the images ``names`` / ``uids``."""
    return [r for r in bundle_mod.group(save.get('images', [])) if row_matches(r, names, uids)]
