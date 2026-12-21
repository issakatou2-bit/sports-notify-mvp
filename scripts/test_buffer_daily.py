import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from contextlib import ExitStack

import buffer_daily as daily


class RecentPostsRecovery(unittest.TestCase):
    def page(self, posts=(), more=False, cursor=None):
        return {'posts': {'edges': [{'node': p} for p in posts],
                          'pageInfo': {'hasNextPage': more, 'endCursor': cursor}}}

    def ledger(self, rows):
        ledger = daily.Ledger.__new__(daily.Ledger)
        ledger.data = {'version': 1, 'deliveries': rows}
        ledger.set = lambda key, value: ledger.data['deliveries'].__setitem__(key, value)
        return ledger

    def test_page_is_retried_once_without_repeating_previous_page(self):
        first = dict(id='p1', text='first', status='sent')
        second = dict(id='p2', text='second', status='sending')
        with patch.object(daily, 'graphql', side_effect=[self.page([first], True, 'cursor'),
                         RuntimeError('private-token'), self.page([second])]) as api, \
             patch.object(daily.time, 'sleep'), patch('sys.stdout', new_callable=io.StringIO) as log:
            self.assertEqual(daily.recent_posts('x'), [first, second])
        self.assertEqual(api.call_count, 3)
        self.assertEqual(api.call_args_list[1], api.call_args_list[2])
        self.assertNotIn('private-token', log.getvalue())

    def test_double_failure_warns_and_never_creates_a_post(self):
        ledger = self.ledger({})
        with patch.object(daily, 'graphql', side_effect=RuntimeError('private-token')) as api, \
             patch.object(daily.time, 'sleep'), patch('sys.stdout', new_callable=io.StringIO) as log:
            with self.assertRaises(daily.RecentPostsUnavailable):
                daily.submit_once(ledger, 'key', dict(channelId='x', text='today'), {})
        self.assertEqual(api.call_count, 2)
        self.assertTrue(all('mutation' not in c.args[0] for c in api.call_args_list))
        self.assertEqual(ledger.data['deliveries'], {})
        self.assertIn('::warning::', log.getvalue()); self.assertNotIn('private-token', log.getvalue())

    def test_refresh_preserves_sent_and_continues_other_channels(self):
        prefix = '2026-10-15:daily:'
        sent = dict(state='sent', post_id='x1', external_link='https://x.com/receipt')
        ledger = self.ledger({prefix+'twitter': dict(sent),
                              prefix+'instagram': dict(state='sending', post_id='i1'),
                              prefix+'tiktok': dict(state='sending', post_id='t1')})
        def query(channel):
            if channel == daily.CHANNELS['instagram']:
                raise daily.RecentPostsUnavailable()
            self.assertEqual(channel, daily.CHANNELS['tiktok'])
            return [dict(id='t1', text='today', status='sent', externalLink='https://tiktok.com/receipt')]
        with patch.object(daily, 'recent_posts', side_effect=query), patch.object(daily.time, 'sleep'):
            unavailable = daily.refresh_deliveries(ledger, '2026-10-15', 'daily', daily.CHANNELS)
        self.assertEqual(unavailable, {'instagram'})
        self.assertEqual(ledger.data['deliveries'][prefix+'twitter'], sent)
        self.assertEqual(ledger.data['deliveries'][prefix+'instagram']['state'], 'sending')
        self.assertEqual(ledger.data['deliveries'][prefix+'tiktok']['state'], 'sent')

    def test_reconcile_double_failure_keeps_durable_records(self):
        entry = dict(state='sending', post_id='i1')
        ledger = self.ledger({'2026-10-15:daily:instagram': dict(entry)})
        with patch.object(daily, 'Ledger', return_value=ledger), \
             patch.object(daily, 'graphql', side_effect=RuntimeError('private-token')) as api, \
             patch.object(daily.time, 'sleep'), patch('sys.stdout', new_callable=io.StringIO):
            daily.reconcile()
        self.assertEqual(api.call_count, 2)
        self.assertEqual(ledger.data['deliveries']['2026-10-15:daily:instagram'], entry)

    def test_main_keeps_success_after_confirmation_outage(self):
        day = '2026-10-15'; record = dict(video_id='abc12345678', title='title')
        ledger = self.ledger({day+':daily:twitter': dict(state='sent', post_id='x1'),
                              day+':daily:instagram': dict(state='sending', post_id='i1')})
        available = [dict(id=daily.CHANNELS[s], service=s, name='collespo_jp')
                     for s in ('twitter', 'instagram')]
        def graphql(query, *args):
            if 'channels(input' in query:
                return dict(channels=available)
            raise RuntimeError('private-token')
        def github(path, *args, **kwargs):
            if path.endswith('/artifacts'):
                return dict(artifacts=[dict(name=daily.SOURCES['daily'][1], expired=False, size_in_bytes=10, id=1)])
            return dict(id=1)
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            summary = Path(directory) / 'summary.md'
            for name, kwargs in {
                'Ledger': dict(return_value=ledger), 'github': dict(side_effect=github),
                'select_record': dict(return_value=(day, record)),
                'verify_youtube': dict(return_value=dict(title='title')),
                'extract_video': dict(return_value='digest'), 'verify_media': dict(return_value=51),
                'host_video': dict(return_value='https://example.test/video'),
                'submit_once': dict(return_value=dict(id='existing')),
                'graphql': dict(side_effect=graphql),
            }.items():
                stack.enter_context(patch.object(daily, name, **kwargs))
            stack.enter_context(patch.object(daily.time, 'sleep'))
            stack.enter_context(patch.object(daily.os, 'environ',
                {'BUFFER_CHANNELS': 'twitter,instagram', 'GITHUB_STEP_SUMMARY': str(summary)}))
            stack.enter_context(patch('sys.argv', ['buffer_daily.py', '--source-run', '1', '--publish']))
            stack.enter_context(patch.object(Path, 'read_text', return_value='{}'))
            output = stack.enter_context(patch('sys.stdout', new_callable=io.StringIO))
            daily.main()  # 照合障害だけではSystemExitにならない。
            self.assertNotIn('private-token', output.getvalue())
        self.assertEqual(ledger.data['deliveries'][day+':daily:twitter']['state'], 'sent')
        self.assertEqual(ledger.data['deliveries'][day+':daily:instagram']['state'], 'sending')


