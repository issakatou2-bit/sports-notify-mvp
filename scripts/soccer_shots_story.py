"""日本人選手の決定率を、リーグ全員のシュートと比べて見せる分析の掛け合い（12/22 本人「よりデータやアナリスト的な長編やショートも」）。

1本で1つの問いに答える。数字は ESPN の試合ごとの記録を全試合ぶん足した物だけで、
選手のシュート数が位置つきの記録の本数と合わない時は作らない。
"""
import cast_looks
import short_common
import soccer_national_topics as shared

PROGRAM = 'soccer_shots_story'
TOPIC = 'shots-story'
OUTRO_CTA = '日本人選手の数字を登録で受け取る'
LEAST = 20          # この本数以上打った選手の中で比べる
GAMES = 6           # 1試合あたりで比べる時は、この試合数以上に出た選手の中で
SOURCE = 'ESPN'


def percent(goals, shots):
    return round(100*goals/shots, 1)


def label(club):
    """クラブの短い日本語名（旗を引く名前）。"""
    import club_display_names
    row = club_display_names.lookup(club)
    return row['short'] if row else club


def material(league, players, shots, name, club, day, japanese):
    """リーグ全員の合計と、主役のシュート1本ずつ。japanese は画面に出す選手の {英語名: 日本語名}。"""
    rows = [dict(name=p['name'], club=label(p['club']), shots=int(p['shots']), on_target=int(p['on_target']), goals=int(p['goals'])) for p in players]
    if any(not p['goals'] <= p['on_target'] <= p['shots'] for p in rows):
        raise shared.Unavailable('得点・枠内・シュートの本数の大小が合いません')
    mine = next(p for p in rows if japanese.get(p['name']) == name)
    if mine['shots'] != len(shots) or mine['goals'] != sum(s['goal'] for s in shots):
        raise shared.Unavailable('選手の合計とシュート1本ずつの記録が合いません')
    import soccer_shots_motion
    if any(s['inside'] != (s['x'] >= soccer_shots_motion.BOX and 21.1 <= s['y'] <= 78.9) for s in shots):
        raise shared.Unavailable('エリアの中か外かの記録と、図の位置が合いません')
    many = sorted((p for p in rows if p['shots'] >= LEAST), key=lambda p: -p['goals']/p['shots'])
    rate = mine['goals']/mine['shots']
    scorer = max(rows, key=lambda p: (p['goals'], -p['shots']))
    top = [dict(name=japanese.get(p['name']), club=p['club'], rate=percent(p['goals'], p['shots'])) for p in many[:3]]
    if not all(p['name'] for p in top) or not japanese.get(scorer['name']):
        raise shared.Unavailable('比べる選手の日本語名が未確認です')
    total = percent(sum(p['goals'] for p in rows), sum(p['shots'] for p in rows))
    return dict(league=league, club=club, name=name, day=day, source=SOURCE, least=LEAST, among=len(many),
                rank=1+sum(p['goals']/p['shots'] > rate for p in many), shots=mine['shots'], on_target=mine['on_target'], goals=mine['goals'],
                rate=percent(mine['goals'], mine['shots']), average=total, times=round(percent(mine['goals'], mine['shots'])/total, 1),
                shots_rank=1+sum(p['shots'] > mine['shots'] for p in rows), top=top,
                scorer=dict(name=japanese[scorer['name']], club=scorer['club'], shots=scorer['shots'], on_target=scorer['on_target'], goals=scorer['goals']),
                points=shots, inside=sum(s['inside'] for s in shots), inside_goals=sum(s['inside'] and s['goal'] for s in shots))


def target_material(league, players, shots, name, club, day, japanese):
    """枠内シュートの回の材料。枠に飛んだ割合はリーグ全体と、1試合あたりの本数は GAMES 試合以上の選手と比べる。"""
    rows = [dict(name=p['name'], club=label(p['club']), **{k: int(p[k]) for k in ('games', 'shots', 'on_target', 'goals')}) for p in players]
    if any(not p['goals'] <= p['on_target'] <= p['shots'] for p in rows):
        raise shared.Unavailable('得点・枠内・シュートの本数の大小が合いません')
    mine = next(p for p in rows if japanese.get(p['name']) == name)
    if (mine['shots'], mine['on_target'], mine['goals']) != (len(shots), sum(s['on'] for s in shots), sum(s['goal'] for s in shots)):
        raise shared.Unavailable('選手の合計とシュート1本ずつの記録が合いません')
    many = sorted((p for p in rows if p['games'] >= GAMES), key=lambda p: -p['on_target']/p['games'])
    each = mine['on_target']/mine['games']
    top = [dict(name=japanese.get(p['name']), club=p['club'], each=round(p['on_target']/p['games'], 2)) for p in many[:5]]
    if not all(p['name'] for p in top):
        raise shared.Unavailable('比べる選手の日本語名が未確認です')
    rate, average = percent(mine['on_target'], mine['shots']), percent(sum(p['on_target'] for p in rows), sum(p['shots'] for p in rows))
    return dict(kind='target', league=league, club=club, name=name, day=day, source=SOURCE, least=GAMES, among=len(many),
                rank=1+sum(p['on_target']/p['games'] > each for p in many), games=mine['games'], each=round(each, 2),
                shots=mine['shots'], on_target=mine['on_target'], goals=mine['goals'], rate=rate, average=average, times=round(rate/average, 1),
                top=top, points=shots, inside=sum(s['inside'] for s in shots), heads=sum(s['head'] for s in shots))


def fouled_material(league, players, spots, name, club, day, japanese):
    """受けたファウルの回の材料。1試合あたりは GAMES 試合以上の選手と、合計は同じクラブの選手と比べる。"""
    rows = [dict(name=p['name'], club=label(p['club']), games=int(p['games']), fouled=int(p['fouled'])) for p in players]
    mine = next(p for p in rows if japanese.get(p['name']) == name)
    if mine['fouled'] != len(spots):
        raise shared.Unavailable('受けたファウルの合計と、1回ずつの記録が合いません')
    many = sorted((p for p in rows if p['games'] >= GAMES), key=lambda p: -p['fouled']/p['games'])
    each = mine['fouled']/mine['games']
    top = [dict(place=i, name=japanese.get(p['name']), club=p['club'], each=round(p['fouled']/p['games'], 2)) for i, p in enumerate(many[:5], 1)]
    if not all(p['name'] for p in top):
        raise shared.Unavailable('比べる選手の日本語名が未確認です')
    average = sum(p['fouled'] for p in rows)/sum(p['games'] for p in rows)
    mates = sorted((p['fouled'] for p in rows if p['club'] == mine['club'] and p is not mine), reverse=True)
    front = sum(s['x'] > 50 for s in spots)
    return dict(kind='fouled', league=league, club=club, name=name, day=day, source=SOURCE, least=GAMES, among=len(many),
                rank=1+sum(p['fouled']/p['games'] > each for p in many), games=mine['games'], fouled=mine['fouled'], each=round(each, 2),
                average=round(average, 2), times=round(each/average, 1), top=top, points=spots, front=front, back=len(spots)-front,
                mates=mates[:2], team=mine['fouled']+sum(mates))


def standings(games):
    """全試合の結果から作った順位表。{クラブ: 順位・勝点・勝ち・引き分け・負け}"""
    rows = {}
    for game in games:
        for me, other in (game['sides'], game['sides'][::-1]):
            row = rows.setdefault(me['club'], dict(win=0, draw=0, loss=0, scored=0, against=0))
            row['win' if me['goals'] > other['goals'] else 'draw' if me['goals'] == other['goals'] else 'loss'] += 1
            row['scored'] += me['goals']
            row['against'] += other['goals']
    for row in rows.values():
        row['points'] = 3*row['win']+row['draw']
    order = sorted(rows.items(), key=lambda r: (-r[1]['points'], r[1]['against']-r[1]['scored'], -r[1]['scored']))
    return {club: dict(row, place=i) for i, (club, row) in enumerate(order, 1)}


def unbeaten_material(league, games, league_saves, name, club, day):
    """負けていないのに順位が上がらない理由の材料。順位は全試合の結果から作り、引き分けの相手の今の順位まで見る。"""
    table = standings(games)
    mine = []
    for game in games:
        if club in (game['sides'][0]['club'], game['sides'][1]['club']):
            me, other = game['sides'] if game['sides'][0]['club'] == club else game['sides'][::-1]
            mark = 'W' if me['goals'] > other['goals'] else 'D' if me['goals'] == other['goals'] else 'L'
            mine.append(dict(day=game['day'], rival=other['club'], scored=me['goals'], against=other['goals'], mark=mark, keeper=game['keeper']))
    last = max(i for i, g in enumerate(mine) if g['mark'] == 'L')
    run = mine[last+1:]
    kept = [g for g in mine if g['keeper']]
    if any(not (g['keeper'] and g['keeper']['starter']) for g in run):
        raise shared.Unavailable('負けていない間に、先発していない試合があります')
    draws = [dict(club=g['rival'], place=table[g['rival']]['place'], score=f"{g['scored']}-{g['against']}") for g in mine if g['mark'] == 'D']
    same = min((dict(club=c, **r) for c, r in table.items() if r['loss'] == table[club]['loss'] and c != club), key=lambda r: r['place'])
    saves, conceded = (sum(g['keeper'][k] for g in kept) for k in ('saves', 'conceded'))
    return dict(kind='unbeaten', league=league, club=club, name=name, day=day, source=SOURCE, teams=len(table), run=len(run), lost=mine[last]['day'],
                marks=[g['mark'] for g in mine], me=table[club], same=same, draws=draws, low=sum(d['place'] > len(table)-5 for d in draws),
                games=len(kept), clean=sum(g['against'] == 0 for g in kept), saves=saves, conceded=conceded,
                rate=round(100*saves/(saves+conceded)), average=round(100*league_saves['saves']/(league_saves['saves']+league_saves['conceded'])), table=table)


