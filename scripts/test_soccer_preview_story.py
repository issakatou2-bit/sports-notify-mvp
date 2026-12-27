"""掛け合いの予告（12/22）。12/20 の実際の材料（アーセナル対マンチェスターU、サンダーランド対クリスタルパレス）で確かめる。"""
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
from unittest import mock

os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import opening_alignment
import short_content
import soccer_national_topics as shared
import soccer_national_topics_render as render
import soccer_preview_history as saved
import soccer_preview_motion as motion
import soccer_preview_short as short
import soccer_preview_story as story

FIXTURE = ROOT/'scripts/fixtures/soccer-preview/story_20261220.json'
DATA = json.loads(FIXTURE.read_text(encoding='utf8'))
WORKFLOW = (ROOT/'.github/workflows/soccer_daily.yml').read_text(encoding='utf8')


def game(ident, data=DATA):
    return copy.deepcopy(next(g for g in data['games'] if str(g['game_id']) == ident))


def made(ident):
    return story.material(game(ident), DATA['generated_at'])


class Story(unittest.TestCase):
    def check_opening(self, doc, *names):
        first = doc['segments'][0]
        self.assertEqual(first['speaker'], shared.ZUNDA)
        self.assertNotRegex(first['text'], r'\d')
        rows = motion.stages(first['meta']['scene'])[0].texts
        for name in names:
            self.assertIn(name, first['text'])
            self.assertIn(name, [row['text'] for row in rows])
        report = opening_alignment.inspect(doc['title'], doc, layout=[dict(scene=0, layout=rows)])
        self.assertEqual(report['missing'], [])
        self.assertEqual(report['warnings'], [])

    def test_saved_openings_with_one_or_no_player(self):
        for ident, line, names in (
            ('560697', '鎌田大地のチームの試合がくるのだ！', ['鎌田大地']),
            ('560699', 'マンチェスターU、いったいどうしたのだ…', []),
        ):
            doc = story.narration(made(ident))
            self.assertEqual(doc['segments'][0]['text'], line)
            self.check_opening(doc, *names)

    def test_both_names_in_player_and_close_openings(self):
        m = made('560697')
        m['home']['japanese'] = '鈴木彩艶'
        self.check_opening(story.narration(m), '鎌田大地', '鈴木彩艶')
        m.update(player=None, gap=1)
        for side, rank, points in (('home', 8, 24), ('away', 10, 23)):
            m[side].update(rank=rank, points=points, previous=rank)
        self.assertEqual(story.lead(m)[1], 'close')
        self.check_opening(story.narration(m), '鈴木彩艶', '鎌田大地')

    def test_a_losing_record_is_not_read_with_a_smile(self):
        import cast_looks
        for text, mood in (('直近5試合は、マンチェスターUが1勝4敗。', 'sad'), ('勝点は11しかないの。', 'sad'),
                           ('アーセナルは4勝1敗よ。', 'plain'), ('アーセナルは1勝4分けよ。', 'plain')):
            self.assertEqual(cast_looks.feeling('metan', text), mood, text)
        looks = cast_looks.plan([('metan', '直近5試合は、マンチェスターUが1勝4敗。')])[0]
        self.assertFalse(set(looks.values()) & {'z_nod', 'z_cheer', 'm_calm', 'm_happy', 'm_fun'}, looks)

    def test_no_big_smile_right_after_bad_news(self):
        import cast_looks
        for who, text in (('zundamon', '来週は誰が決めてくれるのか、楽しみなのだ！'), ('zundamon', 'これは相手が勝ちそうなのだ…'),
                          ('metan', '次は12月27日にチェルシーと対戦するわ。'), ('metan', '16分に先制点を決めたわ！')):
            for turn in range(3):       # 顔は順に回るので、何度目でも同じか見る
                rows = [('metan', 'けがで離脱中ね。'), (who, text)] * (turn+1)
                self.assertFalse(set(cast_looks.plan(rows)[-1].values()) & cast_looks.BRIGHT, text)

    def test_picks_the_most_surprising_match(self):
        m = story.choose(DATA)
        self.assertEqual(m['id'], '560699')
        self.assertEqual(story.narration(m)['title'], '昨季3位のマンチェスターUが今19位 首位のアーセナルと対戦 #Shorts')

    def test_rank_history_matches_the_table(self):
        m = made('560699')
        for side in story.SIDES:
            self.assertEqual(m[side]['history'][-1], m[side]['rank'])
        broken = game('560699')
        broken['preview_angle_context']['finished']['payload']['matches'][0]['score']['fullTime'] = dict(home=9, away=0)
        rows = {s: {k: m[s].get(k) for k in ('rank', 'points')} | dict(played=len(m[s]['history'])) for s in story.SIDES}
        self.assertIsNone(story.history(broken, rows))

    def test_japanese_player_leads_his_match(self):
        m = made('560697')
        self.assertEqual((m['player']['name'], m[m['player']['side']]['name']), ('鎌田大地', 'クリスタルパレス'))
        self.assertTrue(story.narration(m)['title'].startswith('鎌田大地は今季1得点3アシスト'))

    def test_a_close_match_leads_when_nothing_else_does(self):
        """12/23 の試し通しで、12/26 の予告が「主役にできる試合が無い」→ 旧型23秒 → 見送りになると分かった。"""
        m = made('560697')
        m.update(player=None, gap=1, teams=20)
        for side, rank, points in (('home', 8, 24), ('away', 10, 23)):
            m[side].update(rank=rank, points=points, previous=rank)
        self.assertEqual(story.lead(m), (60, 'close', 'home'))
        doc = story.narration(m)
        self.assertEqual(shared.check(doc), [])
        self.assertIn('8位 サンダーランド', doc['title'])
        self.assertIn('勝点差は1', doc['title'])
        self.assertIsNone(story.lead(m | dict(gap=4)))

    def test_japanese_players_are_named(self):
        """12/26 の試し通しは田中碧のリーズ対鈴木彩艶のアストンヴィラなのに、2人の名前がどこにも無かった。"""
        m = made('560697')
        self.assertEqual((m['home']['japanese'], m['away']['japanese']), (None, '鎌田大地'))
        m.update(player=None)
        m['home'].update(name='アストンヴィラ', japanese='鈴木彩艶', rank=7, points=25, previous=4)
        m['away'].update(name='リーズ', japanese='田中碧', rank=5, points=27, previous=14, history=[9, 7, 5])
        m.update(gap=2, h2h=None)
        doc = story.narration(m)
        self.assertEqual(doc['title'], '田中碧のリーズは昨季14位から5位 鈴木彩艶のアストンヴィラと対戦 #Shorts')
        self.check_opening(doc, '田中碧', '鈴木彩艶')
        self.assertIn('リーズが絶好調', doc['segments'][0]['text'])
        self.assertIn('昨季は14位だったけれど、今は5位', doc['segments'][1]['text'])
        old = copy.deepcopy(doc)
        old['segments'][0]['text'] = '田中碧のリーズが絶好調なのだ！'
        self.assertLessEqual(shared.estimate(doc) - shared.estimate(old), 2)
        self.assertIn('鈴木彩艶がいるアストンヴィラ', ''.join(s['text'] for s in doc['segments']))
        self.assertEqual(shared.check(doc), [])
        out = game('560697')
        out['preview_out_names'] = ['鎌田大地', '冨安健洋']
        self.assertIsNone(story.material(out, DATA['generated_at'])['away']['japanese'])

    def test_player_who_is_out_is_not_the_lead(self):
        g = game('560697')
        g['preview_out_names'] = ['鎌田大地']
        self.assertIsNone(story.material(g, DATA['generated_at'])['player'])

    def test_talk_rules(self):
        for ident in ('560699', '560697'):
            doc = story.narration(made(ident))
            self.assertEqual(story.check(doc), [])
            self.assertLessEqual(shared.estimate(doc), shared.LIMIT)
            for seg in doc['segments']:
                if seg['speaker'] == shared.ZUNDA:
                    self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
            self.assertGreaterEqual(len(short_content.information(doc)), 3)

    def test_changed_number_is_caught(self):
        doc = story.narration(made('560699'))
        doc['segments'][1]['text'] = doc['segments'][1]['text'].replace('19', '18')
        self.assertTrue(story.check(doc))

    def test_no_material_means_no_story(self):
        empty = copy.deepcopy(DATA)
        for g in empty['games']:
            g['preview_angle_context'] = {}
        self.assertIsNone(story.choose(empty))
        self.assertIsNone(story.choose(dict(DATA, preview_selection=dict(selected_ids=[]))))

    def test_upload_words(self):
        import upload_youtube
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'narration.json'
            doc = story.narration(made('560697'))
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
            body = upload_youtube.build_metadata(str(FIXTURE), '', 'daily', sport='soccer', narration_path=str(path))['snippet']
        self.assertEqual(body['title'], doc['title'])
        self.assertIn('VOICEVOX:ずんだもん・四国めたん', body['description'])
        self.assertIn('鎌田大地', body['tags'])

    def test_history_keeps_only_the_match_we_told(self):
        doc = story.narration(story.choose(DATA))
        entry = dict(video_id='x', kind='daily_soccer', preview_binding=saved.binding(DATA, doc))
        with mock.patch.object(saved, 'published_entry', return_value=('2026-12-20', entry)):
            record = saved.snapshot(DATA, doc, {})
            self.assertEqual([g['game_id'] for g in record['games']], ['560699'])
            with self.assertRaises(ValueError):
                other = dict(DATA, preview_selection=dict(selected_ids=['560697']))
                entry['preview_binding'] = saved.binding(other, doc)
                saved.snapshot(other, doc, {})


