"""リーグの今季の全試合から、選手ごとのシュート・得点と、主役のシュート1本ずつの位置を集める。

使い方: python scripts/soccer_shots_data.py --league ger.1 --player "Yuito Suzuki" --club フライブルク --key suzuki-yuito-shots-2026
--kind target は、枠内シュートの回（決定率ではなく、枠に飛んだ割合と1試合あたりの本数）。
--kind together は、同じクラブの日本人3人がそろって先発した試合と、ほかの試合の比べ。--player に英語名を「,」でつなぐ（1人目が背番号の主役）。
--kind starter は、1人が先発した試合と、先発しなかった試合の比べ。--report に放出などの報道（YYYY-MM-DD:媒体の名前）を渡す。
--kind lower は、上位にいるクラブが、順位表の下半分の相手から勝点を落としていない理由の回。主役の得点した試合も並べる。
--kind duel は、まだ得点の無い選手と、次の試合の相手の日本人キーパーの回。--player に2人の英語名を「,」でつなぐ（打つ側、キーパー）。
--kind fouled は、受けたファウルの回（1試合あたりの回数・受けた場所・チームの中での多さ）。--until と --next を付けると、足りない日の作り置きになる。
集めた物は data/soccer_analysis_topics.json に入り、soccer_national_topics.yml の topic=analysis-<key> で作れる。
"""
import argparse
import json
import re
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
NAMES = {'Amine El Ouazzani': 'アミン・エルワザニ',
         'Adam Daghim': 'アダム・ダギム', 'Christopher Nkunku': 'クリストファー・エンクンク', 'Nicolás Capaldo': 'ニコラス・カパルド', 'Maurice Krattenmacher': 'モーリス・クラッテンマッハー',
         'Kou Itakura': '板倉滉', 'Joel Chima Fujita': '藤田譲瑠チマ', 'Kento Shiogai': '塩貝健人', 'Hennes Behrens': 'ヘネス・ベーレンス', 'Ezequiel Fernández': 'エセキエル・フェルナンデス', 'Maximilian Eggestein': 'マキシミリアン・エッゲシュタイン',
         'Gregor Kobel': 'グレゴール・コーベル', 'Oliver Baumann': 'オリバー・バウマン', 'Miro Muheim': 'ミロ・ムハイム',
         'Caoimhín Kelleher': 'クィービーン・ケレハー', 'James Trafford': 'ジェームズ・トラフォード', 'Emiliano Martínez': 'エミリアーノ・マルティネス', 'Carl Rushworth': 'カール・ラッシュワース'}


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


def months(day, back=0):
    """今季（7月始まり）の月。back は、さかのぼる季の数。ESPN は日付の範囲の指定を断るので、月ごとに取る。"""
    year = day.year-(day.month < 7)-back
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


def fouled(summaries):
    """選手ごとの受けたファウルの合計と、1回ずつの位置。位置は受けた側から見た向き（100が相手のゴール）に直す。

    ESPN の位置はファウルをした側から見た向き（1部の全試合で「自陣で受けた」の行は x が50より大きい）。
    """
    players, spots = {}, []
    for summary in summaries:
        here = {}
        for row in summary['commentary']:
            play = row.get('play') or {}
            who = play.get('participants') or []
            if (play.get('type') or {}).get('type') == 'foul' and len(who) > 1:
                here[play['id']] = dict(who=who[1]['athlete']['displayName'], x=round(100-play['fieldPositionX'], 1), y=round(100-play['fieldPositionY'], 1))
        spots += here.values()
        for team in summary['rosters']:
            for row in team.get('roster', []):
                stats = {s['name']: s.get('value') or 0 for s in row.get('stats', [])}
                if not stats.get('appearances'):
                    continue
                one = players.setdefault(row['athlete']['id'], dict(name=row['athlete']['displayName'], games=0, fouled=0))
                one['club'] = team['team']['displayName']
                one['games'] += 1
                one['fouled'] += int(stats.get('foulsSuffered', 0))
    return list(players.values()), spots


