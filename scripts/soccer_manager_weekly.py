"""欧州5リーグの監督交代を、週1回のまとめショートの材料にする。"""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import soccer_news_fast as soccer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
JST = timezone(timedelta(hours=9))
WEEK_DAYS = 7
SEASON_START_MONTH = 8
MANAGER_KINDS = ('監督退任', '監督就任')
LEAGUE_NAMES = {'PL': 'プレミアリーグ', 'PD': 'ラ・リーガ', 'SA': 'セリエA',
                'BL1': 'ブンデスリーガ', 'FL1': 'リーグ・アン'}
LEAGUE_ORDER = tuple(LEAGUE_NAMES)
ESPN = {label: code for code, label in soccer.LEAGUES.items()}
LISTING = 'https://www.espn.com/soccer/league/_/name/{}'


def _load(name):
    return json.loads((DATA / name).read_text(encoding='utf-8'))


def _day(value):
    if isinstance(value, datetime):
        stamp = value
    elif isinstance(value, date):
        return value
    else:
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if stamp.tzinfo:
        return stamp.astimezone(JST).date()
    return stamp.date()


def _rows(changes):
    if isinstance(changes, dict):
        return changes.get('changes') or []
    return list(changes or [])


def _label(league):
    return LEAGUE_NAMES.get(league, league or '')


def _short(kind):
    return kind.replace('監督', '')


def _stamp(row):
    day = _day(row['published'])
    return f'{day.month}月{day.day}日'


def _notable_kind(row):
    team = soccer.club_key(row.get('team_en') or '')
    if not team:
        return None
    if any(soccer.club_key(club) == team
           for club in soccer.BIG_CLUBS.get(row.get('league') or '', ())):
        return 'big'
    players = _load('soccer_voice_names.json').get('players') or []
    if any(soccer.club_key(player.get('team_en') or '') == team for player in players):
        return 'japan'
    return None


def _sources(urls, league=None):
    unique = []
    for url in urls:
        if isinstance(url, str) and url.startswith('https://') and url not in unique:
            unique.append(url)
    if len(unique) < 2:
        code = ESPN.get(league or '')
        if code:
            listing = LISTING.format(code)
            if listing not in unique:
                unique.append(listing)
    return unique[:4]


def _counts(rows):
    counts = {}
    for row in rows:
        league = row.get('league') or ''
        counts[league] = counts.get(league, 0) + 1
    return counts


def _ranked(counts):
    def order(league):
        return LEAGUE_ORDER.index(league) if league in LEAGUE_ORDER else len(LEAGUE_ORDER)
    return sorted((league for league in counts if counts[league]),
                  key=lambda league: (-counts[league], order(league)))


def weekly_material(changes, day):
    rows = _rows(changes)
    today = _day(day)
    start = today - timedelta(days=WEEK_DAYS - 1)
    week = [row for row in rows if start <= _day(row['published']) <= today]
    if len(week) < 2:
        return None
    week.sort(key=lambda row: (_day(row['published']), row.get('key') or ''), reverse=True)
    count = len(week)
    season_start = date(today.year if today.month >= SEASON_START_MONTH else today.year - 1,
                        SEASON_START_MONTH, 1)
    season = [row for row in rows if season_start <= _day(row['published']) <= today]
    season_counts = _counts(season)
    total = len(season)
    ranked = _ranked(season_counts)
    top_league = ranked[0] if ranked else ''
    week_counts = _counts(week)
    week_ranked = _ranked(week_counts)
    week_top = week_ranked[0] if week_ranked else ''

    opening = '今週も欧州の監督交代を見ていくのだ！'
    listed = [[row.get('team_jp') or row.get('team_en') or '',
               f'{_short(row.get("kind") or "")} {_stamp(row)}'] for row in week[:5]]
    items = [dict(
        ask=opening,
        text=f'今週は欧州5リーグで監督交代が{count}件あったわ。',
        head='今週の監督交代',
        rows=listed,
        source_names='ESPN',
        sources=_sources([row.get('url') for row in week], week_top),
    )]

    league_rows = [[_label(league), f'{season_counts[league]}件'] for league in ranked]
    items.append(dict(
        ask='今季の合計も気になるのだ？',
        text=f'今季は8月1日から累計{total}件。リーグ別では{_label(top_league)}が'
             f'{season_counts.get(top_league, 0)}件で最も多いわ。',
        head='今季の累計',
        rows=league_rows,
        source_names='ESPN',
        sources=_sources([row.get('url') for row in season], top_league),
    ))

    notable = None
    for row in week:
        why = _notable_kind(row)
        if why:
            notable = (row, why)
            break
    if notable:
        row, why = notable
        team = row.get('team_jp') or row.get('team_en') or ''
        where = '看板クラブ' if why == 'big' else '日本人選手のいるクラブ'
        text = f'今週は{team}の{_short(row.get("kind") or "")}もあったわ。{where}の交代なのよ。'
        c_rows = [['注目のクラブ', team],
                  ['交代', f'{_short(row.get("kind") or "")} {_stamp(row)}']]
        c_sources = _sources([row.get('url')] + [other.get('url') for other in week if other is not row],
                             row.get('league'))
        head = '注目の交代'
    else:
        text = f'今週は{_label(week_top)}の交代が{week_counts.get(week_top, 0)}件で最も多かったわ。'
        c_rows = [['最も多いリーグ', _label(week_top)], ['件数', f'{week_counts.get(week_top, 0)}件']]
        c_sources = _sources([row.get('url') for row in week], week_top)
        head = 'リーグ別の多い順'
    items.append(dict(
        ask='今週で目立った動きはあったのだ？',
        text=text,
        head=head,
        rows=c_rows,
        source_names='ESPN',
        sources=c_sources,
    ))

    return dict(
        checked_on=today.isoformat(),
        title=f'欧州5リーグ 今週の監督交代は{count}件 今季は累計{total}件',
        readings={},
        opening=opening,
        ending=['来週もベンチの動きを追うのだ！', 'そうね。交代の続報が出たら、またまとめるわ。'],
        sub='今週の監督交代',
        hook=dict(score=_label(week_top), result=f'今週{count}件',
                  subject='今週の監督交代', big=str(count), unit='件',
                  note=f'8月1日からの累計は{total}件'),
        items=items,
    )


def confirmed_changes(candidates):
    """soccer_candidates() の候補から、確定した監督交代だけを記録の行にする。"""
    from notability_engine import club_name_jp

    rows = []
    for candidate in candidates:
        report = (candidate.get('detail') or {}).get('article') or {}
        if report.get('kind') not in MANAGER_KINDS or not report.get('confirmed'):
            continue
        team_en = report.get('team_en') or ''
        key = report.get('key') or candidate.get('key') or ''
        if not key:
            continue
        rows.append(dict(
            key=key,
            published=report.get('published') or '',
            league=soccer.LEAGUES.get(report.get('league'), report.get('league') or ''),
            team_en=team_en,
            team_jp=club_name_jp(team_en) if team_en else '',
            kind=report.get('kind') or '',
            headline=report.get('headline') or '',
            url=report.get('url') or '',
        ))
    return rows


def record_changes(path, rows):
    """key で重複を除いて追記する。追加が無ければ書かない。"""
    path = Path(path)
    existing = []
    if path.exists():
        existing = _rows(json.loads(path.read_text(encoding='utf-8')))
    seen = {row.get('key') for row in existing}
    added = [row for row in rows if row.get('key') and row['key'] not in seen]
    if not added:
        return existing, []
    merged = existing + added
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)
    return merged, added
