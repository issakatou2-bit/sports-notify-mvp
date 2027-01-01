"""今夜の注目の1試合を、ずんだもんとめたんの掛け合いで見せる予告（12/22 本人「見たくなるような、面白いもの」）。

以前の予告は、ほとんど動かない表で「リールはリーグ・アンで勝点22よ」のような単独の数字を3つ読むだけで、
平均で全体の2〜3割しか見られていなかった（11/15〜12/22 の実績）。1試合にしぼり、いちばん意外な数字から始め、
「相手は」「最近は」「でも前回は」と話をつなぐ。使うのは試合の材料に保存した順位・試合結果・個人の記録だけで、
節ごとの順位は試合結果から計算し、今の順位・勝点と一致したときだけ使う。
"""
import cast_looks
import re
import zlib

import club_display_names as clubs
import short_common
import soccer_national_topics as shared
import soccer_preview_angles as angles
import soccer_results as results
import soccer_selection as selection

PROGRAM = 'soccer_preview_story'
TOPIC = 'preview-story'
OUTRO_CTA = '今夜の注目試合を登録で受け取る'
SIDES = ('home', 'away')
JAPANESE = re.compile('[ぁ-んァ-ヶ一-龯]')
FALL = 8        # 昨季とこの差以上なら、順位の変わりようを主役にする。
CLOSE = 3       # 勝点がこの差以内なら、ほかに強い話が無い日は接戦を主役にする。
CLEAR = 10      # 勝点がこの差以上なら、上のチームが有利という話にする。


def other(side):
    return 'away' if side == 'home' else 'home'


# ---------------------------------------------------------------- 材料
def history(game, rows):
    """節ごとの順位。今の順位・勝点・試合数と合わなければ使わない（規定の違い・延期・減点など）。"""
    payload = ((game.get('preview_angle_context') or {}).get('finished') or {}).get('payload') or {}
    if (payload.get('competition') or {}).get('code') != game.get('competition_code'):
        return None
    days = {}
    for match in payload.get('matches', []):
        score = (match.get('score') or {}).get('fullTime') or {}
        if match.get('status') != 'FINISHED' or not all(angles.integer(score.get(s)) for s in SIDES) or not angles.integer(match.get('matchday'), 1):
            return None
        days.setdefault(match['matchday'], []).append(match)
    if len(days) < 5 or sorted(days) != list(range(1, max(days)+1)):
        return None
    table, found = {}, {s: [] for s in SIDES}
    ids = {s: angles.identity(game[s+'_team_name']) for s in SIDES}
    for day in sorted(days):
        for match in days[day]:
            a, b = (match['score']['fullTime'][s] for s in SIDES)
            for team, x, y in ((match['homeTeam']['name'], a, b), (match['awayTeam']['name'], b, a)):
                row = table.setdefault(team, dict(points=0, gap=0, goals=0, played=0))
                row['points'] += 3*(x > y)+(x == y)
                row['gap'] += x-y
                row['goals'] += x
                row['played'] += 1
        order = sorted(table, key=lambda t: (-table[t]['points'], -table[t]['gap'], -table[t]['goals']))
        for side in SIDES:
            place = [i+1 for i, team in enumerate(order) if angles.identity(team) == ids[side]]
            if len(place) != 1:
                return None
            found[side].append(place[0])
    for side in SIDES:
        now = next(v for t, v in table.items() if angles.identity(t) == ids[side])
        if (found[side][-1], now['points'], now['played']) != tuple(rows[side].get(k) for k in ('rank', 'points', 'played')):
            return None
    return dict(found, teams=len(table))


