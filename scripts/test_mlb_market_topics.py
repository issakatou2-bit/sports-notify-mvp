"""MLBの材料、代表から引き継いだ画面、手動公開の接続を確認する。"""

import metan_tone
from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import short_content
import soccer_national_topics as topics
import topic_dialogue
from synthesize_narration import baseball_average_reading


class MarketTopics(unittest.TestCase):
    def test_prediction_shorts(self):
        import re
        for key in ('all-murakami-vs-all-okamoto', 'ohtani-2027'):
            doc = topics.mlb_narration('followup-' + key)
            data = doc['followup_material']
            self.assertEqual(data['sub'], '計算した予想')
            self.assertIn('計算した予想', ''.join(s['text'] for s in doc['segments']))
            description = topics.metadata(doc)['snippet']['description']
            for term in ('野球の公式予想ではありません', 'けが', '移籍', '日本での成績', '#予想'):
                self.assertIn(term, description)
            seconds = 2 + sum(len(s['text']) / 7.5 + .4 for s in doc['segments'] if s['kind'] != 'outro')
            self.assertLessEqual(seconds, 55)
            values = {fact['value'] for fact in data['facts'].values() if fact['source']}
            displayed = [data['title'], data['prediction_note'], *data['hook'].values()]
            for seg in doc['segments']:
                displayed.append(seg['text'])
            for item in data['items']:
                displayed.append(item['head'])
                displayed.extend(cell for row in item['rows'] for cell in row)
            self.assertFalse(set(re.findall(r'\d+(?:\.\d+)?', ' '.join(displayed))) - values)

    def test_actual_stats_are_not_called_a_prediction(self):
        doc = topics.mlb_narration('followup-all-murakami-vs-all-okamoto')
        subs = {s['meta']['head']: s['meta'].get('sub') for s in doc['segments'] if s['meta'].get('rows')}
        self.assertEqual(subs['2026年の四球の割合'], '2026年の実際の成績')
        self.assertNotEqual(subs['試合平均の得点'], '2026年の実際の成績')

    def test_two_topics_do_not_share_a_slot(self):
        at = topics.national.instant('2026-12-29T18:00:00+09:00')
        ledger = {'followup-a': dict(publish_at='2026-12-29T18:00:00+09:00')}
        self.assertIn('followup-a', topics.same_slot(ledger, 'followup-b', at))
        self.assertEqual(topics.same_slot(ledger, 'followup-a', at), '')
        self.assertEqual(topics.same_slot(ledger, 'followup-b', topics.national.instant('2026-12-29T18:30:00+09:00')), '')

    def test_material_can_choose_the_reaction(self):
        # けがの話の前に「ヤバすぎ」は合わない（12/26）。
        doc = topics.mlb_narration('followup-murakami-50-2027')
        text = ''.join(s['text'] for s in doc['segments'])
        self.assertIn('おおっ、すごいのだ！', text)
        self.assertNotIn('ヤバすぎ', text)

    def test_both_scripts_keep_material_and_switch_sport(self):
        materials = topics.national.read(topics.MLB_FOLLOWUPS)['events']
        self.assertLessEqual({'sato-cubs', 'taira-bluejays'}, set(materials))
        for event, material in materials.items():
            with self.subTest(event=event):
                doc = topics.mlb_narration('followup-' + event)
                self.assertEqual(topics.check(doc), [])
                self.assertEqual(doc['program'], topics.MLB_PROGRAM)
                self.assertEqual(doc['screen_title'], 'MLB')
                self.assertEqual(topic_dialogue.problems(doc['segments']), [])
                self.assertTrue(doc['segments'][0]['text'].endswith('？' if event == 'coors-flight' else '！'))
                self.assertEqual(doc, topics.mlb_narration('followup-' + event))
                player = material['hook']['score']
                self.assertEqual(doc['segments'][0]['meta']['hook']['score'], player)
                info = short_content.information(doc)
                self.assertEqual(len(info), len(material['items']))
                for index, item in enumerate(material['items']):
                    ask, answer = doc['segments'][2*index:2*index+2]
                    self.assertEqual(ask['speaker'], topics.ZUNDA)
                    self.assertEqual(answer['speaker'], topics.METAN)
                    self.assertTrue(answer['text'].endswith(metan_tone.fix(item['text']).removeprefix('はい。')))
                    self.assertEqual(answer['meta']['followup_sources'], item['sources'])
                    self.assertGreaterEqual(len(set(item['sources'])), 2)
                    if 'big' in item:
                        self.assertTrue(topics.mlb_big_in_text(item['big'], answer['text']))
                snippet = topics.metadata(doc)['snippet']
                category = '分析' if material.get('analysis_note') else '予想' if material.get('prediction_note') else '移籍'
                self.assertIn(f'#MLB #メジャーリーグ #{category} #{player}', snippet['description'])
                self.assertNotIn('#サッカー', snippet['description'])
                spoken = '\n'.join(s['text'] for s in doc['segments'])
                for name, reading in material['readings'].items():
                    # 冒頭の確認だけに使う読み（「ボウチーとベイカー」）は台詞に出ないことがある。
                    if name in spoken:
                        self.assertEqual(topics.speech_readings(doc)[name], ('player',reading))
        self.assertEqual(baseball_average_reading('.306'), '3割6厘')

    def test_reject_missing_number_duplicate_source_and_changed_script(self):
        doc = topics.mlb_narration('followup-taira-bluejays')
        for field, value in [('big', dict(label='譲渡金', value='1387.6', unit='万ドル')),
                             ('sources', ['https://example.com'] * 2)]:
            data = copy.deepcopy(doc['followup_material'])
            data['items'][2][field] = value
            with self.subTest(field=field), self.assertRaises(topics.Unavailable):
                topics.followup_panels(data, mlb=True)
        doc['segments'][1]['text'] += '。'
        self.assertTrue(topics.check(doc))

    def test_metan_tone_is_gated_in_build_and_sanity(self):
        # 台本はめたんの口調で書いてあり、1件でも「です・ます」が残れば原稿を作らない。sanity も同じ kind の原稿を検査する。
        import json, tempfile
        import sanity
        for event in ('sato-cubs', 'taira-bluejays'):
            doc = topics.mlb_narration('followup-' + event)
            self.assertEqual(list(metan_tone.check(doc['segments'])), [])
            for item in topics.national.read(topics.MLB_FOLLOWUPS)['events'][event]['items']:
                self.assertEqual(metan_tone.problems(item['text']), [], item['text'])
            bad = copy.deepcopy(doc)
            bad['segments'][1]['text'] = '球団の正式発表はまだです。ESPNが報じています。'
            with self.assertRaises(ValueError):
                topics.tone_gate(bad)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'narration.json'
                path.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
                self.assertTrue(any('めたんの語尾' in line for line in sanity.check_narration([str(path)])))

    def test_frames_have_mlb_badge_and_sources(self):
        env = {key: value for key,value in os.environ.items() if not key.startswith('COLLESPO_')}
        env.update(PYTHONUTF8='1', COLLESPO_STYLE='v2', COLLESPO_SOCCER_LOOK='v6',
                   COLLESPO_SOCCER_FOCUS='on', COLLESPO_SHORT_LOOK='v4', COLLESPO_SOLO_HOST='metan')
        # 回が増えて1つの処理では60秒に収まらなくなったので、全部の回を分けて同時に描く（12/24）。
        def draw(part):
            return subprocess.run([sys.executable, '-c', FRAME_PROBE, str(part), str(FRAME_PARTS)],
                                  cwd=Path(__file__).resolve().parent, env=env,
                                  capture_output=True, text=True, encoding='utf-8', timeout=120)
        with ThreadPoolExecutor(FRAME_PARTS) as pool:
            results = list(pool.map(draw, range(FRAME_PARTS)))
        drawn = []
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
            drawn += result.stdout.split()
        events = topics.national.read(topics.MLB_FOLLOWUPS)['events']
        self.assertEqual(sorted(drawn), sorted(events))

    def test_manual_and_automatic_publish_use_the_same_ledger(self):
        import yaml
        workflow = topics.ROOT / '.github/workflows/mlb_market_topics.yml'
        config = yaml.safe_load(workflow.read_text(encoding='utf-8'))
        triggers = config[True]
        self.assertEqual(set(triggers), {'workflow_dispatch', 'workflow_call'})
        self.assertFalse(triggers['workflow_dispatch']['inputs']['publish']['default'])
        self.assertFalse(triggers['workflow_call']['inputs']['publish']['default'])
        self.assertIn('inputs.publish && !inputs.sample_only', config['env']['PUBLISH'])
        self.assertIn("vars.COLLESPO_MARKET_AUTO_PUBLISH == 'true'", config['env']['PUBLISH'])
        steps = {step.get('name'): step for step in config['jobs']['build']['steps']}
        self.assertEqual(steps['Upload to YouTube']['if'], "env.PUBLISH == 'true'")
        self.assertIn('--kind mlb_market_topic --sport mlb', steps['Upload to YouTube']['run'])
        self.assertIn(topics.MLB_LEDGER.name, steps['Commit publication record']['run'])
        self.assertNotIn(topics.LEDGER.name, steps['Commit publication record']['run'])
        doc = topics.mlb_narration('followup-sato-cubs')
        with patch.object(topics.national, 'read', return_value={}), patch.object(topics.national, 'save') as save:
            topics.record_published(doc, 'video', '2026-11-25T00:00:00+00:00')
        path, ledger = save.call_args.args
        self.assertEqual(path, topics.MLB_LEDGER)
        self.assertEqual(ledger[doc['topic_key']]['publish_at'], '2026-11-25T09:00:00+09:00')


    def test_replacing_held_video_needs_its_id(self):
        doc = topics.mlb_narration('followup-sato-cubs')
        ledger = {doc['topic_key']: dict(video_id='OLD', publish_at='x', title='t')}
        args = SimpleNamespace(narration='n', games='g', sport='mlb', kind=topics.MLB_PROGRAM, publish_at='', video='v')
        def run(replaces):
            env = {'COLLESPO_MLB_MARKET_TOPIC_PUBLISH': 'true', 'COLLESPO_TOPIC_REPLACES': replaces}
            def read(path):
                return ledger if path == topics.MLB_LEDGER else (doc if path == 'n' else doc['followup_material'])
            with patch.dict(os.environ, env), patch.object(topics.national, 'read', side_effect=read),                     patch.object(topics, 'check', return_value=[]):
                return topics.validate_upload(args)
        for wrong in ('', 'OTHER'):
            with self.assertRaisesRegex(ValueError, '予約・投稿済み'):
                run(wrong)
        with self.assertRaisesRegex(ValueError, '未来の予約時刻'):
            run('OLD')
        with patch.object(topics.national, 'read', return_value=dict(ledger)), patch.object(topics.national, 'save') as save:
            topics.record_published(doc, 'NEW', '2026-11-25T13:00:00+00:00')
        entry = save.call_args.args[1][doc['topic_key']]
        self.assertEqual((entry['video_id'], entry['replaced']), ('NEW', ['OLD']))

    def test_upload_registry_lets_only_the_held_id_through(self):
        import upload_youtube
        already = dict(url='https://youtu.be/OLD', video_id='OLD')
        for env, kind, expected in [({'COLLESPO_TOPIC_REPLACES': 'OLD'}, 'mlb_market_topic', True),
                                    ({'COLLESPO_TOPIC_REPLACES': 'OTHER'}, 'mlb_market_topic', False),
                                    ({'COLLESPO_TOPIC_REPLACES': ''}, 'mlb_market_topic', False),
                                    ({'COLLESPO_TOPIC_REPLACES': 'OLD'}, 'soccer_player_long', True),
                                    ({'COLLESPO_TOPIC_REPLACES': 'OTHER'}, 'soccer_player_long', False),
                                    ({'COLLESPO_TOPIC_REPLACES': 'OLD'}, 'story_long', True),
                                    ({'COLLESPO_TOPIC_REPLACES': 'OLD'}, 'daily', False)]:
            with patch.dict(os.environ, env):
                self.assertIs(upload_youtube.replacing_held(kind, already), expected)

