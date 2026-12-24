"""長編「選手1人の深掘り」のキーパー版。「リーグの中で何番目に止めているのか」に、数字だけで答える掛け合い。

材料・検査・投稿は scripts/soccer_player_long.py と同じ入口を通る（材料の view が keeper の時にここへ来る）。
材料を集める：python scripts/soccer_player_long.py --key suzuki-zion-2026 --collect --view keeper --player "Zion Suzuki" --club "アストン・ヴィラ" --league eng.1 --before "Emiliano Martínez"

セーブ率は、セーブ÷（セーブ＋失点）。オウンゴールはキーパーの記録に入れない。数字は ESPN の試合ごとの記録を全試合ぶん足した物。
"""
from datetime import date, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
LEAST = 8           # この試合数以上に出たキーパーの中で比べる


def percent(part, whole):
    return round(100*part/whole, 1)


# ---------------------------------------------------------------- 材料を集める
def keepers(summaries, label):
    """キーパーごとの合計と試合ごとの記録。1試合に2人出た時は、それぞれの出番で数える。"""
    found = {}
    for summary in summaries:
        one = summary['header']['competitions'][0]
        when = datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST)
        sides = {t['team']['id']: dict(club=label(t['team']['displayName']), goals=int(t['score']), home=t.get('homeAway') == 'home') for t in one['competitors']}
        for team in summary['rosters']:
            me = sides[team['team']['id']]
            rival = next(s for s in sides.values() if s is not me)
            own = sum(int(s.get('value') or 0) for r in team.get('roster', []) for s in r.get('stats', []) if s['name'] == 'ownGoals')
            played = []
            for row in team.get('roster', []):
                stats = {s['name']: int(s.get('value') or 0) for s in row.get('stats', [])}
                if (row.get('position') or {}).get('abbreviation') == 'G' and stats.get('appearances'):
                    played.append((row, stats))
            for row, stats in played:
                # 途中で代わった試合のオウンゴールは、どちらの出番か分からないので引かない。
                conceded = stats['goalsConceded']-(own if len(played) == 1 else 0)
                game = dict(start=when.isoformat(), day=when.date().isoformat(), rival=rival['club'], home=me['home'], scored=me['goals'],
                            against=rival['goals'], saves=stats['saves'], conceded=conceded, own=own, first=bool(row.get('starter')))
                keeper = found.setdefault(row['athlete']['displayName'], dict(name=row['athlete']['displayName'], club='', games=[]))
                keeper['club'] = me['club']
                keeper['games'].append(game)
    for keeper in found.values():
        keeper['games'].sort(key=lambda g: g['start'])
        keeper['saves'] = sum(g['saves'] for g in keeper['games'])
        keeper['conceded'] = sum(g['conceded'] for g in keeper['games'])
    return found


def total(keeper):
    return dict(name=keeper['name'], club=keeper['club'], games=len(keeper['games']), saves=keeper['saves'], conceded=keeper['conceded'])


def gather(player, club, league, before, memo=(), today=None, moved=''):
    import soccer_shots_data as data
    import soccer_shots_story as story
    today = today or datetime.now(JST).date()
    last, summaries = data.collect(league, today, lambda rows: (list(rows),))
    _, older = data.collect(league, date(today.year-(today.month < 7), 6, 30), lambda rows: (list(rows),))
    events = []
    year, month = today.year, today.month
    for _ in range(3):
        events += data.get(f'{data.API}{league}/scoreboard?dates={year}{month:02d}&limit=400').get('events', [])
        year, month = (year+1, 1) if month == 12 else (year, month+1)
    return assemble(data.LEAGUES[league], summaries, older, events, player, club, before, data.japanese_names(), last, story.label, memo, today, moved)