def together_material(league, games, assists, names, players, club, day):
    """日本人選手がそろって先発した試合と、ほかの試合の比べの材料。names は画面の名前、players は同じ順の英語名。"""
    table = standings(games)
    mine = []
    for game in games:
        if club in (game['sides'][0]['club'], game['sides'][1]['club']):
            me, other = game['sides'] if game['sides'][0]['club'] == club else game['sides'][::-1]
            mine.append(dict(day=game['day'], rival=other['club'], scored=me['goals'], against=other['goals'], shots=game['shots'], faced=game['faced'],
                             mark='W' if me['goals'] > other['goals'] else 'D' if me['goals'] == other['goals'] else 'L', starts=game['starts'], assists=game['assists']))

    def side(rows):
        marks = [g['mark'] for g in rows]
        scored, against = (sum(g[k] for g in rows) for k in ('scored', 'against'))
        return dict(games=len(rows), win=marks.count('W'), draw=marks.count('D'), loss=marks.count('L'), scored=scored, against=against,
                    each=round(scored/len(rows), 1), lost=round(against/len(rows), 1))
    full, other = [g for g in mine if all(g['starts'])], [g for g in mine if not all(g['starts'])]
    if not full or not other:
        raise shared.Unavailable('そろった試合と、そろわない試合の両方がありません')
    total = [sum(g['assists'][i] for g in mine) for i in range(len(names))]
    return dict(kind='together', league=league, club=club, name=names[0], names=names, day=day, source=SOURCE, teams=len(table), me=table[club],
                games=[dict(mark=g['mark'], starts=g['starts']) for g in mine], full=side(full), other=side(other),
                wins=[dict(rival=g['rival'], place=table[g['rival']]['place'], score=f"{g['scored']}-{g['against']}", assist=g['assists'][0], shots=g['shots'], faced=g['faced']) for g in full if g['mark'] == 'W'],
                assists=total[0], most=max(v for k, v in assists.items() if k != players[0]), table=table)


def starter_material(league, games, name, club, day, report):
    """1人が先発した試合と、先発しなかった試合の比べの材料。相手の今の順位まで並べて、相手の強さの偏りも見る。report は（日, 媒体）。"""
    table = standings(games)
    mine, total = [], 0
    for game in games:
        if club in (game['sides'][0]['club'], game['sides'][1]['club']):
            me, other = game['sides'] if game['sides'][0]['club'] == club else game['sides'][::-1]
            mark = 'W' if me['goals'] > other['goals'] else 'D' if me['goals'] == other['goals'] else 'L'
            total += dict(W=3, D=1, L=0)[mark]
            mine.append(dict(day=game['day'], rival=other['club'], place=table[other['club']]['place'], scored=me['goals'], against=other['goals'], mark=mark,
                             points=total, start=game['starts'][0], played=bool(game['played'][0]), goals=game['goals'][0]))

    def side(rows):
        marks = [g['mark'] for g in rows]
        scored, against = (sum(g[k] for g in rows) for k in ('scored', 'against'))
        return dict(games=len(rows), win=marks.count('W'), draw=marks.count('D'), loss=marks.count('L'), scored=scored, against=against,
                    each=round(scored/len(rows), 1), lost=round(against/len(rows), 1), places=sorted(g['place'] for g in rows), average=round(sum(g['place'] for g in rows)/len(rows), 1))
    full, other = [g for g in mine if g['start']], [g for g in mine if not g['start']]
    if not full or not other:
        raise shared.Unavailable('先発した試合と、先発しなかった試合の両方がありません')
    return dict(kind='starter', league=league, club=club, name=name, day=day, source=SOURCE, teams=len(table), me=table[club], games=mine,
                full=side(full), other=side(other), leader=next(c for c, r in table.items() if r['place'] == 1), report=dict(day=report[0], paper=report[1]), table=table)


def lower_material(league, games, goals, player, name, club, day):
    """上位にいる理由の材料。相手を今の順位表の上半分と下半分に分け、上位5クラブが下半分に落とした勝点を比べる。player は英語名。"""
    table = standings(games)
    line = len(table)//2

    def against(me):
        for game in games:
            if me in (game['sides'][0]['club'], game['sides'][1]['club']):
                a, b = game['sides'] if game['sides'][0]['club'] == me else game['sides'][::-1]
                yield game, dict(rival=b['club'], place=table[b['club']]['place'], score=f"{a['goals']}-{b['goals']}",
                                 mark='W' if a['goals'] > b['goals'] else 'D' if a['goals'] == b['goals'] else 'L')

    def half(rows, low):
        rows = sorted((r for r in rows if (r['place'] > line) == low), key=lambda r: r['place'])
        marks = [r['mark'] for r in rows]
        return dict(games=len(rows), win=marks.count('W'), draw=marks.count('D'), loss=marks.count('L'), rows=rows)
    top = []
    for other in sorted(table, key=lambda c: table[c]['place'])[:5]:
        low = half([r for _, r in against(other)], True)
        top.append(dict(club=other, place=table[other]['place'], points=table[other]['points'], games=low['games'], dropped=2*low['draw']+3*low['loss']))
    mine = [r for _, r in against(club)]
    scored = [dict(r, goals=g['goals'][0]) for g, r in against(club) if g['goals'][0]]
    return dict(kind='lower', league=league, club=club, name=name, day=day, source=SOURCE, teams=len(table), line=line, me=table[club], top=top,
                high=half(mine, False), low=half(mine, True), goals=goals[player], rank=1+sum(v > goals[player] for v in goals.values()), scored=scored, table=table)


def duel_material(league, games, data, players, names, clubs, day):
    """まだ得点の無い選手（1人目）と、次の相手の日本人キーパー（2人目）の材料。シュートはエリアの中と外に分ける。"""
    table = standings(games)
    one = next(p for p in data['players'] if p['name'] == players[0])
    points = [{k: s[k] for k in ('x', 'y', 'goal', 'on', 'head', 'inside')} for s in data['shots'] if s['who'] == players[0]]

    def area(inside):
        rows = [s for s in data['shots'] if s['inside'] == inside]
        goals = sum(s['goal'] for s in rows)
        return dict(shots=len(rows), goals=goals, per=round(len(rows)/goals))
    faced = [s for game in data['faced'] for s in game]
    outer = [s for s in faced if not s['inside']]
    return dict(kind='duel', league=league, club=clubs[0], name=names[0], names=names, rival=clubs[1], day=day, source=SOURCE, teams=len(table), games=one['games'],
                shots=one['shots'], goals=one['goals'], on_target=one['on_target'], points=points, inside=sum(p['inside'] for p in points), outer=area(False), inner=area(True),
                keeper=dict(games=len(data['faced']), outer=len(outer), saved=sum(not s['goal'] for s in outer), placed=sum(not s['goal'] for s in faced), official=data['official']),
                me=table[clubs[0]], other=table[clubs[1]], rank=1+sum(r['against'] < table[clubs[0]]['against'] for r in table.values()), table=table)


BAN = 5            # 警告がこの枚数になると1試合の出場停止
LATE = 85           # 終盤と呼ぶ分


def minute(clock):
    return int(clock.split("'")[0])


def late_material(league, games, data, player, names, club, day):
    """終盤の勝ち越し点の材料。主役の決勝点が無かった時（引き分け）の順位も出す。player は英語名。"""
    table = standings(games)
    rows = [w for w in data['winners'] if minute(w['clock']) >= LATE]
    count = {}
    for w in rows:
        if not w['own']:
            count[w['who']] = count.get(w['who'], 0)+1
    mine = [w for w in data['winners'] if w['who'] == player and not w['own']]
    twice = [dict(name=names[w], club=next(r['club'] for r in rows if r['who'] == w), goals=n) for w, n in sorted(count.items(), key=lambda x: x[0] != player) if n > 1]
    less = table[club]['points']-2*len(mine)
    return dict(kind='late', league=league, club=club, name=names[player], day=day, source=SOURCE, teams=len(table), least=LATE, late=len(rows), twice=twice,
                goals=sum(o['goals'] for o in data['outings']), winners=[{k: w[k] for k in ('day', 'rival', 'clock', 'score', 'head')} for w in mine], outings=data['outings'],
                me=table[club], leader=next(dict(club=c, points=r['points']) for c, r in table.items() if r['place'] == 1),
                less=dict(points=less, place=1+sum(r['points'] > less for c, r in table.items() if c != club), level=sum(r['points'] == less for c, r in table.items() if c != club)), table=table)


def iron_material(league, games, data, player, names, club, day):
    """先発が続いた試合の数の材料。同じ節の数で、リーグの全員の先発と比べる。player は英語名。"""
    table = standings(games)
    mine = data['mine']
    run = next(i for i, g in enumerate(mine) if not g['start'])
    order = sorted(data['starts'], key=lambda p: -p['starts'])[:4]
    seasons = [[g for g in mine if g['season'] == s] for s in sorted({g['season'] for g in mine})]
    return dict(kind='iron', league=league, club=club, name=names[player], day=day, source=SOURCE, teams=len(table), run=run, since=mine[0]['season'], missed=len(mine)-run,
                seasons=[dict(year=rows[0]['season'], games=len(rows), starts=sum(g['start'] for g in rows), off=sum(g['off'] for g in rows), yellow=sum(g['yellow'] for g in rows), red=sum(g['red'] for g in rows)) for rows in seasons],
                gone={k: mine[run][k] for k in ('day', 'rival')}, offs=[i for i, g in enumerate(mine) if g['off']], people=len(data['starts']), top=[dict(p, name=names[p['name']]) for p in order], me=table[club], table=table)


