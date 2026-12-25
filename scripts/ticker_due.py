"""予定の時刻を過ぎても始まっていない回を起こす（news_ticker.yml が5分ごとに呼ぶ）。

GitHub の定時の起動は毎日3〜8時間遅れていた（12/19〜12/23 の実行記録。朝の結果は 7:20 の予定が 10〜12時台、
「1日3本」の見張りは 16:30 と 21:40 の予定が日付をまたいだ後）。GitHub の定時は拾い直しとして残す。
遅れて来た定時と重なっても、投稿の台帳が同じ回を2度上げない。
見本の回は数えない。投稿まで進まずに失敗した回は1度だけ起こし直す（週1の長編が 11/30〜12/21 の4週、失敗のまま残った）。
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import soccer_results_clock as results_clock

JST = results_clock.JST
WINDOW = timedelta(minutes=150)      # これより遅れたら起こさない（公開時刻の意味が変わるため、遅れた定時に任せる）
MAKING = timedelta(minutes=35)       # 朝の結果を作って上げ終わるまでの見込み。予約はこれより先にする


def results_inputs(now):
    """朝の結果：定時と同じ日付と予約時刻を、手で起こす時の入力で渡す。"""
    hour, minute = map(int, results_clock.CONFIG['publish_jst'].split(':'))
    at = max(now.replace(hour=hour, minute=minute), now+MAKING)
    return dict(date=results_clock.target_day(now, scheduled=True).isoformat(), publish='true', publish_at=at.strftime('%H:%M'))


# (日本時間, 曜日 0=月（None は毎日）, ワークフロー, 入力, 公開の切替)
TIMES = (
    ('07:20', None, 'soccer_results.yml', results_inputs, 'SOCCER_RESULTS_PUBLISH'),
    ('08:30', None, 'soccer_scorer_recheck.yml', None, None),
    ('09:15', 0, 'soccer_weekly_long.yml', lambda now: dict(render_only='false'), None),
    ('12:30', None, 'soccer_club_topics.yml', None, None),
    ('16:20', None, 'thumbnail_retry.yml', None, None),
    ('16:30', None, 'daily_floor.yml', None, None),
    ('17:30', None, 'soccer_club_topics.yml', None, None),
    ('20:00', None, 'soccer_scorer_recheck.yml', None, None),
    ('21:40', None, 'daily_floor.yml', None, None),
    ('22:20', None, 'rehearsal.yml', None, None),
)
# (ワークフロー, 間, 入力, 起こす時間帯〔日本時間の時〕)
EVERY = (
    ('soccer_goal_short.yml', timedelta(minutes=28), {}, range(24)),     # ゴール速報は30分おき
    # 話題のショートのSNS配信は1時間おき。12/25 は 17:41〜19:41 の定時が1度も起きなかった。
    ('topic_sns.yml', timedelta(minutes=58), dict(mode='publish'), range(8, 24)),
)
SAMPLE = '見本'                       # 見本の回の表示名の頭（各ワークフローの run-name）
UPLOAD = 'Upload to YouTube'          # 投稿の段の名前。ここへ進んだ回は、失敗でも起こし直さない（二重の投稿を防ぐ）
BUSY = timedelta(minutes=45)         # これより前から終わらない回は、止まった待ちとして数えない


def due(now, runs, setting=os.getenv):
    """今起こす回の [(ワークフロー, 入力)]。runs(名前) は main の最近の回の [(始まった時刻, 'busy'・'done'・'failed')]。"""
    found = []
    for clock, weekday, flow, inputs, switch in TIMES:
        hour, minute = map(int, clock.split(':'))
        planned = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if not planned <= now < planned+WINDOW or weekday not in (None, now.weekday()) or switch and setting(switch) != 'true':
            continue
        states = [state for at, state in runs(flow) if at >= planned]
        if states in ([], ['failed']):
            found.append((flow, inputs(now) if inputs else {}))
    for flow, gap, inputs, hours in EVERY:
        if now.hour in hours and not any(now-at < (BUSY if state == 'busy' else gap) for at, state in runs(flow)):
            found.append((flow, dict(inputs)))
    return found


def gh(*args):
    return subprocess.run(['gh', *args], capture_output=True, text=True, encoding='utf8', check=True, timeout=60).stdout


def recent(flow):
    rows = json.loads(gh('run', 'list', '--workflow', flow, '--branch', 'main', '--limit', '20', '--json', 'createdAt,status,conclusion,displayTitle,event,databaseId'))
    return [(datetime.fromisoformat(r['createdAt'].replace('Z', '+00:00')).astimezone(JST), state(r)) for r in rows
            if not r['displayTitle'].startswith(SAMPLE) and r['event'] != 'workflow_run']


def state(row):
    """手で取り消した回と、投稿の段へ進んだ回は、失敗でも 'done'（起こし直さない）。"""
    if row['status'] != 'completed':
        return 'busy'
    if row['conclusion'] not in ('failure', 'timed_out', 'startup_failure'):
        return 'done'
    jobs = json.loads(gh('run', 'view', str(row['databaseId']), '--json', 'jobs'))['jobs']
    reached = any(step['name'] == UPLOAD and step['conclusion'] != 'skipped' for job in jobs for step in job.get('steps') or ())
    return 'done' if reached else 'failed'


def main():
    now = datetime.now(JST)
    broken = set()

    def runs(flow):
        try:
            return recent(flow)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            print(f'{now:%H:%M} 記録を読めないので見送り: {flow}（{type(exc).__name__}）')
            broken.add(flow)
            return []
    for flow, inputs in due(now, runs):
        if flow in broken:
            continue
        try:
            gh('workflow', 'run', flow, '--ref', 'main', *(part for key, value in inputs.items() for part in ('-f', f'{key}={value}')))
            print(f'{now:%H:%M} 予定の回を起動: {flow} {inputs or ""}')
        except (subprocess.SubprocessError, OSError) as exc:
            print(f'{now:%H:%M} 起動できませんでした: {flow}（{type(exc).__name__}）')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
