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
        self.assertTrue(r.run(rows, Fake(), 0, lambda a, i: '2026-12-23T00:00:00Z 作りました')[0])
        ok, lines = r.run(rows, Fake(), 0, lambda a, i: "2026-12-23T00:00:00Z [error] 投稿前検査 [daily_soccer] 説明欄に『四国めたん』の表記がありません")
        self.assertFalse(ok)
        self.assertIn('四国めたん', '\n'.join(lines))
        for result in ('failure', 'late'):
            self.assertFalse(r.run(rows, Fake(result), 0, lambda a, i: '')[0])

    def test_the_command_text_itself_is_not_a_finding(self):
        self.assertEqual(r.findings("2026-12-23T00:00:00Z \x1b[36;1mecho 作れないため\x1b[0m\n"), [])

    def test_clock_and_check_only_run_in_rehearsal_only(self):
        doc = yaml.safe_load((ROOT/'.github/workflows/soccer_daily.yml').read_text(encoding='utf-8'))
        steps = {s.get('name'): s for s in doc['jobs']['build']['steps']}
        for name in ('Rehearsal clock', 'Check the upload without uploading'):
            self.assertIn('inputs.sample_only && inputs.rehearse', steps[name]['if'])
        self.assertIn('--check-only', steps['Check the upload without uploading']['run'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
