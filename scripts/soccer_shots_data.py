"""リーグの今季の全試合から、選手ごとのシュート・得点と、主役のシュート1本ずつの位置を集める。

使い方: python scripts/soccer_shots_data.py --league ger.1 --player "Yuito Suzuki" --club フライブルク --key suzuki-yuito-shots-2026
--kind target は、枠内シュートの回（決定率ではなく、枠に飛んだ割合と1試合あたりの本数）。
集めた物は data/soccer_analysis_topics.json に入り、soccer_national_topics.yml の topic=analysis-<key> で作れる。
"""
import argparse
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
JST = timezone(timedelta(hours=9))
LEAGUES = {'eng.1': 'プレミアリーグ', 'ger.1': 'ブンデスリーガ', 'esp.1': 'ラ・リーガ', 'ita.1': 'セリエA', 'fra.1': 'リーグ・アン'}
# 画面に出す海外の選手の日本語名（一覧に無い物だけ）。
NAMES = {'Christopher Nkunku': 'クリストファー・エンクンク'}


def get(url):
    for wait in (1, 3, 0):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except OSError:
            if not wait:
                raise
            time.sleep(wait)


def months(day):
    """今季（7月始まり）の月。ESPN は日付の範囲の指定を断るので、月ごとに取る。"""
    year = day.year-(day.month < 7)
    month = 7
    while (year, month) <= (day.year, day.month):
        yield f'{year}{month:02d}'
        year, month = (year+1, 1) if month == 12 else (year, month+1)


def japanese_names(root=ROOT):
    found = {p['name_en']: p['name_jp'] for p in json.loads((root/'data/soccer_voice_names.json').read_text(encoding='utf8'))['players']}
    others = json.loads((root/'data/soccer_leaders_names.json').read_text(encoding='utf8'))['players']
    return {k: v['name'] for k, v in others.items()} | found | NAMES


def shot(play):
    """シュートなら1本分の記録。オウンゴールと、シュートの印が付いたファウルの行（401876375 の43分）は数えない。"""
    kind = (play.get('type') or {}).get('type') or ''
    if not play.get('participants') or 'own' in kind or (play.get('text') or '').startswith('Foul') or not ('shot' in kind or kind.startswith(('goal', 'penalty'))):
        return None
    return dict(id=play['id'], who=play['participants'][0]['athlete']['displayName'], x=play.get('fieldPositionX'), y=play.get('fieldPositionY'),
                goal=kind.startswith('goal') or 'scored' in kind, on=kind.startswith('goal') or kind in ('shot-on-target', 'penalty---scored', 'penalty---saved'),
                head='header' in (play.get('text') or ''), inside='outside the box' not in (play.get('text') or ''))


def totals(summaries):
    """選手ごとの合計と、位置つきのシュート。試合ごとの公式の合計と本数が違えば止める。"""
    players, shots = {}, []
    for summary in summaries:
        here = {}
        for row in summary['commentary']:
            made = shot(row.get('play') or {})
            if made:
                here[made.pop('id')] = made
        official = 0
        for team in summary['rosters']:
            for row in team.get('roster', []):
                stats = {s['name']: s.get('value') or 0 for s in row.get('stats', [])}
                if not stats.get('appearances'):
                    continue
                one = players.setdefault(row['athlete']['id'], dict(name=row['athlete']['displayName'], games=0, shots=0, on_target=0, goals=0))
                one['club'] = team['team']['displayName']      # 今のクラブ（最後に出た試合）
                one['games'] += 1
                one['shots'] += int(stats.get('totalShots', 0))
                one['on_target'] += int(stats.get('shotsOnTarget', 0))
                one['goals'] += int(stats.get('totalGoals', 0))
                official += int(stats.get('totalShots', 0))
        if official != len(here):
            raise ValueError(f"試合 {summary['header']['id']} のシュートの本数が合いません: 合計{official} 位置つき{len(here)}")
        shots += here.values()
    return list(players.values()), shots


def collect(league, day):
    ids, last = {}, ''
    for month in months(day):
        for event in get(f'{API}{league}/scoreboard?dates={month}&limit=400').get('events', []):
            if event['status']['type'].get('completed'):
                ids[event['id']] = 1
                last = max(last, datetime.fromisoformat(event['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat())
    with ThreadPoolExecutor(4) as pool:
        return last, *totals(pool.map(lambda i: get(f'{API}{league}/summary?event={i}'), ids))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--league', choices=LEAGUES, required=True)
    ap.add_argument('--player', required=True, help='ESPN の英語名')
    ap.add_argument('--club', required=True, help='クラブの日本語名')
    ap.add_argument('--key', required=True)
    ap.add_argument('--kind', choices=('rate', 'target'), default='rate')
    ap.add_argument('--topics', type=Path, default=ROOT/'data/soccer_analysis_topics.json')
    args = ap.parse_args(argv)
    import soccer_shots_story as story
    today = datetime.now(JST).date()
    last, players, shots = collect(args.league, today)
    names = japanese_names()
    keys = ('x', 'y', 'goal', 'inside')+(('on', 'head') if args.kind == 'target' else ())
    mine = [{k: s[k] for k in keys} for s in shots if s['who'] == args.player]
    m = (story.target_material if args.kind == 'target' else story.material)(LEAGUES[args.league], players, mine, names[args.player], args.club, last, names)
    data = json.loads(args.topics.read_text(encoding='utf8'))
    data['events'][args.key] = dict(checked_on=today.isoformat(), league=m['league'], shots=m)
    doc = story.narration(m, f'analysis-{args.key}', data['events'][args.key])
    args.topics.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(doc['title'])
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    raise SystemExit(main())
