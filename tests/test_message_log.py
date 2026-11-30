"""Tests of the message logs (model/message_log.py) and the Log window / log button
(ui/pen/windows/log.py, no drawing), and of the crash notice's data (backup/store.py:
``crashed``, ``pid_alive``, seen saves).

    python -m unittest discover -s tests -v
"""

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

_ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PACKAGE = os.path.basename(_ADDON_DIR)
sys.path.insert(0, os.path.dirname(_ADDON_DIR))
sys.modules.setdefault('bpy', types.ModuleType('bpy'))  # the package __init__ imports bpy

ml = importlib.import_module(f'{_PACKAGE}.model.message_log')
logwin = importlib.import_module(f'{_PACKAGE}.ui.pen.windows.log')
store = importlib.import_module(f'{_PACKAGE}.backup.store')
kit = importlib.import_module(f'{_PACKAGE}.ui.kit')


class MessageLogTest(unittest.TestCase):
    def setUp(self):
        self.log = ml.MessageLog('test', "Test")

    def test_info_leaves_no_dot(self):
        self.log.add(ml.INFO, "Added 'Layer 1'", now=0.0)
        self.assertEqual(self.log.indicator(now=0.1), (None, False, False))
        self.assertEqual(len(self.log.entries), 1)

    def test_warning_blinks_twice_in_two_seconds_then_stays(self):
        self.log.add(ml.WARNING, "Layer 'A' is locked", now=10.0)
        lit = [self.log.indicator(now=10.0 + t)[1] for t in (0.1, 0.6, 1.1, 1.6)]
        self.assertEqual(lit, [True, False, True, False])               # on, off, on, off
        self.assertTrue(self.log.indicator(now=10.5)[2])                # still animating
        self.assertEqual(self.log.indicator(now=12.5), (ml.WARNING, True, False))   # then steady orange

    def test_error_is_red_and_not_covered_by_a_warning(self):
        self.log.add(ml.ERROR, "Layer image missing", now=0.0)
        self.log.add(ml.WARNING, "No texture", now=1.0)
        self.assertEqual(self.log.indicator(now=1.1), (ml.ERROR, True, False))

    def test_reading_clears_until_the_next_message(self):
        self.log.add(ml.ERROR, "broken", now=0.0)
        self.log.mark_read()
        self.assertEqual(self.log.indicator(now=1.0)[0], None)
        self.log.add(ml.INFO, "fine", now=2.0)
        self.assertEqual(self.log.indicator(now=2.1)[0], None)
        self.log.add(ml.WARNING, "refused", now=3.0)
        self.assertEqual(self.log.indicator(now=6.0)[0], ml.WARNING)

    def test_repeats_count_up(self):
        for t in (0.0, 1.0, 2.0):
            self.log.add(ml.WARNING, "Layer 'A' is locked", now=t, wall=100.0 + t)
        self.log.add(ml.WARNING, "Layer 'A' is locked", now=20.0)        # later: a new entry
        self.assertEqual([e.count for e in self.log.entries], [3, 1])
        self.assertEqual(self.log.counts()[ml.WARNING], 2)

    def test_listeners_and_registry(self):
        heard = []
        ml.listeners.append(heard.append)
        try:
            log = ml.get('unit_test_channel', "Unit")
            self.assertIs(ml.get('unit_test_channel'), log)
            log.info("hello")
            self.assertEqual(heard, [log])
        finally:
            ml.listeners.remove(heard.append)

    def test_max_entries(self):
        log = ml.MessageLog('small', max_entries=3)
        for i in range(5):
            log.add(ml.INFO, f"m{i}", now=float(i * 10))
        self.assertEqual([e.text for e in log.newest_first()], ["m4", "m3", "m2"])


class FakeActions:
    def __init__(self):
        self.state = {}

    def get_state(self, key):
        return self.state.get(key)

    def set_state(self, key, value):
        self.state[key] = value

    def panel_open(self, name):
        return bool(self.state.get(f'pen_{name}_panel'))


