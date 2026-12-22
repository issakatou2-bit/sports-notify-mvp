"""週まとめの画面：キャラの向き、動いて止まること、効果音の時刻。"""
import copy
import unittest
import unittest.mock

from PIL import Image, ImageChops

import characters
import longform_render_v3 as v3
import longform_v2 as v2
import longform_v2_week as week

GOAL = dict(layout='week_goal', title='12月21日　ブンデスリーガ', home=dict(name='フライブルク', score=2, on=True),
            away=dict(name='シュツットガルト', score=1, on=False),
            events=[dict(minute='16', side='home', on=True, who='鈴木唯人', label='先制点'),
                    dict(minute='48', side='away', on=False, who='シュツットガルトの得点', label=''),
                    dict(minute='90+4', side='home', on=True, who='後藤啓介', label='決勝点')])


def same(a, b):
    return ImageChops.difference(a.convert('RGB'), b.convert('RGB')).getbbox() is None


class WeekScreenTests(unittest.TestCase):
    def test_both_characters_look_at_the_center(self):
        # 12/22 本人「向きがおかしいです」。右に立つので、絵も左（画面の中央）を向く。
        for name, who in v2.WHO.items():
            self.assertEqual(characters.inward_facing(who, 'right'), 'left')
            want = characters.figure(who, 'base:mouth0', v2.PORTRAITS[name][0], 'right')
            self.assertTrue(same(v2.figure(name, 'base:mouth0', False), want), name)
            h = v3.PORTRAIT_PLACE[name][0]
            art = characters.figure(who, 'base', h*2, 'right')
            art = art.crop(art.getbbox())
            self.assertTrue(same(v3.standing(name), art.resize((max(1, round(art.width*h/art.height)), h), Image.LANCZOS)), name)

    def test_screen_moves_then_stays_still(self):
        st = week.stage(GOAL)
        self.assertFalse(same(st.at(.9), st.at(st.end)))
        self.assertTrue(same(st.at(st.end+.01), st.at(st.end+20)))
        self.assertLess(st.end, 4.5)

    def test_goal_sound_matches_the_moment_the_line_passes(self):
        times, _ = week.goal_times(GOAL)
        self.assertEqual(times, sorted(times))
        first = week.sounds(GOAL, 0, True)
        self.assertEqual([round(at-week.WIPE_HOLD, 3) for at, kind, *_ in first if kind == 'pop'], [round(t, 3) for t in times])
        self.assertEqual(week.sounds(GOAL, 30, False), [])

    def test_first_frame_is_not_empty_and_shared_wipe_is_not_added(self):
        from unittest.mock import patch
        import motion
        import video_common
        panel = dict(v2=GOAL)

        def frame(t, clock):
            return week.render(t, dict(kind='talk', speaker=2, text='ええ。'), '日本人選手の1週間', panel, chapters=None,
                               progress=.1, panel_t=t, chapter_t=t+9, clock=clock)
        self.assertFalse(same(frame(0, 0), frame(0, 40)))
        before = Image.new('RGB', (week.W, week.H), 'white').tobytes()
        with patch.object(motion, 'enabled', return_value=True):
            mixed = Image.frombytes('RGB', (week.W, week.H), video_common.crossfade(before, frame(.1, 40), 6, 7, (week.W, week.H)))
        # 前の画面が四角く残ったり、半透明で字幕に重なったりしない。
        self.assertEqual(mixed.getpixel((200, 1000)), frame(.1, 40).getpixel((200, 1000)))
        self.assertLess(abs(mixed.getpixel((1130, 160))[0]-mixed.getpixel((1140, 160))[0]), 12)

    def test_previous_screen_fades_out_inside_a_chapter(self):
        import video_common
        seg = dict(kind='talk', speaker=2, text='ええ。')
        white = Image.new('RGB', (week.W, week.H), 'white').tobytes()

        def cut(t, clock=40):
            im = week.render(t, seg, '日本人選手の1週間', dict(v2=GOAL), chapters=None, progress=.1, panel_t=t, chapter_t=t+9, clock=clock)
            return im, Image.frombytes('RGB', (week.W, week.H), video_common.crossfade(white, im, round(t*30), 8, (week.W, week.H)))
        levels = [sum(cut(t)[1].getpixel((700, 700))) for t in (0, .1, .3)]
        self.assertGreater(levels[0], levels[1])
        self.assertGreater(levels[1], levels[2])
        made, mixed = cut(.05)
        self.assertEqual(made.getpixel((100, 1040)), mixed.getpixel((100, 1040)))     # 字幕は重ねない
        made, mixed = cut(.3)
        self.assertEqual(made.tobytes(), mixed.tobytes())

    def test_previous_screen_stays_ahead_of_the_chapter_band(self):
        import video_common
        chapters = [dict(title='今週', start=0), dict(title='ゴール', start=9)]
        seg = dict(kind='talk', speaker=2, text='ええ。', chapter='ゴール')
        with unittest.mock.patch('longform_render_v3.chapter_index', return_value=1):
            def made(t):
                return week.render(t, seg, '日本人選手の1週間', dict(v2=GOAL), chapters=chapters, progress=.1, panel_t=t, chapter_t=t, clock=40)
            white = Image.new('RGB', (week.W, week.H), 'white').tobytes()

            def cut(t):
                return Image.frombytes('RGB', (week.W, week.H), video_common.crossfade(white, made(t), round(t*30), 8, (week.W, week.H)))
            self.assertEqual(cut(.03).getpixel((1880, 400)), (255, 255, 255))      # 帯の右は前の画面
            self.assertNotEqual(cut(.03).getpixel((200, 1000)), (255, 255, 255))    # 字幕は新しい画面
            self.assertEqual(cut(.4).tobytes(), made(.4).tobytes())

    def test_long_text_stops_in_the_new_cards(self):
        bad = copy.deepcopy(GOAL)
        bad['events'][0]['who'] *= 12
        with self.assertRaises(ValueError):
            week.stage(bad)

    def test_same_color_clubs_are_told_apart(self):
        self.assertEqual(week.club_color('辞書に無いクラブ'), week.NEUTRAL)
        self.assertNotEqual(week.club_color('フライブルク'), week.NEUTRAL)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
