"""The backup cache on disk (stdlib only: shared by the helper and the add-on).

Layout of the cache folder::

    index.json            every save and the files it holds (see below)
    saves/<save id>/      one folder per save
        000.png           an 8-bit texture: a normal RGBA PNG (any image viewer opens it)
                          whose ``iTXt`` chunk ``pixel_painter`` holds its metadata (JSON)
        001.bin           a float texture: raw float32 pixels, zlib-compressed ...
        001.json          ... and its metadata beside it
    helper.log            the helper's log (overwritten on each start)

Every file carries its own metadata -- the backup format (``format``), the texture's
name and uid (``image_uid``), its layer bundle (``bundle_uid``, ``role``, ``uid``, ``frame``,
``layer``; the composite also the layer ``stack`` JSON), size, color space -- and the
save it belongs to (``save``: id, time, reason, .blend). So a save folder describes
itself: when ``index.json`` is missing or unreadable it is rebuilt from the files
(:meth:`Store.load_index`), and a save folder the index does not list (a helper that
died between writing the files and the index) is adopted instead of deleted
(:meth:`Store.prune`).

8-bit textures are stored exactly: Blender keeps their pixels as bytes. Their rows go
top to bottom (``rows: 'top_down'``, as PNG wants them); float textures keep Blender's
order (bottom to top) and full precision.

``index.json``::

    {"version": 2,
     "saves": [                      # newest first
       {"id": "20261127-143005-1234", "created": "2026-11-27T14:30:05",
        "timestamp": 1795793405.2, "reason": "crash" | "closed" | "manual" | "auto",
        "blend": "C:/.../project.blend", "size": <bytes on disk>,
        "images": [{"name": "Body", "file": "000.png", "encoding": "png", "width": 64,
                    "height": 64, "channels": 4, "dtype": "uint8", "rows": "top_down",
                    "image_uid": "3f2a...", "format": 2, "crc": 1234, "is_float": false,
                    "colorspace": "sRGB", "alpha_mode": "STRAIGHT",
                    "filepath": "//textures/body.png", "packed": false}]}]}

Saves of format 1 (every texture a ``.bin`` of float32, metadata only in the index)
are still read.

Reasons: ``crash`` (Blender ended without closing normally), ``closed`` (a normal close
with unsaved textures), ``manual`` (*Backup now*) and ``auto`` (the helper's periodic
write while Blender runs: one per session, each new one replaces the last; if the machine
loses power it is what is left). ``crash`` and ``auto`` saves are *protected*: when there
are more than ``keep`` saves, :meth:`Store.prune` removes ``closed`` / ``manual`` ones
first, so *Backup now* never pushes the backup of a crash out.

Every save records ``pid``, the Blender process it belongs to. :func:`crashed` lists the
saves of sessions that ended badly -- ``crash``, or an ``auto`` save whose Blender is gone
(a power cut) -- for the pen menu's *!* button; ``seen.json`` (:meth:`Store.seen`,
:meth:`Store.mark_seen`) holds the ids the user has looked at already.

Every change to the index goes through :func:`_locked` (a lock file), so several
Blender instances (each with its own helper) can share the cache.
"""

import contextlib
import json
import os
import shutil
import struct
import time
import zlib

INDEX_FILE = "index.json"
SAVES_DIR = "saves"
LOCK_FILE = "index.lock"
SEEN_FILE = "seen.json"     # ids of crash saves the user has seen (the '!' button)
LOG_FILE = "helper.log"
VERSION = 2                 # index.json
FORMAT = 2                  # the files of a save (1: float32 .bin only, metadata in the index)
MAX_KEEP = 5
COMPRESS_LEVEL = 1          # fast: the helper compresses every texture it receives
LOCK_TIMEOUT = 10.0         # seconds waiting for the lock
LOCK_STALE = 60.0           # a lock file older than this is left over from a dead process
DAY = 86400.0
ORPHAN_AGE = 3600.0         # an unlisted save folder older than this is adopted (or removed)

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
META_KEYWORD = b'pixel_painter'
SOFTWARE = b'APU Pixel Painter texture backup'
_ENTRY_SKIP = ('op', 'key', 'nbytes_raw')
PROTECTED = ('crash', 'auto')   # reasons removed last when there are more than ``keep`` saves


def is_protected(save):
    return save.get('reason') in PROTECTED


