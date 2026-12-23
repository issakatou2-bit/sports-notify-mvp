"""日本人選手のゴール速報を、ずんだもんとめたんの掛け合いで作る（12/22 本人「登録者を増やすために刷新」）。

以前の回は「後藤啓介 1得点」と読み上げるだけで、途中出場から7分後の決勝点だったことや、
代わった相手が先制点の鈴木唯人だったことを伝えていなかった。その試合だけの意味を最初の2秒で見せ、
今季の歩みと比べる。使うのは ESPN の試合経過と、試合ごとの記録を足して季節の合計と一致した数字だけ。
"""
import re
import zlib

import short_common
import soccer_club_topics as club
import soccer_national as national
import soccer_national_topics as shared
import soccer_results as results

PROGRAM = 'soccer_goal_story'
TOPIC = 'goal-story'
OUTRO_CTA = '日本人選手のゴール速報を登録で受け取る'
CORE = 'https://sports.core.api.espn.com/v2/sports/soccer/leagues'
WEB = 'https://site.web.api.espn.com/apis/common/v3/sports/soccer'
LATIN = re.compile('[A-Za-z]')
QUICK = 15  # 途中出場からこの分数以内なら、冒頭の数字にする。


def panel(question, answer, heading, big, *rows):
    """要の数字1つを大きく見せる画面。big は（ラベル、値、単位）。"""
    return question, answer, heading, list(rows), dict(big=dict(zip(('label', 'value', 'unit'), big)))


def shot(event):
    """ESPN の得点の文から、決め方（分かる物だけ）。"""
    text = event.get('text') or ''
    if 'penalty' in (event.get('type') or {}).get('type', '') or 'converts the penalty' in text:
        return 'PK'
    return next((ja for en, ja in ((' header ', 'ヘディング'), ('left footed shot', '左足'),
                                   ('right footed shot', '右足')) if en in text), None)


def season_record(summary, player, fetch=results.fetch_json):
    """今季のリーグ戦の歩み。試合ごとの記録の合計が季節の合計と違う時（更新の途中など）は使わない。"""
    header = summary['header']
    league, event = header['league']['slug'], str(header['id'])
    if league not in results.LEAGUES.values():
        return None
    ident = str(player['athlete_id'])
    base = f"{CORE}/{league}/seasons/{header['season']['year']}"
    log = fetch(f'{base}/athletes/{ident}/eventlog?limit=100')['events']
    if log.get('pageCount') != 1:
        return None
    dates = fetch(f'{WEB}/{league}/athletes/{ident}/gamelog')['events']
    keys = ('appearances', 'starts', 'minutes', 'totalGoals', 'goalAssists')

    def numbers(doc):
        found = {s['name']: s['value'] for c in doc['splits']['categories'] for s in c['stats'] if s['name'] in keys}
        return {k: results.integer(found[k]) for k in keys}

    games = []
    for item in log['items']:
        if not item.get('played'):
            continue
        ref = item['statistics']['$ref'].replace('http://', 'https://')
        if not ref.startswith(CORE + '/'):
            return None
        row = numbers(fetch(ref))
        if not row['appearances']:
            continue
        match = re.search(r'/events/(\d+)', item['event']['$ref'])[1]
        when = dates[match]
        games.append(dict(row, id=match, date_jst=results.utc(when['gameDate']).astimezone(results.JST).date().isoformat(),
                          opponent=when['opponent']['displayName']))
    games.sort(key=lambda g: (g['date_jst'], g['id']))
    total = numbers(fetch(f'{base}/types/1/athletes/{ident}/statistics/0'))
    if any(sum(g[k] for g in games) != total[k] for k in keys) or event not in [g['id'] for g in games]:
        return None
    # 後の試合が済んでから作り直しても、その試合の時点の歩みにする。
    games = games[:[g['id'] for g in games].index(event) + 1]
    if games[-1]['totalGoals'] != player['goals'] or games[-1]['goalAssists'] != player['assists']:
        return None
    return dict(games=games, total={k: sum(g[k] for g in games) for k in keys})


