"""先発の図と3Dの場面。通信しない。"""
import json
import shutil
import unittest

import story_long as story
import story_scenes as scenes


def boards(kind):
    out = []
    for m in story.load(story.DATA).values():
        for p in story.dialogue(m)['panels'].values():
            if p['v2']['chart'] == kind:
                out.append(p['v2'])
    return out


class SceneTests(unittest.TestCase):
    def test_lineup_needs_eleven_roles(self):
        rows = [[role, '選手', '先発'] for role in scenes.SPOTS]
        scenes.check('lineup', rows)
        for bad in (rows[1:], rows+[rows[0]], [r[:2] for r in rows]):
            with self.assertRaises(ValueError):
                scenes.check('lineup', bad)

    def test_film_counts_match(self):
        for v in boards('film'):
            scenes.check('film', v['data'])
            info = scenes.meta(v['data'][0][0])
            self.assertEqual(info['at'], sorted(info['at']))
            self.assertLess(info['at'][-1], info['frames']/info['fps'])
            self.assertIn('イメージ', v['data'][0][1])         # 記録に無い軌道を、記録に見せない
            for bad in (v['data'][:-1], [['ない映像', '注記']]+v['data'][1:], v['data'][:-1]+[['チーム', '控え']]):
                with self.assertRaises(ValueError):
                    scenes.check('film', bad)

    def test_lineup_moves_then_stops(self):
        import longform_v2_week as week
        for v in boards('lineup'):
            st = week.stage(v)
            early, late, end = (st.at(t).tobytes() for t in (1.0, st.end-.4, st.end))
            self.assertNotEqual(early, late)
            self.assertEqual(st.at(st.end+5).tobytes(), end)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg が無い')
    def test_film_plays(self):
        import longform_v2_week as week
        for v in boards('film'):
            st, info = week.stage(v), scenes.meta(v['data'][0][0])
            before, after = st.at(info['at'][0]-.2), st.at(info['at'][-1]+.6)
            self.assertNotEqual(before.tobytes(), after.tobytes())
            for at in info['at']:                       # 長いチーム名でも、全部の札が入る
                st.at(at+.5)
            spot = (week.X0+46, week.Y0+110+30)             # 全部飛ばした後は、札を外して全体を見せる
            self.assertEqual(st.at(.2+info['at'][-1]+1).getpixel(spot)[:3], (8, 18, 48))
            self.assertNotEqual(st.at(.2+info['at'][-1]+scenes.LAST_TAG+.3).getpixel(spot)[:3], (8, 18, 48))
            self.assertEqual(after.getpixel(((week.X0+week.X1)//2, week.Y1-200))[3], 255)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
