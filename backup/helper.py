"""The backup helper process (stdlib only; started by ``backup/service.py`` with
Blender's own Python: ``python -I helper.py --root <cache> --pid <blender pid>``).

It keeps the textures Blender sends (``protocol``) in RAM, zlib-compressed. When
Blender is gone it writes them as one save (``store``), prunes the history and exits.

While Blender runs it also writes an ``auto`` save every ``autosave`` seconds (0 = off)
when something changed since the last write -- one per session: each replaces the last,
the final save on exit replaces it too, and it is deleted once nothing is unsaved any
more. So a power cut or an OS crash, which kills this process as well, still leaves the
state of the last write on disk.

How it notices that Blender is gone:

* its stdin (the pipe from Blender) reaches its end -- the OS closes it when
  Blender exits or crashes;
* Blender's process (``--pid``) has ended (checked every ``POLL`` seconds, in case
  the pipe stays open somehow).

``save`` (*Backup now*) writes what it holds as a ``manual`` save at once (replacing
the session's ``auto`` save) and keeps running; on exit nothing new is written when
nothing changed since then.

The reason recorded is ``closed`` when the add-on said ``detach`` first (it unloads
on a normal exit), else ``crash``. After ``detach`` / the end of the pipe while
Blender keeps running for ``GRACE`` seconds (Reload Scripts, add-on disabled), it
quits without saving: the reloaded add-on starts a new helper. ``quit`` (backup
switched off) quits at once without saving.
"""

import argparse
import os
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -I leaves the script dir out

import protocol   # noqa: E402
import store      # noqa: E402

POLL = 0.5        # seconds between checks of Blender's process
AUTOSAVE = 300.0  # default seconds between auto saves (config ``autosave``; 0 = off)
GRACE = 20.0     # after detach / end of pipe: Blender still running this long = not a close


def log(message):
    try:
        sys.stderr.write(time.strftime("[%H:%M:%S] ") + message + "\n")
        sys.stderr.flush()
    except Exception:
        pass


# ---- watching Blender's process ------------------------------------------------------------

class ParentWatch:
    """Is the process ``pid`` still running? (Windows: a handle opened at start, so a
    reused pid is never mistaken for Blender.)"""

    def __init__(self, pid):
        self.pid = pid
        self.handle = None
        self.child = os.name != 'nt' and bool(pid) and os.getppid() == pid
        if pid and os.name == 'nt':
            try:
                import ctypes
                kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel32.OpenProcess.restype = ctypes.c_void_p
                kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
                SYNCHRONIZE = 0x00100000
                self.handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
                self.kernel32 = kernel32
            except Exception:
                self.handle = None

    def alive(self):
        if not self.pid:
            return True
        if os.name == 'nt':
            if not self.handle:
                return True        # cannot tell: rely on the pipe
            WAIT_OBJECT_0 = 0
            return self.kernel32.WaitForSingleObject(self.handle, 0) != WAIT_OBJECT_0
        if self.child and os.getppid() != self.pid:
            return False           # re-parented: Blender is gone (a zombie still answers kill)
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True


# ---- the cache in RAM -------------------------------------------------------------------------

class Cache:
    def __init__(self, keep, days, autosave=0.0):
        self.lock = threading.Lock()
        self.images = {}          # key -> (meta, compressed bytes)
        self.keep = keep
        self.days = days
        self.autosave = float(autosave or 0.0)
        self.pid = 0                  # Blender's process (recorded in every save)
        self.blend = ""
        self.detached_at = None
        self.ended_at = None      # the pipe reached its end
        self.quit = False
        self.save_requested = False   # 'save': write a manual save now, keep running
        self.version = 0              # +1 on every image / forget
        self.disk_version = 0         # ``version`` the last save on disk holds
        self.session_save = None      # id of this session's auto save on disk (None: none)
        self.last_disk = time.monotonic()
        self.manual_saves = 0
        self.wake = threading.Event()

    @property
    def changed(self):
        """Images / forgets since the last save written (manual or auto)."""
        return self.version != self.disk_version

    def handle(self, header, payload):
        op = header.get('op')
        if op == 'config':
            self.keep = store.clamp_keep(header.get('keep', self.keep))
            self.days = int(header.get('days', self.days) or 0)
            if 'autosave' in header:
                self.autosave = max(0.0, float(header.get('autosave') or 0.0))
            self.blend = header.get('blend', self.blend) or self.blend
        elif op == 'image':
            key = header.get('key')
            if not key:
                return
            meta, data = store.encode(header, payload)    # 8-bit textures: PNG image data
            with self.lock:
                self.images[key] = (meta, data)
                self.version += 1
            if header.get('blend'):
                self.blend = header['blend']
        elif op == 'forget':
            with self.lock:
                if self.images.pop(header.get('key'), None) is not None:
                    self.version += 1
        elif op == 'save':
            self.save_requested = True
        elif op == 'detach':
            self.detached_at = time.time()
        elif op == 'quit':
            self.quit = True
        self.wake.set()

    def snapshot(self):
        """``(images, version)``: what the cache holds, by name."""
        with self.lock:
            items = sorted(self.images.values(), key=lambda item: str(item[0].get('name', '')))
            return list(items), self.version


