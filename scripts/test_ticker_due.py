"""予定の時刻に始まらない回を起こす表の試験（12/23）。"""
import unittest
from datetime import datetime, timedelta
from pathlib import Path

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
        """rows は {ワークフロー: [(時刻, 終わったか)]}。速報はいつも動いた事にする。"""
        rows = {'soccer_goal_short.yml': [(now, True)], **dict(rows)}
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
        self.assertEqual(self.names(at('16:31'), {'thumbnail_retry.yml': [(at('16:21'), True)], 'daily_floor.yml': [(at('04:35'), True)]}), {'daily_floor.yml': {}})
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
        def woken(ago, done):
            return bool(ticker.due(at('03:00'), lambda flow: [(at('03:00')-timedelta(minutes=ago), done)], lambda name: ''))
        self.assertEqual([woken(20, True), woken(29, True), woken(29, False), woken(50, False)], [False, True, False, True])

    def test_ticker_calls_it(self):
        step = yaml.safe_load((FLOWS/'news_ticker.yml').read_text(encoding='utf8'))['jobs']['tick']['steps']
        run = next(s for s in step if s.get('name', '').startswith('Wake'))
        self.assertIn('python3 scripts/ticker_due.py', run['run'])
        self.assertIn('SOCCER_RESULTS_PUBLISH', run['env'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
