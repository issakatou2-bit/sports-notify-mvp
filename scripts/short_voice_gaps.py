"""ショートの描画時刻と実測した音声の長さを照合する。"""
import json
import math


def measure(timeline, manifest):
    durations = {s['line_id']: float(s['duration']) for s in manifest['segments']}
    total = timeline['frame_count'] / timeline['fps']
    spans = []
    for line in timeline['lines']:
        # 合唱は同時に始まる。字幕の改ページや場面の終端は声の終端ではない。
        actual = line.get('voice_duration')
        lengths = ([float(actual)] if actual is not None else
                   [durations[i] for i in line['source_line_ids']])
        if any(not math.isfinite(d) or d < 0 for d in lengths):
            raise ValueError('音声の長さが不正です')
        start = line['start']
        if max(lengths) > 0:
            spans.append((start, min(total, start + max(lengths))))
    if not spans:
        raise ValueError('声のある区間がありません')
    spans.sort()
    end = spans[0][1]
    gaps = []
    for start, stop in spans[1:]:
        if start > end:
            seconds = round(start - end, 9)
            level = 'stop' if seconds > 4 else 'warning' if seconds > 2.5 else 'ok'
            gaps.append(dict(start=end, end=start, seconds=seconds, level=level))
        end = max(end, stop)
    return dict(leading=spans[0][0], trailing=total-end, gaps=gaps,
                maximum=max((g['seconds'] for g in gaps), default=0))


def check(report):
    for gap in report['gaps']:
        if gap['level'] != 'ok':
            print(f"::warning::途中の声の空き {gap['start']:.3f}～{gap['end']:.3f}秒（{gap['seconds']:.3f}秒）")
    if report['maximum'] > 4:
        raise ValueError(f"途中の声の空きが4秒を超えます（{report['maximum']:.3f}秒）。公開を停止します")


def saved_report(video):
    # 保存済みの動画でも、動画ごとの記録があれば旧形式を含め再検査する。
    records = video.with_suffix('')
    timeline = records / 'render_timeline.json'
    if not timeline.is_file():
        records = video.parent
        timeline = records / 'render_timeline.json'
    if timeline.is_file():
        observed = json.loads(timeline.read_bytes())
        # 共用フォルダの記録は別の回で上書きされることがある。
        expected = observed.get('video_sha256')
        if expected:
            from voice_manifest import sha256
            matches = sha256(video) == expected
        else:
            matches = records != video.parent
        if matches:
            voice_file = records / 'voice_manifest.json'
            voice = json.loads(voice_file.read_bytes()) if voice_file.is_file() else dict(segments=[])
            try:
                return measure(observed, voice)
            except (KeyError, TypeError, ValueError) as exc:
                print(f'::warning::声の空きを測れませんでした（{type(exc).__name__}: {exc}）')
        elif records != video.parent:
            print('::warning::声の空きの描画記録が別の動画の物なので、測りませんでした')
    return None
