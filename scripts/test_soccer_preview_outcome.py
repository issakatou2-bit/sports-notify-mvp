"""今夜の欧州サッカーの結末を残し、健康診断が「見送り」と「止まった」を分けて出す（12/18〜20）。"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault('COLLESPO_SOCCER_LOOK', 'v5')
os.environ.setdefault('COLLESPO_SHORT_LOOK', 'v4')
import healthcheck as hc
import soccer_preview_outcome as outcome

ROOT = Path(__file__).resolve().parents[1]
JST = timezone(timedelta(hours=9))
DAY = '2026-12-20'
# 選定で「対象なし」と決まった日の材料（その日のうちに見れば見送りと分かる）。
EMPTY_DAY = {'generated_at': '2026-12-20T09:55:00Z', 'games': [],
             'preview_selection': {'day': DAY, 'selected_ids': [], 'count': 0,
                                   'reason': '注目度がしきい値以上の試合なし'}}
# 翌朝には材料が次の日の分に取り直されている。
NEXT_DAY = {'generated_at': '2026-12-21T00:30:00Z', 'games': []}


def decide(**change):
    base = dict(uploaded='', stake='', gate='success', count='2', length_skip='', sanity='success',
                retry='skipped', upload='success', soccer={}, day=DAY)
    base.update(change)
    return outcome.decide(**base)


class Decide(unittest.TestCase):
    def test_each_ending(self):
        self.assertEqual(decide(uploaded='true')[0], 'published')
        self.assertEqual(decide(stake='true', count='0'),
                         ('skip', '注目試合（懸かっている物）を出した日'))
        self.assertEqual(decide(gate='failure', count='')[0], 'failed')
        self.assertEqual(decide(count='0', soccer=EMPTY_DAY), ('skip', '注目度がしきい値以上の試合なし'))
        self.assertEqual(decide(length_skip='true')[0], 'skip')
        # 12/18：事実の検査で止まり、次点でも通らなかった。
        self.assertEqual(decide(sanity='failure', retry='failure', upload='skipped'),
                         ('held', '事実の検査で保留'))
        # 次点で通って出たなら published（uploaded が立つ）。
        self.assertEqual(decide(sanity='failure', retry='success', uploaded='true')[0], 'published')
        # 12/19・12/20：作れたが投稿前の検査（説明欄の声の表記）で止まった。
        self.assertEqual(decide(upload='failure')[0], 'failed')
        self.assertIn('投稿', decide(upload='failure')[1])

    def test_material_failure_is_not_counted_as_a_skip(self):
        # 材料が取れなかった日は「見送り」にしない。今までどおり要確認。
        failed = dict(EMPTY_DAY, preview_selection=dict(EMPTY_DAY['preview_selection'],
                                                        source_errors=['football-data 503']))
        self.assertEqual(decide(count='0', soccer=failed)[0], 'unknown')
        self.assertEqual(decide(count='0', soccer=NEXT_DAY)[0], 'unknown')


class Record(unittest.TestCase):
    def test_published_is_not_overwritten_and_old_days_are_dropped(self):
        now = datetime(2026, 12, 20, 19, 40, tzinfo=JST)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'outcomes.json'
            outcome.record('2026-10-01', 'skip', '古い', 1, path, now)
            outcome.record(DAY, 'published', '', 2, path, now)
            kept = outcome.record(DAY, 'failed', '後の見本の回', 3, path, now)
            self.assertEqual(kept['state'], 'published')
            data = hc.load(str(path))
            self.assertNotIn('2026-10-01', data)
            self.assertEqual(outcome.lookup(data, DAY)['run_id'], '2')
        self.assertEqual(outcome.lookup(None, DAY), {})
        self.assertEqual(outcome.lookup({DAY: {'state': 'odd'}}, DAY), {})


class HealthCheck(unittest.TestCase):
    def check(self, outcomes):
        # 本物の材料は読まない（診断の load を差し替え、ファイル名で写しを返す）。
        files = {'soccer_games.json': NEXT_DAY, 'soccer_preview_outcomes.json': outcomes}
        with patch.object(hc, 'load', side_effect=lambda p: files.get(Path(p).name) or {}), \
             patch.object(hc, 'EXPECTED_DAILY', []):
            lines, missing, skipped, _ = hc.check_videos(DAY)
        return [l for l in lines if 'サッカー' in l], missing, skipped

    def test_skip_recorded_by_the_run_is_a_normal_skip(self):
        lines, missing, skipped = self.check({DAY: {'state': 'skip', 'reason': '注目試合（懸かっている物）を出した日',
                                                    'run_id': '9'}})
        self.assertEqual((missing, skipped), (0, 1))
        self.assertIn('見送り', lines[0])
        self.assertIn('懸かっている物', lines[0])

    def test_stopped_run_says_it_stopped_and_where(self):
        lines, missing, skipped = self.check({DAY: {'state': 'failed', 'reason': '投稿の段で止まった（投稿前の検査など）',
                                                    'run_id': '50610767789'}})
        self.assertEqual((missing, skipped), (1, 0))
        self.assertIn('**出ていない**', lines[0])
        self.assertIn('止まった', lines[0])
        self.assertIn('50610767789', lines[0])

    def test_without_a_record_the_old_warning_stays(self):
        lines, missing, skipped = self.check({})
        self.assertEqual((missing, skipped), (1, 0))
        self.assertIn('**要確認**', lines[0])


class Workflow(unittest.TestCase):
    def test_run_records_the_outcome_before_committing(self):
        import yaml
        wf = yaml.safe_load((ROOT / '.github/workflows/soccer_daily.yml').read_text(encoding='utf-8'))
        steps = wf['jobs']['build']['steps']
        names = [s.get('name') for s in steps]
        at = names.index("Record tonight's outcome for the health check")
        self.assertLess(at, names.index('Commit record'))
        step = steps[at]
        self.assertIn('always()', step['if'])
        self.assertIn('scripts/soccer_preview_outcome.py', step['run'])
        commit = steps[names.index('Commit record')]['run']
        self.assertIn('data/soccer_preview_outcomes.json', commit)
        gate = next(s for s in steps if s.get('id') == 'gate')['run']
        self.assertIn('stake=true', gate)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
