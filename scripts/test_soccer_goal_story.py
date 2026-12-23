"""ゴール速報の掛け合い（12/22）。保存した試合の材料だけで、数字と言い方を確かめる。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
os.environ.pop('COLLESPO_UI_VOICE_STOCK', None)
os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
import short_content
import soccer_club_topics as club
import soccer_goal_short as goal
import soccer_goal_story as story
import soccer_national_topics as shared
import soccer_now as now
import soccer_goal_motion as motion
import soccer_national_topics_render as render

FIXTURES = ROOT/'scripts/fixtures/soccer-results'


def offline(url):
    raise OSError('試験では接続しない')


def late_winner():
    """途中出場から7分後の決勝点。交代した相手も日本人の得点者。"""
    team = lambda ident, jp, abbr: dict(id=ident, name_en=jp, name_jp=jp, abbr=abbr)
    player = lambda ident, name, status: dict(athlete_id=ident, name=name, side='home', status=status, goals=1, assists=0)
    goal_row = lambda side, minute, who, name, how: dict(side=side, minute=minute, scorer=who, name=name, assist=None,
                                                        assist_name=None, shot=how)
    season = [dict(id=str(i), date_jst=f'2026-10-{i:02d}', opponent='Schalke 04', appearances=1, starts=0, minutes=10,
                   totalGoals=int(i == 11), goalAssists=0) for i in range(8, 13)]
    season.append(dict(id='900', date_jst='2026-12-21', opponent='VfB Stuttgart', appearances=1, starts=0, minutes=3,
                       totalGoals=1, goalAssists=0))
    return dict(id='900', date_jst='2026-12-21', league='BL1', league_jp='ブンデスリーガ',
                home=team('1', 'フライブルク', 'SCF'), away=team('2', 'シュツットガルト', 'VFB'), score=dict(home=2, away=1),
                players=[player('10', '後藤啓介', 'substitute'), player('11', '鈴木唯人', 'starter')],
                goals=[goal_row('home', '16', '11', '鈴木唯人', '右足'), goal_row('away', '48', '99', None, None),
                       goal_row('home', '90+4', '10', '後藤啓介', 'ヘディング')],
                stats=dict(home={}, away={}), notes={'10': dict(entry='87'), '11': {}}, swaps={'10': '11'},
                reds=[dict(side='away', minute='89')],
                season={'10': dict(games=season, total=dict(appearances=6, starts=0, minutes=53, totalGoals=2, goalAssists=0))})


class GoalStoryTest(unittest.TestCase):
    def test_opening_says_what_made_this_goal_special(self):
        doc = story.narration(late_winner())
        scene = doc['segments'][0]['meta']['scene']
        self.assertEqual((scene['lead'], scene['big'], scene['unit']), ('途中出場から', '7', ('分で', '決勝点')))
        self.assertEqual(doc['title'], '後藤啓介 途中出場から7分で決勝点｜フライブルク 2-1 シュツットガルト #Shorts')
        said = ''.join(s['text'] for s in doc['segments'])
        self.assertIn('鈴木唯人と代わって', said)
        self.assertLessEqual(shared.estimate(doc), shared.LIMIT)
        self.assertEqual(story.check(doc), [])
        self.assertGreaterEqual(len(short_content.information(doc)), 3)

    def test_numbers_are_told_by_metan_only(self):
        for game in (late_winner(),):
            for segment in story.narration(game)['segments']:
                if segment['speaker'] != shared.METAN:
                    self.assertNotRegex(segment['text'], r'[0-9０-９]')

    def test_changed_number_is_rejected(self):
        doc = json.loads(json.dumps(story.narration(late_winner()), ensure_ascii=False))
        doc['segments'][1]['text'] = doc['segments'][1]['text'].replace('87', '80')
        self.assertTrue(story.check(doc))

    def test_first_goal_and_streak_come_from_season_record(self):
        game = late_winner()
        game['players'], game['swaps'] = game['players'][:1], {}
        game['goals'] = [dict(g, minute='60') if g['scorer'] == '10' else g for g in game['goals']]
        game['players'][0]['status'], game['notes']['10'] = 'starter', {}
        self.assertIn('60分に決勝点', story.narration(game)['title'])
        game['season']['10']['games'][-2]['totalGoals'] = 1
        self.assertIn('3試合連続ゴール', story.narration(game)['title'])

    def test_season_is_dropped_when_totals_disagree(self):
        summary = dict(header=dict(id='900', league=dict(slug='ger.1'), season=dict(year=2026)))
        stats = lambda goals: dict(splits=dict(categories=[dict(stats=[
            dict(name=k, value=v) for k, v in dict(appearances=1, starts=1, minutes=90, totalGoals=goals, goalAssists=0).items()])]))

        def fetch(total):
            def get(url):
                if 'eventlog' in url:
                    return dict(events=dict(pageCount=1, items=[dict(played=True, event={'$ref': 'http://x/events/900?'},
                                statistics={'$ref': story.CORE.replace('https', 'http')+'/one'})]))
                if url.endswith('gamelog'):
                    return dict(events={'900': dict(gameDate='2026-12-20T16:30:00Z', opponent=dict(displayName='VfB Stuttgart'))})
                return stats(1) if url.endswith('/one') else stats(total)
            return get
        player = dict(athlete_id='10', goals=1, assists=0)
        self.assertEqual(story.season_record(summary, player, fetch(1))['total']['totalGoals'], 1)
        self.assertIsNone(story.season_record(summary, player, fetch(2)))

    def test_saved_match_uses_story_and_falls_back(self):
        boards = json.loads((FIXTURES/'scoreboards.json').read_text(encoding='utf8'))
        summaries = json.loads((FIXTURES/'summaries.json').read_text(encoding='utf8'))
        item = goal.build(boards, summaries, now.results.utc('2026-09-20T17:15:00Z'), {})[0][0]
        with patch.object(goal.results if hasattr(goal, 'results') else story.results, 'fetch_json', offline):
            made = story.material(item, summaries[item['games'][0]['id']], offline)
        self.assertEqual(made['season'], {})
        doc = story.narration(made)
        self.assertIn('上田綺世', doc['title'])
        side = story.main_player(made)['side']
        self.assertEqual(next(iter(doc['clubs'])), made[side]['name_jp'])      # 背景の主役の服は、日本人選手のクラブの色
        meta = now.goal_short_metadata(item, doc)
        self.assertEqual(meta['title'], doc['title'])
        self.assertIn('VOICEVOX:ずんだもん・四国めたん', meta['description'])
        with tempfile.TemporaryDirectory() as tmp, patch.object(goal.subprocess, 'run') as run:
            goal.save(item, Path(tmp)/'a', made)
            self.assertEqual([Path(c.args[0][1]).name for c in run.call_args_list],
                             ['synthesize_narration.py', 'soccer_national_topics_render.py'])
            self.assertEqual(run.call_args_list[0].kwargs['env']['COLLESPO_SOLO_HOST'], 'metan')
            run.reset_mock()
            run.side_effect = [subprocess.CalledProcessError(1, 'x'), None, None, None, None]
            goal.save(item, Path(tmp)/'b', made)
            self.assertEqual(Path(run.call_args_list[1].args[0][1]).name, 'soccer_results_render.py')
            self.assertTrue((Path(tmp)/'b-story-failed/narration.json').is_file())
            self.assertFalse((Path(tmp)/'b/narration.json').exists())

    def test_every_scene_passes_the_frame_check(self):
        """描けない画面があると、本番では今までの形に戻ってしまう。全種類の画面を、名前と数字が長い場合で描く。"""
        two = late_winner()
        two['players'], two['swaps'], two['notes'] = [dict(two['players'][0], status='starter', goals=2)], {}, {'10': {}}
        two['goals'] = [dict(g, scorer='10' if g['side'] == 'home' else '99') for g in two['goals']]
        old = dict(two['season']['10']['games'][0], starts=1, minutes=90, totalGoals=0)
        rows = [dict(old, date_jst=f'2026-{9+i//28:02d}-{i % 28+1:02d}', totalGoals=int(i == 3)) for i in range(33)]
        rows.append(dict(old, date_jst='2026-12-21', totalGoals=2))
        two['season'] = {'10': dict(games=rows, total=dict(appearances=34, starts=34, minutes=34*90, totalGoals=3, goalAssists=0))}
        two['away'] = dict(two['away'], name_jp='マンチェスター・シティ')
        helped = late_winner()
        helped['players'], helped['swaps'], helped['season'] = [dict(helped['players'][0], goals=0, assists=1, status='starter')], {}, {}
        helped['goals'] = [dict(g, scorer='9%d' % i, assist='10' if i == 2 else None, shot='左足') for i, g in enumerate(helped['goals'])]
        helped['stats'] = dict(home=dict(totalShots='31', shotsOnTarget='14'), away=dict(totalShots='4', shotsOnTarget='0'))
        seen = set()
        for game in (late_winner(), two, helped):
            doc = json.loads(json.dumps(story.narration(game), ensure_ascii=False))
            clubs = render.clubs_for(doc)
            for i, seg in enumerate(doc['segments']):
                seen.add((seg['meta'].get('scene') or {}).get('kind'))
                for t in (0, .3, 4):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (doc['title'], i, t))
            self.assertTrue(motion.track_cues(doc['segments'], [5.0]*len(doc['segments'])))
        self.assertLessEqual({'moment', 'goal_flow', 'pair', 'season', 'team_shots', 'final'}, seen)

    def test_shirt_number_of_the_day(self):
        row = lambda ident, number, place: dict(athlete=dict(id=ident), jersey=number, position=dict(abbreviation=place))
        summary = dict(rosters=[dict(roster=[row('10', '42', 'SUB'), row('11', '1', 'G')])])
        self.assertEqual([story.shirt(summary, i) for i in ('10', '11', '12')], ['42', '', ''])

    def test_away_player_leads(self):
        game = late_winner()
        game.update(home=game['away'], away=game['home'], score=dict(home=1, away=2))
        for row in [*game['players'], *game['goals'], *game['reds']]:
            row['side'] = club.other_side(row['side'])
        self.assertEqual(list(story.narration(game)['clubs']), ['フライブルク', 'シュツットガルト'])

    def test_material_failure_keeps_the_flash(self):
        with patch.object(story, 'material', side_effect=ValueError('x')):
            self.assertIsNone(goal.story_material({'games': [{'id': '1'}]}, {'1': {}}))

    def test_cup_opponent_gets_registered_name(self):
        self.assertEqual(club.display_name(dict(name_en='Slavia Prague', name_jp='Slavia Prague')), 'スラビア・プラハ')
        self.assertEqual(club.display_name(dict(name_en='PSV Eindhoven', name_jp='PSV')), 'PSV')


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