def results(summaries, keeper, club):
    """1部の全試合の結果と、キーパーの記録。keeper は英語名、club は画面に出す短い日本語名。"""
    import soccer_shots_story as story
    games, saves, conceded, own = [], 0, 0, 0
    for summary in summaries:
        one = summary['header']['competitions'][0]
        sides = {t['team']['id']: dict(club=story.label(t['team']['displayName']), goals=int(t['score'])) for t in one['competitors']}
        when = datetime.fromisoformat(one['date'].replace('Z', '+00:00'))
        game = dict(day=when.astimezone(JST).date().isoformat(), start=when.isoformat(), sides=list(sides.values()), keeper=None)
        for team in summary['rosters']:
            for row in team.get('roster', []):
                stats = {s['name']: s.get('value') or 0 for s in row.get('stats', [])}
                own += int(stats.get('ownGoals', 0))
                if (row.get('position') or {}).get('abbreviation') != 'G' or not stats.get('appearances'):
                    continue
                saves, conceded = saves+int(stats['saves']), conceded+int(stats['goalsConceded'])
                if row['athlete']['displayName'] == keeper and sides[team['team']['id']]['club'] == club:
                    theirs = sum(int(s.get('value') or 0) for r in team['roster'] for s in r.get('stats', []) if s['name'] == 'ownGoals')
                    game['keeper'] = dict(starter=bool(row.get('starter')), saves=int(stats['saves']), conceded=int(stats['goalsConceded'])-theirs)
        games.append(game)
    return sorted(games, key=lambda g: g['start']), dict(saves=saves, conceded=conceded-own)


def together(summaries, players, club):
    """1部の全試合の結果と、club の試合での players（英語名）の先発・アシスト・シュートの本数、アシストの一番多い選手。"""
    import soccer_shots_story as story
    games, assists = [], {}
    for summary in summaries:
        one = summary['header']['competitions'][0]
        when = datetime.fromisoformat(one['date'].replace('Z', '+00:00'))
        sides = {t['team']['id']: dict(club=story.label(t['team']['displayName']), goals=int(t['score'])) for t in one['competitors']}
        game = dict(day=when.astimezone(JST).date().isoformat(), start=when.isoformat(), sides=list(sides.values()))
        for team in summary['rosters'] if club in [s['club'] for s in sides.values()] else ():
            rows = {r['athlete']['displayName']: (bool(r.get('starter')), {s['name']: int(s.get('value') or 0) for s in r.get('stats', [])}) for r in team['roster']}
            shots = sum(s.get('totalShots', 0) for _, s in rows.values())
            if sides[team['team']['id']]['club'] != club:
                game['faced'] = shots
                continue
            game.update(shots=shots, starts=[rows.get(p, (False, {}))[0] for p in players], assists=[rows.get(p, (False, {}))[1].get('goalAssists', 0) for p in players],
                        goals=[rows.get(p, (False, {}))[1].get('totalGoals', 0) for p in players], played=[rows.get(p, (False, {}))[1].get('appearances', 0) for p in players])
            for name, (_, stats) in rows.items():
                assists[name] = assists.get(name, 0)+stats.get('goalAssists', 0)
        games.append(game)
    return sorted(games, key=lambda g: g['start']), assists


def lower(summaries, player, club):
    """together と同じ全試合の結果と、club の選手ごとの得点。"""
    import soccer_shots_story as story
    rows, goals = list(summaries), {}
    for summary in rows:
        for team in summary['rosters']:
            if story.label(team['team']['displayName']) == club:
                for row in team.get('roster', []):
                    name = row['athlete']['displayName']
                    goals[name] = goals.get(name, 0)+sum(int(s.get('value') or 0) for s in row.get('stats', []) if s['name'] == 'totalGoals')
    return together(rows, [player], club)[0], goals


def duel(summaries, keeper, clubs):
    """1部の全試合の結果と、位置つきのシュート全部と、keeper が出た試合で相手が枠に飛ばしたシュート。clubs は（打つ側、キーパー側）の短い日本語名。"""
    import soccer_shots_story as story
    rows = list(summaries)
    games, _ = together(rows, [keeper], clubs[1])
    players, shots = totals(rows)
    faced, official = [], 0
    for summary in rows:
        club = {r['athlete']['displayName']: story.label(t['team']['displayName']) for t in summary['rosters'] for r in t.get('roster', [])}
        stats = next(({s['name']: int(s.get('value') or 0) for s in r.get('stats', [])} for t in summary['rosters'] for r in t.get('roster', [])
                      if r['athlete']['displayName'] == keeper and club[keeper] == clubs[1]), {})
        if not stats.get('appearances'):
            continue
        here = {m['id']: m for m in (shot(row.get('play') or {}) for row in summary['commentary']) if m and m['on'] and club[m['who']] != clubs[1]}
        official += stats['saves']
        faced.append(list(here.values()))
    return games, dict(players=players, shots=shots, faced=faced, official=official)


