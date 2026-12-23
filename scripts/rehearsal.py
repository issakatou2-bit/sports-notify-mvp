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


def plan(now):
    """この晩に通す番組。[(名前, workflow, 入力)]"""
    tomorrow = now.astimezone(JST).date()+timedelta(days=1)
    rows = [('明日の欧州サッカーの予告', 'soccer_daily.yml', dict(sample_only='true', rehearse='true'))]
    if tomorrow.weekday() == 0:
        rows.append(('日本人選手の1週間（長編）', 'soccer_weekly_long.yml',
                     dict(render_only='true', monday=tomorrow.isoformat())))
    return rows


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


def run(rows, actions, deadline, logs=job_logs):
    """全部を起動してから順に待つ。1つでも止まった・元の作りへ戻ったなら ok=False。"""
    started, lines, ok = [], [], True
    for name, workflow, inputs in rows:
        started.append((name, actions.request(f'/workflows/{workflow}/dispatches',
                                              dict(ref=actions.ref, inputs=inputs))['workflow_run_id']))
    for name, run_id in started:
        try:
            result = actions.wait(run_id, deadline)
        except TimeoutError:
            result = '時間切れ'
        notes = findings(logs(actions, run_id))
        good = result == 'success' and not notes
        ok = ok and good
        lines.append(f"- {'通った' if good else '**要確認**'}：{name}（結果 {result}、実行 {run_id}）")
        lines += [f'  - {n}' for n in notes[:8]]
    return ok, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ref', required=True)
    args = ap.parse_args()
    actions = Actions(os.environ['GITHUB_REPOSITORY'], args.ref, os.environ['GH_TOKEN'])
    ok, lines = run(plan(datetime.now(JST)), actions, time.monotonic()+100*60)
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
