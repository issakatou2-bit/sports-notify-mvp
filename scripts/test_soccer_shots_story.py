"""シュートの分析の回（12/22）。確認済みの材料（鈴木唯人）と、小さな偽の試合で確かめる。"""
import copy
import os
import re
import unittest
from datetime import date

os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
import short_content
import soccer_national_topics as shared
import soccer_national_topics_render as render
import soccer_shots_data as data
import soccer_shots_motion as motion
import soccer_shots_story as story

TOPIC = 'analysis-suzuki-yuito-shots-2026'
TARGET = 'analysis-ueda-ayase-on-target-2026'
FOULED = 'analysis-doan-ritsu-fouled-2026'
UNBEATEN = 'analysis-suzuki-zion-unbeaten-2026'


def play(ident, kind, who='A', x=90, text='from the centre of the box'):
    return dict(play=dict(id=ident, type=dict(type=kind), text=text, fieldPositionX=x, fieldPositionY=50, participants=[dict(athlete=dict(displayName=who))]))


def summary(shots, goals, plays):
    stats = [dict(name='appearances', value=1), dict(name='totalShots', value=shots), dict(name='shotsOnTarget', value=goals), dict(name='totalGoals', value=goals)]
    return dict(header=dict(id='1'), commentary=plays, rosters=[dict(team=dict(displayName='B'), roster=[dict(athlete=dict(id='7', displayName='A'), stats=stats)])])


class Data(unittest.TestCase):
    def test_counts_shots_once_and_skips_own_goals(self):
        plays = [play('1', 'goal'), play('1', 'goal'), play('2', 'shot-blocked', x=70, text='from outside the box'), play('3', 'own-goal'), play('4', 'foul'),
                 play('5', 'shot-off-target', text='Foul by A (B).')]
        players, shots = data.totals([summary(2, 1, plays)])
        self.assertEqual(players, [dict(name='A', games=1, shots=2, on_target=1, goals=1, club='B')])
        self.assertEqual([(s['goal'], s['inside']) for s in shots], [(True, True), (False, False)])

    def test_stops_when_the_official_count_differs(self):
        with self.assertRaises(ValueError):
            data.totals([summary(3, 1, [play('1', 'goal')])])

    def test_months_of_the_season(self):
        self.assertEqual(list(data.months(date(2026, 12, 22)))[::5], ['202607', '202612'])
        self.assertEqual(list(data.months(date(2027, 2, 1)))[-2:], ['202701', '202702'])


