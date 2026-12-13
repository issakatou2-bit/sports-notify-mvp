"""ずんだもんの驚きは口元の両手（12/11 本人：ばんざいは腕と顔の前後関係に違和感）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import characters  # noqa: E402
import generate_longform as gl  # noqa: E402
import video_common as vc  # noqa: E402


class ZundaSurprisePose(unittest.TestCase):
    def test_short_uses_mouth_hands(self):
        face = characters.SHORT_FACES["zundamon_surprise"]
        self.assertEqual(face[3:5], ("差分_右腕_口元", "差分_左腕_口元"))

    def test_short_face_has_arms_drawn(self):
        art = vc.face("ずんだもん", 600, "v4_zundamon_surprise:mouth2")
        base = vc.face("ずんだもん", 600, "v4_zundamon_retort_eyes:mouth0")
        self.assertIsNotNone(art)
        self.assertNotEqual(art.tobytes(), base.tobytes())

    def test_longform_surprise_uses_mouth_hands(self):
        self.assertEqual(gl.SURPRISE_ARMS["ずんだもん"], ("差分_右腕_口元", "差分_左腕_口元"))
        gl._FACE_CACHE.clear()
        self.assertIsNotNone(gl._face("ずんだもん", "assets/portraits", "驚き", False, 0, False))
        # めたんは従来の部品のまま組める
        self.assertIsNotNone(gl._face("四国めたん", "assets/portraits", "驚き", False, 0, False))


if __name__ == "__main__":
    unittest.main(argv=[__file__])
