"""Execute the actual workflow shell with a fake publisher: never use credentials."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import yaml

BASH = shutil.which('bash')
if os.name == 'nt':
    candidate = Path('C:/Program Files/Git/bin/bash.exe')
    BASH = str(candidate) if candidate.exists() else None


@unittest.skipUnless(BASH, 'bash is needed to exercise the runner shell')
class BatchDelivery(unittest.TestCase):
    def execute(self, mode, fail='', event='', source_path=''):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/buffer_daily.yml').read_text(encoding='utf-8')
        script = next(s['run'] for s in yaml.safe_load(workflow)['jobs']['deliver']['steps']
                      if s.get('name') == 'Validate or distribute the daily video')
        script = script.replace("${{ inputs.kind || 'daily' }}", 'daily')
        script = script.replace('/tmp/due.tsv', '"$TEST_DIR/due.tsv"')
        fake = '''
python() {
  case "$*" in
    *--reconcile*) echo CHECK; [ "$FAIL" != reconcile ]; return ;;
    *--list-due*) [ "$FAIL" != list ] || return 1; printf 'morning\\t123\\nmorning_press\\t123\\n'; return ;;
    *) echo "CALL:$*"; if [[ "$*" == *'--kind morning '* ]] && [ "$FAIL" = first ]; then return 1; fi ;;
  esac
}
'''
        with tempfile.TemporaryDirectory() as directory:
            return subprocess.run([BASH, '--noprofile', '--norc', '-eo', 'pipefail'],
                                  input=fake + script, text=True, encoding='utf-8',
                                  capture_output=True, env={**os.environ, 'MODE': mode,
                                  'FAIL': fail, 'SOURCE_RUN': '123',
                                  'TEST_DIR': directory.replace('\\', '/'),
                                  'GITHUB_EVENT_NAME': event,
                                  'SOURCE_PATH': source_path})

    def test_failure_is_reported_after_remaining_kinds_are_attempted(self):
        result = self.execute('publish_due', 'first')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('--kind morning_press --source-run 123 --publish', result.stdout)

    def test_successful_batch_finishes_successfully(self):
        result = self.execute('publish_due')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count('CALL:'), 2)

    def test_listing_failure_does_not_appear_as_no_work(self):
        result = self.execute('publish_due', 'list')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('CALL:', result.stdout)

    def test_explicit_reconcile_never_creates_posts(self):
        result = self.execute('reconcile')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('CALL:', result.stdout)
        self.assertNotEqual(self.execute('reconcile', 'reconcile').returncode, 0)

    def test_validation_is_not_publication(self):
        result = self.execute('validate')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--source-run 123', result.stdout)
        self.assertNotIn('--publish', result.stdout)

    def test_after_forecast_published_evening_kinds_follow(self):
        # 19:00予告の配信（workflow_run）の後、公開済みの夕方の枠も投げる。
        result = self.execute('publish', event='workflow_run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--source-run 123 --kind daily --publish', result.stdout)
        self.assertIn('--kind morning --source-run 123 --publish', result.stdout)
        self.assertIn('--kind morning_press --source-run 123 --publish', result.stdout)

    def test_evening_kind_failure_after_forecast_is_only_a_warning(self):
        result = self.execute('publish', 'first', event='workflow_run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--kind morning_press --source-run 123 --publish', result.stdout)
        self.assertIn('::warning::', result.stdout)

    def test_manual_publication_does_not_chase_other_kinds(self):
        result = self.execute('publish', event='workflow_dispatch')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count('CALL:'), 1)

    def test_soccer_signal_sends_only_tonights_soccer(self):
        # 欧州サッカーの作り終わりの合図は、その枠だけ。MLB の予告や夕方の枠を追わない。
        result = self.execute('publish', event='workflow_run',
                              source_path='.github/workflows/soccer_daily.yml')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count('CALL:'), 1)
        self.assertIn('--source-run 123 --kind daily_soccer --publish --wait-public 35 --skip-if-unpublished',
                      result.stdout)

    def test_mlb_signal_is_unchanged(self):
        result = self.execute('publish', event='workflow_run',
                              source_path='.github/workflows/daily_notify.yml')
        self.assertIn('--source-run 123 --kind daily --publish', result.stdout)
        self.assertNotIn('daily_soccer', result.stdout)

    def test_soccer_signal_does_not_rerun_asset_backfill(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/buffer_daily.yml').read_text(encoding='utf-8')
        jobs = yaml.safe_load(workflow)
        on = jobs.get('on', jobs.get(True))
        self.assertIn('毎日 19:00　欧州サッカー', on['workflow_run']['workflows'])
        step = next(s for s in jobs['jobs']['deliver']['steps']
                    if s.get('name') == 'Backfill only reviewed v3 assets after publication')
        self.assertIn("github.event.workflow_run.path != '.github/workflows/soccer_daily.yml'", step['if'])


if __name__ == '__main__':
    unittest.main(argv=['test_buffer_workflow'])
