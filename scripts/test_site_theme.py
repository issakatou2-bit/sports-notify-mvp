"""Generated pages must keep the common appearance assets and content order."""
from datetime import datetime, timezone
from pathlib import Path
import re
import tempfile
import unittest
from inject_video_links import add_channel_block, add_site_theme, channel_block, load_channels


class ThemeInjectionTest(unittest.TestCase):
    def test_theme_is_once_and_uses_root_paths(self):
        page = '<html><head></head><body><h1>Player</h1></body></html>'
        result = add_site_theme(page)
        self.assertEqual(add_site_theme(result), result)
        self.assertIn('src="/site-theme.js"', result)
        self.assertIn('href="/site-theme.css"', result)

    def test_top_back_link_does_not_push_content_below_promotions(self):
        page = '<head></head><body><a class="back">Back</a><h1>Game</h1></body>'
        result = add_channel_block(page, '<div>CHANNELS</div>')
        self.assertGreater(result.index('CHANNELS'), result.index('<h1>'))

    def test_stopped_feeds_leave_the_list_and_come_back(self):
        def feed(*dates):
            return '<rss><lastBuildDate>Thu, 24 Dec 2026 09:52:47 +0000</lastBuildDate>'+''.join(f'<item><pubDate>{d}</pubDate></item>' for d in dates)+'</rss>'
        now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site/'podcast').mkdir()
            (site/'feed.xml').write_text(feed(), encoding='utf-8')                                  # 回が1件も無い
            (site/'podcast/2026-10-28.mp3').write_bytes(b'')

            def shown():
                return [c['name'] for c in load_channels(site=site, now=now, root=site)]
            names = shown()
            self.assertEqual(names, ['YouTube', 'Bluesky', 'TikTok', 'X', 'Instagram'])
            (site/'podcast/2026-12-24.mp3').write_bytes(b'')
            self.assertIn('ポッドキャスト', shown())
            (site/'feed.xml').write_text(feed('Thu, 24 Dec 2026 19:00:00 +0900'), encoding='utf-8')
            self.assertIn('RSS', shown())
            (site/'feed.xml').unlink()
            self.assertNotIn('RSS', shown())

    def test_other_works_can_be_reached_and_their_pictures_exist(self):
        web = Path(__file__).resolve().parents[1]/'web'
        about = (web/'about.html').read_text(encoding='utf-8')
        self.assertIn('id="works"', about)
        for picture in re.findall(r'src="/(works/[^"]+)"', about):
            self.assertTrue((web/picture).exists(), picture)
        self.assertIn('about.html#works', (web/'index.html').read_text(encoding='utf-8'))
        self.assertIn('/about.html#works', channel_block(load_channels()))


if __name__ == '__main__':
    unittest.main(argv=['test_site_theme'])
