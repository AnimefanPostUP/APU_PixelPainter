"""Tests of the Backup window's views (backup/views.py, stdlib only): days of the saves,
day labels, and which rows of a save belong to the current object's images.

    python -m unittest discover -s tests -v
"""

import os
import sys
import time
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
_PACKAGE = os.path.basename(_ADDON_DIR)

import importlib  # noqa: E402

views = importlib.import_module(f'{_PACKAGE}.backup.views')


def _at(y, m, d, hh=12):
    return time.mktime((y, m, d, hh, 0, 0, 0, 0, -1))


def _save(sid, ts, images=()):
    return {'id': sid, 'timestamp': ts, 'images': list(images)}


class DaysTest(unittest.TestCase):
    def test_days_newest_first_and_on_day(self):
        saves = [_save('c', _at(2026, 11, 29, 9)), _save('b', _at(2026, 11, 28, 23)),
                 _save('a', _at(2026, 11, 28, 1)), _save('z', _at(2026, 10, 3))]
        self.assertEqual(views.days(saves), ['2026-11-29', '2026-11-28', '2026-10-03'])
        self.assertEqual([s['id'] for s in views.on_day(saves, '2026-11-28')], ['b', 'a'])

    def test_day_labels(self):
        self.assertEqual(views.day_label('2026-11-29', today='2026-11-29'), "Today")
        self.assertEqual(views.day_label('2026-11-28', today='2026-11-29'), "Yesterday")
        self.assertEqual(views.day_label('2026-03-01', today='2026-03-02'), "Yesterday")   # month change
        self.assertEqual(views.day_label('2026-11-05', today='2026-11-29'), "Nov 5")

    def test_save_without_timestamp(self):
        self.assertEqual(views.day_of({'created': '2026-11-27T14:30:05'}), '2026-11-27')


class MatchTest(unittest.TestCase):
    IMAGES = [
        {'name': 'Body', 'image_uid': 'u-body'},
        {'name': 'Tex', 'image_uid': 'u-tex', 'bundle_uid': 'u-tex', 'role': 'composite', 'stack': '{}'},
        {'name': 'Tex.Background', 'bundle_uid': 'u-tex', 'role': 'layer', 'uid': 'l1'},
        {'name': 'Other', 'image_uid': 'u-other'},
    ]

    def test_by_name(self):
        rows = views.matching_rows(_save('s', 0.0, self.IMAGES), {'Body'}, set())
        self.assertEqual([r['name'] for r in rows], ['Body'])

    def test_renamed_texture_matches_by_uid(self):
        rows = views.matching_rows(_save('s', 0.0, self.IMAGES), {'Body.renamed'}, {'u-body'})
        self.assertEqual([r['name'] for r in rows], ['Body'])

    def test_texture_with_layers_is_one_row(self):
        rows = views.matching_rows(_save('s', 0.0, self.IMAGES), set(), {'u-tex'})
        self.assertEqual([(r['kind'], r['name']) for r in rows], [('bundle', 'Tex')])

    def test_nothing_current(self):
        self.assertEqual(views.matching_rows(_save('s', 0.0, self.IMAGES), set(), set()), [])


if __name__ == '__main__':
    unittest.main()
