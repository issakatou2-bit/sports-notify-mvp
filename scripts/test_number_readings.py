"""本人の分数の指摘と助数詞の実エンジン回帰材料。"""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from notability_engine import apply_readings
from scripts import number_readings, phrase_readings


class NumberReadingsTest(unittest.TestCase):
    def test_fraction_spellings_and_denominators(self):
        for n, word in enumerate(('いち', 'に', 'さん', 'よん', 'ご', 'ろく', 'なな', 'はち', 'きゅう', 'じゅう'), 1):
            for denominator in (str(n), str(n).translate(str.maketrans('0123456789', '０１２３４５６７８９')),
                                '十' if n == 10 else number_readings.DIGITS[n]):
                with self.subTest(denominator=denominator):
                    self.assertEqual(apply_readings(denominator + '分の一'), word + 'ぶんの一')
        for source, expected in [('3分の1', 'さんぶんの1'), ('三分の一', 'さんぶんの一'),
                                 ('３分の２以上', 'さんぶんの２以上'), ('6回3分の1', '6回さんぶんの1'),
                                 ('十二分の五', 'じゅうにぶんの五'), ('１００分の１', 'ひゃくぶんの１')]:
            self.assertEqual(apply_readings(source), expected)

    def test_farm_levels_are_not_amperes(self):
        # 12/23 本人「MLBの３Aを３アンペアって読んでる」
        for source, expected in (('2026年は3Aで25本塁打', '2026年はスリーエーで25本塁打'), ('３Ａへ降格', 'スリーエーへ降格'),
                                 ('2Aと1A', 'ツーエーとワンエー'), ('5Wの成績', '5ダブリューの成績')):
            with self.subTest(source=source):
                self.assertEqual(apply_readings(source), expected)
                self.assertEqual(phrase_readings.unresolved(apply_readings(source)), [])
        for text in ('AAA級', '3AB', 'A3', '1.3Aの電流', '3Dの映像'):
            self.assertEqual(phrase_readings.unresolved(text), [], text)

    def test_can_enter_is_hairu(self):
        # 12/23 本人「圏内に入れる、をいれる、って読んでる」
        for source, expected in (('EL圏内に入れるかしら', 'EL圏内に這入れるかしら'), ('4位以内に入れず', '4位以内に這入れず'),
                                 ('プレーオフに入れない', 'プレーオフに這入れない'), ('CL圏に入れそう', 'CL圏に這入れそう')):
            with self.subTest(source=source):
                self.assertEqual(phrase_readings.apply(source, {}), expected)
        for text in ('圏内に入れば', '圏内に入った', '首位に入れ替わる', '先発に入れる', '冷蔵庫に入れる', '計算に入れない'):
            self.assertEqual(phrase_readings.apply(text, {}), text)

    def test_rate_is_bu_and_record_is_draw(self):
        # 12/29 「3割4分7厘」をヨンプン、「1勝1分2敗」をイップンと読んでいた
        for source, expected in (('3割4分7厘', '3割4ぶ7厘'), ('打率3割1分よ', '打率3割1ぶよ'), ('勝率5割5分', '勝率5割5ぶ'),
                                 ('1勝1分2敗', '1勝1引き分け2敗'), ('3勝3分0敗で', '3勝3引き分け0敗で'),
                                 ('2勝1分の', '2勝1引き分けの'), ('2勝1分けの', '2勝1引き分けの')):
            with self.subTest(source=source):
                self.assertEqual(phrase_readings.apply(source, {}), expected)
                self.assertEqual(phrase_readings.unresolved(phrase_readings.apply(source, {})), [])
        for text in ('後半45分', '3分の1', '5勝10分間', '90分で2勝', '10割の3分の1'):
            self.assertEqual(phrase_readings.apply(text, {}), text)
        from scripts.synthesize_narration import baseball_average_reading as avg
        self.assertEqual(avg('村上が.347、岡本が.310、.207、.045'), '村上が3割4ぶ7厘、岡本が3割1ぶ、2割7厘、4ぶ5厘')

    def test_top_is_ue(self):
        for source, expected in (('いちばん上は、ケレハー', 'いちばんうえは、ケレハー'), ('一番上の4人', '一番うえの4人'), ('いちばん上が日本', 'いちばんうえが日本')):
            with self.subTest(source=source):
                self.assertEqual(phrase_readings.apply(source, {}), expected)
        for text in ('一番上手い', 'いちばん上がった', '一番上位', 'いちばん上達した'):
            self.assertEqual(phrase_readings.apply(text, {}), text)

    def test_same_place_is_tokoro(self):
        self.assertEqual(phrase_readings.apply('あせって同じ所を痛めたら', {}), 'あせって同じところを痛めたら')
        for text in ('同じ所属先', '同じ所在地', '同じ所要時間', '同じ所得', '同じ場所', '高い所にいる'):
            self.assertEqual(phrase_readings.apply(text, {}), text)

    def test_time_and_non_fraction_stay_unchanged(self):
        for text in ('3分', '三分', '３分', '3分の休憩', '十分な休息', '午後3時3分', '1本・3杯・6回', '三分咲き'):
            self.assertEqual(apply_readings(text), text)

    def test_every_voice_gets_shared_rule(self):
        import scripts.synthesize_narration as sn
        for speaker in (2, 3, 108):
            with patch.object(sn.requests, 'post') as post, patch.object(sn.name_reading_guard, 'prepare_query', return_value={}), \
                 patch.object(sn.name_reading_guard, 'validate_query', return_value={}), patch.object(Path, 'write_text'), patch.object(Path, 'write_bytes'), patch('voice_manifest.record_file'):
                post.return_value.json.return_value = {}
                post.return_value.content = b'wav'
                self.assertTrue(sn.synth_one('3分の1', speaker, Path('test.wav')))
                self.assertEqual(post.call_args_list[0].kwargs['params']['text'], 'さんぶんの1')

    def test_saved_counter_queries(self):
        rows = json.loads((Path(__file__).parent/'fixtures/number_readings/counters.json').read_text(encoding='utf8'))
        self.assertEqual(len(rows), 160)
        for row in rows:
            self.assertIn(row['observed'], row['expected'], row['text'])
            self.assertEqual(apply_readings(row['text']), row['text'])

    @unittest.skipUnless(os.getenv('COLLESPO_TEST_VOICEVOX_URL'), '実エンジンは明示時のみ')
    def test_live_queries(self):
        import requests
        session = requests.Session(); session.trust_env = False
        url = os.environ['COLLESPO_TEST_VOICEVOX_URL']
        rows = json.loads((Path(__file__).parent/'fixtures/number_readings/counters.json').read_text(encoding='utf8'))
        for speaker in (2, 3):
            for text, expected in [(r['text'], r['expected']) for r in rows] + [
                    ('3分の1', ['サンブンノイチ']), ('三分の一', ['サンブンノイチ']),
                    ('３分の２以上', ['サンブンノニイジョオ']), ('3分', ['サンプン'])]:
                response = session.post(url+'/audio_query', params={'text': apply_readings(text), 'speaker': speaker}, timeout=30)
                response.raise_for_status()
                got = ''.join(m['text'] for p in response.json()['accent_phrases'] for m in p['moras'])
                self.assertIn(got, expected, (speaker, text, got))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