def late(summaries, player, club):
    """1部の全試合の結果と、試合を決めた勝ち越し点（その後は追いつかれなかった得点）の一覧と、player の試合ごとの出番。"""
    import soccer_shots_story as story
    rows = sorted(summaries, key=lambda s: s['header']['competitions'][0]['date'])
    winners, outings = [], []
    for summary in rows:
        one = summary['header']['competitions'][0]
        day = datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat()
        final = {story.label(t['team']['displayName']): int(t['score']) for t in one['competitors']}
        home = {r['athlete']['displayName']: story.label(t['team']['displayName']) for t in summary['rosters'] for r in t.get('roster', [])}
        score, lead = dict.fromkeys(final, 0), None
        for event in summary['keyEvents']:
            if not event.get('scoringPlay'):
                continue
            kind, who = event['type']['type'], event['participants'][0]['athlete']['displayName']
            own = kind == 'own-goal'
            side = next(c for c in final if (c == home[who]) != own)
            other = next(c for c in final if c != side)
            score[side] += 1
            if score[side] == score[other]:
                lead = None
            elif score[side] == score[other]+1:
                lead = dict(day=day, who=who, club=side, rival=other, clock=event['clock']['displayValue'], own=own, head='header' in kind, score=f'{final[side]}-{final[other]}')
        if score != final:
            raise ValueError(f"試合 {summary['header']['id']} の得点の数が合いません: {score} {final}")
        if lead:
            winners.append(lead)
        row = next((r for t in summary['rosters'] for r in t.get('roster', []) if r['athlete']['displayName'] == player and home[player] == club), None)
        stats = {s['name']: s.get('value') or 0 for s in (row or {}).get('stats', [])}
        if stats.get('appearances'):
            clock = {i: e['clock']['displayValue'] for e in summary['keyEvents'] if e['type']['type'] == 'substitution' for i, p in enumerate(e['participants']) if p['athlete']['displayName'] == player}
            outings.append(dict(day=day, rival=next(c for c in final if c != club), start=bool(row.get('starter')), into=clock.get(0), out=clock.get(1), goals=int(stats.get('totalGoals', 0))))
    return together(rows, [player], club)[0], dict(winners=winners, outings=outings)


def reach(summaries, players, club):
    """今季の警告の数（1試合で2枚の退場は積み重ねに入らない）と、players が警告を受けた試合の出番と時間。"""
    import soccer_shots_story as story
    rows = sorted(summaries, key=lambda s: s['header']['competitions'][0]['date'])
    people, cards = {}, {p: [] for p in players}
    for summary in rows:
        one = summary['header']['competitions'][0]
        day = datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat()
        for team in summary['rosters']:
            side = story.label(team['team']['displayName'])
            for row in team.get('roster', []):
                stats, who = {s['name']: s.get('value') or 0 for s in row.get('stats', [])}, row['athlete']['displayName']
                if not stats.get('yellowCards') or stats.get('redCards'):
                    continue
                person = people.setdefault(row['athlete']['id'], dict(name=who, yellow=0))
                person['yellow'] += 1
                person['club'] = side
                if who in cards and side == club:
                    def clock(kind, place):
                        return next((e['clock']['displayValue'] for e in summary['keyEvents'] if e['type']['type'] == kind and any(i == place and q['athlete']['displayName'] == who for i, q in enumerate(e['participants']))), None)
                    cards[who].append(dict(day=day, rival=next(c for c in (story.label(t['team']['displayName']) for t in one['competitors']) if c != club), start=bool(row.get('starter')),
                                           into=clock('substitution', 0) if not row.get('starter') else None, out=clock('substitution', 1), clock=clock('yellow-card', 0)))
    return together(rows, [players[0]], club)[0], dict(people=list(people.values()), cards=cards)


HEADER = re.compile(r'(?:Goal! .*?\d+\. |Attempt (?:missed|saved|blocked)\. )?(.+?) \(([^()]+)\) (?:header|hits the .+? with a header)')


