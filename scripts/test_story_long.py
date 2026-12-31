"""通信しない。保存した MLB 一覧が手元にあるときは取得値まで照合。"""
import copy
from datetime import datetime
import os
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import story_long as story


class StoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stories = story.load(story.DATA)
        cls.plan = story.load(story.PLAN)

    def setUp(self):
        self.m = copy.deepcopy(self.stories['jp-pitchers-2026'])
        self.scenes = self.m['script']['scenes']

    def test_production(self):
        kinds = set()
        for m in self.stories.values():
            audit = []
            doc = story.dialogue(m, audit)
            story.validate_document(doc)
            self.assertTrue(audit)
            self.assertIn('出典',story.metadata(doc)['snippet']['description'])
            kinds.update(v['v2']['chart'] for v in doc['panels'].values())
            self.assertEqual(doc['segments'][2]['speaker'],3)
            self.assertEqual(doc['segments'][-3]['panel'],'closing')
        # 点の図は、今の回では使っていない。
        self.assertEqual(kinds, story.KINDS-{'dots'})

    def test_soccer(self):
        self.m['sport']='soccer'
        self.m['script']['source']='ESPN'
        self.m['script']['cover']['tag']='欧州サッカー'
        self.m['readings']['鈴木唯人']='スズキユイト'
        self.scenes[0]['lines'][0][1]='鈴木唯人はなぜ少ないシュートで決めたのだ？'
        self.assertEqual(story.dialogue(self.m)['cover']['sport'],'soccer')

    def test_ground(self):
        import match_ground
        for sport in ('mlb', 'soccer'):
            self.m['sport'] = sport
            doc = story.dialogue(self.m)
            with patch.dict(os.environ, COLLESPO_LONG_GROUND='match'):
                self.assertTrue(match_ground.used(doc))
                self.assertTrue(all(p.get('ground') for p in doc['panels'].values()))
                import longform_v2_week
                with patch.object(match_ground, 'plate') as plate:
                    longform_v2_week.match(doc['panels']['opening'], 3)
                    self.assertEqual(plate.call_args.kwargs.get('sport', 'soccer'), sport)
                    if sport == 'mlb':
                        self.assertEqual(plate.call_args.kwargs['sequence'][0], 'mlb/wide_homer')
            with patch.dict(os.environ, COLLESPO_LONG_GROUND='off'):
                self.assertFalse(match_ground.used({**doc, 'cover': None}))

    def test_other(self):
        day = '2027-01-01'
        row = dict(day=day, other='別の長編')
        self.assertFalse(story.status(day, [row], {}))
        self.assertTrue(story.status(day, [row, row], {}))
        self.assertTrue(story.status(day, [dict(row, other='')], {}))

    def test_wrap(self):
        from render_soccer_weekly import wrap_row
        d = SimpleNamespace(textlength=lambda value, font: len(value))
        for tail in ('。','、','？','！','」','？」'):
            self.assertEqual(wrap_row(d,'投げたのよ'+tail+'次',None,5), ['投げたの','よ'+tail+'次'])

    def test_ops(self):
        doc = story.dialogue(self.stories['ohtani-half-2026'])
        with story.name_reading_guard.dialogue_scope(doc):
            self.assertEqual(story.name_reading_guard.apply('OPSが'), 'オーピーエスが')

    def test_numbers(self):
        script = self.m['script']
        for obj,key in [(script,'title'),(script,'description'),(script['cover'],'sub'),
                        (self.scenes[0],'memo'),(self.scenes[1]['rows'][0],0),
                        (self.scenes[0]['lines'][0],1)]:
            with self.subTest(key=key):
                old=obj[key]
                for word in ['４本','三十本','123','{absent}']:
                    obj[key]=word
                    with self.assertRaises(ValueError):
                        story.dialogue(self.m)
                obj[key]=old
        self.m['facts']['year']['source']=''
        with self.assertRaises(ValueError):
            story.dialogue(self.m)

    def test_consecutive(self):
        self.scenes[1]['kind']='pair'
        with self.assertRaisesRegex(ValueError,'連続'):
            story.dialogue(self.m)

    def test_question_answer(self):
        self.scenes[0]['lines'][0][0]='z'
        with self.assertRaises(ValueError):
            story.dialogue(self.m)
        self.scenes[0]['lines'][0][0]='question'
        self.scenes[-2]['lines'][0][0]='t'
        with self.assertRaises(ValueError):
            story.dialogue(self.m)

    def test_duration(self):
        for scene in self.scenes:
            for line in scene['lines']:
                line[1] *= 2
        with self.assertRaisesRegex(ValueError,'尺'):
            story.dialogue(self.m)

    def test_ratio(self):
        self.scenes[0]['lines'][0][1]+='本当なのだ？'*30
        with self.assertRaisesRegex(ValueError,'聞き手'):
            story.dialogue(self.m)

    def test_speaker(self):
        self.scenes[0]['lines'][2][0]='t'
        with self.assertRaisesRegex(ValueError,'連続'):
            story.dialogue(self.m)

    def test_readings(self):
        self.m['readings']['大谷翔平']='デタラメ'
        with self.assertRaisesRegex(ValueError,'読み'):
            story.dialogue(self.m)

    def test_ties(self):
        facts=copy.deepcopy(self.stories['ohtani-half-2026']['facts'])
        facts['pitch_rank']['ranking']['values'].append(float(facts['pitch_era']['value']))
        with self.assertRaisesRegex(ValueError,'順位'):
            story.check_rankings(facts)
        for k in ('pitch_tied','pitch_count'):
            facts[k]['value']=str(int(facts[k]['value'])+1)
        story.check_rankings(facts)

    def test_review(self):
        day=self.m['day']
        row=dict(key=self.m['key'],day=day,status='reviewed',review_hash=story.fingerprint(self.m),
                 title=story.dialogue(self.m)['title'])
        self.assertIn('無い',story.status(day,[],self.stories))
        self.assertFalse(story.status(day,[row],self.stories))
        row['review_hash']='old'
        self.assertIn('見本',story.status(day,[row],self.stories))

    def test_record(self):
        import backfill_records
        import playlist_classification
        for row in self.plan:
            if row.get('status')=='reviewed':
                self.assertEqual(backfill_records.kind_of(row['title']), 'story_long')
                self.assertEqual(playlist_classification.classify(row['title']), 'story_long')

    def test_check_only(self):
        import contextlib
        import io
        import sys
        import upload_youtube as upload
        with tempfile.TemporaryDirectory() as folder:
            root = story.Path(folder)
            video = root/'preview.mp4'
            video.write_bytes(b'x')
            for m in self.stories.values():
                doc = story.dialogue(m)
                story.save(root/'dialogue.json', doc)
                story.save(root/'material.json', m)
                argv = ['upload_youtube.py','--check-only','--video',str(video),
                        '--games',str(root/'material.json'),'--narration',str(root/'dialogue.json'),
                        '--kind','story_long','--sport',m['sport'],'--video-date',m['day'],
                        '--publish-at',m['day']+'T20:30:00+09:00','--privacy','public','--force']
                body = story.metadata(doc)
                with (patch.object(sys,'argv',argv), patch.object(story,'validate_upload'),
                      patch.object(story, 'metadata', return_value=body),
                      patch.dict(os.environ, COLLESPO_LONG_GROUND='match'),
                      patch('opening_alignment.before_upload'), patch.object(upload,'require_upload_gate') as gate,
                      contextlib.redirect_stdout(io.StringIO()) as log):
                    upload.main()
                self.assertIn('投稿の直前まで通りました（題 '+doc['title'],log.getvalue())
                self.assertIn('出典',gate.call_args.args[2])
                self.assertIs(body['status']['containsSyntheticMedia'], True)
                self.assertEqual(gate.call_args.args[2].count(__import__('match_ground').NOTE), 1)

    def test_upload(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,COLLESPO_STORY_LONG='on'):
            root=story.Path(tmp)
            args=SimpleNamespace(games=root/'games.json',narration=root/'doc.json',
                sport='mlb',video_date=self.m['day'],force=False,publish_at=self.m['day']+'T20:30:00+09:00')
            story.save(args.games,self.m)
            doc=story.dialogue(self.m)
            story.save(args.narration,doc)
            now=datetime(2026,12,27,tzinfo=story.JST)
            args.video=root/'collespo_longform.mp4'
            args.video.write_bytes(b'test video')
            from voice_manifest import sha256
            timeline = dict(fps=30,frame_count=7500,video_sha256=sha256(args.video),
                source_lines=[dict(line_id=i,text=x['text'],speaker=x['speaker'])
                              for i,x in enumerate(doc['segments'],1)],
                lines=[dict(source_line_ids=[i],start=i*4) for i in range(1,len(doc['segments'])+1)])
            story.save(root/'render_timeline.json',timeline)
            story.validate_upload(args,now)
            with self.assertRaisesRegex(ValueError,'尺'):
                story.check_timing(doc,dict(timeline,frame_count=300))
            timeline['lines'][2]['start']=41
            with self.assertRaisesRegex(ValueError,'問い'):
                story.check_timing(doc,timeline)
            args.force=True
            with self.assertRaises(ValueError):
                story.validate_upload(args,now)
            doc['panels']['opening']['heading']='99'
            with self.assertRaises(ValueError):
                story.validate_document(doc)

    def test_calculated_stories(self):
        topics = story.load(story.ROOT / 'data/what_if_topics.json')
        for key in ('jp-hitters-2027', 'jp-pitchers-2027', 'murakami-okamoto-2026'):
            material = self.stories[key]
            doc = story.dialogue(material)
            self.assertLessEqual(story.estimate(doc), 290)
            scenes = story.expand(material, [])['scenes']
            self.assertTrue(any('計算した予想' in sc['heading'] for sc in scenes))
            for sc in scenes:
                for role, line in sc['lines']:
                    if role in ('z', 'question'):
                        self.assertNotRegex(line, r'\d')
            if key in topics:
                fields = ('hr', 'pa', 'avg', 'obp') if key == 'jp-hitters-2027' else ('era', 'k9')
                for player in topics[key]['players']:
                    for field in fields:
                        name = player + '_' + field
                        value = material['facts'][name]['value']
                        self.assertEqual(float(value), float(topics[key]['facts'][name]['value']))
                        if field in ('avg', 'obp'):
                            self.assertRegex(value, r'^\.\d{3}$')

    def test_murakami_threshold(self):
        path = story.ROOT / 'build/hitting_2026.json'
        if not path.exists():
            self.skipTest('保存した打者全員の一覧が必要')
        hitters = story.load(path)
        facts = self.stories['jp-hitters-2027']['facts']
        player = next(x for x in hitters if x['id'] == 808959)
        rate = player['homeRuns'] / player['plateAppearances']
        gaps = [x['homeRuns'] * 700 - x['plateAppearances'] * 50 for x in hitters
                if x['plateAppearances'] >= 500]
        for key, expected in dict(trial=700, goal=50, cut=500, oldhr=player['homeRuns'],
                                  oldpa=player['plateAppearances'], pace=f'{rate*100:.2f}',
                                  atpace=f'{rate*700:.1f}', need=f'{50/700*100:.2f}',
                                  pool=len(gaps), above=sum(x > 0 for x in gaps),
                                  equal=gaps.count(0)).items():
            self.assertEqual(facts[key]['value'], str(expected), key)

    def test_ready(self):
        self.assertEqual(story.ready('2026-12-30', self.plan, self.stories, {}), 'jp-pitchers-2026')
        self.assertEqual(story.ready('2026-12-30', self.plan, self.stories, {'story_long': {'2026-12-30': {}}}), '')
        self.assertEqual(story.ready('2027-01-01', self.plan, self.stories, {}), 'mitoma-return-2027')
        self.assertEqual(story.ready('2027-01-03', self.plan, self.stories, {}), '')      # 別の番組に譲る日
        self.assertEqual(story.ready('2030-01-02', self.plan, self.stories, {}), '')
        row = next(p for p in self.plan if p.get('key') == 'jp-pitchers-2026')
        self.assertEqual(story.ready('2026-12-30', [dict(row, status='draft')], self.stories, {}), '')
        with patch.object(story.zunda_tail, 'require'), patch.object(story.zunda_tail, 'scan', return_value=[('x', 'y')]):
            self.assertEqual(story.ready('2026-12-30', self.plan, self.stories, {}), '')

    def test_local_source(self):
        path=story.ROOT/'build/mlb_jp_2026.json'
        if not path.exists():
            self.skipTest('取得した原本は作業場所だけ')
        d=story.load(path)
        a,b,c=[self.stories[k]['facts'] for k in
               ('jp-pitchers-2026','murakami-okamoto-2026','ohtani-half-2026')]
        for name,o in d['players']['pitching'].items():
            surname=name.split()[-1].lower()
            games=o['games']
            outs=sum(g['outs'] for g in games)
            total={k:sum(g[k] for g in games) for k in ('homeRuns','baseOnBalls','strikeOuts','hits','earnedRuns')}
            self.assertEqual(a[surname+'_era']['value'],f"{27*total['earnedRuns']/outs:.2f}")
            for field,suffix in [('homeRuns','hr'),('baseOnBalls','bb'),('strikeOuts','so'),('hits','hits')]:
                if surname+'_'+suffix in a:
                    self.assertEqual(a[surname+'_'+suffix]['value'],str(total[field]))
        for name in ['Munetaka Murakami','Kazuma Okamoto']:
            o=d['players']['hitting'][name]
            prefix=name.split()[-1].lower()+'_'
            for key,field in [('hr','homeRuns'),('hits','hits'),('rbi','rbi'),('bb','baseOnBalls')]:
                self.assertEqual(sum(g[field] for g in o['games']),int(b[prefix+key]['value']))
            for month in range(3,10):
                games=[g for g in o['games'] if int(g['date'][5:7])==month]
                if games:
                    self.assertEqual(sum(g['homeRuns'] for g in games),int(b[prefix+'m'+str(month)]['value']))
        for group,key,limit,stat,prefix in [('pitching','outs',240,'era','pitch'),
                                             ('hitting','plateAppearances',500,'ops','bat')]:
            values=[float(x[stat]) for x in d['league'][group] if x[key]>=limit]
            self.assertEqual(values,c[prefix+'_rank']['ranking']['values'])
        story.check_rankings(c)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
