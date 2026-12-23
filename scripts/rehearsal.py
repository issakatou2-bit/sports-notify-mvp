"""前の晩の試し通し。翌日の番組を投稿なしで通し、止まる回を前の日に見つける。

予告は毎晩、日本人選手の1週間（長編）は日曜の晩だけ。どちらも公開・SNS・記録の保存はしない。
止まったら実行が赤くなり、GitHub のいつもの失敗の知らせで分かる。
"""
import argparse
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from daily_floor import Actions

JST = timezone(timedelta(hours=9))
# 今までの作り方へ戻って続いた回は、実行としては成功になる。記録の文から拾う。
FALLBACK = re.compile(r'作れないため|今までの作り方|投稿前検査 \[|^\S*(?:ValueError|KeyError|TypeError|SystemExit)\b')

# ここまで進めば動画ができている段。飛ばされた回は、実行が成功でも動画は無い（12/23 は試合が無い日を「通った」と書いた）。
FINISHED = {'soccer_daily.yml': 'Check the upload without uploading', 'soccer_weekly_long.yml': 'Render v3 and review frames'}
# 作らないのが正しい日。これ以外の理由（点検で止まった・材料が取れない等）で動画が無ければ要確認。
NO_GAMES = re.compile(r'"count": 0, "reason": "(対象時間帯の試合なし|注目度がしきい値以上の試合なし)"|Z (今日は注目試合（懸かっている物）を予約した)')


def plan(now):
    """この晩に通す番組。[(名前, workflow, 入力)]"""
    tomorrow = now.astimezone(JST).date()+timedelta(days=1)
    rows = [('明日の欧州サッカーの予告', 'soccer_daily.yml', dict(sample_only='true', rehearse='true'))]
    if tomorrow.weekday() == 0:
        rows.append(('日本人選手の1週間（長編）', 'soccer_weekly_long.yml',
                     dict(render_only='true', monday=tomorrow.isoformat())))
    return rows


def done_tonight(actions, now):
    """この晩の試し通しがもう済んだか。GitHub の定時は6時間ほど遅れて2回目として来る（12/24 4:37）。"""
    rows = actions.request('/workflows/rehearsal.yml/runs?status=completed&per_page=10')['workflow_runs']
    return any(row['conclusion'] in ('success', 'failure')
               and now-datetime.fromisoformat(row['created_at'].replace('Z', '+00:00')) < timedelta(hours=12) for row in rows)


def findings(log):
    """実行の記録から、読む価値のある行だけ（時刻と、書いた命令そのものの写しは除く）。"""
    out = []
    for line in log.splitlines():
        text = re.sub(r'^\ufeff?\S+Z ', '', line).strip()
        if '\x1b[36;1m' in line or text.startswith('#'):
            continue
        if FALLBACK.search(text) and text not in out:
            out.append(text[:240])
    return out


def made_video(actions, run_id, workflow):
    return any(step['name'] == FINISHED[workflow] and step['conclusion'] == 'success'
               for job in actions.request(f'/runs/{run_id}/jobs')['jobs'] for step in job.get('steps') or ())


def job_logs(actions, run_id):
    text = []
    for job in actions.request(f'/runs/{run_id}/jobs')['jobs']:
        # 記録の本体は別の置き場へ転送される。鍵を転送先へ送ると 401 で断られるので、最初の相手にだけ付ける。
        request = Request(f"{actions.base}/jobs/{job['id']}/logs")
        request.add_unredirected_header('Authorization', f'Bearer {actions.token}')
        try:
            with urlopen(request, timeout=60) as response:
                text.append(response.read().decode('utf-8', 'replace'))
        except OSError as error:
            text.append(f'ValueError 記録を読めません: {error}')
    return '\n'.join(text)


def run(rows, actions, deadline, logs=job_logs, made=made_video):
    """全部を起動してから順に待つ。1つでも止まった・元の作りへ戻ったなら ok=False。"""
    started, lines, ok = [], [], True
    for name, workflow, inputs in rows:
        started.append((name, workflow, actions.request(f'/workflows/{workflow}/dispatches',
                                                        dict(ref=actions.ref, inputs=inputs))['workflow_run_id']))
    for name, workflow, run_id in started:
        try:
            result = actions.wait(run_id, deadline)
        except TimeoutError:
            result = '時間切れ'
        log = logs(actions, run_id)
        notes = findings(log)
        good, word = result == 'success' and not notes, '通った'
        if good and not made(actions, run_id, workflow):
            why = NO_GAMES.search(log)
            good = bool(why)
            word = f'動画なし（{why[1] or why[2]}。動画の作りは試していない）' if why else ''
            notes = [] if why else ['実行は成功だが動画ができていない']
        ok = ok and good
        word = word if good else '**要確認**'
        lines.append(f'- {word}：{name}（結果 {result}、実行 {run_id}）')
        lines += [f'  - {n}' for n in notes[:8]]
    return ok, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ref', required=True)
    args = ap.parse_args()
    actions = Actions(os.environ['GITHUB_REPOSITORY'], args.ref, os.environ['GH_TOKEN'])
    now = datetime.now(JST)
    if os.environ.get('GITHUB_EVENT_NAME') == 'schedule' and done_tonight(actions, now):
        print('この晩の試し通しは済んでいるので、遅れて来た定時の回は飛ばします')
        return 0
    ok, lines = run(plan(now), actions, time.monotonic()+100*60)
    text = '\n'.join(['## 前の晩の試し通し', *lines])
    print(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text+'\n')
    if not ok:
        print('::error title=明日の回が止まる見込み::試し通しで止まった番組があります。まとめの行を見てください')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
