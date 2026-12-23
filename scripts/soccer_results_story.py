"""朝の結果を「昨夜の日本人選手まとめ」の掛け合いで作る（12/22 本人「コレスポ全体としてこのデザインに」）。

これまでの朝の結果は、得点した1人の試合だけを読む形で、夜中に出るゴール速報（soccer_goal_short）と
同じ話を2回していた。こちらは夜全体をまとめる：誰が決めたか → その試合の流れ → 得点以外で光った選手 →
全員の結果。使うのは結果の材料（data/soccer_results.json）だけで、得点経過がスコアと合う試合だけを図にする。
"""
import re
import zlib
from datetime import date

import cast_looks
import club_display_names as clubs
import short_common
import soccer_national as national
import soccer_national_topics as shared
import soccer_results as results

PROGRAM = 'soccer_results_story'
TOPIC = 'results-story'
OUTRO_CTA = '日本人選手の毎朝の結果を登録で受け取る'
SIDES = ('home', 'away')
SHOTS, SAVES = 3, 4             # 光った選手として取り上げる、シュート・セーブの最少の数
WEIGHT = ('ゴール', '追加点', '先制点', '勝ち越し点', '同点弾', '決勝点')
JAPANESE = re.compile('[ぁ-んァ-ヶ一-龯]')


def other(side):
    return 'away' if side == 'home' else 'home'


# ---------------------------------------------------------------- 材料
def order(minute):
    base, _, extra = str(minute).partition('+')
    return int(base), int(extra or 0)


def meaning(goals, index, final):
    """その得点の前後のスコアから、得点の意味。"""
    side = goals[index]['side']

    def score(count):
        return [sum(g['side'] == s for g in goals[:count]) for s in (side, other(side))]
    x, y = score(index)
    ahead = all(a > b for a, b in map(score, range(index+1, len(goals)+1)))
    if x == y and ahead and final[side]-final[other(side)] == 1:
        return '決勝点'
    if x == y:
        return '先制点' if x == 0 else '勝ち越し点'
    if x+1 == y:
        return '同点弾'
    return '追加点' if x > y else 'ゴール'


def flow(game):
    """得点経過。スコアと合わない試合は None。"""
    goals = sorted((dict(minute=g['minute'], side=g['side'], own=g['own_goal'],
                         scorer=g['scorer'] if g['japanese_goal'] else None, assists=list(g['japanese_assists']))
                    for g in game['goals']), key=lambda g: order(g['minute']))
    if not game.get('goals_complete') or any(sum(g['side'] == s for g in goals) != game['score'][s] for s in SIDES):
        return None
    for i, goal in enumerate(goals):
        goal['label'] = meaning(goals, i, game['score'])
    return goals


def material(data):
    """夜全体の材料。得点・アシストした選手がいない夜、試合の流れを確かめられない夜は None。"""
    if not data.get('can_make'):
        return None
    games, people = {}, []
    for game in data['games']:
        games[str(game['id'])] = dict(
            league=game['league_jp'], score={s: game['score'][s] for s in SIDES}, goals=flow(game),
            teams={s: clubs.display(game[s]['name_en']) for s in SIDES},
            shots={s: ((game.get('match_stats') or {}).get(s) or {}).get('shots') for s in SIDES})
    keys = ('name', 'side', 'status', 'position', 'goals', 'assists', 'minutes', 'shots', 'on_target', 'saves', 'conceded')
    for player in data['players']:
        if player['status'] != 'none' and str(player['event_id']) in games:
            people.append(dict({k: player.get(k) for k in keys}, game=str(player['event_id'])))
    heroes = [p for p in people if p['goals'] or p['assists']]
    if len(people) < 2 or not heroes:
        return None

    def weight(p):
        goals = games[p['game']]['goals'] or []
        found = [WEIGHT.index(g['label']) for g in goals if p['name'] == g['scorer'] or p['name'] in g['assists']]
        return -(p['goals'] or 0), -(p['assists'] or 0), -max(found, default=-1), p['name']
    heroes.sort(key=weight)
    rest = sorted((p for p in people if p not in heroes), key=lambda p: (-result(games, p)[0], p['status'] != 'starter', p['name']))
    lead, game = heroes[0], games[heroes[0]['game']]
    if game['goals'] is None or not all(JAPANESE.search(name) for name in game['teams'].values()):
        return None
    if sum(lead['name'] == g['scorer'] for g in game['goals']) != (lead['goals'] or 0) \
            or sum(lead['name'] in g['assists'] for g in game['goals']) != (lead['assists'] or 0):
        return None
    return dict(date=data['date_jst'], games=games, players=heroes+rest, heroes=len(heroes), source=data['source'])