def shirt_number(summary, player):
    """その試合の名簿の背番号。キーパーはクラブの色の服を着ないので使わない。"""
    for squad in summary.get('rosters', []):
        for row in squad.get('roster') or []:
            if str(row['athlete']['id']) == str(player['athlete_id']):
                return '' if (row.get('position') or {}).get('abbreviation') == 'G' else str(row.get('jersey') or '')
    return ''


def material(data, summary, fetch=results.fetch_json):
    """ゴールの試合1つ分の材料。照合できない項目は入れない。"""
    summary = summary.get('summary', summary)
    game = data['games'][0]
    found = club.collect(data, {game['id']: summary})['matches']
    if not found or not found[0]['goals']:
        return None
    made = found[0]
    made.pop('previous', None)
    events = [e for e in summary.get('keyEvents', []) if e.get('scoringPlay') and not e.get('shootout')]
    for goal in made['goals']:
        same = [e for e in events if goal['scorer'] and e.get('participants')
                and str(e['participants'][0]['athlete']['id']) == goal['scorer']
                and shared.Material.minute(e) == goal['minute']]
        goal['shot'] = shot(same[0]) if len(same) == 1 else None
    ids = {p['athlete_id'] for p in made['players']}
    made['swaps'] = {}
    for event in summary.get('keyEvents', []):
        people = [str(p['athlete']['id']) for p in event.get('participants', []) if p.get('athlete')]
        if (event.get('type') or {}).get('type') == 'substitution' and len(people) == 2 and people[0] in ids:
            made['swaps'][people[0]] = people[1]
    sides = {made[s]['id']: s for s in ('home', 'away')}
    made['reds'] = [dict(side=sides[str(e['team']['id'])], minute=shared.Material.minute(e))
                    for e in summary.get('keyEvents', []) if (e.get('type') or {}).get('type') == 'red-card'
                    and str((e.get('team') or {}).get('id')) in sides]
    made['season'] = {}
    lead = main_player(made)
    number = shirt_number(summary, lead)
    if number:
        made['number'] = number      # 背景の後ろ姿に重ねる
    try:
        record = season_record(summary, lead, fetch)
        if record:
            made['season'][lead['athlete_id']] = record
    except Exception as error:  # 比べの数字が無いだけなら、試合の話だけで作る。
        print('::notice::今季の歩みを省きます:', type(error).__name__, error)
    return made


def meaning(game, index, side):
    """得点の前後のスコアから、そのゴールの意味。"""
    goals = game['goals']
    _, _, a, b = club.pair(game, side)
    x, y = club.score_until(goals, index, side)
    ahead = all(m > n for m, n in (club.score_until(goals, i, side) for i in range(index + 1, len(goals) + 1)))
    if x == y and ahead and a - b == 1:
        return '決勝点'
    if x == y:
        return '先制点' if x == 0 else '勝ち越し点'
    if x + 1 == y:
        return '同点弾'
    return '追加点' if x > y else 'ゴール'


WEIGHT = ('ゴール', '追加点', '先制点', '勝ち越し点', '同点弾', '決勝点')


def involvements(game, player):
    """本人の得点（無ければアシスト）を、意味の大きい順に。"""
    role = 'scorer' if player.get('goals') else 'assist'
    rows = [dict(index=i, minute=g['minute'], shot=g.get('shot') if role == 'scorer' else None,
                 label=meaning(game, i, player['side'])) for i, g in enumerate(game['goals'])
            if g[role] == player['athlete_id']]
    return role, sorted(rows, key=lambda r: (-WEIGHT.index(r['label']), r['index']))


def main_player(game):
    def order(player):
        role, rows = involvements(game, player)
        return (-(player.get('goals') or 0), -(player.get('assists') or 0),
                -WEIGHT.index(rows[0]['label']) if rows else 1, player['name'])
    return min((p for p in game['players'] if p.get('goals') or p.get('assists')), key=order)