def any_manual(cache):
    return cache.manual_saves > 0


def _write(root, cache, images, version, reason):
    """Write ``images`` as a ``reason`` save, replacing the session's auto save."""
    save = store.Store(root).write_save(images, reason, blend=cache.blend, keep=cache.keep, days=cache.days,
                                        replaces=cache.session_save, pid=cache.pid)
    cache.session_save = save['id'] if reason == 'auto' else None
    cache.disk_version = version
    cache.last_disk = time.monotonic()
    return save


def _drop_session_save(root, cache, version):
    """Nothing is unsaved any more: the session's auto save goes."""
    if cache.session_save:
        store.Store(root).delete_save(cache.session_save)
        log(f"all saved: auto save {cache.session_save} removed")
        cache.session_save = None
    cache.disk_version = version


def manual_save(root, cache):
    """'save' (Backup now): write what the cache holds as a 'manual' save."""
    images, version = cache.snapshot()
    if not images:
        log("backup now: no unsaved textures")
        return None
    save = _write(root, cache, images, version, 'manual')
    cache.manual_saves += 1
    log(f"backup now: saved {len(images)} texture(s) as {save['id']}")
    return save


def auto_save(root, cache, now=None):
    """The periodic write: when something changed and ``autosave`` s passed since the
    last write. Returns the save written (or None)."""
    now = time.monotonic() if now is None else now
    if cache.autosave <= 0 or not cache.changed or now - cache.last_disk < cache.autosave:
        return None
    images, version = cache.snapshot()
    if not images:
        _drop_session_save(root, cache, version)
        return None
    save = _write(root, cache, images, version, 'auto')
    log(f"auto save: {len(images)} texture(s) as {save['id']}")
    return save


def read_loop(stream, cache):
    try:
        while True:
            message = protocol.read_message(stream)
            if message is None:
                break
            cache.handle(*message)
    except Exception:
        log("reader: " + traceback.format_exc())
    cache.ended_at = time.time()
    cache.wake.set()


# ---- main -------------------------------------------------------------------------------------

def run(root, pid, keep=3, days=0, stream=None, grace=GRACE, autosave=0.0):
    """Serve until Blender is gone; returns the save written (or None)."""
    stream = stream if stream is not None else sys.stdin.buffer
    cache = Cache(store.clamp_keep(keep), int(days or 0), autosave)
    cache.pid = pid
    parent = ParentWatch(pid)
    reader = threading.Thread(target=read_loop, args=(stream, cache), daemon=True)
    reader.start()
    log(f"started: pid {os.getpid()}, watching {pid}, cache {root}")

    while True:
        cache.wake.wait(POLL)
        cache.wake.clear()
        if cache.save_requested:      # before quit: a 'save' sent just before it still counts
            cache.save_requested = False
            try:
                manual_save(root, cache)
            except Exception:
                log("backup now failed: " + traceback.format_exc())
        if cache.quit:
            log("quit (backup switched off): nothing saved")
            if cache.session_save:          # switched off: its auto save goes as well
                try:
                    _drop_session_save(root, cache, cache.version)
                except Exception:
                    log("removing the auto save failed: " + traceback.format_exc())
            return None
        try:
            auto_save(root, cache)
        except Exception:
            log("auto save failed: " + traceback.format_exc())
            cache.last_disk = time.monotonic()    # not again at once
        if not parent.alive():
            break
        pending = [t for t in (cache.detached_at, cache.ended_at) if t is not None]
        if pending and time.time() - min(pending) > grace:
            log("Blender is still running (add-on reloaded / disabled): nothing saved")
            return None

    reason = 'closed' if cache.detached_at is not None else 'crash'
    reader.join(2.0)               # whatever is still in the pipe
    if cache.save_requested:
        manual_save(root, cache)
    images, version = cache.snapshot()
    if images and not cache.changed and cache.session_save is None and any_manual(cache):
        log(f"Blender {reason}: nothing changed since Backup now: no new save")
        return None
    if not images:
        log(f"Blender {reason}: no unsaved textures")
        _drop_session_save(root, cache, version)
        store.Store(root).prune(cache.keep, cache.days)
        return None
    save = _write(root, cache, images, version, reason)      # replaces the auto save
    log(f"Blender {reason}: saved {len(images)} texture(s) as {save['id']}")
    return save


def main(argv=None):
    parser = argparse.ArgumentParser(description="Pixel Painter texture backup helper")
    parser.add_argument('--root', required=True)
    parser.add_argument('--pid', type=int, default=0)
    parser.add_argument('--keep', type=int, default=3)
    parser.add_argument('--days', type=int, default=0)
    parser.add_argument('--grace', type=float, default=GRACE)
    parser.add_argument('--autosave', type=float, default=AUTOSAVE)
    args = parser.parse_args(argv)
    try:
        run(args.root, args.pid, args.keep, args.days, grace=args.grace, autosave=args.autosave)
    except Exception:
        log("failed: " + traceback.format_exc())
        return 1
    return 0


if __name__ == '__main__':
    code = main()
    try:
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(code)   # the reader thread may still block on stdin: no interpreter shutdown
