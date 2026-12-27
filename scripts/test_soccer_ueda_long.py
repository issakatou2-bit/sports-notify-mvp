"""上田の長編・掛け合い・締め。保存した材料だけで調べる。"""
import copy
import unittest

import soccer_player_long as player
import soccer_ueda_long as ueda


class UedaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.players = player.load(player.DATA)['players']
        cls.m = cls.players['ueda-ayase-2026']
        cls.doc = player.dialogue(cls.m)

    def test_episode(self):
        player.validate_document(self.doc)
        f = ueda.facts(self.m)
        self.assertEqual((f['among'], f['shots'], f['on']), (333, 9, 5))
        self.assertIn('4試合で1勝1分2敗', self.doc['title'])
        self.assertTrue(240 <= player.estimate(self.doc) <= 300)
        share, run = player.check_turns(self.doc)
        self.assertTrue(.33 <= share <= .42)
        self.assertLessEqual(run, 3)
        for seg in self.doc['segments']:
            if seg['speaker'] == 3:
                self.assertNotRegex(seg['text'], '[0-9０-９]')

    def test_inconsistent_material(self):
        for path in [('matches', 2, 'against'), ('comparison', 'players', 0, 'shots'),
                     ('champions', 4, 'stats', 'totalGoals'), ('next', 'time'), ('points', 0, 'inside')]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                m = copy.deepcopy(self.m)
                row = m
                for key in path[:-1]:
                    row = row[key]
                row[path[-1]] = 99
                player.validate_material(m)

    def test_share_and_run_are_independent(self):
        for speakers, length in [([3, 2], 1), ([2, 2, 2, 2, 3], 24)]:
            segments = [dict(kind='talk', speaker=i, text='あ'*(length if i == 3 else 10)) for i in speakers]
            with self.assertRaises(ValueError):
                player.check_turns(dict(self.doc, segments=segments))
            with self.assertWarns(UserWarning):
                player.check_turns(dict(self.doc, segments=segments,
                                        soccer_player_long_material=self.players['suzuki-yuito-2026']))

    def test_end_screen(self):
        for material in self.players.values():
            doc = player.dialogue(material)
            self.assertEqual(doc['panels']['closing']['v2']['layout'], 'week_ask')
            closing = [s for s in doc['segments'] if s['panel'] == 'closing']
            self.assertTrue(12 <= player.estimate(dict(segments=closing)) <= 20)
        segments = [dict(panel=k) for k in ('next', 'closing', 'closing')]
        for length, want in [(5, 12), (10, 12), (18, 20)]:
            durations = [25, length, 2]
            player.fit_closing(segments, durations)
            self.assertEqual(sum(durations[1:]), want)
        with self.assertRaises(ValueError):
            player.fit_closing(segments, [25, 19, 2])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
