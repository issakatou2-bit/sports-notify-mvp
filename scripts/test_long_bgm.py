"""長編の曲を章ごとに替える（12/29）。通信なし、ffmpeg で曲を読む。"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sound_mix as sm


class LongBgm(unittest.TestCase):
    def test_a_usual_long_uses_three_songs_or_more(self):
        for starts, total in (([0, 28, 89, 153, 196, 223], 258), ([0, 40, 100, 170, 230], 300), ([0, 30, 90, 150], 240)):
            s = sm.long_sections(starts, total)
            self.assertGreaterEqual(len({x[0] for x in s}), 3, s)
            self.assertEqual((s[0][0], s[-1][0]), (sm.LONG_FRAME, sm.LONG_FRAME))

    def test_sections_cover_everything_and_change_on_a_chapter(self):
        starts = [0, 28, 89, 153, 196, 223]
        s = sm.long_sections(starts, 258)
        self.assertEqual((s[0][1], s[-1][2]), (0, 258))
        for a, b in zip(s, s[1:]):
            self.assertEqual(a[2], b[1])
            self.assertNotEqual(a[0], b[0])
            self.assertIn(b[1], starts)
        self.assertLessEqual(max(b - a for _, a, b in s), 70)      # 1曲が長く続きすぎない

    def test_a_short_video_keeps_one_song(self):
        self.assertEqual(sm.long_sections([0, 20], 50), [(sm.LONG_FRAME, 0.0, 50.0)])

    def test_every_song_exists_and_is_credited(self):
        for name in (sm.LONG_FRAME, *sm.LONG_MIDDLE):
            self.assertTrue(sm.bgm_path(name).is_file(), name)
            self.assertIn(name, sm.LYRIA_BGM)

    def test_songs_are_level_and_never_drop_out(self):
        n = 60 * sm.SR
        s = [('morning_tea', 0, 15), ('briefing', 15, 30), ('thinking', 30, 45), ('outlook', 45, 60)]
        x = sm.section_track(s, n)
        self.assertEqual(x.shape, (n, 2))
        level = [sm.loudness(samples=x[int((a + 2) * sm.SR):int((b - 2) * sm.SR)])['lufs'] for _, a, b in s]
        self.assertLess(max(level) - min(level), 4, level)
        for _, a, _b in s[1:]:                                    # 変わり目に無音の穴を作らない
            mid = x[int((a - .4) * sm.SR):int((a + .4) * sm.SR)]
            self.assertGreater(np.sqrt(np.mean(mid ** 2)), .01)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
