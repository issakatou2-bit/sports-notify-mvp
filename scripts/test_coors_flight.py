"""再現の比較相手（海抜0m）と集計の比較相手（他球場）を混同しない。"""
import os
from pathlib import Path
import re
import shutil
import unittest
from unittest.mock import patch

import soccer_national_topics as topics
import soccer_national_topics_render as render
import topic_backdrop as video


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'build/coors_real/結果.md'


class CoorsFlight(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, COLLESPO_STYLE='v2', COLLESPO_SOLO_HOST='metan')
        env.start()
        self.addCleanup(env.stop)
        render.render_settings()
        self.doc = topics.mlb_narration('followup-coors-flight')
        self.material = self.doc['followup_material']
        self.video = self.material['backdrop']
        self.lines = self.doc['segments'][:-1]

    def test_script_and_description(self):
        self.assertEqual(topics.check(self.doc), [])
        self.assertEqual(self.doc['title'], '打球が5.4m伸びるロッキーズの球場で本塁打は増える？ #Shorts')
        self.assertEqual([s['speaker'] for s in self.lines], [topics.ZUNDA, topics.METAN]*4 + [topics.ZUNDA])
        expected = [item[key] for item in self.material['items'] for key in ('ask', 'text')]
        self.assertEqual([s['text'] for s in self.lines], expected + self.material['ending'])
        # 共有の集計ファイルがない環境でも、数値の追加・入れ替わりを検出する。
        self.assertEqual([re.findall(r'\d+(?:\.\d+)?', s['text']) for s in self.lines],
                         [[], ['1580', '5.4'], [], ['25.4', '23.0'], [], ['128.5', '4.5'], [], ['65', '114'], []])
        self.assertEqual([[cell for _, cell in item['rows']] for item in self.material['items']],
                         [['+5.4m'], ['23.0%', '25.4%'], ['124.0m', '128.5m'], ['65本', '114本']])
        desc = topics.metadata(self.doc)['snippet']['description']
        for term in ('2024〜2026年', '155〜163km/h', '25〜31度', '7,104本', 'クアーズ256本', 'Baseball Savant'):
            self.assertIn(term, desc)
            self.assertIn(term, render.credit(self.doc, 0))
        self.assertIn('ほかの球場の境目に当てはめた近似の計算', desc)
        self.assertIn('3Dの軌道は、打球の速さ158km/h・角度28度を海抜0mとクアーズの標高で計算した再現です。'
                      '実測の5.4mはほかの球場との比べです。', desc)
        self.assertNotIn('7.6m', desc)

    @unittest.skipUnless(RESULTS.is_file(), '集計原本のある作業場所で照合')
    def test_original_aggregate(self):
        result = RESULTS.read_text(encoding='utf-8')
        for fact in ('2024〜2026年レギュラーシーズン', '155〜163km/h', '25〜31度', '7,104本', 'クアーズ256本',
                     '+5.4m（95%の幅 4.9〜5.9）', 'クアーズ25.4%、ほか23.0%', '実際の本塁打65本', '広さなら114本'):
            self.assertIn(fact, result)
        center = re.search(r'中([\d.]+)・右.*?ほかの球場は[\d.]+・([\d.]+)・', result)
        home, away = map(float, center.groups())
        self.assertIn(f'{home}メートル', self.lines[5]['text'])
        self.assertIn(f'{home-away}メートル', self.lines[5]['text'])

    def test_playback_follows_voice(self):
        starts = self.video['starts']
        counts = [137, 224, 89, 236, 75, 220, 92, 182, 135]
        self.assertEqual(len(starts), len(self.lines))
        self.assertEqual([video.position(starts, i, 0, counts) for i in range(9)],
                         [0, 137, None, None, 195, 270, None, None, None])
        counts[0] += 13
        self.assertEqual(video.position(starts, 1, 1/30, counts), 151)
        self.assertEqual(video.position(starts, 4, 1/30, counts), 196)
        with self.assertRaises(ValueError):
            video.position(['continue'], 0, 0, counts)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg が必要')
    def test_last_frame_and_cards(self):
        file = self.video['file']
        self.assertEqual(video.plate(file, 284).tobytes(), video.plate(file, 400).tobytes())
        self.assertNotEqual(video.plate(file, None).tobytes(), video.plate(file, 284).tobytes())
        for i in range(len(self.lines)):
            im = self.draw(self.doc, i)
            self.assertEqual(render.validate_frame(im, {}, self.doc), [])
            self.assertEqual(len(im.info['duo_layer']), 2)
            body = [e['text'] for e in im.info['v3_layout'] if e['role'] in ('national_fact', 'supplement')]
            if i in (0, 1, 4, 5):
                self.assertCountEqual(body, ['計算した軌道', 'クアーズの標高', '海抜0m'])
            else:
                self.assertIsNone(im.info['v5_ground']['frame'])
                self.assertNotIn('計算した軌道', body)
            self.assertEqual('5.4' in body, i == 2)
            # 映像の上で言い終えた答えは、次の札で伏せない。
            self.assertNotIn('？', body)
            if i == 6:
                self.assertIn('128.5', body)

    def draw(self, doc, i):
        import review_render_v3 as r3
        seg = doc['segments'][i]
        r3.set_caption(seg['text'], 5, 60, speaker=seg['speaker'])
        return render.frame(1.5, seg, doc, {}, i, len(doc['segments']))

    def test_no_backdrop_preserves_normal_canvas(self):
        doc = topics.mlb_narration('followup-all-murakami-vs-all-okamoto')
        self.assertNotIn('backdrop', doc['followup_material'])
        with patch.object(video, 'plate', side_effect=AssertionError('通常回で再現映像を使用')):
            original = self.draw(doc, 0)
            doc['followup_material']['backdrop'] = None
            self.assertEqual(original.tobytes(), self.draw(doc, 0).tobytes())


if __name__ == '__main__':
    unittest.main(argv=[__file__])