def headers(summary):
    """1試合の、本人がヘディングで打ったシュート。{クラブ: [(分の表示, 得点か, コーナーキックからか)]}。頭でのパスは数えない。"""
    import soccer_shots_story as story
    who = {row['athlete']['displayName']: story.label(team['team']['displayName']) for team in summary['rosters'] for row in team.get('roster', [])}
    texts = list(dict.fromkeys(((c.get('time') or {}).get('displayValue', ''), c['text']) for c in summary['commentary']))
    votes, made = {}, {club: [] for club in who.values()}
    for _, text in texts:                    # 実況のクラブ名は名簿と書き方が違うので、選手の名前で突き合わせる
        for name, club in re.findall(r'([^.()]+?) \(([^()]+)\)', text):
            side = next((c for w, c in who.items() if name.strip().endswith(w)), None)
            if side:
                votes.setdefault(club, []).append(side)
    for clock, text in texts:
        hit = HEADER.match(text)
        if 'header' in text and not hit:
            raise ValueError(f'ヘディングの文が読めません: {text}')
        if hit:
            sides = votes[hit[2]]
            made[max(set(sides), key=sides.count)].append((clock, text.startswith('Goal!'), 'following a corner' in text))
    return made


def height(summaries, player, club, official=()):
    """player がピッチにいた時間といない時間の、相手のヘディングのシュート。リーグ全体の本数も返す。
    official は、リーグの公式記録では得点なのに ESPN ではオウンゴールになっているシュートの (日, 分)。"""
    import soccer_shots_story as story
    rows = sorted(summaries, key=lambda s: s['header']['competitions'][0]['date'])
    mine, total = [], 0
    for summary in rows:
        made = headers(summary)
        total += sum(map(len, made.values()))
        if club not in made:
            continue
        rival = next(c for c in made if c != club)
        row = next((r for t in summary['rosters'] if story.label(t['team']['displayName']) == club for r in t['roster'] if r['athlete']['displayName'] == player), None)

        def clock(place):
            return next((story.minute(e['clock']['displayValue']) for e in summary['keyEvents'] if e['type']['type'] == 'substitution' and any(i == place and q['athlete']['displayName'] == player for i, q in enumerate(e['participants']))), None)
        start, into, out = bool(row and row.get('starter')), clock(0), clock(1)
        since, until = (0, out or 90) if start else (into, out or 90) if into is not None else (90, 90)
        there = lambda at: since < until and since <= min(90, int(at.split("'")[0])) <= until
        one = summary['header']['competitions'][0]
        day = datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat()
        for at in (at for when, at in official if when == day):
            hits = [i for i, h in enumerate(made[rival]) if h[0].replace("'", '') == at and not h[1]]
            if len(hits) != 1:
                raise ValueError(f'公式記録で得点になっているシュートが見つかりません: {day} {at}分')
            made[rival][hits[0]] = (made[rival][hits[0]][0], True, made[rival][hits[0]][2])
        mine.append(dict(day=day, rival=rival, start=start, minutes=until-since,
                         heads=[dict(clock=at.replace("'", ''), on=there(at), goal=goal, corner=corner) for at, goal, corner in made[rival]]))
    return together(rows, [player], club)[0], dict(mine=mine, league=dict(heads=total, sides=2*len(rows)))


def without(summaries, player, club):
    """player が出た試合と出ていない試合の、club の得点とシュート。people はリーグ全員の得点とアシスト。"""
    import soccer_shots_story as story
    rows = sorted(summaries, key=lambda s: s['header']['competitions'][0]['date'])
    mine, people = [], {}
    for summary in rows:
        one = summary['header']['competitions'][0]
        for team in summary['rosters']:
            stats = {r['athlete']['id']: (r['athlete']['displayName'], {s['name']: int(s.get('value') or 0) for s in r.get('stats', [])}) for r in team.get('roster', [])}
            for who, (name, s) in stats.items():
                person = people.setdefault(who, dict(name=name, goals=0, assists=0))
                person['goals'] += s.get('totalGoals', 0)
                person['assists'] += s.get('goalAssists', 0)
            if story.label(team['team']['displayName']) == club:
                mine.append(dict(day=datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat(), played=any(n == player and s.get('appearances') for n, s in stats.values()),
                                 shots=sum(s.get('totalShots', 0) for _, s in stats.values()), on_target=sum(s.get('shotsOnTarget', 0) for _, s in stats.values())))
    return together(rows, [player], club)[0], dict(mine=mine, people=list(people.values()))


