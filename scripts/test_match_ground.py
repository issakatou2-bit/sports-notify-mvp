"""架空の試合の地（12/22）。服だけがクラブの色になり、元の赤紫・水色と切れ目が残らないことを確かめる。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import unittest.mock

import numpy as np

import longform_v2_week as week
import match_ground as ground
import soccer_weekly_long as weekly


def every():
    return [name for sport in ('soccer', 'mlb') for shape in ('tall', 'wide') for name in ground.shots(shape, sport)]


BACKS = tuple(f'back/tall_{n}' for n in ('cheer', 'dribble', 'lookup', 'spot', 'sprint', 'sub', 'tunnel', 'walk'))
PLAIN = ('tall_keeper',)          # 服を塗り替えない場面
WIDE_CLOTH = dict(tall_crowd=.60, tall_huddle=.75)      # 服が画面の大半を占める場面


class Ground(unittest.TestCase):
    def test_material_for_both_shapes(self):
        for sport in ('soccer', 'mlb'):
            for shape in ('tall', 'wide'):
                least = 1 if (sport, shape) == ('mlb', 'wide') else 7      # 野球の横長はまだどの動画にも使っていない
                self.assertGreaterEqual(len(ground.shots(shape, sport)), least, (sport, shape))
        self.assertFalse(set(ground.shots('tall')) & set(ground.shots('tall', 'mlb')))

    def test_only_the_shirts_change(self):
        for name in every():
            if name in PLAIN:
                np.testing.assert_allclose(ground.frame(name, 3, (0, 0, 0), (0, 0, 0)), ground.frame(name, 3, (220, 20, 30), (0, 0, 200)), atol=6)      # 圧縮の誤差だけ
                continue
            base = ground.frame(name, 3, (0, 0, 0), (0, 0, 0))
            red = ground.frame(name, 3, (220, 20, 30), (0, 0, 0))
            moved = np.abs(red-base).max(axis=2) > 40
            if name != 'tall_stadium':                        # 引きの絵は選手が点の大きさ
                self.assertGreater(moved.mean(), .002, name)  # 主役の服が画面に出ている
            self.assertLess(moved.mean(), WIDE_CLOTH.get(name, .30), name)          # 芝や客席まで塗っていない
            r, g, b = base[..., 0], base[..., 1], base[..., 2]
            left = (np.minimum(r, b)-g > 60).mean()+(np.minimum(g, b)-r > 60).mean()
            self.assertLess(left, .004, name)                 # 元の服の色が残っていない

    def test_baseball_pants_stay_white(self):
        """野球の後ろ姿は上着だけがチームの色。裾から下（ベンチの場面は靴下の手前まで）は白いまま。"""
        for name, top, bottom in (('mlb/tall_dugout', .60, .74), ('mlb/tall_bullpen', .70, .99), ('mlb/tall_onway', .72, .99)):
            for seconds in (1, 6, 12):
                h = ground.SIZES['tall'][1]
                black, red = (ground.frame(name, seconds, c, (0, 0, 0))[int(top*h):int(bottom*h), 90:] for c in ((0, 0, 0), (220, 20, 30)))
                self.assertLess((np.abs(red-black).max(axis=2) > 40).mean(), .004, (name, seconds))

    def test_next_scene_has_no_jump(self):
        for shape, sport in (('tall', 'soccer'), ('wide', 'soccer'), ('tall', 'mlb'), ('wide', 'mlb')):
            names = ground.order(shape, sport)
            for turn in (ground.TURN, 2*ground.TURN):      # 切り替わる1コマの変化が、すぐ前後のコマの動きと同じくらいか
                step = [np.abs(ground.frame(names, t+1/30, (200, 0, 0), (0, 0, 200))-ground.frame(names, t, (200, 0, 0), (0, 0, 200))).mean()
                        for t in (turn-1/60, turn-.1, turn+.1)]
                self.assertLess(step[0], max(step[1:])*1.5+.8, (shape, sport, step))

    def test_a_scene_does_not_come_back_in_one_short(self):
        """12/23 本人「さっきも見たなってなっちゃいかねない」。60秒のショートで、時間でも画面の切り替えでも同じ場面を出さない。"""
        count = len(ground.shots('tall'))
        self.assertGreaterEqual(count, 8)
        for cuts in (0, 3):      # 1場面を通す回と、3回切り替わる回
            seen = []
            for k in range(60*10):
                scene = ground.scene_at(k/10, k*(cuts+1)//600, count)[::2]
                if not seen or seen[-1] != scene:
                    seen.append(scene)
            self.assertEqual(len(seen), len(set(seen)))
        self.assertNotEqual(ground.scene_at(0, 0, count)[2], ground.scene_at(0, count, count)[2])      # 二巡目は左右を返す

    def test_the_first_scene_follows_the_story(self):
        self.addCleanup(ground.episode, {})
        for title, sport, play in (('鈴木彩艶がセーブ46回', 'soccer', ('save', 'keeper')), ('上田綺世が決勝ゴール', 'soccer', ('joy', 'crowd')),
                                   ('ウォルナーが25本塁打', 'mlb', 'homer')):
            ground.episode(dict(title=title))
            self.assertTrue(ground.order('tall', sport)[0].endswith(play), title)
        ground.episode(dict(title='上田綺世のゴールも敗れる'))
        self.assertFalse([n for n in ground.order('tall') if n.endswith(ground.HAPPY)])      # 負けた回に喜ぶ場面を出さない
        for title, play in (('田中碧がPKを決めた', 'spot'), ('町野修斗は途中出場', 'sub')):      # 番号つきの後ろ姿も、話に合う場面が出やすい
            first = []
            for k in range(40):
                ground.episode(dict(title=title, date=str(k), topic_summary=dict(number='20')))
                first.append(ground.order('tall')[0])
            self.assertGreater(first.count(f'back/tall_{play}'), 12)
            self.assertGreater(len(set(first)), 3)
        for k in range(40):
            ground.episode(dict(title='上田綺世のゴールも敗れる', date=str(k), topic_summary=dict(number='20')))
            self.assertNotEqual(ground.order('tall')[0], 'back/tall_cheer')
        plays = set()
        for title in 'あいうえおかきくけこ':
            ground.episode(dict(title=title))
            self.assertEqual(ground.order('tall'), ground.order('tall'))
            plays.add(ground.order('tall')[0])
        self.assertGreater(len(plays), 3)                 # 動画ごとに違う場面から始まる

    def test_the_number_rides_on_the_back(self):
        """背番号が分かる回だけ、番号つきの後ろ姿から始まる。番号は服の上に出て、大きな数字の下・字幕の帯の上（1080x1920 で 655〜990）に収まる。"""
        self.addCleanup(ground.episode, {})
        doc = dict(title='堂安律が受けたファウル', topic_summary=dict(number='20'))
        ground.episode({**doc, 'topic_summary': {}})
        self.assertFalse(any(n.startswith('back/') for n in ground.order('tall')))
        ground.episode(doc)
        self.assertIn(ground.order('tall')[0], BACKS)
        picked = set()
        for k in range(40):                     # 後ろ姿も動画ごとに替わる
            ground.episode({**doc, 'date': str(k)})
            picked.add(ground.order('tall')[0])
        self.assertEqual(picked, set(BACKS))
        self.assertEqual(len(set(ground.order('tall'))), len(ground.shots('tall'))+1)
        self.assertFalse(any(n.startswith('back/') for n in ground.order('wide')+ground.order('tall', 'mlb')))
        for name in BACKS:
            for shirt, bright in (((200, 20, 30), True), ((240, 242, 246), False)):
                for t in (0, 6, 12):
                    ground.EPISODE['number'] = ''
                    plain = ground.frame(name, t, shirt, (0, 0, 200))
                    ground.EPISODE['number'] = '20'
                    change = (ground.frame(name, t, shirt, (0, 0, 200))-plain).mean(axis=2)
                    y, x = np.nonzero(np.abs(change) > 40)
                    self.assertGreater(len(x), 1200)
                    self.assertEqual(change[y, x].mean() > 0, bright)      # 濃い服は白い番号、白い服は濃い番号
                    self.assertGreater(y.min()/640, (635 if name.endswith('_cheer') else 655)/1920)
                    self.assertLess(y.max()/640, 990/1920)
                    # 交代を待つ場面だけは、ピッチを見せるために選手が左に立つ。
                    self.assertAlmostEqual((x.min()+x.max())/2/360, .5, delta=.32 if name.endswith('_sub') else .07)

    def test_text_stays_readable(self):
        """地の明るさの上限。白い文字の後ろが明るくなりすぎない（縦の上半分と横の全体）。"""
        white = (245, 245, 245)
        for shot, sport in ((shot, sport) for shot in range(4) for sport in ('soccer', 'mlb')):
            tall = np.asarray(ground.plate(4, white, white, (1080, 1920), shot, sport=sport).convert('L'))
            wide = np.asarray(ground.plate(4, white, white, (1920, 1080), shot, sport=sport).convert('L'))
            self.assertLess(np.percentile(tall[200:1000], 99), 150)
            self.assertLess(np.percentile(wide, 99), 106)     # 白い字との明るさの比は約5倍

    def test_falls_back_without_material(self):
        home, ground.HOME = ground.HOME, ground.HOME/'none'
        try:
            self.assertIsNone(ground.plate(1, (1, 2, 3), (3, 2, 1), (1080, 1920)))
        finally:
            ground.HOME = home


class Declared(unittest.TestCase):
    def test_only_videos_with_the_ground_are_declared(self):
        self.assertTrue(ground.used(dict(program='soccer_shots_story')))
        self.assertTrue(ground.used(dict(panels={'a': dict(ground=dict(clubs=['リバプール'], shot=0))})))
        for doc in ({}, dict(program='other'), dict(panels={'a': dict(v2={})}), dict(panels=[])):
            self.assertFalse(ground.used(doc))
        os.environ['COLLESPO_SHORT_GROUND'] = 'off'
        try:
            self.assertFalse(ground.used(dict(program='soccer_preview_story')))
        finally:
            del os.environ['COLLESPO_SHORT_GROUND']


PROBE = """
import numpy as np
import review_render_v3 as r3
import soccer_readable as sr
import soccer_v5_cards as cards
clubs = {'リバプール': dict(team_en='Liverpool', name_jp='リバプール', abbr='LIV', primary='#c8102e', secondary='#ffffff')}
r3.set_program_clock(4)
plain = cards.canvas(0, {})
assert not plain.info['v5_ground'] and np.abs(np.asarray(plain)-np.asarray(cards.canvas(0, {}))).max() == 0
im = cards.canvas(0, clubs)
assert im.info['v5_ground'] and im.size == (1080, 1920)
# 札を詰める処理が比べる地は、いま敷いた地と同じ（ずれると背景ごと札として動く）
same = np.asarray(cards.backdrop(im.info)).astype(int)[300:]-np.asarray(im).astype(int)[300:]
assert np.abs(same).max() == 0
# 札が横から入る間も、後ろの試合は動かない
s = sr.Screen(clubs, .1); s.panel(700, 1000)
body = s.im.copy(); s.im.info['readable_zones'] = dict(body=[72, 330, 930, 1080])
out = np.asarray(s._slide_v2(body, 3).convert('RGB')).astype(int)
ground = np.asarray(cards.backdrop(s.im.info)).astype(int)
assert np.abs(out[400:690]-ground[400:690]).max() <= 1
assert np.abs(out[720:980]-ground[720:980]).max() > 5
"""


class Shorts(unittest.TestCase):
    def test_shared_canvas_uses_the_ground(self):
        env = {**os.environ, 'COLLESPO_STYLE': 'v2', 'COLLESPO_SHORT_LOOK': 'v4', 'COLLESPO_SOCCER_LOOK': 'v6', 'PYTHONUTF8': '1'}
        env.pop('COLLESPO_SHORT_GROUND', None)
        done = subprocess.run([sys.executable, '-c', PROBE], cwd=Path(__file__).resolve().parent, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_declared_for_every_short_on_the_canvas(self):
        self.assertTrue(ground.used({}, ground.soccer_short('daily', 'soccer')))
        self.assertTrue(ground.used({}, ground.soccer_short('soccer_race', 'soccer')))
        for kind, sport in (('daily', 'mlb'), ('soccer_national_long', 'soccer'), ('mlb_market_topic', 'soccer'), ('asset', 'soccer')):
            self.assertFalse(ground.used({}, ground.soccer_short(kind, sport)), kind)
        self.assertFalse(ground.used(dict(program='long_highlight'), True))
        for program in ground.MLB_SHORTS:                 # 野球の話題も野球の試合を敷くので申告する（12/23）
            self.assertTrue(ground.used(dict(program=program)), program)

    def test_kits_are_told_apart(self):
        red = dict(primary='#dc0000', secondary='#ffffff')
        self.assertEqual(ground.kits_of({'a': red, 'b': red}), ((220, 0, 0), (255, 255, 255)))
        self.assertEqual(ground.kits_of({'a': dict(primary=None)})[0], (240, 242, 246))
        self.assertEqual(ground.kits_of({'日本': {}, 'b': red}), ((0, 46, 122), (220, 0, 0)))


class Dress(unittest.TestCase):
    """12/23 本人「色的に実在する感じにできてる？」。後ろ姿の短パン・靴下・縞をクラブのホームの服にする。"""
    def setUp(self):
        self.was = dict(ground.EPISODE)
        ground.EPISODE['number'] = '17'

    def tearDown(self):
        ground.EPISODE.update(self.was)

    def test_the_table_covers_every_club(self):
        clubs = [c for v in json.loads((Path(__file__).resolve().parent.parent/'data/club_colors.json').read_text(encoding='utf-8'))['leagues'].values() for c in v['clubs']]
        self.assertEqual({c['team_en'] for c in clubs}, set(ground._dresses()))
        for c in clubs:
            one = ground.dress(c['name_jp'], c['primary'])
            self.assertEqual(len(one), 3)
            self.assertTrue(all(0 <= a < b <= 1 for a, b in one.bands), c['team_en'])
            self.assertEqual(bool(one.bands), one.other is not None)
        self.assertIsNone(ground.dress('知らないクラブ'))

    def test_shorts_socks_and_stripes_take_their_own_colour(self):
        one = ground.Kit((250, 250, 250))
        one.shorts, one.socks, one.other, one.bands = (200, 0, 0), (0, 0, 220), (0, 160, 0), ((.1, .3),)
        for name, at in ((n, k) for n in BACKS for k in (0, 40, 80, 120, 150)):       # 場面の切り替えが始まる前まで
            im = ground.frame(name, at/ground.FPS/ground.SPEED, one, (40, 40, 40))
            cx, _, tall = ground._track(name)[at]
            half = int(.62*tall*640)             # 選手の大きさに合わせる（胴の幅の内側）
            hem, _, *knees = ground._legs(name)[at]*640
            high, low = min(knees), max(knees)
            x = slice(int(cx*360)-half, int(cx*360)+half)
            red = lambda box, least=60: ((box[..., 0]-box[..., 1:].max(axis=2)) > least).mean()
            blue = lambda box: ((box[..., 2]-box[..., :2].max(axis=2)) > 60).mean()
            shorts, socks, shirt = im[int(hem)+8:int(high-.5*half), x], im[int(low+.7*half):int(low+1.5*half), x], im[int(hem-(2.6 if name.endswith('_cheer') else 1.6)*half):int(hem)-10, x]      # 丈の短い上着は、番号の上まで見る
            self.assertGreater(red(shorts, 25), .5, (name, at))      # 短パンの影の中も数える
            self.assertLess(red(socks), .02, (name, at))
            self.assertGreater(blue(socks), .2 if name.endswith('_dribble') else .3, (name, at))      # 蹴り足は横へ出る
            self.assertLess(blue(shorts), .02, (name, at))
            green = (shirt[..., 1]-np.maximum(shirt[..., 0], shirt[..., 2])) > 50
            self.assertGreater(green.mean(), .03 if name.endswith('_cheer') else .06, (name, at))
            # 正面から見て左の縞は、背中では右に出る
            self.assertGreater(green[:, half:].mean(), 5*green[:, :half].mean(), at)

    def test_two_kits_with_the_same_shirt_are_different(self):
        a, b = ground.Kit((1, 2, 3)), ground.Kit((1, 2, 3))
        b.shorts = (9, 9, 9)
        self.assertNotEqual(a, b)
        self.assertEqual(a, (1, 2, 3))
        self.assertEqual(ground.kits_of({'日本': {}, 'FC Barcelona': dict(primary='#061B55')})[0], (0, 46, 122))


class Shade(unittest.TestCase):
    def test_the_shadow_of_the_shirt_takes_the_club_colour(self):
        """12/23 水色の服の短パンと脇に、素材の赤紫が残っていた。"""
        for name in (*BACKS, 'tall_joy', 'tall_shoot', 'wide_joy'):
            im = ground.frame(name, 5, (143, 212, 246), (0, 0, 102))
            a = ground._layers(name, 5)[1]
            body = a > 30
            pink = np.minimum(im[..., 0], im[..., 2])-im[..., 1]
            self.assertLess((pink[body] > 12).mean(), .02, name)

    def test_the_crowd_is_left_alone(self):
        scene = np.full((60, 60, 3), (90, 40, 80), np.float32)
        kept, a = ground.shade(scene, np.zeros((60, 60), np.float32))
        self.assertTrue(np.array_equal(kept, scene))
        self.assertEqual(a.max(), 0)


class Baseball(unittest.TestCase):
    def test_kits_follow_the_story(self):
        doc = dict(title='ウォルナーが阪神へ', segments=[dict(text='ツインズで55本。', meta={})])
        story = ground.mlb_story(doc)
        self.assertEqual(list(story), ['阪神', 'ツインズ'])
        self.assertTrue(all(v['sport'] == 'mlb' for v in story.values()))
        self.assertEqual(ground.kits_of(story)[0], (255, 225, 0))
        self.assertEqual(list(ground.mlb_story(dict(doc, team_id=119)))[0], 'ドジャース')
        plain = ground.mlb_story(dict(title='新人王の記録'))              # 球団が出ない回は白の服
        self.assertEqual(ground.kits_of(plain)[0], (240, 242, 246))

    def test_closing_continues_the_same_match(self):
        ground.LAST.clear()
        self.assertIsNone(ground.closing(3))                              # 地を敷かない動画の締めは今までどおり
        ground.LAST.update(one=(255, 225, 0), two=(0, 43, 92), shot=0, sport='mlb', tone=(255, 225, 0))
        try:
            end = ground.closing(3)
            body = ground.plate(3, (255, 225, 0), (0, 43, 92), (1080, 1920), 0, sport='mlb')
            self.assertEqual(end.size, (1080, 1920))
            self.assertLess(np.asarray(end.convert('L')).mean(), np.asarray(body.convert('L')).mean())
        finally:
            ground.LAST.clear()


class Kits(unittest.TestCase):
    def test_kits_come_from_the_story_not_the_whole_table(self):
        """12/23 全クラブの表をそのまま渡し、フライブルク対シュツットガルトの後ろがマンCの水色になった。"""
        import soccer_results_render as results
        import soccer_slots_v4 as slots
        import soccer_v5_cards as cards
        side = lambda en, jp: dict(name_en=en, name_jp=jp, abbr='X')
        game = dict(id='1', league='BL1', home=side('SC Freiburg', 'フライブルク'), away=side('VfB Stuttgart', 'シュツットガルト'))
        star = dict(name='選手', status='starter', goals=1, assists=0, event_id='1', side='away')
        clubs = results.resolve_clubs(dict(games=[game], players=[star]))
        self.assertEqual([c['team_en'] for _, c in ground.fixture(clubs).values()], ['VfB Stuttgart', 'SC Freiburg'])
        self.assertEqual(ground.kits_of(clubs), ((252, 252, 252), (253, 0, 0)))
        rows = [dict(position=n, team_en=t, points=30-n) for n, t in ((3, 'A'), (4, 'B'), (5, 'C'), (6, 'D'))]
        comp = dict(lines=[dict(at=4, inside=rows[:2], outside=rows[2:])])
        self.assertEqual(slots.race_pair(({'position': 5, 'club_jp': 'C'}, {'line': 4}, ''), comp)[:2], ['C', 'B'])
        self.assertEqual(set(slots.race_pair(None, comp)[:2]), {'B', 'C'})
        # 色が空の回（ゴール速報・クラブ話題）は表から引く。国の代表は引かない。
        self.assertEqual(cards._coloured('フライブルク', 'Freiburg', None, None, 'ブンデスリーガ')['primary'], '#FD0000')
        self.assertIsNone(cards._coloured('日本', '日本', None, None, '親善試合')['primary'])

    def test_similar_shirts_are_told_apart(self):
        for one, two in (('リバプール', 'アーセナル'), ('フライブルク', None), ('フライブルク', ''), ('レアル・マドリード', 'トッテナム')):
            a, b = week.kit_colors(one, two)
            self.assertGreaterEqual(sum(abs(x-y) for x, y in zip(a, b)), 150, (one, two))

    def test_each_chapter_gets_its_clubs(self):
        panels = {'a': dict(v2=dict(kind='cover')), 'b': dict(v2=dict(club='リバプール')), 'c': dict(v2=dict(kind='list', rows=[]))}
        segments = [dict(chapter=c, panel=p) for c, p in (('頭', 'a'), ('試合', 'b'), ('次', 'c'))]
        weekly.set_grounds(panels, segments)
        self.assertNotIn('ground', panels['a'])
        self.assertEqual(panels['b']['ground'], dict(clubs=['リバプール'], shot=1))
        self.assertEqual(panels['c']['ground'], dict(clubs=['リバプール'], shot=2))

    def test_quiz_does_not_hint_the_answer(self):
        panels = {'a': dict(v2=dict(club='リバプール')), 'q': dict(v2=dict(layout='week_quiz', club='フライブルク')), 'r': dict(v2=dict(club='フライブルク'))}
        weekly.set_grounds(panels, [dict(chapter=c, panel=p) for c, p in (('試合', 'a'), ('シュート', 'q'), ('シュート', 'r'))])
        self.assertEqual([panels[k]['ground']['clubs'] for k in 'aqr'], [['リバプール'], ['リバプール'], ['フライブルク']])

    def test_can_be_switched_off(self):
        panel = dict(ground=dict(clubs=['リバプール'], shot=0))
        on = np.asarray(week.match(panel, 2).convert('RGB')).astype(int)
        os.environ['COLLESPO_LONG_GROUND'] = 'off'
        try:
            off = np.asarray(week.match(panel, 2).convert('RGB')).astype(int)
        finally:
            del os.environ['COLLESPO_LONG_GROUND']
        self.assertGreater(np.abs(on-off).mean(), 2)
        self.assertTrue((off == np.asarray(week.background(2).convert('RGB'))).all())


class ClubFootage(unittest.TestCase):
    """本物の服の架空の選手の映像は、その球団が主役の回だけ、表紙にならない場面に出す。"""

    def setUp(self):
        self.addCleanup(ground.STORY.clear)
        self.addCleanup(ground.EPISODE.update, dict(ground.EPISODE))

    def play(self, title, **more):
        doc = dict(title=title, segments=[], **more)
        ground.STORY.clear(); ground.STORY.update(ground.mlb_story(doc)); ground.episode(doc)
        return ground.order('tall', 'mlb')

    def test_only_the_hero_club(self):
        self.assertEqual([n for n in self.play('ドジャースの本塁打') if n.startswith('club/')], ['club/tall_lad_trot'])
        self.assertEqual({n for n in self.play('ホワイトソックスの本塁打') if n.startswith('club/')}, {'club/tall_cws_bat', 'club/tall_cws_trot'})
        self.assertFalse([n for n in self.play('カブスがドジャースに勝利') if n.startswith('club/')])
        self.assertFalse([n for n in ground.order('wide', 'mlb') if n.startswith('club/')])

    def test_never_on_the_cover(self):
        for i in range(30):
            names = self.play(f'ホワイトソックスの記録 {i}')
            self.assertEqual([i for i, n in enumerate(names) if n.startswith('club/')], [1, 3])
        # 表紙は1.6秒のコマ。最初の場面は13秒続く。
        self.assertGreater(ground.TURN-ground.JOIN, 1.6)

    def test_letters_are_not_mirrored(self):
        name = 'club/tall_lad_trot'
        a, b = (ground._layers(name, 3, flip)[0] for flip in (False, True))
        self.assertTrue((a == b).all())
        self.assertFalse(any(p.any() for p in ground._layers(name, 3)[1:]))

    def test_player_leads_to_his_club(self):
        table = {'大谷翔平': 'ドジャース', '村上宗隆': 'ホワイトソックス'}
        with unittest.mock.patch.object(ground, '_teams_of_players', return_value=table):
            self.assertEqual(list(ground.mlb_story(dict(title='大谷翔平は何試合投げる？')))[0], 'ドジャース')
            self.assertEqual(list(ground.mlb_story(dict(title='村上宗隆と大谷翔平'))), ['ホワイトソックス', 'ドジャース'])
            # 題に球団があれば、選手の前の所属より先に使う。
            self.assertEqual(list(ground.mlb_story(dict(title='大谷翔平 カブスと契約'))), ['カブス'])
        self.assertEqual(ground._teams_of_players().get('存在しない選手'), None)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
