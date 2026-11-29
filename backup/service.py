"""Blender side of the texture backup: runs the helper process (``backup/helper.py``)
while ``pixel_painter_backup_enabled`` is on and keeps its RAM cache up to date.

* A persistent timer (:func:`_tick`, every ``TICK`` s) starts / stops the helper to
  follow the setting (restarting it if it died) and every
  ``pixel_painter_backup_interval`` seconds runs :meth:`BackupService.sync`.
* ``sync`` sends every image with unsaved pixels (``is_dirty``, or packed into a
  .blend with unsaved changes) whose pixels changed since it was sent: the history
  stamp (``core.history.STAMP_KEY``, new on every Pixel Painter edit / undo) or the
  size changed; every ``RECHECK_EVERY``-th sync also compares the checksum of the
  others (edits by Blender's own brushes). Images that are saved / gone are
  forgotten, so a project closed with everything saved leaves no backup. No sync
  runs during a stroke (it waits for the next tick).
* A second, faster timer (``pixel_painter_backup_active_interval``, 0 = off) runs
  :meth:`BackupService.sync_active`: only the images being worked on
  (:func:`active_images`: shown in an Image Editor, or the canvas of an object in
  Texture Paint mode). Only those images, their composite and the layer / mask being
  painted are always checksummed (:func:`focus_names`, catches Blender's own brushes);
  the other images of their bundles go by the history stamp, so a texture with many
  layers costs no full read of every layer every few seconds.
* The helper also writes an ``auto`` save to disk every
  ``pixel_painter_backup_autosave`` minutes (0 = off) when something changed, so a
  power cut / OS crash that kills both processes still leaves a backup.
* **Layer bundles** (``backup/bundle.py``): a texture with layers goes as one bundle --
  the composite, every layer and mask image, with metadata naming the bundle (the
  composite carries the stack JSON). When one of them has unsaved changes all of them
  are kept in the backup, so a save holds a complete set (:meth:`BackupService._collect`);
  the active-image timer sends the whole bundle of the texture being painted. Layer images
  of deleted layers (kept only for undo) are not backed up.
* **Pixels**: 8-bit textures go as 8-bit RGBA rows, top to bottom (exact: Blender stores
  them as bytes; the helper keeps them as PNG image data, so each lands on disk as a PNG
  that carries its metadata), float textures as float32 (:func:`encode_pixels`). Every
  image is sent with its uid (``image_uid``, given to it on its first backup), so a
  restore finds the texture again even when it was renamed.
* Writing to the pipe happens on a thread (:class:`_Sender`; the latest message per
  image wins), so Blender only pays for reading the pixels.
* ``unregister`` (also on a normal exit: Blender disables its add-ons) sends
  ``detach``; switching the backup off sends ``quit`` (nothing saved).

The cache folder: ``<Blender config>/apu_pixel_painter/backup`` (:func:`cache_root`).
"""

import atexit
import collections
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib

import bpy
import numpy as np

from . import protocol
from . import store as store_mod

HELPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "helper.py")
TICK = 1.0               # seconds between timer ticks
RESTART_DELAY = 10.0     # seconds between attempts to (re)start the helper
PRUNE_DELAY = 3.0        # seconds after the last keep / days change before pruning
RECHECK_EVERY = 4        # every n-th sync also checksums images whose stamp did not change
PIXEL_TYPES = {'IMAGE', 'UV_TEST'}   # image files and generated images (not render results)
STAMP_KEY = "pixel_painter_history"   # core.history.STAMP_KEY (no import: history imports bpy handlers)


STAT_TTL = 0.5        # seconds: how long the cache files' times are trusted without looking again
MISSING = 'missing'   # the index's "time" while it does not exist

def cache_root():
    """The cache folder (created on demand)."""
    base = None
    try:
        base = bpy.utils.user_resource('CONFIG', path=os.path.join('apu_pixel_painter', 'backup'), create=True)
    except Exception:
        base = None
    if not base:
        base = os.path.join(tempfile.gettempdir(), 'apu_pixel_painter_backup')
    os.makedirs(base, exist_ok=True)
    return base


