"""長編の「情報源」の札。通信しない。"""
import unittest

from PIL import Image

import longform_v2_week as week
import source_card
import story_long as story


def article(**extra):
    return dict(dict(line='後戻り', site='媒体', date='12月5日', title='記事の題', url='https://example.com/a'), **extra)


class SourceCardTests(unittest.TestCase):
    def test_attach(self):
        rows = lambda: [dict(text='後戻りがあったの。'), dict(text='そうなのだ。')]
        self.assertEqual(source_card.attach(rows(), [article()])[0]['meta']['source'], dict(site='媒体', date='12月5日', title='記事の題'))
        for bad in ([article(line='無い')], [article(line='。')], [article(url='http://example.com')], [article(date='')],
                    [article(photo='x.jpg')], [article(), article()]):          # 写真の項目は受け付けない
            with self.assertRaises(ValueError):
                source_card.attach(rows(), bad)

    def test_paint(self):
        im = Image.new('RGB', (1920, 1080))
        self.assertIsNone(source_card.paint(im, dict(text='あ'), 1))
        seg = source_card.attach([dict(text='後戻りがあったの。')], [article()])[0]
        x0, y0, x1, y1 = source_card.paint(im, seg, 1)
        self.assertEqual((x0, y0, x1), (source_card.X0, source_card.TOP, source_card.X1))
        self.assertGreater(source_card.paint(im, seg, 0)[1], y0)
        self.assertEqual(source_card.paint(im, dict(seg, _lines=['次の画面']), 0)[1], y0)     # 2画面目は動かさない
        with self.assertRaises(ValueError):
            source_card.paint(im, dict(seg, meta=dict(source=dict(site='媒体', date='1月1日', title='長い題'*60))), 1)

    def test_every_article_fits(self):
        count = 0
        for m in story.load(story.DATA).values():
            if not m.get('articles'):
                continue
            doc = story.dialogue(m)
            shown = [s for s in doc['segments'] if (s.get('meta') or {}).get('source')]
            self.assertEqual(len(shown), len(m['articles']))
            for seg in shown:
                box = source_card.paint(Image.new('RGB', (1920, 1080)), seg, 9, week.stage(doc['panels'][seg['panel']]['v2']).below)
                self.assertLessEqual(box[3], source_card.BOTTOM)
                count += 1
            text = story.metadata(doc)['snippet']['description']
            for a in m['articles']:
                self.assertIn(a['url'], text)
        self.assertGreater(count, 0)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