def result(games, player):
    """（勝ち1・分け0・負け-1、自分の得点、相手の得点）"""
    score = games[player['game']]['score']
    a, b = score[player['side']], score[other(player['side'])]
    return (a > b)-(a < b), a, b


# ---------------------------------------------------------------- 話
def pick(m, slot, *options):
    return options[zlib.crc32(f"{m['date']}:{slot}".encode()) % len(options)]


def did(player):
    return ''.join(f'{player[k]}{unit}' for k, unit in (('goals', '得点'), ('assists', 'アシスト')) if player[k])


def club(m, player):
    return m['games'][player['game']]['teams'][player['side']]


def panel(question, answer, m, player, kind, **scene):
    """1つの画面。後ろの試合の服の色は、その話の選手の試合にする。"""
    return question, answer, kind, [], dict(scene=dict(kind=kind, teams=m['games'][player['game']]['teams'], hero=player['side'], **scene))


def night(m, heroes):
    lead, count = heroes[0], len(m['players'])
    day = date.fromisoformat(m['date'])
    scorers = [p for p in heroes if p['goals']]
    if len(scorers) >= 2 and len({club(m, p) for p in scorers}) == 1:
        ask = '同じチームの日本人が、そろって決めたのだ！'
    elif len(scorers) >= 2:
        ask = pick(m, 'night', '昨夜は日本人選手が次々に決めたのだ！', '昨夜はゴールが続いたのだ！')
    elif scorers:
        ask = pick(m, 'night', f"昨夜は{scorers[0]['name']}が決めてくれたのだ！", f"{scorers[0]['name']}がやってくれたのだ！")
    else:
        ask = f"昨夜は{lead['name']}がお膳立てしたのだ！"
    single = [p['name'] for p in heroes if p['goals'] == 1 and not p['assists']]
    parts = [f"{p['name']}が{did(p)}" for p in heroes if p['name'] not in single]
    if single:
        parts.insert(0, 'と'.join(single)+'がゴール')
    said = f"出場した日本人選手は{count}人。{'、'.join(parts)}よ。"
    rows = [dict(name=p['name'], club=club(m, p), goals=p['goals'] or 0, assists=p['assists'] or 0) for p in heroes[:3]]
    return panel(ask, said, m, lead, 'night', rows=rows, count=count, day=f'{day.month}月{day.day}日の夜〜翌朝')


def story(m, lead):
    game = m['games'][lead['game']]
    goals, score, teams = game['goals'], game['score'], game['teams']
    events = []
    for g in goals:
        if g['scorer']:
            events.append(dict(minute=g['minute'], name=g['scorer'], label=g['label']))
        events += [dict(minute=g['minute'], name=name, label=g['label']+'をアシスト') for name in g['assists']]
    if len(events) > 3:                      # 主役の分を先に残す
        events = sorted(sorted(events, key=lambda e: e['name'] != lead['name'])[:3], key=lambda e: order(e['minute']))
    said, last = [], None
    for e in events:
        who = '' if e['name'] == last else e['name']+'が'
        said.append(f"{who}{national.minute_words(e['minute'])}に{e['label']}")
        last = e['name']
    a, b = max(score.values()), min(score.values())
    own, win = teams[lead['side']], result(m['games'], lead)[0]
    ends = {1: f'{own}が{a}対{b}で勝ったわ。', 0: f'試合は{a}対{b}の引き分けよ。', -1: f'でも{own}は{b}対{a}で敗れたわ。'}[win]
    ask = pick(m, 'flow', 'どんな試合だったのだ？', '試合はどう動いたのだ？')
    return panel(ask, f"{'、'.join(said)}。{ends}", m, lead, 'flow', score=score, league=game['league'], events=events,
                 goals=[dict(minute=g['minute'], side=g['side'], japanese=bool(g['scorer'] or g['assists'])) for g in goals])


