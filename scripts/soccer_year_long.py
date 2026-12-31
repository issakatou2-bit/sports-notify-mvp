"""長編「1年の日本人ゴール」。5大リーグの1年分の日本人のゴールを全部並べ、「勝ち点をいちばん増やしたのは誰か」に答える掛け合い。

材料・検査・投稿は scripts/soccer_player_long.py と同じ入口を通る（材料の view が year の時にここへ来る）。
材料を集める：python scripts/soccer_player_long.py --key japan-goals-2026 --collect --view year --year 2026

増えた勝ち点は、その選手のその試合のゴールを全部引いて結果を付け直し、実際の勝ち点との差を取った物。
得点者の国籍は ESPN の選手登録で確かめるので、名簿に無い選手の得点も拾う（日本語名が無ければ止まる）。
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
ATHLETE = 'https://sports.core.api.espn.com/v2/sports/soccer/athletes/'


def points(mine, other):
    return 3 if mine > other else int(mine == other)


# ---------------------------------------------------------------- 材料を集める
def local(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(JST)


def scorers(event):
    """試合の一覧の1試合から、(選手の番号, 選手の名前) の得点者。オウンゴールとPK戦は入れない。"""
    for play in event['competitions'][0].get('details') or []:
        if play.get('scoringPlay') and not play.get('ownGoal') and not play.get('shootout'):
            for who in (play.get('athletesInvolved') or [])[:1]:
                yield who['id'], who['displayName']


def goals_of(summary, league, japanese, names, label):
    """1試合の全得点を順に数え、日本人の得点の行を返す。最後の点数が公式と違えば止める。"""
    one = summary['header']['competitions'][0]
    sides = {t['team']['id']: dict(club=label(t['team']['displayName']), final=int(t['score'])) for t in one['competitors']}
    score, rows = dict.fromkeys(sides, 0), []
    for play in summary.get('keyEvents', []):
        if not play.get('scoringPlay') or play.get('shootout'):
            continue
        me = play['team']['id']
        other = next(i for i in sides if i != me)
        before = [score[me], score[other]]
        score[me] += 1
        kind = (play.get('type') or {}).get('type') or ''
        who = ((play.get('participants') or [{}])[0].get('athlete') or {})
        if who.get('id') in japanese and not kind.startswith('own-goal'):
            name = who['displayName']
            if name not in names:
                raise ValueError('得点した日本人選手の日本語名がありません（soccer_shots_data.NAMES に足す）: '+name)
            rows.append(dict(start=local(one['date']).isoformat(), day=local(one['date']).date().isoformat(), league=league, name=names[name],
                             club=sides[me]['club'], rival=sides[other]['club'], clock=play['clock']['displayValue'].replace("'", ''),
                             how='PK' if kind.startswith('penalty') else 'ヘッド' if 'header' in kind else '', before=before, final=[sides[me]['final'], sides[other]['final']]))
    if any(score[i] != sides[i]['final'] for i in sides):
        raise ValueError(f"試合 {summary['header']['id']} の得点の数が結果と合いません")
    return rows


def gather(year, memo=(), today=None):
    import soccer_shots_data as data
    import soccer_shots_story as story
    today = today or datetime.now(JST).date()
    months = [f'{year}{m:02d}' for m in range(1, 13)]+[f'{year+1}01']
    # 日本時間の1月1日の試合が、現地では前の年の12月31日のことがある。
    events, seen = [], set()
    for league in data.LEAGUES:
        for month in [f'{year-1}12']+months:
            for event in data.get(f'{data.API}{league}/scoreboard?dates={month}&limit=400').get('events', []):
                if (league, event['id']) not in seen:
                    seen.add((league, event['id']))
                    events.append((league, event))
    inside = [(league, e) for league, e in events if local(e['date']).year == year]
    done = [(league, e) for league, e in inside if e['status']['type'].get('completed')]
    people = {i for _, e in done for i, _ in scorers(e)}
    with ThreadPoolExecutor(6) as pool:
        japanese = {i for i, row in zip(people, pool.map(lambda i: data.get(ATHLETE+i), people)) if (row or {}).get('citizenship') == 'Japan'}
        hits = [(league, e['id']) for league, e in done if any(i in japanese for i, _ in scorers(e))]
        found = pool.map(lambda h: goals_of(data.get(f'{data.API}{h[0]}/summary?event={h[1]}'), data.LEAGUES[h[0]], japanese, data.japanese_names(), story.label), hits)
        goals = sorted((g for rows in found for g in rows), key=lambda g: (g['start'], g['name']))
    expected = sum(i in japanese for _, e in done for i, _ in scorers(e))
    if expected != len(goals):
        raise ValueError(f'日本人の得点の数が、試合の一覧{expected}と試合ごとの記録{len(goals)}で違います')
    clubs = {g['name']: g['club'] for g in goals}         # 今のクラブ（最後に決めた時のクラブ）
    coming = []
    for league, event in events:
        when = local(event['date'])
        if when.year == year+1 and not event['status']['type'].get('completed'):
            comp = event['competitions'][0]
            sides = {t.get('homeAway'): story.label(t['team']['displayName']) for t in comp['competitors']}
            if set(sides.values()) & set(clubs.values()):
                coming.append(dict(day=when.date().isoformat(), time=when.strftime('%H:%M') if comp.get('timeValid', True) else '', home=sides['home'], away=sides['away'], league=data.LEAGUES[league]))
    return dict(view='year', year=year, name='日本人選手', club=goals[-1]['club'], league='5大リーグ', source='ESPN', checked_on=today.isoformat(),
                day=max(local(e['date']) for _, e in done).date().isoformat(), season_games=len(done), left=len(inside)-len(done), memo=list(memo), goals=goals,
                next=min(coming, key=lambda n: (n['day'], n['time'])), coming=sorted(coming, key=lambda n: (n['day'], n['time'])))


# ---------------------------------------------------------------- 計算と検査
def facts(m):
    goals, people = m['goals'], {}
    for g in goals:
        row = people.setdefault(g['name'], dict(name=g['name'], goals=0, matches={}))
        row['club'] = g['club']
        row['goals'] += 1
        row['matches'].setdefault(g['start'], []).append(g)
    for row in people.values():
        row['matches'] = [dict(day=gs[0]['day'], club=gs[0]['club'], rival=gs[0]['rival'], final=gs[0]['final'], count=len(gs), goals=gs, less=[gs[0]['final'][0]-len(gs), gs[0]['final'][1]],
                               worth=points(*gs[0]['final'])-points(gs[0]['final'][0]-len(gs), gs[0]['final'][1])) for gs in row['matches'].values()]
        row['worth'] = sum(g['worth'] for g in row['matches'])
    by_goals = sorted(people.values(), key=lambda p: (-p['goals'], p['matches'][0]['day']))
    ranked = sorted((p for p in people.values() if p['worth']), key=lambda p: (-p['worth'], p['goals'], p['matches'][0]['day']))
    steps = sorted({p['worth'] for p in ranked}, reverse=True)
    tiers = [[p for p in ranked if p['worth'] == s] for s in steps]
    zero = [p for p in people.values() if not p['worth']]
    clubs = {}
    for g in goals:
        clubs[g['club']] = clubs.get(g['club'], 0)+1
    # 決めても負けた試合のうち、点差が1つの物。いちばん新しい物を例にする。
    lost = [x for p in zero for x in p['matches'] if x['final'][0]-x['final'][1] == -1 and x['goals'][0]['before'][0]+1 >= x['goals'][0]['before'][1]]
    every = [dict(x, name=p['name']) for p in people.values() for x in p['matches']]
    top = {p['name'] for t in tiers[:2] for p in t}
    return dict(every_goal=goals, count=len(goals), people=len(people), by_goals=by_goals, ranked=ranked, tiers=tiers, zero=zero, best_club=max(clubs.items(), key=lambda c: c[1]),
                first_half=sum(g['day'][5:7] < '07' for g in goals), lost=dict(max(lost, key=lambda x: x['day']), name=next(p['name'] for p in zero if any(x['day'] == max(lost, key=lambda q: q['day'])['day'] for x in p['matches']))) if lost else None,
                hat=max(every, key=lambda x: x['count']),
                samples=[max((x for x in every if x['worth'] == 0 and x['final'][0] > x['final'][1] and x['name'] not in top), key=lambda x: x['final'][0]-x['final'][1], default=None),
                         next((x for x in sorted(every, key=lambda x: x['day']) if x['worth'] == 1 and x['count'] == 1 and x['name'] not in top), None),
                         next((x for x in sorted(every, key=lambda x: x['day']) if x['worth'] == 2 and x['count'] == 1 and x['name'] not in top), None)])


def validate_material(m):
    def need(ok, what):
        if not ok:
            raise ValueError('1年のゴールの材料の数字が合いません: '+what)
    goals, f = m['goals'], facts(m)
    need([g['start'] for g in goals] == sorted(g['start'] for g in goals) and all(g['day'][:4] == str(m['year']) and g['day'] <= m['day'] for g in goals), '日付')
    need(all(g['before'][0]+1 <= g['final'][0] and g['before'][1] <= g['final'][1] for g in goals), '得点の前後の点数')
    need(all(x['less'][0] >= 0 and 0 <= x['worth'] <= 3 for p in f['by_goals'] for x in p['matches']), '増えた勝ち点')
    need(m['next']['day'][:4] == str(m['year']+1) and m['coming'][0] == m['next'], '次の年の試合')
    need(m['left'] >= 0 and m['season_games'] > 1000, '試合の数')
    # この回の筋（1位が1人・得点の順と増えた勝ち点の順が違う・3つの例がある）が成り立つ材料に限る。
    order = [p['goals'] for t in f['tiers'] for p in t]
    if not (len(f['tiers']) >= 3 and len(f['tiers'][0]) == 1 and len(f['tiers'][1]) <= 2 and len(f['zero']) >= 3 and all(f['samples']) and f['lost'] and order != sorted(order, reverse=True) and f['by_goals'][0]['goals'] > f['by_goals'][1]['goals']):
        raise ValueError('「勝ち点をいちばん増やしたのは誰か」の筋に合う材料ではありません')


# ---------------------------------------------------------------- 題と説明
def title(m):
    f = facts(m)
    a, b = f['by_goals'][:2]
    return f"{m['year']}年 日本人の{f['count']}ゴールで勝ち点をいちばん増やしたのは誰か {a['name']}{a['goals']}得点・{b['name']}{b['goals']}得点"


def cover(m):
    f = facts(m)
    return dict(sport='soccer', tag='欧州サッカー', period=f"{m['year']}年", head=['勝ち点を', '増やした人'], sub=f"日本人{f['count']}ゴールを全部計算", mood='指さし')


def description_lines(m):
    f = facts(m)
    day = date.fromisoformat(m['day'])
    return [f"{m['year']}年に欧州の5大リーグで日本人選手が決めた{f['count']}ゴールを全部並べ、増えた勝ち点で比べます。",
            [f"集計の範囲：{m['year']}年1月から{day.month}月{day.day}日まで（日本時間）の、プレミアリーグ・ブンデスリーガ・ラ・リーガ・セリエA・リーグ・アンの{m['season_games']}試合。カップ戦・欧州の大会・2部と、ほかの国のリーグは含みません。",
             '増えた勝ち点は、その選手がその試合で決めた得点を引いて結果を付け直し、実際の勝ち点と比べた差です。同じ試合で日本人が2人決めた時は、1人ずつ計算しました。得点の無い試合の貢献（アシストや守備）は入りません。',
             '国籍は ESPN の選手登録で確かめました。オウンゴールは含みません。']]


# ---------------------------------------------------------------- 台本
def dialogue(m, kit):
    """kit は soccer_player_long.Script（画面と台詞を積む入れ物）。"""
    f, year = facts(m), m['year']
    z, t, card, note, chapter, day = kit.z, kit.t, kit.card, kit.note, kit.chapter, kit.day
    memo = list(m.get('memo') or [])
    date_ = lambda d: f'{date.fromisoformat(d).month}/{date.fromisoformat(d).day}'
    score = lambda pair: f'{pair[0]}対{pair[1]}'
    word = lambda pair: '勝ち' if pair[0] > pair[1] else '引き分け' if pair[0] == pair[1] else '負け'
    names = lambda people: '・'.join(p['name'] for p in people)
    late = lambda g: '90分過ぎ' if '+' in g['clock'] and g['clock'].startswith('90') else f"{g['clock'].split('+')[0]}分"
    leader, follower = f['by_goals'][:2]
    first, second, third = f['tiers'][:3]
    top = first[0]

    # 1. 始まり
    ref = card('opening', 'opening', f'{year}年の日本人ゴール', [f"{f['count']}点", f"決めた選手 {f['people']}人"], [p['name'] for p in f['by_goals'][:3]], layout='week_hook',
               tiles=[dict(label='決めた選手', value=f['people'], unit='人'), dict(label='日本人のゴール', value=f['count'], unit='点')],
               rows=[[p['name'], f"{p['club']}　{p['goals']}得点", p['club']] for p in f['by_goals'][:3]], club=leader['club'], aside=note('投稿者メモ', memo[0] if memo else ''))
    z(f'{year}年も、ヨーロッパで日本人選手がたくさんゴールを決めたのだ！', ref)
    t(f"5大リーグだけで{f['count']}点。決めたのは{f['people']}人よ。いちばん多いのは、{leader['name']}の{leader['goals']}得点ね。", ref)
    z('じゃあ、いちばんチームを助けたのも、たくさん決めた人なのだ？', ref)
    t('それが今日の問いね。ゴールの数ではなく、増やした勝ち点で比べるわ。', ref)
    ahead = ['1年のゴールを順番に再生', '1点の重さの決め方', '勝ち点をいちばん増やした選手']
    ref = card('ahead', 'opening', 'このあと分かること', ahead, [], layout='week_teaser', title='このあと分かること', rows=ahead, club=leader['club'],
               aside=note('集計の範囲', f"{year}年の5大リーグ{m['season_games']}試合。カップ戦と欧州の大会は入れていません。"))
    z('数じゃなくて勝ち点で比べると、順番が入れかわりそうなのだ。わくわくするのだ！', ref)
    t(f"{f['count']}点を順番に見て、1点の重さを決めて、最後に順位を出すわね。", ref)

    # 2. 1年を再生
    part = chapter('race', '1年を再生')
    rows = [dict(name=p['name'], club=p['club'], days=[g['day'] for x in p['matches'] for g in x['goals']]) for p in f['by_goals']]
    ref = card('race', part, f'{year}年のゴールを順番に', [f"{p['name']} {p['goals']}点" for p in f['by_goals']], [p['name'] for p in f['by_goals']], layout='week_race', title=f'{year}年のゴールを順番に',
               year=year, until=m['day'], rows=rows, club=leader['club'], aside=note('図の見方', '四角1つが1点。右上の月と一緒に、決めた順に増えます。'))
    start = m['goals'][0]
    t('まずは1月から、決めた順に積んでいくわ。四角1つが1点よ。', ref)
    z(f"{year}年の最初のゴールは、{start['name']}なのだ！", ref)
    level = start['before'][0]+1 == start['before'][1]
    t(f"{day(start['day'])}の{start['rival']}戦で、{'追いつくゴール' if level else 'ゴール'}ね。昨季の分は、6月までで{f['first_half']}点よ。", ref)
    hat = f['hat']
    z('夏からは一気に増えたのだ！四角がどんどん積まれていくのだ！', ref)
    t(f"8月に始まった今季だけで{f['count']-f['first_half']}点よ。{day(hat['day'])}の{hat['rival']}戦では、{hat['name']}が1試合で{hat['count']}点も決めたわ。", ref)
    club, many = f['best_club']
    z("一度にそんなに決めたのは、すごいのだ！クラブで比べると、どこが多いのだ？", ref)
    t(f"いちばん多いのは{club}の{many}点。{len({g['name'] for g in f['every_goal'] if g['club'] == club})}人で決めたの。", ref)

    # 3. 1点の重さ
    part = chapter('weight', '1点の重さ')
    zero, one, two = f['samples']
    lines = lambda xs: [dict(date=date_(x['day']), club=x['club'], rival=x['rival'], name=x['name'], count=x['count'], final=x['final'], less=x['less'], worth=x['worth']) for x in xs]
    said = lambda xs: [f"{x['name']} {x['rival']}戦 {x['final'][0]}-{x['final'][1]} 勝ち点＋{x['worth']}" for x in xs]
    ref = card('weight', part, 'そのゴールが無かったら', said([zero, one, two]), [x['name'] for x in (zero, one, two)], layout='week_worth', title='そのゴールが無かったら', rows=lines([zero, one, two]), club=two['club'],
               aside=note('計算の決まり', '勝ちは勝ち点3、引き分けは1、負けは0。ゴールを引いて、結果を付け直します。'))
    z('でも、ゴールの重さなんて、どうやって決めるのだ？', ref)
    t('1点の重さは、そのゴールが無かったら勝ち点がいくつ減っていたか。それで決めるわ。', ref)
    t(f"{zero['name']}の{zero['rival']}戦は、{score(zero['final'])}の勝ち。1点引いても勝ちだから、増やした勝ち点は0ね。", ref)
    z('たくさん取って勝った試合だと、ゴールを引いても結果は変わらないのだ。', ref)
    t(f"{one['name']}の{one['rival']}戦は{score(one['final'])}。無ければ{word(one['less'])}だったから、{one['worth']}つ。{two['name']}の{two['rival']}戦は{score(two['final'])}。無ければ{word(two['less'])}で、{two['worth']}つよ。", ref)
    z('引き分けを勝ちに変えるゴールが、いちばん重いのだ！', ref)
    right = len(f['ranked'])
    options = [right-3, right, right+3] if right > 4 else [right, right+3, right+6]
    ref = card('choice', part, f"{f['people']}人のうち何人？", [f'{v}人' for v in options], [], layout='week_choice', title='勝ち点を増やした選手は何人？', sub=f"ゴールを決めた{f['people']}人の中で",
               options=[str(v) for v in options], unit='人', club=leader['club'], aside=note('ヒント', '負けた試合のゴールは、何点決めても勝ち点が増えません。'))
    t(f"ここで問題よ。ゴールを決めた{f['people']}人のうち、勝ち点を増やしたのは何人だと思う？", ref)
    z('せっかく決めたのだ。ほとんど全員だと思うのだ！', ref)

    # 4. 順位
    part = chapter('rank', '勝ち点の順位')
    listed = [dict(name=p['name'], club=p['club'], value=p['worth'], goals=p['goals'], on=p in first) for p in f['ranked']]
    hidden = len(first)+len(second)
    base = dict(layout='week_worthrank', title='ゴールで増やした勝ち点', rows=listed, club=top['club'])
    below = [f"{p['name']} ＋{p['worth']}" for p in f['ranked'][hidden:]]
    ref = card('rank_ask', part, 'ゴールで増やした勝ち点', below, [p['name'] for p in f['ranked'][hidden:]], hidden=hidden, **base, aside=note('言葉の説明', '順位は、増やした勝ち点の合計です。かっこの中が得点の数です。'))
    t(f"答えは{right}人。残りの{len(f['zero'])}人は、決めても勝ち点が増えなかったの。", ref)
    lost = f['lost']
    z('ええっ、決めたのに増えないのは、くやしいのだ！', ref)
    t(f"たとえば{lost['name']}は、{day(lost['day'])}の{lost['rival']}戦でゴール。でも試合は{score(lost['final'])}で負けたの。いいゴールでも、勝ち点には残らないのよ。", ref)
    z('負けたら0なのは、きびしいのだ……。じゃあ、順位はどうなったのだ？', ref)
    t(f"{hidden+1}番目は、{names(third).replace('・', 'と') if len(third) < 4 else str(len(third))+'人が並んで'}{'' if len(third) < 4 else ''}。{'どちらも' if len(third) == 2 else ''}{third[0]['worth']}つ増やしたわ。", ref)
    z(f'まだ{hidden}人、名前が隠れているのだ。だれなのだ？', ref)
    ref = card('second', part, f"2番目は{names(second)}", said([dict(x, name=p['name']) for p in second for x in p['matches']]), [p['name'] for p in second], layout='week_worth', title=f"2番目　{names(second)}　＋{second[0]['worth']}",
               rows=lines([dict(x, name=p['name']) for p in second for x in p['matches']]), club=second[0]['club'], aside=note('投稿者メモ', memo[1] if len(memo) > 1 else ''))
    p = second[0]
    every = [dict(x, name=q['name']) for q in second for x in q['matches']]
    if len(second) == 1:
        t(f"2番目は{p['name']}。ゴールは{p['goals']}つ{'だけ' if p['goals'] <= 3 else ''}なのに、勝ち点を{p['worth']}つ増やしたの。", ref)
    else:
        t(f"2番目は{names(second).replace('・', 'と')}。どちらも勝ち点を{p['worth']}つ増やしたの。", ref)
    # 同点の場面で決めて、そのまま勝った決勝点
    winners = [x for x in every if x['worth'] == 2 and x['count'] == 1 and x['goals'][0]['before'] == x['less']]
    if len(winners) == 2 and len(second) == 1:
        a, b = winners
        t(f"{day(a['day'])}の{a['rival']}戦は{late(a['goals'][0])}、{day(b['day'])}の{b['rival']}戦は{late(b['goals'][0])}。どちらも、同点から勝ちを決めたゴールよ。", ref)
        z('2つとも、引き分けを勝ちに変えたのだ！終わりぎわに決めるなんて、しびれるのだ！', ref)
    else:
        z('大事な所で決めていたのだ！', ref)
    helped = [x for x in top['matches'] if x['worth']]
    ref = card('first', part, f"1番目は{top['name']}", said([dict(x, name=top['name']) for x in helped]), [top['name']], layout='week_worth', title=f"1番目　{top['name']}　＋{top['worth']}",
               rows=lines([dict(x, name=top['name']) for x in helped]), club=top['club'], aside=note('補足', f"{top['goals']}得点は{len(top['matches'])}試合で決めた物。勝ち点が増えたのは、そのうち{len(helped)}試合です。"))
    t(f"そして1番目は{top['name']}。勝ち点を{top['worth']}つ増やしたわ。", ref)
    z('ゴールの数でも勝ち点でも、1番なのだ！' if top is leader else 'ゴールの数の1番とは、ちがう人なのだ！', ref)
    big = max(helped, key=lambda x: (x['worth'], x['day']))
    t(f"{len(top['matches'])}試合で決めて、そのうち{len(helped)}試合で勝ち点が増えたの。{day(big['day'])}の{big['rival']}戦も、{top['name']}の{'得点' if big['count'] > 1 else '1点'}が無ければ{word(big['less'])}だったわ。", ref)
    ref = card('rank', part, 'ゴールで増やした勝ち点', [f"{p['name']} ＋{p['worth']}" for p in f['ranked']], [p['name'] for p in f['ranked']], hidden=0, before='first', **base,
               aside=note('図の見方', '黄緑が1番目。かっこの中が得点の数です。'))
    t(f"これが{right}人の順位よ。得点の数が多い順とは、並び方が違うのよ。", ref)
    if len({p['club'] for p in first+second}) == 1:
        z(f"上の2人は、どちらも{top['club']}なのだ！", ref)

    # 5. 差がついた理由（決めた試合の勝敗）
    record = lambda p: [sum(points(*x['final']) == v for x in p['matches']) for v in (3, 1, 0)]
    said_record = lambda p: ''.join(f'{v}{w}' for v, w in zip(record(p), ('勝', '分け', '敗')) if v)
    many_goals = [p for p in f['by_goals'] if p['goals'] >= 3]
    twin = next(((p, q) for p in many_goals for q in many_goals if p['goals'] > q['goals'] and p['worth'] == q['worth'] and record(p)[2] and not record(q)[2]), None)
    if twin and not record(top)[2]:
        more, less = twin
        part = chapter('why', 'なぜ差がついたのか')
        ref = card('why', part, '決めた試合で負けなかった割合', [f"{p['name']} {said_record(p)}" for p in many_goals], [p['name'] for p in many_goals], layout='week_rates', title='決めた試合で負けなかった割合',
                   groups=[dict(head='3点以上決めた選手。右は決めた試合の勝敗', rows=[dict(name=p['name'], value=round(100*(1-record(p)[2]/len(p['matches']))), text=said_record(p), on=p is top) for p in many_goals])], club=top['club'],
                   aside=note('見立て', '負けた試合のゴールは勝ち点に残りません。決めた試合を落とさないチームほど、1点が生きます。'))
        z(f"でも、{more['name']}のほうがたくさん決めているのに、{less['name']}と同じ順位なのだ。どうしてなのだ？", ref)
        t(f"決めた試合の結果を見ると分かるわ。{top['name']}が決めた{len(top['matches'])}試合は{said_record(top)}で、1つも負けていないの。{less['name']}も負けなしよ。", ref)
        t(f"でも{more['name']}は、決めた{len(more['matches'])}試合のうち{record(more)[2]}試合が負け。そのゴールは、勝ち点に残らなかったのよ。", ref)
        z('点を決めるだけじゃなくて、チームが負けないことも大事なのだ！', ref)

    # 6. 1点あたり
    part = chapter('each', '1ゴールの重さ')
    several = sorted((p for p in f['ranked'] if p['goals'] >= 2), key=lambda p: (-p['worth']/p['goals'], -p['goals']))
    each = lambda p: round(p['worth']/p['goals'], 1)
    ref = card('each', part, '1ゴールで増やした勝ち点', [f"{p['name']} {each(p)}" for p in several], [p['name'] for p in several], layout='week_rates', title='1ゴールで増やした勝ち点',
               groups=[dict(head='2点以上決めた選手。増やした勝ち点÷得点', rows=[dict(name=p['name'], value=each(p), text=str(each(p)), on=p is several[0]) for p in several])], club=several[0]['club'],
               aside=note('言葉の説明', '1ゴールで増やせる勝ち点は、多くて2つです。'))
    z('ゴール1つの重さで比べると、だれが1番なのだ？', ref)
    champion = several[0]
    t(f"{champion['name']}よ。1ゴールあたり{each(champion)}。"+('1ゴールで増やせるのは多くて2つだから、これより上は無いの。' if each(champion) == 2 else f"次が{several[1]['name']}の{each(several[1])}ね。"), ref)
    z('大事な場面で決めると、ひとつのゴールがこんなに大きくなるのだ！', ref)
    final = [f"いちばん増やしたのは{top['name']}（＋{top['worth']}）", f"1ゴールの重さは{champion['name']}（{each(champion)}）", f"勝ち点を増やしたのは{f['people']}人のうち{right}人"]
    ref = card('answer', part, 'この回の答え', final, [top['name'], champion['name']], layout='week_teaser', title='この回の答え', rows=final, club=top['club'],
               aside=note('計算の注意', 'ゴールだけの計算です。アシストや守備の貢献は入っていません。'))
    t(f"答えをまとめるわ。勝ち点をいちばん増やしたのは{top['name']}で、{top['worth']}つ。1ゴールの重さなら、{champion['name']}よ。", ref)
    z('数が多い人も、大事なゴールを決めた人も、どっちもすごいのだ！', ref)

    # 7. 次の年
    part = chapter('next', f'{year+1}年の始まり')
    coming, used = [], set()
    for p in f['ranked']+f['zero']:                   # 順位の上から、クラブが重ならないように3試合
        nxt = next((n for n in m['coming'] if p['club'] in (n['home'], n['away'])), None)
        if nxt and p['club'] not in used and len(coming) < 3:
            used.add(p['club'])
            coming.append(dict(nxt, name=p['name'], club=p['club']))
    coming.sort(key=lambda n: (n['day'], n['time']))
    shown = lambda n: date_(n['day'])+(f" {n['time']}" if n['time'] else '')
    ref = card('next', part, f'{year+1}年の最初の試合（日本時間）', [f"{shown(n)} {n['home']} 対 {n['away']}" for n in coming], [n['name'] for n in coming], layout='week_hook',
               tiles=[dict(label=f'{year}年の日本人ゴール', value=f['count'], unit='点')], rows=[[n['name'], f"{shown(n)}　{n['home']} 対 {n['away']}", n['club']] for n in coming], club=coming[0]['club'],
               aside=note('時刻', '試合の始まりは日本時間です。'))
    z(f'{year+1}年も、ゴールがたくさん見たいのだ！どうなりそうなのだ？', ref)
    after = f['count']-f['first_half']
    if after > f['first_half']:
        t(f"今季は8月から年末までで{after}点。このペースが続けば、{year+1}年の前半は、{year}年の前半の{f['first_half']}点を超えそうよ。", ref)
        z('それは楽しみなのだ！この選手たちの次の試合は、いつなのだ？', ref)
    n = coming[0]
    t(f"この3つのクラブで、年が明けて最初に試合があるのは{n['name']}の{n['club']}。{day(n['day'])}{kit.clock(n['time'])}、日本時間ね。{n['away'] if n['club'] == n['home'] else n['home']}と戦うわ。" if len(coming) == 3 else
      f"年が明けて最初は{n['name']}の{n['club']}。{day(n['day'])}{kit.clock(n['time'])}、日本時間よ。", ref)
    question = f'{year+1}年、いちばん多く決めるのは誰？'
    ref = card('closing', part, 'コメントで教えてほしい', [question], [], layout='week_ask', title='コメントで教えてほしい', question=question, sub=f"{year}年の1位は{leader['name']}の{leader['goals']}得点",
               home=dict(name=leader['club']), away=dict(name=follower['club']))
    z(f'{year+1}年にいちばん多くゴールを決めるのは誰だと思うか、コメントで教えてほしいのだ！', ref)
    kit.outro(ref)
    return f'{year}年の日本人ゴール'