def reach_material(league, games, data, players, names, club, day):
    """あと1枚で出場停止になる選手の材料。clubs は4枚の選手の数のクラブ別。players は英語名、names は日本語名。"""
    table, clubs = standings(games), {}
    held = [p for p in data['people'] if p['yellow'] == BAN-1]
    for p in held:
        clubs[p['club']] = clubs.get(p['club'], 0)+1
    order = sorted(clubs.items(), key=lambda c: (-c[1], c[0]))
    return dict(kind='reach', league=league, club=club, name=names[0], names=names, day=day, source=SOURCE, teams=len(table), limit=BAN, held=len(held), clubs=[dict(club=c, count=n) for c, n in order],
                cards=[data['cards'][p] for p in players], me=table[club], table=table)


def height_material(league, games, data, name, club, day, report):
    """name がいる時といない時の、相手のヘディングのシュートと、チームの成績の材料。report は監督の話の（日, 媒体）。"""
    table = standings(games)
    marks = [g for g in games if club in (g['sides'][0]['club'], g['sides'][1]['club'])]
    rows = []
    for game, one in zip(marks, data['mine'], strict=True):
        me, other = game['sides'] if game['sides'][0]['club'] == club else game['sides'][::-1]
        if (one['rival'], one['day']) != (other['club'], game['day']):
            raise ValueError('試合の並びが合いません')
        rows.append(one | dict(mark='W' if me['goals'] > other['goals'] else 'D' if me['goals'] == other['goals'] else 'L', against=other['goals']))
    on = sum(g['minutes'] for g in rows)
    heads = [h for g in rows for h in g['heads']]
    side = lambda there, long: dict(heads=(n := sum(h['on'] == there for h in heads)), minutes=long, each=round(90*n/long, 1))
    return dict(kind='height', league=league, club=club, name=name, day=day, source=SOURCE, teams=len(table), me=table[club], games=rows, on=side(True, on), off=side(False, 90*len(rows)-on),
                average=round(data['league']['heads']/data['league']['sides'], 1), report=dict(day=report[0], paper=report[1]), table=table)


def without_material(league, games, data, player, name, club, day):
    """主力が出た試合と、離脱した後の試合の比べの材料。"""
    table = standings(games)
    marks, rows = [g for g in games if club in (g['sides'][0]['club'], g['sides'][1]['club'])], []
    for game, one in zip(marks, data['mine'], strict=True):
        me, other = game['sides'] if game['sides'][0]['club'] == club else game['sides'][::-1]
        if one['day'] != game['day']:
            raise ValueError('試合の並びが合いません')
        rows.append(one | dict(rival=other['club'], scored=me['goals'], against=other['goals'], mark='W' if me['goals'] > other['goals'] else 'D' if me['goals'] == other['goals'] else 'L'))

    def side(some):
        marks = [g['mark'] for g in some]
        total = {k: sum(g[k] for g in some) for k in ('scored', 'shots', 'on_target')}
        return dict(games=len(some), win=marks.count('W'), draw=marks.count('D'), loss=marks.count('L'), **total, **{k+'_each': int(10*total[k]/len(some)+.5)/10 for k in ('shots', 'on_target')})
    who = next(p for p in data['people'] if p['name'] == player)
    return dict(kind='without', league=league, club=club, name=name, day=day, source=SOURCE, teams=len(table), me=table[club], games=rows, full=side([g for g in rows if g['played']]), other=side([g for g in rows if not g['played']]),
                goals=who['goals'], assists=who['assists'], assists_rank=1+sum(p['assists'] > who['assists'] for p in data['people']), assists_tied=sum(p['assists'] == who['assists'] for p in data['people']) > 1, table=table)


def year_material(long):
    """長編「1年の日本人ゴール」の材料から、決めた日の並びと増やした勝ち点だけを取る。"""
    import soccer_year_long as year
    year.validate_material(long)
    f = year.facts(long)
    return dict(kind='year', league=long['league'], club=f['by_goals'][0]['club'], name=f['by_goals'][0]['name'], day=long['day'], source=SOURCE, year=long['year'], games=long['season_games'], left=long['left'],
                rows=[dict(name=p['name'], club=p['club'], days=[g['day'] for x in p['matches'] for g in x['goals']]) for p in f['by_goals']],
                hat=dict(name=f['hat']['name'], day=f['hat']['day'], count=f['hat']['count']), worth=[dict(name=p['name'], club=p['club'], worth=p['worth']) for p in f['ranked']])


def panel(question, answer, kind, m, **scene):
    return question, answer, kind, [], dict(scene=dict(kind=kind, teams=dict(home=m['club'], away=m.get('rival', '')), hero='home', **scene))


def target_build(m):
    top = [p['name'] for p in m['top']]
    if 2*m['on_target'] != m['shots'] or not 30 <= m['average'] <= 37 or not 2 <= m['rank'] <= 5 or top[m['rank']-1] != m['name'] or m['goals'] < 1:
        raise shared.Unavailable('この台本は、枠内がちょうど半分・リーグ平均が3本に1本ほど・1試合あたりの枠内が2〜5位の時だけです')
    who, best = m['name'], m['top'][0]
    saved = m['on_target']-m['goals']
    panels = [
        panel(f'{who}、枠に飛ばすのがうまいのだ！',
              f"今季のリーグ戦でシュート{m['shots']}本のうち、{m['on_target']}本が枠内。2本に1本よ。",
              'half', m, name=who, rate=m['rate'], shots=m['shots'], on_target=m['on_target']),
        panel('みんなは、そんなに飛ばないのだ？',
              f"リーグ全体の平均は{m['average']}%。3本に1本くらいなの。",
              'average', m, name=who, rate=m['rate'], average=m['average'], times=m['times']),
        panel('どんなシュートなのだ？',
              f"{m['shots']}本中{m['inside']}本が、ペナルティエリアの中。頭で合わせたシュートも{m['heads']}本あるわ。",
              'pitch', m, points=m['points'], shots=m['shots'], goals=m['goals'], on_target=m['on_target'], inside=m['inside']),
        panel('リーグの中ではどうなのだ？',
              f"1試合あたりの枠内シュートは{m['each']:.2f}本で、リーグ{m['rank']}位。1位の{best['name'].split('・')[-1]}は{best['each']:.2f}本よ。",
              'each', m, name=who, top=m['top'], least=m['least'])]
    ends = panel('あとは決めるだけなのだ？',
                 f"枠内の{m['on_target']}本のうち、{saved}本はキーパーに止められたの。得点は{m['goals']}よ。今季は何点取るか、コメントで教えてね。",
                 'more', m, name=who, goals=m['goals'])
    return f"{who}のシュートは2本に1本が枠内 1試合あたりの枠内シュートは{m['league']}{m['rank']}位", panels, ends


