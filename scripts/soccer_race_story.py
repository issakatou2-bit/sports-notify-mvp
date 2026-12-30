"""順位争いの掛け合い（12/23）。日本人選手のクラブ1つを主役に、線までの勝点・月ごとの歩み・次の試合を見せる。

これまでは順位表を順に読む形で、平均視聴率が39%だった（11/1〜12/22 の実績。得点の速報は61%）。
主役の選び方と題の形は soccer_race（再生の中央値はショートの種類で最上位）のまま引き継ぐ。
月末の順位は試合結果から計算し、今の全クラブの勝点・試合数が順位表と一致したときだけ使う。
"""
from datetime import datetime, timedelta, timezone

import cast_looks
import club_display_names as clubs
import cutline
import short_common
import soccer_national_topics as shared
import soccer_race as race
import soccer_results as results

PROGRAM = 'soccer_race_story'
TOPIC = 'race-story'
OUTRO_CTA = '毎節の順位争いを登録で受け取る'
SOURCE = 'football-data.org'
ZONE = {'残留': '残留圏内', '決勝トーナメント直行': '直行圏内'}
# 「圏内」だけでは何が決まる線か分からないので、CLの回は一言で言う。
CL_RULE = {'決勝トーナメント直行': '8位までは、プレーオフなしで決勝トーナメントに進めるの。',
           'プレーオフ圏内': '36クラブのうち、24位までが勝ち残れるの。'}
CL_GAMES = 8                # チャンピオンズリーグのリーグフェーズは1クラブ8試合
ROWS = 5                    # 画面に出すクラブの数
MOVE = 3                    # 月末の順位とこの差以上なら「上げた・下げた」と言う


# ---------------------------------------------------------------- 材料
def standing(matches, before=None):
    """{クラブ: [勝点, 得失点差, 得点, 試合数]} と、線を引く時に見る直接対決の数。"""
    table, met = {}, {}
    for match in matches:
        if before and results.utc(match['utcDate']) >= before:
            continue
        a, b = (match['score']['fullTime'][s] for s in ('home', 'away'))
        home, away = match['homeTeam']['name'], match['awayTeam']['name']
        for team, x, y in ((home, a, b), (away, b, a)):
            row = table.setdefault(team, [0, 0, 0, 0])
            for i, value in enumerate((3*(x > y)+(x == y), x-y, x, 1)):
                row[i] += value
        met[frozenset((home, away))] = met.get(frozenset((home, away)), 0)+1
    return table, met


def rank_of(table, met, team, code):
    """その時点の順位。大会の規定で並びが変わり得る同勝点のときは None。"""
    mine = table[team]
    tied = [t for t in table if t != team and table[t][0] == mine[0]]
    if any(table[t][1] == mine[1] for t in tied) or (tied and code == 'SA') \
            or (code == 'PD' and any(met.get(frozenset((team, t)), 0) > 1 for t in tied)):
        return None
    return 1+sum(row[:2] > mine[:2] for row in table.values())


def path(comp, team, position):
    """[{月, 順位}…, 今]。計算が今の順位表と合わない時・点が足りない時は None。"""
    matches = (((comp.get('preview_angle_context') or {}).get('finished') or {}).get('payload') or {}).get('matches') or []
    if not matches or any(m.get('status') != 'FINISHED' or not all(isinstance(((m.get('score') or {}).get('fullTime') or {}).get(s), int)
                                                                  for s in ('home', 'away')) for m in matches):
        return None
    table, _ = standing(matches)
    if {t: (v[0], v[3]) for t, v in table.items()} != {r['team']: (r['points'], r['played']) for r in comp['table']}:
        return None
    first, last = (f(results.utc(m['utcDate']) for m in matches) for f in (min, max))
    found, at = [], datetime(first.year, first.month, 1, tzinfo=timezone.utc)
    while True:
        month = at.month
        at = (at+timedelta(days=32)).replace(day=1)
        if at > last:
            break
        table, met = standing(matches, at)
        rank = rank_of(table, met, team, comp['code']) if table.get(team, [0]*4)[3] >= 3 else None
        if rank:
            found.append(dict(month=month, rank=rank))
    return found+[dict(month=None, rank=position)] if len(found) >= 2 else None


