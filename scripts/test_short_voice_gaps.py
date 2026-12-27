"""動画を作らず描画記録と実測尺で検査する。"""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import short_content
import short_voice_gaps as gaps
from test_short_content import passed_video


class VoiceGaps(unittest.TestCase):
    def test_stop_after_saving_record_without_encoding(self):
        import render_timeline
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder)/'short.mp4'
            video.write_bytes(b'fixture')
            (Path(folder)/'short.mp4.short_content.json').write_text('{}')
            (Path(folder)/'voice_manifest.json').write_text('{"segments":[]}')
            recorder = render_timeline.Recorder(30, [])
            recorder.frames = 300
            recorder.lines = [dict(start_frame=0,end_frame=240,source_line_ids=[1],voice_duration=2),
                              dict(start_frame=240,end_frame=300,source_line_ids=[2],voice_duration=2)]
            with patch.object(recorder,'_video_frames',return_value=300), patch('builtins.print'), \
                    self.assertRaisesRegex(ValueError,'4秒を超え'):
                recorder.save(video,folder)
            saved = json.loads((video.with_suffix('')/'render_timeline.json').read_bytes())
            self.assertEqual(saved['voice_gaps']['maximum'],6)

    def test_dec17_upload_and_normal(self):
        lines = [dict(source_line_ids=[i+1], start=a/30, end=b/30)
                 for i, (a,b) in enumerate(zip([0,141,694,1276,1576], [141,694,1276,1576,1647]))]
        lines[3]['text'] = '日本時間12月18日5時、カウノ・ジャルギリス対フライブルク。'
        timeline = dict(lines=lines, frame_count=1647, fps=30)
        rows = [dict(line_id=i+1, duration=d) for i,d in
                enumerate([3.968,17.728,18.666666666666668,3.957333333333333,2.24])]
        rows[3].update(text=lines[3]['text'], file='seg_003_short_short_short.wav')
        report = gaps.measure(timeline, dict(segments=rows))
        self.assertAlmostEqual(report['maximum'], 6.042666667)
        self.assertAlmostEqual(report['gaps'][-1]['start'], 46.490666667)
        with passed_video() as folder, patch('subprocess.run', return_value=SimpleNamespace(
                stderr='Duration: 00:00:54.90')), patch('builtins.print') as log:
            video = folder/'collespo_soccer_results.mp4'
            receipt = folder/(video.name+'.short_content.json')
            data = json.loads(receipt.read_bytes())
            data['planned_seconds'] = 54.9
            receipt.write_text(json.dumps(data), encoding='utf8')
            video.touch()
            records = video.with_suffix('')
            records.mkdir()
            (records/'render_timeline.json').write_text(json.dumps(timeline), encoding='utf8')
            manifest = records/'voice_manifest.json'
            manifest.write_text(json.dumps(dict(segments=rows)), encoding='utf8')
            with self.assertRaisesRegex(ValueError, '声の空き'):
                short_content.validate_upload(video)
            log.assert_called_once()
            rows[3]['duration'] = 9.8
            manifest.write_text(json.dumps(dict(segments=rows)), encoding='utf8')
            self.assertEqual(short_content.validate_upload(video)['status'], 'passed')

    def test_edges_and_overlapping_voices(self):
        for seconds, level in [(2.5,'ok'),(2.501,'warning'),(4,'warning'),(4.001,'stop')]:
            lines = [dict(start=6,source_line_ids=[1,2]),dict(start=7,source_line_ids=[1]),
                     dict(start=9+seconds,source_line_ids=[1])]
            report = gaps.measure(dict(frame_count=900,fps=30,lines=lines),
                                  dict(segments=[dict(line_id=1,duration=1),dict(line_id=2,duration=3)]))
            self.assertEqual(report['leading'],6)
            self.assertAlmostEqual(report['trailing'],20-seconds)
            self.assertEqual(report['gaps'][0]['level'],level)
            with patch('builtins.print') as log:
                if level=='stop':
                    with self.assertRaises(ValueError):gaps.check(report)
                else:gaps.check(report)
                self.assertEqual(log.called,level!='ok')


if __name__ == '__main__':
    unittest.main(argv=[__file__])