def pick(game, player, slot, *options):
    return options[zlib.crc32(f"{game['id']}:{player['athlete_id']}:{slot}".encode()) % len(options)]


def streak(record, key):
    count = 0
    for row in reversed(record['games']):
        if not row[key]:
            break
        count += 1
    return count


def season_panel(game, player, role):
    """今季の歩みとの比べ。途中出場が多い選手は、少ない時間で決めていることを言う。"""
    record = (game.get('season') or {}).get(player['athlete_id'])
    if not record:
        return None
    key, unit = ('totalGoals', '点目') if role == 'scorer' else ('goalAssists', 'アシスト目')
    total, games = record['total'], record['games']
    apps, starts, minutes, count = total['appearances'], total['starts'], total['minutes'], total[key]
    if apps < 3:
        return None
    nth = f'{count}{unit}' if count > 1 else '初ゴール' if role == 'scorer' else '初アシスト'
    rows = [('出場', f'{apps}試合'), ('先発', f'{starts}試合')]
    if starts * 3 <= apps:
        ask = pick(game, player, 'season', '短い時間でしっかり結果を出しているのだ？', '出番は多いほうなのだ？')
        said = (f'今季のリーグ戦は{apps}試合に出て、' + (f'先発は{starts}試合だけ。' if starts else '先発はまだ無いの。')
                + f'合わせて{minutes}分で、これが{nth}よ。')
        rows += [('出場時間', f'{minutes}分')]
    else:
        ask = pick(game, player, 'season', '今季は調子がいいのだ？', '今季はどれくらい決めているのだ？' if role == 'scorer' else '今季は調子がいいのだ？')
        said = f'今季のリーグ戦は{apps}試合に出て、これが{nth}よ。'
    big = ('今季のリーグ戦で', str(count), unit)
    run = streak(record, key)
    before = [g for g in games[:-1] if g[key]]
    if run >= 2:
        said += f'これで{run}試合続けて' + ('決めたわ。' if role == 'scorer' else 'アシストしたわ。')
        rows.append(('連続', f'{run}試合'))
    elif before and starts * 3 > apps:
        import club_display_names as names
        other = names.display(before[-1]['opponent'])
        days = (results.datetime.fromisoformat(games[-1]['date_jst']) - results.datetime.fromisoformat(before[-1]['date_jst'])).days
        if days >= 28 and not LATIN.search(other):
            said += f'{other}戦以来、{days}日ぶりね。'
            rows.append((f'{other}戦から', f'{days}日ぶり'))
    return panel(ask, said, f"{player['name']}の今季", big, *rows[-3:])


def teammate_panel(game, player, done):
    """同じ試合で得点した別の日本人選手。交代で代わった相手なら、そのつながりを言う。"""
    others = [p for p in game['players'] if p is not player and p['side'] == player['side'] and p.get('goals')]
    if not others:
        return None
    mate = max(others, key=lambda p: p['goals'])
    _, rows = involvements(game, mate)
    first = min(rows, key=lambda r: r['index'])
    when, label = national.minute_words(first['minute']), first['label']
    entry = game['notes'].get(player['athlete_id'], {}).get('entry')
    if entry and game['swaps'].get(player['athlete_id']) == mate['athlete_id']:
        return panel('誰と代わって入ったのだ？',
                          f"それが{mate['name']}なの。{when}に{label}を決めた{mate['name']}と代わって、{player['name']}も決めたのよ。",
                          '交代した2人が得点', (f"{mate['name']}の{label}", first['minute'], '分'),
                          ('交代', f'{entry}分'), (player['name'], done))
    return panel('日本人選手のゴールは、ほかにもあったのだ？',
                      f"ええ、{mate['name']}も{when}に{label}を決めたわ。", '日本人選手の得点',
                      (f"{mate['name']}の{label}", first['minute'], '分'), (player['name'], done))