def material(game, generated):
    """1試合分の材料。順位・勝点が両チームそろわない試合は None。"""
    if any(clubs.lookup(game.get(s+'_team_name')) is None for s in SIDES):
        return None
    facts = angles.angles(game, generated)
    point = next((f for f in facts if f['kind'] == 'points'), None)
    if not point or set(point['values']['rows']) != set(SIDES):
        return None
    made = dict(id=str(game['game_id']), league=game['league'], kickoff=game['start_time_utc'], gap=point['values']['gap'])
    rows = point['values']['rows']
    past = history(game, rows)
    for side in SIDES:
        name = clubs.display(game[side+'_team_name'])
        if not JAPANESE.search(name):
            return None
        row = rows[side]
        # 勝点が並ぶ順位は大会の規定で変わるため、試合結果から計算した順位と一致したときだけ言う。
        rank = row['rank'] if past or not row.get('tied') else None
        found = dict(name=name, rank=rank, points=row['points'], previous=None, form=None, history=past[side] if past else None)
        for fact in facts:
            if fact['kind'] == 'previous_season':
                match = re.fullmatch(re.escape(name)+r'は昨季(.+?)(\d+)位。', fact['text'])
                if match and match[1] == game['league']:
                    found['previous'] = int(match[2])
            if fact['kind'] == 'form' and fact['values']['side'] == side:
                found['form'] = fact['values']['form'][::-1]     # 古い順
        made[side] = found
    made['teams'] = past['teams'] if past else None
    made['h2h'] = meeting(game, facts)
    made['player'] = star(game, facts)
    # 所属の日本人選手（欠場が分かっている人は除く）。出場は約束しない。
    for side, names in selection.visible_members(game).items():
        hero = made['player'] if made['player'] and made['player']['side'] == side else None
        made[side]['japanese'] = hero['name'] if hero else next(iter(names), None)
    made['source'] = '・'.join(dict.fromkeys(credit for credit in (
        'ESPN' if (game.get('preview_angle_context') or {}).get('espn') else None, 'football-data.org',
        'FPL' if made['player'] else None) if credit))
    return made


def meeting(game, facts):
    """同じリーグでの前回の対戦。"""
    fact = next((f for f in facts if f['kind'] == 'h2h'), None)
    if not fact:
        return None
    matches = game['preview_angle_context']['h2h']['payload']['matches']
    match = next(m for m in matches if m.get('id') == fact['values']['match_id'])
    if (match.get('competition') or {}).get('code') != game.get('competition_code'):
        return None
    same = angles.identity(match['homeTeam']['name']) == angles.identity(game['home_team_name'])
    score = fact['values']['score']
    return dict(date=results.utc(match['utcDate']).astimezone(results.JST).date().isoformat(), host='home' if same else 'away',
                home=score['home' if same else 'away'], away=score['away' if same else 'home'])


def star(game, facts):
    """今季の得点・アシストが分かる日本人選手。出場は約束しない。"""
    fact = next((f for f in facts if f['kind'] == 'season_player'), None)
    if not fact:
        return None
    name, goals, assists = (fact['values'].get(k) for k in ('name', 'goals', 'assists'))
    own = {angles.identity(p.get('club')) for p in game.get('season_players') or [] if p.get('name') == name}
    side = [s for s in SIDES if angles.identity(game[s+'_team_name']) in own]
    if len(side) != 1 or not angles.integer(goals) or not angles.integer(assists):
        return None
    return dict(name=name, side=side[0], goals=goals, assists=assists)


# ---------------------------------------------------------------- 話の選び方
def lead(m):
    """（強さ、種類、主役の側）。いちばん意外な話を1つ。"""
    found = []
    if m['player'] and m['player']['goals']+m['player']['assists'] >= 2:
        found.append((88+m['player']['goals']+m['player']['assists'], 'player', m['player']['side']))
    ranks = {s: m[s]['rank'] for s in SIDES}
    for side in SIDES:
        if ranks[side] and m[side]['previous'] and abs(ranks[side]-m[side]['previous']) >= FALL:
            found.append((80+min(15, abs(ranks[side]-m[side]['previous'])), 'table', side))
    if all(ranks.values()):
        better = min(SIDES, key=lambda s: ranks[s])
        if max(ranks.values()) <= 4:
            found.append((92, 'top', better))
        elif m['teams'] and min(ranks.values()) >= m['teams']-4:
            found.append((84, 'bottom', max(SIDES, key=lambda s: ranks[s])))
        elif m['gap'] <= CLOSE:
            found.append((60, 'close', better))
    return max(found, default=None, key=lambda f: f[0])


