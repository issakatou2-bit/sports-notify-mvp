"""欧州5リーグの監督交代を、週1回のまとめショートの材料にする。"""
from datetime import date, datetime, timedelta, timezone
import argparse
import json
from pathlib import Path

import soccer_news_fast as soccer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
JST = timezone(timedelta(hours=9))
WEEK_DAYS = 7
SEASON_START_MONTH = 8
# 記録を始めた日。これより前の交代は数えていないので、8月からの「今季の累計」とは言わない。
LOG_START = date(2026, 12, 6)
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


def _leaders(counts):
    """件数の多い順。先頭が並んだら並んだリーグを全部返す。"""
    ranked = _ranked(counts)
    if not ranked:
        return [], 0
    top = counts[ranked[0]]
    return [league for league in ranked if counts[league] == top], top


def _leader_text(counts):
    """リーグ別の多い順を、並びも正しく言う一文（めたんの口調）。"""
    leaders, top = _leaders(counts)
    names = '・'.join(_label(league) for league in leaders)
    if len(leaders) == 1:
        return f'{names}が{top}件で最も多いわ。'
    return f'{names}が{top}件ずつで並んでいるわ。'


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
    whole_season = season_start >= LOG_START
    if not whole_season:
        # 記録の最初の日より前は数えていない。今週の分より少なくはならないよう、早い方から数える。
        season_start = min([LOG_START] + [_day(row['published']) for row in rows])
    season = [row for row in rows if season_start <= _day(row['published']) <= today]
    season_counts = _counts(season)
    total = len(season)
    ranked = _ranked(season_counts)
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

    gone = sum(1 for row in week if row.get('kind') == '監督退任')
    came = count - gone
    b_rows = [['退任', f'{gone}件'], ['就任', f'{came}件']]
    b_text = f'内訳は退任が{gone}件、就任が{came}件よ。'
    since = f'{season_start.month}月{season_start.day}日'
    if total > count:
        b_rows.append(['今季の累計' if whole_season else f'累計（{since}から）', f'{total}件'])
        b_text += (f'今季は8月1日から累計{total}件になるわ。' if whole_season else
                   f'{since}から数えると累計{total}件になるわ。')
    items.append(dict(
        ask='辞めた監督と新しく来た監督、どっちが多いのだ？',
        text=b_text,
        head='退任と就任',
        rows=b_rows,
        source_names='ESPN',
        sources=_sources([row.get('url') for row in week], week_top),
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
        text = '今週はリーグ別では' + _leader_text(week_counts)
        c_rows = [[_label(league), f'{week_counts[league]}件'] for league in week_ranked]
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
        title=f'欧州5リーグ 今週の監督交代は{count}件' + (f' 今季は累計{total}件' if whole_season else ''),
        readings={},
        opening=opening,
        ending=['来週もベンチの動きを追うのだ！', 'そうね。交代の続報が出たら、またまとめるわ。'],
        sub='今週の監督交代',
        news=dict(context=dict(team=''), weekly=True),
        publishable=True,
        hook=dict(score=_label(week_top), result=f'今週{count}件',
                  subject='今週の監督交代', big=str(count), unit='件',
                  note=(f'8月1日からの累計は{total}件' if whole_season
                        else f'{season_start.month}月{season_start.day}日からの累計は{total}件')),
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


def topic_key(day):
    return f'news-espn-week-{_day(day):%Y%m%d}'


def main(argv=None):
    """週の材料があれば、話題ショートの流れへ渡す topic と material を書く。"""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--log', type=Path, default=DATA / 'soccer_manager_changes.json')
    ap.add_argument('--day', help='まとめる週の最終日（JST、既定は今日）')
    ap.add_argument('--github-output', type=Path)
    args = ap.parse_args(argv)
    day = date.fromisoformat(args.day) if args.day else datetime.now(JST).date()
    changes = json.loads(args.log.read_text(encoding='utf-8')) if args.log.exists() else []
    data = weekly_material(changes, day)
    if data is None:
        print(f'[info] {day} までの7日の監督交代が2件未満なので作りません')
        return 0
    print(f'[info] {data["title"]}')
    if args.github_output:
        with args.github_output.open('a', encoding='utf-8') as f:
            print('topic=' + topic_key(day), file=f)
            print('material=' + json.dumps(data, ensure_ascii=False, separators=(',', ':')), file=f)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
