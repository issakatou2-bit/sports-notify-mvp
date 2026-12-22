"""架空の試合の地（12/22）。服だけがクラブの色になり、元の赤紫・水色と切れ目が残らないことを確かめる。"""
import os
import unittest

import numpy as np

import longform_v2_week as week
import match_ground as ground
import soccer_weekly_long as weekly


class Ground(unittest.TestCase):
    def test_material_for_both_shapes(self):
        self.assertGreaterEqual(len(ground.shots('tall')), 2)
        self.assertGreaterEqual(len(ground.shots('wide')), 2)

    def test_only_the_shirts_change(self):
        for name in ground.shots('tall')+ground.shots('wide'):
            base = ground.frame(name, 3, (0, 0, 0), (0, 0, 0))
            red = ground.frame(name, 3, (220, 20, 30), (0, 0, 0))
            moved = np.abs(red-base).max(axis=2) > 40
            self.assertGreater(moved.mean(), .002, name)      # 主役の服が画面に出ている
            self.assertLess(moved.mean(), .30, name)          # 芝や客席まで塗っていない
            r, g, b = base[..., 0], base[..., 1], base[..., 2]
            left = (np.minimum(r, b)-g > 60).mean()+(np.minimum(g, b)-r > 60).mean()
            self.assertLess(left, .004, name)                 # 元の服の色が残っていない

    def test_loop_has_no_jump(self):
        for name in ground.shots('tall')+ground.shots('wide'):
            turn = (len(ground._load(name)[0])-1)/ground.FPS/ground.SPEED-ground.JOIN
            step = [np.abs(ground.frame(name, t+1/30, (200, 0, 0), (0, 0, 200))-ground.frame(name, t, (200, 0, 0), (0, 0, 200))).mean()
                    for t in (turn-1/60, 2.0, 5.0)]
            self.assertLess(step[0], max(step[1:])*2+1.5, name)

    def test_text_stays_readable(self):
        """地の明るさの上限。白い文字の後ろが明るくなりすぎない（縦の上半分と横の全体）。"""
        white = (245, 245, 245)
        for shot in range(4):
            tall = np.asarray(ground.plate(4, white, white, (1080, 1920), shot).convert('L'))
            wide = np.asarray(ground.plate(4, white, white, (1920, 1080), shot).convert('L'))
            self.assertLess(np.percentile(tall[200:1000], 99), 150)
            self.assertLess(np.percentile(wide, 99), 100)     # 白い字との明るさの比は約6倍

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


class Kits(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main(argv=[__file__])
