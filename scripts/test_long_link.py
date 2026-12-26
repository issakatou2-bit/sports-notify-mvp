import os
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import long_link as link
import phase2_shorts
import scheduled_longs as longs
import soccer_player_long as player

NOW = datetime(2026, 12, 26, 23, 59, tzinfo=link.JST)


class LongLinkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.materials = link.read(player.DATA)['players']
        cls.ledger = {link.PLAYER[0]: {}}
        for slug, vid, stamp in [('suzuki-yuito-2026-rich', 'lggCN-Hk1mU', '2026-12-25T20:30:00+09:00'),
                                 ('suzuki-zion-2026', 'nSMb-MnMeuw', '2026-12-26T17:00:00+09:00')]:
            m = cls.materials[slug]
            cls.ledger[link.PLAYER[0]][m['day']] = dict(video_id=vid, title=player.title(m), publish_at=stamp)
        cls.parents = list(link.parents(cls.ledger, NOW))

    def test_exact(self):
        a, b = self.parents
        self.assertIs(link.choose(dict(name='鈴木唯人', club='アストンヴィラ'), self.parents), a)
        self.assertIs(link.choose(dict(club='アストンヴィラ'), self.parents), b)
        self.assertIsNone(link.choose(dict(name='鈴木', club='ヴィラ', title='鈴木唯人郎'), self.parents))
        self.assertIs(link.choose(dict(title='鈴木唯人がゴール', soccer_scorer_snapshot=[
            dict(players=[dict(name='鈴木彩艶')])]), self.parents), a)

    def test_registered_id(self):
        parent = dict(when=NOW, data=dict(player=dict(name='選手', club='クラブ', athlete_id='1234')))
        self.assertIs(link.choose(dict(player_id=1234), [parent]), parent)
        self.assertIsNone(link.choose(dict(player_id=123), [parent]))

    def test_age(self):
        row = dict(video_id='abc', publish_at=(NOW-timedelta(days=60)).isoformat())
        self.assertTrue(link.published(row, NOW, 60))
        self.assertFalse(link.published(row, NOW+timedelta(seconds=1), 60))
        self.assertFalse(link.published(dict(row, privacy='private'), NOW, 60))
        self.assertFalse(link.published(dict(row, hold=True), NOW, 60))
        self.assertEqual(len(list(link.parents(self.ledger, NOW-timedelta(hours=8)))), 1)

    def test_missing_cover(self):
        im = Image.new('RGB', (1080, 1920))
        im.info['short_visible_texts'] = []
        self.assertIs(link.card(im, None), im)
        self.assertIsNone(im.getbbox())
        link.card(im, dict(video_id='absent', label='鈴木唯人の決定率'))
        self.assertEqual(im.info['short_visible_texts'], ['長編：鈴木唯人の決定率'])
        self.assertLessEqual(im.getbbox()[2], 930)

    @patch.dict(os.environ, COLLESPO_OUTRO_LONG='on')
    @patch('long_link.confirmed', return_value={'lggCN-Hk1mU'})
    @patch('synthesize_narration.synth_one', return_value=True)
    @patch('synthesize_narration.audio_duration', return_value=4)
    def test_duration(self, *_):
        with patch.object(link, 'candidates', return_value=self.parents):
            for body, changed in [(40, True), (41, False)]:
                doc = dict(name='鈴木唯人', segments=[dict(kind='outro', text='元')])
                audio = [dict(speaker=2, file='original.wav')]
                times = [body, 2]
                link.prepare(doc, audio, times, 30)
                self.assertEqual(doc['long_link']['video_id'], 'lggCN-Hk1mU')
                self.assertEqual(doc['segments'][-1]['text'] != '元', changed)
                self.assertLessEqual(sum(times), 45)

    def test_disabled(self):
        for setting in ('', 'off', 'true'):
            with patch.dict(os.environ, COLLESPO_OUTRO_LONG=setting):
                doc = dict(segments=[dict(kind='outro', text='元')])
                link.prepare(doc, [], [2], 30)
                self.assertNotIn('long_link', doc)

    def test_material(self):
        for parent in self.parents:
            data = parent['data']
            m = data['player']
            facts = (player.keeper(m) or player).facts(m)
            episodes = longs.highlights(data)
            self.assertLessEqual(len(episodes), 2)
            for h in episodes:
                doc = longs.highlight_narration(data, h['key'], parent['video_id'])
                self.assertFalse(phase2_shorts.check(doc))
                estimate = sum(len(s['text'])/7.5 + .4 for s in doc['segments'])
                self.assertTrue(30 <= estimate <= 45, (h['key'], estimate))
                self.assertEqual(sum('長編' in s['text'] for s in doc['segments']), 1)
                scene = doc['segments'][2]['meta']['scene']
                if h['key'] == 'locations':
                    self.assertEqual(scene['inside'], facts['inside'])
                    self.assertEqual(sum(g['goal'] for g in scene['points']), m['goals'])
                    self.assertEqual(len(data['flow']), m['goals'])
                if h['key'] == 'save-rank':
                    self.assertEqual((scene['rate'], scene['gap']), (facts['rate'], round(facts['rate']-facts['average'], 1)))
                    self.assertIn(f"{facts['rank']}位", str(doc['segments'][4]['meta']['scene']['rows']))
                    self.assertNotIn('rank', scene)      # 答えの順位を先に見せない
                doc['segments'][1]['text'] = '別の数字'
                self.assertTrue(phase2_shorts.check(doc))
        m = self.materials['japan-goals-2026']
        d = dict(kind=link.PLAYER[0], player=m, key=m['day'], can_make=True)
        self.assertFalse(phase2_shorts.check(longs.highlight_narration(d, 'worth', 'abcdefghijk')))

    def test_rank_words(self):
        """順位と平均との差の言い方は数字から決める（決め打ちの文が別の選手で嘘にならない）。"""
        m = next(p['data']['player'] for p in self.parents if p['data']['player'].get('view') == 'keeper')
        module = player.keeper(m)
        real = module.facts(m)
        for rank, average, words in [(9, 68.8, ('真ん中より上ね', '上回った')), (15, 75.0, ('真ん中より下ね', '3.1ポイント下回った')),
                                     (1, 60.0, ('いちばん上よ', '上回った')), (12, real['rate'], ('真ん中より下ね', '平均と同じよ'))]:
            with patch.object(module, 'facts', return_value=dict(real, rank=rank, average=average, among=20)):
                text = ''.join(link.highlights(dict(player=m))[0]['panels'][i][1] for i in range(3))
            for word in words:
                self.assertIn(word, text)

    @patch('long_link.confirmed', return_value={'lggCN-Hk1mU', 'nSMb-MnMeuw'})
    def test_slots(self, _):
        morning = NOW.replace(hour=10)
        for days, expected in enumerate(['locations', 'save-rank', 'accuracy', 'swing']):
            now = morning+timedelta(days=days)
            _, h, at = next(link.due(self.ledger, now))
            self.assertEqual((h['key'], at.hour), (expected, 12))
            self.assertFalse(list(link.due(self.ledger, at)))
        busy = dict(self.ledger, asset={'other': dict(video_id='other', publish_at=morning.replace(hour=12, minute=0).isoformat())})
        self.assertEqual(next(link.due(busy, morning))[2].minute, 30)
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, COLLESPO_PLAYER_HIGHLIGHT='false'):
            self.assertEqual(link.shortlist(Path(folder), self.ledger, morning, 0), 1)
            self.assertEqual((Path(folder)/'1/player_slot.txt').read_text().strip(), 'sample')
        d = self.parents[0]['data']
        self.assertTrue(link.repeated(dict(soccer_analysis_topic={'a': dict(title='鈴木唯人のシュートの位置')}),
                                      d, longs.highlights(d)[0]))

    def test_related(self):
        rows = {str(i): dict(title='鈴木唯人の得点', video_id=str(i), publish_at=NOW.isoformat()) for i in range(14)}
        rows['13']['publish_at'] = (NOW-timedelta(days=31)).isoformat()
        rows['12']['held'] = True
        with patch.object(link, 'views', return_value={k: int(k) for k in rows}):
            actual = longs.related_rows(dict(self.ledger, soccer_results=rows), {}, NOW)
        self.assertEqual([int(k) for k, _ in actual], list(range(11, 1, -1)))


if __name__ == '__main__':
    unittest.main(argv=[__file__])