def pick(m, slot, *options):
    return options[zlib.crc32(f"{m['id']}:{slot}".encode()) % len(options)]


def place(team):
    return '首位' if team['rank'] == 1 else f"{team['rank']}位"


def owned(team):
    """「田中碧のリーズ」。日本人選手がいなければクラブ名だけ。"""
    return f"{team['japanese']}の{team['name']}" if team.get('japanese') else team['name']


def standing(team):
    return f"{place(team)}で{team['japanese']}のいる{team['name']}" if team.get('japanese') else f"{place(team)}の{team['name']}"


def record(form):
    return ''.join(f'{form.count(k)}{word}' for k, word in (('W', '勝'), ('D', '分け'), ('L', '敗')) if form.count(k))


def clock(m):
    at = results.utc(m['kickoff']).astimezone(results.JST)
    half = '午前' if at.hour < 12 else '午後'
    said = f'{at.month}月{at.day}日の{half}{at.hour % 12}時' + (f'{at.minute}分' if at.minute else '')
    return at, said


def panel(question, answer, kind, **scene):
    """1つの画面。scene は soccer_preview_motion が描く材料で、画面の数字はここにある物だけ。"""
    return question, answer, kind, [], dict(scene=dict(kind=kind, **scene))


def gap_words(m, hero):
    mine, rival = m[hero], m[other(hero)]
    first = '首位の' if rival['rank'] == 1 else ''
    who = f"{rival['japanese']}がいる{'、' if first else ''}{first}{rival['name']}" if rival.get('japanese') else first+rival['name']
    size = '勝点は並んでいるの。' if not m['gap'] else f"差はわずか{m['gap']}よ。" if m['gap'] <= 3 else f"差は{m['gap']}もあるわ。" if m['gap'] >= CLEAR else f"差は{m['gap']}よ。"
    rank = f"{rival['rank']}位で" if rival['rank'] and rival['rank'] != 1 else ''
    return f"{who}は、{rank}勝点{rival['points']}。{size}" if m['gap'] else f"{who}は、{rank}勝点は同じ{rival['points']}で並んでいるの。"