def python_executable():
    """Blender's bundled Python (``sys.executable`` in Blender 2.92+), or None."""
    exe = sys.executable or ""
    if exe and 'python' in os.path.basename(exe).lower() and os.path.isfile(exe):
        return exe
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    for name in ('python.exe', f'python{ver}', 'python3', 'python'):
        path = os.path.join(sys.prefix, 'bin', name)
        if os.path.isfile(path):
            return path
    return None


def _wm():
    return getattr(bpy.context, 'window_manager', None)


def _setting(name, default):
    wm = _wm()
    return getattr(wm, f'pixel_painter_backup_{name}', default) if wm is not None else default


def wants(img, blend_dirty):
    """Does ``img`` hold pixels that a crash would lose?"""
    try:
        if img.type not in PIXEL_TYPES or not img.has_data:
            return False
        w, h = img.size
        if w <= 0 or h <= 0:
            return False
        return bool(img.is_dirty or (img.packed_file is not None and blend_dirty))
    except Exception:
        return False


def _canvas(scene, obj):
    """The texture paint canvas of ``obj`` (single-image mode or its active paint slot)."""
    try:
        ip = scene.tool_settings.image_paint
        if ip.mode == 'IMAGE':
            return ip.canvas
        mat = obj.active_material
        if mat is not None and 0 <= mat.paint_active_slot < len(mat.texture_paint_images):
            return mat.texture_paint_images[mat.paint_active_slot]
    except Exception:
        pass
    return None


def active_images():
    """The images being worked on: shown in an Image Editor (any window), or the
    paint canvas of an object in Texture Paint mode with a 3D Viewport open."""
    found = {}
    wm = _wm()
    for window in getattr(wm, 'windows', ()):
        try:
            areas = window.screen.areas
        except Exception:
            continue
        for area in areas:
            img = None
            try:
                if area.type == 'IMAGE_EDITOR':
                    img = area.spaces.active.image
                elif area.type == 'VIEW_3D':
                    obj = window.view_layer.objects.active
                    if obj is not None and obj.mode == 'TEXTURE_PAINT':
                        img = _canvas(window.scene, obj)
            except Exception:
                img = None
            if img is not None:
                found[img.name_full] = img
    return list(found.values())


def _tree_images(tree, found, seen):
    """Images of the Image Texture nodes of ``tree`` (and of the node groups it uses)."""
    try:
        if tree is None or tree.as_pointer() in seen:
            return
        seen.add(tree.as_pointer())
        nodes = list(tree.nodes)
    except Exception:
        return
    for node in nodes:
        try:
            if node.type == 'TEX_IMAGE' and node.image is not None:
                found[node.image.name_full] = node.image
            elif node.type == 'GROUP':
                _tree_images(node.node_tree, found, seen)
        except Exception:
            continue


def current_images():
    """``(name, images)`` of the *current object* (the Backup window's *Current* tab): the
    active object's textures (Image Texture nodes of its materials, node groups included,
    and its texture paint slots) plus the images being worked on (:func:`active_images`).
    A layer / mask image stands for its texture. ``name``: the object's name, else the
    shown image's, else ""."""
    found = {}
    shown = active_images()
    obj = None
    try:
        obj = bpy.context.view_layer.objects.active
    except Exception:
        obj = None
    if obj is not None:
        seen = set()
        for slot in getattr(obj, 'material_slots', ()):
            mat = getattr(slot, 'material', None)
            if mat is None:
                continue
            try:
                if mat.use_nodes:
                    _tree_images(mat.node_tree, found, seen)
                for img in mat.texture_paint_images:
                    found[img.name_full] = img
            except Exception:
                pass
    for img in shown:
        found[img.name_full] = img
    layers = _layers()
    if layers is not None:
        for img in list(found.values()):
            try:
                composite = layers.composite_of(img)
            except Exception:
                composite = None
            if composite is not None:
                found[composite.name_full] = composite
    name = obj.name if obj is not None else (shown[0].name if shown else "")
    return name, list(found.values())