FRAME_PARTS = 4
FRAME_PROBE = """
import review_render_v3 as r3
import soccer_national_topics as topics
import soccer_national_topics_render as render
from mlb_pinstripe_badge import render as badge
from soccer_v5_cards import L

# 材料に足した回はすべて画面の検査に通す（11/27 単位の無い平良の回が見本の実行で初めて落ちた）。
import json
import sys
TEAMS = {'sato-cubs': '112', 'taira-bluejays': '141'}
EVENTS = json.load(open('../data/mlb_market_followups.json', encoding='utf-8'))['events']
for event in list(EVENTS)[int(sys.argv[1])::int(sys.argv[2])]:
    team = TEAMS.get(event)
    print(event)
    doc = topics.mlb_narration('followup-' + event)
    clubs = render.clubs_for(doc)
    for i, seg in enumerate(doc['segments'][:-1]):
        r3.set_caption(seg['text'], 5, 60, speaker=seg['speaker'])
        image = render.frame(1.5, seg, doc, clubs, i, len(doc['segments']))
        layout = image.info['v3_layout']
        text = ' '.join(entry['text'] for entry in layout)
        assert 'MLB' in text and '日本代表' not in text and '#サッカー' not in text, text
        source = doc['followup_material']['items'][seg['meta']['panel']]['source_names']
        assert source.replace(' ', '') in text.replace(' ', ''), (event, i, source, text)
        # 字幕の箱は YouTube ショートの UI に隠れない範囲、出典は画面の下端（本人 12/30）にある。
        import shorts_safe_area as safe
        shown = {e['role']: e['box'] for e in layout if e['role'] in ('caption', 'source')}
        assert set(shown) == {'caption', 'source'}, (event, i, shown)
        assert not safe.outside(shown['caption']), (event, i, shown)
        assert 1860 < shown['source'][1] < shown['source'][3] < 1920, (event, i, shown)
        assert render.caption_source_problems(image) == [], (event, i)
        errors = render.validate_frame(image, clubs, doc)
        assert not errors, (event, i, errors)
        if team is None:
            continue
        stamp = badge(team, 108, 54)
        assert image.getpixel((L+454, 190)) == stamp.getpixel((54,27))[:3], (event, i)
"""



