"""予定の時刻に始まらない回を起こす表の試験（12/23）。"""
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import yaml

import ticker_due as ticker

FLOWS = Path(__file__).resolve().parents[1]/'.github/workflows'


def at(clock, day=23):
    return datetime.fromisoformat(f'2026-12-{day:02d}T{clock}:00+09:00')


def trigger(flow):
    wf = yaml.safe_load((FLOWS/flow).read_text(encoding='utf8'))
    return wf.get('on', wf.get(True))


class Due(unittest.TestCase):
    def names(self, now, rows=(), setting=lambda name: 'true'):
        """rows は {ワークフロー: [(時刻, 状態)]}。速報はいつも動いた事にする。"""
        rows = {**{row[0]: [(now, 'done')] for row in ticker.EVERY}, **dict(rows)}
        return dict(ticker.due(now, lambda flow: rows.get(flow, []), setting))

    def test_the_table_matches_each_schedule(self):
        for clock, weekday, flow, inputs, _ in ticker.TIMES:
            hour, minute = map(int, clock.split(':'))
            days = '*' if weekday is None else str((weekday+(1 if hour >= 9 else 0)) % 7)
            self.assertIn(f'{minute} {(hour-9) % 24} * * {days}', [' '.join(str(int(p)) if p.isdigit() else p for p in c['cron'].split()) for c in trigger(flow)['schedule']], flow)
            known = (trigger(flow)['workflow_dispatch'] or {}).get('inputs') or {}
            self.assertLessEqual(set(inputs(at(clock)) if inputs else ()), set(known), flow)

    def test_wakes_only_what_has_not_started(self):
        self.assertEqual(self.names(at('16:31')), {'thumbnail_retry.yml': {}, 'daily_floor.yml': {}})
        self.assertEqual(self.names(at('16:31'), {'thumbnail_retry.yml': [(at('16:21'), 'done')], 'daily_floor.yml': [(at('04:35'), 'done')]}), {'daily_floor.yml': {}})
        self.assertEqual(self.names(at('16:29')), {'thumbnail_retry.yml': {}})
        self.assertNotIn('daily_floor.yml', self.names(at('19:01')))          # 遅れすぎた回は起こさない

    def test_morning_results_carry_the_day_and_a_future_time(self):
        self.assertEqual(self.names(at('07:22'))['soccer_results.yml'], dict(date='2026-12-22', publish='true', publish_at='08:00'))
        self.assertEqual(self.names(at('07:50'))['soccer_results.yml']['publish_at'], '08:25')
        self.assertEqual(self.names(at('07:22'), setting=lambda name: ''), {})

    def test_weekly_long_is_only_on_monday(self):
        self.assertNotIn('soccer_weekly_long.yml', self.names(at('09:20')))
        self.assertEqual(self.names(at('09:20', 28))['soccer_weekly_long.yml'], dict(render_only='false'))

    def test_goal_watch_every_half_hour_without_piling_up(self):
        def woken(ago, state):
            return bool(ticker.due(at('03:00'), lambda flow: [(at('03:00')-timedelta(minutes=ago), state)], lambda name: ''))
        self.assertEqual([woken(20, 'done'), woken(29, 'done'), woken(29, 'busy'), woken(50, 'busy')], [False, True, False, True])

    def test_topic_sns_is_handed_over_hourly_in_the_daytime(self):
        def woken(clock, ago):
            return self.names(at(clock), {'topic_sns.yml': [(at(clock)-timedelta(minutes=ago), 'done')]}).get('topic_sns.yml')
        self.assertEqual([woken('18:41', 30), woken('18:41', 60), woken('03:00', 300), woken('07:59', 300), woken('08:00', 300)],
                         [None, dict(mode='publish'), None, None, dict(mode='publish')])
        for flow, _, inputs, _ in ticker.EVERY:
            known = (trigger(flow)['workflow_dispatch'] or {}).get('inputs') or {}
            self.assertTrue(all(value in known[key]['options'] for key, value in inputs.items()), flow)

    def test_a_failed_run_is_started_once_more(self):
        def woken(*states):
            return 'soccer_weekly_long.yml' in self.names(at('09:50', 28), {'soccer_weekly_long.yml': [(at('09:20', 28), s) for s in states]})
        self.assertEqual([woken('failed'), woken('failed', 'failed'), woken('failed', 'busy'), woken('busy'), woken('done')], [True, False, False, False, False])

    def test_samples_and_uploaded_failures_are_told_apart(self):
        def row(number, title='回', event='schedule', status='completed', conclusion='failure'):
            return dict(createdAt='2026-12-23T00:00:00Z', status=status, conclusion=conclusion, displayTitle=title, event=event, databaseId=number)
        rows = [row(1), row(2), row(3, conclusion='cancelled'), row(4, status='in_progress', conclusion=''), row(5, title='見本　回'), row(6, event='workflow_run'), row(7, conclusion='success')]
        steps = {'1': 'skipped', '2': 'failure'}

        def gh(*args):
            if args[1] == 'list':
                return json.dumps(rows)
            return json.dumps(dict(jobs=[dict(steps=[dict(name='Install', conclusion='failure'), dict(name=ticker.UPLOAD, conclusion=steps[args[2]])])]))
        with patch.object(ticker, 'gh', gh):
            self.assertEqual([s for _, s in ticker.recent('x.yml')], ['failed', 'done', 'done', 'busy', 'done'])

    def test_flows_name_their_samples_and_upload_step(self):
        for flow in {row[2] for row in ticker.TIMES}|{row[0] for row in ticker.EVERY}:
            text = (FLOWS/flow).read_text(encoding='utf8')
            wf = yaml.safe_load(text)
            if {'sample_only', 'render_only'} & set((trigger(flow)['workflow_dispatch'] or {}).get('inputs') or {}):
                self.assertIn(f"'{ticker.SAMPLE}　{wf['name']}' || '{wf['name']}'", wf['run-name'], flow)
            if 'upload_youtube.py --video' in text or 'results_upload.py --video' in text:
                self.assertIn(ticker.UPLOAD, [s.get('name') for job in wf['jobs'].values() for s in job['steps']], flow)

    def test_ticker_calls_it(self):
        step = yaml.safe_load((FLOWS/'news_ticker.yml').read_text(encoding='utf8'))['jobs']['tick']['steps']
        run = next(s for s in step if s.get('name', '').startswith('Wake'))
        self.assertIn('python3 scripts/ticker_due.py', run['run'])
        self.assertIn('SOCCER_RESULTS_PUBLISH', run['env'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
