"""公式照合43人の表記ずれと、漢字→題・画面・読みの取り違えを検出する。"""
import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT)]
import notability_engine as ne
import name_reading_guard as readings
import soccer_results as results
import soccer_results_render as render
import soccer_voices as voices
import test_soccer_results as fixtures


class OfficialNames(unittest.TestCase):
    def test_entire_roster_matches_official_audit_and_dictionaries(self):
        audit=json.loads((ROOT/'data/soccer_player_names.json').read_text(encoding='utf8'))
        saved=json.loads((ROOT/'data/player_kana.json').read_text(encoding='utf8'))
        expected={p['name_en']:p for p in audit['players']}
        actual={p['name_en']:p for p in ne.JP_PLAYERS_SOCCER}
        self.assertEqual(set(expected),set(actual))
        self.assertEqual(len(expected),43)
        voice_names={p['name_en']:p['name_jp'] for p in voices.load_names()}
        for name,p in expected.items():
            with self.subTest(name=name):
                self.assertEqual(p['status'],'confirmed')
                self.assertTrue(p['source'].startswith('https://'))
                self.assertEqual(actual[name]['name_jp'],p['name_jp'])
                self.assertEqual(saved['reading_aliases'][name],p['name_jp'])
                self.assertEqual(voice_names[name],p['name_jp'])
                self.assertEqual(readings.player_reading(name),p['reading'])

    def test_every_player_in_the_shot_videos_has_a_reading(self):
        """読みの無い漢字の名前は、声が別の読みになる（12/31 藤田譲瑠チマが「ユズル」と読まれた）。"""
        import json, re
        from pathlib import Path
        import soccer_shots_data as shots
        kana=json.loads((Path(shots.__file__).resolve().parents[1]/'data/player_kana.json').read_text(encoding='utf-8'))['readings']
        names=[n for n in shots.japanese_names().values() if re.search('[一-龠]',n)]
        self.assertGreater(len(names),30)
        self.assertEqual([n for n in names if not kana.get(n)],[])
        self.assertIn('フジタジョエルチマ',ne.apply_readings('藤田譲瑠チマのブレーメン戦は2対1。'))
        self.assertIn('シオガイケント',ne.apply_readings('塩貝健人が決めた。'))

    def test_long_vowel_spelling_is_the_same_person(self):
        row=lambda name:{'athlete':{'displayName':name,'fullName':name,'firstName':name.split()[0],'lastName':name.split()[1]}}
        self.assertIsNotNone(results.resolve_player([row('Kou Itakura')],'Ko Itakura'))
        self.assertIsNone(results.resolve_player([row('Kaishu Sano')],'Kodai Sano'))
        self.assertIsNone(results.resolve_player([row('Sota Nakamura')],'Keito Nakamura'))
        self.assertIsNotNone(results.resolve_player([row('Keito Nakamura')],'Keito Nakamura'))

    def test_roster_check_finds_missing_and_moved_players(self):
        import check_soccer_roster as check
        roster=[p for p in ne.JP_PLAYERS_SOCCER if p['name_en']!='Keito Nakamura']
        found=[dict(name='Keito Nakamura',club='Lyon',games=10),dict(name='Kou Itakura',club='Borussia Mönchengladbach',games=8),
               dict(name='Kodai Sano',club='Mainz',games=1),dict(name='Kazunari Kita',club='Real Sociedad',games=0)]
        wrong,notes=check.compare(found,roster)
        self.assertEqual([w.split(':')[0] for w in wrong],['名簿に無い','所属が違う'])
        self.assertEqual(len(notes),1)
        self.assertEqual(check.compare(found[:2],ne.JP_PLAYERS_SOCCER),([],[]))

    def test_roster_check_stops_when_a_squad_is_empty(self):
        import check_soccer_roster as check
        squads={'1':[dict(displayName='Keito Nakamura',citizenship='Japan'),dict(displayName='Malick Fofana',citizenship='Japan')],'2':[dict(displayName='X',citizenship='France')]}
        teams=[dict(team=dict(id=i,displayName=n)) for i,n in (('1','Lyon'),('2','Lille'))]
        fetch=lambda url: dict(sports=[dict(leagues=[dict(teams=teams)])]) if url.endswith('/teams') else dict(athletes=squads[url.split('/')[-2]])
        self.assertEqual([p['club'] for p in check.japanese('fra.1',fetch)],['Lyon'])
        squads['2']=[]
        with self.assertRaisesRegex(ValueError,'Lille'):
            check.japanese('fra.1',fetch)
        teams.clear()
        with self.assertRaises(ValueError):
            check.japanese('fra.1',fetch)

    def test_zion_remains_zion_and_hirakawa_is_not_rei(self):
        self.assertEqual(readings.player_reading('鈴木彩艶'),'スズキザイオン')
        self.assertEqual(readings.player_reading('鈴木ザイオン'),'スズキザイオン')
        self.assertEqual(readings.player_reading('Yu Hirakawa'),'ヒラカワユウ')
        self.assertEqual(readings.player_reading('平川怜'),'ヒラカワレイ')
        zion=next(p for p in voices.load_names() if p['name_en']=='Zion Suzuki')
        self.assertEqual(voices.names_in('Zion saved us again',[zion]),['鈴木彩艶'])
        self.assertEqual(voices.names_in('鈴木ザイオンがセーブ',[zion]),['鈴木彩艶'])
        yu=next(p for p in voices.load_names() if p['name_en']=='Yu Hirakawa')
        self.assertFalse(voices.names_in('平川怜が出場',[yu]))

    def test_saved_api_to_official_title_description_narration_and_screen(self):
        data=fixtures.fixed('2026-09-19')
        person=next(p for p in data['players'] if p['name_en']=='Zion Suzuki')
        self.assertEqual(person['name'],'鈴木彩艶')
        # 本人を主役に選ぶ以外、出場区分・得点・試合結果は保存APIの実値。
        data=copy.deepcopy(data)
        data['players']=[person]
        data.pop('preview_followup',None)
        self.assertIn('鈴木彩艶',results.title(data))
        self.assertIn('鈴木彩艶','\n'.join(results.description_lines(data)))
        narr=render.narration(data)
        self.assertIn('鈴木彩艶',''.join(s['text'] for s in narr['segments']))
        for look in ('v4','v5','v6'):
            shown=[]
            with self.subTest(look=look),patch.object(render.r3,'LOOK','v4'),patch.dict(os.environ,COLLESPO_SOCCER_LOOK=look,COLLESPO_SHORT_LOOK='v4'):
                for seg in narr['segments']:
                    im=render.frame(3,seg,data)
                    shown.extend(str(r.get('text','')) for r in im.info.get('v3_layout',[]))
            self.assertIn('鈴木彩艶',''.join(shown))
            self.assertNotIn('鈴木ザイオン',''.join(shown))


if __name__=='__main__':unittest.main(argv=['test_soccer_official_names'])
