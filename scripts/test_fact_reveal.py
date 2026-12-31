"""答えの時刻と字幕の分割。音声作成・通信なし。"""
import os
import unittest
from unittest.mock import patch

import fact_motion as fm
import longform_render_v3 as longform
import longform_v2_week as week


class Reveal(unittest.TestCase):
    def test_question(self):
        meta = dict(rows=[['打者', '57試合で20本'], ['出典', '公式']], big=dict(value='35'))
        for word in ('誰', 'どの', 'どちら', 'どっち', 'どこ', '何'):
            self.assertTrue(fm.asks_identity(word+'なのだ？'))
        self.assertFalse(fm.asks_identity('そんなになのだ！'))
        self.assertTrue(fm.waiting('120本？', meta))
        self.assertFalse(fm.waiting('20本なのだ！', meta))
        self.assertFalse(fm.waiting('35本？', meta))

    def test_answer_and_door(self):
        cards = {k: dict(v2=dict(layout='week_story', chart='bars', title=k,
                                 data=[['菅野', '1.92'], ['今永', '1.81']])) for k in 'oab'}
        def page(key, line, who, seconds):
            return dict(text=line, speaker=who, chapter=key, panel=key, duration=seconds), seconds
        # 冒頭の札は問いかけでも最初から見せ、2枚目からは答えまで伏せる。
        pages = [page('o', '誰？', 3, 2), page('a', '誰？', 3, 2), page('a', '今永', 2, 3),
                 page('b', '菅野が1.92本、今永が1.81本。', 2, 4)]
        rows = longform.timeline(pages, cards)
        o, a, b = [rows[i]['panel']['_story'] for i in (0, 1, 3)]
        self.assertEqual(o['reveal'], 0)
        self.assertEqual(a['reveal'], 4)
        self.assertEqual(a['door'][0] + week.WIPE, b['reveal'])
        self.assertEqual(b['pages'][1][0], 7)
        self.assertEqual(b['pages'][2][0], 9)
        self.assertNotIn('_story', cards['a'])
        with patch.dict(os.environ, COLLESPO_FACT_MOTION='off'):
            old = longform.timeline(pages, cards)
            self.assertNotIn('_story', old[0]['panel'])
            self.assertEqual([r['frames'] for r in old], [r['frames'] for r in rows])

    def test_multiple_columns(self):
        rows = [['今永', '3.77', '4.47'], ['菅野', '5.37', '5.39']]
        self.assertEqual(fm.spoken('今永のほう', rows), 0)
        self.assertEqual(fm.spoken('5.39', rows), 1)
        self.assertEqual(fm.spoken('4.47と5.39', rows), fm.SEVERAL)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