def iron(summaries, player, club):
    """今季と、その前の季の先発の数。今季は player が続けて先発した試合の数までで、どのクラブも同じ数の試合で数える。"""
    import soccer_shots_story as story
    rows = sorted(summaries, key=lambda s: s['header']['competitions'][0]['date'])

    def season(summary):
        date = summary['header']['competitions'][0]['date']
        return int(date[:4])-(int(date[5:7]) < 7)
    now, mine = season(rows[-1]), []
    for summary in rows:
        for team in summary['rosters']:
            if story.label(team['team']['displayName']) == club:
                row = next((r for r in team.get('roster', []) if r['athlete']['displayName'] == player), None)
                stats = {s['name']: s.get('value') or 0 for s in (row or {}).get('stats', [])}
                one = summary['header']['competitions'][0]
                mine.append(dict(season=season(summary), day=datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat(),
                                 rival=next(c for c in (story.label(t['team']['displayName']) for t in one['competitors']) if c != club), start=bool(row and row.get('starter')), off=bool(row and row.get('subbedOut')), yellow=int(stats.get('yellowCards', 0)), red=int(stats.get('redCards', 0))))
    line = next(i for i, g in enumerate(g for g in mine if g['season'] == now) if not g['start'])
    played, starts = {}, {}
    for summary in rows:
        for team in summary['rosters']:
            key = season(summary), team['team']['id']
            played[key] = played.get(key, 0)+1
            for row in team.get('roster', []) if key[0] < now or played[key] <= line else ():
                if row.get('starter'):
                    one = starts.setdefault(row['athlete']['id'], dict(name=row['athlete']['displayName'], starts=0))
                    one['starts'] += 1
                    one['club'] = story.label(team['team']['displayName'])
    if any(n < line for (s, _), n in played.items() if s == now):
        raise ValueError(f'今季の試合が{line}に足りないクラブがあります')
    return together([s for s in rows if season(s) == now], [player], club)[0], dict(mine=mine, starts=list(starts.values()))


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


def collect(league, day, count=totals, back=0):
    ids, last = {}, ''
    for month in months(day, back):
        for event in get(f'{API}{league}/scoreboard?dates={month}&limit=400').get('events', []):
            if event['status']['type'].get('completed'):
                ids[event['id']] = 1
                last = max(last, datetime.fromisoformat(event['date'].replace('Z', '+00:00')).astimezone(JST).date().isoformat())
    with ThreadPoolExecutor(4) as pool:
        return last, *count(pool.map(lambda i: get(f'{API}{league}/summary?event={i}'), ids))


def jersey(league, player):
    """ESPN の選手登録の背番号。背景の後ろ姿に重ねる。キーパーはクラブの色の服を着ないので使わない。"""
    teams = get(f'{API}{league}/teams')['sports'][0]['leagues'][0]['teams']
    with ThreadPoolExecutor(4) as pool:
        for squad in pool.map(lambda t: get(f"{API}{league}/teams/{t['team']['id']}/roster").get('athletes', []), teams):
            for one in squad:
                if one['displayName'] == player:
                    return '' if (one.get('position') or {}).get('abbreviation') == 'G' else str(one.get('jersey') or '')
    return ''