def shots_panel(game, player):
    """本人のシュート数と、両チームのシュート。今季の歩みも別の得点者も無い回の補足。"""
    side, note = player['side'], game['notes'].get(player['athlete_id'], {})
    own, other, _, _ = club.pair(game, side)
    team = [results.integer(game['stats'][s].get('totalShots')) for s in (side, club.other_side(side))]
    target = [results.integer(game['stats'][s].get('shotsOnTarget')) for s in (side, club.other_side(side))]
    if not all(team) or None in target or any(t > n for t, n in zip(target, team)):
        return None
    said = f'シュートは{own}が{team[0]}本、{other}が{team[1]}本。枠内は{target[0]}本と{target[1]}本だったわ。'
    mine = note.get('shots')
    if mine == 1 and player.get('goals') == 1:
        said += f"{player['name']}は、打った1本を決めたの。"
    elif mine and mine <= team[0]:
        said += f"{player['name']}は{mine}本打っていたの。"
    question, answer, head, rows = club.panel('試合の中身はどうだったのだ？', said, 'シュートの数',
                                              ('シュート', f'{team[0]}本'), ('枠内', f'{target[0]}本'))
    return question, answer, head, rows, dict(compare=dict(teams=[own, other], rows=[
        ['シュート', f'{team[0]}本', f'{team[1]}本'], ['枠内', f'{target[0]}本', f'{target[1]}本']]))