def focus_names(images):
    """``name_full`` of the images that are painted right now: ``images`` themselves, and
    for a texture with layers (or one of its layer images) its composite and the image
    the tools paint (the active layer or its mask)."""
    names = set()
    layers = _layers()
    for img in images:
        try:
            names.add(img.name_full)
        except Exception:
            continue
        if layers is None:
            continue
        try:
            composite = layers.composite_of(img)
            if composite is not None:
                names.add(composite.name_full)
                names.add(layers.paint_target(composite).name_full)
        except Exception:
            pass
    return names


def _autosave_seconds():
    return max(0, int(_setting('autosave', 5))) * 60


def sendable(img):
    """Pixels that can be read (bundle members are sent even when saved)."""
    try:
        w, h = img.size
        return img.type in PIXEL_TYPES and img.has_data and w > 0 and h > 0
    except Exception:
        return False


def _layers():
    try:
        from ..layers import service as layers
        return layers
    except Exception:
        return None


def image_meta(img, nbytes, crc, blend):
    meta = {'op': 'image', 'name': img.name, 'width': int(img.size[0]), 'height': int(img.size[1]),
            'channels': 4, 'dtype': 'float32', 'nbytes': int(nbytes), 'crc': int(crc), 'blend': blend,
            'format': store_mod.FORMAT}
    layers = _layers()
    if layers is not None:
        try:
            uid = layers.ensure_image_uid(img)
        except Exception:
            uid = None
        if uid:
            meta['image_uid'] = uid
    for key, read in (('is_float', lambda: bool(img.is_float)),
                      ('colorspace', lambda: img.colorspace_settings.name),
                      ('alpha_mode', lambda: img.alpha_mode),
                      ('filepath', lambda: img.filepath_raw),
                      ('packed', lambda: img.packed_file is not None)):
        try:
            meta[key] = read()
        except Exception:
            pass
    return meta


def encode_pixels(img, arr):
    """``(payload, metadata fields)`` for the pixels ``arr`` (flat float32, as Blender
    keeps them: bottom row first). 8-bit textures: RGBA bytes, rows top to bottom (exact --
    Blender stores them as bytes, rounding the same way); float textures: ``arr``."""
    try:
        is_float = bool(img.is_float)
        w, h = (int(v) for v in img.size)
    except Exception:
        return arr, {'dtype': 'float32'}
    if is_float or arr.size != w * h * 4:
        return arr, {'dtype': 'float32'}
    rows = np.floor(np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).reshape(h, w, 4)[::-1]
    return np.ascontiguousarray(rows), {'dtype': 'uint8', 'rows': 'top_down'}


class _Sender(threading.Thread):
    """Writes queued messages to the helper's stdin. One slot per key: a newer
    message for an image replaces one not sent yet."""

    def __init__(self, stream):
        super().__init__(daemon=True, name="PixelPainterBackupSender")
        self.stream = stream
        self.cond = threading.Condition()
        self.pending = collections.OrderedDict()
        self.closed = False
        self.failed = None
        self.sent_bytes = 0

    def put(self, key, header, payload=None):
        with self.cond:
            self.pending.pop(key, None)
            self.pending[key] = (header, payload)
            self.cond.notify()

    def close(self):
        with self.cond:
            self.closed = True
            self.cond.notify()

    def busy(self):
        with self.cond:
            return bool(self.pending)

    def run(self):
        while True:
            with self.cond:
                while not self.pending and not self.closed:
                    self.cond.wait()
                if not self.pending:
                    break
                _key, (header, payload) = self.pending.popitem(last=False)
            try:
                protocol.write_message(self.stream, header, payload)
                self.sent_bytes += int(header.get('nbytes', 0) or 0)
            except Exception as exc:
                self.failed = str(exc) or exc.__class__.__name__
                return
        try:
            self.stream.close()
        except Exception:
            pass