def assemble(league, summaries, older, events, player, club, before, names, day, label, memo, today, moved=''):
    import soccer_shots_data as data
    import soccer_shots_story as story

    def jp(name):
        if name not in names:
            raise ValueError('キーパーの日本語名がありません（soccer_shots_data.NAMES に足す）: '+name)
        return names[name]
    home_names = {p['name_en'] for p in __import__('json').loads((data.ROOT/'data/soccer_voice_names.json').read_text(encoding='utf8'))['players']}
    now, past = keepers(summaries, label), keepers(older, label)
    mine = now[player]
    games = [dict(day='', sides=[dict(club=label(t['team']['displayName']), goals=int(t['score'])) for t in s['header']['competitions'][0]['competitors']]) for s in summaries]
    table = story.standings(games)
    field = sorted((dict(total(k), name=names.get(k['name'], k['name'])) for k in now.values() if len(k['games']) >= LEAST),
                   key=lambda k: (-k['saves']/(k['saves']+k['conceded']), k['name']))
    everyone = dict(saves=sum(k['saves'] for k in now.values()), conceded=sum(k['conceded'] for k in now.values()))
    # 主役が出なかったクラブの試合（別のキーパーの記録から）。
    missed = [dict(g) for k in now.values() if k['club'] == club and k['name'] != player
              for g in k['games'] if g['start'] not in {x['start'] for x in mine['games']}]
    upcoming = []
    for event in events:
        if event['status']['type'].get('completed'):
            continue
        comp = event['competitions'][0]
        sides = {label(t['team']['displayName']): t.get('homeAway') == 'home' for t in comp['competitors']}
        if club in sides:
            upcoming.append((datetime.fromisoformat(event['date'].replace('Z', '+00:00')).astimezone(JST), sides, comp.get('timeValid', True)))
    when, sides, known = min(upcoming, key=lambda r: r[0])
    rival = next(c for c in sides if c != club)
    # 前のキーパーと向かい合った試合（あれば）。
    duel = next((dict(day=g['day'], scored=g['scored'], against=g['against'], saves=g['saves'], conceded=o['conceded']) for g in reversed(mine['games'])
                 for o in now[before]['games'] if o['start'] == g['start'] and g['rival'] == now[before]['club']), None)
    japanese = [dict(name=names[p['name']], games=p['games'], shots=p['shots'], goals=p['goals']) for p in data.totals(summaries)[0]
                if p['name'] in home_names and label(p['club']) == rival]
    return dict(view='keeper', duel=duel, moved=moved, checked_on=today.isoformat(), source='ESPN', league=league, day=day, season_games=len(summaries), teams=len(table),
                name=jp(player), club=club, memo=list(memo), least=LEAST, field=field, everyone=everyone, matches=mine['games'], missed=missed,
                saves=mine['saves'], conceded=mine['conceded'], place=table[club]['place'], points=table[club]['points'],
                before=dict(past=dict(total(past[before]), name=jp(before)), now=dict(total(now[before]), name=jp(before)),
                            season_games=len(older)),
                next=dict(japanese=sorted(japanese, key=lambda p: -p['games']), day=when.date().isoformat(), time=when.strftime('%H:%M') if known else '', rival=rival, home=sides[club],
                          place=table[rival]['place'], points=table[rival]['points'], goals=sum(s['goals'] for g in games for s in g['sides'] if s['club'] == rival),
                          games=sum(rival in [s['club'] for s in g['sides']] for g in games)))


# ---------------------------------------------------------------- 材料の検査と計算
def rate(k):
    return percent(k['saves'], k['saves']+k['conceded'])


def outcome(g):
    return 'win' if g['scored'] > g['against'] else 'loss' if g['scored'] < g['against'] else 'draw'


def facts(m):
    games = m['matches']
    everyone, faced = m['everyone'], m['saves']+m['conceded']
    run = len(games)
    while run and outcome(games[run-1]) != 'loss':
        run -= 1
    count = lambda rows: {k: sum(outcome(g) == k for g in rows) for k in ('win', 'draw', 'loss')}
    worst = sorted((g for g in games if g['conceded'] >= 3), key=lambda g: (-g['conceded'], g['start']))
    kept = dict(saves=m['saves']-sum(g['saves'] for g in worst), conceded=m['conceded']-sum(g['conceded'] for g in worst))
    others = [k for k in m['field'] if k['name'] != m['name']]
    average = everyone['saves']/(everyone['saves']+everyone['conceded'])
    past, now = m['before']['past'], m['before']['now']
    return dict(rate=rate(m), faced=faced, average=percent(everyone['saves'], everyone['saves']+everyone['conceded']),
                rank=1+sum(k['saves']/(k['saves']+k['conceded']) > m['saves']/faced for k in others), among=len(m['field']),
                extra=round(m['saves']-faced*average), clean=sum(not g['against'] for g in games), run=run, unbeaten=len(games)-run,
                first=count(games[:run]), streak=count(games[run:]), record=count(games),
                worst=worst, kept=rate(kept), kept_rank=1+sum(k['saves']/(k['saves']+k['conceded']) > kept['saves']/(kept['saves']+kept['conceded']) for k in others),
                narrow=[g for g in games if g['scored']-g['against'] == 1],
                past_rate=rate(past), now_rate=rate(now), per_past=round(past['conceded']/past['games'], 1), per_mine=round(m['conceded']/len(games), 1))