def upcoming(comp, team, now):
    """リーグ戦の次の試合。公開の時刻（20:00）の前後に始まる試合が残っていれば出さない。"""
    mine = sorted((m for m in comp.get('next') or [] if team in (m['home'], m['away'])), key=lambda m: m['utc'])
    if not mine:
        return None
    match = mine[0]
    at = results.utc(match['utc']).astimezone(results.JST)
    if at < now.replace(hour=21, minute=0, second=0, microsecond=0):
        return None
    rival = match['away'] if match['home'] == team else match['home']
    row = next((r for r in comp['table'] if r['team'] == rival), None)
    # 時刻が決まる前の試合（資料の状態が TIMED でない）は、日だけにする。
    time = f'{at.hour}:{at.minute:02d}' if match.get('timed') else ''
    return row and dict(month=at.month, day=at.day, time=time, home=match['home'] == team, name=clubs.display(rival), position=row['position'], points=row['points'])


def material(preview, data):
    """主役がいない日・クラブ名が日本語でない日は None（今までの形に戻す）。"""
    got = race.lead(data)
    code = (data.get('picked') or [None])[0]
    comp = next((c for c in preview.get('competitions') or [] if c.get('code') == code), None)
    if not got or not comp:
        return None
    who, near, league = got
    table = comp['table']
    players = race._jp_by_league().get(code, [])
    index = next((i for i, r in enumerate(table) if who['name'] in race._jp_names([r], players)), None)
    if index is None or (table[index]['position'], table[index]['points']) != (who['position'], who['points']):
        return None
    inside, outside = cutline.split(table, near['line'])
    other = outside[0] if near['side'] == 'inside' else inside[-1]
    border = table.index(other)
    if abs(other['points']-who['points']) != near['diff']:
        return None
    low, high = sorted((index, border))
    shown = list(range(low, high+1))
    while len(shown) < ROWS and (shown[0] > 0 or shown[-1] < len(table)-1):
        if shown[0] > 0:
            shown.insert(0, shown[0]-1)
        if len(shown) < ROWS and shown[-1] < len(table)-1:
            shown.append(shown[-1]+1)
    skipped = max(0, len(shown)-ROWS)
    if skipped:                                # 線の側の1つと、残りは主役の側。間は「ほかNクラブ」
        shown = [shown[0]]+shown[skipped+1:] if index > border else shown[:-skipped-1]+[shown[-1]]
    names = {r['team']: clubs.display(r['team']) for r in table}
    now = datetime.fromisoformat(data['updated_at']).astimezone(results.JST)
    others = {}
    for p in who and next(c for c in data['competitions'] if c['code'] == code)['jp']:
        row = next((r for r in table if p['name'] in race._jp_names([r], players)), None)
        if row and row['team'] != table[index]['team']:
            others.setdefault(row['team'], dict(club=names[row['team']], position=row['position'], points=row['points'], names=[], out=True))
            others[row['team']]['names'].append(p['name'])
            others[row['team']]['out'] &= bool(p['out'])
    # 名前を出すクラブだけは、日本語の名前が辞書にあること（CLは36クラブで、出さない小国のクラブまでは求めない）。
    need = {table[i]['team'] for i in (*shown, index, border)} | set(others)
    if any(clubs.lookup(t) is None for t in (need if code == 'CL' else {r['team'] for r in table})):
        return None
    left = dict(left=CL_GAMES-table[index]['played']) if code == 'CL' else {}
    return dict(code=code, league=league, date=data['date_jst'], name=who['name'], club=names[table[index]['team']],
                position=who['position'], points=who['points'], label=near['label'], line=near['line'], side=near['side'],
                diff=near['diff'], text=near['text'], border=dict(club=names[other['team']], position=other['position'], points=other['points']),
                rows=[dict(club=names[table[i]['team']], position=table[i]['position'], points=table[i]['points']) for i in shown],
                skipped=skipped, clubs=len(table), path=path(comp, table[index]['team'], who['position']),
                next=upcoming(comp, table[index]['team'], now),
                others=sorted(others.values(), key=lambda o: o['position']), source=SOURCE, **left)


# ---------------------------------------------------------------- 話
def zone(m):
    return ZONE.get(m['label'], m['label'])


