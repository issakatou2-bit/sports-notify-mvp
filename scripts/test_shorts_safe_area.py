import unittest

from shorts_safe_area import problems


class ShortsSafeAreaTest(unittest.TestCase):
    def test_bounds_cover_text_cards_and_faces(self):
        safe = dict(role='caption', box=(0, 160, 930, 1440))
        high = dict(role='text', text='札', box=(50, 159, 150, 200))
        right = dict(role='card', box=(5, 200, 931, 230))
        low = dict(role='face', box=(5, 1400, 100, 1441))
        self.assertEqual([p['outside_shorts_safe_area'] for p in problems([safe, high, right, low])],
                         [high, right, low])

    def test_only_faces_memo_and_credit_may_go_below_the_line(self):
        # 12/30 本人「めたずんのクレジットは真下まで」「もっと下に下げつつ、タイトルに被る部分を胴体に」
        face = dict(role='face', box=(550, 1440, 657, 1550), corner_face=True)
        too_low = dict(role='face', box=(550, 1440, 657, 1571), corner_face=True)
        plain = dict(role='face', box=(550, 1440, 657, 1550))
        memo = dict(role='memo', text='メモ', box=(84, 1430, 400, 1560))
        credit = dict(role='source', text='音声', box=(72, 1890, 800, 1912), floor_credit=True)
        old_credit = dict(role='source', text='音声', box=(72, 1890, 800, 1912))
        caption = dict(role='caption', box=(64, 990, 930, 1474), corner_face=True)
        self.assertEqual([p['outside_shorts_safe_area'] for p in
                          problems([face, too_low, plain, memo, credit, old_credit, caption])],
                         [too_low, plain, old_credit, caption])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
