"""選手1人の深掘りの長編：材料の数字・台本の照合・言葉の決まり・画面。通信や音声生成はしない。"""
import contextlib
import copy
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ['COLLESPO_STYLE'] = 'v2'
os.environ['COLLESPO_LONGFORM_STYLE'] = 'v3'

import soccer_player_long as p

KEY = 'suzuki-yuito-2026'
DIGITS = re.compile(r'[0-9０-９]|[一二三四五六七八九十百]+(?:本|点|得点|位|試合|％|%)')


class PlayerLongTests(unittest.TestCase):
    def setUp(self):
        self.m = p.load(p.DATA)['players'][KEY]
        self.doc = p.dialogue(self.m)

    def test_material_numbers_agree(self):
        m, f = self.m, p.facts(self.m)
        p.validate_material(m)
        self.assertEqual(f['inside']+f['outside'], m['shots'])
        self.assertEqual(sum(g['goals'] for g in f['scored']), m['goals'])
        self.assertEqual(f['win']+f['draw']+f['loss'], len(f['scored']))
        self.assertEqual(f['rate'], round(100*m['goals']/m['shots'], 1))
        self.assertEqual(m['top'][m['rank']-1]['name'], m['name'])
        for key, change in (('goals', 1), ('shots', 1), ('on_target', 1), ('games', 1)):
            wrong = copy.deepcopy(m)
            wrong[key] += change
            with self.assertRaises(ValueError):
                p.validate_material(wrong)

    def test_rank_does_not_count_penalties(self):
        """12/24：公式と ESPN はシュートの数え方が違い、PKを含めると1位が入れ替わる。順位はPKを除いて決め、そう言う。"""
        play = lambda i, kind, who: dict(play=dict(id=i, type=dict(type=kind), participants=[dict(athlete=dict(displayName=who))]))
        rows = [play(1, 'penalty---scored', 'A'), play(2, 'penalty---missed', 'A'), play(2, 'penalty---missed', 'A'), play(3, 'goal', 'B')]
        self.assertEqual(p.penalties([dict(commentary=rows)]), {'A': (2, 1)})
        self.assertEqual(self.m['penalties'], dict(shots=0, goals=0))
        said = [s['text'] for s in self.doc['segments'] if '人の中で' in s['text']]
        self.assertTrue(said and all(t.startswith('PKを除くと') for t in said))
        self.assertIn('PKを除いて計算', p.description(self.m))
        self.assertIn('ESPN の集計', p.description(self.m))

    def test_rich_version(self):
        """1本ずつの再生・全員の図・得点の組み立てを入れた版（12/24 本人「面白い要素か、見応え要素」の試し）。"""
        import longform_v2_week as week
        m = p.load(p.DATA)['players'][KEY+'-rich']
        doc = p.dialogue(m)
        p.validate_document(doc)
        shown = {q['v2']['layout']: q['v2'] for q in doc['panels'].values()}
        times, end = week.replay_times(shown['week_replay'])
        self.assertEqual(len(times), m['shots'])
        self.assertEqual(times, sorted(times))
        # 「平均の選手が同じ本数を打つと」と言う前に、再生が終わる（話す速さの見積もり）。
        talk = [s for s in doc['segments'] if s['panel'] == 'replay']
        self.assertLess(end, sum(len(s['text'])/7.5+.4 for s in talk[:-1])+2)
        self.assertEqual(sum(q.get('on', False) for q in shown['week_field']['players']), 1)
        self.assertEqual(len(shown['week_field']['players']), len(m['field']))
        steps = shown['week_build']
        self.assertAlmostEqual(sum(r['value'] for r in steps['rows']), steps['total'], places=6)
        self.assertFalse([s['text'] for s in doc['segments'] if s['speaker'] == 3 and s['kind'] == 'talk' and DIGITS.search(s['text'])])
        wrong = copy.deepcopy(m)
        wrong['points'][0]['day'] = wrong['points'][-1]['day']
        with self.assertRaises(ValueError):
            p.validate_material(wrong)

    def test_changed_material_or_text_is_stopped(self):
        import sanity_internal
        p.validate_document(self.doc)
        self.assertEqual(sanity_internal.check([self.doc]), [])
        wrong = copy.deepcopy(self.doc)
        wrong['soccer_player_long_material']['league_totals']['shots'] += 100
        with self.assertRaisesRegex(ValueError, '不一致'):
            p.validate_document(wrong)
        self.assertTrue(sanity_internal.check([wrong]))
        wrong = copy.deepcopy(self.doc)
        wrong['segments'][3]['text'] += '99本です。'
        with self.assertRaisesRegex(ValueError, '不一致'):
            p.validate_document(wrong)

    def test_words(self):
        talk = [s for s in self.doc['segments'] if s['kind'] == 'talk']
        self.assertFalse([s['text'] for s in talk if s['speaker'] == 3 and DIGITS.search(s['text'])])
        public = ' '.join(s['text'] for s in self.doc['segments'])+json.dumps(self.doc['panels'], ensure_ascii=False) \
            + p.description(self.m)+p.title(self.m)
        self.assertNotIn('相手', public)
        self.assertNotIn('AI', public)
        self.assertIn('日本時間', public)
        self.assertLessEqual(len(p.title(self.m)), 48)
        self.assertTrue(210 <= p.estimate(self.doc) <= 300, p.estimate(self.doc))
        self.assertEqual([c['id'] for c in self.doc['chapters']], ['opening', 'place', 'compare', 'when', 'future', 'next'])
        for chapter in self.doc['chapters']:
            shown = dict.fromkeys(s['panel'] for s in talk if s['chapter'] == chapter['id'])
            # シュート図と本数当ては、問いの画面と答えの画面で1組。
            self.assertTrue(1 <= len([k for k in shown if k not in ('map_ask', 'choice')]) <= 2, chapter['id'])

    def test_the_answer_follows_the_numbers(self):
        """場所の良さだけで決まるとは言わない。平均どおりなら何点かと、枠に飛ぶ・入る割合の差で答える。"""
        f = p.facts(self.m)
        self.assertTrue(f['expected'] < f['placed'] < self.m['goals']-3)
        self.assertGreater(f['on_share'], f['league_on_share'])
        self.assertGreater(f['on_rate'], f['league_on'])
        answer = ' '.join(s['text'] for s in self.doc['segments'] if s.get('panel') == 'answer')
        self.assertIn(f"約{f['placed']}点", answer)
        self.assertIn('枠に飛ぶ割合も、そこから入る割合も高い', answer)

    def test_every_screen_draws_one_frame(self):
        import longform_render_v3 as v3
        import render_soccer_weekly as render
        render.install(self.doc)
        self.assertIs(render.document_rules(self.doc), p)
        render.preflight(self.doc)
        for key, panel in self.doc['panels'].items():
            seg = next(s for s in self.doc['segments'] if s['panel'] == key and s['kind'] == 'talk')
            image = v3.render_line(8, v3.paginate([seg])[0], topic=self.doc['top'], panel=panel, panel_t=8,
                                   chapters=self.doc['chapters'], chapter_t=8, progress=.3, dur=10)
            self.assertEqual(image.size, (1920, 1080), key)
            self.assertIn('longform_v2', image.info, key)

    def test_weekly_screens_are_unchanged(self):
        """週1の長編の「1週間のシュート数」は、足した on の指定が無ければ前と同じ絵。"""
        import longform_v2_week as week
        v = dict(layout='week_bars', title='1週間のシュート数', unit='本', note='注', rows=[
            dict(name='鈴木唯人', club='フライブルク', value=5, target=3, goals=1, note='フライブルク　1試合'),
            dict(name='堂安律', club='フランクフルト', value=3, target=1, goals=0, note='フランクフルト　1試合'),
            dict(name='後藤啓介', club='フライブルク', value=2, target=1, goals=0, note='1試合')])
        marked = copy.deepcopy(v)
        for i, row in enumerate(marked['rows']):
            row['on'] = i == 0
        def shot(value):
            return hashlib.sha256(week.stage(value).at(99).tobytes()).hexdigest()
        self.assertEqual(shot(v), shot(marked))

    def test_upload_conditions_and_records(self):
        import backfill_records
        import playlist_classification
        import playlists
        import upload_youtube as upload
        title = p.title(self.m)
        self.assertEqual(playlist_classification.classify(title), p.KIND)
        self.assertEqual(backfill_records.kind_of(title), p.KIND)
        self.assertIn(p.KIND, playlists.PLAYLISTS)
        self.assertIn(p.KIND, upload.DATED_KINDS)
        self.assertIn(p.KIND, upload.LANDSCAPE_KINDS)
        self.assertEqual(upload.material_date_key(p.KIND, 'soccer', self.m), self.m['day'])
        with tempfile.TemporaryDirectory() as temp:
            doc, material = Path(temp)/'dialogue.json', Path(temp)/'material.json'
            p.save(doc, self.doc)
            p.save(material, self.m)
            args = SimpleNamespace(narration=doc, games=material, force=False, video_date=self.m['day'])
            before = datetime(2026, 12, 25, 12, tzinfo=p.JST)
            with patch.dict(os.environ, {p.SWITCH: 'off'}):
                with self.assertRaisesRegex(ValueError, '無効'):
                    p.validate_upload(args, before)
            with patch.dict(os.environ, {p.SWITCH: 'on'}):
                p.validate_upload(args, before)
                with self.assertRaisesRegex(ValueError, '次の試合'):
                    p.validate_upload(args, datetime(2027, 1, 10, tzinfo=p.JST))

    def test_the_upload_script_runs_to_the_last_step(self):
        """12/25 材料の games（出場試合の数）を試合の一覧として読み、投稿の直前で落ちた。"""
        import upload_youtube as upload
        with tempfile.TemporaryDirectory() as temp:
            doc, material, video = (Path(temp)/n for n in ('dialogue.json', 'material.json', 'v.mp4'))
            p.save(doc, self.doc)
            p.save(material, self.m)
            video.write_bytes(b'x')
            argv = ['upload_youtube.py', '--check-only', '--video', str(video), '--games', str(material), '--narration', str(doc),
                    '--kind', p.KIND, '--sport', 'soccer', '--video-date', self.m['day'], '--privacy', 'public', '--publish-at', '20:30', '--force']
            said = io.StringIO()
            with patch.object(sys, 'argv', argv), patch.dict(os.environ, {p.SWITCH: 'on'}), patch.object(p, 'validate_upload'), \
                    patch('opening_alignment.before_upload'), patch.object(upload, 'require_upload_gate') as gate, contextlib.redirect_stdout(said):
                upload.main()
        self.assertIn('投稿の直前まで通りました（題 '+self.doc['title'], said.getvalue())
        self.assertIn('ESPN', gate.call_args.args[2])


