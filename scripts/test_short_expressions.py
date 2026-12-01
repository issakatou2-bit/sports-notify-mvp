import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops

import characters as c
import check_sample
import generate_longform
import lipsync
import render_timeline
import review_render_v3 as r3
import video_common as vc
from topic_dialogue import REACTIONS


class ShortExpressionsTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(r3.set_caption, '', 0)
        self.addCleanup(r3.set_program_clock, None)
        switches = patch.dict(os.environ, {'COLLESPO_EXPR_PARTS': 'on'})
        switches.start()
        self.addCleanup(switches.stop)

    def test_words_and_segment_metadata(self):
        cases = [
            *(('zundamon', word + 'そんな額なのだ。', {}, 'zundamon_surprise') for word in REACTIONS),
            ('zundamon', 'そんな額なのだ。', {'reaction_word': '驚き'}, 'zundamon_surprise'),
            ('zundamon', '初の記録なのだ。', {}, 'zundamon_surprise'),
            ('metan', '自己最多よ。', {}, 'metan_surprise'),
            ('metan', '値は27よ。', {'big': True}, 'metan_number'),
            ('metan', '補足があるわ。', {'lecture': True}, 'metan_lecture'),
            ('metan', 'ちなみに補足よ。', {}, 'metan_lecture'),
            ('metan', 'ちなみに補足よ。', {'lecture': False}, 'base'),
            ('metan', 'こほん。本題ね。', {'lecture': True}, 'metan_ahem'),
            ('zundamon', 'どうなるのだ？', {}, 'zundamon_question'),
            ('zundamon', '誰なのだ?', {}, 'zundamon_question'),
            ('zundamon', 'どうなのだ？次を見るのだ。', {}, 'base'),
            ('zundamon', 'そうなのだ！', {}, 'zundamon_exclaim'),
            ('zundamon', 'また始まったのだ。', {}, 'zundamon_retort'),
            *(('zundamon', w + 'なのだ。', {}, 'zundamon_impressed') for w in ('なるほど', 'さすが', 'すごい')),
            *((who, w + 'だ。', {}, who+'_sad') for who in c.PORTRAIT_CAST
              for w in ('負け', '離脱', 'けが', '敗戦', '無安打', '不振')),
        ]
        for who, line, meta, mood in cases:
            with self.subTest(who=who, line=line, meta=meta):
                self.assertEqual(c.short_mood(who, line, meta), mood)
        self.assertIs(generate_longform.NEG_WORDS, vc.NEG_WORDS)

    def test_caps_across_speakers_and_reset_for_each_short(self):
        rows = [dict(speaker=speaker, text=text) for speaker, text in (
            (3, '初の記録なのだ。'), (2, '自己最多よ。'), (3, '新記録なのだ。'),
            (3, 'また始まったのだ。'), (3, 'また始まったのだ。'))]
        expected = ['zundamon_surprise', 'surprise_eyes', 'surprise_eyes',
                    'zundamon_retort', 'zundamon_retort_eyes']
        for _ in range(2):
            plan = render_timeline.Recorder(30, rows)
            self.assertEqual([plan.short_expression(i) for i in range(len(rows))], expected)
        for mood in ('surprise_eyes', 'zundamon_retort_eyes'):
            self.assertEqual(vc.face_parts(f'v4_{mood}:mouth0')[2:], ('閉', '基本', '基本', ()))

    def test_metan_number_alternates_its_face(self):
        rows = [dict(speaker=2, text=f'値は{n}よ。', meta={'big': True}) for n in (1, 2, 3)]
        plan = c.ShortExpressionPlan(rows)
        self.assertEqual([plan.at(i) for i in range(3)], ['metan_number', 'metan_number_alt', 'metan_number'])
        self.assertNotEqual(vc.face_parts('v4_metan_number:mouth0')[:3],
                            vc.face_parts('v4_metan_number_alt:mouth0')[:3])

    def test_raised_arms_stay_inside_the_frame(self):
        """驚きなどで上げた手が画面の端で切れない（12/1 サッカーの驚きで左手が切れた）。"""
        width = 1080
        for who, (side, x, _y, _f) in c.CORNERS.items():
            height = c.CORNER_HEIGHTS[who]
            def hidden(face):
                art = c.bust(who, face, height, side=side, full=True)
                alpha = art.getchannel('A').crop((0, 0, art.width, height // 2))
                lo, hi = max(0, -x), min(art.width, width - x)
                return sum(alpha.crop((0, 0, lo, alpha.height)).histogram()[128:]) +                     sum(alpha.crop((hi, 0, art.width, alpha.height)).histogram()[128:]) if (lo or hi < art.width) else 0
            base = hidden('base:mouth0')
            for mood in c.SHORT_FACES:
                if not (mood.startswith(who) or mood == 'surprise_eyes'):
                    continue
                with self.subTest(who=who, mood=mood):
                    self.assertLessEqual(hidden(f'{mood}:mouth0'), base + 200)

    def test_selection_stays_through_pages_and_lipsync(self):
        text = 'なるほど。そういうことなのだ。'
        plan = render_timeline.Recorder(30, [dict(speaker=3, text=text)])
        r3.set_caption(text, 4, speaker=3, caption_units=['なるほど。', 'そういうことなのだ。'],
                       short_expression=plan.short_expression(0))
        for i, mouth in enumerate(('差分_頭_正面向き_口_むふ', '開', '大')):
            with self.subTest(level=i), patch.object(lipsync, 'at', return_value=i) as audio:
                state = c.expression('zundamon', 'zundamon', 'そういうことなのだ。', 2, 2.81,
                                     short=True, caption=r3._CAPTION)
                self.assertEqual(state, f'zundamon_impressed:mouth{i}')
                self.assertEqual(vc.face_parts(f'v4_{state}')[2], mouth)
                audio.assert_called_once_with(2.81, 3, volume=False)

    def test_punctuation_removed_by_subtitles_keeps_marked_reaction(self):
        text = 'え、そこまでなのだ！？失点も多いのだ。'
        plan = c.ShortExpressionPlan([dict(speaker=3, text=text)])
        r3.set_caption(text, 4, speaker=3, short_expression=plan.at(0))
        with patch('caption_breaks.enabled', return_value=False):
            line = r3.current_sentence(.8, text, 4)
        self.assertNotIn(line, text)
        self.assertEqual(c.expression('zundamon', 'zundamon', line, .8, .8,
                                      short=True, caption=r3._CAPTION), 'zundamon_surprise:mouth0')

    def test_listener_reacts_only_for_first_1_4_seconds(self):
        line = '自己最多よ。'
        for elapsed, mood in ((0, 'surprise_eyes'), (1.399, 'surprise_eyes'), (1.4, 'base')):
            self.assertEqual(c.expression('zundamon', 'metan', line, elapsed, 1, short=True), mood+':mouth0')
        self.assertEqual(c.expression('zundamon', 'metan', 'そうよ。', 1, 1, short=True), 'listen:mouth0')

    def test_off_keeps_legacy_parts_and_ui_keeps_its_state(self):
        text = '自己最多です。'
        r3.set_caption(text, 4, speaker=2, short_expression='metan_surprise')
        with patch.dict(os.environ, {'COLLESPO_EXPR_PARTS': 'off'}):
            self.assertEqual(c.expression('metan', 'metan', text, 1, 1, short=True), 'surprise:mouth0')
            self.assertEqual(c.expression('zundamon', 'metan', text, 1, 1, short=True), 'listen:mouth0')
            legacy = c.bust('metan', 'surprise:mouth0', 240, full=True)
            self.assertEqual(legacy.tobytes(), vc.face(c.NAMES['metan'], 240, 'v4_surprise:mouth0',
                                                     c.PORTRAIT_DIR, flip=c._source_facing('metan') == 'right').tobytes())
        states = []
        for switch in ('on', 'off'):
            with patch.dict(os.environ, {'COLLESPO_EXPR_PARTS': switch}), \
                    patch('ui_puppet.state', return_value='base') as state, patch.object(c, 'bust', return_value=None):
                c.place_busts(Image.new('RGB', (1080, 1920)), 'ui', text, 1, 4, ('ui',))
                self.assertEqual(state.call_count, 1)
                states.append(state.call_args)
        self.assertEqual(states[0], states[1])

    def test_all_composites_keep_body_both_arms_and_face(self):
        for mood, spec in c.SHORT_FACES.items():
            for who in c.PORTRAIT_CAST if mood == 'surprise_eyes' else (mood.split('_')[0],):
                with self.subTest(who=who, mood=mood):
                    name = c.NAMES[who]
                    brow, eye, mouth, right, left, overlays = spec
                    layers = [('右腕', right), ('左腕', left), *(('差分', tag) for tag in overlays),
                              ('眉', brow), ('目', eye), ('口', mouth)]
                    variants = tuple(tag for _, tag in layers if tag.startswith('差分_'))
                    parts = vc._parts(name, c.PORTRAIT_DIR, variants)
                    art = parts['体']
                    self.assertTrue(art.getbbox())
                    for group, tag in layers:
                        part = parts['差分' if tag in variants else group][tag]
                        self.assertEqual(part.size, art.size)
                        self.assertTrue(part.getbbox(), (group, tag))
                        art = Image.alpha_composite(art, part)
                    height = 160
                    expected = art.resize((int(art.width*height/art.height), height), Image.Resampling.LANCZOS)
                    actual = vc.face(name, height, f'v4_{mood}:mouth0', c.PORTRAIT_DIR)
                    self.assertIsNone(ImageChops.difference(actual, expected).getbbox(alpha_only=False))

    def test_recorded_usage_ignores_mouth_blink_and_arm_only_difference(self):
        row = dict(speaker=2, text='台詞')
        recorder = render_timeline.Recorder(30, [row])
        recorder.select(row, 0)
        image = Image.new('RGB', (1, 1))
        for state in ('base:mouth0', 'base:mouth1:blink', 'metan_number:mouth2', 'listen:mouth0', 'metan_ahem:mouth0'):
            image.info['duo_layer'] = [dict(who='metan', face=state)]
            recorder.write(io.BytesIO(), b'123', image)
        usage = recorder.face_usage(4)['metan']
        self.assertEqual(usage['ratio'], .75)
        self.assertEqual(usage['poses'], dict(base=2, metan_number=1, listen=1))
        self.assertEqual(list(check_sample.face_warnings({'face_usage': {'metan': {'ratio': .60}}})), [])
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / 'sample.mp4'
            record = video.with_suffix('.sample-check.json')
            record.write_text('{"face_usage": {"metan": {"ratio": 0.75}}}', encoding='utf-8')
            stdout = io.StringIO()
            with patch.object(check_sample, 'video_issues', return_value=[]), contextlib.redirect_stdout(stdout):
                self.assertFalse(check_sample.main([str(video)]))
            self.assertIn('警告 四国めたん', stdout.getvalue())


if __name__ == '__main__':
    unittest.main(argv=[__file__])
