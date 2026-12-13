"""Compare published Japanese players' goal and assist counts with ESPN."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from soccer_results import ESPN, LEAGUES, fetch_json, integer, resolve_player, utc
from video_visibility import is_public

ROOT = Path(__file__).resolve().parents[1]
KINDS = (
    'soccer_goal_short', 'soccer_results', 'soccer_now', 'soccer_week',
    'soccer_weekly', 'soccer_cup_long', 'soccer_national',
)
STATS = {'goals': 'totalGoals', 'assists': 'goalAssists'}
WINDOW = timedelta(hours=72)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def snapshot(kind, material):
    """Keep the published figures before daily material is replaced."""
    if kind == 'soccer_national':
        if material.get('mode') != 'result' or not material.get('goals_complete'):
            return []
        game = material['game']
        scorers = Counter(
            (g['athlete_id'], g['name'], g['name_en']) for g in material['goals']
            if g.get('name') and not g.get('own_goal') and g['team_id'] != game['opponent_id']
        )
        return [dict(event_id=game['id'], league='FRIENDLY', match=f"日本 対 {game['opponent']}",
                     players=[dict(athlete_id=pid, name=name, name_en=en, goals=count)
                              for (pid, name, en), count in scorers.items()])] if scorers else []

    games = material.get('rows' if kind == 'soccer_cup_long' else 'games', [])
    matches = []
    for game in games:
        players = [
            {k: p.get(k) for k in ('athlete_id', 'name', 'name_en', *STATS)}
            for p in game.get('players', [])
            if p.get('status') != 'none' and any(p.get(stat) is not None for stat in STATS)
        ]
        if players:
            home, away = game['home'], game['away']
            score = game['score']
            match = f"{home['name_jp']} {score['home']}-{score['away']} {away['name_jp']}"
            matches.append(dict(event_id=str(game['id']), league=game.get('league'),
                                match=match, players=players))
    return matches


def match_records(kind, key, video, results):
    if 'soccer_scorer_snapshot' in video:
        return video['soccer_scorer_snapshot']
    if kind in ('soccer_goal_short', 'soccer_now') and ':' in key:
        event_id = key.rsplit(':', 1)[-1]
        games = [g for g in results.get('games', []) if str(g['id']) == event_id]
        return snapshot(kind, {'games': games}) or None
    if kind == 'soccer_results' and key == results.get('date_jst'):
        return snapshot(kind, results) or None
    return None


def espn_events(summary):
    events = []
    for event in summary.get('keyEvents') or []:
        kind = event.get('type') or {}
        label = kind.get('text') or 'Goal'
        own = (event.get('ownGoal') or str(kind.get('id')) == '97'
               or kind.get('type') == 'own-goal' or label.casefold() == 'own goal')
        if event.get('shootout') or not (own or event.get('scoringPlay')):
            continue
        people = event.get('participants') or []
        athlete = ((people[0].get('athlete') or {}) if people else
                   (event.get('athletesInvolved') or [{}])[0])
        name = athlete.get('displayName') or athlete.get('fullName')
        minute = (event.get('clock') or {}).get('displayValue', '')
        detail = f"{'Own Goal' if own else label} {name}" if name else event.get('text') or label
        events.append(f'{minute} {detail}'.strip())
    return events


def recheck(videos, results, leagues, now, fetch=fetch_json):
    report = {'mismatches': [], 'omissions': []}
    summaries = {}
    result_leagues = {str(g['id']): g.get('league') for g in results.get('games', [])}
    for kind in KINDS:
        for key, video in videos.get(kind, {}).items():
            video_id = video.get('video_id')
            if not video_id:
                continue
            label = f'{kind}/{key} ({video_id})'

            def omit(reason):
                report['omissions'].append(f'[omit] {label} {reason}')

            try:
                published = utc(video.get('publish_at') or video.get('published_at'))
            except ValueError:
                omit('公開時刻不明')
                continue
            if not timedelta(0) <= now - published <= WINDOW or not is_public(video, now):
                continue
            matches = match_records(kind, key, video, results)
            if matches is None:
                omit('公開時の試合・選手成績が見つかりません')
                continue
            for match in matches:
                event_id = match['event_id']
                league = match.get('league') or result_leagues.get(event_id)
                slug = league if league in leagues.values() else leagues.get(league)
                if not slug or not re.fullmatch(r'[0-9]+', event_id):
                    omit(f'{event_id} ESPNのリーグまたは試合ID不明')
                    continue
                url = f'{ESPN}/{slug}/summary?event={event_id}'
                if url not in summaries:
                    try:
                        summary = fetch(url)
                        if not isinstance(summary, dict) or not summary.get('rosters'):
                            raise ValueError('選手名簿なし')
                        if str((summary.get('header') or {}).get('id', event_id)) != event_id:
                            raise ValueError('試合IDが不一致')
                        summaries[url] = summary
                    except (OSError, ValueError) as error:
                        summaries[url] = str(error)
                summary = summaries[url]
                if isinstance(summary, str):
                    omit(f'{event_id} ESPN取得失敗 ({summary})')
                    continue
                rows = [row for group in summary['rosters'] for row in group.get('roster', [])]
                for player in match['players']:
                    athlete_id = player.get('athlete_id')
                    if athlete_id:
                        found = [r for r in rows if str((r.get('athlete') or {}).get('id')) == str(athlete_id)]
                        row = found[0] if len(found) == 1 else None
                    else:
                        row = resolve_player(rows, player.get('name_en'))
                    name = player['name']
                    if row is None:
                        omit(f'{event_id} {name} ESPNの選手を照合できません')
                        continue
                    stats = {s['name']: integer(s.get('value', s.get('displayValue')))
                             for s in row.get('stats', [])}
                    before = {stat: player.get(stat) for stat in STATS}
                    current = {stat: stats.get(field) for stat, field in STATS.items()}
                    comparable = [s for s in STATS if before[s] is not None and current[s] is not None]
                    if any(before[s] is not None and current[s] is None for s in STATS):
                        omit(f'{event_id} {name} ESPNの得点・アシストの一部または全部が欠測')
                    if any(before[s] != current[s] for s in comparable):
                        report['mismatches'].append(dict(
                            video_id=video_id, title=video.get('title', ''), event_id=event_id,
                            match=match['match'], player=name, before=before, current=current,
                            espn_url=url, espn_events=espn_events(summary)))
    return report


def format_mismatch(row):
    def counts(stats):
        return '・'.join(f'{stats[k] if stats[k] is not None else "?"}{label}'
                        for k, label in (('goals', '得点'), ('assists', 'アシスト')))

    return (
        f"{row['video_id']} {row['title']}\n"
        f"{row['match']} (ESPN {row['event_id']}) / {row['player']}\n"
        f"公開時 {counts(row['before'])} → 現在 {counts(row['current'])}\n"
        + '\n'.join([*row['espn_events'], row['espn_url']])
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='結果をJSONで標準出力に出す')
    args = parser.parse_args()
    registry = read(ROOT / 'data/soccer_competitions.json')['competitions']
    leagues = dict(LEAGUES, FRIENDLY='fifa.friendly', **{c['code']: c['espn'] for c in registry if c.get('espn')})
    report = recheck(read(ROOT / 'data/published_videos.json'), read(ROOT / 'data/soccer_results.json'),
                     leagues, datetime.now(timezone.utc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for omission in report['omissions']:
            print(omission)
        for mismatch in report['mismatches']:
            print(format_mismatch(mismatch))
        print(f"食い違い {len(report['mismatches'])}件")
    return int(bool(report['mismatches']))


if __name__ == '__main__':
    raise SystemExit(main())