class KeeperLongTests(unittest.TestCase):
    """キーパー版（材料の view が keeper）。"""
    def setUp(self):
        self.m = p.load(p.DATA)['players']['suzuki-zion-2026']
        self.doc = p.dialogue(self.m)

    def test_numbers_come_from_the_matches(self):
        import soccer_keeper_long as k
        m, f = self.m, k.facts(self.m)
        self.assertEqual((m['saves'], m['conceded']), (sum(g['saves'] for g in m['matches']), sum(g['against']-g['own'] for g in m['matches'])))
        self.assertTrue(all(k.outcome(g) != 'loss' for g in m['matches'][f['run']:]))
        self.assertEqual(k.outcome(m['matches'][f['run']-1]), 'loss')
        self.assertEqual(f['rank'], 1+sum(k.rate(r) > f['rate'] for r in m['field']))
        for change in (lambda w: w.update(saves=w['saves']+1), lambda w: w['matches'][0].update(conceded=9), lambda w: w['field'].reverse(),
                       lambda w: w['field'][0].update(name='Unknown Keeper')):
            wrong = copy.deepcopy(m)
            change(wrong)
            with self.assertRaises(ValueError):
                p.validate_material(wrong)

    def test_own_goals_and_a_change_of_keeper(self):
        import soccer_keeper_long as k
        row = lambda name, pos, **s: dict(athlete=dict(displayName=name), starter=True, position=dict(abbreviation=pos), stats=[dict(name=a, value=b) for a, b in s.items()])
        def match(day, own, *keepers):
            return dict(header=dict(competitions=[dict(date=day, competitors=[dict(team=dict(id=1, displayName='A'), score='1', homeAway='home'), dict(team=dict(id=2, displayName='B'), score='2', homeAway='away')])]),
                        rosters=[dict(team=dict(id=1), roster=[*keepers, row('back', 'D', appearances=1, ownGoals=own)]), dict(team=dict(id=2), roster=[])])
        one = k.keepers([match('2026-09-01T15:00Z', 1, row('X', 'G', appearances=1, saves=3, goalsConceded=2))], str)['X']
        self.assertEqual((one['saves'], one['conceded'], one['games'][0]['day']), (3, 1, '2026-09-02'))
        two = k.keepers([match('2026-09-01T15:00Z', 1, row('X', 'G', appearances=1, saves=3, goalsConceded=1), row('Y', 'G', appearances=1, saves=0, goalsConceded=1))], str)
        self.assertEqual([two[n]['conceded'] for n in 'XY'], [1, 1])

    def test_words_and_length(self):
        talk = [s for s in self.doc['segments'] if s['kind'] == 'talk']
        self.assertFalse([s['text'] for s in talk if s['speaker'] == 3 and DIGITS.search(s['text'])])
        public = ' '.join(s['text'] for s in talk)+json.dumps(self.doc['panels'], ensure_ascii=False)+p.description(self.m)+p.title(self.m)
        self.assertNotIn('相手', public)
        self.assertNotIn('AI', public)
        self.assertIn('日本時間', public)
        self.assertLessEqual(len(p.title(self.m)), 48)
        self.assertTrue(210 <= p.estimate(self.doc) <= 300, p.estimate(self.doc))

    def test_replay_and_dots(self):
        import longform_v2_week as week
        shown = {k: q['v2'] for k, q in self.doc['panels'].items()}
        chart = shown['replay']
        self.assertEqual(sum(r['saves'] for r in chart['rows']), self.m['saves'])
        cues = week.cues(chart)
        self.assertEqual(len(cues), len(self.m['matches'])+1)
        # 負けなしの話をする前に、積み上げが終わる（話す速さの見積もり）。
        talk = [s for s in self.doc['segments'] if s.get('panel') == 'replay']
        self.assertLess(cues[-1][0], sum(len(s['text'])/7.5+.4 for s in talk[:3]))
        for key in ('dots_ask', 'dots'):
            v = shown[key]
            (x0, x1, _), (y0, y1, _) = v['x']['range'], v['y']['range']
            self.assertTrue(all(x0 <= q['x'] <= x1 and y0 <= q['y'] <= y1 for q in v['players']))
            self.assertEqual(sum(q.get('on', False) for q in v['players']), 1)

    def test_changed_text_is_stopped_and_every_screen_draws(self):
        import sanity_internal
        import render_soccer_weekly as render
        self.assertEqual(sanity_internal.check([self.doc]), [])
        render.preflight(self.doc)
        wrong = copy.deepcopy(self.doc)
        wrong['segments'][3]['text'] += '99本です。'
        with self.assertRaisesRegex(ValueError, '不一致'):
            p.validate_document(wrong)

    def test_the_title_goes_to_the_same_record_and_playlist(self):
        import backfill_records
        import playlist_classification
        title = p.title(self.m)
        self.assertEqual(playlist_classification.classify(title), p.KIND)
        self.assertEqual(next(kind for kind, words in backfill_records.PATTERNS if re.search(words, title)), p.KIND)

    def test_publication_stays_before_the_next_match(self):
        with tempfile.TemporaryDirectory() as temp:
            doc, material = Path(temp)/'dialogue.json', Path(temp)/'material.json'
            p.save(doc, self.doc)
            p.save(material, self.m)
            now = datetime(2026, 12, 25, 12, tzinfo=p.JST)
            with patch.dict(os.environ, {p.SWITCH: 'on'}):
                for when, ok in (('2026-12-26T15:00:00+09:00', True), ('2026-12-26T22:00:00+09:00', False), ('2026-12-25T11:00:00+09:00', False)):
                    args = SimpleNamespace(narration=doc, games=material, force=False, video_date=self.m['day'], publish_at=when)
                    if ok:
                        p.validate_upload(args, now)
                    else:
                        with self.assertRaisesRegex(ValueError, '予約'):
                            p.validate_upload(args, now)