def build(game):
    player = main_player(game)
    side, name = player['side'], player['name']
    own, other, a, b = club.pair(game, side)
    role, rows = involvements(game, player)
    if not rows or len(rows) != player['goals' if role == 'scorer' else 'assists']:
        raise shared.Unavailable('本人の得点・アシストの経過を確認できません')
    top = rows[0]
    label = top['label'] if role == 'scorer' else ('ゴール' if top['label'] == 'ゴール' else top['label']) + 'をアシスト'
    minute, when = top['minute'], national.minute_words(top['minute'])
    entry = game['notes'].get(player['athlete_id'], {}).get('entry') if player['status'] == 'substitute' else None
    gap = club.minute_number(top) - club.minute_number(dict(minute=entry)) if entry else None
    quick = gap is not None and 0 < gap <= QUICK
    record = (game.get('season') or {}).get(player['athlete_id'])
    passes = [dict(minute=g['minute'], label=meaning(game, i, side)) for i, g in enumerate(game['goals'])
              if role == 'scorer' and g['assist'] == player['athlete_id']]
    if role == 'scorer' and len(passes) != (player.get('assists') or 0):
        raise shared.Unavailable('本人のアシストの経過を確認できません')
    key = 'totalGoals' if role == 'scorer' else 'goalAssists'
    run = streak(record, key) if record else 0
    count = record['total'][key] if record and record['total']['appearances'] >= 3 else 0
    how = {'PK': 'PKで'}.get(top['shot'], f"{top['shot']}で" if top['shot'] else '')
    done = f'{how}決めたわ。' if role == 'scorer' else 'アシストしたわ。'

    # 冒頭：この試合だけの意味を1つの数字で。
    if len(rows) >= 2:
        noun = '得点' if role == 'scorer' else 'アシスト'
        times = [r['minute'] for r in sorted(rows, key=lambda r: r['index'])]
        hook = dict(subject=name, big=str(len(rows)), unit=noun, note='・'.join(t + '分' for t in times))
        phrase = f'{len(rows)}{noun}'
        said = f"{'と'.join(national.minute_words(t) for t in times)}に決めて、{len(rows)}{noun}よ。"
        if role != 'scorer':
            said = said.replace('決めて', 'アシストして')
        facts = [(t + '分', next(r['label'] for r in rows if r['minute'] == t)) for t in times]
        cheers = (f'{name}が大活躍なのだ！', f'{name}が止まらないのだ！')
    elif role == 'scorer' and passes:
        first = passes[0]
        hook = dict(subject=name, big=str(1 + len(passes)), unit='得点に関与', note=f'1得点 {len(passes)}アシスト')
        phrase = f'1得点{len(passes)}アシスト'
        said = f"{when}に{how}決めて、{national.minute_words(first['minute'])}の{first['label']}もアシストしたわ。"
        facts = [('得点', minute + '分'), ('アシスト', '・'.join(r['minute'] + '分' for r in passes))]
        cheers = (f'{name}が大活躍なのだ！', f'{name}が決めて、お膳立てもしたのだ！')
    elif quick:
        hook = dict(subject=f'{name} 途中出場から', big=str(gap), unit='分で' + top['label'] + ('' if role == 'scorer' else 'を演出'),
                    note=f'{entry}分に出場　{minute}分に' + ('得点' if role == 'scorer' else 'アシスト'))
        phrase = f'途中出場から{gap}分で{label}'
        said = f'{national.minute_words(entry)}に出場して、{gap}分後の{when}に{done}'
        facts = [('出場', entry + '分'), ('得点' if role == 'scorer' else 'アシスト', minute + '分')]
        cheers = (f'{name}、出てきてすぐ大仕事なのだ！', f'{name}が途中から出て決めたのだ！' if role == 'scorer' else f'{name}が途中から出てお膳立てなのだ！')
    else:
        if run >= 2:
            noun = 'ゴール' if role == 'scorer' else 'アシスト'
            hook = dict(subject=name, big=str(run), unit='試合連続' + noun, note=f'{minute}分に{label}')
            phrase = f'{run}試合連続{noun}'
        elif count >= 3 and role == 'scorer' and top['label'] in ('ゴール', '追加点', '先制点'):
            # 勝敗を直接分けた得点でなければ、今季の数のほうが伝わる。
            hook = dict(subject=f'{name} 今季リーグ戦', big=str(count), unit='点目のゴール', note=f'{minute}分に{label}')
            phrase = f'今季{count}点目のゴール'
        else:
            hook = dict(subject=name, big=minute, unit='分に' + top['label'] + ('' if role == 'scorer' else 'を演出'), note=f'{other}戦')
            phrase = f'{minute}分に' + ('今季初ゴール' if count == 1 and role == 'scorer' else label)
        said = f'{when}に{done}'
        facts = [('得点' if role == 'scorer' else 'アシスト', minute + '分')]
        cheers = ((f'{name}がゴールを決めたのだ！', f'{name}、やったのだ！') if role == 'scorer'
                  else (f'{name}がゴールを演出したのだ！', f'{name}のアシストなのだ！'))
    if top['shot'] and len(rows) == 1:
        facts.append(('決め方', top['shot']))
    done_row = f"{minute}分に{label}" if len(rows) == 1 else phrase
    # 得点の時刻は大きな数字で見せるので、下の行には残りの事実だけを置く。
    spare = [f for f in facts if f[1] != minute + '分'] or [('相手', other)]
    panels = [panel(pick(game, player, 'cheer', *cheers), f'ええ、{own}と{other}の試合ね。{said}',
                    name, (label, minute, '分'), *spare)]

    # 意味：前後のスコアと、相手の状況。
    x, y = club.score_until(game['goals'], top['index'], side)
    result = '勝ったわ。' if a > b else '敗れたわ。' if a < b else '引き分けたわ。'
    after = (x + 1, y)
    said = f'その前は{x}対{y}。' + ('このゴールで' if role == 'scorer' else 'このアシストで') + f'{after[0]}対{after[1]}にして、'
    said += ('そのまま' + result if after == (a, b) else f'最後は{a}対{b}で{result}')
    rows2 = [('ゴールの前', f'{x}-{y}')] + ([] if after == (a, b) else [('最終結果', f'{a}-{b}')])
    red = next((r for r in game['reds'] if r['side'] != side and
                0 <= club.minute_number(dict(minute=minute)) - club.minute_number(r) <= 20), None)
    if red:
        said += f"相手は{national.minute_words(red['minute'])}に退場者を出していたの。"
        rows2.append(('相手の退場', red['minute'] + '分'))
    ask = {'決勝点': ('それが勝負を決めるゴールだったのだ？', 'しびれる場面だったのだ！'),
           '同点弾': ('追いつくゴールだったのだ？', '負けていたところからなのだ！')}.get(
               top['label'], ('試合の流れはどうだったのだ？', 'そのゴールで試合はどう動いたのだ？'))
    panels.append(panel(pick(game, player, 'flow', *ask), said, 'スコアの動き',
                        (f'{own}から見て', f'{after[0]}-{after[1]}', ''), *rows2))

    extra = [p for p in (teammate_panel(game, player, done_row), season_panel(game, player, role)) if p] or [
        p for p in (shots_panel(game, player),) if p]
    cheer = ('次も楽しみなのだ！', '短い時間で決めきるのは、かっこいいのだ！') if quick and role == 'scorer' else (
        ('大事なところで決めてくれたのだ！', '頼もしいのだ！') if a >= b else ('悔しいけど、本人の結果は出たのだ！', '次は勝ってほしいのだ！'))
    last = panel(pick(game, player, 'end', *cheer),
                      'そうね。日本人選手のゴールは、決まったらすぐここで伝えるわ。' if role == 'scorer'
                      else 'そうね。日本人選手のゴールもアシストも、決まったらすぐここで伝えるわ。',
                      f'{own}の試合結果', (f'{own} 対 {other}', f'{a}-{b}', ''), (name, done_row))
    return player, phrase, hook, panels, extra, last, top