def pid_alive(pid):
    """Is the process ``pid`` running? (Windows: asked without touching it.)"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == 'nt':
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return ctypes.get_last_error() == 5                 # access denied: it exists
            try:
                code = wintypes.DWORD()
                return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True                                             # cannot tell: not a crash
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def crashed(saves, alive=pid_alive, own_pid=None):
    """The saves of sessions that ended badly: ``crash``, or ``auto`` whose Blender
    (``pid``) is no longer running -- not this session's own (``own_pid``)."""
    out = []
    for save in saves:
        reason = save.get('reason')
        if reason == 'crash':
            out.append(save)
        elif reason == 'auto':
            pid = save.get('pid')
            if pid and pid != own_pid and not alive(pid):
                out.append(save)
    return out


def compress(data):
    return zlib.compress(bytes(data) if not isinstance(data, bytes) else data, COMPRESS_LEVEL)


def clamp_keep(keep):
    try:
        return max(1, min(MAX_KEEP, int(keep)))
    except (TypeError, ValueError):
        return 3


# ---- PNG ----------------------------------------------------------------------------------

def is_png_payload(meta, nbytes):
    """``meta`` describes 8-bit RGBA rows top to bottom of exactly ``nbytes``."""
    try:
        w, h = int(meta['width']), int(meta['height'])
    except (KeyError, TypeError, ValueError):
        return False
    return (meta.get('dtype') == 'uint8' and meta.get('rows') == 'top_down'
            and int(meta.get('channels', 4)) == 4 and w > 0 and h > 0 and nbytes == w * h * 4)


def encode(meta, payload):
    """``(meta, data)`` the helper keeps for an image message: 8-bit rows as the PNG's
    compressed image data (``encoding: 'png'``), anything else zlib-compressed as it is."""
    meta = {k: v for k, v in meta.items() if k not in ('op', 'key')}
    view = memoryview(payload).cast('B')
    if is_png_payload(meta, view.nbytes):
        row = int(meta['width']) * 4
        comp = zlib.compressobj(COMPRESS_LEVEL)
        parts = []
        for start in range(0, view.nbytes, row):
            parts.append(comp.compress(b'\x00'))          # filter type 0 (None)
            parts.append(comp.compress(view[start:start + row]))
        parts.append(comp.flush())
        meta['encoding'] = 'png'
        return meta, b''.join(parts)
    meta['encoding'] = 'zlib'
    return meta, compress(view)


def _chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF)


