"""今夜の欧州サッカー（daily_soccer）の、その日の結末を記録に残す。

健康診断は翌朝 10:00 に前日の 19:30 枠を見る。ところが data/soccer_games.json は
夜のうちに次の日の分へ取り直されるので、翌朝にはもう前日の材料が読めない。
そのため、正常に見送った日も、作ったのに検査で止まった日も、同じ
「当日の試合材料を確認できません（要確認）」になっていた（12/18〜12/20）。

制作の回の終わりに、その日に何が起きたか（出た・見送った・止まった）を
data/soccer_preview_outcomes.json に日付ごとに残し、診断はそれを読む。
見送りの判定は soccer_preview_assessment をそのまま使う
（材料が取れなかった日は「要確認」のまま。見送りに数えない）。
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import soccer_preview_assessment

JST = timezone(timedelta(hours=9))
PATH = Path('data/soccer_preview_outcomes.json')
KEEP_DAYS = 45
STATES = ('published', 'skip', 'held', 'failed', 'unknown')


def decide(*, uploaded, stake, gate, count, length_skip, sanity, retry, upload, soccer, day):
    """(状態, 理由)。状態は STATES のどれか。"""
    if uploaded == 'true':
        return 'published', ''
    if stake == 'true':
        return 'skip', '注目試合（懸かっている物）を出した日'
    if gate != 'success':
        return 'failed', '試合の材料・選定の段で止まった'
    if count == '0':
        state, _n, reason = soccer_preview_assessment.assessment(soccer, day)
        if state == 'skip':
            return 'skip', reason
        return 'unknown', reason or '選定の記録が読めない'
    if length_skip == 'true':
        return 'skip', '台本が短く、足せる材料も無かった'
    if sanity == 'failure' and retry != 'success':
        return 'held', '事実の検査で保留'
    if upload == 'failure':
        return 'failed', '投稿の段で止まった（投稿前の検査など）'
    return 'failed', '動画の制作の段で止まった'


def record(day, state, reason, run_id, path=PATH, now=None):
    now = now or datetime.now(JST)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    # 同じ日に出た回があれば、後の回（手で回した見本など）で上書きしない。
    if (data.get(day) or {}).get('state') == 'published' and state != 'published':
        return data[day]
    entry = {'state': state, 'reason': reason, 'run_id': str(run_id or ''),
             'checked_at': now.isoformat(timespec='seconds')}
    data[day] = entry
    oldest = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
    data = {k: v for k, v in sorted(data.items()) if k >= oldest}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return entry


def lookup(data, day):
    """記録（読み込んだ JSON）から、その日の結末。無い・壊れているなら {}。"""
    entry = data.get(day) if isinstance(data, dict) else None
    return entry if isinstance(entry, dict) and entry.get('state') in STATES else {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('uploaded', 'stake', 'gate', 'count', 'length-skip', 'sanity', 'retry', 'upload',
                 'run-id'):
        parser.add_argument('--' + name, default='')
    parser.add_argument('--games', type=Path, default=Path('data/soccer_games.json'))
    parser.add_argument('--day', help='既定は今日（日本時間）')
    args = parser.parse_args()
    day = args.day or datetime.now(JST).date().isoformat()
    try:
        soccer = json.loads(args.games.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        soccer = {}
    state, reason = decide(uploaded=args.uploaded, stake=args.stake, gate=args.gate, count=args.count,
                           length_skip=args.length_skip, sanity=args.sanity, retry=args.retry,
                           upload=args.upload, soccer=soccer, day=day)
    entry = record(day, state, reason, args.run_id)
    print('[info] 今夜の欧州サッカーの結末: %s %s %s' % (day, entry['state'], entry['reason']))


if __name__ == '__main__':
    main()