def validate_material(m):
    def need(ok, what):
        if not ok:
            raise ValueError('キーパーの材料の数字が合いません: '+what)
    games, f = m['matches'], facts(m)
    need(m['saves'] == sum(g['saves'] for g in games) and m['conceded'] == sum(g['conceded'] for g in games), 'セーブと失点の合計')
    need(all(g['conceded'] == g['against']-g['own'] for g in games), '試合ごとの失点')
    need([g['start'] for g in games] == sorted(g['start'] for g in games) and games[-1]['day'] <= m['day'] < m['next']['day'], '試合の日付')
    need(all(k['games'] >= m['least'] for k in m['field']), '試合数')
    mine = next((k for k in m['field'] if k['name'] == m['name']), None)
    need(mine and (mine['saves'], mine['conceded'], mine['games']) == (m['saves'], m['conceded'], len(games)), '表の中の主役')
    need([rate(k) for k in m['field']] == sorted((rate(k) for k in m['field']), reverse=True), 'セーブ率の順')
    need(m['points'] >= 3*f['record']['win']+f['record']['draw'], '勝ち点')
    need(m['before']['past']['club'] == m['club'] != m['before']['now']['club'], '前のキーパーのクラブ')
    # 画面に名前を出すキーパー（いちばん上・いちばん下・次の試合のキーパー）は日本語名が要る。ほかは点だけなので ESPN の名前のままでよい。
    shown = [m['field'][0], m['field'][-1], *(k for k in m['field'] if k['club'] == m['next']['rival'])]
    need(all(not k['name'].isascii() and not any(c.isalpha() and c < 'ɐ' for c in k['name']) for k in shown), '画面に出すキーパーの日本語名')
    # この回の筋（負けなしが続く・平均より上・失点が固まった試合がある・1点差の勝ちがある）が成り立つ材料に限る。
    if not (f['unbeaten'] >= 5 and 1 < f['rank'] < f['among'] and f['rate'] > f['average'] and f['extra'] >= 1 and f['worst'] and f['narrow'] and f['clean']
            and f['kept'] > f['rate'] and abs(f['rate']-f['past_rate']) <= 3):
        raise ValueError('「何番目に止めているのか」の筋に合う材料ではありません')


# ---------------------------------------------------------------- 題と説明
def title(m):
    f = facts(m)
    return f"{m['name']}はプレミアで何番目に止めているのか セーブ率{f['rate']}%と{f['unbeaten']}試合負けなし"


def cover(m):
    return dict(sport='soccer', tag='欧州サッカー', period='', head=['何番目に', '止めている？'], sub=f"{m['name']}　セーブ率{facts(m)['rate']}%", mood='指さし')


def description_lines(m):
    f, before = facts(m), m['before']
    past = before['past']
    return [f"{m['name']}（{m['club']}）の今季の{len(m['matches'])}試合を、セーブと失点の記録で調べます。",
            [f"集計の範囲：今季の{m['league']}のリーグ戦{m['season_games']}試合（{date.fromisoformat(m['day']).month}月{date.fromisoformat(m['day']).day}日の試合まで）。カップ戦と欧州の大会は含みません。",
             f"セーブ率は、セーブ÷（セーブ＋失点）。オウンゴールは失点に入れていません。順位は{m['least']}試合以上に出た{f['among']}人の中の順位です。",
             f"{past['name']}の昨季の数字は、{past['club']}での{past['games']}試合のものです。",
             'セーブの本数は ESPN の集計です。リーグの公式サイトとは1本ほど違う選手がいます。']]