class YearLongTests(unittest.TestCase):
    """1年の日本人ゴール（材料の view が year）。"""
    def setUp(self):
        self.m = p.load(p.DATA)['players']['japan-goals-2026']
        self.doc = p.dialogue(self.m)

    @staticmethod
    def game(goals, home=2, away=1):
        """goals は (側, 種類, 選手の番号)。側は 1 がホーム、2 がアウェー。"""
        sides = [dict(homeAway=w, score=str(s), team=dict(id=i, displayName=n)) for w, i, n, s in (('home', '1', 'SC Freiburg', home), ('away', '2', 'Werder Bremen', away))]
        return dict(header=dict(id='9', competitions=[dict(date='2026-12-31T19:30Z', competitors=sides)]),
                    keyEvents=[dict(scoringPlay=True, team=dict(id=t), type=dict(type=kind), clock=dict(displayValue="90'+4'"), participants=[dict(athlete=dict(id=who, displayName='Yuito Suzuki'))]) for t, kind, who in goals])

    def test_a_goal_is_worth_the_points_it_added(self):
        import soccer_year_long as y
        self.assertEqual([y.points(2, 1), y.points(1, 1), y.points(0, 1)], [3, 1, 0])
        f = y.facts(self.m)
        self.assertEqual(sum(q['goals'] for q in f['by_goals']), f['count'])
        for person in f['by_goals']:
            for x in person['matches']:
                self.assertEqual(x['worth'], y.points(*x['final'])-y.points(x['final'][0]-x['count'], x['final'][1]))
        self.assertEqual(f['people'], len(f['ranked'])+len(f['zero']))

    def test_goals_are_read_in_order_and_checked_against_the_score(self):
        import soccer_year_long as y
        names = {'Yuito Suzuki': '鈴木唯人'}
        rows = y.goals_of(self.game([('1', 'goal', '5'), ('2', 'goal---header', '7'), ('1', 'penalty---scored', '5')]), 'ブンデスリーガ', {'5'}, names, str)
        self.assertEqual([(r['before'], r['final'], r['how'], r['clock']) for r in rows], [([0, 0], [2, 1], '', '90+4'), ([1, 1], [2, 1], 'PK', '90+4')])
        self.assertEqual(rows[0]['day'], '2027-01-01')         # 日付は日本時間
        with self.assertRaisesRegex(ValueError, '結果と合いません'):
            y.goals_of(self.game([('1', 'goal', '5')]), '', {'5'}, names, str)
        with self.assertRaisesRegex(ValueError, '日本語名がありません'):
            y.goals_of(self.game([('1', 'goal', '5'), ('2', 'goal', '7'), ('1', 'goal', '5')]), '', {'5'}, {}, str)
        own = y.goals_of(self.game([('1', 'own-goal', '5'), ('2', 'goal', '7'), ('1', 'goal', '7')]), '', {'5'}, names, str)
        self.assertEqual(own, [])

    def test_wrong_material_is_stopped(self):
        for change in (lambda w: w['goals'].reverse(), lambda w: w['goals'][0].update(final=[0, 0]), lambda w: w['next'].update(day='2026-12-31'), lambda w: w.update(day='2026-08-01'),
                       lambda w: w.update(goals=[g for g in w['goals'] if g['name'] == '鈴木唯人'])):
            wrong = copy.deepcopy(self.m)
            change(wrong)
            with self.assertRaises(ValueError):
                p.validate_material(wrong)

    def test_the_answer_stays_hidden_until_its_card(self):
        import soccer_year_long as y
        f, order = y.facts(self.m), list(self.doc['panels'])
        first, second = f['tiers'][0][0]['name'], f['tiers'][1][0]['name']
        ask = self.doc['panels']['rank_ask']['v2']
        self.assertEqual(ask['hidden'], len(f['tiers'][0])+len(f['tiers'][1]))
        for key in order[order.index('weight'):order.index('second')+1]:
            view = {k: v for k, v in self.doc['panels'][key]['v2'].items() if not (key == 'rank_ask' and k == 'rows')}
            self.assertNotIn(first, json.dumps(view, ensure_ascii=False))
            if key != 'second':
                self.assertNotIn(second, json.dumps(view, ensure_ascii=False))
        said = [s for s in self.doc['segments'] if s['speaker'] == 3]
        for s in said:
            self.assertIsNone(re.search(r'[0-9]+(?:点|得点|位|試合)', s['text']), s['text'])

    def test_every_screen_draws_and_the_race_ends_on_the_total(self):
        import longform_v2_week as week
        for panel in self.doc['panels'].values():
            stage = week.stage(panel['v2'])
            for at in (0, 1.5, 5, 99):
                self.assertEqual(stage.at(at).size, stage.size)
        race = self.doc['panels']['race']['v2']
        self.assertEqual(sum(len(r['days']) for r in race['rows']), len(self.m['goals']))
        for row in race['rows']:
            self.assertIsNotNone(week.flag_club(row['club']), row['club'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