class FakeBar:
    def __init__(self):
        self.actions = FakeActions()
        self.confirmed = None

    def confirm(self, lines, action, label):
        self.confirmed = lines
        action()

    def log_window_shows(self, channel):
        return self.actions.panel_open('log') and self.actions.get_state('pen_log_channel') == channel

    def open_log(self, channel):
        self.actions.set_state('pen_log_channel', channel)
        self.actions.set_state('pen_log_panel', True)
        ml.get(channel).mark_read()


class LogWindowTest(unittest.TestCase):
    def setUp(self):
        self.channel = 'window_test'
        ml.get(self.channel, "Window Test").clear()
        self.bar = FakeBar()
        self.bar.actions.state['pen_log_channel'] = self.channel
        self.menu = logwin.LogMenu(self.bar)
        self.log = self.menu.log()

    def test_pages_newest_first(self):
        for i in range(logwin.ROWS + 3):
            self.log.add(ml.INFO, f"message {i}", now=float(i * 10))
        self.assertEqual(self.menu.pager.pages(), 2)
        self.assertEqual(self.menu._entry(0).text, f"message {logwin.ROWS + 2}")
        self.menu.pager.turn(1)
        self.assertEqual(self.menu._entry(0).text, "message 2")
        self.assertIsNone(self.menu._entry(3))
        self.assertIn("11 infos", self.menu._summary())

    def test_clear_asks_and_empties(self):
        self.log.add(ml.ERROR, "x", now=0.0)
        self.menu.clear()
        self.assertIsNotNone(self.bar.confirmed)
        self.assertEqual(len(self.log.entries), 0)
        self.assertIsNone(self.log.unread)

    def test_button_opens_its_channel_and_reads_it(self):
        button = logwin.LogButton(self.bar, self.channel)
        self.assertEqual(button.key, "WINDOW_TEST_LOG")
        self.log.add(ml.ERROR, "broken", now=0.0)
        self.assertFalse(button.is_selected)
        button.activate()
        self.assertTrue(button.is_selected)
        self.assertIsNone(self.log.unread)

    def test_layout_measures(self):
        w, h = self.menu.content.measure(kit.Theme())
        self.assertGreater(w, 0.0)
        self.assertGreater(h, 0.0)

    def test_text_wraps_in_two_lines(self):
        lines = logwin._lines("one two three four five six seven", 10, 2)
        self.assertEqual(lines, ["one two", "three fou…"])
        self.assertEqual(logwin._lines("short", 10), ["short"])
        self.assertEqual(logwin._lines("x" * 25, 10), ["x" * 10, "x" * 9 + "…"])


class CrashNoticeTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='pp_notice_test_')
        self.store = store.Store(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_pid_alive(self):
        self.assertTrue(store.pid_alive(os.getpid()))
        proc = subprocess.Popen([sys.executable, '-c', 'pass'])
        proc.wait(10)
        self.assertFalse(store.pid_alive(proc.pid))
        self.assertFalse(store.pid_alive(None))

    def test_crashed_saves(self):
        saves = [{'id': 'a', 'reason': 'crash'}, {'id': 'b', 'reason': 'closed'},
                 {'id': 'c', 'reason': 'auto', 'pid': 111}, {'id': 'd', 'reason': 'auto', 'pid': 222},
                 {'id': 'e', 'reason': 'auto', 'pid': 333}, {'id': 'f', 'reason': 'auto'},
                 {'id': 'g', 'reason': 'manual'}]
        alive = lambda pid: pid == 222                  # another Blender still running
        found = store.crashed(saves, alive=alive, own_pid=333)
        self.assertEqual([s['id'] for s in found], ['a', 'c'])   # power cut: c

    def test_seen_ids_and_pid_in_save(self):
        meta = {'op': 'image', 'key': '|A', 'name': 'A', 'width': 1, 'height': 1, 'channels': 4,
                'dtype': 'float32', 'nbytes': 16}
        save = self.store.write_save([(meta, store.compress(b'\0' * 16))], 'crash', pid=4242)
        self.assertEqual(self.store.saves()[0]['pid'], 4242)
        self.assertEqual(self.store.seen(), set())
        self.store.mark_seen([save['id'], 'gone'])
        self.assertEqual(self.store.seen(), {save['id']})        # unknown ids are dropped


if __name__ == '__main__':
    unittest.main()
