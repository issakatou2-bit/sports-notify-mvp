"""シュートの分析の回（12/22）。確認済みの材料（鈴木唯人）と、小さな偽の試合で確かめる。"""
import copy
import os
import re
import unittest
from datetime import date

os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
import check_sample
import sample_evidence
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
TOGETHER = 'analysis-lehavre-trio-2026'
STARTER = 'analysis-machino-starts-2026'
LOWER = 'analysis-freiburg-lower-2026'
DUEL = 'analysis-tanaka-zion-duel-2026'
LATE = 'analysis-goto-winners-2026'
IRON = 'analysis-sano-iron-2026'
REACH = 'analysis-machino-uno-reach-2026'
HEIGHT = 'analysis-kosugi-height-2026'
WITHOUT = 'analysis-bayern-without-kane-2026'
YEAR = 'analysis-japan-goals-year-2026'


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


class Together(unittest.TestCase):
    """日本人選手がそろって先発した試合と、ほかの試合の比べ（ルアーブルの3人）。"""
    def setUp(self):
        self.doc = shared.analysis_narration(TOGETHER)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        body = shared.metadata(self.doc)['snippet']
        for name in self.m['names']:
            self.assertIn('#'+name, body['description'])
        self.assertIn('カップ戦は入っていません', body['description'])

    def test_numbers_agree_with_each_other(self):
        m = self.m
        for side, rows in ((m['full'], [g for g in m['games'] if all(g['starts'])]), (m['other'], [g for g in m['games'] if not all(g['starts'])])):
            self.assertEqual([side[k] for k in ('games', 'win', 'draw', 'loss')], [len(rows), *([g['mark'] for g in rows].count(k) for k in 'WDL')])
        self.assertEqual([m['full'][k]+m['other'][k] for k in ('win', 'draw', 'loss', 'scored', 'against')], [m['me'][k] for k in ('win', 'draw', 'loss', 'scored', 'against')])

    def test_story_needs_its_facts(self):
        full, other = self.m['full'], self.m['other']
        for change in (dict(full=full | dict(against=1)), dict(other=other | dict(win=1)), dict(other=other | dict(each=1.5)), dict(most=3), dict(me=self.m['me'] | dict(place=17))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_material_from_the_match_records(self):
        def side(ident, club, goals, rows):
            return dict(id=ident, displayName=club), goals, [dict(starter=s, athlete=dict(displayName=n), stats=[dict(name='goalAssists', value=a), dict(name='totalShots', value=t)]) for n, s, a, t in rows]

        def match(day, *sides):
            return dict(header=dict(competitions=[dict(date=f'2026-12-{day}T20:00Z', competitors=[dict(team=t, score=str(g)) for t, g, _ in sides])]), rosters=[dict(team=t, roster=r) for t, _, r in sides])
        away = side('2', 'B', 0, [('Z', True, 0, 9)])
        games, assists = data.together([match('12', side('1', 'A', 1, [('P', True, 1, 2), ('Q', True, 0, 1)]), away), match('05', away, side('1', 'A', 0, [('P', True, 0, 4), ('Q', False, 0, 0)]))], ['P', 'Q'], 'A')
        self.assertEqual([(g['day'], g['starts'], g['shots'], g['faced']) for g in games], [('2026-12-06', [True, False], 4, 9), ('2026-12-13', [True, True], 3, 9)])
        m = story.together_material('L', games, assists, ['ピー', 'キュー'], ['P', 'Q'], 'A', 'd')
        self.assertEqual((m['full']['win'], m['other']['draw'], m['wins'][0]['assist'], m['assists'], m['most']), (1, 1, 1, 1, 0))


class Starter(unittest.TestCase):
    """1人が先発した試合と、しなかった試合の比べ（町野修斗）。"""
    def setUp(self):
        self.doc = shared.analysis_narration(STARTER)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        body = shared.metadata(self.doc)['snippet']['description']
        for word in ('1人の影響だけを示す数字ではありません', 'クラブの発表ではありません', '途中出場を含む'):
            self.assertIn(word, body)

    def test_numbers_agree_with_each_other(self):
        m = self.m
        for side, rows in ((m['full'], [g for g in m['games'] if g['start']]), (m['other'], [g for g in m['games'] if not g['start']])):
            self.assertEqual([side[k] for k in ('games', 'win', 'draw', 'loss')], [len(rows), *([g['mark'] for g in rows].count(k) for k in 'WDL')])
            self.assertEqual((side['against'], side['places']), (sum(g['against'] for g in rows), sorted(g['place'] for g in rows)))
        self.assertEqual(m['games'][-1]['points'], m['me']['points'])

    def test_story_needs_its_facts(self):
        full, other, games = self.m['full'], self.m['other'], self.m['games']
        for change in (dict(other=other | dict(draw=1)), dict(full=full | dict(average=12)), dict(full=full | dict(lost=3.2)), dict(games=games[:-1]+[games[-1] | dict(played=True)]),
                       dict(report=dict(day='2027-01-20', paper='ビルト紙'))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_material_from_the_results(self):
        def game(day, goals, start):
            return dict(day=day, sides=[dict(club='A', goals=goals), dict(club='B', goals=1)], starts=[start], played=[int(start)], goals=[int(start)])
        m = story.starter_material('L', [game('1', 3, True), game('2', 0, False)], 'X', 'A', 'd', ['2026-11-12', 'P'])
        self.assertEqual(([g['points'] for g in m['games']], m['full']['win'], m['other']['loss'], m['leader']), ([3, 3], 1, 1, 'A'))
        with self.assertRaises(shared.Unavailable):
            story.starter_material('L', [game('1', 2, True)], 'X', 'A', 'd', ['2026-11-12', 'P'])


class Lower(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(LOWER)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertIn('対戦した時の順位ではありません', story.metadata(self.doc)['snippet']['description'])

    def test_the_parts_add_up(self):
        m = self.m
        for key in ('win', 'draw', 'loss'):
            self.assertEqual(m['high'][key]+m['low'][key], m['me'][key])
        self.assertEqual(sum(r['goals'] for r in m['scored']), m['goals'])
        self.assertTrue(all(r['place'] <= m['line'] for r in m['high']['rows']) and all(r['place'] > m['line'] for r in m['low']['rows']))

    def test_story_needs_its_facts(self):
        top = self.m['top']
        for change in (dict(rank=1), dict(low=self.m['low'] | dict(win=6)), dict(top=[top[0] | dict(dropped=0), *top[1:]]), dict(me=self.m['me'] | dict(place=3))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_material_from_the_results(self):
        def game(a, b, x, y, goals=0):
            return dict(sides=[dict(club=a, goals=x), dict(club=b, goals=y)], goals=[goals])
        m = story.lower_material('L', [game('A', 'B', 1, 2), game('C', 'A', 0, 3, 2), game('D', 'B', 1, 1)], dict(p=2, q=3), 'p', 'X', 'A', 'd')
        self.assertEqual((m['rank'], [r['rival'] for r in m['scored']], m['low']['win']), (2, ['C'], 1))
        self.assertEqual({r['club']: r['dropped'] for r in m['top']}, dict(B=2, A=0, D=0, C=0))


class Duel(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(DUEL)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertIn('場所の記録が無く、入れていません', story.metadata(self.doc)['snippet']['description'])

    def test_the_parts_add_up(self):
        m = self.m
        self.assertEqual((len(m['points']), sum(p['inside'] for p in m['points']), sum(p['on'] for p in m['points'])), (m['shots'], m['inside'], m['on_target']))
        for area in (m['outer'], m['inner']):
            self.assertEqual(area['per'], round(area['shots']/area['goals']))

    def test_the_club_is_named_and_the_time_is_told(self):
        said = '\n'.join(s['text'] for s in self.doc['segments'])
        self.assertNotIn('相手', said)
        self.assertIn('鈴木彩艶は、手ごわいのだ？', said)
        self.assertIn('12月26日の21時30分よ', said)
        m = {**self.m, 'next': {k: v for k, v in self.m['next'].items() if k != 'time'}}
        self.assertIn('12月26日よ', story.build(m)[2][1])      # 時刻が決まる前は日だけ
        for topic in (FOULED, UNBEATEN, TOGETHER, STARTER, LOWER, DUEL, LATE, IRON, REACH, HEIGHT, WITHOUT):
            doc = shared.analysis_narration(topic)
            last = [s for s in doc['segments'] if s['kind'] != 'outro'][-1]
            self.assertRegex(doc['topic_summary']['next']['time'], r'^\d\d:\d\d$')
            self.assertIn(doc['topic_summary']['next']['time'], str(last['meta']), topic)

    def test_story_needs_its_facts(self):
        for change in (dict(goals=1), dict(rank=3), dict(keeper=self.m['keeper'] | dict(saved=10)), dict(keeper=self.m['keeper'] | dict(official=50)), dict(inside=9)):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_the_keeper_only_answers_for_his_own_games(self):
        def game(ident, played):
            row = lambda who, **s: dict(starter=True, athlete=dict(id=who, displayName=who), stats=[dict(name='appearances', value=1), *(dict(name=k, value=v) for k, v in s.items())])
            keeper = row('Z', saves=1) if played else row('W', saves=1)
            return dict(header=dict(id=ident, competitions=[dict(date='2026-12-01T12:30Z', competitors=[dict(team=dict(id='1', displayName='X'), score='1'), dict(team=dict(id='2', displayName='Y'), score='0')])]),
                        commentary=[play(ident+'a', 'shot-on-target', 'T', text='from outside the box'), play(ident+'b', 'goal', 'T'), play(ident+'c', 'shot-on-target', keeper['athlete']['id'])],
                        rosters=[dict(team=dict(id='1', displayName='X'), roster=[row('T', totalShots=2, totalGoals=1)]), dict(team=dict(id='2', displayName='Y'), roster=[keeper | dict(stats=keeper['stats']+[dict(name='totalShots', value=1)])])])
        _, got = data.duel([game('1', True), game('2', False)], 'Z', ('X', 'Y'))
        self.assertEqual((len(got['faced']), [s['who'] for s in got['faced'][0]], got['official']), (1, ['T', 'T'], 1))


def match(ident, date, sides, events=(), lineups=()):
    """試合の記録の要る所だけ。sides は（クラブ, 得点）2つ、events は（種類, 時刻, 選手…）、lineups は（クラブの番, 選手, 先発, ほかの記録）。"""
    rosters = [dict(team=dict(id=str(i), displayName=c), roster=[dict(starter=start, subbedOut=more.get('off', False), athlete=dict(id=who, displayName=who),
               stats=[dict(name='appearances', value=1), *(dict(name=k, value=v) for k, v in more.items() if k != 'off')]) for k, who, start, more in lineups if k == i]) for i, (c, _) in enumerate(sides)]
    return dict(header=dict(id=ident, competitions=[dict(date=date, competitors=[dict(team=dict(id=str(i), displayName=c), score=str(g)) for i, (c, g) in enumerate(sides)])]), rosters=rosters, commentary=[],
                keyEvents=[dict(type=dict(type=kind), clock=dict(displayValue=clock), scoringPlay=kind != 'substitution', participants=[dict(athlete=dict(displayName=w)) for w in who]) for kind, clock, *who in events])


class Late(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(LATE)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertIn('引き分けだった場合の計算', story.metadata(self.doc)['snippet']['description'])

    def test_story_needs_its_facts(self):
        wins = self.m['winners']
        for change in (dict(goals=3), dict(winners=wins[:1]), dict(winners=[wins[0], wins[1] | dict(head=False)]), dict(twice=self.m['twice'][:1]), dict(less=dict(points=26, place=3, level=0)), dict(less=dict(points=26, place=4, level=1))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_the_winner_is_the_last_goal_from_level(self):
        people = [(0, 'A', True, {}), (0, 'S', False, dict(totalGoals=1)), (1, 'B', True, {})]
        games = [match('1', '2026-12-01T12:30Z', (('X', 3), ('Y', 1)), [('goal', "10'", 'A'), ('goal', "50'", 'B'), ('substitution', "80'", 'S', 'A'), ('goal---header', "86'", 'S'), ('goal', "90'+1'", 'A')], people),
                 match('2', '2026-12-08T12:30Z', (('X', 0), ('Y', 1)), [('own-goal', "88'", 'A')], people[:1]+people[2:]),
                 match('3', '2026-12-15T12:30Z', (('X', 1), ('Y', 1)), [('goal', "10'", 'A'), ('goal', "50'", 'B')], people[:1]+people[2:])]
        _, got = data.late(games, 'S', 'X')
        self.assertEqual([(w['who'], w['club'], w['clock'], w['own'], w['head']) for w in got['winners']], [('S', 'X', "86'", False, True), ('A', 'Y', "88'", True, False)])
        self.assertEqual([(o['start'], o['into'], o['out'], o['goals']) for o in got['outings']], [(False, "80'", None, 1)])
        games[0]['keyEvents'].pop()
        with self.assertRaises(ValueError):
            data.late(games, 'S', 'X')


class Iron(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(IRON)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertIn('マインツの発表', story.metadata(self.doc)['snippet']['description'])

    def test_story_needs_its_facts(self):
        top, seasons = self.m['top'], self.m['seasons']
        for change in (dict(missed=2), dict(injury=None), dict(top=[top[0], top[1] | dict(starts=81)]), dict(seasons=[seasons[0] | dict(yellow=5), *seasons[1:]]), dict(seasons=[seasons[0] | dict(starts=33), *seasons[1:]])):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_everyone_is_counted_over_the_same_rounds(self):
        def game(ident, date, s_starts):
            return match(ident, date, (('X', 1), ('Y', 0)), lineups=[(0, 'S', s_starts, dict(yellowCards=1, off=ident == '1')), (1, 'B', True, {})])
        rows = [game('1', '2026-05-01T12:30Z', True), game('2', '2026-08-30T12:30Z', True), game('3', '2026-09-06T12:30Z', False)]
        games, got = data.iron(rows[::-1], 'S', 'X')
        self.assertEqual({p['name']: p['starts'] for p in got['starts']}, dict(S=2, B=2))      # 3試合目は B も数えない
        self.assertEqual([(g['season'], g['start'], g['off'], g['yellow']) for g in got['mine']], [(2025, True, True, 1), (2026, True, False, 1), (2026, False, False, 1)])
        self.assertEqual(len(games), 2)      # 順位表は今季だけ


class Reach(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(REACH)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertEqual(sum(c['count'] for c in self.m['clubs']), self.m['held'])
        said = ' '.join(s['text'] for s in self.doc['segments'])
        self.assertIn('1月10日のバイエルン戦で受けると、13日のアウクスブルク戦に', said)

    def test_story_needs_its_facts(self):
        cards, clubs = self.m['cards'], self.m['clubs']
        for change in (dict(cards=[cards[0][:3], cards[1]]), dict(cards=[[cards[0][0] | dict(clock="60'"), *cards[0][1:]], cards[1]]), dict(clubs=[clubs[0], clubs[1] | dict(count=4)]),
                       dict(me=self.m['me'] | dict(place=17)), dict(after=dict(day='2027-01-09', rival='アウクスブルク'))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_a_second_yellow_does_not_count(self):
        def game(ident, date, **s):
            one = match(ident, date, (('X', 1), ('Y', 0)), [('goal', "5'", 'S'), ('substitution', "70'", 'S', 'B'), ('yellow-card', "90'+2'", 'S')], [(0, 'S', False, s), (0, 'B', True, {})])
            return one
        _, got = data.reach([game('2', '2026-09-06T12:30Z', yellowCards=2, redCards=1), game('1', '2026-08-30T12:30Z', yellowCards=1)], ['S'], 'X')
        self.assertEqual(got['people'], [dict(name='S', yellow=1, club='X')])
        self.assertEqual(got['cards'], dict(S=[dict(day='2026-08-30', rival='Y', start=False, into="70'", out=None, clock="90'+2'")]))


class Height(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(HEIGHT)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertEqual(self.m['on']['minutes']+self.m['off']['minutes'], 90*len(self.m['games']))
        self.assertIn('公式記録に合わせて得点に数えました', story.metadata(self.doc)['snippet']['description'])

    def test_story_needs_its_facts(self):
        games = self.m['games']
        for change in (dict(on=self.m['on'] | dict(each=4.1)), dict(games=[*games[:-1], games[-1] | dict(start=True)]), dict(games=[games[0] | dict(heads=[]), *games[1:]]),
                       dict(report=self.m['report'] | dict(day='2026-12-01'))):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)

    def test_only_shots_by_the_head_count(self):
        def game(*texts):
            one = match('1', '2026-09-06T15:30Z', (('X', 0), ('Borussia Y', 1)), [('substitution', "60'", 'B', 'S')], [(0, 'S', True, {}), (0, 'B', False, {}), (1, 'Z', True, {})])
            return one | dict(commentary=[dict(time=dict(displayValue=at), text=text) for at, text in texts])
        texts = [("5'", "Attempt missed. Z (Borussia Y'x) header from the centre of the box is high. Assisted by Q with a cross following a corner."),
                 ("46'", "Attempt saved. Z (Borussia Y'x) header from the left side of the box is saved."),
                 ("50'", "Attempt missed. Z (Borussia Y'x) right footed shot is high. Assisted by Q with a headed pass."),
                 ("70'", "Goal! X 0, Borussia Y'x 1. Z (Borussia Y'x) header from very close range.")]
        _, got = data.height([game(*texts)], 'S', 'X', [('2026-09-07', '46')])
        self.assertEqual(got['league'], dict(heads=3, sides=2))
        self.assertEqual(got['mine'][0]['minutes'], 60)
        self.assertEqual(got['mine'][0]['heads'], [dict(clock='5', on=True, goal=False, corner=True), dict(clock='46', on=True, goal=True, corner=False), dict(clock='70', on=False, goal=True, corner=False)])
        with self.assertRaises(ValueError):
            data.height([game(*texts)], 'S', 'X', [('2026-09-07', '80')])


class Without(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(WITHOUT)
        self.m = self.doc['topic_summary']

    def test_words_and_length(self):
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        self.assertEqual(self.m['full']['scored']+self.m['other']['scored'], self.m['me']['scored'])
        self.assertIn('#ケイン #バイエルン', story.metadata(self.doc)['snippet']['description'])

    def test_story_needs_its_facts(self):
        m, games = self.m, self.m['games']
        for change in (dict(games=[games[0] | dict(played=False), *games[1:]]), dict(full=m['full'] | dict(loss=1)), dict(other=m['other'] | dict(scored=6)), dict(goals=7), dict(assists_rank=2),
                       dict(injury=None), dict(mates=['町野修斗'])):
            with self.assertRaises(shared.Unavailable):
                story.build(m | change)

    def test_games_split_by_appearance(self):
        def game(ident, day, scored, there):
            return match(ident, f'2026-{day}T13:30Z', (('X', scored), ('Y', 0)), [], [(0, 'K' if there else 'B', True, dict(totalGoals=scored, totalShots=scored+4, shotsOnTarget=scored)), (0, 'A', True, dict(goalAssists=scored))])
        rows = [game('2', '09-08', 1, False), game('1', '09-01', 3, True)]
        games, got = data.without(rows, 'K', 'X')
        self.assertEqual([(g['played'], g['shots']) for g in got['mine']], [(True, 7), (False, 5)])
        m = story.without_material('L', games, got, 'K', 'K', 'X', 'd')
        self.assertEqual((m['full']['scored'], m['other']['scored'], m['goals'], m['assists'], m['assists_rank']), (3, 1, 3, 0, 2))


class Year(unittest.TestCase):
    def setUp(self):
        self.doc = shared.analysis_narration(YEAR)
        self.m = self.doc['topic_summary']

    def test_words_length_and_the_same_numbers_as_the_long(self):
        import soccer_player_long as long
        self.assertEqual((shared.check(self.doc), story.check(self.doc)), ([], []))
        self.assertLessEqual(shared.estimate(self.doc), shared.LIMIT)
        made = story.year_material(long.load(long.DATA)['players']['japan-goals-2026'])
        self.assertEqual({k: self.m[k] for k in made}, made)

    def test_the_race_runs_through_every_goal_once(self):
        scenes = [s['meta']['scene'] for s in self.doc['segments'] if s['speaker'] == shared.METAN and s['meta'].get('scene', {}).get('kind') == 'yearrace']
        self.assertEqual([s['start'] for s in scenes], [0, *[s['stop'] for s in scenes[:-1]]])
        self.assertEqual(scenes[-1]['stop'], sum(len(r['days']) for r in self.m['rows']))
        marks, orders = motion.week.race_orders(self.m['rows'])
        self.assertEqual([d for d, _ in marks], sorted(d for d, _ in marks))
        self.assertEqual(orders[-1][0], 0)

    def test_story_needs_its_facts(self):
        rows, worth = self.m['rows'], self.m['worth']
        for change in (dict(rows=[rows[0], rows[1], rows[2] | dict(days=rows[1]['days']), *rows[3:]]), dict(worth=worth[1:]), dict(hat=self.m['hat'] | dict(count=2)), dict(year=2025)):
            with self.assertRaises(shared.Unavailable):
                story.build(self.m | change)


class Screen(unittest.TestCase):
    def test_dots_sit_on_the_right_side_of_the_line(self):
        line = motion.GOAL_Y+16.5*motion.SCALE
        for shot in shared.analysis_narration(TOPIC)['topic_summary']['points']:
            self.assertEqual(motion.spot(shot)[1] <= line, shot['inside'], shot)
        self.assertAlmostEqual(motion.spot(dict(x=88.5, y=50))[1], motion.GOAL_Y+11*motion.SCALE)
        self.assertLess(motion.spot(dict(x=90, y=70))[0], motion.CENTER)      # 攻める側から見て左は、図でも左

    def test_numbers_never_show_a_value_on_the_way(self):
        """数字は最初のコマから止まった値。25.0%→30.4% のような途中の値を写さない。"""
        import pathlib, re
        from PIL import Image, ImageDraw
        import style_v2 as s2

        def shape(u, color, anchor):
            im = Image.new('RGBA', (700, 400))
            s2.settle(ImageDraw.Draw(im), (350, 300), '30.4', s2.num(200), u, color, anchor)
            return im.getchannel('A').point(lambda a: 255 if a > 127 else 0).getbbox()
        for color in (s2.ACCENT, s2.WHITE):
            for anchor in ('ls', 'rs', 'ms', 'lm'):
                self.assertEqual({shape(u, color, anchor) for u in (0, .01, .3, .7, 1)}, {shape(1, color, anchor)})
        here = pathlib.Path(__file__).parent
        for name in ('soccer_shots_motion', 'soccer_goal_motion', 'soccer_preview_motion', 'soccer_results_motion', 'longform_v2_week'):
            text = (here/f'{name}.py').read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'str\(round\([^\n]*(ease_out|\*e\))', text), name)

    def test_the_memo_stays_between_the_two(self):
        """投稿者メモは始めの2つの問答だけ。二人の絵に重ならず、長い時は止める。"""
        import characters
        for topic in (IRON, LATE, LOWER, TOGETHER):
            doc = shared.analysis_narration(topic)
            clubs = render.clubs_for(doc)
            for i, shown in ((0, True), (3, True), (4, False)) if topic == IRON else ((0, True),):
                im = render.frame(2, doc['segments'][i], doc, clubs, i, len(doc['segments']))
                rows = [e for e in im.info['v3_layout'] if e['role'] == 'memo']
                self.assertEqual([e['text'] for e in rows], ['投稿者メモ', *doc['topic_summary']['memo']] if shown else [])
                self.assertEqual(render.validate_frame(im, clubs, doc), [], (topic, i))
                for who in im.info['duo_layer'] if shown else []:
                    art = characters.bust(who['who'], who['face'], who['height'], who['dim']).getchannel('A')
                    x, y = who['at']
                    for e in rows:
                        l, t, r, b = e['box']
                        self.assertLess(art.crop((l-x-12, t-y, r-x+12, b-y)).getextrema()[1], 60, (topic, i, e['text']))
        doc['topic_summary']['memo'] = ['このメモは長すぎて二人の間に入りません']
        with self.assertRaises(ValueError):
            render.frame(2, doc['segments'][0], doc, clubs, 0, len(doc['segments']))

    def test_the_credit_is_one_row_under_the_two(self):
        """クレジットは画面のいちばん下に横1列。二人は右下にまとまり、顔にはかからない（本人 12/30）。"""
        doc = shared.analysis_narration(IRON)
        clubs, n = render.clubs_for(doc), len(doc['segments'])
        for i in (0, n-1):
            im = render.frame(2, doc['segments'][i], doc, clubs, i, n)
            rows = [e for e in im.info['v3_layout'] if e['role'] == 'source']
            self.assertEqual(len(rows), 1, i)
            for name in ('VOICEVOX:ずんだもん・四国めたん', 'ESPN', '立ち絵: 坂本アヒル'):
                self.assertIn(name, rows[0]['text'])
            metan = next(p for p in im.info['duo_portraits'] if p['who'] == 'metan')
            zunda = next(p for p in im.info['duo_portraits'] if p['who'] == 'zundamon')
            # 投稿前の関門と同じ照合（12/24 見本では通ったのに、順位争いの投稿がここで止まった）。
            frame = dict(layout=im.info['v3_layout'], portraits=sample_evidence.portraits(im.info))
            self.assertEqual(check_sample.geometry_issues(frame, im.size), [], i)
            self.assertGreater(rows[0]['box'][1], im.height-60)
            self.assertLess(rows[0]['box'][3], im.height)
            self.assertGreater(rows[0]['box'][1], max(zunda['face'][3], metan['face'][3]))
            self.assertGreater(zunda['ink'][0], 440)
            self.assertLess(zunda['face'][2], metan['face'][0])

    def test_every_scene_passes_the_frame_check(self):
        for topic in (TOPIC, TARGET, FOULED, UNBEATEN, TOGETHER, STARTER, LOWER, DUEL, LATE, IRON, REACH, HEIGHT, WITHOUT, YEAR):
            doc = shared.analysis_narration(topic)
            clubs = render.clubs_for(doc)
            self.assertIn('ESPN', render.credit(doc))
            for i, seg in enumerate(doc['segments'][:-1]):
                for t in (0, 1.5, 7):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (topic, i, t))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