def build(m):
    found = lead(m)
    if not found:
        raise shared.Unavailable('主役にできる話がありません')
    _, kind, hero = found
    rival = other(hero)
    mine, them = m[hero], m[rival]
    pair = {s: m[s]['name'] for s in SIDES}
    panels = []
    versus = dict(teams=pair, hero=hero, people={s: m[s].get('japanese') for s in SIDES})
    gap = dict(versus, ranks={s: m[s]['rank'] for s in SIDES}, points={s: m[s]['points'] for s in SIDES}, gap=m['gap'])
    # 出場は未定。対決を断言せず、題の順で期待を伝える。
    names = f"{mine['japanese']}と{them['japanese']}" if mine.get('japanese') and them.get('japanese') else ''

    def opening(first, second):
        if names:
            return pick(m, 'open', f'{names}、楽しみなのだ！', f'{names}、見逃せないのだ！')
        return pick(m, 'open', first, second)

    if kind == 'player':
        star_ = m['player']
        facts = ''.join([f"{star_['goals']}得点" if star_['goals'] else '', f"{star_['assists']}アシスト" if star_['assists'] else ''])
        title = f"{star_['name']}は今季{facts} {mine['name']}が{owned(them)}と対戦"
        panels.append(panel(opening(f"{star_['name']}のチームの試合がくるのだ！", f"{star_['name']}、今季は頼もしいのだ！"),
                            f"{star_['name']}は今季のリーグ戦で{facts}。所属する{mine['name']}の試合よ。", 'player',
                            **versus, name=star_['name'], goals=star_['goals'], assists=star_['assists']))
    elif kind == 'table':
        down = mine['rank'] > mine['previous']
        title = (f"昨季{mine['previous']}位の{mine['name']}が今{place(mine)} {place(them)+'の' if them['rank'] else ''}{them['name']}と対戦" if not (mine.get('japanese') or them.get('japanese'))
                 else f"{owned(mine)}は昨季{mine['previous']}位から{place(mine)} {owned(them)}と対戦")
        said = (f"昨季は{mine['previous']}位だったのに、今は{place(mine)}。勝点は{mine['points']}しかないの。" if down
                else f"昨季は{mine['previous']}位だったけれど、今は{place(mine)}。勝点は{mine['points']}よ。")
        subject = f"{names}に注目なのだ！{mine['name']}" if names else owned(mine)
        ask = (pick(m, 'open', f"{subject}、いったいどうしたのだ…", f"{subject}がこんなに下にいるのだ…") if down
               else pick(m, 'open', f"{subject}が絶好調なのだ！", f"{subject}、去年と別のチームみたいなのだ！"))
        path = mine['history'] or [mine['rank']]
        panels.append(panel(ask, said, 'table', **versus, previous=mine['previous'], history=path, rank=mine['rank'],
                            points=mine['points'], teams_count=m['teams'] or 20))
    else:
        ends = dict(top='上位どうし', bottom='下位どうし', close='近い順位どうし')[kind]
        title = ' '.join((f"{place(mine)}の{mine['name']}と{place(them)}の{them['name']}が対戦" if not (mine.get('japanese') or them.get('japanese'))
                          else f"{place(mine)} {owned(mine)}と{place(them)} {owned(them)}が対戦", f"勝点差は{m['gap']}"))
        size = '勝点は並んでいるの。' if not m['gap'] else f"勝点の差は{'わずか' if m['gap'] <= 3 else ''}{m['gap']}よ。"
        panels.append(panel(opening(f'{ends}がぶつかるのだ！', f'これは見逃せない{ends}の試合なのだ！'),
                            f"{standing(mine)}と、{standing(them)}ね。{size}", 'gap', **gap))
    if panels[0][2] != 'gap':
        panels.append(panel(pick(m, 'gap', f"{them['name']}はどんなチームなのだ？", f"{them['name']}は強いのだ？"), gap_words(m, hero), 'gap', **gap))
    if mine['form'] and them['form']:
        panels.append(panel(pick(m, 'form', '最近の調子はどうなのだ？', '勢いがあるのはどっちなのだ？'),
                            f"リーグ戦の直近5試合は、{mine['name']}が{record(mine['form'])}。{them['name']}は{record(them['form'])}よ。", 'form',
                            **versus, form={s: m[s]['form'] for s in SIDES}))
    if m['h2h']:
        panels.append(last_time(m, hero, versus))
    at, said = clock(m)
    ends = panel('今度はどっちが勝つのだ！', f'試合開始は、日本時間の{said}。勝つのはどっちか、コメントで教えてね。', 'kickoff',
                 **versus, day=f"{at.month}月{at.day}日", half='午前' if at.hour < 12 else '午後', time=f'{at.hour % 12}:{at.minute:02d}')
    return title, panels, ends


