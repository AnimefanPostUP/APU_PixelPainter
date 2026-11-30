"""The Backup window (Windows ring > outer ring > *Backup*): the texture backup
(``backup/``).

Three section tabs on top (session state ``pen_backup_section``) show one part at a time:
*Actions* (the backup program), *Backups* (Show, Backups, Images) and *Settings* (Options).

* *Backup program*: switch the helper process on / off (``pixel_painter_backup_enabled``),
  its status (textures and MB held in RAM, last sync), *Sync now* (send changed textures
  to its RAM) and *Backup now* (also write a ``manual`` save to disk).
* *Show* (tabs, session state ``pen_backup_tab``): *Current* -- only saves holding
  textures of the current object (``backup.service.current_images``: the active object's
  material images and the open images), and only those textures in *Images*; a save's
  *Restore* restores just them. *All* -- every save (the default). *By Day* -- a row of
  sub tabs, one per day that has saves (``backup/views.py``, ``pen_backup_day``), shows
  that day's saves.
* *Backups*: the saves the tab shows, from the saves in the cache (newest first, up to ``pixel_painter_backup_keep``,
  1..5), each written when a Blender session with unsaved textures closed or crashed
  (``auto``: written while it ran, every ``pixel_painter_backup_autosave`` minutes):
  *Images* lists its textures below, *Restore* restores all of them, the bin deletes it.
* *Images*: the chosen save's textures, each with its own *Restore*; a texture with
  layers is one row ("+ 3 layers") and restores with its layers (``backup/bundle.py``);
  *As copy* (``pixel_painter_backup_restore_copy``) always restores into new images.
* *Options*: backups kept, delete after (days, 0 = never), the sync interval of all
  textures and the faster one of the image being worked on (0 = off), the auto save to
  disk (minutes, 0 = only on close / crash); *Clear
  cache* (after a confirmation), *Open folder*.
"""

import time

import bpy

from ...kit import Column, Row, Slider, TextBlock
from ....backup import bundle as bundle_mod
from ..style import DangerButton, PenButton, PlainGroup
from ..icons.palettes import library_arrow, paint_trash
from ..icons.windows import paint_backup
from ....backup import store as backup_store
from ....backup import views
from ....model.text import fit, plural
from .parts import Pager

SECTIONS = (('ACTIONS', "Actions"), ('BACKUPS', "Backups"), ('SETTINGS', "Settings"))
SECTION_IDS = tuple(s for s, _label in SECTIONS)
DEFAULT_SECTION = 'ACTIONS'
TABS = (('CURRENT', "Current"), ('ALL', "All"), ('DAY', "By Day"))
TAB_IDS = tuple(t for t, _label in TABS)
DEFAULT_TAB = 'ALL'
CURRENT_TTL = 0.5        # seconds the current object's images are reused (many lambdas ask per frame)
PAGE_WIDTH = 300.0
IMAGES_PER_PAGE = 4
ROW_H = 22.0
TEXT_COLOR = (1.0, 1.0, 1.0, 0.9)
REASONS = {'crash': "crashed", 'closed': "closed", 'manual': "manual", 'auto': "auto"}
DEFAULT_STATUS = "Backups are written every few minutes and when Blender closes / crashes."
HELP = ("Keeps unsaved textures in RAM; writes them to disk every few",
        "minutes and when Blender closes / crashes. Sync: to RAM; Backup: to disk.")


def _when(save):
    try:
        return time.strftime("%b %d  %H:%M", time.localtime(float(save.get('timestamp', 0.0))))
    except (TypeError, ValueError, OverflowError):
        return save.get('created', "?")


def _megabytes(n):
    return f"{(n or 0) / (1024.0 * 1024.0):.1f} MB"


class _FirstN(Row):
    """A row that shows only its first ``count()`` children (the day sub tabs)."""

    def __init__(self, children, count, gap=4.0):
        super().__init__(children, gap=gap)
        self.count = count

    def measure(self, theme):
        n = max(1, int(self.count()))
        for i, child in enumerate(self.children):
            child.visible = i < n
        return super().measure(theme)


