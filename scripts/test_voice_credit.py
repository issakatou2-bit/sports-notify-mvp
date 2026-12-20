"""説明欄の声の表記が、台本で実際に話した声と合っているか。

12/19・12/20 の毎日のサッカー（見た目 v6・めたん1人）で、説明欄に
「音声: VOICEVOX:ずんだもん」と書き、投稿前の検査で止まった。
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import upload_gate
import upload_youtube

ROOT = Path(__file__).resolve().parents[1]

GAME = {
    'game_id': '560699', 'competition_code': 'PL', 'league': 'プレミアリーグ',
    'start_time_utc': '2026-12-20T16:30:00+00:00', 'start_time_jst': '12/21 01:30',
    'is_notable': True, 'home_team_name': 'アーセナル', 'away_team_name': 'マンチェスターU',
    'home_has_jp': False, 'away_has_jp': False, 'reasons': [],
}


def credit_line(segments, look='v6'):
    with tempfile.TemporaryDirectory() as tmp:
        games = Path(tmp) / 'soccer_games.json'
        games.write_text(json.dumps({'games': [GAME]}, ensure_ascii=False), encoding='utf-8')
        narration = Path(tmp) / 'soccer_narration.json'
        narration.write_text(json.dumps({'segments': segments}, ensure_ascii=False), encoding='utf-8')
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            with patch.dict(os.environ, {'COLLESPO_SHORT_LOOK': look, 'COLLESPO_SOCCER_LOOK': look}):
                meta = upload_youtube.build_metadata(str(games), '12月20日', kind='daily',
                                                     narration_path=str(narration), sport='soccer')
        finally:
            os.chdir(cwd)
    description = meta['snippet']['description']
    lines = [line for line in description.splitlines() if line.startswith('音声: VOICEVOX')]
    return lines, upload_gate.credit_issues(upload_gate.with_voice_hosts(segments), description)


def seg(speaker, text='日本時間23時、サンダーランド対クリスタルパレス。'):
    return {'kind': 'talk', 'speaker': speaker, 'text': text}


class VoiceCreditTests(unittest.TestCase):
    def test_metan_only_soccer_preview_credits_metan(self):
        lines, issues = credit_line([seg(2), seg(2), seg(2, 'なるほどと思ったら、高評価してね。')])
        self.assertEqual(lines, ['音声: VOICEVOX:四国めたん'])
        self.assertEqual(issues, [])

    def test_duo_credits_both(self):
        lines, issues = credit_line([seg(2), seg(3)])
        self.assertEqual(lines, ['音声: VOICEVOX:ずんだもん / VOICEVOX:四国めたん'])
        self.assertEqual(issues, [])

    def test_zundamon_only_lists_both_as_before(self):
        lines, _ = credit_line([seg(3), seg(3)])
        self.assertEqual(lines, ['音声: VOICEVOX:ずんだもん / VOICEVOX:四国めたん'])


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
