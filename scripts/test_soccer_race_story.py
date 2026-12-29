"""順位争いの掛け合い（12/23）。2026/12/22 の実際の順位表と試合結果で確かめる。"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.update(COLLESPO_SOLO_HOST='metan', COLLESPO_HOST_SPLIT='off', COLLESPO_DUO='off', COLLESPO_STYLE='v2',
                  COLLESPO_SOCCER_LOOK='v6', COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import short_content
import soccer_national_topics as shared
import soccer_national_topics_render as render
import soccer_preview
import soccer_race as race
import soccer_race_motion as motion
import soccer_race_short as short
import soccer_race_story as story

SAVED = json.loads((ROOT/'scripts/fixtures/soccer-race/tables_20261222.json').read_text(encoding='utf8'))
SAVED_CL = json.loads((ROOT/'scripts/fixtures/soccer-race/table_cl_20261229.json').read_text(encoding='utf8'))
WORKFLOW = (ROOT/'.github/workflows/soccer_race.yml').read_text(encoding='utf8')
CODES = ('PD', 'PL', 'BL1', 'FL1')
DAY = date(2026, 12, 23)


def setUpModule():
    # 移籍で名簿が変わっても、この日の名簿で確かめる。
    patch = mock.patch.object(race, '_jp_by_league', lambda: SAVED['players'])
    patch.start()
    unittest.addModuleCleanup(patch.stop)


def source(code, games=True):
    """日付を固定した材料。games=True は「次の試合」を足す（組み合わせは試験用に作った物）。"""
    preview = copy.deepcopy(SAVED['preview'])
    comp = next(c for c in preview['competitions'] if c['code'] == code)
    if games:
        teams = [r['team'] for r in comp['table']]
        comp['next'] = [dict(utc='2027-01-03T17:30:00Z', timed=True, home=teams[i], away=teams[-1-i]) for i in range(len(teams)//2)]
    data = race.build(preview, None, only=code)
    data.update(date_jst='2026-12-23', updated_at='2026-12-23T10:30:00+00:00')
    return preview, data


def material(code, **more):
    return story.material(*source(code, **more))


def cl_story(hero):
    """チャンピオンズリーグの回。12/29 の本物の順位表と次の試合で、主役だけを選ぶ。"""
    preview = dict(competitions=[copy.deepcopy(SAVED_CL['comp'])])
    with mock.patch.object(race, '_jp_by_league', lambda: dict(CL=SAVED_CL['players'])):
        data = race.build(preview, None, only='CL')
        data.update(date_jst='2026-12-29', updated_at='2026-12-29T10:09:00+00:00')
        players = data['competitions'][0]['jp']
        chosen = next(p for p in players if p['name'] == hero)
        with mock.patch.object(race, 'lead', lambda _: (chosen, chosen['lines'][0], 'チャンピオンズリーグ')):
            return story.narration(story.material(preview, data))


class ChampionsLeague(unittest.TestCase):
    """12/29：CLの回は会話の台本から外れていて、「上田綺世　0　勝点差」と表の読み上げだけになった。"""
    def test_each_hero_can_be_told_and_drawn(self):
        for hero, title in (('上田綺世', '上田綺世のリールはプレーオフ圏内と勝点で並んでいる'),
                            ('鈴木彩艶', '鈴木彩艶のアストンヴィラは決勝トーナメント直行まで勝点1'),
                            ('伊藤洋輝', '伊藤洋輝のバイエルンはプレーオフ圏内。落ちるまで勝点1'),
                            ('佐野航大', '佐野航大のPSVはプレーオフ圏内まで勝点2')):
            with self.subTest(hero):
                doc = cl_story(hero)
                said = ''.join(s['text'] for s in doc['segments'])
                self.assertEqual(doc['title'], f'チャンピオンズリーグ 順位争い｜{title} #Shorts')
                self.assertLessEqual(shared.estimate(doc), shared.LIMIT)
                self.assertIn('8位までは' if hero == '鈴木彩艶' else '24位までが', said)
                self.assertIn('あと2試合よ。次は1月2', said)
                self.assertNotIn('リーグ戦の次は', said)
                if hero == '上田綺世':
                    self.assertIn('鈴木彩艶のアストンヴィラは10位', said)
                for seg in doc['segments']:
                    if seg['speaker'] == shared.ZUNDA:
                        self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
                clubs = render.clubs_for(doc)
                for i, seg in enumerate(doc['segments']):
                    im = render.frame(4, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (hero, i))


class Upload(unittest.TestCase):
    def test_no_pose_covers_the_source_line(self):
        """12/23：ずんだもんの指さしの手が出典の字にかかり、順位争いが投稿前検査で止まった。"""
        import cast_looks
        import short_cast
        doc = story.narration(material('PL'))
        clubs, total = render.clubs_for(doc), len(doc['segments'])
        used = {cast_looks.SHORT.get(name, name) for table in (cast_looks.SPEAK, cast_looks.HEAR)
                for moods in table.values() for names in moods.values() for name in names} | set(cast_looks.OUTRO.values())
        self.assertNotIn('z_point', used)
        for name in sorted(used):
            index = 0 if name[0] == 'z' else 1
            seg = copy.deepcopy(doc['segments'][index])
            who = {'z': 'zundamon', 'm': 'metan'}[name[0]]
            seg['meta']['looks'][who] = name
            row = next(r for r in render.frame(.6, seg, doc, clubs, index, total).info['duo_portraits'] if r['who'] == who)
            with self.subTest(name):
                self.assertLessEqual(row['ink'][2], short_cast.MEMO[0]+24) if who == 'zundamon' else self.assertGreaterEqual(row['ink'][0], short_cast.MEMO[2]-24)
        for code in CODES:
            looks = {name for seg in story.narration(material(code))['segments'] for name in (seg['meta'].get('looks') or {}).values()}
            self.assertNotIn('z_point', looks)

    def test_a_stopped_upload_does_not_look_like_a_success(self):
        import yaml
        for name in ('soccer_race', 'soccer_leaders', 'weekly_summary'):
            jobs = yaml.safe_load((ROOT/f'.github/workflows/{name}.yml').read_text(encoding='utf8'))['jobs']
            steps = next(job['steps'] for job in jobs.values() if any('upload_youtube.py' in str(s.get('run')) for s in job['steps']))
            quiet = [s for s in steps if 'upload_youtube.py' in str(s.get('run')) and s.get('continue-on-error')]
            last = steps[-1]
            self.assertTrue(quiet, name)
            self.assertIn('exit 1', last['run'], name)
            self.assertIn('always()', last['if'], name)
            for s in quiet:
                self.assertIn(f"steps.{s['id']}.outcome == 'failure'", last['if'], name)


class Story(unittest.TestCase):
    def test_titles_keep_the_form_that_was_watched(self):
        self.assertEqual({c: story.narration(material(c))['title'] for c in CODES}, dict(
            PD='ラ・リーガ 順位争い｜久保建英のレアル・ソシエダはEL圏内まで勝点4 #Shorts',
            PL='プレミアリーグ 順位争い｜田中碧のリーズはCL圏内まで勝点2 #Shorts',
            BL1='ブンデスリーガ 順位争い｜堂安律のフランクフルトはEL圏内まで勝点1 #Shorts',
            FL1='リーグ・アン 順位争い｜南野拓実のモナコはEL圏内だが、すぐ下と勝点で並んでいる #Shorts'))

    def test_month_end_positions(self):
        self.assertEqual({c: [(p['month'], p['rank']) for p in material(c)['path']] for c in CODES}, dict(
            PD=[(9, 8), (10, 5), (11, 6), (None, 8)], PL=[(9, 5), (11, 7), (None, 5)],
            BL1=[(10, 15), (11, 7), (None, 8)], FL1=[(9, 1), (10, 4), (11, 8), (None, 5)]))

    def test_path_is_dropped_when_results_do_not_make_the_table(self):
        preview, data = source('PD')
        comp = next(c for c in preview['competitions'] if c['code'] == 'PD')
        comp['preview_angle_context']['finished']['payload']['matches'].pop()
        made = story.material(preview, data)
        self.assertIsNone(made['path'])
        self.assertNotIn('path', [s['meta'].get('head') for s in story.narration(made)['segments']])

    def test_talk_rules(self):
        for code in CODES:
            for games in (True, False):
                doc = story.narration(material(code, games=games))
                self.assertEqual(story.check(doc), [])
                self.assertLessEqual(shared.estimate(doc), shared.LIMIT)
                for seg in doc['segments']:
                    if seg['speaker'] == shared.ZUNDA:
                        self.assertIsNone(re.search(r'\d', seg['text']), seg['text'])
                self.assertGreaterEqual(len(short_content.information(doc)), 3)
                self.assertEqual(any('次は' in s['text'] for s in doc['segments']), games)

    def test_words_follow_the_gap(self):
        m = material('PL')
        said = lambda **more: story.opening(dict(m, **more))[1]
        self.assertIn('すぐに追いつける差', said(diff=3))
        self.assertIn('1試合勝っても、まだ届かない差', said(diff=4))
        self.assertIn('勝点で並んでいて', said(diff=0))
        self.assertIn('位との差は勝点2しかない', said(side='inside', diff=2))
        self.assertIn('位と勝点で並んでいるの', said(side='inside', diff=0))

    def test_match_before_the_upload_is_not_called_next(self):
        comp = dict(table=[dict(team='A', position=1, points=9), dict(team='Leeds United FC', position=2, points=8)],
                    next=[dict(utc='2026-12-23T11:00:00Z', home='A', away='Leeds United FC')])
        now = datetime(2026, 12, 23, 19, 30, tzinfo=story.results.JST)
        self.assertIsNone(story.upcoming(comp, 'A', now))
        comp['next'][0]['utc'] = '2026-12-23T12:30:00Z'
        self.assertEqual(story.upcoming(comp, 'A', now)['day'], 23)

    def test_next_match_tells_the_kickoff_in_japan_time(self):
        """加藤さん 12/24「試合の時間まで書いてないのが気になる」。時刻が決まる前の試合は日だけ。"""
        m = material('PL')
        n = dict(month=12, day=26, time='21:30', home=False, name='アストンヴィラ', position=7, points=25)
        told = lambda time: story.coming(dict(m, next=dict(n, time=time)))
        self.assertIn('12月26日の21時30分。', told('21:30')[1])
        self.assertIn('12月27日の0時。', story.coming(dict(m, next=dict(n, day=27, time='0:00')))[1])
        self.assertIn('12月26日。', told('')[1])
        comp = dict(table=[dict(team='A', position=1, points=9), dict(team='Leeds United FC', position=2, points=8)],
                    next=[dict(utc='2026-12-26T15:00:00Z', timed=True, home='A', away='Leeds United FC')])
        now = datetime(2026, 12, 24, 19, 30, tzinfo=story.results.JST)
        got = story.upcoming(comp, 'A', now)
        self.assertEqual((got['day'], got['time']), (27, '0:00'))
        comp['next'][0]['timed'] = False
        self.assertEqual(story.upcoming(comp, 'A', now)['time'], '')

    def test_absent_players_are_not_told_as_the_hero(self):
        m = material('PL')
        self.assertEqual(m['name'], '田中碧')
        told = next(s['text'] for s in story.narration(m)['segments'] if s['text'].startswith('鈴木彩艶'))
        for o in m['others']:
            if o['out']:
                self.assertNotIn(o['club'], told)

    def test_changed_number_is_caught(self):
        doc = story.narration(material('PD'))
        doc['segments'][1]['text'] = doc['segments'][1]['text'].replace('8位', '7位')
        self.assertTrue(story.check(doc))

    def test_upload_words(self):
        import upload_youtube
        preview, data = source('BL1')
        doc = story.narration(story.material(preview, data))
        with tempfile.TemporaryDirectory() as folder:
            path, src = Path(folder)/'narration.json', Path(folder)/'race.json'
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
            src.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
            body = upload_youtube.build_metadata(str(src), '', 'soccer_race', sport='soccer', narration_path=str(path))['snippet']
        self.assertEqual(body['title'], doc['title'])
        self.assertIn('8位 フランクフルト（堂安律）勝点20', body['description'])
        self.assertIn('VOICEVOX:ずんだもん・四国めたん', body['description'])


class Again(unittest.TestCase):
    def test_same_league_waits_six_days(self):
        preview = SAVED['preview']
        codes = lambda state, today=DAY: [d['code'] for d in race.due(preview, state, today)]
        self.assertIn('PD', codes({'PD:2026': 16}))
        self.assertNotIn('PD', codes({'PD:2026': 16, 'PD:2026:day': '2026-12-22'}))
        self.assertIn('PD', codes({'PD:2026': 16, 'PD:2026:day': '2026-12-17'}))
        self.assertIn('PD', codes({'PD:2026': 16, 'PD:2026:day': 'x'}))

    def test_round_and_day_are_remembered(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'state.json'
            path.write_text('{"PL:2026": 11}', encoding='utf8')
            race.remember(str(path), 'PD:2026', '17', DAY)
            self.assertEqual(json.loads(path.read_text(encoding='utf8')),
                             {'PL:2026': 11, 'PD:2026': 17, 'PD:2026:day': '2026-12-23'})
        self.assertIn('soccer_race.py --remember', WORKFLOW)


class Screen(unittest.TestCase):
    def test_every_scene_passes_the_frame_check(self):
        for code in CODES:
            doc = story.narration(material(code))
            clubs = render.clubs_for(doc)
            for i, seg in enumerate(doc['segments']):
                for t in (0, .3, 4):
                    im = render.frame(t, seg, doc, clubs, i, len(doc['segments']))
                    self.assertEqual(render.validate_frame(im, clubs, doc), [], (code, i, t))

    def test_far_line_hides_the_middle(self):
        m = material('PD')
        names = [r['club'] for r in m['rows']]
        rows = [dict(club=n, position=p, points=30-p) for n, p in zip(names, (4, 9, 10, 11, 12))]
        for hero, edge, line in ((4, 0, 4), (0, 4, 11)):
            motion.base.stages(dict(kind='ladder', teams=dict(home=rows[hero]['club'], away=rows[edge]['club']), hero='home', name='久保建英',
                                    club=rows[hero]['club'], label='CL圏内', line=line, side='outside', diff=5, rows=rows, skipped=4,
                                    day='12月23日時点', border=rows[edge]['club'], position=rows[hero]['position']))

    def test_sounds_follow_the_clock(self):
        doc = story.narration(material('PD'))
        self.assertTrue(motion.track_cues(doc['segments'], [5.0]*len(doc['segments'])))


class Making(unittest.TestCase):
    def args(self, folder, code='PD', **change):
        folder = Path(folder)
        preview, data = source(code)
        for name, value in (('preview', preview), ('race', dict(data, **change))):
            (folder/f'{name}.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf8')
        return SimpleNamespace(preview=folder/'preview.json', race=folder/'race.json', narration=folder/'build/race_narration.json',
                               out=folder/'race', sanity=folder/'sanity.json', hold=folder/'hold.json')

    def test_success(self):
        with tempfile.TemporaryDirectory() as folder:
            args, ran = self.args(folder), []

            def run(command, env):
                self.assertEqual(env['COLLESPO_SHORT_LOOK'], 'v4')
                ran.append(command[1:])
                if command[1].endswith('render.py'):
                    (args.out/short.VIDEO).write_bytes(b'x')
            self.assertTrue(short.make(args, run))
            self.assertEqual(ran[0][-1], 'soccer_race')
            self.assertEqual(json.loads(args.narration.read_text(encoding='utf8'))['program'], story.PROGRAM)

    def test_failure_leaves_nothing_for_the_old_video(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.args(folder)

            def run(command, env):
                args.sanity.write_text('{}', encoding='utf8')
                raise subprocess.CalledProcessError(1, command)
            self.assertFalse(short.make(args, run))
            self.assertFalse(args.out.exists() or args.sanity.exists() or args.narration.exists())

    def test_no_hero_keeps_the_old_video(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(short.make(self.args(folder, picked=[]), lambda *a: self.fail('作り始めました')))

    def test_workflow_uses_one_way_or_the_other(self):
        self.assertIn('id: story', WORKFLOW)
        for name in ('Write the script', 'Synthesize narration', 'Fill short narration from unused facts', 'Sanity check', 'Build the video'):
            block = WORKFLOW.split(f'- name: {name}\n')[1].split('run:')[0]
            self.assertIn("steps.story.outputs.made != 'true'", block, name)
        self.assertEqual(WORKFLOW.count("(steps.story.outputs.made == 'true' || steps.sanity.outcome == 'success')"), 2)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