def last_time(m, hero, versus):
    """前回の対戦。勝点では不利な側が前回勝っていれば、それを「でも」でつなぐ。"""
    h2h = m['h2h']
    ahead = max(SIDES, key=lambda s: m[s]['points'])
    behind = other(ahead)
    winner = next((s for s in SIDES if h2h[s] > h2h[other(s)]), None)
    year, month, _ = map(int, h2h['date'].split('-'))
    now = results.utc(m['kickoff']).astimezone(results.JST).year
    when = {now: '今年', now-1: '去年'}.get(year, f'{year}年')+f'の{month}月'
    score = f"{max(h2h['home'], h2h['away'])}対{min(h2h['home'], h2h['away'])}"
    clear = m['gap'] >= CLEAR
    ask = f"これは{m[ahead]['name']}が勝ちそうなのだ…" if clear else '前に戦ったときは、どうだったのだ？'
    if winner is None:
        said = f"リーグ戦の前回は{when}で、{h2h['home']}対{h2h['away']}の引き分けだったわ。"
    elif clear and winner == behind:
        said = f"それがね、リーグ戦の前回は{m[behind]['name']}が{score}で勝っているの。{when}のことよ。"
    else:
        said = f"リーグ戦の前回は{when}で、{m[winner]['name']}が{score}で勝っているわ。"
    return panel(ask, said, 'h2h', **versus, score={s: h2h[s] for s in SIDES}, date=f'{year}年{month}月')


# ---------------------------------------------------------------- 原稿
def narration(m):
    title, panels, ends = build(m)
    names = {m[s]['name']: dict(team_en=m[s]['name'], name_jp=m[s]['name'], abbr='', primary=None, secondary=None, league=m['league']) for s in SIDES}
    at, _ = clock(m)
    # 尺が足りる範囲で見せる。先に落とすのは直近5試合（前回の対戦は話の山なので残す）。
    for keep in (panels, [p for p in panels if p[2] != 'form'], panels[:2]):
        segments = cast_looks.dress(shared.dialogue_segments(TOPIC, [*keep, ends], None, reactions=()))
        # 問いの間だけ、答えの数字が入る前の余白を使う。
        first = segments[0]['meta']
        first['scene'] = dict(first['scene'], opening=True)
        doc = short_common.prepare(dict(
            program=PROGRAM, date_jst=at.date().isoformat(), topic=TOPIC, event_id=m['id'], title=f'{title} #Shorts',
            segments=segments, topic_summary=m, clubs=names, screen_title=m['league'], outro_cta=OUTRO_CTA,
            credit=f"音声: VOICEVOX:ずんだもん・四国めたん　出典: {m['source']}",
            duration_budget=dict(limit=shared.LIMIT, grace=0),
            sanity_materials=[dict(source=m['source'], sport='soccer', facts=m,
                                   note='節ごとの順位は試合結果から計算し、今の順位・勝点・試合数との一致を確かめた値。直近5試合は古い順。')]))
        if shared.estimate(doc) <= shared.LIMIT:
            return shared.tone_gate(doc)
    raise shared.Unavailable('原稿が制限時間を超えます')


def choose(data):
    """材料のうち、いちばん強い話の試合。無ければ None（今までの予告に戻す）。"""
    selected = set(map(str, (data.get('preview_selection') or {}).get('selected_ids') or []))
    found = []
    for game in data['games']:
        if str(game['game_id']) not in selected:
            continue
        made = material(game, data['generated_at'])
        strong = made and lead(made)
        if strong:
            found.append((strong[0], made['id'], made))
    return max(found, key=lambda f: f[:2])[2] if found else None


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'])) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['予告の原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact='試合の数字と経過', value=s['meta']['scene'], source=doc['topic_summary']['source'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def metadata(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    m = doc['topic_summary']
    names = [m[s]['name'] for s in SIDES]+([m['player']['name']] if m['player'] else [])
    said = '\n'.join(s['text'] for s in doc['segments'] if s['speaker'] == shared.METAN and s['kind'] != 'outro')
    body = '\n\n'.join([said, f"出典: {m['source']}", '音声: VOICEVOX:ずんだもん・四国めたん\n立ち絵: 坂本アヒル',
                        ' '.join('#'+tag for tag in (m['league'].replace('・', ''), 'サッカー', 'Shorts'))])
    return dict(snippet=dict(title=doc['title'], description=body, tags=[*names, m['league'], '欧州サッカー', 'サッカー', 'コレスポ', 'Shorts'],
                             categoryId='17', defaultLanguage='ja', defaultAudioLanguage='ja'))