def fouled_build(m):
    top = [p['name'] for p in m['top']]
    if not 2 <= m['rank'] <= 5 or top[m['rank']-1] != m['name'] or not 1.8 <= m['each'] <= 2.2 or m['times'] < 2 or m['fouled'] <= m['mates'][0] or min(m['front'], m['back']) < .4*m['fouled']:
        raise shared.Unavailable('この台本は、1試合およそ2回・リーグ2〜5位・チームで一番多い・前でも後ろでも受けている時だけです')
    who, club = m['name'], m['club']
    _, month, date = map(int, m['next']['day'].split('-'))
    panels = [
        panel(f'{who}、また倒されたのだ！',
              f"今季のリーグ戦{m['games']}試合で、受けたファウルは{m['fouled']}回。1試合におよそ2回よ。",
              'count', m, name=who, count=m['fouled'], games=m['games'], each=m['each']),
        panel('それって、多いほうなのだ？',
              f"{m['least']}試合以上に出た{m['among']}人の中で{m['rank']}番目。リーグ平均の、およそ{m['times']:g}倍ね。",
              'each', m, name=who, top=m['top'], least=m['least'], head='1試合に受けたファウル'),
        panel('どこで止められているのだ？',
              f"相手の陣地で{m['front']}回、自分の陣地で{m['back']}回。前でも後ろでも、止めに来られているの。",
              'field', m, points=m['points'], front=m['front'], back=m['back']),
        panel('チームの中でも目立つのだ？',
              f"{club}ではいちばん多いわ。2番目の選手は{m['mates'][0]}回だから、{m['fouled']-m['mates'][0]}回の差があるの。",
              'team', m, club=club, rows=[dict(name=who, count=m['fouled'], mine=True), *(dict(name=f'チーム{i}番目', count=c, mine=False) for i, c in enumerate(m['mates'], 2))])]
    ends = panel('倒されるのも、役に立つのだ？',
                 f"フリーキックをもらえるもの。次のリーグ戦は{month}月{date}日の{m['next']['rival']}戦よ。{who}のどこに注目するか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=m['next'].get('time'), rival=m['next']['rival'], club=club)
    return f"{who}が受けたファウルは1試合{m['each']:.2f}回 {m['league']}で{m['rank']}番目の多さ", panels, ends


def unbeaten_build(m):
    me, same, nxt = m['me'], m['same'], m['next']
    if m['run'] < 8 or same['place'] >= me['place'] or same['draw'] >= me['draw'] or 2*m['low'] <= len(m['draws']) or m['rate'] <= m['average'] or not 0 <= nxt['points']-me['points'] < 3:
        raise shared.Unavailable('この台本は、8試合以上負けなし・負けの数が同じ上位のクラブより引き分けが多い・引き分けの半分より多くが下位5チーム・セーブ率が平均より上・次に勝てば相手を抜く時だけです')
    who, club, teams = m['name'], m['club'], m['teams']
    _, month, date = map(int, nxt['day'].split('-'))
    _, lost_month, lost_date = map(int, m['lost'].split('-'))
    other = {'マンC': 'マンチェスター・シティ', 'マンU': 'マンチェスター・ユナイテッド'}.get(same['club'], same['club'])
    panels = [
        panel(f'{who}の{club}、ずっと負けていないのだ！',
              f"リーグ戦は{m['run']}試合負けなしよ。最後に負けたのは{lost_month}月{lost_date}日。それでも、今は{me['place']}位なの。",
              'streak', m, club=club, name=who, run=m['run'], marks=m['marks'], place=me['place']),
        panel('負けていないのに、どうしてなのだ？',
              f"引き分けが{me['draw']}つあるからよ。{same['place']}位の{other}も負けは{same['loss']}つだけど、引き分けは{same['draw']}つなの。",
              'split', m, rows=[dict(club=r['club'], **{k: r[k] for k in ('place', 'win', 'draw', 'loss', 'points')}) for r in (same, dict(me, club=club))]),
        panel('どこと引き分けたのだ？',
              f"{len(m['draws'])}つのうち{m['low']}つは、今{teams-4}位から{teams}位のチームよ。下位を相手に、勝点を落としているの。",
              'draws', m, rows=m['draws'], line=teams-4),
        panel(f'{who}の調子はどうなのだ？',
              f"先発した{m['games']}試合で、無失点は{m['clean']}つ。セーブ率{m['rate']}%は、リーグ平均より上ね。",
              'keeper', m, name=who, games=m['games'], clean=m['clean'], rate=m['rate'], average=m['average'])]
    ends = panel('次は勝てるのだ？',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。勝てば勝点で追い抜くわ。どちらが勝つか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask='どちらが勝つか、コメントで')
    return f"{who}の{club}は{m['run']}試合負けなし それでも{me['place']}位の理由", panels, ends


def together_build(m):
    full, other, nxt, me = m['full'], m['other'], m['next'], m['me']
    hard = max(m['wins'], key=lambda w: w['faced']) if m['wins'] else {}
    if (len(m['names']) != 3 or full['loss'] or full['against'] or other['win'] or full['win'] != me['win'] or full['win'] != 2 or full['draw'] != 1 or full['each'] != other['each']
            or any(w['assist'] != 1 for w in m['wins']) or m['assists'] <= m['most'] or me['place'] != m['teams'] or hard['faced'] < 2*hard['shots']):
        raise shared.Unavailable('この台本は、3人がそろうと2勝1分け無失点・ほかは勝ちなし・1試合の得点が同じ・勝った試合の両方で主役がアシスト・最下位の時だけです')
    club, names, who = m['club'], m['names'], m['name']
    _, month, date = map(int, nxt['day'].split('-'))
    panels = [
        panel(f'{club}の日本人3人、そろうと負けないのだ！',
              f"{'、'.join(names)}。リーグ戦で3人とも先発した{full['games']}試合は、{full['win']}勝{full['draw']}分けよ。",
              'lineup', m, club=club, names=names, games=m['games'], win=full['win'], draw=full['draw'], loss=full['loss']),
        panel('そろわない試合は、どうだったのだ？',
              f"{other['games']}試合で{other['draw']}分け{other['loss']}敗。1試合の得点は同じ{full['each']:g}点でも、失点は{other['lost']}点よ。3人の時は0点なの。",
              'compare', m, rows=[dict(name='3人が先発', **{k: full[k] for k in ('games', 'win', 'draw', 'loss', 'each', 'lost')}), dict(name='ほかの試合', **{k: other[k] for k in ('games', 'win', 'draw', 'loss', 'each', 'lost')})]),
        panel('勝った試合は、だれが決めたのだ？',
              f"どちらも、{who}がアシストしたわ。今季{m['assists']}アシストは、チームでいちばん多いの。",
              'wins', m, club=club, name=who, rows=m['wins'], assists=m['assists']),
        panel('それなら、もう安心なのだ？',
              f"まだ{full['games']}試合だけよ。{hard['rival']}戦は、シュートを{hard['faced']}本も打たれたの。順位も最下位よ。",
              'faced', m, club=club, rival=hard['rival'], score=hard['score'], shots=hard['shots'], faced=hard['faced'], place=me['place'])]
    ends = panel('次も3人で出てほしいのだ！',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。だれに注目するか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask='3人のうちだれに注目？　コメントで')
    return f"{club}の日本人3人 そろって先発すると{full['win']}勝{full['draw']}分け無失点 ほかは勝ちなし", panels, ends


def starter_build(m):
    full, other, nxt, me, games = m['full'], m['other'], m['next'], m['me'], m['games']
    first = next(g for g in games if g['start'])
    if (other['win'] or other['draw'] or other['games'] < 5 or me['points'] != 3*full['win']+full['draw'] or abs(full['average']-other['average']) > 1 or 1 not in full['places']
            or full['lost'] >= other['lost'] or not first['goals'] or first['mark'] != 'W' or full['win'] != 1 or games[-1]['played'] or not 9 <= int(m['report']['day'].split('-')[1]) <= 12):
        raise shared.Unavailable('この台本は、先発しなかった5試合以上が全敗・勝点は全部先発した試合・相手の順位の平均の差が1以内で首位とも当たった・先発した試合の方が失点が少ない・初先発で得点してただ1つの勝ち・直近は出番なし・今季の報道の時だけです')
    who, club = m['name'], m['club']
    small = who[:2]
    _, month, date = map(int, nxt['day'].split('-'))
    _, first_month, first_date = map(int, first['day'].split('-'))
    row = lambda name, side: dict(name=name, **{k: side[k] for k in ('games', 'win', 'draw', 'loss', 'each', 'lost')})
    panels = [
        panel(f'{who}が先発しない試合は、全部負けなのだ！',
              f"{club}の勝点は{me['points']}。全部、{small}が先発した試合よ。先発しなかった{other['games']}試合は全敗なの。",
              'earned', m, club=club, name=who, points=me['points'], lost=other['loss'], games=[dict(points=g['points'], start=g['start'], mark=g['mark']) for g in games]),
        panel('先発すると、何が変わるのだ？',
              f"リーグ戦初先発の{first_month}月{first_date}日に得点して、初勝利。失点も、1試合{other['lost']}点から{full['lost']}点に減ったの。",
              'compare', m, form='.1f', rows=[row('先発した試合', full), row('先発しない試合', other)]),
        panel('相手が弱かっただけなのだ？',
              f"相手の今の順位は、平均するとどちらも{round(full['average'])}位くらい。ほとんど差はないわ。",
              'rivals', m, size=m['teams'], leader=m['leader'], rows=[dict(name='先発した試合', places=full['places'], average=full['average']), dict(name='先発しない試合', places=other['places'], average=other['average'])]),
        panel('それなら、欠かせない選手なのだ？',
              f"それがね、クラブは冬の移籍を認めると、ドイツの{m['report']['paper']}が報じたの。直近の試合も出番なしよ。",
              'report', m, name=who, club=club, paper=m['report']['paper'], month=int(m['report']['day'].split('-')[1]), rival=games[-1]['rival'], score=f"{games[-1]['scored']}-{games[-1]['against']}")]
    ends = panel('次は先発で見たいのだ！',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。{small}を先発させるか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask=f'{small}を先発させる？　コメントで')
    return f"{who}が先発しない{other['games']}試合は全敗 {club}の勝点{me['points']}は全部先発した試合", panels, ends


def lower_build(m):
    me, high, low, nxt = m['me'], m['high'], m['low'], m['next']
    leader = m['top'][0]
    giant = next((r for r in m['top'] if r['club'] == 'バイエルン'), None)
    marks = [r['mark'] for r in m['scored']]
    if (me['place'] != 2 or not giant or giant['place'] < 3 or low['win'] != low['games'] or low['games'] < 5 or not (high['win'] and high['draw'] and high['loss'])
            or [r['club'] for r in m['top'] if not r['dropped']] != [m['club']] or m['rank'] != 2 or 'L' in marks or not marks.count('D') or leader['points'] <= me['points']):
        raise shared.Unavailable('この台本は、2位でバイエルンより上・下半分の相手に全勝・上位5クラブで落としていないのは1つだけ・主役の得点はチームで2番目・得点した試合は負けなしの時だけです')
    who, club = m['name'], m['club']
    _, month, date = map(int, nxt['day'].split('-'))
    below = m['line']+1
    panels = [
        panel(f'{who}の{club}、バイエルンより上なのだ！',
              f"{me['win']+me['draw']+me['loss']}試合で勝点{me['points']}の2位。首位の{leader['club']}とは、勝点{leader['points']-me['points']}の差よ。",
              'ladder', m, club=club, name=who, place=me['place'], rows=[{k: r[k] for k in ('club', 'place', 'points')} for r in m['top'][:4]]),
        panel('強い相手にも勝っているのだ？',
              f"{m['line']}位以上とは{high['win']}勝{high['draw']}分け{high['loss']}敗。でも、{below}位以下との{low['games']}試合は全部勝ったの。",
              'tiers', m, rows=[dict(name=f"{m['line']}位以上の相手", **{k: high[k] for k in ('win', 'draw', 'loss')}, marks=high['rows']),
                                dict(name=f'{below}位以下の相手', **{k: low[k] for k in ('win', 'draw', 'loss')}, marks=low['rows'])]),
        panel('下の順位の相手なら、勝って当たり前なのだ？',
              f"そうでもないの。上位5チームで、{below}位以下から勝点を落としていないのは{club}だけ。バイエルンも{giant['dropped']}落としているわ。",
              'dropped', m, club=club, below=below, rows=[{k: r[k] for k in ('club', 'place', 'dropped')} for r in m['top']]),
        panel(f'{who}も効いているのだ？',
              f"{m['goals']}得点は、チームで2番目。得点した{len(marks)}試合は{marks.count('W')}勝{marks.count('D')}分けで、負けていないの。",
              'scored', m, name=who, goals=m['goals'], rows=m['scored'])]
    ends = panel('次も勝ってほしいのだ！',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。{who}が決めるか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask=f'{who}は決める？　コメントで')
    return f"{who}の{club}が2位の理由 {below}位以下には{low['games']}戦全勝", panels, ends


def clock(nxt):
    """試合が始まる日本時間を台詞の形にする。時刻がまだ決まっていない試合は空。"""
    if not nxt.get('time'):
        return ''
    hour, minute = map(int, nxt['time'].split(':'))
    return f'の{hour}時'+(f'{minute}分' if minute else '')


def duel_build(m):
    me, other, keeper, nxt = m['me'], m['other'], m['keeper'], m['next']
    away = m['shots']-m['inside']
    if (m['goals'] or away < 2*m['inside'] or m['shots'] < 15 or m['outer']['per'] < 3*m['inner']['per'] or keeper['outer'] < 10 or keeper['saved'] < .8*keeper['outer']
            or keeper['official']-keeper['placed'] not in (0, 1) or m['rank'] != 2 or not 0 < me['points']-other['points'] < 3 or nxt['rival'] != m['rival']):
        raise shared.Unavailable('この台本は、15本以上打って得点なし・3分の2以上がエリアの外・相手のキーパーが外からの枠内を8割以上止めている・失点の少なさがリーグ2番目・勝点の差が1か2の時だけです')
    who, wall = m['names']
    _, month, date = map(int, nxt['day'].split('-'))
    panels = [
        panel(f'{who}と{wall}が、次の試合で当たるのだ！',
              f"でも{who}は、今季{m['shots']}本打って、まだ得点が無いの。",
              'versus', m, name=who, club=m['club'], shots=m['shots'], goals=m['goals'], keeper=wall, rival=m['rival'], saved=keeper['saved'], outer=keeper['outer']),
        panel('どうして入らないのだ？',
              f"{m['shots']}本のうち{away}本が、ペナルティエリアの外からなの。",
              'pitch', m, points=m['points'], shots=m['shots'], goals=m['goals'], inside=m['inside'], away=away),
        panel('外からだと、入りにくいのだ？',
              f"リーグ全体だと、外からは{m['outer']['per']}本に1点ほど。中からなら{m['inner']['per']}本に1点ほどよ。",
              'odds', m, outer=m['outer'], inner=m['inner']),
        panel(f'{wall}は、手ごわいのだ？',
              f"外から枠に飛んだ{keeper['outer']}本のうち、{keeper['saved']}本を止めているわ。",
              'stops', m, name=wall, club=m['rival'], outer=keeper['outer'], saved=keeper['saved'], games=keeper['games']),
        panel(f"それなら、{m['club']}は苦しいのだ？",
              f"そうでもないの。失点{me['against']}はリーグで{m['rank']}番目に少なくて、{other['place']}位の{m['rival']}より上の{me['place']}位よ。",
              'sides', m, rows=[dict(club=c, **{k: r[k] for k in ('place', 'points', 'scored', 'against')}) for c, r in ((m['club'], me), (m['rival'], other))])]
    ends = panel('どっちを応援するか、迷うのだ！',
                 f'{month}月{date}日{clock(nxt)}よ。どっちが勝つか、コメントで教えてね。',
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=m['club'], club=m['rival'], ask='決める？　止める？　コメントで')
    return f"{who}は{m['shots']}本打って0点 次の相手は外から{keeper['outer']}本中{keeper['saved']}本止めた{wall}", panels, ends


def late_build(m):
    me, nxt, wins, leader = m['me'], m['next'], m['winners'], m['leader']
    starts = [o for o in m['outings'] if o['start']]
    bench = [o for o in m['outings'] if not o['start']]
    if (len(wins) != 2 or m['goals'] != 2 or not all(w['head'] and minute(w['clock']) >= m['least'] for w in wins) or minute(wins[0]['clock']) >= 90 or minute(wins[1]['clock']) != 90
            or len(starts) != 1 or len(bench) < 10 or bench[-1]['day'] != wins[1]['day'] or minute(bench[-1]['into']) <= 85 or [t['name'] for t in m['twice']][:1] != [m['name']] or len(m['twice']) != 2
            or m['twice'][1]['goals'] != 2 or me['place'] != 2 or m['less']['place'] < 4 or m['less']['level']):
        raise shared.Unavailable('この台本は、2得点とも終盤のヘッドの決勝点・先発は1試合だけ・直近は残り5分を切って入って決めた・終盤の決勝点が2つの選手がほかに1人だけ・今は2位で、その勝点が無いと4位以下の時だけです')
    who, club, other = m['name'], m['club'], m['twice'][1]
    small = who[:2]
    (_, first_month, _), (_, _, last_date) = (tuple(map(int, w['day'].split('-'))) for w in wins)
    _, month, date = map(int, nxt['day'].split('-'))
    gap = leader['points']-me['points']
    panels = [
        panel(f'{who}のゴールは、2つとも決勝点なのだ！',
              f"{first_month}月の{wins[0]['rival']}戦は{minute(wins[0]['clock'])}分、{last_date}日の{wins[1]['rival']}戦は90分過ぎ。どちらもヘッドよ。",
              'winners', m, name=who, club=club, rows=[dict(w, month=int(w['day'][5:7]), date=int(w['day'][8:])) for w in wins]),
        panel('そんな時間の決勝点は、めずらしいのだ？',
              f"{m['least']}分から後の決勝点は、今季のリーグで{m['late']}回。2回決めたのは、{small}と{other['club']}の{other['name'].split('・')[-1]}だけよ。",
              'clutch', m, late=m['late'], least=m['least'], rows=[dict(t, name=t['name'].split('・')[-1]) for t in m['twice']]),
        panel('ずっと試合に出ているのだ？',
              f"それがね、先発は{len(starts)}試合だけ。{last_date}日も、残り5分を切ってから入ったの。",
              'entries', m, name=who, starts=len(starts), bench=len(bench), rows=[dict(rival=o['rival'], start=o['start'], into=0 if o['start'] else minute(o['into']), out=minute(o['out']) if o['out'] else 90, goals=o['goals']) for o in m['outings']]),
        panel('その2点は、どれくらい大きいのだ？',
              f"引き分けを勝ちに変えて、勝点を{2*len(wins)}つ増やしたの。無ければ、首位との差は{gap}から{leader['points']-m['less']['points']}に開くわ。",
              'swing', m, club=club, points=me['points'], place=me['place'], less=m['less']['points'], down=m['less']['place'], extra=2*len(wins), leader=leader)]
    ends = panel('次は先発でも見たいのだ！',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。先発か途中からか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask='先発？　途中から？　コメントで')
    return f"{who}の2得点は2つとも終盤の決勝点 {club}の勝点を{2*len(wins)}増やした", panels, ends


def iron_build(m):
    seasons, nxt, top, run = m['seasons'], m['next'], m['top'], m['run']
    yellow = [s['yellow'] for s in seasons]
    if (len(seasons) != 3 or m['missed'] != 1 or any(s['starts'] != s['games'] for s in seasons[:2]) or run != sum(s['starts'] for s in seasons) or top[0]['name'] != m['name'] or top[0]['starts'] != run
            or top[1]['starts'] >= run or max(yellow) > 4 or any(s['red'] for s in seasons) or 5*len(m['offs']) > run or m.get('injury') != '目の打撲'):
        raise shared.Unavailable('この台本は、3季目の途中まで全試合に先発・休んだのは目の打撲の1試合だけ・同じ期間に全部先発したのはリーグで1人だけ・警告は毎季4枚まで・途中交代は5試合に1回より少ない時だけです')
    who, second = m['name'], top[1]
    small = who[:2]
    _, month, date = map(int, nxt['day'].split('-'))
    gone = int(m['gone']['day'][8:])
    panels = [
        panel(f'{who}の連続先発が、{run}試合で止まったのだ！',
              f"目の打撲で、{gone}日の{m['gone']['rival']}戦を欠場。{m['club']}に入ってから、リーグ戦の先発を外れたのは初めてよ。",
              'ironrun', m, name=who, club=m['club'], run=run, seasons=[{k: s[k] for k in ('year', 'games', 'starts')} for s in seasons]),
        panel(f'{run}試合は、そんなにすごいのだ？',
              f"その{run}節で先発した選手は、リーグに{m['people']}人。全部先発したのは、{small}だけなの。",
              'everpresent', m, name=who, run=run, people=m['people'], rows=[dict(p, name=p['name'].split('・')[-1]) for p in top]),
        panel('途中で交代はしているのだ？',
              f"{run}試合のうち、交代は{len(m['offs'])}回だけ。あとは最後まで出ているわ。",
              'wholegame', m, run=run, offs=m['offs'], full=run-len(m['offs'])),
        panel('出場停止にも、ならなかったのだ？',
              f"警告は1シーズン5枚で出場停止。でも{small}は、多い年でも{max(yellow)}枚だったの。",
              'bookings', m, rows=[dict(year=s['year'], yellow=s['yellow']) for s in seasons])]
    ends = panel('早く治ってほしいのだ！',
                 f"次は{month}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。{small}のどこが好きか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=m['club'], ask=f'{small}のどこが好き？　コメントで')
    return f"{who}の連続先発は{run}試合で止まる 同じ期間に全試合先発したのはリーグで1人だけ", panels, ends


def reach_build(m):
    first, second = m['names']
    mine, nxt, after, clubs = m['cards'][0], m['next'], m['after'], m['clubs']
    into = [c for c in mine[:3] if not c['start'] and minute(c['clock']) >= 89]
    if (len(m['cards']) != 2 or any(len(c) != m['limit']-1 for c in m['cards']) or len(into) != 3 or clubs[0]['club'] != m['club'] or clubs[0]['count'] <= clubs[1]['count'] or m['me']['place'] != m['teams']
            or not all(c['clock'] for row in m['cards'] for c in row) or not nxt['day'] < after['day']):
        raise shared.Unavailable('この台本は、2人とも次の警告で出場停止・そういう選手がリーグで1番多いクラブ・1人目の最初の3枚は途中から入った試合の89分から後・今は最下位の時だけです')
    small, other = first[:2], second[:2]
    _, month, date = map(int, nxt['day'].split('-'))
    _, _, later = map(int, after['day'].split('-'))
    panels = [
        panel(f'{first}と{second}は、次の警告で出場停止なのだ！',
              f"2人とも今季の警告が{m['limit']-1}枚。{m['league']}は{m['limit']}枚で、次の1試合に出られないの。",
              'reach', m, limit=m['limit'], rows=[dict(name=n, yellow=len(c)) for n, c in zip(m['names'], m['cards'])]),
        panel('ほかのクラブにも、いるのだ？',
              f"{m['limit']-1}枚の選手は、リーグに{m['held']}人。{m['club']}は{clubs[0]['count']}人で、いちばん多いわ。",
              'reachclubs', m, held=m['held'], rows=clubs),
        panel(f'{small}は、いつ警告を受けたのだ？',
              '最初の3枚は、どれも途中から入って、89分以降。試合の終わりに集まっているのよ。',
              'cardtimes', m, name=first, rows=[dict(rival=c['rival'], into=0 if c['start'] else minute(c['into']), out=minute(c['out']) if c['out'] else 97, at=minute(c['clock']), clock=c['clock'].replace("'", '')) for c in mine]),
        panel('次の試合で受けたら、どうなるのだ？',
              f"{month}月{date}日の{nxt['rival']}戦で受けると、{later}日の{after['rival']}戦に出られないの。",
              'banned', m, club=m['club'], limit=m['limit'], rows=[dict(day=f'{month}月{date}日', rival=nxt['rival']), dict(day=f"{int(after['day'][5:7])}月{later}日", rival=after['rival'])])]
    ends = panel('2人とも、出続けてほしいのだ！',
                 f"今は勝点{m['me']['points']}で最下位。{small}と{other}に期待するプレーを、コメントで教えてね。",
                 'nextgame', m, name=first, day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=m['club'], ask='2人に期待するプレーは？　コメントで')
    return f"{first}と{second}は次の警告で出場停止 {m['club']}は{m['limit']-1}枚の選手が{m['league']}最多の{clubs[0]['count']}人", panels, ends


def height_build(m):
    who, club, games, nxt, on, off = m['name'], m['club'], m['games'], m['next'], m['on'], m['off']
    small = who[:2]
    month = int(games[-1]['day'][5:7])
    goals = [dict(day=g['day'], rival=g['rival'], **h) for g in games for h in g['heads'] if h['goal']]

    def side(rows):
        marks = [g['mark'] for g in rows]
        return dict(marks=marks, games=len(rows), win=marks.count('W'), draw=marks.count('D'), loss=marks.count('L'), each=round((3*marks.count('W')+marks.count('D'))/len(rows), 2))
    full, other = side([g for g in games if g['start']]), side([g for g in games if not g['start']])
    if (any(g['start'] for g in games if int(g['day'][5:7]) == month) or abs(on['each']-off['each']) > .3 or len(goals) != 4 or sum(h['corner'] for h in goals) != 3 or full['each'] <= other['each']
            or min(on['minutes'], off['minutes']) < 450 or not games[-1]['day'] <= m['report']['day'] < nxt['day']):
        raise shared.Unavailable('この台本は、最後の月の先発が0・いる時といない時のヘディングのシュートの差が90分で0.3本以内・ヘディングの失点は4つで3つがコーナーキックから・先発した試合の方が勝点が多い・監督の話が最後の試合の後の時だけです')
    loose = next(h for h in goals if not h['corner'])
    row = lambda name, s: dict(name=name, **s)
    _, later, date = map(int, nxt['day'].split('-'))
    panels = [
        panel(f'{who}は、身長が問題なのだ？',
              f'監督は、問題だと認めたの。{month}月の先発は0試合よ。でも、プレーには満足と話しているわ。',
              'startrow', m, name=who, club=club, month=month, games=[dict(month=int(g['day'][5:7]), start=g['start']) for g in games]),
        panel('ヘディングで、たくさん打たれているのだ？',
              f"90分あたり、{small}がいる時間は{on['each']}本、いない時間は{off['each']}本。リーグの平均も{m['average']}本で、ほとんど同じよ。",
              'headshots', m, rows=[dict(name=f'{small}がいる時間', each=on['each']), dict(name='いない時間', each=off['each']), dict(name='リーグの平均', each=m['average'])]),
        panel('ヘディングの失点は、多いのだ？',
              f"{len(games)}試合で4つ。3つはコーナーキックからで、流れの中からは{int(loose['day'][5:7])}月の1つだけよ。",
              'headgoals', m, who=small, games=len(games), rows=[dict(rival=g['rival'], day=f"{int(g['day'][5:7])}月{int(g['day'][8:])}日", clock=g['clock'], on=g['on'], corner=g['corner']) for g in goals]),
        panel('チームの成績は、下がるのだ？',
              f"先発した{full['games']}試合は{spoken(full)}。ほかの{other['games']}試合は{spoken(other)}。下がってはいないわね。",
              'starts', m, who=small, rows=[row('先発した試合', full), row('ほかの試合', other)])]
    ends = panel('次は先発で見たいのだ！',
                 f"{later}月{date}日、{nxt['place']}位の{nxt['rival']}戦よ。{small}を先発させるか、コメントで教えてね。",
                 'nextgame', m, name=who, day=f'{later}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, ask=f'{small}を先発させる？　コメントで')
    return f"{who}の身長は本当に問題？ ヘディングで打たれる数は いる時もいない時もほぼ同じ", panels, ends


def spoken(row):
    return ''.join(f'{row[k]}{word}' for k, word in (('win', '勝'), ('draw', '分'), ('loss', '敗')) if row[k])


def without_build(m):
    who, club, games, full, other, nxt = m['name'].split('・')[-1], m['club'], m['games'], m['full'], m['other'], m['next']
    last = max(i for i, g in enumerate(games) if g['played'])
    if (any(not g['played'] for g in games[:last]) or full['loss'] or other['loss'] != 1 or not 0 < other['scored'] <= other['games'] or full['scored'] < 2.5*full['games'] or m['assists_rank'] != 1 or not m['assists_tied']
            or 2*m['goals'] > m['assists'] or other['shots_each'] >= full['shots_each'] or other['on_target_each'] >= full['on_target_each'] or not m.get('injury') or len(m.get('mates') or ()) < 2):
        raise shared.Unavailable('この台本は、離脱までの全試合に出ていて負けなし・離脱後に今季の初黒星・離脱後の得点が1試合1点まで・本人の得点はアシストの半分までで、アシストはリーグ最多タイ・シュートも減った・次の相手に日本人選手が2人以上の時だけです')
    involved = m['goals']+m['assists']
    _, month, date = map(int, nxt['day'].split('-'))
    row = lambda name, s, some: dict(name=name, marks=[g['mark'] for g in some], each=round((3*s['win']+s['draw'])/s['games'], 2), **{k: s[k] for k in ('games', 'win', 'draw', 'loss')})
    mates = [n[:2] for n in m['mates']]
    panels = [
        panel(f'{who}がいないと、点が取れないのだ？',
              f"{club}は、{who}が出た{full['games']}試合で{full['scored']}点。{m['injury']}で離脱してからの{other['games']}試合は、{other['scored']}点よ。",
              'goalline', m, who=who, club=club, full=full['scored'], other=other['scored'], games=[dict(scored=g['scored'], played=g['played'], rival=g['rival']) for g in games]),
        panel(f'{who}が、たくさん決めていたのだ？',
              f"それがね、得点は{m['goals']}点だけ。でもアシストは{m['assists']}つで、リーグ最多タイよ。{full['scored']}点のうち{involved}点に関わったの。",
              'involved', m, who=who, total=full['scored'], goals=m['goals'], assists=m['assists']),
        panel('シュートは、打てているのだ？',
              f"1試合{full['shots_each']}本から、{other['shots_each']}本に減ったわ。枠に飛ぶ数も、{full['on_target_each']}本から{other['on_target_each']}本よ。",
              'drop', m, who=who, rows=[dict(name=n, before=full[k], after=other[k]) for n, k in (('シュート', 'shots_each'), ('枠内シュート', 'on_target_each'))]),
        panel('それで、負けたのだ？',
              f"離脱前は{spoken(full)}で負けなし。離脱後は{spoken(other)}で、リーグ戦で初めて負けたの。",
              'starts', m, who=who, title=f'{club}の結果', rows=[row(f'{who}が出た試合', full, games[:last+1]), row('離脱後', other, games[last+1:])])]
    ends = panel('次は、日本人が止めるのだ！',
                 f"{month}月{date}日、{mates[0]}や{mates[1]}のいる{nxt['rival']}戦よ。スコアをコメントで予想してね。",
                 'nextgame', m, name=m['name'], day=f'{month}月{date}日', time=nxt.get('time'), rival=nxt['rival'], club=club, note=f"{nxt['rival']}の日本人：{'・'.join(mates)}", ask='何対何になる？　コメントで')
    return f"{who}がいない{club} {other['games']}試合で{other['scored']}点 出ていた{full['games']}試合は{full['scored']}点", panels, ends


def year_build(m):
    rows, year, worth, hat = m['rows'], m['year'], m['worth'], m['hat']
    count = {month: sum(int(d[5:7]) == month for r in rows for d in r['days']) for month in range(1, 13)}
    part = lambda *months: sum(count[k] for k in months)
    total, spring = sum(count.values()), part(*range(1, 7))
    early = {r['name']: sum(d[5:7] < '07' for d in r['days']) for r in rows}
    ahead = [n for n, v in early.items() if v == max(early.values())]
    if (len(ahead) > 2 or max(early.values()) < 2 or hat['count'] < 3 or hat['day'][5:7] not in ('08', '09') or not all((part(8, 9), part(10, 11), count[12])) or len(rows[0]['days']) <= len(rows[1]['days'])
            or len(rows[1]['days']) == len(rows[2]['days']) or worth[0]['worth'] == worth[1]['worth'] or worth[0]['name'] != rows[0]['name'] or len(worth) < 6 or len({w['worth'] for w in worth[1:6]}) == 1 or m['year'] != int(m['day'][:4])):
        raise shared.Unavailable('この台本は、前半の1位が2人まで・夏に1試合3得点がある・得点の1位と2位が1人ずつ・得点の1位が増やした勝ち点でも1位の年だけです')
    first, second = rows[:2]
    autumn = len({r['name'] for r in rows for d in r['days'] if d[5:7] in ('10', '11')})
    shown = max(n for n in range(2, 6) if worth[n]['worth'] < worth[n-1]['worth'])      # 同じ数の人を途中で切らない
    scene = lambda a, b: dict(year=year, start=a, stop=b, rows=rows)
    ends_at = [spring, spring+part(8, 9), spring+part(8, 9, 10, 11), total]
    day = f"{int(hat['day'][5:7])}月{int(hat['day'][8:])}日"
    panels = [
        panel(f'{year}年の日本人ゴールを、順番に積むのだ！',
              f"5大リーグで{total}点。まず6月までは{spring}点で、{'と'.join(ahead)}が{max(early.values())}点{'ずつ' if len(ahead) > 1 else ''}よ。", 'yearrace', m, **scene(0, ends_at[0])),
        panel('夏からは、どうなったのだ？',
              f"8月と9月で{part(8, 9)}点。{day}は、{hat['name']}が1試合で{hat['count']}点も決めたの。", 'yearrace', m, **scene(ends_at[0], ends_at[1])),
        panel('秋は、だれが決めたのだ？',
              f"10月と11月で{part(10, 11)}点。{autumn}人が決めて、下の順位がどんどん入れ替わったわ。", 'yearrace', m, **scene(ends_at[1], ends_at[2])),
        panel('そして12月なのだ！',
              f"{count[12]}点増えて、1年で{total}点。1位は{first['name']}の{len(first['days'])}点、2位は{second['name']}の{len(second['days'])}点よ。", 'yearrace', m, **scene(ends_at[2], total))]
    ends = panel('チームの勝ち点を増やしたのは、だれなのだ？',
                 f"そこも{worth[0]['name']}で、{worth[0]['worth']}つよ。{year+1}年は誰がいちばん決めるか、コメントで教えてね。",
                 'yearworth', m, rows=worth[:shown], ask=f'{year+1}年の1位は誰？　コメントで')
    return f"{year}年 日本人のゴールを全部並べた 5大リーグで{total}点 1位は{first['name']}の{len(first['days'])}点", panels, ends


def build(m):
    if m.get('kind') in ('late', 'iron', 'reach', 'height', 'without', 'year'):
        return dict(late=late_build, iron=iron_build, reach=reach_build, height=height_build, without=without_build, year=year_build)[m['kind']](m)
    if m.get('kind') == 'duel':
        return duel_build(m)
    if m.get('kind') == 'lower':
        return lower_build(m)
    if m.get('kind') == 'starter':
        return starter_build(m)
    if m.get('kind') == 'together':
        return together_build(m)
    if m.get('kind') == 'unbeaten':
        return unbeaten_build(m)
    if m.get('kind') == 'fouled':
        return fouled_build(m)
    if m.get('kind') == 'target':
        return target_build(m)
    if m['rank'] != 1 or m['inside_goals'] != m['goals'] or 2*m['shots'] >= m['scorer']['shots']:
        raise shared.Unavailable('この台本は、決定率1位・得点は全部エリアの中・本数が得点1位の半分未満の時だけです')
    who = m['name']
    s = m['scorer']
    small = s['name'].split('・')[-1]
    panels = [
        panel(f'{who}、打てば入るのだ！',
              f"今季のリーグ戦で{m['shots']}本打って{m['goals']}得点。決定率{m['rate']}%は、{m['least']}本以上打った{m['among']}人の中で1位よ。",
              'rate', m, name=who, rate=m['rate'], shots=m['shots'], goals=m['goals'], top=m['top'], least=m['least'], among=m['among']),
        panel('それは、どれくらいすごいのだ？',
              f"リーグ全体の平均は{m['average']}%。{who}は、およそ{m['times']}倍ね。",
              'average', m, name=who, rate=m['rate'], average=m['average'], times=m['times']),
        panel('どこから打っているのだ？',
              f"{m['shots']}本中{m['inside']}本が、ペナルティエリアの中。得点は{m['goals']}本とも、エリアの中からよ。",
              'pitch', m, points=m['points'], shots=m['shots'], goals=m['goals'], inside=m['inside']),
        panel('たくさん打っているからなのだ？',
              f"それがね、本数はリーグで{m['shots_rank']}番目なの。得点1位の{small}は{s['shots']}本で{s['goals']}得点。{who}は、その半分以下の本数よ。",
              'dots', m, rows=[dict(name=small, **{k: s[k] for k in ('club', 'shots', 'on_target', 'goals')}),
                               dict(name=who, **{k: m[k] for k in ('club', 'shots', 'on_target', 'goals')})],
              shots_rank=m['shots_rank'])]
    ends = panel('もっと打ったら、もっと入るのだ？',
                 f"{m['shots']}本はまだ少ないから、率は変わりやすいの。今季は何点取るか、コメントで教えてね。",
                 'more', m, name=who, goals=m['goals'])
    return f"{who}の決定率は{m['league']}1位 シュート{m['shots']}本で{m['goals']}得点", panels, ends


NOTES = dict(
    without='games は club の全試合で、played は name が出た試合。full は出た試合、other は離脱後の試合の合計で、shots_each と on_target_each は1試合あたり。goals と assists は name の今季の数、assists_rank はリーグでの順位。injury はクラブが発表した離脱の理由。mates は次の相手にいる日本人選手。',
    height='games は club の全試合で、minutes は name がピッチにいた分、heads は相手がヘディングで打ったシュート（on は name がいた時、goal は得点、corner はコーナーキックから）。on と off の each は90分あたりの本数。average はリーグ全体の1試合1チームあたり。report は監督の話を伝えた報道。official は、ESPN ではオウンゴールで、公式記録ではヘディングの得点の物。next は次の試合。',
    year='rows は year の1月から12月に5大リーグで得点した日本人選手で、days は得点した日（日本時間、1点に1つ）。games は集計した試合の数。hat は1試合の最多得点。worth は、その選手の得点を引いて試合の結果を付け直した時の勝ち点との差の合計で、多い順。',
    reach='held は今季の警告が limit-1 枚の選手のリーグ全体の数で、clubs はそのクラブ別の数。limit 枚になると次の1試合が出場停止になる（ブンデスリーガの決まり）。cards は names の順に、警告を受けた試合。start は先発、into は途中から入った分、out は交代で退いた分、clock は警告の分。'
          'me は club の今の順位表の行。next は次の試合、after はその次の試合。',
    late='winners は name が決めた決勝点（最後に同点から勝ち越した得点）。late は least 分から後の決勝点のリーグ全体の数で、twice はそれを2回以上決めた選手。outings は name が出た試合で、start は先発、into は途中から入った分。'
         'less は winners の試合が引き分けだった場合の勝点と順位。leader は今の首位。',
    iron='run は name が続けて先発した試合の数。seasons は year の夏に始まる季ごとの試合・先発・途中交代（off）・警告（yellow）の数。people は同じ節の数の間に1度でも先発した選手の数で、top は先発の多い順。'
         'offs は途中で交代した試合の番号。injury は最初に先発を外れた試合の欠場の理由（クラブの発表）、gone はその日と相手。1シーズンに警告5枚で1試合の出場停止になる。')


def narration(m, topic=TOPIC, data=None):
    """topic と data は、分析の回（analysis-<名前>）として投稿する時に渡す。"""
    title, panels, ends = build(m)
    names = {m['club']: dict(team_en=m['club'], name_jp=m['club'], abbr='', primary=None, secondary=None, league=m['league'])}
    segments = cast_looks.dress(shared.dialogue_segments(topic, [*panels, ends], None, reactions=()))
    doc = short_common.prepare(dict(
        program=PROGRAM, date_jst=m['day'], topic=topic, topic_key=topic, **(dict(analysis_material=data) if data else {}), event_id=f"shots-{m['name']}-{m['day']}", title=f'{title} #Shorts',
        segments=segments, topic_summary=m, clubs=names, screen_title=m['league'], outro_cta=OUTRO_CTA,
        credit=f"音声: VOICEVOX:ずんだもん・四国めたん　出典: {m['source']}",
        duration_budget=dict(limit=shared.LIMIT, grace=0),
        sanity_materials=[dict(source=m['source'], sport='soccer', facts=m,
                               note='リーグ戦の全試合の記録を選手ごとに足した値。'+(NOTES[m['kind']] if m.get('kind') in NOTES else 'outer はペナルティエリアの外、inner は中からのリーグ全体のシュートと得点で、per は1点に要る本数。inside は name がエリアの中から打った本数。keeper は names の2人目で、outer は外から枠に飛ばされた本数、saved はそのうち止めた本数。rank は失点の少なさの順。me は club、other は rival の順位表の行。' if m.get('kind') == 'duel' else '順位は全試合の結果から作った今の順位。line は順位表の上半分の最後の順位。high は line 位までの相手、low はそれより下の相手との成績。top は上位5クラブで、dropped は下半分の相手との試合で取れなかった勝点（引き分け2・負け3）。rank は同じクラブの中での得点の順。scored は name が得点した試合で、score は自分のクラブが先。' if m.get('kind') == 'lower' else 'full は name が先発した試合、other は先発しなかった試合（途中出場も入る）の合計。each は1試合の得点、lost は1試合の失点、places は相手の今の順位、average はその平均。games の points は、その試合までの勝点の合計。report は移籍を認めるという報道の日と媒体で、クラブの発表ではない。' if m.get('kind') == 'starter' else '順位は全試合の結果から作った。me は主役のクラブ、same は負けの数が同じ上位のクラブ、draws は引き分けの相手と今の順位、low はそのうち下位5チームの数、lost は最後に負けた日本時間の日、rate はセーブ÷（セーブ＋オウンゴールを除く失点）。' if m.get('kind') == 'unbeaten' else 'full は names の3人が全員先発した試合、other はそれ以外の試合の合計。each は1試合の得点、lost は1試合の失点。wins は full のうち勝った試合で、assist は name のアシスト、shots は自分のチームのシュート、faced は相手のシュート。most は同じクラブのほかの選手の最多アシスト。' if m.get('kind') == 'together' else 'each は受けたファウル÷出場試合。front は相手の陣地、back は自分の陣地で受けた回数。mates は同じクラブのほかの選手の多い順。' if m.get('kind') == 'fouled' else 'rate は枠内÷シュート、each は枠内÷出場試合。' if m.get('kind') == 'target' else '決定率は得点÷シュート。')+'順位は同じ条件の選手だけで数えた。')]))
    if shared.estimate(doc) > shared.LIMIT:
        raise shared.Unavailable(f'原稿が制限時間を超えます: {shared.estimate(doc):.1f}秒')
    return shared.tone_gate(doc)


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'], doc['topic'], doc.get('analysis_material'))) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['分析の原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact=dict(fouled='ファウルの集計', together='先発と結果の集計', starter='先発と結果の集計', lower='順位と結果の集計', duel='シュートとセーブの集計', late='得点と結果の集計', iron='先発の集計', reach='警告の集計', height='ヘディングと結果の集計', without='得点とシュートの集計', year='得点の集計').get(doc['topic_summary'].get('kind'), 'シュートの集計'), value=s['meta']['scene'], source=doc['topic_summary']['source'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def metadata(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    m = doc['topic_summary']
    said = '\n'.join(s['text'] for s in doc['segments'] if s['speaker'] == shared.METAN and s['kind'] != 'outro')
    year, month, date = map(int, m['day'].split('-'))
    note = f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。"
    note += (f"順位は{date}日の試合が終わった時点です。セーブ率は、セーブ÷（セーブ＋失点）。オウンゴールは除きました。" if m.get('kind') == 'unbeaten' else
             f"決定率は、得点をシュート数で割った割合です。順位は{m.get('least')}本以上打った{m.get('among')}人の中で比べました。")
    if m.get('kind') == 'target':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。枠内シュートは、ゴールの枠の中に飛んだシュートです。"
                f"1試合あたりの順位は、{m['least']}試合以上に出た{m['among']}人の中で比べました。")
    if m.get('kind') == 'fouled':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。受けたファウルは、相手の反則で止められた回数です。"
                f"1試合あたりの順位は、{m['least']}試合以上に出た{m['among']}人の中で比べました。")
    if m.get('kind') == 'together':
        note = f"{m['league']}の{year}年{month}月{date}日までの{m['club']}の全試合を、3人が全員先発した試合とそれ以外に分けて集計。カップ戦は入っていません。"
    if m.get('kind') == 'starter':
        note = (f"{m['league']}の{year}年{month}月{date}日までの{m['club']}の全試合を、{m['name']}が先発した試合と、しなかった試合（途中出場を含む）に分けて集計。"
                f"チームの結果を分けたもので、1人の影響だけを示す数字ではありません。順位は{date}日の試合が終わった時点。カップ戦は入っていません。"
                f"移籍の話は{m['report']['paper']}の報道で、クラブの発表ではありません。")
    if m.get('kind') == 'lower':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の結果を集計。相手の順位は、{date}日の試合が終わった時点の順位です（対戦した時の順位ではありません）。"
                '落とした勝点は、引き分けを2、負けを3として数えました。')
    if m.get('kind') == 'duel':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。1点に要る本数は、リーグ全体のシュートを得点で割った数です（中からはPKを含みます）。"
                f"{m['names'][1]}の本数は、出場した{m['keeper']['games']}試合で枠に飛んだシュートのうち、打った場所の記録がある物です。")
        if m['keeper']['official'] > m['keeper']['placed']:
            note += f"公式のセーブ{m['keeper']['official']}本のうち{m['keeper']['official']-m['keeper']['placed']}本は場所の記録が無く、入れていません。"
    if m.get('kind') == 'late':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。決勝点は、勝った試合で、最後に同点から勝ち越した得点です。リーグ全体の{m['late']}回にはオウンゴールを含みます。"
                '勝点の比べは、2試合とも引き分けだった場合の計算です。途中出場の時刻は ESPN の記録で、資料によって少し違います。')
    if m.get('kind') == 'iron':
        note = (f"{m['league']}の{m['since']}年夏から{year}年{month}月{date}日までの全試合の記録を集計。比べたのは、{m['since']}-{(m['since']+1)%100}年と翌シーズンの全試合と、今季の{m['seasons'][-1]['starts']}試合目までです。"
                f"欠場の理由は{m['club']}の発表、"
                '出場停止の決まりはブンデスリーガの物。復帰の時期は発表されていません。')
    if m.get('kind') == 'reach':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。警告が{m['limit']}枚になると次の1試合が出場停止になる、ブンデスリーガの決まりで数えました（カップ戦は別です）。"
                '警告の時間は ESPN の記録で、資料によって少し違います。試合の日は日本時間です。')
    if m.get('kind') == 'height':
        note = (f"{m['league']}の{year}年{month}月{date}日までの全試合の実況の記録から、本人がヘディングで打ったシュートを集計（頭でのパスは入れていません）。打たれる前の高いボールの数や、どちらのサイドからだったかは、この記録では分かりません。"
                f"チームの結果を分けたもので、1人の影響だけを示す数字ではありません。カップ戦は入っていません。監督の話は、ドイツの{m['report']['paper']}の取材を伝えた報道からです。"
                + ''.join(f"{int(o['day'][5:7])}月{int(o['day'][8:])}日の{o['rival']}戦の{o['clock']}分は、ブンデスリーガの公式記録に合わせて得点に数えました。" for o in m.get('official', ())))
    if m.get('kind') == 'without':
        note = (f"{m['league']}の{year}年{month}月{date}日までの{m['club']}の全試合を、{m['name']}が出た試合と、離脱後の試合に分けて集計（離脱した試合は、出た試合に入れています）。得点はオウンゴールを含みます。"
                'チームの結果を分けたもので、1人の影響だけを示す数字ではありません。カップ戦と欧州の大会は入っていません。離脱の理由はクラブの発表です。アシストの数は ESPN の記録で、資料によって少し違います。')
    if m.get('kind') == 'year':
        note = (f"{m['year']}年1月から{month}月{date}日まで（日本時間）の、プレミアリーグ・ブンデスリーガ・ラ・リーガ・セリエA・リーグ・アンの{m['games']}試合を集計。カップ戦・欧州の大会・2部は入っていません。"
                '増やした勝ち点は、その選手の得点を引いて試合の結果を付け直した時の差です。')
    who = m.get('names') or ([m['name'].split('・')[-1], m['club']] if m.get('kind') == 'without' else [m['name']])
    word = dict(target='枠内シュート', fouled='受けたファウル', unbeaten='順位', together='先発', starter='先発', lower='順位表', duel='シュート', late='決勝点', iron='連続先発', reach='警告', height='ヘディング', without='得点力', year='日本人ゴール').get(m.get('kind'), '決定率')
    body = '\n\n'.join([said, note, f"出典: {m['source']}", '音声: VOICEVOX:ずんだもん・四国めたん\n立ち絵: 坂本アヒル',
                        ' '.join('#'+tag for tag in (*who, m['league'], 'サッカー', 'Shorts'))])
    return dict(snippet=dict(title=doc['title'], description=body, tags=[*who, m['club'], m['league'], word, '欧州サッカー', 'サッカー', 'コレスポ', 'Shorts'],
                             categoryId='17', defaultLanguage='ja', defaultAudioLanguage='ja'))
