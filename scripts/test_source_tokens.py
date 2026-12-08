"""出典の帯で、名前の中の「・」（ラ・リーガ）を折り返さない。"""
import unittest

from PIL import Image, ImageDraw

import review_render_v3 as r3
import short_cast


class SourceTokens(unittest.TestCase):
    def test_name_dot_is_kept(self):
        tokens = short_cast._source_tokens('VOICEVOX:ずんだもん・四国めたん / ESPN・ラ・リーガ公式')
        self.assertIn('ラ・リーガ公式', tokens)
        self.assertIn('VOICEVOX:ずんだもん・', tokens)
        self.assertIn('ESPN・', tokens)

    def test_media_dot_still_breaks(self):
        tokens = short_cast._source_tokens('アルジャジーラ・ウィキペディア・デ・ヨング')
        self.assertEqual(tokens, ['アルジャジーラ・', 'ウィキペディア・', 'デ・ヨング'])

    def test_betis_strip_keeps_la_liga(self):
        text = 'VOICEVOX:ずんだもん・四国めたん / ESPN・ラ・リーガ公式　立ち絵: 坂本アヒル'
        draw = ImageDraw.Draw(Image.new('RGB', (10, 10)))
        width = short_cast.SOURCE_RIGHT - short_cast.SOURCE_X
        for initial, lines in ((23, 1), (23, 4), (21, 5)):
            rows, _ = r3._lines(draw, text, initial, width, lines, 19, tokens=short_cast._source_tokens)
            if ''.join(''.join(rows).split()) == ''.join(text.split()):
                break
        self.assertTrue(any('ラ・リーガ' in row for row in rows), rows)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
