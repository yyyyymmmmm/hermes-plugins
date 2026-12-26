import unittest
from types import SimpleNamespace as NS
from inkbot_title_clock.clock import format_title
from inkbot_title_clock import AutoTitler


class ClockTest(unittest.TestCase):
    def test_beijing_rollover(self):
        self.assertEqual(format_title('产品|验收', 1704038400), '产品｜验收｜24-01-01｜00-00')

    def test_stale_or_duplicate(self):
        expected = '网络｜排查｜24-01-01｜00-00'
        for text in ['网络｜排查｜00-01-01｜01-01 (9)', expected, '网络｜排查']:
            self.assertEqual(format_title(text, 1704038400), expected)

    def test_no_time(self):
        for value in [None, 0, -1, float('nan')]:
            self.assertIsNone(format_title('测试｜时间', value))

    def test_manual(self):
        db = NS(get_session_title_source=lambda sid: 'user',
                sanitize_title=str, creation_time=lambda sid: 1704038400)
        self.assertIsNone(AutoTitler(None, {})._write(db, 'a', '工具｜检查'))

    def test_collision(self):
        db = NS(get_session_title_source=lambda sid: 'derived', sanitize_title=str,
                creation_time=lambda sid: 1704038400,
                title_holder=lambda value, excluding: None if value.endswith('(2)') else 'b',
                set_auto_title=lambda sid, title, source: True)
        self.assertEqual(AutoTitler(None, {})._write(db, 'a', '工具｜检查'),
                         '工具｜检查｜24-01-01｜00-00 (2)')