class Screen(unittest.TestCase):
    def test_every_scene_passes_the_frame_check(self):
        for ident in ('560699', '560697'):
            doc = story.narration(made(ident))
            clubs = render.clubs_for(doc)
            for i, seg in enumerate(doc['segments']):
                for t in (0, .3, 4):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(im.size, (1080, 1920))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (ident, i, t))

    def test_first_frame_already_tells_the_story(self):
        doc = story.narration(made('560699'))
        im = render.frame(0, doc['segments'][0], doc, render.clubs_for(doc), 0, len(doc['segments']))
        self.assertIn('昨季は3位', [row['text'] for row in im.info['v3_layout']])

    def test_sound_stays_inside_the_segment(self):
        doc = story.narration(made('560699'))
        segs = doc['segments']
        self.assertTrue(motion.track_cues(segs, [4.0]*len(segs)))


class Making(unittest.TestCase):
    def args(self, folder):
        folder = Path(folder)
        return SimpleNamespace(games=FIXTURE, narration=folder/'soccer_narration.json', out=folder/'soccer',
                               sanity=folder/'sanity.json', hold=folder/'hold.json')

    def test_success_puts_the_script_where_the_upload_reads_it(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.args(folder)

            def run(command, env):
                self.assertEqual(env['COLLESPO_SHORT_LOOK'], 'v4')
                if command[1].endswith('render.py'):
                    (args.out/short.VIDEO).write_bytes(b'x')
            self.assertTrue(short.make(args, run))
            self.assertEqual(json.loads(args.narration.read_text(encoding='utf8'))['program'], story.PROGRAM)

    def test_failure_leaves_nothing_for_the_old_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.args(folder)

            def run(command, env):
                args.sanity.write_text('{}', encoding='utf8')
                raise subprocess.CalledProcessError(1, command)
            self.assertFalse(short.make(args, run))
            self.assertFalse(args.narration.exists() or args.out.exists() or args.sanity.exists())
            self.assertTrue(list(Path(folder).glob('soccer-story-*')))

    def test_workflow_uses_one_way_or_the_other(self):
        self.assertIn('id: story', WORKFLOW)
        for name in ('Generate narration', 'Synthesize narration', 'Fill short narration from unused facts', 'Sanity check'):
            block = WORKFLOW.split(f'- name: {name}\n')[1].split('run:')[0]
            self.assertIn("steps.story.outputs.made != 'true'", block, name)
        for name in ('Upload to YouTube', 'Post to Bluesky', 'Post to Threads', 'Post to TikTok'):
            block = WORKFLOW.split(f'- name: {name}\n')[1].split('run:')[0]
            self.assertIn("steps.story.outputs.made == 'true'", block, name)
            if name in ('Post to Bluesky', 'Post to Threads'):      # 動画が上がらなかった日に、動画の案内だけ出さない
                self.assertIn("&& steps.upload.outputs.uploaded == 'true'", block, name)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