class BufferTests(unittest.TestCase):
    def test_ps_skip_requires_explicit_same_run_artifact_without_video(self):
        def archive(state,video=False):
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w') as z:
                z.writestr('ps_forecast_status.json',json.dumps({'state':state,'reason':'No PS games tomorrow'}))
                if video:z.writestr('video/collespo_short.mp4',b'video')
            return out.getvalue()
        meta={'artifacts':[{'id':8,'name':'collespo-video','expired':False,'size_in_bytes':1000}]}
        for state,video,accepted in [('skipped',False,True),('blocked',False,False),('v2',False,False),('skipped',True,False)]:
            with patch.object(daily,'github',side_effect=[meta,archive(state,video)]) as read:
                self.assertEqual(bool(daily.verified_ps_skip({'id':99},'daily')),accepted)
                self.assertEqual(read.call_args_list[0].args[0],'/actions/runs/99/artifacts')
        with patch.object(daily,'github') as read:
            self.assertIsNone(daily.verified_ps_skip({'id':99},'morning'))
            read.assert_not_called()
        with self.assertRaises(daily.MissingVideoRecord):daily.select_record(self.run,{},self.now)
        with self.assertRaises(ValueError) as bad:
            daily.select_record(self.run,{'daily':{'2026-09-11':{'video_id':'bad'}}},self.now)
        self.assertNotIsInstance(bad.exception,daily.MissingVideoRecord)

    def test_evening_slot_from_partly_failed_run_but_daily_stays_strict(self):
        # 10/8: 夕方の実行は 20:00 だけ失敗、17:00〜18:00 は出来ていた。夕方の枠は使える。日次は成功だけ。
        run = {**self.run, 'conclusion': 'failure', 'path': '.github/workflows/morning_recap.yml'}
        records = {'morning': {'2026-09-11': self.record}}
        self.assertEqual(daily.select_record(run, records, self.now, 'morning')[0], '2026-09-11')
        with self.assertRaises(ValueError):
            daily.select_record({**self.run, 'conclusion': 'failure'}, self.records, self.now)

    def test_picks_the_run_that_made_the_slot(self):
        early = {'id': 1, 'conclusion': 'failure', 'created_at': '2026-09-11T06:00:00Z', 'updated_at': '2026-09-11T06:10:00Z'}
        late = {'id': 2, 'conclusion': 'success', 'created_at': '2026-09-11T06:15:00Z', 'updated_at': '2026-09-11T06:20:00Z'}
        rec = {'published_at': '2026-09-11T06:05:00Z'}
        self.assertEqual(daily.run_for_record([late, early], '2026-09-11', rec, 'morning')['id'], 1)
        self.assertIsNone(daily.run_for_record([late, early], '2026-09-11', rec, 'daily'))

    def test_reconcile_skips_buffer_when_every_delivery_is_confirmed(self):
        ledger = self.ledger()
        ledger.data['deliveries'] = {'2026-09-11:daily:twitter': {'state': 'sent'}}
        with patch.object(daily, 'Ledger', return_value=ledger), patch.object(daily, 'recent_posts') as read:
            daily.reconcile()
            read.assert_not_called()

    def test_reconcile_reads_only_pending_channel_and_never_creates_a_post(self):
        ledger = self.ledger()
        ledger.data['deliveries'] = {
            '2026-09-11:daily:twitter': {'state': 'sent'},
            '2026-09-11:daily:tiktok': {'state': 'sending', 'post_id': 'pending-id'}}
        with patch.object(daily, 'Ledger', return_value=ledger), patch.object(daily, 'recent_posts',
                return_value=[{'id':'pending-id','text':'caption','status':'sent','externalLink':'https://www.tiktok.com/@collespo/video/example'}]) as read, \
                patch.object(daily, 'graphql') as write:
            daily.reconcile()
            read.assert_called_once_with(daily.CHANNELS['tiktok'])
            write.assert_not_called()
        self.assertEqual(ledger.data['deliveries']['2026-09-11:daily:tiktok']['state'], 'sent')

    def setUp(self):
        self.run = {'path': '.github/workflows/daily_notify.yml', 'head_branch': 'main',
                    'conclusion': 'success', 'event': 'workflow_dispatch',
                    'repository': {'full_name': daily.REPO}, 'created_at': '2026-09-11T09:00:00Z',
                    'updated_at': '2026-09-11T10:10:00Z'}
        self.record = {'video_id': 'abcdefghijk', 'published_at': '2026-09-11T09:56:00Z',
                       'publish_at': '2026-09-11T10:00:00Z', 'title': '【MLB】今永昇太先発予定｜明日の注目試合'}
        self.records = {'daily': {'2026-09-11': self.record}}
        self.now = datetime(2026, 9, 11, 10, 30, tzinfo=timezone.utc)

    def test_source_edition(self):
        self.assertEqual(daily.select_record(self.run, self.records, self.now)[0], '2026-09-11')

    def test_untrusted_failed_and_stale_runs(self):
        for change in ({'head_branch': 'feature'}, {'conclusion': 'failure'}, {'event': 'pull_request'},
                       {'path': '.github/workflows/morning.yml'}, {'repository': {'full_name': 'x/y'}},
                       {'created_at': '2026-09-10T09:00:00Z'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                daily.select_record({**self.run, **change}, self.records, self.now)

    def test_wrong_run_record_and_future_publication(self):
        for change in ({'published_at': '2026-09-11T08:00:00Z'}, {'publish_at': '2026-09-12T10:00:00Z'},
                       {'video_id': '../secret'}, {'published_at': '2026-09-11T11:00:00Z'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                daily.select_record(self.run, {'daily': {'2026-09-11': {**self.record, **change}}}, self.now)

    def test_midnight_does_not_republish_yesterday(self):
        with self.assertRaises(ValueError):
            daily.select_record(self.run, self.records, datetime(2026,9,11,15,0,tzinfo=timezone.utc))

    def test_delayed_backfill_is_bounded_and_forecast_stays_excluded(self):
        before = datetime(2026,9,12,2,59,tzinfo=timezone.utc)  # JST 11:59
        cutoff = datetime(2026,9,12,3,0,tzinfo=timezone.utc)  # JST 12:00
        run = {**self.run, 'path': '.github/workflows/morning_recap.yml'}
        records = {'morning': {'2026-09-11': self.record}}
        self.assertEqual(daily.select_record(run,records,before,'morning',True)[0], '2026-09-11')
        for now, kind, late in [(cutoff,'morning',True),(before,'morning',False),
                                (before,'daily',True)]:
            with self.subTest(kind=kind,late=late), self.assertRaises(ValueError):
                daily.select_record(run if kind=='morning' else self.run,
                                    records if kind=='morning' else self.records,now,kind,late)

    def test_late_mode_keeps_source_and_publication_validation(self):
        now = datetime(2026,9,11,16,31,tzinfo=timezone.utc)
        run = {**self.run, 'path': '.github/workflows/morning_recap.yml'}
        records = {'morning': {'2026-09-11': self.record}}
        # 夕方の枠は failure の実行も使える（その枠の動画がこの実行で作られていれば）。取り消し等は使わない
        for change in ({'conclusion':'cancelled'},{'head_branch':'feature'},
                       {'repository':{'full_name':'other/repo'}},
                       {'created_at':'2026-09-10T09:00:00Z'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                daily.select_record({**run,**change},records,now,'morning',True)
        for change in ({'publish_at':'2026-09-12T10:00:00Z'},
                       {'published_at':'2026-09-11T08:00:00Z'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                daily.select_record(run,{'morning':{'2026-09-11':{**self.record,**change}}},now,'morning',True)

    def test_delayed_due_reproduces_missing_four_slots_without_duplicates(self):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026,9,11,16,31,tzinfo=timezone.utc)
        # サッカーの枠は別の試験（SoccerSlots）で見る。ここは MLB の夕方4枠の追いつきだけ。
        records = {key:{'2026-09-11':self.record} for kind, (key, *_) in daily.SOURCES.items()
                   if not kind.startswith('soccer') and kind != 'daily_soccer'}
        entries = {'2026-09-11:morning:twitter':{'state':'sent'},
                   '2026-09-11:morning:instagram':{'state':'sending'}}
        with patch.object(daily,'datetime',Clock), patch.object(daily.Path,'read_text',return_value=json.dumps(records)), \
             patch.object(daily,'Ledger') as ledger, patch.object(daily,'day_runs',return_value=[{'id':99,'conclusion':'success','created_at':'2026-09-11T00:00:00Z','updated_at':'2026-09-11T23:00:00Z'}]) as runs:
            ledger.return_value.data={'deliveries':entries}
            self.assertEqual(daily.due(('twitter','instagram')), [])
            ledger.return_value.data={'deliveries':{}}
            self.assertEqual(len(daily.due(('twitter','instagram'),True)),4)
            runs.reset_mock()
            ledger.return_value.data={'deliveries':entries}
            rows=daily.due(('twitter','instagram'),True)
            self.assertEqual({kind for kind,_ in rows}, {'morning_voices','morning_press','morning_postseason'})
            self.assertEqual(runs.call_count,1)  # 同じ素材実行は1回だけ取得
            entries['2026-09-11:morning:instagram']={'state':'sent'}
            self.assertNotIn(('morning',99),daily.due(('twitter','instagram'),True))

    def test_late_caption_preserves_original_edition(self):
        now=datetime(2026,9,11,16,31,tzinfo=timezone.utc)
        run={**self.run,'path':'.github/workflows/morning_recap.yml'}
        day,record=daily.select_record(run,{'morning':{'2026-09-11':self.record}},now,'morning',True)
        text=daily.caption('twitter',day,record,'morning')
        self.assertIn('09/11更新',text)
        self.assertNotIn('09/12更新',text)

    def test_caption_and_platform_options(self):
        x = daily.caption('twitter', '2026-09-11', self.record)
        self.assertLessEqual(daily.x_weight(x), 280)
        self.assertIn('watch?v=abcdefghijk', x)
        for service in daily.CHANNELS:
            payload=daily.create_payload(service, x, 'https://example.test/a.mp4')
            self.assertEqual(payload['schedulingType'], 'automatic')
            self.assertEqual(payload['assets'][0]['video']['url'], 'https://example.test/a.mp4')
        self.assertEqual(daily.create_payload('instagram', x, '')['metadata']['instagram']['type'], 'reel')

    def test_caption_uses_one_published_game_reason_without_inventing_stakes(self):
        record={**self.record, 'title':'【MLB】菅野智之 先発予定｜明日の注目試合',
                'description':'紹介文\n\n1. 09/15 09:40 ロッキーズ vs パドレス\n   ・パドレスは7連勝中\n\n2. 09/15 10:00 A vs B\n   ・別の試合\n\nコレスポでは毎日配信'}
        for service in daily.CHANNELS:
            text=daily.caption(service,'2026-09-14',record)
            self.assertIn('菅野智之が先発予定です。',text)
            self.assertNotIn('パドレスは7連勝中。',text)
            self.assertNotIn('別の試合',text)
            self.assertNotIn('正念場',text)
            self.assertNotIn('プロフィールの',text)

    def test_caption_matches_headline_to_third_game_not_first(self):
        record = {**self.record, 'title': 'エンゼルス 菊池雄星、先発予定｜9/23の注目試合【MLB】#Shorts',
                  'description': '1. 09/23 11:10 パドレス vs ドジャース\n・パドレスには松井裕樹が所属\n\n'
                                 '3. 09/23 10:40 エンゼルス vs アスレチックス\n・菊池雄星が先発予定\n\n・広告'}
        for service in daily.CHANNELS:
            text = daily.caption(service, '2026-09-22', record)
            self.assertIn('菊池雄星が先発予定。', text)
            self.assertNotIn('松井裕樹', text)
            self.assertNotIn('9/23の注目試合', text)
            self.assertNotIn('広告', text)

    def test_ambiguous_or_unmatched_games_do_not_add_a_reason(self):
        description = ('1. 09/23 10:00 エンゼルス vs アスレチックス\n・第1試合\n\n'
                       '2. 09/23 15:00 エンゼルス vs アスレチックス\n・第2試合')
        self.assertEqual(daily.headline_game_reason('エンゼルス', description), '')
        self.assertEqual(daily.headline_game_reason('ドジャース', description), '')

    def test_caption_missing_description_and_long_reason_remain_safe(self):
        self.assertEqual(daily.first_game_reason('・別枠の宣伝'), '')
        self.assertEqual(daily.first_game_reason('1. 09/15 09:40 A vs B\n\n・宣伝'), '')
        self.assertEqual(daily.first_game_reason('1. 09/15 09:40 A vs B\n・https://example.test'), '')
        record={**self.record,'title':'【MLB】菅野智之 先発予定｜明日の注目試合',
                'description':'1. 09/15 09:40 A vs B\n・'+('あ'*70)}
        text=daily.caption('twitter','2026-09-14',record)
        self.assertLessEqual(daily.x_weight(text),280)
        self.assertIn('菅野智之が先発予定です。',text)
        self.assertTrue('あ' not in text or ('あ'*70+'。') in text)
        longer={**record, 'title':'【MLB】菅野智之 先発予定・パドレスは7連勝中・両チームの先発と直近の成績も紹介｜明日の注目試合'}
        shortened=daily.caption('twitter','2026-09-14',longer)
        self.assertLessEqual(daily.x_weight(shortened),280)
        self.assertNotIn('あ',shortened)

    def test_overlong_x_fails_instead_of_bad_post(self):
        with self.assertRaises(ValueError):
            daily.caption('twitter', '2026-09-11', {**self.record,'title':'今'*200})

    def test_postseason_caption_tracks_the_video_not_the_wall_clock(self):
        for service in daily.CHANNELS:
            for day, title in [('2026-09-29', 'カブス 0勝1敗｜ポストシーズン'),
                               ('2026-10-31', 'ドジャース WS制覇｜ポストシーズン')]:
                text = daily.caption(service, day, {**self.record, 'title': title},
                                     'morning_postseason')
                self.assertNotIn('進出争い', text)
                self.assertNotIn('マジック', text)
                self.assertIn('勝敗', text)
            regular = daily.caption(service, '2026-09-26', {**self.record,
                'title': 'ガーディアンズ M1｜ポストシーズン進出争い'}, 'morning_postseason')
            self.assertIn('進出争い', regular)
            self.assertIn('マジック', regular)

    def test_unknown_postseason_title_does_not_invent_a_phase_or_mutate_defaults(self):
        text = daily.caption('instagram', '2026-11-05', {**self.record,
            'title': 'シーズンを振り返る'}, 'morning_postseason')
        self.assertNotIn('マジック', text)
        self.assertNotIn('各シリーズの勝敗', text)
        self.assertEqual(daily.KIND_WORDS['morning_postseason']['short'], '進出争い')

    def test_rollout_selects_only_verified_channels(self):
        self.assertEqual(daily.selected_services('twitter,instagram'), ('twitter','instagram'))
        self.assertNotIn('tiktok', daily.selected_services('twitter,instagram'))
        self.assertEqual(daily.selected_services(None), tuple(daily.CHANNELS))

    def test_invalid_channel_configuration_fails_closed(self):
        for value in ('twitter,other', 'twitter,', ' '):
            with self.subTest(value=value), self.assertRaises(ValueError):
                daily.selected_services(value)

    def test_artifact_not_arbitrary_extraction(self):
        def archive(names):
            data=io.BytesIO()
            with zipfile.ZipFile(data,'w') as z:
                for name in names:
                    z.writestr(name,b'x'*1200)
            return data.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'video.mp4'
            with self.assertRaises(ValueError):
                daily.extract_video(archive(['anything.txt']),target)
            # **同梱されているものは無視する。**
            #
            # 「知らない名前があれば止める」にしていたら、成果物に
            # 入っている short.png で9/19と9/20の2日続けて落ちた。
            # 成果物の中身は枠を足すたびに変わるので、許す名前を
            # 並べる形は脆い。.mp4 だけを見る。
            digest=daily.extract_video(
                archive(['collespo_short.mp4','extra.txt','short.png']),target)
            self.assertEqual(len(digest),64)
            # 動画そのものは取り違えない。
            with self.assertRaises(ValueError):
                daily.extract_video(archive(['extra.txt','short.png']),target)
            digest=daily.extract_video(archive(['../../collespo_short.mp4']),target)
            self.assertEqual(len(digest),64)
            self.assertEqual(target.stat().st_size,1200)
            # **夕方の4本は、1つの成果物に4本と記録とサムネイルが入る。**
            social=['players.mp4','voices.mp4','press.mp4','postseason.mp4',
                    'published_videos.json','short.png']
            for want in ('players.mp4','voices.mp4','press.mp4','postseason.mp4'):
                digest=daily.extract_video(archive(social),target,want)
                self.assertEqual(len(digest),64,want)
            # 同じ名前が2つあれば止める（どちらか分からない）。
            with self.assertRaises(ValueError):
                daily.extract_video(archive(['a/players.mp4','b/players.mp4']),
                                    target,'players.mp4')
            # 入っていない枠を求めたら止める。
            with self.assertRaises(ValueError):
                daily.extract_video(archive(['players.mp4']),target,'voices.mp4')

    def ledger(self, old=None, fail=False):
        class Ledger:
            def __init__(self):
                self.data={'deliveries': {'key':old} if old else {}}
                self.events=[]
            def set(self,key,value):
                if fail:
                    raise RuntimeError('Durable write failed')
                self.data['deliveries'][key]=json.loads(json.dumps(value))
                self.events.append(value['state'])
        return Ledger()

    def test_reservation_before_mutation(self):
        ledger=self.ledger()
        def create(*args):
            self.assertEqual(ledger.events,['reserved'])
            return {'createPost':{'__typename':'PostActionSuccess','post':{'id':'post1','status':'scheduled'}}}
        with patch.object(daily,'recent_posts',return_value=[]),patch.object(daily,'graphql',side_effect=create):
            daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
        self.assertEqual(ledger.events,['reserved','scheduled'])

    def test_no_post_if_durable_write_fails(self):
        with patch.object(daily,'recent_posts',return_value=[]),patch.object(daily,'graphql') as mutate:
            with self.assertRaises(RuntimeError):
                daily.submit_once(self.ledger(fail=True),'key',{'channelId':'x','text':'today'}, {})
            mutate.assert_not_called()

    def test_uncertain_response_never_blindly_retries(self):
        ledger=self.ledger()
        with patch.object(daily,'recent_posts',return_value=[]),patch.object(daily,'graphql',side_effect=TimeoutError) as mutate:
            with self.assertRaises(TimeoutError):
                daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
            with self.assertRaises(RuntimeError):
                daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
            self.assertEqual(mutate.call_count,1)

    def test_reconcile_lost_response(self):
        ledger=self.ledger({'state':'reserved'})
        with patch.object(daily,'recent_posts',return_value=[{'id':'p1','text':'today','status':'sent','externalLink':'https://x.com/a'}]),patch.object(daily,'graphql') as mutate:
            daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
            mutate.assert_not_called()
        self.assertEqual(ledger.data['deliveries']['key']['state'],'sent')

    def test_rejection_stays_rejected_without_operator_retry(self):
        ledger=self.ledger()
        with patch.object(daily,'recent_posts',return_value=[]),patch.object(daily,'graphql',return_value={'createPost':{'__typename':'PostInvalidInputError','message':'unsupported'}}) as mutate:
            with self.assertRaises(RuntimeError):
                daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
            self.assertEqual(ledger.data['deliveries']['key']['state'],'rejected')
            with self.assertRaises(RuntimeError):
                daily.submit_once(ledger,'key',{'channelId':'x','text':'today'}, {})
            self.assertEqual(mutate.call_count,1)


class ReleaseIsolation(unittest.TestCase):
    def test_new_media_release_targets_main_and_keeps_source_provenance(self):
        missing = daily.urllib.error.HTTPError('https://example.test', 404, 'Not Found', {}, None)
        run = {'head_sha': 'old-source-sha', 'html_url': 'https://example.test/run/1'}
        asset = {'assets': [{'name': 'collespo-morning-2026-09-19.mp4',
                            'digest': 'sha256:media', 'browser_download_url': 'https://example.test/video'}]}
        with patch.object(daily, 'github', side_effect=[missing, asset]) as api:
            daily.host_video(run, '2026-09-19', None, 'media', 'morning')
        path, method, body = api.call_args.args
        self.assertEqual((path, method), ('/releases', 'POST'))
        self.assertEqual(body['target_commitish'], 'main')
        self.assertIn(run['head_sha'], body['body'])
        self.assertIn(run['html_url'], body['body'])
        self.assertIn('動画SHA256: media', body['body'])

    def test_each_kind_reuses_only_its_own_immutable_asset(self):
        calls = []
        def release(path):
            calls.append(path)
            kind = path.removeprefix('/releases/tags/social-').removesuffix('-2026-09-19')
            return {'assets': [{'name': 'collespo-' + kind + '-2026-09-19.mp4',
                    'digest': 'sha256:' + kind, 'browser_download_url': 'https://example.test/' + kind}]}
        with patch.object(daily, 'github', side_effect=release), patch.object(daily.urllib.request, 'urlopen') as upload:
            urls = {daily.host_video({}, '2026-09-19', None, kind, kind) for kind in daily.SOURCES}
            self.assertEqual(len(urls), len(daily.SOURCES))
            self.assertIn('/releases/tags/social-daily-2026-09-19', calls)
            upload.assert_not_called()

    def test_changed_media_is_never_silently_replaced(self):
        release = {'assets': [{'name': 'collespo-morning-2026-09-19.mp4',
                              'digest': 'sha256:original'}]}
        with patch.object(daily, 'github', return_value=release), patch.object(daily.urllib.request, 'urlopen') as upload:
            with self.assertRaises(ValueError):
                daily.host_video({}, '2026-09-19', None, 'changed', 'morning')
            upload.assert_not_called()


class Response:
    def __init__(self, payload=b'{}'):
        self.payload = payload

    def read(self, size=-1):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.urls = []
        self.calls = 0

    def open(self, request, timeout=None):
        self.urls.append(request.full_url)
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def http_error(code):
    return daily.urllib.error.HTTPError(
        'https://example.test', code, str(code), {}, None)


class GitHubTransientFailures(unittest.TestCase):
    def run_github(self, outcomes):
        opener = Opener(outcomes)
        sleeps = []
        with patch.object(daily.urllib.request, 'build_opener',
                          return_value=opener), \
                patch.object(daily.time, 'sleep', side_effect=sleeps.append), \
                patch.dict(daily.os.environ, {'GH_TOKEN': 'dummy'}):
            try:
                result = daily.github('/x')
            except Exception as exc:
                return opener, sleeps, exc
        return opener, sleeps, result

    def test_500_is_retried_then_succeeds(self):
        opener, sleeps, result = self.run_github(
            [http_error(500), Response(b'{"ok": true}')])
        self.assertEqual(result, {'ok': True})
        self.assertEqual(opener.calls, 2)
        self.assertEqual(sleeps, [2])

    def test_404_is_not_retried(self):
        opener, sleeps, error = self.run_github([http_error(404)])
        self.assertIsInstance(error, daily.urllib.error.HTTPError)
        self.assertEqual(error.code, 404)
        self.assertEqual(opener.calls, 1)
        self.assertEqual(sleeps, [])

    def test_four_500s_give_up_after_the_third_delay(self):
        opener, sleeps, error = self.run_github([http_error(500)] * 4)
        self.assertIsInstance(error, daily.urllib.error.HTTPError)
        self.assertEqual(error.code, 500)
        self.assertEqual(opener.calls, 4)
        self.assertEqual(sleeps, [2, 5, 10])

    def test_connection_error_is_retried_too(self):
        opener, sleeps, result = self.run_github(
            [daily.urllib.error.URLError('down'), Response(b'{"ok": true}')])
        self.assertEqual(result, {'ok': True})
        self.assertEqual(opener.calls, 2)
        self.assertEqual(sleeps, [2])

    def test_post_500_then_422_reads_the_existing_tag(self):
        release = {'assets': [{'name': 'collespo-morning-2026-09-19.mp4',
                               'digest': 'sha256:media',
                               'browser_download_url': 'https://example.test/video'}]}
        opener = Opener([http_error(404), http_error(500), http_error(422),
                         Response(json.dumps(release).encode())])
        sleeps = []
        run = {'head_sha': 'old-source-sha',
               'html_url': 'https://example.test/run/1'}
        with patch.object(daily.urllib.request, 'build_opener',
                          return_value=opener), \
                patch.object(daily.time, 'sleep', side_effect=sleeps.append), \
                patch.dict(daily.os.environ, {'GH_TOKEN': 'dummy'}):
            url = daily.host_video(run, '2026-09-19', None, 'media', 'morning')
        self.assertEqual(url, 'https://example.test/video')
        self.assertEqual(opener.calls, 4)
        self.assertEqual(sleeps, [2])
        posts = [u for u in opener.urls if u.endswith('/releases')]
        self.assertEqual(len(posts), 2)
        self.assertTrue(opener.urls[-1].endswith(
            '/releases/tags/social-morning-2026-09-19'))


class EachKindSpeaksForItself(unittest.TestCase):
    """枠ごとに、1行目でその回が何なのかを言い切るか。

    明日の注目試合の文面だけが埋め込まれていて、他の枠を投げられ
    なかった。同じ文で全部出すと「明日の注目試合」が7本並ぶことになり、
    どれが何の回か分からなくなる。
    """

    record = {'video_id': 'abc12345678', 'title': '【MLB】村上宗隆・岡本和真'
                                                 'ほか｜9月15日 日本人選手 #Shorts'}

    def test_every_kind_has_its_own_first_line(self):
        seen = set()
        for kind in daily.KIND_WORDS:
            text = daily.caption('instagram', '2026-09-15', self.record, kind)
            head = text.split('\n')[0]
            self.assertIn('09/15更新', head)
            self.assertNotIn(head, seen, '1行目が他の枠と同じ: ' + kind)
            seen.add(head)

    def test_soccer_kinds_do_not_get_mlb_tags(self):
        text = daily.caption('instagram', '2026-09-15', self.record,
                             'daily_soccer')
        self.assertNotIn('#MLB', text)

    def test_unknown_kind_falls_back_instead_of_crashing(self):
        text = daily.caption('instagram', '2026-09-15', self.record, 'なぞ')
        self.assertIn('明日の注目試合', text)

    def test_x_stays_within_the_limit_for_every_kind(self):
        long_title = {'video_id': 'abc12345678',
                      'title': '【MLB】' + '村上宗隆・' * 12 + 'ほか｜9月15日'}
        for kind in daily.KIND_WORDS:
            text = daily.caption('twitter', '2026-09-15', long_title, kind)
            self.assertLessEqual(daily.x_weight(text), 280, kind)

    def test_the_youtube_link_is_always_there(self):
        for kind in daily.KIND_WORDS:
            for service in ('twitter', 'instagram', 'tiktok'):
                text = daily.caption(service, '2026-09-15', self.record, kind)
                self.assertIn('abc12345678', text, kind + '/' + service)

    def test_every_postable_kind_knows_where_to_look(self):
        """投げられる枠は、どの成果物のどのファイルかまで決まっているか。

        文面（KIND_WORDS）だけ足して出どころ（SOURCES）を足し忘れると、
        「投げられるのに材料が取れない」状態になる。
        """
        for kind, (key, artifact, name, wf) in daily.SOURCES.items():
            self.assertIn(kind, daily.KIND_WORDS, kind + ' に文面が無い')
            self.assertTrue(key and artifact and name and wf, kind)
            self.assertTrue(name.lower().endswith('.mp4'),
                            name + ' は動画ではない（取り出せない）')
            self.assertTrue(wf.endswith('.yml'), wf)

    def test_the_ledger_separates_kinds(self):
        """台帳の鍵に枠が入るか。**入らないと1日1枠しか投げられない。**"""
        keys = {'2026-09-17:' + k + ':twitter' for k in daily.SOURCES}
        self.assertEqual(len(keys), len(daily.SOURCES))


class SoccerSlots(unittest.TestCase):
    """サッカー3枠（今夜の欧州サッカー・昨日の結果・得点速報）を既存の配信に載せる（12/17）。"""

    NOW = datetime(2026, 12, 17, 11, 0, tzinfo=timezone.utc)      # 日本時間 12/17 20:00
    JST_DAY = '2026-12-17'

    def run_row(self, wf, created, updated, rid=77, conclusion='success', event='schedule'):
        return {'id': rid, 'path': '.github/workflows/' + wf, 'head_branch': 'main',
                'conclusion': conclusion, 'event': event, 'repository': {'full_name': daily.REPO},
                'created_at': created, 'updated_at': updated}

    def due_rows(self, records, deliveries=None, late=False, now=None, runs=None):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now or SoccerSlots.NOW
        runs = runs or [{'id': 500, 'conclusion': 'success', 'created_at': '2026-12-16T00:00:00Z',
                         'updated_at': '2026-12-17T10:59:00Z'}]
        with patch.object(daily, 'datetime', Clock), \
             patch.object(daily.Path, 'read_text', return_value=json.dumps(records)), \
             patch.object(daily, 'Ledger') as ledger, patch.object(daily, 'day_runs', return_value=runs), \
             patch.dict(daily.os.environ, {'COLLESPO_SOCCER_NATIONAL': 'off'}):
            ledger.return_value.data = {'deliveries': deliveries or {}}
            return daily.due(('twitter', 'instagram', 'tiktok'), late)

    def goal(self, ident, published, title='【欧州サッカー】鈴木唯人がゴール｜マインツ 1-4 フライブルク 日本人選手の結果 #Shorts'):
        return {'video_id': 'abcdefgh%03d' % (int(ident) % 1000), 'published_at': published, 'title': title}

    def test_the_three_slots_know_their_sources_and_words(self):
        for kind in ('daily_soccer', 'soccer_results', 'soccer_goal_short'):
            key, artifact, name, wf = daily.source_of(kind)
            self.assertEqual(key, kind)
            self.assertEqual(daily.KIND_WORDS[kind]['sport'], 'soccer')
            self.assertEqual(wf, {'daily_soccer': 'soccer_daily.yml'}.get(kind, kind + '.yml'))
        # 今夜の注目カードは、日付をまたいで翌朝に出さない（日次と同じ扱い）。
        self.assertEqual(daily.eligible_editions(datetime(2026, 12, 16, 17, 0, tzinfo=timezone.utc),
                                                 'daily_soccer', True), ['2026-12-17'])
        self.assertEqual(daily.eligible_editions(datetime(2026, 12, 16, 17, 0, tzinfo=timezone.utc),
                                                 'soccer_results', True), ['2026-12-17', '2026-12-16'])

    def test_daily_soccer_follows_the_same_checks_as_other_slots(self):
        run = self.run_row('soccer_daily.yml', '2026-12-17T10:05:00Z', '2026-12-17T10:30:00Z', event='workflow_run')
        rec = {'video_id': 'abcdefghijk', 'published_at': '2026-12-17T10:09:00Z',
               'publish_at': '2026-12-17T10:30:00Z', 'title': '【欧州サッカー】鎌田パレス対サンダーランド #Shorts'}
        day, record = daily.select_record(run, {'daily_soccer': {'2026-12-17': rec}}, self.NOW, 'daily_soccer')
        self.assertEqual(day, '2026-12-17')
        # 予約の時刻より前は投げない。
        with self.assertRaises(ValueError):
            daily.select_record(run, {'daily_soccer': {'2026-12-17': rec}},
                                datetime(2026, 12, 17, 10, 20, tzinfo=timezone.utc), 'daily_soccer')
        # 別の流れの実行は受けない。
        with self.assertRaises(ValueError):
            daily.select_record({**run, 'path': '.github/workflows/soccer_results.yml'},
                                {'daily_soccer': {'2026-12-17': rec}}, self.NOW, 'daily_soccer')
        text = daily.caption('twitter', day, record, 'daily_soccer')
        self.assertIn('12/17更新｜今夜の欧州サッカー', text)
        self.assertNotIn('【欧州サッカー】', text)

    def test_results_record_is_yesterdays_key_but_ledger_day_is_the_post_day(self):
        run = self.run_row('soccer_results.yml', '2026-12-17T09:30:00Z', '2026-12-17T10:10:00Z')
        rec = {'video_id': 'abcdefghijk', 'published_at': '2026-12-17T10:04:00Z',
               'publish_at': '2026-12-17T10:19:00Z', 'title': '鈴木唯人がゴール｜マインツ対フライブルク 1-4 #Shorts'}
        records = {'soccer_results': {'2026-12-16': rec}}
        day, record = daily.select_record(run, records, self.NOW, 'soccer_results')
        self.assertEqual(day, '2026-12-17')
        with self.assertRaises(daily.MissingVideoRecord):
            daily.select_record(run, {'soccer_results': {'2026-12-17': rec}}, self.NOW, 'soccer_results')
        self.assertEqual(daily.record_day('soccer_results', day), '2026-12-16')
        made_it = [{'id': 500, 'conclusion': 'success', 'created_at': '2026-12-17T09:30:00Z',
                    'updated_at': '2026-12-17T10:10:00Z'}]
        self.assertEqual(self.due_rows({'soccer_results': {'2026-12-16': rec}}, runs=made_it),
                         [('soccer_results', 500)])
        # 昨日の結果として台帳に入れば、二重には出さない。
        sent = {'2026-12-17:soccer_results:' + s: {'state': 'sent'} for s in ('twitter', 'instagram', 'tiktok')}
        self.assertEqual(self.due_rows({'soccer_results': {'2026-12-16': rec}}, sent, runs=made_it), [])

    def test_goal_short_needs_a_match_edition_and_keeps_matches_apart(self):
        run = self.run_row('soccer_goal_short.yml', '2026-12-17T08:00:00Z', '2026-12-17T10:10:00Z')
        a = self.goal('401884706', '2026-12-17T09:02:00Z')
        b = self.goal('401884707', '2026-12-17T09:40:00Z')
        records = {'soccer_goal_short': {'2026-12-17:401884706': a, '2026-12-17:401884707': b}}
        with self.assertRaises(ValueError):
            daily.select_record(run, records, self.NOW, 'soccer_goal_short')
        with self.assertRaises(ValueError):
            daily.select_record(run, records, self.NOW, 'soccer_goal_short', edition='../x')
        day, record = daily.select_record(run, records, self.NOW, 'soccer_goal_short',
                                          edition='2026-12-17:401884707')
        self.assertEqual((day, record), ('2026-12-17:401884707', b))
        # 台帳の鍵は試合ごとに別になる（同じ日の2本が重ならない）。
        keys = {x + ':soccer_goal_short:twitter' for x in ('2026-12-17:401884706', '2026-12-17:401884707')}
        self.assertEqual(len(keys), 2)
        # 元の実行で作られていない記録は受けない。
        late = {**b, 'published_at': '2026-12-17T10:40:00Z'}
        with self.assertRaises(ValueError):
            daily.select_record(run, {'soccer_goal_short': {'2026-12-17:401884707': late}}, self.NOW,
                                'soccer_goal_short', edition='2026-12-17:401884707')
        # 古い日の速報は送らない（遅れの補完は昼まで）。
        old = {'soccer_goal_short': {'2026-12-14:401884706': a}}
        with self.assertRaises(ValueError):
            daily.select_record(run, old, self.NOW, 'soccer_goal_short', edition='2026-12-14:401884706')

    def test_goal_short_release_and_file_names_have_no_colon(self):
        missing = daily.urllib.error.HTTPError('https://example.test', 404, 'Not Found', {}, None)
        asset = {'assets': [{'name': 'collespo-soccer_goal_short-2026-12-17-401884706.mp4',
                             'digest': 'sha256:media', 'browser_download_url': 'https://example.test/v'}]}
        with patch.object(daily, 'github', side_effect=[missing, asset]) as api:
            daily.host_video({'head_sha': 's', 'html_url': 'u'}, '2026-12-17:401884706', None, 'media',
                             'soccer_goal_short')
        self.assertEqual(api.call_args_list[0].args[0], '/releases/tags/social-soccer_goal_short-2026-12-17-401884706')
        self.assertNotIn(':', api.call_args.args[2]['tag_name'])

    def test_goal_short_video_is_picked_by_match_id_among_several(self):
        def archive(names):
            data = io.BytesIO()
            with zipfile.ZipFile(data, 'w') as z:
                for name in names:
                    z.writestr(name, name.encode() * 200)
            return data.getvalue()
        names = ['build/soccer-goal-short/401884706/collespo_soccer_results.mp4',
                 'build/soccer-goal-short/401884707/collespo_soccer_results.mp4', 'data/published_videos.json']
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'v.mp4'
            a = daily.extract_video(archive(names), target, '401884706/collespo_soccer_results.mp4')
            b = daily.extract_video(archive(names), target, '401884707/collespo_soccer_results.mp4')
            self.assertNotEqual(a, b)
            with self.assertRaises(ValueError):
                daily.extract_video(archive(names), target, '401884708/collespo_soccer_results.mp4')
            with self.assertRaises(ValueError):    # 試合IDを付けずに探すと、どれか決められない
                daily.extract_video(archive(names), target, 'collespo_soccer_results.mp4')

    def test_goal_shorts_are_capped_per_day_newest_first_and_not_repeated(self):
        records = {'soccer_goal_short': {
            '2026-12-17:1': self.goal('1', '2026-12-17T01:00:00Z'),
            '2026-12-17:2': self.goal('2', '2026-12-17T05:00:00Z'),
            '2026-12-17:3': self.goal('3', '2026-12-17T09:00:00Z'),
            '2026-12-16:9': self.goal('9', '2026-12-16T05:00:00Z')}}
        rows = self.due_rows(records)
        self.assertEqual(daily.GOAL_SHORT_DAILY_CAP, 2)
        self.assertEqual([r for r in rows if r[0] == 'soccer_goal_short'],
                         [('soccer_goal_short', 500, '2026-12-17:3'), ('soccer_goal_short', 500, '2026-12-17:2')])
        # 1本を全媒体へ送り終えたら、残りは1本だけ。
        sent = {'2026-12-17:3:soccer_goal_short:' + s: {'state': 'sent'} for s in ('twitter', 'instagram', 'tiktok')}
        rows = self.due_rows(records, sent)
        self.assertEqual([r[2] for r in rows if r[0] == 'soccer_goal_short'], ['2026-12-17:2'])
        # 2本とも送り終えたら、もう出さない（古い1本を後から足さない）。
        sent.update({'2026-12-17:2:soccer_goal_short:' + s: {'state': 'sent'} for s in ('twitter', 'instagram', 'tiktok')})
        self.assertEqual([r for r in self.due_rows(records, sent) if r[0] == 'soccer_goal_short'], [])
        # 途中まで送った版は、上限に関係なく残りの媒体を続ける。
        part = {'2026-12-17:3:soccer_goal_short:twitter': {'state': 'sent'}}
        rows = self.due_rows(records, part)
        self.assertEqual([r[2] for r in rows if r[0] == 'soccer_goal_short'], ['2026-12-17:3', '2026-12-17:2'])

    def test_unpublished_future_goal_short_is_not_due(self):
        rec = self.goal('1', '2026-12-17T10:50:00Z')
        rec['publish_at'] = '2026-12-17T12:00:00Z'
        self.assertEqual(self.due_rows({'soccer_goal_short': {'2026-12-17:1': rec}}), [])

    def test_soccer_captions_read_as_ordinary_sentences_and_fit_x(self):
        titles = {'soccer_results': '鈴木唯人がゴール｜マインツ対フライブルク 1-4 #Shorts',
                  'soccer_goal_short': '【欧州サッカー】鈴木唯人がゴール｜マインツ 1-4 フライブルク 日本人選手の結果 #Shorts',
                  'daily_soccer': '【欧州サッカー】鎌田パレス対サンダーランド リーグ杯の決勝トーナメント #Shorts'}
        for kind, title in titles.items():
            record = {'video_id': 'abcdefghijk', 'title': title}
            for service in ('twitter', 'instagram', 'tiktok'):
                text = daily.caption(service, '2026-12-17:401884706' if kind == 'soccer_goal_short' else '2026-12-17',
                                     record, kind)
                self.assertIn('12/17更新｜', text.split('\n')[0], kind)
                self.assertNotIn('#MLB', text)
                self.assertNotIn('2026', text.split('\n')[0])
                self.assertIn('#サッカー', text)
                self.assertNotIn('#Shorts', text.split('\n')[1])
            self.assertLessEqual(daily.x_weight(daily.caption('twitter', '2026-12-17', record, kind)), 280)
            self.assertTrue(daily.KIND_WORDS[kind]['lead'].endswith(('ます', 'ました')) or
                            daily.KIND_WORDS[kind]['lead'].endswith('られます'), kind)

    def test_main_reads_the_goal_short_artifact_and_file_of_the_given_match(self):
        edition = '2026-12-17:401884706'
        record = {'video_id': 'abcdefghijk', 'title': '鈴木唯人がゴール', 'published_at': '2026-12-17T09:02:00Z'}
        available = [dict(id=daily.CHANNELS[s], service=s, name='collespo' if s == 'tiktok' else 'collespo_jp')
                     for s in daily.CHANNELS]
        def github(path, *args, **kwargs):
            if path.endswith('/artifacts'):
                return dict(artifacts=[dict(name='collespo-goal-social-123', expired=False, size_in_bytes=10, id=1),
                                       dict(name='collespo-goal-social-999', expired=False, size_in_bytes=10, id=2)])
            return dict(id=123)
        with ExitStack() as stack:
            for name, kwargs in {
                'github': dict(side_effect=github),
                'select_record': dict(return_value=(edition, record)),
                'verify_youtube': dict(return_value=dict(title='鈴木唯人がゴール')),
                'extract_video': dict(return_value='digest'), 'verify_media': dict(return_value=30),
                'graphql': dict(return_value=dict(channels=available)),
            }.items():
                stack.enter_context(patch.object(daily, name, **kwargs))
            stack.enter_context(patch.object(daily.os, 'environ', {'BUFFER_CHANNELS': 'twitter,instagram,tiktok'}))
            stack.enter_context(patch('sys.argv', ['buffer_daily.py', '--source-run', '123',
                                                   '--kind', 'soccer_goal_short', '--edition', edition]))
            stack.enter_context(patch.object(Path, 'read_text', return_value='{}'))
            stack.enter_context(patch.object(Path, 'mkdir'))
            output = stack.enter_context(patch('sys.stdout', new_callable=io.StringIO))
            daily.main()
            self.assertEqual(daily.select_record.call_args.kwargs.get('edition', daily.select_record.call_args.args[-1]), edition)
            self.assertEqual(daily.extract_video.call_args.args[2], '401884706/collespo_soccer_results.mp4')
            self.assertIn('Validation only', output.getvalue())
            self.assertIn('12/17更新｜日本人選手の得点・アシスト', output.getvalue())

    def test_bluesky_is_not_doubled_for_daily_soccer(self):
        source = Path(daily.__file__).read_text(encoding='utf-8')
        self.assertIn("args.kind not in ('daily', 'daily_soccer')", source)


class StillProcessingIsNotAFailure(unittest.TestCase):
    """9/14はXもInstagramも出ていたのに、実行は赤かった。

    TikTokだけが `sending` のまま6分の待ちを超えたため。**出ているのに
    出ていないと言うのは、出ていないのに出ていると言うのと同じくらい困る。**
    毎日1本赤が出れば、色を見なくなる。

    かといって、いつまでも待てば本当に詰まった日を見逃す。時間で切る。
    """

    def entry(self, state, hours_ago=0.5, field='reserved_at'):
        when = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        return {'state': state, field: when.isoformat()}

    def test_a_post_handed_over_moments_ago_is_still_settling(self):
        self.assertTrue(daily.still_settling(self.entry('sending', 0.2)))

    def test_the_scheduled_reconciles_get_their_turn(self):
        # 19:00に投げて、照合は19:47と23:47。どちらもこの窓の内側。
        self.assertTrue(daily.still_settling(self.entry('sending', 0.8)))
        self.assertTrue(daily.still_settling(self.entry('sending', 4.8)))

    def test_a_post_stuck_past_the_window_is_a_real_problem(self):
        self.assertFalse(daily.still_settling(self.entry('sending', 13)))

    def test_a_refused_post_is_never_excused_by_the_clock(self):
        for state in daily.FAILED_STATES:
            self.assertFalse(daily.still_settling(self.entry(state, 0.1)), state)

    def test_a_delivered_post_needs_no_waiting(self):
        self.assertFalse(daily.still_settling(self.entry('sent', 0.1)))

    def test_checked_at_stands_in_when_there_is_no_reservation(self):
        self.assertTrue(daily.still_settling(self.entry('sending', 0.5, 'checked_at')))

    def test_a_ledger_that_cannot_say_when_is_not_given_the_benefit_of_the_doubt(self):
        self.assertFalse(daily.still_settling({'state': 'sending'}))
        self.assertFalse(daily.still_settling({'state': 'sending', 'reserved_at': 'broken'}))
        self.assertFalse(daily.still_settling({'state': 'sending', 'reserved_at': None}))
        self.assertFalse(daily.still_settling({}))

    def test_reconcile_stays_green_while_buffer_is_still_working(self):
        ledger = daily.Ledger.__new__(daily.Ledger)
        ledger.sha, ledger.data = None, {'version': 1, 'deliveries': {
            '2026-09-14:daily:tiktok': self.entry('sending', 0.5)}}
        ledger.set = lambda key, value: ledger.data['deliveries'].__setitem__(key, value)
        with patch.object(daily, 'Ledger', return_value=ledger), \
                patch.object(daily, 'recent_posts', return_value=[]):
            daily.reconcile()  # 例外が出なければ緑

    def test_reconcile_still_goes_red_once_the_window_has_passed(self):
        ledger = daily.Ledger.__new__(daily.Ledger)
        ledger.sha, ledger.data = None, {'version': 1, 'deliveries': {
            '2026-09-14:daily:tiktok': self.entry('sending', 30)}}
        ledger.set = lambda key, value: ledger.data['deliveries'].__setitem__(key, value)
        with patch.object(daily, 'Ledger', return_value=ledger), \
                patch.object(daily, 'recent_posts', return_value=[]):
            with self.assertRaises(SystemExit):
                daily.reconcile()

    def test_the_window_is_a_named_constant(self):
        self.assertIsInstance(daily.STUCK_AFTER_HOURS, (int, float))
        self.assertEqual(daily.STUCK_AFTER_HOURS, 12)


class SnapshotCaption(unittest.TestCase):
    def test_confirmed_bracket_title_promotes_schedule_not_results(self):
        title = '【9/28更新】MLBポストシーズン 組み合わせ確定｜日本時間9/30開幕 #Shorts'
        words = daily.words('morning_postseason', {'title': title})
        self.assertIn('日程', words['long'])
        self.assertNotIn('勝敗', words['lead'])
        self.assertNotIn('進出争い', words['long'])

    def test_clinch_status_title_is_not_series_results(self):
        title = '【9/27更新】MLBポストシーズン最新情勢｜地区優勝・PS進出の確定状況 #Shorts'
        words = daily.words('morning_postseason', {'title': title})
        self.assertEqual(words['long'], '地区優勝・PS進出の確定状況')
        self.assertNotIn('シリーズ', words['lead'])


    def test_run_lookup_retries_and_reports_failure(self):
        # 10/5 19:00、公開済み・未送信の3枠が「投げられる枠はありません」で見送られた。
        # 一覧の取得の失敗を黙って None にしない（取り直し、だめなら理由を出す）。
        day = '2026-10-05'
        run = {'id': 7, 'created_at': '2026-10-05T06:00:46Z'}
        calls = []

        def flaky(path, *a, **k):
            calls.append(path)
            if len(calls) < 3:
                raise OSError('temporary')
            return {'workflow_runs': [run]}
        with patch.object(daily, 'github', side_effect=flaky),                 patch.object(daily.time, 'sleep'):
            self.assertEqual(daily.latest_run('morning_recap.yml', day), run)
        self.assertEqual(len(calls), 3)
        err = io.StringIO()
        with patch.object(daily, 'github', side_effect=OSError('down')),                 patch.object(daily.time, 'sleep'), patch('sys.stderr', err):
            self.assertIsNone(daily.latest_run('morning_recap.yml', day))
        self.assertIn('実行一覧を取れません', err.getvalue())


class SoccerSignalWaitsForPublication(unittest.TestCase):
    """欧州サッカーの作り終わりを合図に、公開の予約まで待ってから送る（12/17・12/18 送られず）。"""

    AT = datetime(2026, 12, 21, 10, 30, tzinfo=timezone.utc)       # 日本時間 19:30 の予約

    def test_wait_is_only_within_the_allowed_minutes(self):
        now = datetime(2026, 12, 21, 10, 10, tzinfo=timezone.utc)
        self.assertEqual(daily.wait_for_publication(self.AT, 35, now), 20 * 60 + daily.PUBLICATION_MARGIN)
        # 待つ指定が無い・長すぎる・もう過ぎた、は待たない。
        self.assertIsNone(daily.wait_for_publication(self.AT, 0, now))
        self.assertIsNone(daily.wait_for_publication(self.AT, 15, now))
        self.assertIsNone(daily.wait_for_publication(self.AT, 35, self.AT + timedelta(minutes=5)))

    def test_future_publication_is_still_a_value_error(self):
        # 今までの呼び手（ValueError で止める所）の動きは変えない。
        self.assertTrue(issubclass(daily.FuturePublication, ValueError))
        run = {'id': 9, 'path': '.github/workflows/soccer_daily.yml', 'head_branch': 'main',
               'conclusion': 'success', 'event': 'workflow_run', 'repository': {'full_name': daily.REPO},
               'created_at': '2026-12-21T10:01:00Z', 'updated_at': '2026-12-21T10:09:00Z'}
        rec = {'video_id': 'abcdefghijk', 'published_at': '2026-12-21T10:07:00Z',
               'publish_at': '2026-12-21T10:30:00Z'}
        with self.assertRaises(daily.FuturePublication) as caught:
            daily.select_record(run, {'daily_soccer': {'2026-12-21': rec}},
                                datetime(2026, 12, 21, 10, 10, tzinfo=timezone.utc), 'daily_soccer')
        self.assertEqual(caught.exception.at, self.AT)

    def main_with(self, argv, select, verify):
        sleeps = []
        with ExitStack() as stack:
            stack.enter_context(patch.object(daily, 'github', return_value={'id': 9}))
            stack.enter_context(patch.object(Path, 'read_text', return_value='{}'))
            picked = stack.enter_context(patch.object(daily, 'select_record', side_effect=select))
            checked = stack.enter_context(patch.object(daily, 'verify_youtube', side_effect=verify))
            ps = stack.enter_context(patch.object(daily, 'verified_ps_skip', return_value=None))
            stack.enter_context(patch.object(daily.time, 'sleep', side_effect=sleeps.append))
            stack.enter_context(patch.object(daily.os, 'environ', {'BUFFER_CHANNELS': 'twitter'}))
            stack.enter_context(patch('sys.argv', ['buffer_daily.py', '--source-run', '9',
                                                   '--kind', 'daily_soccer'] + argv))
            out = stack.enter_context(patch('sys.stdout', new_callable=io.StringIO))
            daily.main()
        return sleeps, picked, checked, ps, out.getvalue()

    def test_waits_for_the_reservation_then_rechecks_youtube(self):
        soon = datetime.now(timezone.utc) + timedelta(minutes=20)
        record = {'video_id': 'abcdefghijk'}
        sleeps, picked, checked, _ps, out = self.main_with(
            ['--publish', '--wait-public', '35'],
            [daily.FuturePublication(soon), ('2026-12-21', record)],
            daily.VideoNotPublic('予約のまま'))
        self.assertEqual(picked.call_count, 2)
        self.assertTrue(19 * 60 < sleeps[0] <= 20 * 60 + daily.PUBLICATION_MARGIN)
        # 予約を待った回は、YouTube の切り替えの遅れを2回まで見直してから見送る。
        self.assertEqual(checked.call_count, 3)
        self.assertEqual(sleeps[1:], [60, 60])
        self.assertIn('[skip]', out)

    def test_without_wait_a_future_reservation_still_stops(self):
        soon = datetime.now(timezone.utc) + timedelta(minutes=20)
        with self.assertRaises(daily.FuturePublication):
            self.main_with(['--publish'], [daily.FuturePublication(soon)], None)

    def test_unpublished_day_is_skipped_quietly(self):
        sleeps, _picked, checked, ps, out = self.main_with(
            ['--publish', '--wait-public', '35', '--skip-if-unpublished'],
            daily.MissingVideoRecord('none'), None)
        self.assertEqual(checked.call_count, 0)
        self.assertEqual(ps.call_count, 0)
        self.assertEqual(sleeps, [])
        self.assertIn('公開していません', out)
        # 指定が無いときは、今までどおり記録が無いのは誤り。
        with self.assertRaises(daily.MissingVideoRecord):
            self.main_with(['--publish'], daily.MissingVideoRecord('none'), None)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
