"""今のクラブの今季分だけを集め、大会別と試合別の数字を照らす。"""
from datetime import datetime
from html import escape
import re

from generate_home import JST, club

API = 'https://site.web.api.espn.com/apis/common/v3/sports/soccer/{}/athletes/{}/'
FIELD = {'totalGoals': '得点', 'goalAssists': 'アシスト', 'totalShots': 'シュート'}
KEEPER = {'saves': 'セーブ', 'goalsConceded': '失点'}


def season(data):
    label = (data.get('season') or {}).get('displayName', '')
    match = re.search(r'\b\d{4}-\d{2}\b', label)
    return match[0] if match else ''


def numbers(keys, values):
    return {k: int(float(v)) for k, v in zip(keys, values) if re.fullmatch(r'\d+(?:\.0+)?', str(v))}


def squad_stats(squad):
    rows = {}
    for a in squad.get('athletes') or []:
        split = (a.get('statistics') or {}).get('splits') or {}
        stats = [s for cat in split.get('categories', []) for s in cat.get('stats', [])]
        rows[a['id']] = numbers([s['name'] for s in stats], [s.get('value') for s in stats])
        rows[a['id']]['keeper'] = (a.get('position') or {}).get('abbreviation') == 'G'
    return rows


def result(event, team):
    # score は勝者が左になる試合があるので、チーム別の得点を使う。
    label = {'W': '勝', 'L': '敗', 'D': '分', 'T': '分'}.get(event.get('gameResult'), '')
    home, away = event.get('homeTeamScore'), event.get('awayTeamScore')
    if home is not None and away is not None:
        if team == event.get('homeTeamId'):
            return f'{label} {home}-{away}'
        if team == event.get('awayTeamId'):
            return f'{label} {away}-{home}'
    return label


def games(log, c):
    filters = {f['name']: str(f.get('value')) for f in log.get('filters', [])}
    expected = dict(team=c['id'], league=c['league'], season=c['season'][:4])
    if any(filters.get(k) != v for k, v in expected.items()):
        return []
    rows = {}
    for group in log.get('seasonTypes') or []:
        for cat in group.get('categories', []):
            for item in cat.get('events', []):
                key = item['eventId']
                e = log.get('events', {}).get(key, {})
                if (e.get('team') or {}).get('id') != c['id'] or not e.get('gameDate'):
                    continue
                day = datetime.fromisoformat(e['gameDate'].replace('Z', '+00:00')).astimezone(JST)
                opponent = (e.get('opponent') or {}).get('displayName', '')
                rows[key] = (day, opponent, result(e, c['id']), numbers(log['names'], item['stats']))
    return sorted(rows.values(), reverse=True, key=lambda r: r[0])


def record(c, name, athlete, squad, overview, log):
    stats = overview.get('statistics') or {}
    current = [s for s in stats.get('splits') or [] if c['season'] and s.get('displayName', '').startswith(c['season']+' ')]
    rows = {}
    for split in current:
        if split.get('teamId') == c['id']:
            values = numbers(stats.get('names', []), split.get('stats', []))
            if values:
                rows[split['leagueSlug']] = values
    league = c['league']
    totals = rows.get(league, {})
    # 同じリーグで移籍した場合、名簿の数字が前所属分を含む可能性がある。
    moved = any(s.get('teamId') != c['id'] and s['leagueSlug'] == league for s in current)
    me = squad[athlete]
    keeper = me['keeper']
    fields = KEEPER if keeper else FIELD
    if totals and not moved:
        for k in ['appearances', *(KEEPER if keeper else ())]:
            if k in me:
                totals[k] = me[k]
    # 出ているのに全部0で返る選手がいる（遠藤航 12/26）。0と「記録なし」を見分けられないので出さない。
    rows = {code: row for code, row in rows.items() if any(row.values())}
    totals = rows.get(league, {})
    rank = None
    goals = totals.get('totalGoals')
    if not keeper and goals and goals == me.get('totalGoals') and not moved:
        rank = 1 + sum(a['totalGoals'] > goals for a in squad.values() if 'totalGoals' in a)
    matches = games(log, c)
    check = '対象外'
    if matches and all(k in totals and all(k in m[3] for m in matches) for k in fields):
        sums = {k: sum(m[3][k] for m in matches) for k in fields}
        if any(v != totals[k] for k, v in sums.items()):
            print(f'::warning::{name} の試合別の合計が大会別と一致しません {sums}')
            check = '不一致'
        else:
            check = 'GK一致' if keeper else '一致'
    return dict(rows=rows, rank=rank, keeper=keeper, check=check,
                games=matches if check in ('一致', 'GK一致') else [], roster={} if moved else me)


def table(head, rows):
    """文字の列は呼び出し側でエスケープする。欠けた数値は呼び出し側で「–」にする。"""
    labels = ''.join(f'<th scope="col">{v}</th>' for v in head)
    body = ''.join('<tr>'+''.join(f'<td>{v}</td>' for v in row)+'</tr>' for row in rows)
    return f'<div class="scroll"><table><thead><tr>{labels}</tr></thead><tbody>{body}</tbody></table></div>'


def render(info, league, names):
    rows = info.get('rows')
    if not rows:
        return []
    fields = KEEPER if info['keeper'] else FIELD
    cols = {'appearances': '出場', 'starts': '先発', **fields}
    if not info['keeper']:
        cols['shotsOnTarget'] = '枠内'
    cols['yellowCards'] = '警告'
    keys = [k for k in cols if any(k in row for row in rows.values())]
    if not keys:
        return []
    data = [[escape(names.get(code, code)), *(rows[code].get(k, '–') for k in keys)]
            for code in sorted(rows, key=lambda code: code != league)]
    if len(data) > 1 and all(k in row for k in cols for row in rows.values()):
        data.append(['合計', *(sum(row[k] for row in rows.values()) for k in keys)])
    body = ['<h2>今季の成績</h2>', table(['大会']+[cols[k] for k in keys], data)]
    if any(k not in row for k in keys for row in rows.values()):
        body.append('<p>「–」は、元の資料に数がない所です。</p>')
    if info['rank']:
        body.append(f'<p>リーグ戦の得点はチームで{info["rank"]}番目です。</p>')
    if info['games']:
        head = ['日付', '対戦', '結果', *fields.values()]
        lines = [[f'{day.month}/{day.day}', escape(club(other)[0]), escape(result), *(stats[k] for k in fields)]
                 for day, other, result, stats in info['games']]
        body += ['<h2>今季リーグ戦の試合ごと（日本時間）</h2>', table(head, lines[:5])]
        if lines[5:]:
            body.append('<details><summary>それ以前の試合</summary>'+table(head, lines[5:])+'</details>')
    return body
