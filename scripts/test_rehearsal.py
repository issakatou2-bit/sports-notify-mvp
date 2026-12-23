import sys
import unittest
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'scripts'))
import rehearsal as r


class Fake:
    ref = 'main'

    def __init__(self, result='success'):
        self.result, self.sent = result, []

    def request(self, path, data=None):
        self.sent.append((path, data))
        return dict(workflow_run_id=len(self.sent))

    def wait(self, run_id, deadline):
        if self.result == 'late':
            raise TimeoutError
        return self.result


class RehearsalTest(unittest.TestCase):
    def test_weekly_only_on_sunday_night_and_nothing_publishes(self):
        sunday = r.plan(datetime(2026, 12, 27, 22, 20, tzinfo=r.JST))
        self.assertEqual([x[1] for x in sunday], ['soccer_daily.yml', 'soccer_weekly_long.yml'])
        self.assertEqual(sunday[1][2], dict(render_only='true', monday='2026-12-28'))
        self.assertEqual(sunday[0][2]['sample_only'], 'true')
        self.assertEqual(len(r.plan(datetime(2026, 12, 23, 22, 20, tzinfo=r.JST))), 1)

    def test_quiet_fallback_counts_as_a_stop(self):
        rows = r.plan(datetime(2026, 12, 23, 22, 20, tzinfo=r.JST))
        self.assertTrue(r.run(rows, Fake(), 0, lambda a, i: '2026-12-23T00:00:00Z 作りました', lambda *a: True)[0])
        ok, lines = r.run(rows, Fake(), 0, lambda a, i: "2026-12-23T00:00:00Z [error] 投稿前検査 [daily_soccer] 説明欄に『四国めたん』の表記がありません")
        self.assertFalse(ok)
        self.assertIn('四国めたん', '\n'.join(lines))
        for result in ('failure', 'late'):
            self.assertFalse(r.run(rows, Fake(result), 0, lambda a, i: '')[0])

    def test_a_night_without_games_is_not_reported_as_passed(self):
        rows = r.plan(datetime(2026, 12, 23, 22, 20, tzinfo=r.JST))
        log = '2026-12-23T00:00:00Z {"selected_ids": [], "count": 0, "reason": "対象時間帯の試合なし", "rejected": []}'
        held = '2026-12-23T00:00:00Z {"count": 1, "reason": ""}\n2026-12-23T00:00:00Z \x1b[36;1mecho "今日は注目試合（懸かっている物）を予約した"\x1b[0m'
        for log, conclusion, passed, word in ((log, 'skipped', True, '動画なし（対象時間帯の試合なし'), (log, 'success', True, '通った'),
                                              (held, 'skipped', False, '**要確認**')):
            fake = Fake()
            fake.request = lambda path, data=None: dict(workflow_run_id=1, jobs=[dict(
                steps=[dict(name=r.FINISHED['soccer_daily.yml'], conclusion=conclusion)])])
            ok, lines = r.run(rows, fake, 0, lambda a, i: log)
            self.assertEqual(ok, passed)
            self.assertTrue(lines[0].startswith('- '+word), lines)

    def test_a_late_schedule_does_not_repeat_the_night(self):
        from types import SimpleNamespace
        now = datetime(2026, 12, 24, 4, 37, tzinfo=r.JST)
        past = lambda at, how='success': SimpleNamespace(request=lambda path: dict(workflow_runs=[dict(created_at=at, conclusion=how)]))
        self.assertTrue(r.done_tonight(past('2026-12-23T13:22:00Z'), now))
        self.assertTrue(r.done_tonight(past('2026-12-23T13:22:00Z', 'failure'), now))
        self.assertFalse(r.done_tonight(past('2026-12-23T13:22:00Z', 'cancelled'), now))
        self.assertFalse(r.done_tonight(past('2026-12-22T13:22:00Z'), now))

    def test_the_finishing_steps_exist(self):
        for flow, name in r.FINISHED.items():
            doc = yaml.safe_load((ROOT/'.github/workflows'/flow).read_text(encoding='utf-8'))
            self.assertIn(name, [s.get('name') for job in doc['jobs'].values() for s in job['steps']])

    def test_the_command_text_itself_is_not_a_finding(self):
        self.assertEqual(r.findings("2026-12-23T00:00:00Z \x1b[36;1mecho 作れないため\x1b[0m\n"), [])

    def test_clock_and_check_only_run_in_rehearsal_only(self):
        doc = yaml.safe_load((ROOT/'.github/workflows/soccer_daily.yml').read_text(encoding='utf-8'))
        steps = {s.get('name'): s for s in doc['jobs']['build']['steps']}
        for name in ('Rehearsal clock', 'Check the upload without uploading'):
            self.assertIn('inputs.sample_only && inputs.rehearse', steps[name]['if'])
        self.assertIn('--check-only', steps['Check the upload without uploading']['run'])

    def test_the_token_does_not_follow_the_redirect_to_the_log_store(self):
        # GitHub の記録は別の置き場へ転送される。鍵まで送ると 401 で断られ、通った回も「要確認」になる（12/23）。
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from types import SimpleNamespace
        seen = {}

        class Host(BaseHTTPRequestHandler):
            def do_GET(self):
                seen[self.path] = self.headers.get('Authorization')
                self.send_response(302 if self.path.endswith('/logs') else 200)
                if self.path.endswith('/logs'):
                    self.send_header('Location', '/store')
                self.end_headers()
                if self.path == '/store':
                    self.wfile.write('記録の本文'.encode())

            def log_message(self, *args):
                pass

        host = HTTPServer(('127.0.0.1', 0), Host)
        threading.Thread(target=host.serve_forever, daemon=True).start()
        try:
            actions = SimpleNamespace(base=f'http://127.0.0.1:{host.server_port}', token='x', request=lambda path: dict(jobs=[dict(id=1)]))
            self.assertEqual(r.job_logs(actions, 9), '記録の本文')
        finally:
            host.shutdown()
            host.server_close()
        self.assertEqual(seen, {'/jobs/1/logs': 'Bearer x', '/store': None})


if __name__ == '__main__':
    unittest.main(argv=[__file__])
