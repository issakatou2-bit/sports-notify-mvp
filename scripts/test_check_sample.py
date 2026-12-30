import unittest

import numpy as np

import check_sample


class CheckSampleTest(unittest.TestCase):
    def test_tone_echo_and_prediction(self):
        rows = [
            dict(speaker=2, text='勝点は28です。'),
            dict(speaker=3, text='勝点28なのですね。'),
            dict(speaker=3, text='並べて見えてきたのだ。'),
            dict(speaker=2, text='勝点差は2よ。'),
            dict(speaker=3, text='次で入れ替わるかもしれないのだ？'),
        ]
        self.assertEqual(len(check_sample.script_issues(rows)), 3)

    def test_geometry_rejects_face_overlap_outward_and_listener_motion(self):
        face = [30, 1200, 120, 1280]
        frame = dict(layout=[dict(role='face', box=face),
                             dict(role='caption', box=[0, 1300, 931, 1440]),
                             dict(role='symbol', box=[110, 1200, 140, 1230])],
                     portraits=[dict(who='zundamon', face=face, side='left', facing='left', dy=1)])
        self.assertEqual(len(check_sample.geometry_issues(frame, [1080, 1920])), 4)

    def test_chest_overlap_includes_source_number_and_subtitle_band(self):
        face = [120, 1250, 240, 1420]
        portrait = dict(who='zundamon', face=face, side='left', facing='right',
                        corner=True, ink=[32, 1142, 340, 1573],
                        box=[0, 1142, 390, 1920], floor=[110, 240])
        frame = dict(portraits=[portrait], layout=[
            dict(role='face', box=face),
            dict(role='source', text='出典：MLB公式（Stats API）', box=[325, 1215, 550, 1240]),
            dict(role='number', text='9', box=[310, 1160, 350, 1210]),
            dict(role='caption', text='', box=[64, 1100, 930, 1160]),
        ])
        issues = check_sample.geometry_issues(frame, [1080, 1920])
        self.assertEqual(len(issues), 3)
        self.assertTrue(all('重なる' in item for item in issues))

    def test_only_the_credit_under_the_face_may_cover_the_desk_presenters(self):
        """実況席の画面：顔より下の出典は重ねてよい。顔にかかる出典・ほかの字・隅の立ち絵は今までどおり止める。加藤さん 12/24。"""
        face = [64, 1296, 160, 1391]
        portrait = dict(who='zundamon', face=face, side='left', facing='right', ink=[14, 1220, 196, 1472], box=[14, 1220, 196, 1472])
        def issues(role, box, **more):
            frame = dict(portraits=[dict(portrait, **more)], layout=[dict(role='face', box=face, corner_face=True), dict(role=role, text='字', box=box)])
            return [i for i in check_sample.geometry_issues(frame, [1080, 1920]) if '重なる' in i]
        self.assertEqual(issues('source', [72, 1413, 750, 1436]), [])
        self.assertEqual(len(issues('source', [72, 1380, 750, 1403])), 1)
        self.assertEqual(len(issues('memo', [72, 1413, 750, 1436])), 1)
        self.assertEqual(len(issues('source', [72, 1413, 750, 1436], corner=True)), 1)

    def test_corner_rejects_floating_art_and_cropped_ticker(self):
        face = [120, 1250, 240, 1420]
        portrait = dict(who='zundamon', face=face, side='left', facing='right',
                        corner=True, ink=[32, 1142, 340, 1573],
                        box=[32, 1142, 340, 1573])
        frame = dict(portraits=[portrait], layout=[
            dict(role='face', box=face),
            dict(role='ticker', text='日本人選手 1位 村上宗隆', box=[350, 1345, 645, 1433]),
        ])
        issues = check_sample.geometry_issues(frame, [1080, 1920])
        self.assertEqual(len(issues), 2)
        self.assertTrue(any('下端' in issue for issue in issues))
        self.assertTrue(any('途中で切れる帯' in issue for issue in issues))

    def test_fixed_regions_reject_coherent_shake_but_allow_lighting_change(self):
        rng = np.random.default_rng(1)
        frame = rng.integers(0, 200, (480, 270)).astype('float32')
        self.assertTrue(check_sample.translation(frame, np.roll(frame, 2, axis=1)))
        self.assertFalse(check_sample.translation(frame, frame + 8))


    def test_two_presenters_sit_together_at_the_lower_right(self):
        """12/30 本人：右下にまとめる・頭のてっぺんをそろえる・ずんだもんを手前に若干被せる・題に重なる所は胴体。"""
        import os
        os.environ['COLLESPO_SHORT_LOOK'] = 'v4'
        from PIL import Image
        import cast_looks
        import characters
        import sample_evidence
        import short_cast
        import shorts_safe_area
        names = {cast_looks.SHORT.get(name, name) for table in (cast_looks.SPEAK, cast_looks.HEAR)
                 for moods in table.values() for names in moods.values() for name in names} | {cast_looks.SHORT.get(name, name) for name in cast_looks.OUTRO.values()}
        rest = {who: cast_looks.SHORT.get(name, name) for who, name in cast_looks.OUTRO.items()}
        self.assertFalse([name for name in names if name[0] == 'm' and cast_looks.LOOKS[name][3] != '基本'])   # 隠れる側の手は出さない
        for name in sorted(names):
            who = {'z': 'zundamon', 'm': 'metan'}[name[0]]
            im = Image.new('RGB', (1080, 1920))
            characters.desk_busts(im, who, 'あいう', .3, .3, 2.0, caption=dict(text='あいう', looks={**rest, who: name}))
            rows = {row['who']: row for row in sample_evidence.portraits(im.info)}
            with self.subTest(name):
                self.assertEqual({row['facing'] for row in rows.values()}, {'left'})
                for row in rows.values():
                    self.assertLessEqual(row['face'][3], shorts_safe_area.CORNER_FACE_BOTTOM)
                    self.assertLessEqual(row['face'][2], shorts_safe_area.SAFE_RIGHT)
                    self.assertGreater(row['ink'][1], short_cast.CAPTION[3])
                    self.assertGreaterEqual(row['ink'][0], short_cast.MEMO[2]-24)
                z, m = rows['zundamon'], rows['metan']
                self.assertLess(z['face'][2], m['face'][0])                 # 顔どうしは重ねない
                self.assertGreater(z['ink'][2], m['ink'][0])                # 体は少し重ねる
                order = [row['who'] for row in im.info['duo_layer']]
                self.assertEqual(order, ['metan', 'zundamon'])


if __name__ == '__main__':
    unittest.main(argv=[__file__])