def narration(game):
    player, phrase, hook, panels, extra, last, top = build(game)
    side = player['side']
    own, other, a, b = club.pair(game, side)
    hook.update(score=f"{game[side]['abbr']} {a}-{b} {game[club.other_side(side)]['abbr']}",
                result='勝利' if a > b else '敗戦' if a < b else '引き分け')
    home, away = game['home']['name_jp'], game['away']['name_jp']
    clubs = {game[s]['name_jp']: dict(team_en=game[s]['name_en'], name_jp=game[s]['name_jp'], abbr=game[s]['abbr'],
                                    primary=None, secondary=None, league=game['league_jp'])
             for s in (side, club.other_side(side))}      # 主役のクラブが先頭。背景の服の色は先頭から決まる
    # 尺が足りる範囲で補足を残す。別の日本人選手とのつながり（前）を優先して残す。
    for keep in (extra, extra[:1], []):
        segments = shared.dialogue_segments(TOPIC, [*panels, *keep, last], dict(hook), reactions=())
        for segment in segments:
            segment['meta']['sub'] = f'{home} 対 {away}'
        doc = short_common.prepare(dict(
            program=PROGRAM, date_jst=game['date_jst'], topic=TOPIC, player_id=player['athlete_id'], event_id=game['id'],
            title=f"{player['name']} {phrase}｜{home} {game['score']['home']}-{game['score']['away']} {away} #Shorts",
            source_url=club.source(game['id']), segments=segments, topic_summary=game, clubs=clubs,
            screen_title=game['league_jp'], outro_cta=OUTRO_CTA, duration_budget=dict(limit=shared.LIMIT, grace=0),
            sanity_materials=[dict(source='ESPN 試合経過・選手の試合別記録', sport='soccer', facts=game,
                                   note='出場からの分は得点時刻と交代時刻の差。ぶりの日数は試合日（日本時間）の差。')]))
        if shared.estimate(doc) <= shared.LIMIT:
            return shared.tone_gate(doc)
    raise shared.Unavailable('原稿が制限時間を超えます')


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'])) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['ゴール速報の原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact='試合の数字と経過', value=s['meta']['rows'], source=doc['source_url'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def description(doc):
    said = '\n'.join(s['text'] for s in doc['segments'] if s['speaker'] == shared.METAN and s['kind'] != 'outro')
    return f"{said}\n\n出典: ESPN\n{doc['source_url']}\n音声: VOICEVOX:ずんだもん・四国めたん"