def spotlight(m, rest):
    """得点以外で光った選手。シュートの多さか、キーパーのセーブ。"""
    found = []
    for p in rest:
        if p['position'] == 'GK':
            if (p['saves'] or 0) >= SAVES and results.integer(p['conceded']) is not None:
                found.append((p['saves']*1.5+3*(not p['conceded']), p['name'], 'saves', p))
        elif (p['shots'] or 0) >= SHOTS and 1 <= (p['on_target'] or 0) <= p['shots']:
            found.append((p['shots']+p['on_target'], p['name'], 'shots', p))
    if not found:
        return None, None
    _, name, kind, p = max(found, key=lambda f: f[:2])
    own, game = club(m, p), m['games'][p['game']]
    if kind == 'saves':
        end = '無失点で終えたわ。' if not p['conceded'] else f"失点は{p['conceded']}だったわ。"
        return p, panel(pick(m, 'spot', '守りで光った選手はいたのだ？', 'ゴールを守った選手はどうだったのだ？'),
                        f"{own}の{name}ね。シュートを{p['saves']}本止めて、{end}", m, p, 'saves',
                        name=name, club=own, saves=p['saves'], conceded=p['conceded'])
    team = results.integer(game['shots'][p['side']])
    team = team if team and team >= p['shots'] else None
    said = f"チームのシュート{team}本のうち、{p['shots']}本を打ったの。" if team else f"シュートを{p['shots']}本打ったの。"
    return p, panel(pick(m, 'spot', '得点のほかにも、目立った選手はいたのだ？', 'ゴールまであと少しの選手もいたのだ？'),
                    f"{own}の{name}ね。{said}枠に飛んだのは{p['on_target']}本よ。", m, p, 'tries',
                    name=name, club=own, shots=p['shots'], on_target=p['on_target'], team=team)


def note(p):
    if did(p):
        return did(p)
    if p['position'] == 'GK' and p['saves']:
        return f"{p['saves']}セーブ"
    return '先発' if p['status'] == 'starter' else f"途中から{p['minutes']}分" if p['minutes'] else '途中出場'


def everyone(m, lead, rest):
    if not rest:
        return None
    won, away = {}, [p for p in rest if p['game'] != lead['game']]      # 主役の試合の勝ち負けは、もう話している
    for p in away:
        if result(m['games'], p)[0] > 0:
            won.setdefault(club(m, p), []).append(p['name'])
    if not away:
        said = f"{'と'.join(p['name'] for p in rest[:3])}も同じ試合に出場したわ。"
    elif len(away) == 1:
        win, a, b = result(m['games'], away[0])
        ends = {1: f'{a}対{b}で勝ったわ。', 0: f'{a}対{b}の引き分けよ。', -1: f'{a}対{b}で敗れたわ。'}[win]
        said = f"{away[0]['name']}の{club(m, away[0])}は、{ends}"
    elif won:
        listed = '、'.join(f"{'と'.join(names)}の{name}" for name, names in list(won.items())[:3])
        said = f"ほかの選手では、{listed}{'などが' if len(won) > 3 else 'が'}勝ったわ。"
    else:
        said = 'ほかの試合に出た選手は、勝てなかったわ。'
    rows = []
    for p in m['players'][:8]:
        win, a, b = result(m['games'], p)
        rows.append(dict(name=p['name'], club=club(m, p), note=note(p), star=bool(did(p)), mark='DWL'[win], score=f'{a}-{b}'))
    return panel(pick(m, 'all', 'ほかの選手のチームは勝てたのだ？', 'ほかの選手はどうだったのだ？'), said, m, lead, 'people',
                 rows=rows, more=len(m['players'])-len(rows))


