"""ESPN の日程は1日ずつ取る。範囲（開始-終了）の指定は 400 で断られる（12/22）。"""
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import soccer_now
import soccer_result_context as context
import soccer_results as results


def event(ident, day):
    sides = [dict(homeAway=s, team=dict(displayName=n)) for s, n in (('home', 'Arsenal'), ('away', 'Chelsea'))]
    status = dict(type=dict(completed=False, state='pre', name='STATUS_SCHEDULED'))
    return dict(id=ident, date=day+'T20:00Z', competitions=[dict(competitors=sides, status=status)])


class SingleDays(unittest.TestCase):
    def setUp(self):
        self.asked = []

    def answer(self, url, *args, **kwargs):
        asked = re.search(r'dates=([^&]+)', url).group(1)
        self.assertRegex(asked, r'^\d{8}$')
        self.asked.append(asked)
        return dict(events=[event('1', '2026-12-24')] if asked == '20261224' else [])

    def test_next_cup_match_is_found(self):
        with patch.object(results, 'fetch_json', self.answer):
            preview = dict(games=[dict(competition_code='FAC', home='Arsenal', away='Chelsea')])
            _, _, upcoming = context.after_context(dict(date_jst='2026-12-21'), preview)
        self.assertEqual([(g['home'], g['start_utc']) for g in upcoming], [('Arsenal', '2026-12-24T20:00Z')])
        self.assertEqual(len(self.asked), 8)

    def test_live_board_asks_three_days(self):
        with patch.object(results, 'fetch_json', self.answer), patch.object(results, 'LEAGUES', dict(PL='eng.1')):
            soccer_now.live_boards(datetime(2026, 12, 23, 12, tzinfo=timezone.utc))
        self.assertEqual(self.asked, ['20261222', '20261223', '20261224'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