def panel(m, question, answer, kind, **scene):
    pair = dict(home=m['club'], away=scene.pop('rival', m['border']['club']))
    return question, answer, kind, [], dict(scene=dict(kind=kind, teams=pair, hero='home', **scene))


def stamp(m):
    _, month, day = map(int, m['date'].split('-'))
    return f'{month}月{day}日時点'


def opening(m):
    goal, diff = zone(m), m['diff']
    if m['side'] == 'outside':
        ask = f"{m['name']}のチーム、{goal}が見えているのだ！" if diff <= 3 else f"{m['name']}のチームは、{goal}に届くのだ？"
        said = f"{m['name']}の{m['club']}は今{m['position']}位。"
        said += (f"{m['border']['position']}位と勝点で並んでいて、{goal}はすぐそこよ。" if not diff else
                 f"{goal}の{m['border']['position']}位まで、勝点{diff}よ。"+('1試合勝てば3増えるから、すぐに追いつける差なの。' if diff <= 3 else '1試合勝っても、まだ届かない差なの。'))
    else:
        ask = f"{m['name']}のチームは、{goal}にいるのだ！"
        said = f"{m['name']}の{m['club']}は今{m['position']}位。でも、{m['border']['position']}位"
        said += 'と勝点で並んでいるの。' if not diff else f'との差は勝点{diff}しかないの。'
    if m['code'] == 'CL':
        said = said.replace('1試合勝てば3増えるから、すぐに追いつける差なの。', '').replace(f'並んでいて、{goal}はすぐそこよ。', '並んでいるの。')+CL_RULE.get(m['label'], '')
    return panel(m, ask, said, 'ladder', name=m['name'], club=m['club'], label=goal, line=m['line'], side=m['side'], diff=diff,
                 rows=m['rows'], skipped=m['skipped'], day=stamp(m), border=m['border']['club'], position=m['position'])


def journey(m):
    if not m['path']:
        return None
    past, now = m['path'][:-1], m['position']
    far = max(past, key=lambda p: (abs(p['rank']-now), -p['month']))
    gap = far['rank']-now
    if gap >= MOVE:
        said = f"{far['month']}月の終わりは{far['rank']}位だったの。そこから順位を{gap}つ上げてきたのよ。"
    elif gap <= -MOVE:
        said = f"{far['month']}月の終わりは{far['rank']}位だったの。そこから順位を{-gap}つ下げているわ。"
    else:
        ranks = [p['rank'] for p in m['path']]
        said = (f"月末の順位は、{min(ranks)}位から{max(ranks)}位の間。大きくは動いていないの。" if min(ranks) != max(ranks)
                else f"月末の順位は、ずっと{now}位のままなの。")
        far = None
    return panel(m, 'ここまでは、どんな道のりだったのだ？', said, 'path', path=m['path'], clubs=m['clubs'], club=m['club'],
                 mark=far and far['month'])


def coming(m):
    n = m['next']
    if not n:
        return None
    where = 'ホーム' if n['home'] else 'アウェイ'
    hour, minute = map(int, n['time'].split(':')) if n['time'] else (0, 0)
    clock = f'の{hour}時'+(f'{minute}分' if minute else '') if n['time'] else ''
    if m.get('left', 0) > 0:
        ask, head = '試合はまだ残っているのだ？', f"あと{m['left']}試合よ。次は"
    else:
        ask, head = '次の試合が大事になるのだ！', 'リーグ戦の次は'
    return panel(m, ask,
                 f"{head}{n['month']}月{n['day']}日{clock}。{where}で{n['position']}位の{n['name']}と戦うの。勝てば勝点は{m['points']+3}になるわ。",
                 'coming', rival=n['name'], month=n['month'], day=n['day'], time=n['time'], where=where, position=n['position'], win=m['points']+3,
                 **(dict(cup=True) if m['code'] == 'CL' else {}))


