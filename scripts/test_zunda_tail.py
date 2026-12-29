import json
import unittest
from pathlib import Path

import story_long
import zunda_tail


class ZundaTailTests(unittest.TestCase):
    def test_sentences(self):
        for text in ('今永のほうが低いのだ。', 'えっ！　敵地のほうが多いのだ！', '防御率1.83はすごいのだ。', '本当なのだろうか？',
                     'そうなのだね。', 'あれ？'):
            self.assertEqual(zunda_tail.missing(text), [], text)
        for text in ('今永のほうが低いんだね。', '千賀滉大ってそんなに打たれてたの？', '合計で4本。少ない側に入るのだ？'):
            want = 0 if text.startswith('合計') else 1
            self.assertEqual(len(zunda_tail.missing(text)), want, text)
        self.assertEqual(len(zunda_tail.missing('大谷が打たれたホームランは合計で4本。意外なのだ。')), 1)

    def test_only_zundamon_talk(self):
        rows = [dict(speaker=2, kind='talk', text='今永のほうが低いわ。'), dict(speaker=3, kind='intro', text='コレスポ'),
                dict(speaker=3, kind='talk', text='打たれたホームランは多いんだよね。')]
        self.assertEqual(len(zunda_tail.scan(rows)), 1)
        with self.assertRaisesRegex(ValueError, 'のだ'):
            zunda_tail.require(rows)

    def test_stories(self):
        stories = json.loads(Path(story_long.DATA).read_text(encoding='utf8'))
        for key, m in stories.items():
            if key not in story_long.TAIL_PENDING:
                zunda_tail.require(story_long.dialogue(m)['segments'], key)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
