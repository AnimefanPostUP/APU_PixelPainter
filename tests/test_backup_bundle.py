"""Tests of the backup's layer bundles (backup/bundle.py, stdlib only): grouping a save's
entries, describing rows, remapping the stack for copies.

    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest

_BACKUP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backup')
sys.path.insert(0, _BACKUP_DIR)

import bundle  # noqa: E402
import helper  # noqa: E402
import store   # noqa: E402

STACK = json.dumps({'uid': 's1', 'active': 1, 'layers': [
    {'uid': 'a', 'name': 'Background', 'mask': ''},
    {'uid': 'b', 'name': 'Ink', 'mask': 'm'},
]})


def _entries():
    base = {'bundle': 'Tex', 'bundle_uid': 's1', 'width': 8, 'height': 4}
    return [
        {'name': 'Other', 'width': 2, 'height': 2},
        dict(base, name='Tex.Ink.mask', role='mask', uid='m', layer='Ink'),
        dict(base, name='Tex.Ink', role='layer', uid='b', layer='Ink'),
        dict(base, name='Tex', role='composite', stack=STACK),
        dict(base, name='Tex.Background', role='layer', uid='a', layer='Background'),
        {'name': 'Lost.Layer', 'bundle': 'Lost', 'bundle_uid': 'zz', 'role': 'layer', 'uid': 'q'},
    ]


class BundleTest(unittest.TestCase):
    def test_group(self):
        rows = bundle.group(_entries())
        self.assertEqual([(r['kind'], r['name']) for r in rows],
                         [('bundle', 'Tex'), ('image', 'Other'), ('image', 'Lost.Layer')])
        tex = bundle.find(rows, 'Tex')
        self.assertEqual([e['uid'] for e in tex['members']], ['a', 'b', 'm'])   # stack order
        self.assertEqual(bundle.layer_count(tex), 2)

    def test_describe(self):
        rows = bundle.group(_entries())
        self.assertEqual(bundle.describe(bundle.find(rows, 'Tex')), "Tex  8 x 4  + 2 layers")
        self.assertEqual(bundle.describe(bundle.find(rows, 'Other')), "Other  2 x 2")

    def test_plain_saves_are_unchanged(self):
        rows = bundle.group([{'name': 'A'}, {'name': 'B'}])
        self.assertEqual([r['name'] for r in rows], ['A', 'B'])
        self.assertIsNone(bundle.find(rows, 'C'))

    def test_remap_stack(self):
        out = json.loads(bundle.remap_stack(STACK, {'a': 'A', 'b': 'B', 'm': 'M'}, 's2'))
        self.assertEqual(out['uid'], 's2')
        self.assertEqual([(l['uid'], l['mask']) for l in out['layers']], [('A', ''), ('B', 'M')])
        self.assertEqual(out['active'], 1)


class HelperKeepsBundlesTest(unittest.TestCase):
    """A bundle's metadata goes through the helper's RAM cache and the save on disk
    unchanged, and every image's pixels read back byte for byte."""

    def test_round_trip(self):
        import array
        import shutil
        import tempfile
        root = tempfile.mkdtemp(prefix="pp_bundle_store_")
        self.addCleanup(shutil.rmtree, root, True)
        cache = helper.Cache(keep=3, days=0)
        payloads = {}
        for i, entry in enumerate(_entries()[1:5]):          # the Tex bundle: composite, layers, mask
            w, h = entry['width'], entry['height']
            data = array.array('f', [float(i)] * (w * h * 4)).tobytes()
            header = dict(entry, op='image', key=f"blend|{entry['name']}", channels=4, dtype='float32',
                          nbytes=len(data))
            cache.handle(header, data)
            payloads[entry['name']] = data
        saved = store.Store(root).write_save(cache.snapshot()[0], 'crash', blend="p.blend")
        loaded = store.Store(root).find(saved['id'])
        rows = bundle.group(loaded['images'])
        self.assertEqual([r['kind'] for r in rows], ['bundle'])
        tex = rows[0]
        self.assertEqual(tex['composite']['stack'], STACK)
        self.assertEqual([e['uid'] for e in tex['members']], ['a', 'b', 'm'])
        for entry in [tex['composite'], *tex['members']]:
            self.assertEqual(store.Store(root).read_pixels(saved['id'], entry), payloads[entry['name']])
            self.assertNotIn('op', entry)
            self.assertNotIn('key', entry)


if __name__ == '__main__':
    unittest.main()