def save_topic(args, m, today):
    import soccer_shots_story as story
    data = json.loads(args.topics.read_text(encoding='utf8'))
    data['events'][args.key] = dict(checked_on=today.isoformat(), league=m['league'], **(dict(stock_until=args.until) if args.until else {}), shots=m)
    doc = story.narration(m, f'analysis-{args.key}', data['events'][args.key])
    args.topics.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(doc['title'])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--league', choices=LEAGUES)
    ap.add_argument('--source-key', help='year の時。長編の材料（data/soccer_player_long.json）の鍵')
    ap.add_argument('--player', help='ESPN の英語名（year では要らない）')
    ap.add_argument('--club', help='クラブの日本語名（year では要らない）')
    ap.add_argument('--key', required=True)
    ap.add_argument('--kind', choices=('rate', 'target', 'fouled', 'unbeaten', 'together', 'starter', 'lower', 'duel', 'late', 'iron', 'reach', 'height', 'without', 'year'), default='rate')
    ap.add_argument('--until', help='作り置きにする時、数字が古くならない最後の日 YYYY-MM-DD（次の試合の前の日）')
    ap.add_argument('--next', help='次の試合（fouled・unbeaten・together の時）。日本時間の日と相手と開始時刻：YYYY-MM-DD:シャルケ:23:30（時刻が決まっていない時は書かない）')
    ap.add_argument('--report', help='starter と height の時。移籍を認めるという報道や、監督の話の日と媒体：YYYY-MM-DD:ビルト紙')
    ap.add_argument('--mates', help='without の時。次の相手にいる日本人選手（日本語名、カンマ区切り）')
    ap.add_argument('--official', action='append', help='height の時。公式記録では得点で、ESPN ではオウンゴールになっているヘディング：YYYY-MM-DD:46')
    ap.add_argument('--injury', help='iron と without の時。クラブが発表した欠場の理由')
    ap.add_argument('--after', help='reach の時。次の次の試合：YYYY-MM-DD:アウクスブルク')
    ap.add_argument('--memo', action='append', help='投稿者メモの行（2行まで）')
    ap.add_argument('--topics', type=Path, default=ROOT/'data/soccer_analysis_topics.json')
    args = ap.parse_args(argv)
    import soccer_shots_story as story
    today = datetime.now(JST).date()
    if args.kind == 'year':
        long = json.loads((ROOT/'data/soccer_player_long.json').read_text(encoding='utf8'))['players'][args.source_key]
        return save_topic(args, story.year_material(long) | (dict(memo=args.memo) if args.memo else {}), today)
    if not (args.league and args.player and args.club):
        ap.error('--league・--player・--club が要ります')
    names = japanese_names()
    trio = args.player.split(',')
    number = jersey(args.league, trio[0])
    how = dict(fouled=fouled, **dict.fromkeys(('together', 'starter'), lambda rows: together(rows, trio, args.club)), unbeaten=lambda rows: results(rows, args.player, args.club), lower=lambda rows: lower(rows, args.player, args.club),
               without=lambda rows: without(rows, args.player, args.club), late=lambda rows: late(rows, args.player, args.club), iron=lambda rows: iron(rows, args.player, args.club), reach=lambda rows: reach(rows, trio, args.club), height=lambda rows: height(rows, args.player, args.club, [tuple(o.split(':')) for o in args.official or ()]),
               duel=lambda rows: duel(rows, trio[1], (args.club, args.next.split(':')[1]))).get(args.kind, totals)
    last, players, shots = collect(args.league, today, how, 2 if args.kind == 'iron' else 0)
    keys = ('x', 'y') if args.kind == 'fouled' else ('x', 'y', 'goal', 'inside')+(('on', 'head') if args.kind == 'target' else ())
    if args.kind == 'together':
        m = story.together_material(LEAGUES[args.league], players, shots, [names[p] for p in trio], trio, args.club, last)
    elif args.kind == 'starter':
        m = story.starter_material(LEAGUES[args.league], players, names[args.player], args.club, last, args.report.split(':'))
    elif args.kind == 'duel':
        m = story.duel_material(LEAGUES[args.league], players, shots, trio, [names[p] for p in trio], (args.club, args.next.split(':')[1]), last)
    elif args.kind == 'reach':
        m = story.reach_material(LEAGUES[args.league], players, shots, trio, [names[p] for p in trio], args.club, last)
    elif args.kind == 'without':
        m = story.without_material(LEAGUES[args.league], players, shots, args.player, names[args.player], args.club, last) | dict(injury=args.injury, mates=args.mates.split(','))
    elif args.kind == 'height':
        m = story.height_material(LEAGUES[args.league], players, shots, names[args.player], args.club, last, args.report.split(':'))
    elif args.kind in ('late', 'iron'):
        m = dict(late=story.late_material, iron=story.iron_material)[args.kind](LEAGUES[args.league], players, shots, args.player, names, args.club, last)
    elif args.kind == 'lower':
        m = story.lower_material(LEAGUES[args.league], players, shots, args.player, names[args.player], args.club, last)
    elif args.kind == 'unbeaten':
        m = story.unbeaten_material(LEAGUES[args.league], players, shots, names[args.player], args.club, last)
    else:
        mine = [{k: s[k] for k in keys} for s in shots if s['who'] == args.player]
        m = dict(target=story.target_material, fouled=story.fouled_material).get(args.kind, story.material)(LEAGUES[args.league], players, mine, names[args.player], args.club, last, names)
    if args.kind in ('fouled', 'unbeaten', 'together', 'starter', 'lower', 'duel', 'late', 'iron', 'reach', 'height', 'without'):
        day, rival, *time = args.next.split(':', 2)
        m['next'] = dict(day=day, rival=rival, **(dict(time=time[0]) if time else {}), **({k: m['table'][rival][k] for k in ('place', 'points')} if args.kind != 'fouled' else {}))
        m.pop('table', None)
    if args.after:
        day, rival = args.after.split(':')
        m['after'] = dict(day=day, rival=rival)
    if args.memo:
        m['memo'] = args.memo
    if args.official:
        m['official'] = [dict(day=day, clock=at, rival=next(g['rival'] for g in m['games'] if g['day'] == day)) for day, at in (o.split(':') for o in args.official)]
    if args.injury:
        m['injury'] = args.injury
    if number:
        m['number'] = number
    return save_topic(args, m, today)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    raise SystemExit(main())
