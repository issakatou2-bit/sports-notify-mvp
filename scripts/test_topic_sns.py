"""公開済みの話題のショートだけを、媒体ごとに1回渡す。"""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch

import buffer_daily as bd
import topic_sns as t

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
SERVICES = ('twitter', 'instagram', 'tiktok')


def rec(publish, title='町野修斗が先発しない7試合は全敗 #Shorts', **more):
    return dict(dict(video_id='hMIS-sy_gLg', title=title, published_at='2026-12-25T07:46:17+00:00', publish_at=publish, privacy='public', duration_seconds=44.6), **more)


class Due(unittest.TestCase):
    def rows(self, record, kind='soccer_analysis_topic', deliveries=(), now=NOW):
        return t.due({kind: {'401879202:keeper': record}}, dict.fromkeys(deliveries, {'state': 'sent'}), SERVICES, now)

    def test_only_shorts_that_went_public_recently(self):
        self.assertEqual(len(self.rows(rec('2026-12-26T09:00:00Z'))), 1)
        self.assertEqual(self.rows(rec('2026-12-26T13:00:00Z')), [])                      # 予約中
        self.assertEqual(self.rows(rec('2026-12-24T10:00:00Z')), [])                      # 了承の前
        self.assertEqual(self.rows(rec('2026-12-26T09:00:00Z'), now=NOW+timedelta(days=3)), [])
        self.assertEqual(self.rows(rec('2026-12-26T09:00:00Z', privacy='private')), [])
        self.assertEqual(self.rows(rec('2026-12-26T09:00:00Z'), kind='soccer_goal_short'), [])   # 別の仕組みが送る

    def test_a_service_already_in_the_ledger_is_never_sent_again(self):
        row = self.rows(rec('2026-12-26T09:00:00Z'))[0]
        self.assertEqual(row['name'].count(':'), 0)
        base = row['day']+':'+row['name']+':'
        self.assertEqual(self.rows(rec('2026-12-26T09:00:00Z'), deliveries=[base+'twitter', base+'tiktok'])[0]['services'], ['instagram', 'bluesky'])
        self.assertEqual(self.rows(rec('2026-12-26T09:00:00Z'), deliveries=[base+s for s in (*SERVICES, 'bluesky')]), [])

    def test_every_recorded_title_fits_each_service(self):
        records = json.loads((t.ROOT/'data/published_videos.json').read_text(encoding='utf-8'))
        checked = 0
        for kind in t.KINDS:
            for key, record in list(records.get(kind, {}).items())[-12:]:
                row = dict(kind=kind, name='topic_test', day='2026-12-26', record=record, services=[*SERVICES, 'bluesky'])
                texts = t.texts_of(row, dict(title=record['title'], description=''))
                self.assertLessEqual(bd.x_weight(texts['twitter']), 280)
                self.assertLessEqual(len(texts['bluesky']), 300)
                for text in texts.values():
                    self.assertIn('https://www.youtube.com/watch?v='+record['video_id'], text)
                    self.assertNotIn('#Shorts', text)
                checked += 1
        self.assertGreater(checked, 20)


class Source(unittest.TestCase):
    def test_the_run_is_the_one_that_recorded_the_video(self):
        row = dict(kind='soccer_analysis_topic', record=rec('2026-12-26T09:00:00Z'))
        def run(ident, start, end, branch='main'):
            return dict(id=ident, created_at=start, updated_at=end, head_branch=branch)
        runs = [run(1, '2026-12-25T07:31:20Z', '2026-12-25T07:47:00Z'), run(2, '2026-12-25T04:20:24Z', '2026-12-25T04:31:00Z')]
        with patch.object(bd, 'github', return_value={'workflow_runs': runs}):
            self.assertEqual(t.source_run(row)['id'], 1)
        with patch.object(bd, 'github', return_value={'workflow_runs': runs[1:]}), self.assertRaises(ValueError):
            t.source_run(row)

    def test_nothing_is_posted_while_the_video_is_private_or_without_publish(self):
        row = dict(kind='soccer_analysis_topic', name='topic_x', day='2026-12-26', record=rec('2026-12-26T09:00:00Z'), services=[*SERVICES, 'bluesky'])
        with patch.object(bd, 'submit_once') as submit, patch.object(t.asset_sns, 'bsky_once') as sky:
            with patch.object(bd, 'verify_youtube', side_effect=bd.VideoNotPublic('予約中')):
                self.assertEqual(t.deliver(row, None, True), [])
            with patch.object(bd, 'verify_youtube', return_value=dict(title=row['record']['title'])), \
                    patch.object(t, 'source_run', return_value=dict(id=1)), patch.object(t, 'fetch_video', return_value='x'):
                self.assertEqual(t.deliver(row, None, False), [])
            submit.assert_not_called()
            sky.assert_not_called()

    def test_one_failing_service_does_not_stop_the_others(self):
        row = dict(kind='soccer_analysis_topic', name='topic_x', day='2026-12-26', record=rec('2026-12-26T09:00:00Z'), services=[*SERVICES, 'bluesky'])
        def submit(ledger, key, payload, metadata):
            if key.endswith('instagram'):
                raise RuntimeError('busy')
            return dict(status='sending')
        with patch.object(bd, 'verify_youtube', return_value=dict(title=row['record']['title'])), patch.object(t, 'source_run', return_value=dict(id=1)), \
                patch.object(t, 'fetch_video', return_value='x'), patch.object(bd, 'host_video', return_value='https://example.test/a.mp4'), \
                patch.object(bd, 'submit_once', side_effect=submit) as sent, patch.object(t.asset_sns, 'bsky_once') as sky:
            self.assertEqual(t.deliver(row, object(), True), ['2026-12-26:topic_x:instagram'])
        self.assertEqual(sent.call_count, 3)
        sky.assert_called_once()


if __name__ == '__main__':
    unittest.main(argv=[__file__])
