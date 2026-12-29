import unittest
from unittest import mock

from PIL import Image

import fact_motion as fm

ROWS = [('投げた回の差', '89回'), ('大谷翔平', '85回2/3'), ('ナ・リーグ受賞者', '174回2/3')]


class Spoken(unittest.TestCase):
    def test_number_beats_name_and_partial_number_is_not_a_hit(self):
        self.assertEqual(fm.spoken('大谷との差は89回。', ROWS), 0)
        self.assertIsNone(fm.spoken('189回を投げた。', ROWS))
        self.assertEqual(fm.spoken('大谷はけがで7月3日が最後の登板。', ROWS), 1)

    def test_ambiguous_or_unrelated_line_picks_nothing(self):
        self.assertIsNone(fm.spoken('おおっ、すごいのだ！', ROWS))
        self.assertEqual(fm.spoken('どちらも5本。', [('甲', '5本'), ('乙', '5本')]), fm.SEVERAL)

    def test_two_rows_side_by_side_release_the_light(self):
        rows = [('8月と9月の三振', '92個'), ('7月', '.258'), ('8月', '.147'), ('9月', '.167')]
        pages = [(0, '三振が2か月で92個。'), (2, '7月の.258から8月は.147に下がったわ。')]
        self.assertEqual([fm.active(t, rows, pages) for t in (1, 3)], [0, None])

    def test_longer_value_owns_the_shared_number(self):
        rows = [('5月までの本塁打', '20本'), ('5月まで', '57試合で20本'), ('7月から', '70試合で15本')]
        self.assertEqual(fm.spoken('5月までは57試合で20本。', rows), 1)
        self.assertEqual(fm.spoken('70試合で15本だったの。', rows), 2)

    def test_decimal_is_not_cut(self):
        self.assertIsNone(fm.spoken('防御率は2.5。', [('甲', '2')]))
        self.assertEqual(fm.spoken('防御率は2.5。', [('甲', '2'), ('乙', '2.5')]), 1)

    def test_row_is_held_until_next_row_is_named(self):
        pages = [(0, '差は89回。'), (2, 'おおっ。'), (4, '大谷翔平は、')]
        self.assertEqual([fm.active(t, ROWS, pages) for t in (-.1, 1, 3, 4.1)], [None, 0, 0, 1])

    def test_change_is_a_fade(self):
        pages = [(0, '差は89回。'), (4, '大谷翔平は、')]
        keep, mark = fm.weights(4.12, ROWS, pages)
        self.assertTrue(0 < mark[0] < 1 and 0 < mark[1] < 1)
        self.assertEqual(fm.weights(6, ROWS, pages), ([0, 1, 0], [0, 1, 0]))
        self.assertEqual(fm.weights(-1, ROWS, pages), ([1, 1, 1], [0, 0, 0]))


class Grow(unittest.TestCase):
    def test_grows_once_and_answer_is_complete(self):
        self.assertEqual(fm.grow(0), 0)
        self.assertEqual(fm.grow(1.0), 1)
        values = [fm.grow(i / 30) for i in range(31)]
        self.assertEqual(values, sorted(values))

    def test_count_keeps_places_and_skips_labels(self):
        self.assertEqual(fm.counted('89', '回', 1), '89')
        self.assertEqual(fm.counted('12.50', '', .5), '8.75')
        self.assertEqual(fm.counted('20', '本', 0), '8')
        for value, unit in (('2026', '年'), ('5', '本'), ('10', '位'), ('85回2/3', '')):
            self.assertEqual(fm.counted(value, unit, .5), value)

    def test_same_card_does_not_grow_twice(self):
        card = lambda head: dict(meta=dict(head=head, rows=[['甲', '5本']], big=None))
        segments = [card('一'), card('一'), card('一'), card('一'), card('二')]
        self.assertEqual([fm.repeated(segments, i) for i in range(5)], [False, False, True, True, False])

    def test_off_switch(self):
        with mock.patch.dict('os.environ', COLLESPO_FACT_MOTION='off'):
            self.assertEqual(fm.grow(0), 1)
            im = Image.new('RGB', (100, 100), (50, 60, 70)); before = im.tobytes()
            fm.spotlight(im, ROWS[:1], [(0, 0, 100, 100)], (255, 255, 0))
            self.assertEqual(im.tobytes(), before)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
