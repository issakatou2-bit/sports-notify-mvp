"""トップページの動く背景：素材がそろい、軽く、つなぎ目がなく、作り方の部品が今までと同じ色を返す。"""
from pathlib import Path
import re
import subprocess
import unittest

import numpy as np

import build_site_ground as build
import match_ground as ground

WEB = Path(__file__).resolve().parents[1]/'web'


def edge(name, *seek):
    w, h = ground.SIZES[name[:4]]
    raw = subprocess.run([ground._ffmpeg(), '-v', 'error', *seek, '-i', str(WEB/f'bg/{name}.mp4'), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                         stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(float)


class SiteGround(unittest.TestCase):
    def test_files_are_there_and_light(self):
        script = (WEB/'site-ground.js').read_text(encoding='utf-8')
        self.assertIn('/bg/${shape}_${pick}.mp4', script)
        for name in build.LOOPS:
            self.assertLess((WEB/f'bg/{name}.mp4').stat().st_size, 1_600_000, name)
        for name in re.findall(r'/bg/(\w+\.jpg)', (WEB/'site-ground.css').read_text(encoding='utf-8')):
            self.assertLess((WEB/'bg'/name).stat().st_size, 40_000, name)

    def test_soccer_pages_only_get_soccer(self):
        script = (WEB/'site-ground.js').read_text(encoding='utf-8')
        self.assertIn("? ['b', 'c']", script)
        for name in ('wide_b', 'wide_c', 'tall_b', 'tall_c'):
            self.assertFalse([s for s, *_ in build.LOOPS[name] if s.startswith('mlb/')], name)

    def test_loop_has_no_jump_at_the_seam(self):
        for name in build.LOOPS:
            last, first = edge(name, '-sseof', '-0.2')[-1], edge(name, '-t', '0.2')[0]
            self.assertLess(np.abs(last-first).mean(), 6, name)

    def test_every_page_loads_it_and_says_what_it_is(self):
        self.assertIn('/site-ground.js', (WEB/'site-theme.js').read_text(encoding='utf-8'))
        self.assertIn(ground.NOTE.rstrip('。'), (WEB/'site-ground.js').read_text(encoding='utf-8'))
        for page in WEB.glob('*.html'):
            text = page.read_text(encoding='utf-8')
            if '<body' in text:
                self.assertIn('/site-theme.js', text, page.name)
        for page in [*WEB.glob('tiktok/*.html'), *WEB.glob('threads/*.html')]:
            self.assertIn('data-ground="off"', page.read_text(encoding='utf-8'), page.name)      # 許可を受け取る画面

    def test_reader_can_stop_it(self):
        script = (WEB/'site-ground.js').read_text(encoding='utf-8')
        for word in ('prefers-reduced-motion', 'saveData', '背景を止める', "position !== 'fixed'"):
            self.assertIn(word, script)

    def test_paint_matches_the_video_frame(self):
        one, two = (0, 46, 122), (240, 242, 246)
        self.assertTrue(np.array_equal(ground.paint('wide_run', 3.0, one, two), ground.frame('wide_run', 3.0, one, two)))


if __name__ == '__main__':
    unittest.main(argv=[__file__])
