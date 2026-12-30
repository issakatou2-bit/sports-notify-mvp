import unittest

import long_link
from upload_youtube import with_art_credit


class ArtCredit(unittest.TestCase):
    def test_portrait_credit_follows_the_voice_credit_once(self):
        text = '説明\n音声: VOICEVOX:ずんだもん・四国めたん\n#Shorts'
        made = with_art_credit(text)
        self.assertEqual(made, '説明\n音声: VOICEVOX:ずんだもん・四国めたん\n立ち絵: 坂本アヒル\n#Shorts')
        self.assertEqual(with_art_credit(made), made)
        self.assertEqual(with_art_credit('音声: VOICEVOX:雨衣'), '音声: VOICEVOX:雨衣')

    def test_two_rows_become_bars_only_when_length_means_something(self):
        self.assertEqual(long_link.comparable([('全試合', '71.9%'), ('3失点未満', '78.4%')]), [71.9, 78.4])
        self.assertEqual(long_link.comparable([('平均なら', 10), ('実際', 15)]), [10, 15])
        for rows in ([('A', '3位'), ('B', '5位')], [('A', '3本'), ('B', '40%')], [('A', 1), ('B', 2), ('C', 3)], [('A', 0), ('B', 0)]):
            self.assertIsNone(long_link.comparable(rows))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