def png_bytes(width, height, idat, meta):
    """A complete RGBA PNG: ``idat`` (from :func:`encode`) and ``meta`` as an iTXt chunk."""
    ihdr = struct.pack('>IIBBBBB', int(width), int(height), 8, 6, 0, 0, 0)
    text = json.dumps(meta, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    itxt = META_KEYWORD + b'\x00\x00\x00' + b'\x00' + b'\x00' + text
    return b''.join((PNG_SIGNATURE, _chunk(b'IHDR', ihdr), _chunk(b'tEXt', b'Software\x00' + SOFTWARE),
                     _chunk(b'iTXt', itxt), _chunk(b'IDAT', idat), _chunk(b'IEND', b'')))


def _png_chunks(f):
    if f.read(8) != PNG_SIGNATURE:
        raise ValueError("not a PNG file")
    while True:
        head = f.read(8)
        if len(head) < 8:
            raise ValueError("the PNG file is cut off")
        length, kind = struct.unpack('>I', head[:4])[0], head[4:]
        data = f.read(length)
        crc = f.read(4)
        if len(data) < length or len(crc) < 4:
            raise ValueError("the PNG file is cut off")
        if struct.unpack('>I', crc)[0] != zlib.crc32(kind + data) & 0xFFFFFFFF:
            raise ValueError(f"the PNG file is damaged (checksum of its {kind.decode('ascii', 'replace')} chunk)")
        yield kind, data
        if kind == b'IEND':
            return


def _itxt_meta(data):
    keyword, _, rest = data.partition(b'\x00')
    if keyword != META_KEYWORD or len(rest) < 2:
        return None
    flag, rest = rest[0], rest[2:]
    _lang, _, rest = rest.partition(b'\x00')
    _translated, _, text = rest.partition(b'\x00')
    if flag:
        text = zlib.decompress(text)
    meta = json.loads(text.decode('utf-8'))
    return meta if isinstance(meta, dict) else None


def read_png(path, pixels=True):
    """``(meta, rows)`` of a backup PNG: its Pixel Painter metadata (None when it has none)
    and, with ``pixels``, the RGBA bytes top to bottom. Only what :func:`png_bytes` writes
    is read (8-bit RGBA, filter type 0)."""
    meta, size, idat = None, None, []
    with open(path, 'rb') as f:
        for kind, data in _png_chunks(f):
            if kind == b'IHDR':
                w, h, depth, color, _comp, _filter, interlace = struct.unpack('>IIBBBBB', data)
                if depth != 8 or color != 6 or interlace:
                    raise ValueError("not an 8-bit RGBA PNG")
                size = (w, h)
            elif kind == b'iTXt' and meta is None:
                try:
                    meta = _itxt_meta(data)
                except (ValueError, zlib.error):
                    meta = None
            elif kind == b'IDAT':
                if not pixels:
                    break
                idat.append(data)
    if not pixels:
        return meta, None
    if size is None:
        raise ValueError("the PNG file has no header")
    w, h = size
    raw = zlib.decompress(b''.join(idat))
    row = w * 4 + 1
    if len(raw) != row * h:
        raise ValueError(f"the PNG holds {len(raw)} bytes, expected {row * h}")
    if raw[::row].strip(b'\x00'):
        raise ValueError("the PNG was not written by Pixel Painter (row filters)")
    view = memoryview(raw)
    return meta, b''.join(view[i + 1:i + row] for i in range(0, len(raw), row))


# ---- the store ----------------------------------------------------------------------------

class Store:
    def __init__(self, root):
        self.root = root

    # ---- paths ---------------------------------------------------------------------

    @property
    def index_path(self):
        return os.path.join(self.root, INDEX_FILE)

    def save_dir(self, save_id):
        return os.path.join(self.root, SAVES_DIR, save_id)

    def ensure(self):
        os.makedirs(os.path.join(self.root, SAVES_DIR), exist_ok=True)

    # ---- lock ----------------------------------------------------------------------

    @contextlib.contextmanager
    def _locked(self):
        self.ensure()
        path = os.path.join(self.root, LOCK_FILE)
        deadline = time.time() + LOCK_TIMEOUT
        fd = None
        while fd is None:
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(path) > LOCK_STALE:
                        os.remove(path)
                        continue
                except OSError:
                    pass
                if time.time() > deadline:
                    break          # go on unlocked rather than lose a save
                time.sleep(0.05)
        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)
                try:
                    os.remove(path)
                except OSError:
                    pass

    # ---- index ---------------------------------------------------------------------

    def load_index(self):
        """The index; rebuilt from the save folders (``'recovered': True``) when
        ``index.json`` is missing or unreadable."""
        try:
            with open(self.index_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            saves = data.get('saves') if isinstance(data, dict) else None
            if not isinstance(saves, list):
                raise ValueError("no saves list")
        except (OSError, ValueError):
            saves = self._scan_saves()
            return {'version': VERSION, 'saves': saves, 'recovered': bool(saves)}
        saves = [s for s in saves if isinstance(s, dict) and isinstance(s.get('id'), str)]
        saves.sort(key=lambda s: s.get('timestamp', 0.0), reverse=True)
        return {'version': VERSION, 'saves': saves}

    def _write_index(self, index):
        index = {'version': VERSION, 'saves': index['saves']}
        tmp = self.index_path + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2)
        os.replace(tmp, self.index_path)

    def saves(self):
        """Every save, newest first (an index rebuilt from the folders is written back)."""
        index = self.load_index()
        if index.get('recovered'):
            try:
                with self._locked():
                    again = self.load_index()
                    if again.get('recovered'):
                        self._write_index(again)
                        index = again
            except OSError:
                pass
        return index['saves']

    def find(self, save_id):
        return next((s for s in self.saves() if s['id'] == save_id), None)

    def index_mtime(self):
        try:
            return os.path.getmtime(self.index_path)
        except OSError:
            return None

    # ---- the files' own metadata ---------------------------------------------------

    def _folder_size(self, folder):
        total = 0
        for name in os.listdir(folder):
            try:
                total += os.path.getsize(os.path.join(folder, name))
            except OSError:
                pass
        return total

    def scan_folder(self, save_id):
        """The save described by the files in its folder (their metadata), or None when
        none of them carries any."""
        folder = self.save_dir(save_id)
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return None
        entries, info = [], None
        for name in names:
            path = os.path.join(folder, name)
            meta = None
            try:
                if name.endswith('.png'):
                    meta, _rows = read_png(path, pixels=False)
                elif name.endswith('.json') and os.path.exists(path[:-5] + '.bin'):
                    with open(path, 'r', encoding='utf-8') as f:
                        meta = json.load(f)
            except (OSError, ValueError, zlib.error):
                meta = None
            if not isinstance(meta, dict) or 'name' not in meta:
                continue
            if isinstance(meta.get('save'), dict) and info is None:
                info = meta['save']
            entry = {k: v for k, v in meta.items() if k != 'save'}
            entry['file'] = name if name.endswith('.png') else name[:-5] + '.bin'
            entries.append(entry)
        if not entries:
            return None
        info = info or {}
        try:
            timestamp = float(info.get('timestamp'))
        except (TypeError, ValueError):
            timestamp = os.path.getmtime(folder)
        return {'id': save_id, 'timestamp': timestamp,
                'created': info.get('created') or time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(timestamp)),
                'reason': info.get('reason') or 'recovered', 'blend': info.get('blend', ""),
                'pid': info.get('pid'),
                'size': self._folder_size(folder), 'images': entries, 'recovered': True}

    def _scan_saves(self):
        try:
            names = os.listdir(os.path.join(self.root, SAVES_DIR))
        except OSError:
            return []
        saves = [s for s in (self.scan_folder(n) for n in names) if s is not None]
        saves.sort(key=lambda s: s.get('timestamp', 0.0), reverse=True)
        return saves

    # ---- writing -------------------------------------------------------------------

    @staticmethod
    def new_id(now):
        t = time.localtime(now)
        return time.strftime("%Y%m%d-%H%M%S", t) + f"-{os.getpid() % 10000:04d}"

    def write_save(self, images, reason, blend="", keep=3, days=0, now=None, replaces=None, pid=None):
        """Write a save: ``images`` is a list of ``(meta dict, data)`` -- ``data`` from
        :func:`encode` (``meta['encoding']``), or zlib-compressed raw pixels. Returns the
        save's index entry (None when there was nothing to save). ``replaces``: the id of a
        save this one supersedes (the session's last ``auto`` save), removed once the new
        one is complete and listed. ``pid``: the Blender process the save belongs to.
        Prunes to ``keep`` saves / ``days`` afterwards."""
        if not images:
            return None
        now = time.time() if now is None else now
        save_id = self.new_id(now)
        self.ensure()
        folder = self.save_dir(save_id)
        n = 1
        while os.path.exists(folder):
            n += 1
            folder = self.save_dir(f"{save_id}-{n}")
        save_id = os.path.basename(folder)
        os.makedirs(folder)
        created = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
        info = {'id': save_id, 'created': created, 'timestamp': now, 'reason': reason, 'blend': blend}
        if pid:
            info['pid'] = int(pid)
        entries, size = [], 0
        for i, (meta, data) in enumerate(images):
            entry = {k: v for k, v in meta.items() if k not in _ENTRY_SKIP}
            entry.setdefault('format', FORMAT)
            png = entry.get('encoding') == 'png'
            entry['file'] = f"{i:03d}.png" if png else f"{i:03d}.bin"
            described = dict(entry, save=info)
            path = os.path.join(folder, entry['file'])
            with open(path, 'wb') as f:
                if png:
                    f.write(png_bytes(entry['width'], entry['height'], data, described))
                else:
                    f.write(data)
            size += os.path.getsize(path)
            if not png:
                side = path[:-4] + '.json'
                with open(side, 'w', encoding='utf-8') as f:
                    json.dump(described, f, indent=1)
                size += os.path.getsize(side)
            entries.append(entry)
        save = dict(info, size=size, images=entries)
        with self._locked():
            index = self.load_index()
            gone = {save_id, replaces}             # a rebuilt index may list the new one
            index['saves'] = [s for s in index['saves'] if s['id'] not in gone]
            index['saves'].insert(0, save)
            self._write_index(index)
        if replaces and replaces != save_id:
            shutil.rmtree(self.save_dir(replaces), ignore_errors=True)
        self.prune(keep, days, now=now)
        return save

    # ---- reading -------------------------------------------------------------------

    def read_pixels(self, save_id, entry):
        """The raw pixel bytes of one image of a save, as its entry describes them
        (``dtype``, ``rows``)."""
        path = os.path.join(self.save_dir(save_id), entry['file'])
        if entry['file'].endswith('.png'):
            _meta, data = read_png(path)
        else:
            with open(path, 'rb') as f:
                data = zlib.decompress(f.read())
        expected = entry.get('nbytes')
        if expected is not None and len(data) != int(expected):
            raise ValueError(f"{entry.get('name')}: {len(data)} bytes, expected {expected}")
        return data

    # ---- removing ------------------------------------------------------------------

    def delete_save(self, save_id):
        with self._locked():
            index = self.load_index()
            index['saves'] = [s for s in index['saves'] if s['id'] != save_id]
            self._write_index(index)
        shutil.rmtree(self.save_dir(save_id), ignore_errors=True)

    def prune(self, keep, days, now=None):
        """Keep at most ``keep`` saves (1..5), drop saves older than ``days`` (0 = no age
        limit). Over the limit the oldest ``closed`` / ``manual`` save goes first; a
        protected one (``crash`` / ``auto``) only when no other is left (never the newest). A folder the index does not list is adopted when its files
        describe a save (else removed) once it is ``ORPHAN_AGE`` old -- younger, another
        helper may still be writing it. Returns the removed ids."""
        now = time.time() if now is None else now
        keep = clamp_keep(keep)
        if not os.path.isdir(self.root):
            return []
        saves_root = os.path.join(self.root, SAVES_DIR)
        with self._locked():
            index = self.load_index()
            listed = {s['id'] for s in index['saves']}
            try:
                folders = os.listdir(saves_root)
            except OSError:
                folders = []
            adopted, young = False, set()
            for name in folders:
                if name in listed:
                    continue
                try:
                    if now - os.path.getmtime(os.path.join(saves_root, name)) < ORPHAN_AGE:
                        young.add(name)
                        continue
                except OSError:
                    young.add(name)        # cannot tell its age: leave it
                    continue
                found = self.scan_folder(name)
                if found is not None:
                    index['saves'].append(found)
                    adopted = True
            index['saves'].sort(key=lambda s: s.get('timestamp', 0.0), reverse=True)
            kept, removed = [], []
            for save in index['saves']:
                too_old = days and days > 0 and now - float(save.get('timestamp', now)) > days * DAY
                (removed.append(save['id']) if too_old else kept.append(save))
            while len(kept) > keep:                       # kept: newest first
                older = kept[1:]
                victim = (next((s for s in reversed(older) if not is_protected(s)), None)
                          or older[-1])
                kept.remove(victim)
                removed.append(victim['id'])
            if removed or adopted or index.get('recovered') or not os.path.exists(self.index_path):
                index['saves'] = kept
                self._write_index(index)
            listed = {s['id'] for s in kept}
        for name in folders:
            if name in listed or name in young:
                continue
            shutil.rmtree(os.path.join(saves_root, name), ignore_errors=True)
            if name not in removed:
                removed.append(name)
        return removed

    # ---- seen crash saves (the '!' button) -------------------------------------------

    @property
    def seen_path(self):
        return os.path.join(self.root, SEEN_FILE)

    def seen(self):
        """Ids of the crash saves the user has seen."""
        try:
            with open(self.seen_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return {str(i) for i in data.get('seen', [])} if isinstance(data, dict) else set()
        except (OSError, ValueError):
            return set()

    def mark_seen(self, ids):
        """Add ``ids`` to the seen ones (ids of saves no longer in the cache are dropped)."""
        listed = {s['id'] for s in self.saves()}
        keep = sorted((self.seen() | {str(i) for i in ids}) & listed)
        self.ensure()
        tmp = self.seen_path + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'seen': keep}, f)
        os.replace(tmp, self.seen_path)

    def seen_mtime(self):
        try:
            return os.path.getmtime(self.seen_path)
        except OSError:
            return None

    def clear(self):
        """Delete every save."""
        with self._locked():
            self._write_index({'version': VERSION, 'saves': []})
        shutil.rmtree(os.path.join(self.root, SAVES_DIR), ignore_errors=True)
        self.ensure()

    def disk_size(self):
        return sum(int(s.get('size', 0) or 0) for s in self.saves())
