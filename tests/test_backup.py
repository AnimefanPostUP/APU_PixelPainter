"""Tests of the texture backup's standalone parts (backup/protocol.py, store.py,
helper.py -- stdlib only, no Blender): message framing, the cache index (write,
history limit, age limit, delete, clear) and the helper process end to end.

    python -m unittest discover -s tests -v
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

_BACKUP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backup')
sys.path.insert(0, _BACKUP_DIR)

import protocol  # noqa: E402
import store     # noqa: E402
import helper    # noqa: E402

HELPER = os.path.join(_BACKUP_DIR, 'helper.py')


def _pixels(n, value):
    import array
    return array.array('f', [value] * (n * 4))


def _meta(name, w=2, h=2):
    return {'op': 'image', 'key': f"|{name}", 'name': name, 'width': w, 'height': h, 'channels': 4,
            'dtype': 'float32', 'nbytes': w * h * 16}


class ProtocolTest(unittest.TestCase):
    def test_roundtrip(self):
        buf = io.BytesIO()
        payload = _pixels(4, 0.5)
        protocol.write_message(buf, {'op': 'image', 'name': 'A'}, payload)
        protocol.write_message(buf, {'op': 'forget', 'key': 'k'})
        buf.seek(0)
        header, data = protocol.read_message(buf)
        self.assertEqual(header['op'], 'image')
        self.assertEqual(header['nbytes'], 64)
        self.assertEqual(data, payload.tobytes())
        header, data = protocol.read_message(buf)
        self.assertEqual((header['op'], data), ('forget', b''))
        self.assertIsNone(protocol.read_message(buf))

    def test_truncated_payload_is_end(self):
        buf = io.BytesIO()
        protocol.write_message(buf, {'op': 'image'}, b'12345678')
        data = buf.getvalue()[:-3]
        self.assertIsNone(protocol.read_message(io.BytesIO(data)))


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='pp_backup_test_')
        self.store = store.Store(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _save(self, now, names=('Body',), reason='crash', keep=5, days=0):
        images = [(_meta(n), store.compress(_pixels(4, i / 10.0).tobytes())) for i, n in enumerate(names)]
        return self.store.write_save(images, reason, blend="C:/p.blend", keep=keep, days=days, now=now)

    def test_write_and_read(self):
        save = self._save(1000.0, names=('Body', 'Head'))
        with open(os.path.join(self.root, store.INDEX_FILE), encoding='utf-8') as f:
            index = json.load(f)
        self.assertEqual(index['saves'][0]['id'], save['id'])
        self.assertEqual([e['name'] for e in save['images']], ['Body', 'Head'])
        self.assertNotIn('key', save['images'][0])
        data = self.store.read_pixels(save['id'], save['images'][1])
        self.assertEqual(data, _pixels(4, 0.1).tobytes())

    def test_nothing_to_save(self):
        self.assertIsNone(self.store.write_save([], 'crash'))
        self.assertEqual(self.store.saves(), [])

    def test_keep_limit(self):
        ids = [self._save(1000.0 + i * 10, keep=3)['id'] for i in range(5)]
        self.assertEqual([s['id'] for s in self.store.saves()], ids[:1:-1])
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, store.SAVES_DIR))), sorted(ids[2:]))
        self.store.prune(1, 0, now=2000.0)
        self.assertEqual([s['id'] for s in self.store.saves()], [ids[-1]])

    def test_crash_save_outlives_manual_saves(self):
        crash = self._save(1000.0, reason='crash')['id']
        manual = [self._save(2000.0 + i * 10, reason='manual', keep=3)['id'] for i in range(4)]
        ids = [s['id'] for s in self.store.saves()]
        self.assertEqual(ids, [manual[3], manual[2], crash])      # the oldest manual ones went
        self.assertTrue(os.path.isdir(self.store.save_dir(crash)))

    def test_protected_saves_go_when_nothing_else_is_left(self):
        old = self._save(1000.0, reason='crash')['id']
        mid = self._save(2000.0, reason='auto')['id']
        new = self._save(3000.0, reason='manual', keep=2)['id']   # the newest always stays
        self.assertEqual([s['id'] for s in self.store.saves()], [new, mid])
        self.assertFalse(os.path.exists(self.store.save_dir(old)))

    def test_replaces_the_previous_save(self):
        first = self._save(1000.0, reason='auto')
        images = [(_meta('Body'), store.compress(_pixels(4, 0.9).tobytes()))]
        second = self.store.write_save(images, 'auto', keep=5, now=2000.0, replaces=first['id'])
        self.assertEqual([s['id'] for s in self.store.saves()], [second['id']])
        self.assertFalse(os.path.exists(self.store.save_dir(first['id'])))

    def test_age_limit(self):
        day = store.DAY
        old = self._save(0.0)['id']
        new = self._save(9 * day)['id']
        self.store.prune(5, 7, now=10 * day)
        self.assertEqual([s['id'] for s in self.store.saves()], [new])
        self.assertFalse(os.path.exists(self.store.save_dir(old)))
        self.store.prune(5, 0, now=1000 * day)      # 0 days: no age limit
        self.assertEqual(len(self.store.saves()), 1)

    def test_delete_and_clear(self):
        a = self._save(1000.0)['id']
        b = self._save(2000.0)['id']
        self.store.delete_save(a)
        self.assertEqual([s['id'] for s in self.store.saves()], [b])
        self.store.clear()
        self.assertEqual(self.store.saves(), [])
        self.assertEqual(os.listdir(os.path.join(self.root, store.SAVES_DIR)), [])

    def test_broken_index(self):
        os.makedirs(self.root, exist_ok=True)
        with open(os.path.join(self.root, store.INDEX_FILE), 'w') as f:
            f.write("{not json")
        self.assertEqual(self.store.saves(), [])
        self._save(1000.0)
        self.assertEqual(len(self.store.saves()), 1)


def _png_meta(name, w=3, h=2):
    return {'op': 'image', 'key': f"|{name}", 'name': name, 'width': w, 'height': h, 'channels': 4,
            'dtype': 'uint8', 'rows': 'top_down', 'nbytes': w * h * 4, 'image_uid': 'u-' + name}


class PngStoreTest(unittest.TestCase):
    """8-bit textures as PNG files that describe themselves; the index rebuilt from them."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='pp_backup_png_')
        self.store = store.Store(self.root)
        self.rows = bytes(range(24))                        # 3 x 2 RGBA

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _save(self, now=1000.0, names=('Body',), keep=5):
        images = [store.encode(_png_meta(n), self.rows) for n in names]
        return self.store.write_save(images, 'crash', blend="C:/p.blend", keep=keep, now=now)

    def test_png_round_trip_with_metadata(self):
        save = self._save(names=('Body', 'Head'))
        entry = save['images'][1]
        self.assertEqual(entry['file'], '001.png')
        self.assertEqual(entry['encoding'], 'png')
        self.assertEqual(self.store.read_pixels(save['id'], entry), self.rows)
        path = os.path.join(self.store.save_dir(save['id']), entry['file'])
        with open(path, 'rb') as f:
            self.assertEqual(f.read(8), store.PNG_SIGNATURE)        # a normal PNG file
        meta, _rows = store.read_png(path, pixels=False)
        self.assertEqual((meta['name'], meta['image_uid'], meta['format']), ('Head', 'u-Head', store.FORMAT))
        self.assertEqual(meta['save']['id'], save['id'])
        self.assertEqual(meta['save']['reason'], 'crash')

    def test_float_textures_get_a_sidecar(self):
        images = [store.encode(_meta('Hdr'), _pixels(4, 0.25).tobytes())]
        save = self.store.write_save(images, 'crash', now=1000.0)
        folder = self.store.save_dir(save['id'])
        self.assertEqual(sorted(os.listdir(folder)), ['000.bin', '000.json'])
        self.assertEqual(self.store.read_pixels(save['id'], save['images'][0]), _pixels(4, 0.25).tobytes())

    def test_damaged_png_is_refused(self):
        save = self._save()
        path = os.path.join(self.store.save_dir(save['id']), '000.png')
        with open(path, 'r+b') as f:
            f.seek(-20, os.SEEK_END)
            f.write(b'\xff')
        with self.assertRaises(ValueError):
            self.store.read_pixels(save['id'], save['images'][0])

    def test_lost_index_is_rebuilt_from_the_files(self):
        a = self._save(1000.0, names=('Body',))
        b = self._save(2000.0, names=('Head', 'Arm'))
        self.store.write_save([store.encode(_meta('Hdr'), _pixels(4, 0.5).tobytes())], 'manual', now=3000.0)
        os.remove(self.store.index_path)
        saves = self.store.saves()
        self.assertEqual([s['id'] for s in saves][1:], [b['id'], a['id']])
        self.assertEqual(saves[0]['reason'], 'manual')
        self.assertEqual([e['name'] for e in saves[1]['images']], ['Head', 'Arm'])
        self.assertEqual(self.store.read_pixels(b['id'], saves[1]['images'][1]), self.rows)
        self.assertEqual(self.store.read_pixels(saves[0]['id'], saves[0]['images'][0]),
                         _pixels(4, 0.5).tobytes())
        self.assertTrue(os.path.exists(self.store.index_path))     # written back

    def test_broken_index_never_deletes_the_saves(self):
        a = self._save(1000.0)
        with open(self.store.index_path, 'w') as f:
            f.write("{broken")
        old = time.time() - 2 * store.ORPHAN_AGE
        os.utime(self.store.save_dir(a['id']), (old, old))
        self.store.prune(5, 0, now=time.time())
        self.assertEqual([s['id'] for s in self.store.saves()], [a['id']])
        self.assertTrue(os.path.isdir(self.store.save_dir(a['id'])))

    def test_unlisted_save_folder_is_adopted(self):
        a = self._save(1000.0)
        b = self._save(2000.0)
        index = self.store.load_index()
        index['saves'] = [s for s in index['saves'] if s['id'] != a['id']]   # died before the index
        self.store._write_index(index)
        old = time.time() - 2 * store.ORPHAN_AGE
        os.utime(self.store.save_dir(a['id']), (old, old))
        self.store.prune(5, 0, now=time.time())          # (folder ages are real time)
        self.assertEqual([s['id'] for s in self.store.saves()], [b['id'], a['id']])


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='pp_backup_helper_')

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_detach_while_parent_lives_saves_nothing(self):
        r, w = os.pipe()
        reader, writer = os.fdopen(r, 'rb'), os.fdopen(w, 'wb')
        result = {}
        t = threading.Thread(target=lambda: result.setdefault(
            'save', helper.run(self.root, os.getpid(), stream=reader, grace=0.5)))
        t.start()
        protocol.write_message(writer, _meta('A'), _pixels(4, 1.0))
        protocol.write_message(writer, {'op': 'detach'})
        writer.close()
        t.join(10.0)
        self.assertFalse(t.is_alive())
        reader.close()
        self.assertIsNone(result['save'])
        self.assertEqual(store.Store(self.root).saves(), [])

    def test_quit_saves_nothing(self):
        stream = io.BytesIO()
        protocol.write_message(stream, _meta('A'), _pixels(4, 1.0))
        protocol.write_message(stream, {'op': 'quit'})
        stream.seek(0)
        self.assertIsNone(helper.run(self.root, os.getpid(), stream=stream, grace=30.0))

    def _run_with_parent(self, messages, end):
        """A stand-in 'Blender' process; the helper watches it. ``end``: 'kill' (crash) or
        'detach' (normal close: detach, then the parent exits)."""
        parent = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        proc = subprocess.Popen([sys.executable, '-I', HELPER, '--root', self.root, '--pid', str(parent.pid),
                                 '--keep', '2', '--grace', '30'],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for header, payload in messages:
                if header.get('op') == 'sleep':      # let the helper act on what came before
                    time.sleep(header['seconds'])
                    continue
                protocol.write_message(proc.stdin, header, payload)
            if end == 'detach':
                protocol.write_message(proc.stdin, {'op': 'detach'})
            time.sleep(0.5)
            parent.kill()
            parent.wait(10)
            proc.wait(20)
        finally:
            for p in (proc, parent):
                if p.poll() is None:
                    p.kill()
            try:
                proc.stdin.close()
            except OSError:
                pass
        log = proc.stderr.read().decode('utf-8', 'replace')
        proc.stderr.close()
        return log

    def test_crash_writes_save(self):
        log = self._run_with_parent([
            (_meta('Body'), _pixels(4, 0.25)),
            (_meta('Head'), _pixels(4, 0.5)),
            ({'op': 'forget', 'key': '|Head'}, None),
            (_meta('Body'), _pixels(4, 0.75)),        # the newer pixels win
        ], 'kill')
        saves = store.Store(self.root).saves()
        self.assertEqual(len(saves), 1, log)
        save = saves[0]
        self.assertEqual(save['reason'], 'crash')
        self.assertEqual([e['name'] for e in save['images']], ['Body'])
        data = store.Store(self.root).read_pixels(save['id'], save['images'][0])
        self.assertEqual(data, _pixels(4, 0.75).tobytes())
        path = os.path.join(store.Store(self.root).save_dir(save['id']), save['images'][0]['file'])
        with open(path, 'rb') as f:
            self.assertEqual(zlib.decompress(f.read()), data)

    def test_close_after_detach_is_closed(self):
        log = self._run_with_parent([(_meta('Body'), _pixels(4, 0.25))], 'detach')
        saves = store.Store(self.root).saves()
        self.assertEqual([s['reason'] for s in saves], ['closed'], log)

    def test_backup_now_then_quit(self):
        stream = io.BytesIO()
        protocol.write_message(stream, _meta('A'), _pixels(4, 1.0))
        protocol.write_message(stream, {'op': 'save'})
        protocol.write_message(stream, {'op': 'quit'})
        stream.seek(0)
        helper.run(self.root, os.getpid(), stream=stream, grace=30.0)
        self.assertEqual([s['reason'] for s in store.Store(self.root).saves()], ['manual'])

    def test_backup_now_unchanged_then_crash_adds_nothing(self):
        log = self._run_with_parent([(_meta('Body'), _pixels(4, 0.25)), ({'op': 'save'}, None)], 'kill')
        self.assertEqual([s['reason'] for s in store.Store(self.root).saves()], ['manual'], log)

    def test_backup_now_changed_then_crash_adds_crash_save(self):
        log = self._run_with_parent([(_meta('Body'), _pixels(4, 0.25)), ({'op': 'save'}, None),
                                     ({'op': 'sleep', 'seconds': 1.0}, None),
                                     (_meta('Body'), _pixels(4, 0.5))], 'kill')
        self.assertEqual([s['reason'] for s in store.Store(self.root).saves()], ['crash', 'manual'], log)

    def test_no_textures_no_save(self):
        self._run_with_parent([], 'kill')
        self.assertEqual(store.Store(self.root).saves(), [])

    # ---- auto saves (written while Blender runs) ------------------------------------

    def test_auto_save_one_per_session(self):
        cache = helper.Cache(3, 0, autosave=60.0)
        cache.handle(_meta('Body'), _pixels(4, 0.25).tobytes())
        t = cache.last_disk
        self.assertIsNone(helper.auto_save(self.root, cache, now=t + 30.0))       # not yet
        first = helper.auto_save(self.root, cache, now=t + 61.0)
        self.assertEqual(first['reason'], 'auto')
        self.assertIsNone(helper.auto_save(self.root, cache, now=t + 200.0))      # nothing changed
        cache.handle(_meta('Body'), _pixels(4, 0.5).tobytes())
        second = helper.auto_save(self.root, cache, now=cache.last_disk + 61.0)
        saves = store.Store(self.root).saves()
        self.assertEqual([s['id'] for s in saves], [second['id']])               # replaced
        data = store.Store(self.root).read_pixels(second['id'], saves[0]['images'][0])
        self.assertEqual(data, _pixels(4, 0.5).tobytes())
        cache.handle({'op': 'forget', 'key': '|Body'}, b'')                        # saved in Blender
        helper.auto_save(self.root, cache, now=cache.last_disk + 61.0)
        self.assertEqual(store.Store(self.root).saves(), [])

    def test_auto_save_off(self):
        cache = helper.Cache(3, 0, autosave=0)
        cache.handle(_meta('Body'), _pixels(4, 0.25).tobytes())
        self.assertIsNone(helper.auto_save(self.root, cache, now=cache.last_disk + 1e6))

    def test_auto_save_survives_a_power_cut(self):
        """Blender and the helper die together: the auto save is left on disk."""
        parent = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        proc = subprocess.Popen([sys.executable, '-I', HELPER, '--root', self.root, '--pid', str(parent.pid),
                                 '--autosave', '0.3'],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            protocol.write_message(proc.stdin, _meta('Body'), _pixels(4, 0.25))
            deadline = time.time() + 10.0
            while not store.Store(self.root).saves() and time.time() < deadline:
                time.sleep(0.1)
            proc.kill()
            parent.kill()
            proc.wait(10)
            parent.wait(10)
        finally:
            for p in (proc, parent):
                if p.poll() is None:
                    p.kill()
            for stream in (proc.stdin, proc.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
        self.assertEqual([s['reason'] for s in store.Store(self.root).saves()], ['auto'])

    def test_crash_replaces_the_auto_save(self):
        log = self._run_with_parent([({'op': 'config', 'autosave': 0.3}, None),
                                     (_meta('Body'), _pixels(4, 0.25)),
                                     ({'op': 'sleep', 'seconds': 1.5}, None),
                                     (_meta('Body'), _pixels(4, 0.5))], 'kill')
        self.assertIn("auto save", log)
        saves = store.Store(self.root).saves()
        self.assertEqual([s['reason'] for s in saves], ['crash'], log)
        data = store.Store(self.root).read_pixels(saves[0]['id'], saves[0]['images'][0])
        self.assertEqual(data, _pixels(4, 0.5).tobytes())


if __name__ == '__main__':
    unittest.main()