class BackupService:
    def __init__(self):
        self.proc = None
        self.sender = None
        self.sent = {}            # key -> {'token', 'crc', 'nbytes', 'name'}
        self.syncs = 0
        self.last_sync = 0.0
        self.last_sync_wall = None
        self.last_active = 0.0    # the active-image timer (sync_active)
        self.last_active_wall = None
        self.last_start_try = 0.0
        self.error = ""
        self.pruned = False
        self.prune_at = None      # monotonic time of a pending prune (config_changed)
        self._root = None
        self._saves = (None, [])  # (index mtime, saves); None: read again
        self._notice = (None, [])  # ((index mtime, seen mtime), unseen crash saves)
        self._saves_at = self._notice_at = 0.0   # monotonic time of the last look at the files

    # ---- cache ---------------------------------------------------------------------

    def root(self):
        if self._root is None:
            self._root = cache_root()
        return self._root

    def store(self):
        return store_mod.Store(self.root())

    def saves(self):
        """The saves in the cache, newest first (re-read when index.json changed). The
        file's time is looked at once per ``STAT_TTL`` at most: the Backup window asks for
        the saves many times per frame."""
        now = time.monotonic()
        if self._saves[0] is not None and now - self._saves_at < STAT_TTL:
            return self._saves[1]
        self._saves_at = now
        store = self.store()
        mtime = store.index_mtime()
        key = MISSING if mtime is None else mtime
        if key != self._saves[0]:
            self._saves = (key, store.saves())
        return self._saves[1]

    def crash_notice(self):
        """The crash saves the user has not seen yet (newest first): the pen menu shows
        its '!' while there are any. Re-checked when index.json / seen.json change."""
        now = time.monotonic()
        if self._notice[0] is not None and now - self._notice_at < STAT_TTL:
            return self._notice[1]       # asked every frame (the pen menu's '?' / '!')
        self._notice_at = now
        store = self.store()
        key = (store.index_mtime(), store.seen_mtime())
        if key != self._notice[0]:
            try:
                seen = store.seen()
                found = [s for s in store_mod.crashed(self.saves(), own_pid=os.getpid()) if s['id'] not in seen]
            except Exception:
                traceback.print_exc()
                found = []
            self._notice = (key, found)
        return self._notice[1]

    def acknowledge(self):
        """The user looked at the backups: the crash saves count as seen ('!' gone)."""
        notice = self.crash_notice()
        if notice:
            try:
                self.store().mark_seen([s['id'] for s in notice])
            except Exception:
                traceback.print_exc()
            self._notice = (None, [])

    def prune(self):
        removed = self.store().prune(_setting('keep', 3), _setting('days', 7))
        self._saves = (None, [])
        return removed

    def config_changed(self):
        """Keep / days changed: tell the helper; prune once the value settled (a slider
        dragged from 7 to 0 days passes 1 day on the way)."""
        self._send_config()
        self.prune_at = time.monotonic() + PRUNE_DELAY

    # ---- process -------------------------------------------------------------------

    def running(self):
        return (self.proc is not None and self.proc.poll() is None
                and self.sender is not None and self.sender.failed is None)

    def _send_config(self):
        if self.sender is not None:
            self.sender.put('__config__', {'op': 'config', 'keep': store_mod.clamp_keep(_setting('keep', 3)),
                                           'days': int(_setting('days', 7)), 'autosave': _autosave_seconds(),
                                           'blend': bpy.data.filepath})

    def start(self):
        exe = python_executable()
        if exe is None:
            self.error = "Blender's Python was not found: backup not started."
            return False
        root = self.root()
        cmd = [exe, '-I', HELPER, '--root', root, '--pid', str(os.getpid()),
               '--keep', str(store_mod.clamp_keep(_setting('keep', 3))), '--days', str(int(_setting('days', 7))),
               '--autosave', str(_autosave_seconds())]
        try:
            log = open(os.path.join(root, store_mod.LOG_FILE), 'wb')
        except OSError:
            log = subprocess.DEVNULL
        kwargs = dict(stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, cwd=root)
        attempts = []
        if os.name == 'nt':
            base = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            # Out of Blender's job object (if any), so the helper outlives a crash.
            attempts = [dict(creationflags=base | subprocess.CREATE_BREAKAWAY_FROM_JOB), dict(creationflags=base)]
        else:
            attempts = [dict(start_new_session=True)]
        proc, failure = None, None
        for extra in attempts:
            try:
                proc = subprocess.Popen(cmd, **kwargs, **extra)
                break
            except OSError as exc:
                failure = exc
        if log is not subprocess.DEVNULL:
            log.close()
        if proc is None:
            self.error = f"Could not start the backup program: {failure}"
            return False
        self.proc = proc
        self.sender = _Sender(proc.stdin)
        self.sender.start()
        self.sent.clear()
        self.syncs = 0
        self.last_sync = 0.0          # first sync on the next tick
        self.last_active = time.monotonic()
        self.error = ""
        self._send_config()
        return True

    def stop(self, op='quit'):
        """``op``: 'quit' (nothing saved) or 'detach' (saved if Blender exits now)."""
        sender, proc = self.sender, self.proc
        self.sender = self.proc = None
        self.sent.clear()
        if sender is not None:
            if sender.failed is None:
                sender.put(f'__{op}__', {'op': op})
            sender.close()
            sender.join(5.0 if op == 'detach' else 2.0)
        if proc is not None and op == 'quit':
            try:
                proc.wait(2.0)
            except Exception:
                pass

    # ---- syncing -------------------------------------------------------------------

    @staticmethod
    def _stroke_running():
        try:
            from ..utils import pixel_io
            return getattr(pixel_io, '_session', None) is not None
        except Exception:
            return False

    @staticmethod
    def _collect(images, blend_dirty):
        """``[(image, bundle meta or None)]`` to keep in the backup: every image with
        unsaved pixels, and every member of a bundle one of whose images has them."""
        layers = _layers()
        out, seen = {}, set()
        for img in images:
            found = None
            if layers is not None:
                try:
                    if layers.is_orphan(img):
                        continue
                    found = layers.bundle(img)
                except Exception:
                    traceback.print_exc()
                    found = None
            if found is None:
                if wants(img, blend_dirty):
                    out.setdefault(img.name_full, (img, None))
                continue
            composite, members = found
            uid = members[0][1].get('bundle_uid')
            if uid in seen:
                continue
            seen.add(uid)
            if any(wants(m, blend_dirty) for m, _meta in members):
                for member, meta in members:
                    if sendable(member):
                        out[member.name_full] = (member, meta)
        return list(out.values())

    def _send(self, img, key, blend, recheck, extra=None):
        """Queue ``img`` when its pixels changed since it was sent (``recheck``: compare the
        checksum even when the history stamp is the same). ``extra``: bundle metadata (a
        changed stack resends the image). True when queued."""
        from ..utils import pixel_io
        extra_sig = zlib.crc32(repr(sorted(extra.items())).encode('utf-8')) if extra else None
        try:
            token = (img.get(STAMP_KEY), tuple(img.size), extra_sig)
        except Exception:
            token = (None, tuple(img.size), extra_sig)
        prev = self.sent.get(key)
        if prev is not None and prev['token'] == token and not recheck:
            return False
        try:
            arr = pixel_io.read(img)
        except Exception:
            traceback.print_exc()
            return False
        crc = zlib.crc32(memoryview(arr).cast('B'))
        if prev is not None and prev['crc'] == crc and prev['token'][1:] == token[1:]:
            prev['token'] = token
            return False
        payload, fields = encode_pixels(img, arr)
        header = image_meta(img, payload.nbytes, crc, blend)
        header.update(fields)
        if extra:
            header.update(extra)
        header['key'] = key
        self.sender.put(key, header, payload)
        self.sent[key] = {'token': token, 'crc': crc, 'nbytes': int(payload.nbytes), 'name': img.name,
                          'bundle': (extra or {}).get('bundle_uid')}
        return True

    def sync(self, force=False):
        """Send every changed image, forget saved / removed ones. Returns the number sent,
        None when it has to wait (a stroke runs / the last batch is still on its way)."""
        if not self.running():
            return 0
        if not force and (self._stroke_running() or self.sender.busy()):
            return None
        self.syncs += 1
        recheck = force or self.syncs % RECHECK_EVERY == 1
        blend = bpy.data.filepath
        blend_dirty = bool(bpy.data.is_dirty)
        current, sent = set(), 0
        for img, extra in self._collect(bpy.data.images, blend_dirty):
            key = f"{blend}|{img.name_full}"
            current.add(key)
            sent += self._send(img, key, blend, recheck, extra)
        for key in [k for k in self.sent if k not in current]:
            self.sender.put(key, {'op': 'forget', 'key': key})
            del self.sent[key]
        self.last_sync_wall = time.time()
        return sent

    def sync_active(self):
        """The second, faster timer: only the images being worked on (:func:`active_images`;
        a texture with layers: its whole bundle). The painted ones (:func:`focus_names`)
        are always checksummed (catches Blender's own brushes too), the rest of a bundle
        only when its history stamp changed. Never forgets anything.
        Returns the number sent, None when it has to wait (a stroke runs)."""
        if not self.running():
            return 0
        if self._stroke_running():
            return None
        blend = bpy.data.filepath
        blend_dirty = bool(bpy.data.is_dirty)
        sent = 0
        active = active_images()
        focus = focus_names(active)
        for img, extra in self._collect(active, blend_dirty):
            sent += self._send(img, f"{blend}|{img.name_full}", blend, img.name_full in focus, extra)
        self.last_active_wall = time.time()
        return sent

    def backup_now(self):
        """Sync, then have the helper write a 'manual' save to disk (it keeps running).
        Returns the number of textures the backup holds (0: nothing written)."""
        if not self.running():
            return 0
        self.sync(force=True)
        if self.sent:
            self.sender.put('__save__', {'op': 'save'})   # queued after the images
        return len(self.sent)

    def tick(self):
        if _wm() is None:
            return
        if not self.pruned:
            self.pruned = True
            try:
                self.prune()
            except Exception:
                traceback.print_exc()
        now = time.monotonic()
        if self.prune_at is not None and now >= self.prune_at:
            self.prune_at = None
            try:
                self.prune()
            except Exception:
                traceback.print_exc()
        if _setting('enabled', False):
            if not self.running():
                if self.proc is not None:
                    detail = self.sender.failed if self.sender is not None and self.sender.failed else "it exited"
                    self.error = f"The backup program stopped ({detail}); restarting."
                    self.stop('quit')
                if now - self.last_start_try >= RESTART_DELAY:
                    self.last_start_try = now
                    self.start()
            elif now - self.last_sync >= max(1, int(_setting('interval', 30))):
                if self.sync() is not None:      # deferred (stroke): retry next tick
                    self.last_sync = self.last_active = now
            else:
                active = int(_setting('active_interval', 5))
                if active > 0 and now - self.last_active >= active:
                    if self.sync_active() is not None:
                        self.last_active = now
        elif self.proc is not None:
            self.stop('quit')

    # ---- UI ------------------------------------------------------------------------

    def status(self):
        running = self.running()
        return {
            'running': running,
            'pid': self.proc.pid if running else None,
            'images': len(self.sent),
            'bundles': len({v['bundle'] for v in self.sent.values() if v.get('bundle')}),
            'bytes': sum(v['nbytes'] for v in self.sent.values()),
            'last_sync': self.last_sync_wall,
            'last_active': self.last_active_wall,
            'error': self.error,
            'root': self._root or "",
        }


SERVICE = BackupService()


def _tick():
    try:
        SERVICE.tick()
    except Exception:
        traceback.print_exc()
    return TICK


def _at_exit():
    try:
        if SERVICE.proc is not None:
            SERVICE.stop('detach')
    except Exception:
        pass


def register():
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=TICK, persistent=True)
    atexit.register(_at_exit)


def unregister():
    try:
        if bpy.app.timers.is_registered(_tick):
            bpy.app.timers.unregister(_tick)
    except Exception:
        pass
    try:
        atexit.unregister(_at_exit)
    except Exception:
        pass
    _at_exit()
