"""最初の10秒で残った割合の計算。通信なし。"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_analytics as fa

CURVE = [((i + 1) / 100, 1.2 - i / 100) for i in range(100)]


class Hold(unittest.TestCase):
    def test_seconds_are_read_from_the_length(self):
        h = fa.hold_at(CURVE, 50)
        self.assertEqual((h['s3'], h['s10'], h['s20'], h['seconds']), (115, 101, 81, 50))

    def test_a_point_after_the_end_is_not_invented(self):
        self.assertNotIn('s20', fa.hold_at(CURVE, 18))

    def test_nothing_is_said_without_a_curve_or_length(self):
        self.assertIsNone(fa.hold_at([], 50))
        self.assertIsNone(fa.hold_at(CURVE, 0))

    def test_only_recent_videos_are_asked(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'v.json'
            p.write_text(json.dumps({'a': {'1': {'video_id': 'new', 'publish_at': '2026-12-20T09:00:00Z'},
                                           '2': {'video_id': 'old', 'published_at': '2026-11-01T09:00:00+00:00'}},
                                     'note': 'x'}), encoding='utf-8')
            self.assertEqual(fa.recent_ids(dt.date(2026, 12, 29), str(p)), {'new': 'a'})


if __name__ == '__main__':
    unittest.main(argv=[__file__])