# ---------------------------------------------------------------- 台本
def dialogue(m, kit):
    """kit は soccer_player_long.Script（画面と台詞を積む入れ物）。"""
    f = facts(m)
    name, club, league, nxt = m['name'], m['club'], m['league'], m['next']
    before, past = m['before']['now'], m['before']['past']
    short = past['name'].split('・')[-1]
    memo = list(m.get('memo') or [])
    z, t, card, note, chapter = kit.z, kit.t, kit.card, kit.note, kit.chapter
    day, date_ = kit.day, lambda g: f"{date.fromisoformat(g['day']).month}/{date.fromisoformat(g['day']).day}"
    record = lambda r: ''.join(f'{r[k]}{word}' for k, word in (('win', '勝'), ('draw', '分け'), ('loss', '敗')) if r[k])
    games = m['matches']
    began = games[f['run']]

    # 1. 始まり
    ref = card('opening', 'opening', f'{name}のセーブ', [f"セーブ{m['saves']}本", f"無失点{f['clean']}試合", f"{f['unbeaten']}試合負けなし"], [name, club], layout='week_hook',
               tiles=[dict(label='今季のセーブ', value=m['saves'], unit='本'), dict(label='無失点の試合', value=f['clean'], unit='試合')],
               rows=[[f"{f['unbeaten']}試合負けなし", f"{day(began['day'])}の{began['rival']}戦から", club],
                     [f"{m['place']}位", f"{club}の順位（勝ち点{m['points']}）", ''],
                     [name, f'{club}　{len(games)}試合に出場', club]],
               club=club, aside=note('投稿者メモ', memo[0] if memo else ''))
    z(f'{name}が守るゴール、今季はどきどきしながら見ているのだ！', ref)
    t(f"今季は{len(games)}試合に出て、セーブは{m['saves']}本。無失点の試合は{f['clean']}つよ。", ref)
    t(f"しかも{day(began['day'])}の{began['rival']}戦から、{club}は{f['unbeaten']}試合続けて負けていないの。", ref)
    z('よく止めている気はするのだ。でも、ほかのキーパーと比べるとどうなのだ？', ref)
    t(f"それが今日の問いね。{name}は、{league}で何番目に止めているのか。数字で見ていくわ。", ref)
    ahead = [f'{len(games)}試合の積み上げ', 'セーブ率は何番目か', '昨季までの守護神との比べ']
    ref = card('ahead', 'opening', 'このあと分かること', ahead, [], layout='week_teaser', title='このあと分かること', rows=ahead, club=club,
               aside=note('集計の範囲', f"今季のリーグ戦{m['season_games']}試合。{day(m['day'])}の試合まで。本数はESPNの集計です。"))
    t(f"分かるのは3つ。{len(games)}試合をどう積み上げたか、セーブ率は何番目か、そして昨季までの守護神と比べてどうかよ。", ref)

    # 2. 全試合を順番に
    part = chapter('replay', f'{len(games)}試合を再生')
    rows = [dict(date=date_(g), rival=g['rival'], saves=g['saves'], conceded=g['conceded'], result=outcome(g), on=False) for g in games]
    chart = dict(layout='week_timeline', words=['止めた', '決められた'], run=f['run'], club=club)
    ref = card('replay', part, f'{name}の{len(games)}試合', [f"止めた{m['saves']}本", f"決められた{m['conceded']}本"], [name], title=f'{name}の{len(games)}試合', rows=rows, moving=True,
               **chart, aside=note('図の見方', '左から日付の順。四角1つがシュート1本です。オウンゴールは入れていません。'))
    t(f'まずは{len(games)}試合を、順番に積んでいくわ。明るい四角が止めた1本、灰色が決められた1本よ。', ref)
    z('明るい四角が、どんどん積み上がっていくのだ！', ref)
    if f['first']['loss'] and f['run'] <= 5:
        t(f"最初の{f['run']}試合は{record(f['first'])}。ここまでは苦しかったの。そこから先は{record(f['streak'])}よ。", ref)
    z('上に出ている線が、負けていない印なのだ。長いのだ！', ref)
    lost = [g for g in m['missed'] if outcome(g) == 'loss']
    if len(m['missed']) == 1 and lost:
        g = lost[0]
        t(f"{name}が出ていないリーグ戦は1つだけ。{day(g['day'])}の{g['rival']}戦で、{g['scored']}対{g['against']}の負けだったわ。", ref)
        t(f"つまり今の勝ち点{m['points']}は、全部{name}が出た試合で取ったものなの。", ref)

    # 3. 何番目か
    part = chapter('rank', '何番目？')
    step = max(3, round(f['among']*.3))
    options = [f['rank']-step, f['rank'], f['rank']+step] if f['rank'] > step else [f['rank'], f['rank']+step, f['rank']+2*step]
    ref = card('choice', part, f"{f['among']}人の中で何番目？", [f'{v}番目' for v in options], [name], layout='week_choice', title='セーブ率は何番目に高い？',
               sub=f"{m['least']}試合以上に出た{f['among']}人の中で", options=[str(v) for v in options], unit='番目', club=club,
               aside=note('言葉の説明', 'セーブ率は、枠に飛んできたシュートのうち、止めた割合です。'))
    t(f"では問題よ。枠に飛んできたシュートを止めた割合が、セーブ率ね。{f['among']}人の中で、{name}は何番目だと思う？", ref)
    z('無失点の試合も多いのだ。きっと、いちばん小さい数字なのだ！' if options[0] != f['rank'] else 'むずかしいのだ。真ん中を選ぶのだ！', ref)
    best, last = m['field'][0], m['field'][-1]
    players = [dict(x=round((k['saves']+k['conceded'])/k['games'], 2), y=rate(k), **(dict(name=name, on=True) if k['name'] == name else
                    dict(name=k['name'].split('・')[-1]) if k['name'] in (best['name'], last['name'], before['name']) else {})) for k in m['field']]
    plot = dict(layout='week_dots', title=f"キーパー{f['among']}人のセーブ率", x=dict(range=[2, 1+max(7, *(int((k['saves']+k['conceded'])/k['games']) for k in m['field'])), 1], label='横：1試合に枠へ飛んできたシュート（本）'),
                y=dict(range=[int(min(map(rate, m['field']))//5*5), int(-(-max(map(rate, m['field']))//5)*5), 5], unit='%', label='縦：セーブ率'), average=dict(value=f['average'], label=f"リーグ全体 {f['average']}%"), players=players, club=club,
                aside=note('図の見方', '丸1つがキーパー1人。上にいるほど、止めた割合が高いです。'))
    said = [f"リーグ全体のセーブ率{f['average']}%", f"{best['name']} {rate(best)}%"]
    ref = card('dots_ask', part, plot['title'], said, [name, best['name']], reveal=False, **plot)
    t(f"{f['among']}人を全員並べたわ。縦がセーブ率。横は、1試合に枠へ飛んできたシュートの数よ。", ref)
    z(f'{name}は、この中のどこなのだ？', ref)
    ref = card('dots', part, plot['title'], said+[f"{name} {f['rate']}%"], [name, best['name']], reveal=True, before='dots_ask', **plot)
    t(f"ここよ。セーブ率{f['rate']}%で、{f['among']}人の中の{f['rank']}番目。リーグ全体の{f['average']}%より上ね。", ref)
    z('平均より上なのだ！でも、もっと上にも丸があるのだ。', ref)
    t(f"いちばん高いのは{best['club']}の{best['name'].split('・')[-1]}で、{rate(best)}%。上の4人は80%を超えているの。" if sum(rate(k) > 80 for k in m['field']) == 4 else
      f"いちばん高いのは{best['club']}の{best['name'].split('・')[-1]}で、{rate(best)}%よ。", ref)
    t(f"{name}に飛んできたのは{f['faced']}本。平均のキーパーより、約{f['extra']}点ぶん多く防いだ計算になるわ。", ref)

    # 4. 失点が固まった試合
    part = chapter('wave', '失点の多い日')
    worst = f['worst']
    ref = card('wave', part, '失点が多かった試合', [f"{g['rival']}戦 {g['conceded']}失点" for g in worst], [g['rival'] for g in worst], title='失点が多かった試合',
               rows=[dict(r, on=g in worst) for r, g in zip(rows, games)], moving=False, **dict(chart, run=None),
               aside=note('投稿者メモ', memo[1] if len(memo) > 1 else ''))
    z('さっきの図で、灰色が高く積まれた日が気になるのだ。', ref)
    lost_goals = sum(g['conceded'] for g in worst)
    t('、'.join(f"{day(g['day'])}の{g['rival']}戦が{g['conceded']}失点" for g in worst)+f"。{m['conceded']}失点のうち{lost_goals}点が、この{len(worst)}試合に集まっているの。", ref)
    z('それでも負けていないのは、味方が点を取り返してくれたのだ！' if all(outcome(g) != 'loss' for g in worst) else 'その日はつらかったのだ…', ref)
    ref = card('without', part, 'その試合を除くと', [f"今の{name} {f['rate']}%", f"{len(worst)}試合を除くと{f['kept']}%", f"リーグ全体{f['average']}%"], [name], layout='week_rates',
               title=f'{len(worst)}試合を除いたセーブ率', groups=[dict(head='セーブ率', rows=[
                   dict(name=f'{len(worst)}試合を除くと', value=f['kept'], text=f"{f['kept']}%", on=False), dict(name='今のセーブ率', value=f['rate'], text=f"{f['rate']}%", on=True),
                   dict(name='リーグ全体', value=f['average'], text=f"{f['average']}%", on=False)])], club=club,
               aside=note('計算の注意', '悪い日だけを外した数字です。ほかのキーパーとの正式な比べには使えません。'))
    t(f"その{len(worst)}試合を除いて計算すると、セーブ率は{f['kept']}%。{f['among']}人の中なら{f['kept_rank']}番目の高さよ。", ref)
    z('じゃあ、本当はもっと上のキーパーなのだ？', ref)
    t(f"そこは慎重にね。悪い日だけを外せば、だれの数字でも上がるの。今の順位は、{f['rank']}番目のままよ。", ref)

    # 5. 前のキーパーとの比べ
    part = chapter('before', '昨季までの守護神')
    ref = card('before', part, '昨季の守護神と比べる', [f"昨季の{short} {f['past_rate']}%", f"今季の{name} {f['rate']}%"], [name, short, club], layout='week_rates', title=f'{club}のゴールを守った2人',
               groups=[dict(head='セーブ率', rows=[dict(name=f'昨季の{short}', value=f['past_rate'], text=f"{f['past_rate']}%", on=False), dict(name=f'今季の{name}', value=f['rate'], text=f"{f['rate']}%", on=True)]),
                       dict(head='1試合あたりの失点（短いほど良い）', rows=[dict(name=f'昨季の{short}', value=f['per_past'], text=f"{f['per_past']}点", on=False), dict(name=f'今季の{name}', value=f['per_mine'], text=f"{f['per_mine']}点", on=True)])],
               club=club, aside=note('試合の数', f"昨季の{short}は{past['games']}試合。今季の{name}は{len(games)}試合です。"))
    z(f'{club}のキーパーといえば、{short}なのだ。比べられるのは大変そうなのだ。', ref)
    t(f"アルゼンチン代表の{past['name']}ね。昨季は{club}で{past['games']}試合に出て、今季は{before['club']}にいるわ。", ref)
    t(f"昨季の{short}のセーブ率は{f['past_rate']}%。今季の{name}は{f['rate']}%。1試合あたりの失点は、"
      + (f"どちらも{f['per_mine']}点よ。" if f['per_past'] == f['per_mine'] else f"{f['per_past']}点と{f['per_mine']}点よ。"), ref)
    z('ほとんど同じなのだ！守護神が替わっても、ゴールは固いままなのだ。', ref)
    face = m.get('duel')
    if face:
        ref = card('duel', part, '2人の直接対決', [f"{day(face['day'])} {club} {face['scored']}-{face['against']} {before['club']}", f"{name} {face['saves']}セーブ", f"{short} {face['conceded']}失点"], [name, short, club, before['club']],
                   layout='week_hook', tiles=[dict(label=f'{name}のセーブ', value=face['saves'], unit='本'), dict(label=f'{name}の失点', value=face['against'], unit='点')],
                   rows=[[f"{club} {face['scored']}-{face['against']}", f"{day(face['day'])}　{before['club']}戦", club], [name, f"{club}　無失点", club], [short, f"{before['club']}　{face['conceded']}失点", before['club']]],
                   club=club, aside=note('補足', f"{short}は{day(m['moved'])}に、{before['club']}への移籍が発表されました。") if m.get('moved') else None)
        t(f"そして{day(face['day'])}の{before['club']}戦で、2人は向かい合ったの。結果は{face['scored']}対{face['against']}。{name}は{face['saves']}本を止めて、無失点よ。", ref)
        z('前の守護神の目の前で、ゴールを守りきったのだ！', ref)

    # 6. 答え
    part = chapter('answer', '1点差の勝ち')
    narrow = f['narrow']
    ref = card('narrow', part, '1点差で勝った試合', [f"{g['rival']}戦 {g['scored']}-{g['against']}" for g in narrow], [g['rival'] for g in narrow], title='1点差で勝った試合',
               rows=[dict(r, on=g in narrow) for r, g in zip(rows, games)], moving=False, **dict(chart, run=None),
               aside=note('スコア', '、'.join(f"{g['rival']} {g['scored']}-{g['against']}" for g in narrow)))
    t(f"最後に、勝った試合を見てみるわ。{f['record']['win']}勝のうち、{len(narrow)}つが1点差なの。", ref)
    z('もう少しで追いつかれていた試合が、そんなにあるのだ！', ref)
    t(f"その{len(narrow)}試合で止めたのは、合わせて{sum(g['saves'] for g in narrow)}本。どれか1本でも決まっていたら、結果は変わっていたかもしれないわ。", ref)
    final = [f"セーブ率は{f['among']}人の中で{f['rank']}番目", f'昨季の{short}とほぼ同じ', f'1点差の勝ちが{len(narrow)}つ']
    ref = card('answer', part, 'この回の答え', final, [short], layout='week_teaser', title='この回の答え', rows=final, club=club,
               aside=note('試合の数', f'まだ{len(games)}試合です。率はこのあとも動きます。'))
    t(f"答えをまとめるわ。セーブ率は{f['among']}人の中で{f['rank']}番目。いちばんではないけれど、平均より上で、昨季の{short}とほぼ同じよ。", ref)
    z('失点が多い日もあったのだ。それでも、勝ちを守るセーブをしてきたのだ。', ref)

    # 7. 次の試合
    part = chapter('next', '次の試合')
    home, away = (club, nxt['rival']) if nxt['home'] else (nxt['rival'], club)
    sides = dict(home=dict(name=home), away=dict(name=away))
    when = day(nxt['day'])+kit.clock(nxt['time'])
    shown = date_(nxt)+(f" {nxt['time']}" if nxt['time'] else '')
    rival = next((k for k in m['field'] if k['club'] == nxt['rival']), None)
    place = rival and 1+sum(k['saves']*(rival['saves']+rival['conceded']) > rival['saves']*(k['saves']+k['conceded']) for k in m['field'])      # 同じ率は同じ順位
    ref = card('next', part, '次の試合（日本時間）', [f'{when}（日本時間）{home} 対 {away}', f"{nxt['rival']}は{nxt['place']}位"], [home, away], layout='week_hook',
               tiles=[dict(label=f"{nxt['rival']}の順位", value=nxt['place'], unit='位'), dict(label=f"{nxt['rival']}の得点", value=nxt['goals'], unit='点')],
               rows=[[shown, f'日本時間　{home} 対 {away}', nxt['rival']]]
               + ([[rival['name'].split('・')[-1], f"{nxt['rival']}のキーパー　セーブ率{place}番目", nxt['rival']]] if rival else [])
               + [[p['name'], f"{nxt['rival']}　{p['shots']}本打って{p['goals']}得点", nxt['rival']] for p in nxt.get('japanese', [])[:1]],
               aside=note('得点の数', f"{nxt['rival']}の得点は、今季のリーグ戦{nxt['games']}試合の合計です。"), **sides)
    z('次の試合でも、負けなしを続けてほしいのだ！', ref)
    t(f"次は{when}、日本時間ね。{club}は{nxt['rival']}と戦うわ。{nxt['rival']}は今{nxt['place']}位、{nxt['games']}試合で{nxt['goals']}得点よ。", ref)
    if rival:
        t(f"{nxt['rival']}のゴールを守るのは{rival['name'].split('・')[-1]}。セーブ率{rate(rival)}%で、{place}番目のキーパーなの。", ref)
    for p in nxt.get('japanese', [])[:1]:
        t(f"そして{nxt['rival']}には{p['name']}がいるわ。今季は{p['games']}試合で{p['shots']}本打って、"+('まだ得点が無いの。' if not p['goals'] else f"{p['goals']}得点よ。"), ref)
        z('日本人どうしの対決も楽しみなのだ！', ref)
    question = f"{name}は{nxt['rival']}戦を無失点で終える？"
    ref = card('closing', part, 'コメントで教えてほしい', [question, f'{when}（日本時間）'], [name], layout='week_ask', title='コメントで教えてほしい', question=question,
               sub=f'{shown}（日本時間）　{home} 対 {away}', **sides)
    z(f"{name}は{nxt['rival']}戦を無失点で終えると思うか、コメントで教えてほしいのだ！", ref)
    kit.outro(ref)
    return f'{name}のセーブを調べる'
