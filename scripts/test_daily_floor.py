"""日本時間の集計と自動補充の順序を、保存台帳だけで検査する。"""
import contextlib
from datetime import datetime
import io
import os
import sys
import unittest
from unittest.mock import Mock, patch

import daily_floor

NOW = datetime.fromisoformat('2026-11-26T16:30:00+09:00')


def row(video_id, at, **fields):
    return dict(video_id=video_id, published_at=at, **fields)


class DailyFloor(unittest.TestCase):
    def test_counts_jst_reservations_and_longform(self):
        records = {
            'asset': {
                'before': row('a','2026-11-25T14:59:59Z'),
                'first': row('b','2026-11-25T15:00:00Z'),
                'last': row('c','2026-11-26T14:59:59Z'),
                'after': row('d','2026-11-26T15:00:00Z'),
                'held': row('e','2026-11-26T00:00:00Z', held=True),
                'private': row('f','2026-11-26T00:00:00Z', privacy='private'),
            },
            'soccer_club_topic': {
                'previous_upload': row('g','2026-11-25T12:00:00Z', publish_at='2026-11-26T12:00:00Z', privacy='private'),
                'tomorrow': row('h','2026-11-26T00:00:00Z', publish_at='2026-11-26T15:00:00Z'),
            },
            'longform': {'first':row('i','2026-11-26T05:00:00Z')},
        }
        short, long = daily_floor.count_by_kind(records, NOW.date())
        self.assertEqual(short, {'asset':2, 'soccer_club_topic':1})
        self.assertEqual(long, {'longform':1})

    def test_off_and_publish_disabled_cannot_dispatch(self):
        for enabled, publishing in ((False, True), (True, False)):
            with self.subTest(enabled=enabled, publishing=publishing):
                actions = Mock()
                snapshot = Mock(return_value=({}, {}, {}))
                with patch.object(daily_floor.club, 'candidates', return_value=[{'topic_key':'match:topic'}]):
                    day, shorts, long, available, notes = daily_floor.check_day(
                        snapshot, lambda: NOW, enabled, publishing, actions)
                self.assertEqual((day, shorts, long, available), (NOW.date(), {}, {}, 1))
                self.assertTrue(notes)
                self.assertFalse(actions.mock_calls)

    def test_waits_for_each_run_and_recounts_before_dispatch(self):
        events = []
        records = {'asset': {'existing':row('first',NOW.isoformat())}, 'soccer_club_topic':{}}
        actions = Mock()
        actions.dispatch.side_effect = lambda key, day: events.append(('dispatch',key)) or key

        def wait(run, _deadline):
            events.append(('wait',run))
            records['soccer_club_topic'][run] = row(run,NOW.isoformat())
            return 'success'

        actions.wait.side_effect = wait
        docs = [{'topic_key':'a:keeper'}, {'topic_key':'b:early-goals'}, {'topic_key':'c:rematch'}]
        with patch.object(daily_floor.club, 'candidates', return_value=docs), patch.object(
                daily_floor.club, 'reservation', return_value=NOW):
            _, count, _, _, notes = daily_floor.check_day(lambda **_: (records, {}, {}), lambda: NOW, True, True, actions)
        self.assertEqual(sum(count.values()), 3)
        self.assertEqual(events, [('dispatch','a:keeper'), ('wait','a:keeper'),
                                  ('dispatch','b:early-goals'), ('wait','b:early-goals')])
        self.assertEqual(notes, [])

    def test_stock_fills_only_after_club_topics(self):
        """12/7・15・19 は0本だった。クラブ戦の話題が無い日は、期限内の分析の作り置きを出す。"""
        materials = dict(events={'old': dict(stock_until='2026-11-25'), 'late': dict(stock_until='2026-12-20'),
                                 'soon': dict(stock_until='2026-11-28'), 'done': dict(stock_until='2026-12-01'), 'manual': {}})
        ledger = {'analysis-done': {}}
        self.assertEqual(daily_floor.stock_topics(materials, ledger, NOW.date()), ['analysis-soon', 'analysis-late'])
        records = {'asset': {'existing': row('first', NOW.isoformat())}, 'soccer_club_topic': {}, 'soccer_analysis_topic': {}}
        actions, done = Mock(), []
        actions.dispatch.side_effect = lambda key, day: key
        actions.dispatch_stock.side_effect = lambda key: key

        def wait(run, _deadline):
            done.append(run)
            records['soccer_analysis_topic' if run.startswith('analysis-') else 'soccer_club_topic'][run] = row(run, NOW.isoformat())
            return 'success'

        actions.wait.side_effect = wait
        stock = lambda day, refresh: daily_floor.stock_topics(materials, {**ledger, **records['soccer_analysis_topic']}, day)
        with patch.object(daily_floor.club, 'candidates', return_value=[{'topic_key': 'a:keeper'}]), patch.object(
                daily_floor.club, 'reservation', return_value=NOW):
            daily_floor.check_day(lambda **_: (records, {}, {}), lambda: NOW, True, True, actions, stock)
        self.assertEqual(done, ['a:keeper', 'analysis-soon'])


    def test_a_late_run_after_midnight_only_counts(self):
        """16:30・21:40 の予定が日付をまたいで来ていた（12/19〜12/23）。始まったばかりの日を0本と見て作り置きを使わない。"""
        actions = Mock()
        with patch.object(daily_floor.club, 'candidates', return_value=[]):
            _, _, _, _, notes = daily_floor.check_day(lambda **_: ({}, {}, {}), lambda: NOW.replace(hour=0, minute=12), True, True, actions, lambda day, refresh: ['analysis-soon'])
        self.assertFalse(actions.mock_calls)
        self.assertEqual(notes, ['16時より前なので、数えるだけ'])

    def test_the_report_of_a_short_day_reaches_its_end(self):
        """12/24 0:01、3本に足りない日の報告だけが、在庫の数えで落ちていた（数える関数の名前を上書き）。"""
        files = {daily_floor.STOCK: dict(events=dict(one=dict(stock_until='2099-01-01'))), daily_floor.STOCK_LEDGER: {}}
        env = dict(COLLESPO_DAILY_FLOOR='on', COLLESPO_CLUB_TOPICS_PUBLISH='true', GITHUB_REPOSITORY='a/b', GH_TOKEN='x',
                   GITHUB_API_URL='https://example.invalid', GITHUB_STEP_SUMMARY='')
        done = daily_floor.subprocess.CompletedProcess([], 0, stdout='0\n', stderr='')
        out = io.StringIO()
        with patch.dict(os.environ, env), patch.object(daily_floor.club.national, 'read', side_effect=files.get), patch.object(
                daily_floor.subprocess, 'run', return_value=done) as run, patch.object(
                daily_floor, 'check_day', return_value=(NOW.date(), daily_floor.Counter(), daily_floor.Counter(), 0, ['数えるだけ'])), contextlib.redirect_stdout(out):
            daily_floor.main(['--ref', 'main'])
        self.assertIn('あと3本。資産在庫0・クラブ戦候補0・分析の作り置き1。数えるだけ', out.getvalue())
        self.assertEqual(run.call_count, 1)      # 取り寄せていない main を読みに行かない


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