class DurationLimit(unittest.TestCase):
    def test_mlb_dialogue_up_to_90_but_soccer_topic_stays_45(self):
        self.assertEqual(topics.MLB_LIMIT, 90)
        self.assertEqual(topics.LIMIT, 45)

    def test_market_report_stays_60(self):
        doc = {'offseason': {'kind': 'market'}, 'segments': []}
        self.assertEqual(short_content.assess(doc, [1.0], maximum=90)['maximum_seconds'], 60)
    def test_market_comparison_uses_its_own_opening_and_ending(self):
        # 11/27 先発の相場：球団が1つに決まらない比べの回は、材料に書いた始まりと締めを使う。
        doc = topics.mlb_narration('followup-sp-market-2026')
        zunda = [s['text'] for s in doc['segments'] if s['speaker'] != topic_dialogue.METAN and s['kind'] != 'outro']
        data = doc['followup_material']
        self.assertEqual(zunda[0], data['opening'])
        self.assertEqual(zunda[-1], data['ending'][0])
        self.assertEqual(topic_dialogue.problems(doc['segments']), [])
        self.assertIsNone(doc['team_id'])

    def test_late_news_starts_from_background_not_announcement(self):
        # 12/3 本人：12/1 の発表を2日後に出すなら、速報の形ではなく成績や補足を主にする。
        events = topics.national.read(topics.MLB_FOLLOWUPS)['events']
        data = copy.deepcopy(events['itoh-cubs'])
        data['checked_on'] = '2026-12-04'
        self.assertEqual(str(topic_dialogue.announced_on(data)), '2026-12-01')
        self.assertTrue(topic_dialogue.late_news_problem(data))
        data['items'] = [data['items'][1], data['items'][0], data['items'][2]]
        data['hook'] = dict(data['hook'], big='3.18', unit='')
        self.assertIsNone(topic_dialogue.late_news_problem(data))
        real = topics.national.read
        def read(path):
            if path == topics.MLB_FOLLOWUPS:
                return {'events': dict(events, **{'itoh-late': data})}
            return real(path)
        with patch.object(topics.national, 'read', side_effect=read):
            doc = topics.mlb_narration('followup-itoh-late')
        lines = [s['text'] for s in doc['segments']]
        self.assertIn(lines[0], ('カブスに決まった伊藤大海の話なのだ！', 'カブスに決まった伊藤大海を見ておきたいのだ！'))
        self.assertIn('3.18', lines[1])
        self.assertNotIn('発表したの', lines[1])
        self.assertEqual(topic_dialogue.problems(doc['segments']), [])
        # 12/3 までに確かめた材料（公開済み）はそのまま作れる。
        self.assertFalse(topic_dialogue.late_news(events['itoh-cubs']))

if __name__ == '__main__':
    unittest.main(argv=[__file__])
