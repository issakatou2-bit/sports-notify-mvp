"""本人が見つけた帯・小字・カード重複と、改ページの全件保持の回帰。"""
import copy
from collections import Counter
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT)]
os.environ.setdefault('COLLESPO_SHORT_LOOK','v4')
import preview_soccer_readability as preview
from preview_soccer_selected import saved_cases
import soccer_readable as layout
import soccer_look
import soccer_slots_v4 as slots
import soccer_results_render as results
import review_render_v3 as r3


class Readable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ,COLLESPO_SOCCER_LOOK='v5',COLLESPO_SHORT_LOOK='v4'):
            cls.cases=saved_cases()

    def setUp(self):
        env=patch.dict(os.environ,COLLESPO_SOCCER_LOOK='v6',COLLESPO_SHORT_LOOK='v4',
                       COLLESPO_MOTION='on',COLLESPO_SOLO_HOST='metan',COLLESPO_DUO='off')
        env.start();self.addCleanup(env.stop)
        self.addCleanup(r3.set_program_clock,None)
        self.addCleanup(r3.set_caption,'',0,0)

    def draw(self,case,seg,t=3):
        preview.caption(seg)
        return slots.frame(t,seg,case['plan']) if case.get('plan') else results.frame(t,seg,case['data'],case['clubs'])

    def test_all_saved_scenes_use_production_routes_without_changing_material(self):
        checked=0;failures=[]
        for case in self.cases:
            material=copy.deepcopy(case['data'])
            for seg in case['narration']['segments']:
                for t in (3,9):
                    try:im=self.draw(case,seg,t)
                    except ValueError as exc:
                        failures.append((case['key'],seg['kind'],t,str(exc)));continue
                    if not im.info.get('soccer_readable'):continue
                    self.assertNotIn('motion',im.info)
                    errors=layout.check_frame(im,case['clubs'])
                    if errors:failures.append((case['key'],seg['kind'],t,errors))
                    checked+=1
            self.assertEqual(case['data'],material)
        self.assertGreaterEqual(checked,20)
        self.assertFalse(failures,failures)

    def test_every_table_line_title_fits_the_opening(self):
        # 12/29「チャンピオンズリーグ　決勝トーナメント直行」が入らず、順位争いが丸ごと出なかった。
        # 大会名×境目の言葉の全部の組を、最初の1枚で描く。
        import cutline, notability_engine, short_renewal
        for code,name in notability_engine.SOCCER_COMPETITIONS.items():
            for _,label in cutline.lines_for(code):
                with self.subTest(code=code,label=label):
                    item=dict(context=f'{name}　{label}',subject='冨安健洋のアヤックス',value=3,unit='勝点')
                    drawn=short_renewal.hook_frame(3,item,{},dict(label='欧州サッカー　順位争い'))
                    words=[e['text'] for e in drawn.info['v3_layout']]
                    self.assertTrue(any(label in w for w in words),words)
                    self.assertTrue(any(name in w for w in words),words)

    def test_long_club_names_in_compare_header_fit_or_shorten(self):
        # 11/27 クラブ戦の話題が「クリスタル・パレス」で描画停止。長い名は縮め、入らなければ辞書の短い名。
        screen=layout.Screen({},3)
        image=screen.national_compare('シュートの比べ',[('シュート','12本','8本')],
                                      ['クリスタル・パレス','マンチェスター・ユナイテッド'],{})
        heads=[e for e in image.info['v3_layout'] if e['role']=='supplement' and e['text'] not in ('親善試合',)][:2]
        self.assertEqual([e['text'] for e in heads],['クリスタル・パレス','マンチェスターU'])
        self.assertLess(heads[0]['box'][2]+24,heads[1]['box'][0])

    def test_long_club_name_with_ranks_stays_on_one_line(self):
        # 11/25 の毎日の回で「アトレティコ・マド／リード」と折れた。順位つきの幅でも1行に収める。
        import soccer_v5_cards as c
        clubs=[dict(team_en='Atletico Madrid',name_jp='アトレティコ・マドリード',abbr='ATM'),
               dict(team_en='Viking FK',name_jp='バイキング',abbr='?')]
        width=layout.R-layout.L-56-170
        size=layout.fit_name_size(clubs,width)
        for club in clubs:
            name=c.club_display_names.display(club)
            bounds=c.measure(name,size)[2]
            self.assertEqual(len(c.lines(name,size,width-c.tag_width(club,bounds[3]-bounds[1])-16)),1,(name,size))

    def test_seven_people_remain_once_across_two_pages(self):
        case=next(c for c in self.cases if c['key']=='week')
        seg=next(s for s in case['narration']['segments'] if s['kind']=='jp_roster')
        frames=[self.draw(case,seg,t) for t in (3,9)]
        names=[r['name'] for im in frames for r in im.info['readable_rows']]
        self.assertEqual(Counter(names),Counter(r['name'] for r in seg['meta']['rows']))
        self.assertEqual([len(im.info['readable_rows']) for im in frames],[4,3])
        self.assertEqual(layout.minimum_seconds(seg),8)

    def test_goals_minutes_and_assists_are_all_retained(self):
        case=next(c for c in self.cases if c['key']=='goal')
        seg=next(s for s in case['narration']['segments'] if s['kind']=='result')
        frames=[self.draw(case,seg,t) for t in (3,9)]
        actual=[g for im in frames for g in im.info['soccer_goals']]
        self.assertCountEqual(actual,seg['meta']['goals'])
        self.assertEqual([g['minute'] for g in actual],['5','38','51','66','83'])
        body=''.join(e['text'] for im in frames for e in im.info['v3_layout'])
        self.assertIn('町野修斗',body);self.assertIn('宇野禅斗',body)
        self.assertNotIn('Ermedin Demirovic',body);self.assertNotIn('Joe Scally',body)
        self.assertIn('VFB',body);self.assertIn('BMG',body)
        self.assertNotIn('情報なし',body)
        self.assertEqual(layout.minimum_seconds(seg,case['data']),8)

    def test_goal_cards_align_minutes_despite_different_detail_counts(self):
        case=next(c for c in self.cases if c['key']=='goal')
        seg=next(s for s in case['narration']['segments'] if s['kind']=='result')
        for t in (3,9):
            im=self.draw(case,seg,t)
            cards=[e['box'] for e in im.info['v3_layout'] if e['role']=='card']
            minutes=[e['box'] for e in im.info['v3_layout']
                     if e['text'] in [g['minute']+'分' for g in im.info['soccer_goals']]]
            self.assertEqual(len(minutes),len(cards))
            self.assertEqual(len({minute[1]-card[1] for minute,card in zip(minutes,cards)}),1)

    def test_unknown_scorer_has_only_club_and_minute_and_stoppage_time_is_ordered(self):
        case=next(c for c in self.cases if c['key']=='goal')
        seg=copy.deepcopy(next(s for s in case['narration']['segments'] if s['kind']=='result'))
        base=seg['meta']['goals'][0]
        for missing in (None,'','得点者不明'):
            seg['meta']['goals']=[dict(base,minute=m,scorer=missing,japanese_goal=False,japanese_assists=[])
                                  for m in ('45+3','46','45+1','45')]
            frames=[self.draw(case,seg,t) for t in (3,9)]
            self.assertEqual([g['minute'] for im in frames for g in im.info['soccer_goals']],['45','45+1','45+3','46'])
            for im in frames:
                text=[e['text'] for e in im.info['v3_layout'] if e['role']=='text']
                self.assertNotIn('得点',text)
                self.assertFalse(any(x.startswith('アシスト：') or '不明' in x for x in text))
                self.assertFalse(layout.check_frame(im,case['clubs']))

    def test_preview_is_in_kickoff_order_and_standings_in_rank_order(self):
        case=next(c for c in self.cases if c['key']=='preview')
        seg=next(s for s in case['narration']['segments'] if s['kind']=='preview')
        im=self.draw(case,seg)
        self.assertEqual([x for x in im.info['semantic_items'] if ':' in x],['01:45','04:00','04:00','04:00'])
        case=next(c for c in self.cases if c['key']=='race')
        seg=copy.deepcopy(case['narration']['segments'][0])
        seg['meta']['shown']=list(reversed(seg['meta']['shown']))
        im=self.draw(case,seg)
        ranks=[r['position'] for r in im.info['readable_rows']]
        self.assertEqual(ranks,sorted(ranks))

    def test_rejects_shrunken_caption_and_empty_placeholders(self):
        case=self.cases[0];im=self.draw(case,case['narration']['segments'][0])
        self.assertFalse(layout.check_frame(im,case['clubs']))
        im.info['duo_caption']['box'][2]=682
        im.info['duo_caption']['font_size']=20
        layout.c.rec(im,'text',(100,400,200,450),'得点')
        errors=layout.check_frame(im,case['clubs'])
        self.assertTrue(any('narrow_caption' in e for e in errors))
        self.assertTrue(any('small_caption' in e for e in errors))
        self.assertTrue(any('empty_item' in e for e in errors))

    def test_large_score_is_one_pair(self):
        case=self.cases[0];seg=case['narration']['segments'][0]
        im=self.draw(case,seg)
        numbers=[e for e in im.info['v3_layout'] if e.get('v5_font')==246]
        self.assertEqual([e['text'] for e in numbers],['2-1'])

    def test_rejects_card_overlap_even_when_text_avoids_portrait(self):
        case=self.cases[0];im=self.draw(case,case['narration']['segments'][0])
        portrait = im.info['duo_layer'][0]
        x, y = portrait['ink'][:2] if portrait.get('corner') else portrait['at']
        layout.c.rec(im,'card',(x, y, x+20, y+20))
        self.assertTrue(any('presenter_overlap' in e for e in layout.check_frame(im,case['clubs'])))

    def test_rejects_small_support_text_and_empty_bottom_band(self):
        case=self.cases[0];im=self.draw(case,case['narration']['segments'][0])
        layout.c.text(im,100,1560,'試合',26,role='supplement')
        im.info['duo_caption']['box'][3]=1330
        errors=layout.check_frame(im,case['clubs'])
        self.assertTrue(any('small_text' in e for e in errors))
        key = 'caption_zone' if im.info.get('short_cast') else 'empty_below_caption'
        self.assertTrue(any(key in e for e in errors))

    def test_eight_standings_rows_are_paginated_and_keep_points(self):
        case=next(c for c in self.cases if c['key']=='race')
        seg=copy.deepcopy(case['narration']['segments'][0]);spec=seg['meta']
        spec['rows']=[dict(spec['rows'][0],position=i,points=8) for i in range(1,9)]
        spec['shown']=[(1,8)];spec['lines']=[]
        frames=[self.draw(case,seg,t) for t in (3,9)]
        self.assertEqual([r['position'] for im in frames for r in im.info['readable_rows']],list(range(1,9)))
        for im in frames:self.assertFalse(layout.check_frame(im,case['clubs']))

    def test_two_digit_points_fit_with_production_font(self):
        """勝点の欄（幅106）に、本番の字体（COLLESPO_STYLE=v2）で2桁の勝点が全部入る（11/24「29」が入らず順位争いが止まった）。"""
        import subprocess
        env=dict(os.environ,COLLESPO_STYLE='v2',PYTHONUTF8='1')
        code="import soccer_v5_cards as c;print(c.STYLE_V2,max(c.measure(str(n),80,True)[1] for n in range(10,100)))"
        out=subprocess.run([sys.executable,'-c',code],cwd=Path(__file__).resolve().parent,env=env,
                           capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(out.returncode,0,out.stderr)
        style,widest=out.stdout.split()
        self.assertEqual(style,'True');self.assertLessEqual(float(widest),106)
        case=next(c for c in self.cases if c['key']=='race')
        seg=copy.deepcopy(case['narration']['segments'][0]);spec=seg['meta']
        spec['rows']=[dict(spec['rows'][0],position=i,points=p) for i,p in enumerate((99,88,29,20),1)]
        spec['shown']=[(1,4)];spec['lines']=[]
        self.assertFalse(layout.check_frame(self.draw(case,seg,3),case['clubs']))

    def test_v5_is_unchanged_until_explicit_v6_and_transition_does_not_overwrite(self):
        case=self.cases[0];seg=case['narration']['segments'][0]
        with patch.dict(os.environ,COLLESPO_SOCCER_LOOK='v5'):
            self.assertFalse(soccer_look.readable());self.assertNotIn('soccer_readable',self.draw(case,seg).info)
        soccer_look.activate();self.assertEqual(os.environ['COLLESPO_SOCCER_LOOK'],'v6')
        im=self.draw(case,seg)
        self.assertEqual(soccer_look.transition(None,im,90),im.tobytes())

    def test_video_time_reserves_four_seconds_per_page(self):
        case=next(c for c in self.cases if c['key']=='week')
        seg=next(s for s in case['narration']['segments'] if s['kind']=='jp_roster')
        with patch.object(slots,'durations',return_value=[3.0]):
            self.assertEqual(slots.video_times([seg],[dict(duration=2)]),[8.0])


if __name__=='__main__':unittest.main(argv=[sys.argv[0]])
