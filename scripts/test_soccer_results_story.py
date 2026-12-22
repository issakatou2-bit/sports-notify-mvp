"""昨夜の日本人選手まとめ（12/23）。12/20（後藤啓介・鈴木唯人の得点）と12/10（久保建英の1得点1アシスト。73分は後でオウンゴールに訂正）の実際の材料で確かめる。"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import short_content
import soccer_national_topics as shared
import soccer_national_topics_render as render
import soccer_results_motion as motion
import soccer_results_short as short
import soccer_results_story as story

FOLDER = ROOT/'scripts/fixtures/soccer-results'
FIXTURE = FOLDER/'night_20261220.json'
NIGHTS = {day: json.loads((FOLDER/f'night_{day}.json').read_text(encoding='utf8')) for day in ('20261220', '20261210')}
DATA = NIGHTS['20261220']
WORKFLOW = (ROOT/'.github/workflows/soccer_results.yml').read_text(encoding='utf8')


def doc_of(day='20261220'):
    return story.narration(story.material(NIGHTS[day]))


class Story(unittest.TestCase):
    def test_title_names_the_scorers_and_counts_everyone(self):
        self.assertEqual(doc_of()['title'], '後藤啓介と鈴木唯人がゴール｜12月20日の日本人選手8人の結果 #Shorts')
        self.assertEqual(doc_of('20261210')['title'], '久保建英が1得点1アシスト｜12月10日の日本人選手8人の結果 #Shorts')

    def test_goal_meaning_follows_the_score(self):
        goals = [dict(side=s) for s in ('away', 'away', 'home', 'home', 'home')]
        self.assertEqual([story.meaning(goals, i, dict(home=3, away=2)) for i in range(5)],
                         ['先制点', '追加点', 'ゴール', '同点弾', '決勝点'])
        self.assertEqual(story.meaning([dict(side='home')], 0, dict(home=1, away=0)), '決勝点')
        self.assertEqual(story.meaning([dict(side='home')]*2, 0, dict(home=2, away=0)), '先制点')

    def test_goals_that_do_not_match_the_score_are_not_drawn(self):
        data = copy.deepcopy(DATA)
        ident = story.material(data)['players'][0]['game']
        next(g for g in data['games'] if str(g['id']) == ident)['score']['home'] += 1
        self.assertIsNone(story.material(data))

    def test_quiet_night_keeps_the_old_video(self):
        data = copy.deepcopy(DATA)
        for player in data['players']:
            player.update(goals=0, assists=0)
        self.assertIsNone(story.material(data))
        self.assertIsNone(story.material(dict(DATA, can_make=False)))

    def test_talk_rules(self):
        for day in NIGHTS:
            doc = doc_of(day)
            self.assertEqual(story.check(doc), [])
            self.assertLessEqual(shared.estimate(doc), shared.LIMIT)
            for seg in doc['segments']:
                if seg['speaker'] == shared.ZUNDA:
                    self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
            self.assertGreaterEqual(len(short_content.information(doc)), 3)

    def test_same_win_is_not_told_twice(self):
        said = next(s['text'] for s in doc_of()['segments'] if s['text'].startswith('ほかの選手では'))
        self.assertNotIn('フライブルク', said)

    def test_winning_teammates_are_not_said_to_have_lost(self):
        m = story.material(DATA)
        for game in m['games'].values():
            if game['teams'] != m['games'][m['players'][0]['game']]['teams']:
                game['score'] = dict(home=1, away=1)
        said = next(s['text'] for s in story.narration(m)['segments'] if s['text'].startswith('ほかの試合'))
        self.assertEqual(said, 'ほかの試合に出た選手は、勝てなかったわ。')

    def test_changed_number_is_caught(self):
        doc = doc_of()
        doc['segments'][1]['text'] = doc['segments'][1]['text'].replace('8人', '9人')
        self.assertTrue(story.check(doc))

    def test_upload_words(self):
        import upload_youtube
        doc = doc_of()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'narration.json'
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
            body = upload_youtube.build_metadata(str(FIXTURE), '', 'soccer_results', sport='soccer', narration_path=str(path))['snippet']
        self.assertEqual(body['title'], doc['title'])
        self.assertIn('VOICEVOX:ずんだもん・四国めたん', body['description'])
        for player in story.material(DATA)['players']:
            self.assertIn(player['name'], body['description'])


class Screen(unittest.TestCase):
    def test_every_scene_passes_the_frame_check(self):
        for day in NIGHTS:
            doc = doc_of(day)
            clubs = render.clubs_for(doc)
            for i, seg in enumerate(doc['segments']):
                for t in (0, .3, 4):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (day, i, t))

    def test_first_frame_already_tells_who_scored(self):
        doc = doc_of()
        im = render.frame(0, doc['segments'][0], doc, render.clubs_for(doc), 0, len(doc['segments']))
        shown = [row['text'] for row in im.info['v3_layout']]
        self.assertIn('後藤啓介', shown)
        self.assertIn('鈴木唯人', shown)

    def test_late_goal_minute_stays_inside(self):
        # 12/20 の「90+4」が GitHub 側の字の幅で1画素はみ出し、今までの形に戻っていた。
        scene = next(s['meta']['scene'] for s in doc_of()['segments'] if s['meta'].get('head') == 'flow')
        scene = dict(scene, goals=[dict(g, minute='90+9') for g in scene['goals']])
        _, tell = motion.base.stages(scene)
        boxes = [row['box'] for row in tell.texts if row['text'] == '90+9']
        self.assertTrue(boxes)
        self.assertLessEqual(max(b[2] for b in boxes), motion.R-2)

    def test_goalkeeper_scene(self):
        m = story.material(DATA)
        keeper = dict(next(p for p in m['players'] if not story.did(p)), position='GK', saves=6, conceded=0)
        _, made = story.spotlight(m, [keeper])
        self.assertEqual(made[-1]['scene']['kind'], 'saves')
        motion.base.stages(made[-1]['scene'])

    def test_goal_sounds_follow_the_clock(self):
        doc = doc_of()
        self.assertTrue(motion.track_cues(doc['segments'], [5.0]*len(doc['segments'])))
        scene = next(s['meta']['scene'] for s in doc['segments'] if s['meta'].get('head') == 'flow')
        self.assertEqual(len(motion.ticks(scene)), sum(scene['score'].values()))


class Making(unittest.TestCase):
    def args(self, folder, data=FIXTURE):
        folder = Path(folder)
        return SimpleNamespace(data=data, out=folder/'soccer_results', sanity=folder/'sanity.json', hold=folder/'hold.json')

    def test_success(self):
        with tempfile.TemporaryDirectory() as folder:
            args, ran = self.args(folder), []

            def run(command, env):
                self.assertEqual(env['COLLESPO_SHORT_LOOK'], 'v4')
                ran.append(command[1:])
                if command[1].endswith('render.py'):
                    (args.out/short.VIDEO).write_bytes(b'x')
            self.assertTrue(short.make(args, run))
            self.assertEqual(ran[0][-1], 'soccer_results')
            self.assertEqual(json.loads((args.out/'narration.json').read_text(encoding='utf8'))['program'], story.PROGRAM)

    def test_failure_leaves_nothing_for_the_old_video(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.args(folder)

            def run(command, env):
                args.sanity.write_text('{}', encoding='utf8')
                raise subprocess.CalledProcessError(1, command)
            self.assertFalse(short.make(args, run))
            self.assertFalse(args.out.exists() or args.sanity.exists())

    def test_quiet_night_makes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'data.json'
            path.write_text(json.dumps(dict(DATA, can_make=False), ensure_ascii=False), encoding='utf8')
            self.assertFalse(short.make(self.args(folder, path), lambda *a: self.fail('作り始めました')))

    def test_workflow_uses_one_way_or_the_other(self):
        self.assertIn('id: story', WORKFLOW)
        for name in ('Create narration', 'Synthesize narration', 'Fit the story to measured audio',
                     'Fill short narration from unused facts', 'Render and measure 60 seconds', 'Sanity gate (soccer_results)'):
            block = WORKFLOW.split(f'- name: {name}\n')[1].split('run:')[0]
            self.assertIn("steps.story.outputs.made != 'true'", block, name)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