def neighbors(m):
    rows = m['others']
    told = [o for o in rows if not o['out']][:2]
    if not told:
        return None
    said = '、'.join(f"{o['names'][0]}{'たち' if len(o['names']) > 1 else ''}の{o['club']}は{o['position']}位" for o in told)+'よ。'
    mine = dict(club=m['club'], position=m['position'], names=[m['name']], out=False)
    keep = sorted([mine, *told, *[o for o in rows if o not in told]][:5], key=lambda o: o['position'])
    return panel(m, 'ほかの日本人選手のチームも気になるのだ。', said, 'neighbors',
                 rows=[dict(club=o['club'], position=o['position'], out=o['out'], mine=o is mine,
                            names='・'.join(o['names'][:2])+(f"ら{len(o['names'])}人" if len(o['names']) > 2 else '')) for o in keep])


def vote(m):
    keep = m['side'] == 'inside'
    said = f"{m['club']}は{zone(m)}{'を守れる' if keep else 'に入れる'}かしら。予想をコメントで教えてね。"
    return panel(m, 'この先が楽しみなのだ！', said, 'forecast', guess=f"{m['club']}は{zone(m)}{'を守れる？' if keep else 'に入れる？'}",
                 options=['守れる', '落ちてしまう'] if keep else ['入れる', '届かない'])


def narration(m):
    first, last = opening(m), vote(m)
    way, match, rest = journey(m), coming(m), neighbors(m)
    title = f"{m['league']} 順位争い｜{m['name']}の{m['club']}は{m['text']}"
    names = [m['club'], m['border']['club'], *[r['club'] for r in m['rows']], *[o['club'] for o in m['others']], *([m['next']['name']] if m['next'] else [])]
    used = {n: dict(team_en=n, name_jp=n, abbr='', primary=None, secondary=None, league=m['league']) for n in dict.fromkeys(names)}
    # 尺が足りる範囲で見せる。先に落とすのは、ほかの選手のチーム。
    for middle in ([way, match, rest], [way, match], [way], []):
        panels = [p for p in (first, *middle, last) if p]
        doc = short_common.prepare(dict(
            program=PROGRAM, date_jst=m['date'], topic=TOPIC, title=f'{title} #Shorts',
            segments=cast_looks.dress(shared.dialogue_segments(TOPIC, panels, None, reactions=())),
            topic_summary=m, clubs=used, # CLは見出しが長く、クラブの札が2つ並ぶと「順位争い」が隠れる。
            screen_title=m['league'] if m['code'] == 'CL' else f"{m['league']}　順位争い", outro_cta=OUTRO_CTA,
            credit=f"音声: VOICEVOX:ずんだもん・四国めたん　出典: {m['source']}",
            duration_budget=dict(limit=shared.LIMIT, grace=0),
            sanity_materials=[dict(source=m['source'], sport='soccer', facts=m,
                                   note='月末の順位は、その月の終わりまでの試合結果から計算した値。今の勝点・試合数が全クラブで順位表と一致することを確かめた。勝ちは勝点3。')]))
        if shared.estimate(doc) <= shared.LIMIT:
            return shared.tone_gate(doc)
    raise shared.Unavailable('原稿が制限時間を超えます')


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'])) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['順位争いの原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact='順位と勝点', value=s['meta']['scene'], source=doc['topic_summary']['source'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def metadata(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    m = doc['topic_summary']
    lines = [f"{m['position']}位 {m['club']}（{m['name']}）勝点{m['points']}　{m['text']}"]
    lines += [f"{o['position']}位 {o['club']}（{'・'.join(o['names'])}）勝点{o['points']}" for o in m['others']]
    year, month, day = map(int, m['date'].split('-'))
    body = '\n\n'.join([doc['title'].removesuffix(' #Shorts'), f'{year}年{month}月{day}日時点の順位', '\n'.join(lines), f"出典: {m['source']}",
                        '音声: VOICEVOX:ずんだもん・四国めたん\n立ち絵: 坂本アヒル', ' '.join('#'+t for t in (m['league'].replace('・', ''), 'サッカー', 'Shorts'))])
    tags = dict.fromkeys([m['name'], m['club'], m['league'], *[o['names'][0] for o in m['others'][:4]], '順位表', '欧州サッカー', 'サッカー', 'コレスポ', 'Shorts'])
    return dict(snippet=dict(title=doc['title'], description=body, tags=list(tags), categoryId='17', defaultLanguage='ja', defaultAudioLanguage='ja'))
