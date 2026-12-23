"""実材料の固定抜粋と窓境界・欠測・投稿条件。通信や音声生成はしない。"""
import copy
from datetime import datetime
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import soccer_weekly_long as w

FIXTURE = Path(__file__).parent/'fixtures/soccer_weekly_long.json'


class WeeklyTests(unittest.TestCase):
    def setUp(self):
        self.nights = json.loads(FIXTURE.read_text(encoding='utf8'))
        self.data = w.aggregate(self.nights, '2026-11-02')

    def test_window_edges_use_completion(self):
        source = self.nights[0]['games'][0]
        games = []
        for i, ended in enumerate(('2026-10-25T23:59:59Z', '2026-10-26T00:00:00Z',
                                   '2026-11-01T23:59:59Z', '2026-11-02T00:00:00Z')):
            g = copy.deepcopy(source)
            g['id'] = str(i)
            g['finished_utc'] = ended
            for p in g['players']:
                p['event_id'] = g['id']
            games.append(g)
        data = w.aggregate([dict(date_jst='2026-10-26', games=games)], '2026-11-02')
        self.assertEqual({g['id'] for g in data['games']}, {'1', '2'})
        self.assertEqual(w.nightly_days('2026-11-02'), [f'2026-10-{n}' for n in range(26, 32)]+['2026-11-01', '2026-11-02'])

    def test_duplicate_and_conflict(self):
        data = w.aggregate(self.nights+self.nights, '2026-11-02')
        self.assertEqual(data['players'], self.data['players'])
        wrong = copy.deepcopy(self.nights)
        wrong[0]['games'][0]['score']['home'] += 1
        with self.assertRaisesRegex(ValueError, '重複'):
            w.aggregate(self.nights+wrong, '2026-11-02')

    def test_sort_and_absent(self):
        self.assertEqual(self.data['players'][0]['name'], '坂元達裕')
        self.assertEqual(self.data['players'][-1]['name'], '遠藤航')
        kamada = next(p for p in self.data['players'] if p['name'] == '鎌田大地')
        self.assertEqual(len(kamada['matches']), 2)
        self.assertTrue(kamada['appeared'])
        doc = w.dialogue(self.data)
        self.assertIn('遠藤航', str(doc['panels']['absent']))
        self.assertEqual(sum(k.startswith('game_') for k in doc['panels']), sum(any(p['status'] != 'none' for p in g['players']) for g in self.data['games']))

    def test_less_than_three_distinct_appearances_skip(self):
        data = w.aggregate([self.nights[0]]*4, '2026-11-02')
        self.assertFalse(data['can_make'])
        self.assertIn('3人未満', data['reason'])
        self.assertEqual(w.dialogue(data)['segments'], [])

    def test_no_minutes_is_not_full_match(self):
        seko = next(p for p in self.data['players'] if p['name'] == '瀬古歩夢')
        text = w.appearance(seko['matches'][0])
        self.assertEqual(text, '先発')
        self.assertNotIn('フル', text)
        sugawara = next(p for p in self.data['players'] if p['name'] == '菅原由勢')
        self.assertIn('約90分出場', w.appearance(sugawara['matches'][0]))

    def test_title_and_no_results_headline(self):
        self.assertEqual(w.title(self.data), '【欧州サッカー】坂元達裕が1得点｜日本人選手の1週間（10/28〜11/2）')
        for p in self.data['players']:
            p['goals'] = p['assists'] = 0
        # 得点の無い週も先発した選手の名前を題に置く（11/30 本人「タイトルとかも改善して」）。
        self.assertEqual(w.title(self.data), '【欧州サッカー】坂元達裕・中村草太が先発｜日本人選手の1週間（10/28〜11/2）')
        for p in self.data['players']:
            for m in p['matches']:
                m['status'] = 'none'
        self.assertEqual(w.title(self.data), '【欧州サッカー】日本人選手の1週間（10/28〜11/2）')

    def test_single_goal_week_names_every_scorer(self):
        # 12/22：後藤の決勝点の週に、題が「坂元達裕が1得点」だけになった。
        for game in self.data['games']:
            for p in game['players']:
                p['goals'] = 0
        chosen = [p for p in self.data['players'] if p['matches'] and p['matches'][0]['status'] != 'none'][:3]
        for p in self.data['players']:
            p['goals'] = p['assists'] = 0
            for m in p['matches']:
                m['goals'] = m['assists'] = 0
        for p in chosen:
            p['goals'] = p['matches'][0]['goals'] = 1
            game = next(g for g in self.data['games'] if g['id'] == p['matches'][0]['event_id'])
            next(q for q in game['players'] if q['name'] == p['name'])['goals'] = 1
        self.assertEqual(sorted(w.scorers(self.data)), sorted(p['name'] for p in chosen))
        self.assertTrue(w.headline(self.data).endswith('がゴール'))
        self.assertEqual(w.cover(self.data)['head'][0], '日本人3人が')
        doc = w.dialogue(self.data)
        opening = [s['text'] for s in doc['segments'] if s['panel'] == 'opening']
        self.assertTrue(any(t.endswith('がゴールを決めたのだ！') and all(p['name'] in t for p in chosen) for t in opening))

    def test_late_entry_does_not_say_minutes(self):
        self.assertEqual(w.appearance(dict(status='substitute', minutes=3, minutes_approx=True, goals=1)), '終盤に途中出場、1得点')
        self.assertIn('約26分出場', w.appearance(dict(status='substitute', minutes=26, minutes_approx=True)))

    def test_script_and_cards_reject_invented_numbers(self):
        import sanity_internal
        doc = w.dialogue(self.data)
        self.assertEqual(sanity_internal.check([doc]), [])
        for section in ('segments', 'panels'):
            wrong = copy.deepcopy(doc)
            if section == 'segments':
                wrong['segments'][4]['text'] += '99得点です。'
            else:
                wrong['panels']['game_401879247']['rows'][0] += ' 99得点'
            with self.assertRaises(ValueError):
                w.validate_document(wrong)
            self.assertTrue(sanity_internal.check([wrong]))

    def test_context_missing_and_present(self):
        self.assertFalse(any('standing' in p or 'next' in p for p in self.data['players']))
        person = self.data['players'][0]
        ident = w.identity(person['club'])
        self.assertIsNotNone(ident)
        context = dict(tables={ident: dict(rank=7, competition='PL', as_of='2026-11-02T00:00:00Z')},
                       upcoming=[dict(home=person['club'], away='Liverpool', start_utc='2026-11-07T15:00:00Z', source='football-data.org')])
        data = w.aggregate(self.nights, '2026-11-02', context)
        self.assertEqual(data['players'][0]['standing']['rank'], 7)
        self.assertEqual(data['players'][0]['next']['date'], '2026-11-08')
        doc = w.dialogue(data)
        w.validate_document(doc)
        # 次戦は1枚にまとめる。「A 対 B」でホーム・アウェーを示唆しない。順位は比べるクラブが少ない日は出さない。
        notes = [s['text'] for s in doc['segments'] if s['panel'] == 'next' and s['speaker'] == 2]
        self.assertEqual(notes, ['11月8日に、コベントリーとリバプールが当たるわ。坂元達裕と遠藤航のクラブ同士なの。'])
        context['upcoming'][0]['away'] = 'Chelsea'
        chelsea = w.dialogue(w.aggregate(self.nights, '2026-11-02', context))
        self.assertIn('今週活躍した坂元達裕は、11月8日にチェルシーと対戦するわ。', [s['text'] for s in chelsea['segments']])
        self.assertEqual(doc['panels']['next']['v2']['rows'][0]['match'], 'コベントリー と リバプール')
        self.assertNotIn('ranks', doc['panels'])

    def rich(self):
        """順位と次の試合を、出場した全クラブに付けた週。"""
        clubs = {}
        for g in self.data['games']:
            if g['league'] in w.results.LEAGUES:
                for p in g['players']:
                    clubs.setdefault(p['club'], g['league'])
        tables = {w.identity(club): dict(rank=2+i*2, competition=code, as_of='2026-11-02T00:00:00Z')
                  for i, (club, code) in enumerate(sorted(clubs.items()))}
        names = sorted(clubs)
        upcoming = [dict(home=a, away=b, start_utc='2026-11-07T15:00:00Z', source='football-data.org')
                    for a, b in zip(names[::2], names[1::2])]
        return w.aggregate(self.nights, '2026-11-02', dict(tables=tables, upcoming=upcoming)), tables

    def test_next_match_names_a_rival_whose_club_did_not_play_this_week(self):
        """ヴィラの試合が月曜の締めの後だった週に、次の試合から鈴木彩艶が抜けた（12/23）。"""
        row = dict(name='田中碧', club='リーズ', goals=0, assists=0, next=dict(date='2026-12-26', opponent='アストンヴィラ'))
        data = dict(end='2026-12-21T09:00:00+09:00', players=[row])
        game = w.next_games(data)[0]
        self.assertEqual((game['people'], game['sides']), (['田中碧', '鈴木彩艶'], {'リーズ', 'アストンヴィラ'}))
        out = dict(name='鈴木彩艶', club='アストンヴィラ', goals=0, assists=0, injury_note='けがで離脱中')
        self.assertEqual(w.next_games(dict(data, players=[row, out]))[0]['people'], ['田中碧'])

    def test_ranks_and_next_match_between_japanese_clubs(self):
        data, tables = self.rich()
        doc = w.dialogue(data)
        w.validate_document(doc)
        columns = dict(doc['panels']['ranks']['v2']['columns'])
        ranks = sorted(t['rank'] for t in tables.values())
        self.assertEqual([r['rank'] for r in columns['上位']], ranks[:4])
        self.assertEqual([r['rank'] for r in columns['下位']], ranks[::-1][:4])
        for r in w.club_ranks(data):
            low = r['rank'] >= (18 if r['code'] in ('PL', 'PD', 'SA') else 17)
            shown = [c for c in columns['下位'] if c['club'] == r['club']]
            self.assertTrue(not shown or shown[0]['on'] == low)
        self.assertTrue(any('いま終わると降格する順位' in s['text'] for s in doc['segments']))
        rows = doc['panels']['next']['v2']['rows']
        self.assertTrue(rows and all(r['tag'] == '日本人対決' for r in rows))
        self.assertTrue(any('のクラブ同士なの' in s['text'] for s in doc['segments']))

    def test_every_new_screen_draws_and_long_text_stops(self):
        import longform_v2 as v2
        import longform_v2_week
        import render_soccer_weekly as render
        docs = [w.dialogue(self.rich()[0]), w.dialogue(self.data)]
        for doc in docs:
            render.preflight(doc)
            self.assertTrue(all(p['v2']['layout'] in longform_v2_week.LAYOUTS for p in doc['panels'].values()))
        self.assertEqual({p['v2']['layout'] for p in docs[0]['panels'].values()},
                         {'week_lead', 'week_teaser', 'week_quiz', 'week_hook', 'week_goal', 'week_games', 'week_bars', 'week_ranks', 'week_fixtures', 'week_people'})
        bad = copy.deepcopy(docs[1]['panels']['opening'])
        bad['v2']['rows'][0][0] *= 12
        with self.assertRaises(ValueError):
            v2.content(bad)

    def test_opening_starts_from_the_biggest_goal(self):
        doc = w.dialogue(self.data)
        game, hero, event, _ = w.highlight(self.data)
        first = [s for s in doc['segments'] if s['kind'] == 'talk'][:2]
        self.assertEqual([s['panel'] for s in first], ['lead', 'lead'])
        self.assertIn(hero['name']+'が'+event['label'], first[0]['text'])
        self.assertGreaterEqual(w.margin(game, hero), 0)
        # 得点の記録がそろわない週は、場面を作らずに人数から始める。
        for g in self.data['games']:
            g['goals_complete'] = False
        self.assertIsNone(w.highlight(self.data))
        self.assertNotIn('lead', w.dialogue(self.data)['panels'])

    def test_quiz_guess_is_wrong_and_does_not_show_the_answer(self):
        doc = w.dialogue(self.data)
        shots = w.shot_rows(self.data)
        best = {r['name'] for r in shots if r['value'] == shots[0]['value']}
        guess = next(s['text'] for s in doc['segments'] if s['panel'] == 'quiz' and s['speaker'] == 3)
        self.assertFalse(any(name in guess for name in best))
        self.assertTrue(any(r['name'] in guess for r in shots[:5]))
        self.assertFalse(any(ch.isdigit() for ch in str(doc['panels']['quiz']['v2'])))

    def test_busy_week_speaks_two_matches_per_page_and_shows_the_rest(self):
        with patch.object(w, 'FEW', 0):
            doc = w.dialogue(self.data)
        pages = {}
        for key, panel in doc['panels'].items():
            if panel['v2']['layout'] == 'week_games':
                pages.setdefault(tuple(g['id'] for g in panel['v2']['games']), []).append(panel['v2'])
        self.assertTrue(all(len(p) <= w.SPOKEN for p in pages.values()))
        shown = {i for page in pages for i in page} | {k[5:] for k, p in doc['panels'].items() if p['v2']['layout'] == 'week_goal'}
        played = {str(g['id']) for g in self.data['games'] if any(p['status'] != 'none' for p in g['players'])}
        self.assertEqual(shown, played)
        for page in pages.values():
            self.assertEqual([p['before'] for p in page], ['']+[p['focus'] for p in page[:-1]])

    def test_goal_story_follows_the_score(self):
        goals = [('home', '16', '日本太郎'), ('away', '48', None), ('home', '90+4', '日本次郎')]
        def game(score, complete=True):
            return dict(id='1', league='BL1', league_jp='ブンデスリーガ', finished_utc='2026-11-01T18:00:00Z', goals_complete=complete,
                        home=dict(name_jp='フライブルク'), away=dict(name_jp='シュツットガルト'), score=score,
                        goals=[dict(side=s, minute=m, scorer=n or 'X', japanese_goal=bool(n), japanese_assists=[], own_goal=False) for s, m, n in goals])
        people = [dict(name=n, club='フライブルク', side='home', goals=1, assists=0, status=st, minutes=mi)
                  for n, st, mi in (('日本太郎', 'starter', 90), ('日本次郎', 'substitute', 6))]
        cheer, lines = w.goal_story(game(dict(home=2, away=1)), people)
        self.assertEqual(cheer, '日本太郎と日本次郎が、同じ試合で決めたのだ！')
        self.assertIn('16分に日本太郎が先制点、後半追加時間4分に日本次郎が決勝点。フライブルクが2対1で勝ったわ。', lines[1])
        self.assertIn('日本次郎は、終盤に途中から出たばかり', lines[2])
        # 得点の記録がそろわない試合は、意味（決勝点など）を言わない。
        cheer, lines = w.goal_story(game(dict(home=2, away=1), False), people)
        self.assertNotIn('決勝点', cheer+''.join(lines))
        self.assertIn('日本太郎が1得点、日本次郎が1得点', lines[1])

    def test_shots_are_compared_only_when_everyone_has_them(self):
        self.assertIn('shots', w.dialogue(self.data)['panels'])
        person = next(p for p in self.data['players'] if any(m['status'] != 'none' for m in p['matches']))
        next(m for m in person['matches'] if m['status'] != 'none')['shots'] = None
        self.assertEqual(w.shot_rows(self.data), [])

    def test_cup_table_does_not_replace_domestic_rank(self):
        import soccer_result_context
        g = copy.deepcopy(self.nights[0]['games'][0])
        g['league'] = 'CL'
        def context(data, preview):
            code = preview['games'][0]['competition_code']
            if code in ('BL1', 'CL'):
                return {}, {'same': dict(rank=8 if code == 'BL1' else 20, competition=code)}, []
            return {}, {}, []
        with patch.object(soccer_result_context, 'after_context', side_effect=context):
            result = w.fetch_context([g])
        self.assertEqual(result['tables']['same']['rank'], 8)

    def test_collect_calls_existing_daily_for_boundary_night(self):
        with tempfile.TemporaryDirectory() as temp:
            calls = []
            def runner(cmd, check):
                calls.append(cmd)
                self.assertTrue(check)
                Path(cmd[-1]).write_text(json.dumps(dict(date_jst=cmd[-3], games=[])), encoding='utf8')
            with patch.object(w.results, 'validate_data') as validate:
                rows = w.collect('2026-11-02', temp, runner)
            self.assertEqual(len(rows), 8)
            self.assertEqual(validate.call_count, 8)
            self.assertTrue(all(Path(c[1]).name == 'soccer_results.py' for c in calls))
            self.assertEqual(calls[0][-3], '2026-10-26')

    def test_metadata_classification_and_week_key(self):
        import upload_youtube as upload
        import playlist_classification as pc
        import backfill_records as br
        doc = w.dialogue(self.data)
        meta = w.metadata(doc)
        self.assertNotIn('Shorts', str(meta))
        self.assertNotIn('MLB', str(meta))
        self.assertEqual(pc.classify(meta['snippet']['title']), 'soccer_weekly')
        self.assertEqual(br.kind_of(meta['snippet']['title']), 'soccer_weekly')
        self.assertIn('soccer_weekly', upload.LANDSCAPE_KINDS)
        self.assertIn('soccer_weekly', upload.DATED_KINDS)
        self.assertEqual(upload.material_date_key('soccer_weekly', 'soccer', self.data), '2026-11-02')
        with self.assertRaises(ValueError):
            upload.material_date_key('soccer_weekly', 'soccer', self.data, '2026-11-03')

    def test_upload_switch_date_and_time(self):
        with tempfile.TemporaryDirectory() as temp:
            doc = Path(temp)/'dialogue.json'
            material = Path(temp)/'material.json'
            w.save(doc, w.dialogue(self.data))
            w.save(material, self.data)
            args = SimpleNamespace(narration=doc, games=material, force=False, video_date='2026-11-02', publish_at='20:30')
            with patch.dict(os.environ, {w.SWITCH: 'off'}):
                with self.assertRaisesRegex(ValueError, '無効'):
                    w.validate_upload(args, datetime(2026, 11, 2, 10, tzinfo=w.JST))
            with patch.dict(os.environ, {w.SWITCH: 'on'}):
                w.validate_upload(args, datetime(2026, 11, 2, 10, tzinfo=w.JST))
                with self.assertRaisesRegex(ValueError, '締め前'):
                    w.validate_upload(args, datetime(2026, 11, 2, 8, tzinfo=w.JST))
                # 起動が遅れた週も出す（12/14 は22:56に始まり、出来た動画を捨てた）。
                w.validate_upload(args, datetime(2026, 11, 2, 23, 20, tzinfo=w.JST))
                w.validate_upload(args, datetime(2026, 11, 3, 12, tzinfo=w.JST))
                with self.assertRaisesRegex(ValueError, '2日'):
                    w.validate_upload(args, datetime(2026, 11, 4, 9, tzinfo=w.JST))
                args.publish_at = '12:00'
                with self.assertRaisesRegex(ValueError, '20:30'):
                    w.validate_upload(args, datetime(2026, 11, 2, 10, tzinfo=w.JST))

    def test_unknown_cup_opponent_does_not_stop_the_week(self):
        nights = copy.deepcopy(self.nights)
        game = nights[0]['games'][0]
        own = {p['side'] for p in game['players']}
        self.assertEqual(len(own), 1)
        other = ({'home', 'away'}-own).pop()
        game[other]['name_jp'] = 'Reus Unknown CF'
        with self.assertRaisesRegex(ValueError, '英字'):
            w.dialogue(w.aggregate(nights, '2026-11-02'))
        game['league'], game['league_jp'] = 'CDR', 'コパ・デル・レイ'
        data = w.aggregate(nights+nights, '2026-11-02')
        doc = w.dialogue(data)
        w.validate_document(doc)
        public = str(doc['panels'])+' '.join(s['text'] for s in doc['segments'])+w.description(data)
        self.assertIn(w.UNKNOWN_OPPONENT, public)
        self.assertNotIn('Reus', public)
        # 所属クラブが英字なら、カップ戦でも止める。
        game[own.pop()]['name_jp'] = 'Mystery FC'
        with self.assertRaisesRegex(ValueError, '英字'):
            w.dialogue(w.aggregate(nights, '2026-11-02'))

    def test_card_fits_all_text_with_bundled_font(self):
        from PIL import Image, ImageDraw
        import longform_render_v3 as v3
        import render_soccer_weekly as render
        doc = w.dialogue(self.data)
        for panel in doc['panels'].values():
            image = Image.new('RGBA', (v3.CARD_W, v3.CARD_BOTTOM-v3.CARD_Y))
            bottom = render.draw_panel(image, ImageDraw.Draw(image), panel, 8, {})
            self.assertLessEqual(bottom+20, v3.CARD_BOTTOM-v3.CARD_Y)

    def test_nine_am_keeps_kubo_and_current_week_boundary(self):
        self.assertIn('久保建英', [p['name'] for p in self.data['players']])
        self.assertEqual(w.current_week(datetime(2026, 11, 2, 8, 59, tzinfo=w.JST)), '2026-10-26')
        self.assertEqual(w.current_week(datetime(2026, 11, 2, 9, 0, tzinfo=w.JST)), '2026-11-02')

    def test_each_shared_match_is_introduced_once(self):
        doc = w.dialogue(self.data)
        for ident, names in (('401884749', ['宇野禅斗', '橋岡大樹', '町野修斗']),
                             ('401876421', ['中村草太', '瀬古歩夢', '水多海斗']),
                             ('401884752', ['堂安律', '小杉啓太']),
                             ('401878763', ['守田英正', '前田大然'])):
            rows = [s for s in doc['segments'] if s.get('event_id') == ident]
            self.assertEqual(sum('対' in s['text'] for s in rows), 1)
            game = next(g for g in self.data['games'] if g['id'] == ident)
            for p in game['players']:
                self.assertEqual(sum(p['name'] in s['text'] and s['speaker'] == 2 for s in rows), int(p['status'] != 'none'))
            for name in names:
                self.assertIn(name, str(doc['panels']['game_'+ident]))
        self.assertEqual([c['id'] for c in doc['chapters']], ['opening', 'results', 'shots', 'leagues'])
        # 1試合だけのリーグは1枚にまとめ、行にリーグ名を出す。
        mixed = [p['v2'] for p in doc['panels'].values() if p['v2'].get('title') == 'ラ・リーガ・セリエA・リーグ・アン']
        self.assertEqual(len(mixed), 3)
        self.assertTrue(all('　' in g['note'] for g in mixed[0]['games']))
        said = [s['text'] for s in doc['segments'] if s['speaker'] == 3]
        self.assertFalse(any(ch.isdigit() for s in said for ch in s))
        intros = [s['text'] for s in doc['segments'] if s.get('event_id') and s['speaker'] == 3]
        self.assertFalse(any('試合を確認するのだ' in t for t in intros))
        self.assertEqual(doc, w.dialogue(self.data))

    def test_zero_stats_omitted_and_only_one_extra_stat(self):
        doc = w.dialogue(self.data)
        public = ' '.join(s['text'] for s in doc['segments'])+str(doc['panels'])+w.description(self.data)
        self.assertNotIn('0得点', public)
        self.assertNotIn('0アシスト', public)
        text = w.appearance(dict(status='starter', yellow_cards=1, red_cards=1, shots=4, on_target=2, goals=0, assists=0))
        self.assertIn('警告1回', text)
        self.assertIn('退場1回', text)
        self.assertIn('枠内シュート2本', text)
        self.assertNotIn('シュート4本', text)
        self.assertIn('4セーブ', w.appearance(dict(status='starter', saves=4)))

    def test_english_club_names_stop_and_hamburg_is_shared(self):
        self.assertEqual(w.results.ne.club_name_jp('Hamburg SV'), 'ハンブルガーSV')
        doc = w.dialogue(self.data)
        self.assertIn('ハンブルガーSV', str(doc['panels']))
        self.assertNotIn('Hamburg', str(doc['panels']))
        # 表示名の表にある英字入りの日本語名は止めない（11/3 次戦の「マンチェスターU」で止まった）。
        w.check_public_names('次はマンチェスターU、その次はボルシアMGとハンブルガーSVです。')
        with self.assertRaisesRegex(ValueError, 'Manchester'):
            w.check_public_names('次はManchester United')
        # 表に英字だけで載せた名前（PSV 等）も止めない（11/9 15時の長編が「PSV」で止まった）。
        self.assertEqual(w.club_label('PSV'), 'PSV')
        w.check_public_names('佐野航大のPSVは、次はAZと当たります。')
        with self.assertRaisesRegex(ValueError, 'PSVX'):
            w.check_public_names('次はPSVXです。')
        bad = copy.deepcopy(self.nights)
        bad[0]['games'][0]['away']['name_jp'] = 'Mystery FC'
        with self.assertRaisesRegex(ValueError, '英字'):
            w.dialogue(w.aggregate(bad, '2026-11-02'))
        for field in ('title', 'panels', 'segments'):
            wrong = copy.deepcopy(doc)
            if field == 'title':
                wrong['title'] += ' Hamburg SV'
            elif field == 'segments':
                wrong['segments'][4]['text'] += 'Hamburg SV'
            else:
                wrong['panels']['opening']['rows'].append('Hamburg SV')
            with self.assertRaises(ValueError):
                w.validate_document(wrong)

    def test_injury_age_date_only_translation_and_missing_appearance(self):
        available = json.loads((FIXTURE.parent/'soccer_weekly_availability.json').read_text(encoding='utf8'))
        data = w.aggregate(self.nights, '2026-11-02', availability=available)
        mitoma = next(p for p in data['players'] if p['name'] == '三笘薫')
        self.assertFalse(mitoma['matches'])
        self.assertEqual(mitoma['injury_note'], 'けがで離脱中、11月22日に復帰見込み')
        self.assertNotIn('Hamstring', w.description(data))
        self.assertIn('三笘薫', str(w.dialogue(data)['panels']['absent']))
        w.validate_document(w.dialogue(data))
        available['updated_at'] = '2026-10-31T00:00:00Z'
        self.assertTrue(w.injury_notes(available, w.week_window('2026-11-02')[1]))
        available['updated_at'] = '2026-10-30T23:59:59Z'
        self.assertEqual(w.injury_notes(available, w.week_window('2026-11-02')[1]), {})
        available['updated_at'] = '2026-11-02T00:00:00Z'
        available['players']['三笘薫']['news'] = 'Hamstring injury - Expected back soon'
        self.assertEqual(w.injury_notes(available, w.week_window('2026-11-02')[1])['三笘薫']['note'], 'けがで離脱中')
        available['players']['三笘薫']['news'] = 'Suspended - Expected back 22 Nov'
        self.assertNotIn('三笘薫', w.injury_notes(available, w.week_window('2026-11-02')[1]))

    def test_chapters_only_from_matching_completed_video_timeline(self):
        from voice_manifest import sha256
        doc = w.dialogue(self.data)
        self.assertEqual(w.rendered_chapters(doc), [])
        self.assertNotIn('0:00 冒頭', w.metadata(doc)['snippet']['description'])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'render_timeline.json'
            video = Path(temp)/'collespo_longform.mp4'
            video.write_bytes(b'fixed test video identity')
            sources = [dict(line_id=i, text=s['text'], speaker=s['speaker']) for i, s in enumerate(doc['segments'], 1)]
            rows = [dict(start=i*11.25, source_line_ids=[i]) for i in range(1, len(doc['segments'])+1)]
            w.save(path, dict(video_sha256=sha256(video), source_lines=sources, lines=rows))
            chapters = w.rendered_chapters(doc, path)
            self.assertEqual(chapters[0], '0:00 冒頭')
            index = next(i for i, s in enumerate(doc['segments'], 1) if s.get('chapter') == 'leagues')
            seconds = int(index*11.25)
            self.assertIn(f'{seconds//60}:{seconds%60:02d} リーグ別', chapters)
            video.write_bytes(b'different video')
            with self.assertRaises(ValueError):
                w.rendered_chapters(doc, path)

    def test_existing_v3_calls_and_closing(self):
        import review_render_v3
        doc = w.dialogue(self.data)
        # 番組名の間も、冒頭は今週いちばんの場面、締めは次の案内を見せる。
        for pair, key in ((doc['segments'][:2], 'lead'), (doc['segments'][-2:], 'closing')):
            self.assertEqual([s['speaker'] for s in pair], [3, 2])
            self.assertEqual([s['text'] for s in pair], ['コレスポ', 'コレスポ'])
            self.assertTrue(all(s['panel'] == key for s in pair))
        self.assertEqual(doc['segments'][-3]['text'], review_render_v3.INSEASON_OUTRO_TEXT)

    def test_names_and_return_phrase_are_not_broken_on_cards(self):
        from PIL import Image, ImageDraw
        import longform_render_v3 as v3
        import render_soccer_weekly as render
        d = ImageDraw.Draw(Image.new('RGB', (1080, 600)))
        text = 'ボルシアMG 対 パーダーボルン'
        lines = render.wrap_row(d, text, v3.font(36), 400, ('ボルシアMG', 'パーダーボルン'))
        self.assertTrue(any('ボルシアMG' in row for row in lines))
        self.assertTrue(any('パーダーボルン' in row for row in lines))
        lines = render.wrap_row(d, '先発、1得点、警告1回、枠内シュート1本', v3.font(36), 400)
        self.assertTrue(any('枠内シュート1本' in row for row in lines))
        available = w.load(FIXTURE.parent/'soccer_weekly_availability.json')
        doc = w.dialogue(w.aggregate(self.nights, '2026-11-02', availability=available))
        panel = doc['panels']['absent']
        self.assertIn('\n11月22日に復帰見込み', str('\n'.join(panel['rows'])))
        render.preflight(doc)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