def vote(m, lead, names):
    ask = pick(m, 'end', 'みんなの活躍がうれしいのだ！', '次の試合も楽しみなのだ！') if result(m['games'], lead)[0] >= 0 else '次は勝って喜ぶところが見たいのだ！'
    return panel(ask, '昨夜いちばん良かったのは誰か、コメントで教えてね。', m, lead, 'vote', names=names)


# ---------------------------------------------------------------- 原稿
def narration(m):
    heroes, rest = m['players'][:m['heroes']], m['players'][m['heroes']:]
    lead = heroes[0]
    star, spot = spotlight(m, rest)
    names = list(dict.fromkeys(p['name'] for p in [*heroes, *([star] if star else []), *rest]))[:4]
    first, match, table = night(m, heroes), story(m, lead), everyone(m, lead, rest)
    last = vote(m, lead, names)
    day = date.fromisoformat(m['date'])
    scorers = [p for p in heroes if p['goals']]
    told = scorers or heroes
    title = 'と'.join(p['name'] for p in told[:2])+('ら' if len(told) > 2 else '')+('がゴール' if scorers else 'がアシスト')
    if len(told) == 1 and (did(lead) not in ('1得点', '1アシスト')):
        title = f"{lead['name']}が{did(lead)}"
    title = f"{title}｜{day.month}月{day.day}日の日本人選手{len(m['players'])}人の結果"
    used = {name: dict(team_en=name, name_jp=name, abbr='', primary=None, secondary=None, league=game['league'])
            for game in m['games'].values() for name in game['teams'].values()}
    # 尺が足りる範囲で見せる。先に落とすのは光った選手（全員の結果は回の約束なので残す）。
    for extra in ([spot, table], [table], []):
        panels = [p for p in (first, match, *extra, last) if p]
        doc = short_common.prepare(dict(
            program=PROGRAM, date_jst=m['date'], topic=TOPIC, title=f'{title} #Shorts',
            segments=cast_looks.dress(shared.dialogue_segments(TOPIC, panels, None, reactions=())),
            topic_summary=m, clubs=used, screen_title='欧州サッカー　日本人選手', outro_cta=OUTRO_CTA,
            credit=f"音声: VOICEVOX:ずんだもん・四国めたん　出典: {m['source']}",
            duration_budget=dict(limit=shared.LIMIT, grace=0),
            sanity_materials=[dict(source=m['source'], sport='soccer', facts=m,
                                   note='昨夜は日本時間の試合日の夜から翌朝。得点の意味（先制点・決勝点など）は得点経過の前後のスコアから計算した値。')]))
        if shared.estimate(doc) <= shared.LIMIT:
            return shared.tone_gate(doc)
    raise shared.Unavailable('原稿が制限時間を超えます')


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'])) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['朝の結果の原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact='昨夜の試合の数字と経過', value=s['meta']['scene'], source=doc['topic_summary']['source'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def metadata(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    m = doc['topic_summary']
    lines = []
    for p in m['players']:
        _, a, b = result(m['games'], p)
        lines.append(f"{p['name']}（{club(m, p)}）{note(p)}　{a}-{b} {m['games'][p['game']]['teams'][other(p['side'])]}")
    body = '\n\n'.join([doc['title'].removesuffix(' #Shorts'), '\n'.join(lines), f"出典: {m['source']}",
                        '音声: VOICEVOX:ずんだもん・四国めたん', '#欧州サッカー #サッカー #Shorts'])
    tags = dict.fromkeys([p['name'] for p in m['players']]+[club(m, p) for p in m['players'][:4]])
    return dict(snippet=dict(title=doc['title'], description=body, tags=[*tags, '欧州サッカー', 'サッカー', 'コレスポ', 'Shorts'],
                             categoryId='17', defaultLanguage='ja', defaultAudioLanguage='ja'))
