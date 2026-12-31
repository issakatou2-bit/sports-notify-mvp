"""長編の途中のコマを実際に描く。音声・通信を使わない。"""
import os
import unittest
from unittest.mock import patch

from PIL import Image

import fact_motion as fm
import longform_v2_week as week
import story_motion as motion
import story_panels as panels


class StoryMotion(unittest.TestCase):
    def test_quantity(self):
        for value in ('1999', '2026年', '10位', '1', '9.9', '85回2/3', '0〜166回', '3/31', '.377'):
            self.assertEqual(panels.quantity(value, .3), value)
        self.assertEqual(panels.quantity('約20点', 0), '約8点')
        self.assertEqual(panels.quantity('24.0%', 0), '9.6%')
        st = week.stage(dict(layout='week_story', title='投球回', chart='big', _follow=True,
                             data=[['投手', '67.2', '登板']]))
        self.assertFalse(st.numbers)
        self.assertTrue(st.underline)
        self.assertEqual(fm.spoken('千賀と今井達也', [('千賀滉大','6.02'), ('今井達也','5.99')]), fm.SEVERAL)

    def test_counts_and_light(self):
        view = dict(layout='week_story', title='比較', chart='bars', data=[['今永', '35'], ['菅野', '33']])
        def paint(clock):
            im = Image.new('RGB', (week.W, week.H))
            motion.paint(im, view, dict(reveal=3, pages=[(3,'菅野は33本。'), (5,'今永は35本。')]), clock)
            return im
        self.assertTrue(paint(2).info['fact_waiting'])
        mid = paint(3.1)
        self.assertEqual(mid.info['fact_values'], ['35', '33'])
        self.assertEqual(mid.info['fact_spotlight'], 1)
        self.assertNotEqual(mid.tobytes(), paint(4).tobytes())
        self.assertEqual(paint(5.4).info['fact_spotlight'], 0)
        self.assertEqual(paint(6).tobytes(), paint(9).tobytes())

    def test_hides_only_when_asking_blind(self):
        for text, expected in (('そもそも、どうしてこんなに長くかかったのだ？', True), ('日本代表の左も気になるのだ。夏は誰が出ていたのだ？', True),
                               ('最初のほうにゼロが並んでるのだ。これ、全部無失点なのだ？', False), ('山本のほうがずっと長く投げてるのだ。割合はどうして今井が大きいのだ？', False),
                               ('すごいのだ！', False)):
            self.assertEqual(motion.hides(text), expected, text)
        def row(name, start, speaker, text):
            return dict(panel=dict(v2=views[name]), seg=dict(text=text, speaker=speaker, kind='talk'), start=start, dur=3, chapter_start=False)
        views = {n: dict(layout='week_story', title=n, chart='pair', data=[['今永','35本',''],['菅野','33本','']]) for n in 'ab'}
        rows = [row('a', 0, 3, 'どっちが多いのだ？'), row('a', 3, 2, '今永よ。'), row('b', 6, 3, '来年は何本なのだ？'), row('b', 9, 2, '計算では35本よ。')]
        motion.plan(rows)
        self.assertEqual([r['panel']['_story']['reveal'] for r in rows], [0, 0, 9, 9])

    def test_months_break_and_ambiguity(self):
        v = dict(layout='week_story', title='比較', chart='months',
                 data=[['3月','4月','5月'],['村上','3','休','2'],['岡本','2','5','3']])
        st = week.stage(dict(v, _follow=True))
        self.assertIsNone(st.series[0][2][-1][0])
        self.assertEqual(fm.spoken('村上と岡本', motion.subjects(v)), fm.SEVERAL)
        self.assertIsNone(fm.active(4, motion.subjects(v), [(1,'村上'),(3,None),(3,'どうかな')]))

    def test_off_pixels(self):
        from longform_render_v3 import timeline
        v = dict(layout='week_story', title='比較', chart='pair', data=[['今永','35本','通算'],['菅野','33本','通算']])
        card = dict(v2=v)
        seg = dict(panel='a', kind='talk', text='何本？', speaker=3)
        def frame(panel):
            return week.render(.8, seg, '', panel, chapters=[], progress=0, panel_t=.8, chapter_t=.8, clock=.8)
        with patch.dict(os.environ, COLLESPO_FACT_MOTION='off'):
            actual = timeline([(seg, 3)], {'a':card})[0]['panel']
            self.assertEqual(frame(actual).tobytes(), frame(card).tobytes())

    def test_columns_games_and_players(self):
        cols = dict(chart='table', data=[['出塁率','長打率'],['.377','.512']])
        self.assertEqual(fm.spoken('長打率', motion.subjects(cols)), 1)
        games = dict(chart='games', data=[['6/17','4'],['7/3','3']])
        self.assertEqual(fm.spoken('6月17日の4点', motion.subjects(games)), 0)
        self.assertEqual(fm.spoken('最後の登板', motion.subjects(games)), 1)
        for layout in ('week_matches','week_rates','week_bars'):
            panel = dict(v2=dict(layout=layout))
            page = dict(panel=panel, seg=dict(text='今永', speaker=2), start=0, dur=3)
            motion.plan([page])
            self.assertIn('_player_pages', page['panel'])
            self.assertNotIn('_story', page['panel'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