class Story(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(TOPIC)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual(shared.check(self.doc), [])
        self.assertEqual(story.check(self.doc), [])
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        for seg in self.doc['segments']:
            if seg['speaker'] == shared.ZUNDA:
                self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
        self.assertGreaterEqual(len(short_content.information(self.doc)), 3)

    def test_changed_number_is_caught(self):
        self.doc['segments'][1]['text'] = self.doc['segments'][1]['text'].replace('23', '22')
        self.assertTrue(story.check(self.doc))
        self.assertTrue(shared.check(self.doc))

    def test_numbers_agree_with_each_other(self):
        m = self.m
        self.assertEqual(len(m['points']), m['shots'])
        self.assertEqual(sum(p['goal'] for p in m['points']), m['goals'])
        self.assertEqual(m['rate'], round(100*m['goals']/m['shots'], 1))

    def test_story_needs_its_facts(self):
        for change in (dict(rank=2), dict(inside_goals=self.m['goals']-1), dict(scorer=dict(name='A', shots=30, goals=9))):
            with self.assertRaises(shared.Unavailable):
                story.build(dict(copy.deepcopy(self.m), **change))

    def test_upload_words(self):
        body = shared.metadata(self.doc)['snippet']
        self.assertEqual(body['title'], self.doc['title'])
        for word in ('VOICEVOX:ずんだもん・四国めたん', '出典: ESPN', '20本以上'):
            self.assertIn(word, body['description'])


class Target(unittest.TestCase):
    """枠内シュートの回（上田綺世。12/22 に ESPN のリーグ・アン全126試合から集計）。"""
    def setUp(self):
        self.doc = shared.analysis_narration(TARGET)
        self.m = self.doc['topic_summary']

    def test_words_and_upload(self):
        self.assertEqual(shared.check(self.doc), [])
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        for seg in self.doc['segments']:
            if seg['speaker'] == shared.ZUNDA:
                self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
        body = shared.metadata(self.doc)['snippet']['description']
        for word in ('枠内シュートは、', '6試合以上', '出典: ESPN'):
            self.assertIn(word, body)
        self.doc['segments'][1]['text'] = self.doc['segments'][1]['text'].replace('22', '23')
        self.assertTrue(story.check(self.doc))

    def test_story_needs_its_facts(self):
        for change in (dict(on_target=12), dict(rank=6), dict(rank=1), dict(average=45.0), dict(goals=0)):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_material_must_match_each_shot(self):
        players = [dict(name=n, club='Lille', games=8, shots=2, on_target=on, goals=0) for n, on in zip('ABCDE', (1, 2, 0, 0, 0))]
        shots = [dict(x=90, y=50, goal=False, inside=True, on=on, head=False) for on in (True, False)]
        args = ('A選手', 'リール', '2026-12-14', {n: n+'選手' for n in 'ABCDE'})
        m = story.target_material('リーグ・アン', players, shots, *args)
        self.assertEqual((m['rank'], m['rate'], m['among'], m['average']), (2, 50.0, 5, 30.0))
        shots[1]['on'] = True
        with self.assertRaises(shared.Unavailable):
            story.target_material('リーグ・アン', players, shots, *args)


class Fouled(unittest.TestCase):
    """受けたファウルの回（堂安律。12/23 に ESPN のブンデスリーガ全126試合から集計）。"""
    def setUp(self):
        self.doc = shared.analysis_narration(FOULED)
        self.m = self.doc['topic_summary']

    def test_words_and_upload(self):
        self.assertEqual(shared.check(self.doc), [])
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        for seg in self.doc['segments']:
            if seg['speaker'] == shared.ZUNDA:
                self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
        body = shared.metadata(self.doc)['snippet']['description']
        for word in ('受けたファウルは、', '6試合以上', '出典: ESPN'):
            self.assertIn(word, body)
        self.assertNotIn('決定率', body)
        self.doc['segments'][1]['text'] = self.doc['segments'][1]['text'].replace('23', '24')
        self.assertTrue(story.check(self.doc))

    def test_numbers_agree_with_each_other(self):
        m = self.m
        self.assertEqual((len(m['points']), m['front']+m['back']), (m['fouled'], m['fouled']))
        self.assertEqual(sum(p['x'] > 50 for p in m['points']), m['front'])
        self.assertEqual(m['each'], round(m['fouled']/m['games'], 2))

    def test_story_needs_its_facts(self):
        for change in (dict(rank=1), dict(rank=5), dict(each=1.5), dict(times=1.4), dict(mates=[23, 9]), dict(front=20, back=3)):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_the_place_is_seen_from_the_player_who_was_fouled(self):
        row = dict(play=dict(id='1', type=dict(type='foul'), fieldPositionX=30, fieldPositionY=20,
                             participants=[dict(athlete=dict(displayName='B')), dict(athlete=dict(displayName='A'))]))
        stats = [dict(name='appearances', value=1), dict(name='foulsSuffered', value=1)]
        game = dict(commentary=[row, row], rosters=[dict(team=dict(displayName='T'), roster=[dict(athlete=dict(id='7', displayName='A'), stats=stats)])])
        players, spots = data.fouled([game])
        self.assertEqual(players, [dict(name='A', games=1, fouled=1, club='T')])
        self.assertEqual(spots, [dict(who='A', x=70, y=80)])


class Unbeaten(unittest.TestCase):
    """負けていないのに順位が上がらない理由の回（鈴木彩艶。12/23 に ESPN のプレミアリーグ全160試合から集計）。"""
    def setUp(self):
        self.doc = shared.analysis_narration(UNBEATEN)
        self.m = self.doc['topic_summary']

    def test_words_and_upload(self):
        self.assertEqual(shared.check(self.doc), [])
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        for seg in self.doc['segments']:
            if seg['speaker'] == shared.ZUNDA:
                self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
        body = shared.metadata(self.doc)['snippet']['description']
        for word in ('セーブ率は、', '出典: ESPN'):
            self.assertIn(word, body)
        self.assertNotIn('決定率', body)
        self.doc['segments'][1]['text'] = self.doc['segments'][1]['text'].replace('12', '13')
        self.assertTrue(story.check(self.doc))

    def test_numbers_agree_with_each_other(self):
        m = self.m
        self.assertNotIn('L', m['marks'][-m['run']:])
        self.assertEqual(m['marks'][-m['run']-1], 'L')
        self.assertEqual([m['marks'].count(k) for k in 'WDL'], [m['me'][k] for k in ('win', 'draw', 'loss')])
        self.assertEqual((len(m['draws']), sum(d['place'] > 15 for d in m['draws'])), (m['me']['draw'], m['low']))
        self.assertEqual(m['rate'], round(100*m['saves']/(m['saves']+m['conceded'])))

    def test_story_needs_its_facts(self):
        for change in (dict(run=5), dict(low=3), dict(average=75), dict(same=self.m['same'] | dict(draw=7)), dict(next=self.m['next'] | dict(points=28))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_material_from_results(self):
        def game(day, home, a, b, away, keeper=None):
            return dict(day=day, start=day, sides=[dict(club=home, goals=a), dict(club=away, goals=b)], keeper=keeper)
        kept = dict(starter=True, saves=3, conceded=1)
        games = [game('1', 'A', 0, 1, 'B'), game('2', 'C', 1, 0, 'B'), game('3', 'B', 1, 1, 'A', kept), game('4', 'A', 2, 1, 'C', kept)]
        m = story.unbeaten_material('L', games, dict(saves=1, conceded=1), 'X', 'A', 'd')
        self.assertEqual((m['run'], m['lost'], m['marks'], m['rate'], m['average']), (2, '1', ['L', 'D', 'W'], 75, 50))
        self.assertEqual((m['me']['points'], m['draws'][0]['club']), (4, 'B'))
        games[-1]['keeper'] = None          # 負けていない間に出ていない試合があれば、主役にしない
        with self.assertRaises(shared.Unavailable):
            story.unbeaten_material('L', games, dict(saves=1, conceded=1), 'X', 'A', 'd')


class Screen(unittest.TestCase):
    def test_dots_sit_on_the_right_side_of_the_line(self):
        line = motion.GOAL_Y+16.5*motion.SCALE
        for shot in shared.analysis_narration(TOPIC)['topic_summary']['points']:
            self.assertEqual(motion.spot(shot)[1] <= line, shot['inside'], shot)
        self.assertAlmostEqual(motion.spot(dict(x=88.5, y=50))[1], motion.GOAL_Y+11*motion.SCALE)
        self.assertLess(motion.spot(dict(x=90, y=70))[0], motion.CENTER)      # 攻める側から見て左は、図でも左

    def test_every_scene_passes_the_frame_check(self):
        for topic in (TOPIC, TARGET, FOULED, UNBEATEN):
            doc = shared.analysis_narration(topic)
            clubs = render.clubs_for(doc)
            self.assertIn('ESPN', render.credit(doc))
            for i, seg in enumerate(doc['segments'][:-1]):
                for t in (0, 1.5, 7):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (topic, i, t))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