class BackupMenu:
    """Builds the Backup window's body (``self.content``) for a :class:`ui.pen.bar.PenBar`."""

    def __init__(self, bar):
        self.bar = bar
        self.a = a = bar.actions
        self.pager = Pager(a, 'pen_backup_page', IMAGES_PER_PAGE, lambda: len(self._images()[1]))

        # ---- the program ----
        run = PenButton("Run backup program", painter=paint_backup, layout='row', size=(PAGE_WIDTH - 20.0, 28.0),
                        key='BACKUP_RUN', selected=lambda: bool(a.wm_get('backup_enabled', False)),
                        on_click=a.toggle_backup)
        running = lambda: a.backup_status()['running']
        half = (PAGE_WIDTH - 26.0) * 0.5
        sync = PenButton("Sync now", layout='row', size=(half, 28.0), key='BACKUP_SYNC',
                         enabled=running, on_click=a.backup_sync)          # into the program's RAM
        now = PenButton("Backup now", layout='row', size=(half, 28.0), key='BACKUP_NOW',
                        enabled=running, on_click=a.backup_now)            # a 'manual' save on disk
        program = PlainGroup("Backup program", Column([
            run,
            Row([sync, now], gap=6.0),
            TextBlock(self._program_lines, size=9.0, width=PAGE_WIDTH - 20.0, color=TEXT_COLOR),
            TextBlock(list(HELP), size=8.5, width=PAGE_WIDTH - 20.0),
        ], gap=6.0), painter=paint_backup, width=PAGE_WIDTH)

        # ---- tabs: which saves / images to show ----
        tab_w = (PAGE_WIDTH - 20.0 - 12.0) / 3.0
        tab_buttons = [PenButton(label, layout='row', size=(tab_w, 28.0), key=f'BACKUP_TAB_{tab_id}',
                                 selected=lambda t=tab_id: self.tab() == t,
                                 on_click=lambda t=tab_id: self.select_tab(t))
                       for tab_id, label in TABS]
        day_w = (PAGE_WIDTH - 20.0 - 4.0 * (backup_store.MAX_KEEP - 1)) / backup_store.MAX_KEEP
        day_buttons = [PenButton(lambda k=k: self._day_label(k), layout='row', size=(day_w, 24.0),
                                 key=f'BACKUP_DAY_{k}', enabled=lambda k=k: self._day_at(k) is not None,
                                 selected=lambda k=k: self._day_at(k) is not None and self._day_at(k) == self.day(),
                                 on_click=lambda k=k: self.select_day(self._day_at(k)))
                       for k in range(backup_store.MAX_KEEP)]
        day_row = _FirstN(day_buttons, lambda: len(self._days()))
        day_row.visible = lambda: self.tab() == 'DAY'      # the window lays out again on a tab change
        show = PlainGroup("Show", Column([
            Row(tab_buttons, gap=6.0),
            day_row,
            TextBlock(lambda: [fit(self._tab_line(), 58)], size=9.0, width=PAGE_WIDTH - 20.0, color=TEXT_COLOR),
        ], gap=6.0), width=PAGE_WIDTH)

        # ---- the saves ----
        saves = PlainGroup(self._saves_title,
                           Column([self._save_row(k) for k in range(backup_store.MAX_KEEP)], gap=4.0),
                           width=PAGE_WIDTH)

        # ---- the chosen save's images ----
        pager = Row([
            PenButton("", painter=library_arrow(-1), layout='icon', size=(28.0, 24.0), key='BACKUP_PREV',
                      on_click=lambda: self.pager.turn(-1)),
            TextBlock(lambda: [f"{self.pager.page() + 1} / {self.pager.pages()}"], size=9.5, color=TEXT_COLOR),
            PenButton("", painter=library_arrow(1), layout='icon', size=(28.0, 24.0), key='BACKUP_NEXT',
                      on_click=lambda: self.pager.turn(1)),
            PenButton("Restore as copy", layout='row', size=(130.0, 24.0), key='BACKUP_AS_COPY',
                      selected=lambda: bool(a.wm_get('backup_restore_copy', False)),
                      on_click=lambda: a.wm_set('backup_restore_copy', not a.wm_get('backup_restore_copy', False))),
        ], gap=8.0)
        images = PlainGroup(self._images_title,
                            Column([self._image_row(k) for k in range(IMAGES_PER_PAGE)] + [pager], gap=4.0),
                            width=PAGE_WIDTH)

        # ---- options ----
        def int_slider(prop, label, lo, hi, fmt, default):
            return Slider(label, lambda: a.wm_get(prop, default) or 0,
                          lambda v: a.wm_set(prop, int(round(v))), value_range=(lo, hi), step=1, fmt=fmt,
                          size=(PAGE_WIDTH - 20.0, 24.0), corner=12.0)

        keep = int_slider('backup_keep', "Keep backups", 1, backup_store.MAX_KEEP,
                          lambda v: f"{int(round(v))}", 3)
        days = int_slider('backup_days', "Delete after", 0, 60,
                          lambda v: "never" if v < 0.5 else f"{int(round(v))} days", 7)
        interval = int_slider('backup_interval', "Sync all every", 5, 300, lambda v: f"{int(round(v))} s", 30)
        active = int_slider('backup_active_interval', "Sync active image every", 0, 60,
                            lambda v: "off" if v < 0.5 else f"{int(round(v))} s", 5)
        autosave = int_slider('backup_autosave', "Write to disk every", 0, 30,
                              lambda v: "on close only" if v < 0.5 else f"{int(round(v))} min", 5)
        clear = DangerButton("Clear cache", painter=paint_trash, layout='row', size=(130.0, 28.0),
                             key='BACKUP_CLEAR', on_click=self.clear)
        folder = PenButton("Open folder", layout='row', size=(130.0, 28.0), key='BACKUP_FOLDER',
                           on_click=self.open_folder)
        options = PlainGroup("Options", Column([keep, days, interval, active, autosave, Row([clear, folder], gap=6.0)], gap=6.0),
                             width=PAGE_WIDTH)

        status = TextBlock(lambda: [fit(a.get_state('pen_backup_status') or DEFAULT_STATUS, 58)],
                           size=9.0, width=PAGE_WIDTH)

        # ---- sections: Actions / Backups / Settings (one shown at a time) ----
        section_w = (PAGE_WIDTH - 12.0) / 3.0
        section_buttons = Row([PenButton(label, layout='row', size=(section_w, 28.0), key=f'BACKUP_SECTION_{sid}',
                                         selected=lambda s=sid: self.section() == s,
                                         on_click=lambda s=sid: self.select_section(s))
                               for sid, label in SECTIONS], gap=6.0)
        for widget, sid in ((program, 'ACTIONS'), (show, 'BACKUPS'), (saves, 'BACKUPS'),
                            (images, 'BACKUPS'), (options, 'SETTINGS')):
            widget.visible = lambda s=sid: self.section() == s

        self._current_cache = (-1.0, ("", set(), set()))
        self._memos = {}       # name -> (key, value): see _memo
        self.content = Column([section_buttons, program, show, saves, images, options, status], gap=8.0)

    # ---- sections ----------------------------------------------------------------------

    def section(self):
        section = self.a.get_state('pen_backup_section') or DEFAULT_SECTION
        return section if section in SECTION_IDS else DEFAULT_SECTION

    def select_section(self, section_id):
        self.a.set_state('pen_backup_section', section_id)
        self.bar._relayout()               # the window's height changes

    # ---- program ---------------------------------------------------------------------

    def _program_lines(self):
        a = self.a
        st = a.backup_status()
        if st['running']:
            clock = lambda t: time.strftime("%H:%M:%S", time.localtime(t)) if t else "pending"
            layered = f" ({st['bundles']} with layers)" if st.get('bundles') else ""
            return [fit(f"Running (pid {st['pid']}): {st['images']} image(s){layered}, {_megabytes(st['bytes'])}", 58),
                    f"Last sync: all {clock(st['last_sync'])}, active {clock(st['last_active'])}"]
        if a.wm_get('backup_enabled', False):
            return [fit(st['error'] or "Starting...", 58), ""]
        return ["Off: textures are not backed up.", fit(st['error'], 58) if st['error'] else ""]

    # ---- tabs ------------------------------------------------------------------------

    def tab(self):
        tab = self.a.get_state('pen_backup_tab') or DEFAULT_TAB
        return tab if tab in TAB_IDS else DEFAULT_TAB

    def select_tab(self, tab_id):
        self.a.set_state('pen_backup_tab', tab_id)
        self.pager.reset()
        self._current_cache = (-1.0, self._current_cache[1])
        self.bar._relayout()               # the day row comes / goes

    def _days(self):
        return views.days(self.a.backup_saves())

    def _day_at(self, k):
        days = self._days()
        return days[k] if k < len(days) else None

    def _day_label(self, k):
        day = self._day_at(k)
        return views.day_label(day) if day else ""

    def day(self):
        """The chosen day of *By Day* (the newest day when none / a gone one is chosen)."""
        days = self._days()
        chosen = self.a.get_state('pen_backup_day')
        return chosen if chosen in days else (days[0] if days else None)

    def select_day(self, day):
        if day:
            self.a.set_state('pen_backup_day', day)
            self.pager.reset()

    def _current(self):
        """``(name, image names, uids)`` of the current object (reused for ``CURRENT_TTL``)."""
        now = time.monotonic()
        stamp, value = self._current_cache
        if now - stamp < CURRENT_TTL:
            return value
        try:
            from ....backup.service import current_images
            from ....layers import service as layers
            name, images = current_images()
            value = (name, {img.name for img in images},
                     {u for u in (layers.uid_of(img) for img in images) if u})
        except Exception:
            value = ("", set(), set())
        self._current_cache = (now, value)
        return value

    def _memo(self, name, key, compute):
        """``compute()`` once per ``key`` (the window's lines and buttons ask for the same
        lists dozens of times per frame)."""
        hit = self._memos.get(name)
        if hit is not None and hit[0] == key:
            return hit[1]
        value = compute()
        self._memos[name] = (key, value)
        return value

    def _view_key(self):
        """What the shown lists depend on: the saves (re-read lists are new objects), the
        tab, the chosen day / save and, on *Current*, the current object's textures."""
        saves = self.a.backup_saves()
        tab = self.tab()
        current = id(self._current()[1]) if tab == 'CURRENT' else None
        return (id(saves), len(saves), tab, self.a.get_state('pen_backup_day'),
                self.a.get_state('pen_backup_save'), current)

    def _saves(self):
        """The saves the chosen tab shows, newest first."""
        return self._memo('saves', self._view_key(), self._compute_saves)

    def _compute_saves(self):
        saves = self.a.backup_saves()
        tab = self.tab()
        if tab == 'DAY':
            day = self.day()
            return views.on_day(saves, day) if day else []
        if tab == 'CURRENT':
            _name, names, uids = self._current()
            return [s for s in saves if views.matching_rows(s, names, uids)]
        return saves

    def _rows(self, save):
        """The rows of ``save`` the chosen tab shows (*Current*: the object's textures)."""
        if save is None:
            return []
        return self._memo(f"rows {save.get('id')}", self._view_key(), lambda: self._compute_rows(save))

    def _compute_rows(self, save):
        if self.tab() == 'CURRENT':
            _name, names, uids = self._current()
            return views.matching_rows(save, names, uids)
        return bundle_mod.group(save.get('images', []))

    def _selected(self):
        """The save whose images are listed: the chosen one when the tab shows it, else the
        tab's newest."""
        saves = self._saves()
        chosen = self.a.get_state('pen_backup_save')
        return next((s for s in saves if s['id'] == chosen), saves[0] if saves else None)

    def _tab_line(self):
        tab = self.tab()
        saves = self._saves()
        if tab == 'CURRENT':
            name, names, _uids = self._current()
            if not names:
                return "No active object or open image: see All."
            label = f"'{name}'" if name else "the open images"
            if not saves:
                return f"No backups of {label}'s textures: see All."
            return f"{label}: {plural(len(names), 'texture')}, in {plural(len(saves), 'backup')}"
        if tab == 'DAY':
            day = self.day()
            if day is None:
                return "No backups yet."
            return f"{views.day_label(day)} ({day}): {plural(len(saves), 'backup')}"
        return f"Every backup, newest first ({len(saves)})"

    def _saves_title(self):
        tab, n = self.tab(), len(self._saves())
        if tab == 'CURRENT':
            return f"Backups of the current object ({n})"
        if tab == 'DAY':
            day = self.day()
            return f"Backups of {views.day_label(day)} ({n})" if day else "Backups (none yet)"
        return f"Backups ({n} of {self.a.wm_get('backup_keep', 3)} kept)"

    # ---- saves -----------------------------------------------------------------------

    def _save(self, k):
        saves = self._saves()
        return saves[k] if k < len(saves) else None

    def _save_lines(self, k):
        save = self._save(k)
        if save is None:
            return ["", ""]
        reason = REASONS.get(save.get('reason'), save.get('reason', "?"))
        blend = bpy.path.basename(save.get('blend') or "") or "(unsaved file)"
        n = len(bundle_mod.group(save.get('images', [])))
        count = f"{len(self._rows(save))} of {n}" if self.tab() == 'CURRENT' else f"{n}"
        return [f"{_when(save)}  {reason}", fit(f"{count} tex, {_megabytes(save.get('size'))}  {blend}", 30)]

    def _save_row(self, k):
        a = self.a
        filled = lambda: self._save(k) is not None
        text = TextBlock(lambda: self._save_lines(k), size=8.5, width=146.0, color=TEXT_COLOR, line_gap=1.25)

        def chosen():
            save, sel = self._save(k), self._selected()
            return save is not None and sel is not None and save['id'] == sel['id']

        show = PenButton("Images", layout='row', size=(52.0, ROW_H), key=f'BACKUP_SHOW_{k}', enabled=filled,
                         selected=chosen, on_click=lambda: filled() and a.select_backup(self._save(k)['id']))
        restore = PenButton("Restore", layout='row', size=(56.0, ROW_H), key=f'BACKUP_RESTORE_{k}',
                            enabled=filled, on_click=lambda: self.restore_save(k))
        delete = PenButton("", painter=paint_trash, layout='icon', size=(26.0, ROW_H), key=f'BACKUP_DELETE_{k}',
                           enabled=filled, on_click=lambda: self.delete_save(k))
        return Row([text, show, restore, delete], gap=4.0)

    def restore_save(self, k):
        save = self._save(k)
        if save is None:
            return
        mode = "into new images" if self.a.wm_get('backup_restore_copy', False) else "(same name + size: replaced)"
        if self.tab() == 'CURRENT':           # only the current object's textures
            names = [row['name'] for row in self._rows(save)]
            if not names:
                return
            self.bar.confirm([f"Restore the current object's {len(names)} texture(s)",
                              f"from {_when(save)} {mode}?"],
                             lambda: self.a.backup_restore(save['id'], names=names), "Restore")
            return
        n = len(bundle_mod.group(save.get('images', [])))
        self.bar.confirm([f"Restore {n} texture(s) from {_when(save)}", mode + "?"],
                         lambda: self.a.backup_restore(save['id']), "Restore")

    def delete_save(self, k):
        save = self._save(k)
        if save is None:
            return
        self.bar.confirm([f"Delete the backup from {_when(save)}?"], lambda: self.a.backup_delete(save['id']),
                         "Delete")

    # ---- images of the chosen save -----------------------------------------------------

    def _images(self):
        """The chosen save and its rows (a texture with layers: one row, ``bundle.group``)."""
        save = self._selected()
        return save, self._rows(save)

    def _images_title(self):
        save, images = self._images()
        if save is None:
            return "Images (no backups here)" if self.a.backup_saves() else "Images (no backups yet)"
        return f"Images of {_when(save)} ({len(images)})"

    def _image(self, k):
        save, images = self._images()
        i = self.pager.index(k)
        return (save, images[i]) if i < len(images) else (save, None)

    def _image_row(self, k):
        def line():
            _save, row = self._image(k)
            if row is None:
                return [""]
            exists = bpy.data.images.get(row['name']) is not None
            return [fit(f"{bundle_mod.describe(row)}{'' if exists else '  (missing)'}", 38)]

        filled = lambda: self._image(k)[1] is not None
        text = TextBlock(line, size=9.0, width=212.0, color=TEXT_COLOR)
        restore = PenButton("Restore", layout='row', size=(64.0, ROW_H), key=f'BACKUP_IMAGE_{k}', enabled=filled,
                            on_click=lambda: self.restore_image(k))
        return Row([text, restore], gap=4.0)

    def restore_image(self, k):
        save, row = self._image(k)
        if save is not None and row is not None:
            self.a.backup_restore(save['id'], row['name'])

    # ---- options -----------------------------------------------------------------------

    def clear(self):
        n = len(self.a.backup_saves())
        if n == 0:
            self.a.set_state('pen_backup_status', "The backup cache is empty.")
            return
        self.bar.confirm(["Delete every backup", f"({n} in the cache)?"], self.a.backup_clear, "Clear")

    def open_folder(self):
        root = self.a.backup_status()['root'] or ""
        if not root:
            from ....backup.service import SERVICE
            root = SERVICE.root()
        self.a._run_deferred(lambda: bpy.ops.wm.path_open(filepath=root))

    def opened(self):
        from ....backup.service import SERVICE
        SERVICE._saves = (None, [])          # index.json may have changed (another Blender)
        SERVICE._notice = (None, [])
        SERVICE.acknowledge()                # the crash backups are seen: the menu's '!' goes
        self.pager.reset()
