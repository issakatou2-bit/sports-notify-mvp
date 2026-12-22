"""チャンネルのバナー：字とキャラが、どの端末でも見える範囲に収まり、互いに重ならない。"""
import sys
import unittest
from unittest.mock import MagicMock, patch

import channel_banner as banner


class BannerTest(unittest.TestCase):
    def test_everything_fits_the_safe_area_without_overlap(self):
        im, boxes = banner.build()
        self.assertEqual(im.size, (2048, 1152))
        x0, y0, x1, y1 = banner.SAFE
        for key, (a, b, c, d) in boxes.items():
            self.assertTrue(x0 <= a and y0 <= b and c <= x1 and d <= y1, (key, (a, b, c, d)))
        rows = list(boxes.items())
        for i, (key, a) in enumerate(rows):
            for other, b in rows[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (key, other))

    def test_unreadable_settings_are_not_overwritten(self):
        import types
        names = ('google', 'google.oauth2', 'google.oauth2.credentials', 'googleapiclient',
                 'googleapiclient.discovery', 'googleapiclient.http')
        modules = {n: types.ModuleType(n) for n in names}
        modules['google.oauth2.credentials'].Credentials = MagicMock()
        modules['googleapiclient.http'].MediaFileUpload = MagicMock()
        yt = MagicMock()
        yt.channelBanners().insert().execute.return_value = {'url': 'https://example.test/b'}
        yt.channels().list().execute.return_value = {'items': []}
        modules['googleapiclient.discovery'].build = MagicMock(return_value=yt)
        env = {k: 'x' for k in ('YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN')}
        with patch.dict(sys.modules, modules), patch.dict('os.environ', env):
            self.assertEqual(banner.upload('b.png'), 1)
        yt.channels().update.assert_not_called()


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])
