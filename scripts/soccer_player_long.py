"""長編「選手1人の深掘り」（横長・約4分）。1本で1つの問いに答える掛け合い（本人の指示 12/22・12/24）。

数字は data/soccer_player_long.json（ESPN の試合ごとの記録を全試合ぶん足した物）だけ。文は材料から作る定型で、生成APIは使わない。

  python scripts/soccer_player_long.py --key suzuki-yuito-2026            # 台本と説明欄を作る
  python scripts/soccer_player_long.py --key <鍵> --collect --player "Yuito Suzuki" --club フライブルク --memo "..."
                                                                       # 材料を集め直す（ネットを使う）
"""
import argparse
import copy
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path

import cast_looks
import soccer_weekly_long as weekly

ROOT = Path(__file__).resolve().parents[1]
JST = timezone(timedelta(hours=9))
DATA = ROOT/'data/soccer_player_long.json'
KIND = 'soccer_player_long'
SWITCH = 'COLLESPO_SOCCER_PLAYER_LONG'
LEAGUE = 'ger.1'
LEAST = 20          # この本数以上打った選手の中で決定率を比べる（分析ショートと同じ）
load, save = weekly.load, weekly.save


def percent(part, whole):
    return round(100*part/whole, 1)


# ---------------------------------------------------------------- 材料を集める
def gather(player, club, league=LEAGUE, memo=(), today=None, rich=False):
    """ESPN から今季の全試合を足して材料にする。club は画面に出す短いクラブ名、player は ESPN の英語名。"""
    import soccer_shots_data as data
    import soccer_shots_story as story
    today = today or datetime.now(JST).date()
    last, summaries = data.collect(league, today, lambda rows: (list(rows),))
    names = data.japanese_names()
    events = []
    year, month = today.year, today.month
    for _ in range(3):      # 次の試合は、今月から3か月先まで探す
        events += data.get(f'{data.API}{league}/scoreboard?dates={year}{month:02d}&limit=400').get('events', [])
        year, month = (year+1, 1) if month == 12 else (year, month+1)
    return assemble(data.LEAGUES[league], summaries, events, player, names, club, last, story.label, memo, today, rich)


def penalties(summaries):
    """選手ごとのPKの本数と得点。"""
    import soccer_shots_data as data
    found = {}
    for summary in summaries:
        here = {}
        for row in summary['commentary']:
            play = row.get('play') or {}
            made = data.shot(play)
            if made and ((play.get('type') or {}).get('type') or '').startswith('penalty'):
                here[made['id']] = made
        for made in here.values():
            shots, goals = found.get(made['who'], (0, 0))
            found[made['who']] = (shots+1, goals+int(made['goal']))
    return found


def assemble(league_name, summaries, events, player, names, club, day, label, memo, today, rich=False):
    import soccer_shots_data as data
    import soccer_shots_story as story
    players, _ = data.totals(summaries)
    rows = [dict(name=p['name'], club=label(p['club']), games=p['games'], shots=p['shots'],
                 on_target=p['on_target'], goals=p['goals']) for p in players]
    mine = next(p for p in rows if p['name'] == player)
    # 決定率の順位はPKを除いて決める。公式と ESPN はシュートの数え方が違い、PKを含めると1位と2位が入れ替わる（12/24 鈴木唯人とエンクンク）。
    spot = penalties(summaries)
    open_play = [dict(p, shots=p['shots']-spot.get(p['name'], (0, 0))[0], goals=p['goals']-spot.get(p['name'], (0, 0))[1]) for p in rows]
    own_play = next(p for p in open_play if p['name'] == player)

    def jp(name):
        if name not in names:
            raise ValueError('比べる選手の日本語名がありません（soccer_shots_data.NAMES に足す）: '+name)
        return names[name]

    def public(p):
        return dict(p, name=jp(p['name']))
    many = sorted((p for p in open_play if p['shots'] >= LEAST), key=lambda p: (-p['goals']/p['shots'], p['name']))
    scorers = sorted(rows, key=lambda p: (-p['goals'], p['shots'], p['name']))[:3]
    league = dict(shots=0, goals=0, on_target=0, inside_shots=0, inside_goals=0)
    games, points, matches, faced = [], [], [], {}
    for summary in summaries:
        one = summary['header']['competitions'][0]
        when = datetime.fromisoformat(one['date'].replace('Z', '+00:00')).astimezone(JST)
        sides = {t['team']['id']: dict(club=label(t['team']['displayName']), goals=int(t['score']),
                                       home=t.get('homeAway') == 'home') for t in one['competitors']}
        games.append(dict(day=when.date().isoformat(), sides=list(sides.values())))
        team_of = {r['athlete']['displayName']: label(t['team']['displayName'])
                   for t in summary['rosters'] for r in t.get('roster', [])}
        made = {}
        for row in summary['commentary']:
            shot = data.shot(row.get('play') or {})
            if shot:
                made[shot['id']] = shot
        inside_faced = {s['club']: 0 for s in sides.values()}
        for shot in made.values():
            league['shots'] += 1
            league['goals'] += shot['goal']
            league['on_target'] += shot['on']
            league['inside_shots'] += shot['inside']
            league['inside_goals'] += shot['inside'] and shot['goal']
            if shot['inside']:
                other = next(c for c in inside_faced if c != team_of[shot['who']])
                inside_faced[other] += 1
        for name, count in inside_faced.items():
            faced.setdefault(name, []).append(count)
        if club not in inside_faced:
            continue
        me, rival = sorted(sides.values(), key=lambda s: s['club'] != club)
        entry = next((r for t in summary['rosters'] if label(t['team']['displayName']) == club
                      for r in t.get('roster', []) if r['athlete']['displayName'] == player), None)
        stats = {s['name']: int(s.get('value') or 0) for s in (entry or {}).get('stats', [])}
        own = [s for s in made.values() if s['who'] == player]
        points += [dict({k: s[k] for k in ('x', 'y', 'goal', 'on', 'inside')},
                        **(dict(day=when.date().isoformat(), rival=rival['club']) if rich else {})) for s in own]
        matches.append(dict(day=when.date().isoformat(), rival=rival['club'], home=me['home'], scored=me['goals'],
                            against=rival['goals'], played=bool(stats.get('appearances')),
                            start=bool(entry and entry.get('starter') and stats.get('appearances')),
                            shots=len(own), goals=stats.get('totalGoals', 0), inside=sum(s['inside'] for s in own)))
    table = story.standings(games)
    upcoming = []
    for event in events:
        if event['status']['type'].get('completed'):
            continue
        comp = event['competitions'][0]
        clubs = {label(t['team']['displayName']): t.get('homeAway') == 'home' for t in comp['competitors']}
        if club in clubs:
            when = datetime.fromisoformat(event['date'].replace('Z', '+00:00')).astimezone(JST)
            upcoming.append((when, clubs, comp.get('timeValid', True)))
    if not upcoming:
        raise ValueError('次の試合が見つかりません')
    when, clubs, known = min(upcoming, key=lambda r: r[0])
    rival = next(c for c in clubs if c != club)
    allowed = {name: round(sum(v)/len(v), 2) for name, v in faced.items()}
    nxt = dict(day=when.date().isoformat(), time=when.strftime('%H:%M') if known else '', rival=rival, home=clubs[club],
               place=table[rival]['place'], points=table[rival]['points'], inside_faced=allowed[rival],
               inside_faced_rank=1+sum(v > allowed[rival] for v in allowed.values()))
    matches.sort(key=lambda m: m['day'])
    extra = {}
    if rich:      # 打った順に流す場面と、全員を並べる場面の材料（12/24 本人「面白い要素か、見応え要素」の試し）
        points.sort(key=lambda s: s['day'])
        extra = dict(field=sorted([p['shots'], p['goals']] for p in rows if p['shots'] >= LEAST))
    return dict(checked_on=today.isoformat(), source='ESPN', league=league_name, day=day, season_games=len(summaries),
                teams=len(table), name=jp(player), club=club, memo=list(memo), least=LEAST, among=len(many),
                rank=1+sum(p['goals']/p['shots'] > own_play['goals']/own_play['shots'] for p in many),
                penalties=dict(zip(('shots', 'goals'), spot.get(player, (0, 0)))),
                shots_rank=1+sum(p['shots'] > mine['shots'] for p in rows),
                games=mine['games'], shots=mine['shots'], on_target=mine['on_target'], goals=mine['goals'], points=points,
                league_totals=league, top=[public(p) for p in many[:3]], scorers=[public(p) for p in scorers],
                matches=matches, place=table[club]['place'], next=nxt, **extra)


# ---------------------------------------------------------------- 別の組み立ての回（材料の view で選ぶ）
VIEWS = dict(ueda='soccer_ueda_long', keeper='soccer_keeper_long', year='soccer_year_long')


def keeper(m):
    """keeper（キーパー1人）と year（1年の日本人ゴール）は、台本と検査が別のファイルにある。"""
    return __import__(VIEWS[m['view']]) if m.get('view') in VIEWS else None


class Script:
    """画面の札と台詞を積む入れ物。"""
    def __init__(self):
        self.panels, self.segments, self.chapters = {}, [], [dict(id='opening', title='今回の問い')]

    @staticmethod
    def note(kind, text):
        return dict(kind=kind, text=text) if text else None

    @staticmethod
    def day(day):
        return day_label(day)

    @staticmethod
    def clock(value):
        return clock_words(value)

    def card(self, key, chapter, heading, rows, atomic=(), /, **v2):
        self.panels[key] = dict(type='soccer_weekly', heading=heading, rows=rows, atomic=list(dict.fromkeys(a for a in atomic if a)), v2=v2)
        return key, chapter

    def _say(self, who, text, ref):
        from metan_tone import fix
        self.segments.append(dict(kind='talk', speaker=who, text=fix(text) if who == 2 else text, panel=ref[0], chapter=ref[1],
                                  meta=dict(who='ずんだもん' if who == 3 else 'めたん')))

    def z(self, text, ref):
        self._say(3, text, ref)

    def t(self, text, ref):
        self._say(2, text, ref)

    def outro(self, ref):
        import review_render_v3
        self.t(review_render_v3.INSEASON_OUTRO_TEXT, ref)

    def chapter(self, ident, label):
        self.chapters.append(dict(id=ident, title=label))
        return ident

    def document(self, m, top):
        def call(kind, panel):
            return [dict(kind=kind, text='コレスポ', speaker=who, panel=panel, meta=dict(who=person)) for who, person in ((3, 'ずんだもん'), (2, 'めたん'))]
        weekly.set_grounds(self.panels, self.segments)
        weekly.check_public_names(title(m)+' '+' '.join(s['text'] for s in self.segments)+' '+' '.join(p['heading']+' '+' '.join(p['rows']) for p in self.panels.values()))
        segments = cast_looks.dress(call('intro', 'opening')+self.segments+call('outro', 'closing'), short=False)
        return dict(kind=KIND, label=m['day'], top=top, title=title(m), cover=cover(m), chapters=self.chapters, panels=self.panels, segments=segments,
                    soccer_player_long_material=m, sanity_materials=[dict(source='soccer_player_long_material', sport='soccer', date_jst=m['day'], facts=m)])


# ---------------------------------------------------------------- 材料の検査
def validate_material(m):
    if keeper(m) and m['view'] != 'ueda':
        return keeper(m).validate_material(m)
    """材料の数字どうしが合うこと。合わなければ台本を作らない。"""
    def need(ok, what):
        if not ok:
            raise ValueError('選手の材料の数字が合いません: '+what)
    points, matches, league = m['points'], m['matches'], m['league_totals']
    need(len(points) == m['shots'] == sum(g['shots'] for g in matches), 'シュートの本数')
    need(sum(p['goal'] for p in points) == m['goals'] == sum(g['goals'] for g in matches), '得点')
    need(sum(p['on'] for p in points) == m['on_target'], '枠内の本数')
    need(sum(p['inside'] for p in points) == sum(g['inside'] for g in matches), 'エリアの中の本数')
    need(sum(g['played'] for g in matches) == m['games'], '出場した試合の数')
    need(all(g['goals'] <= g['scored'] and g['shots'] >= g['goals'] and (g['played'] or not g['shots']) for g in matches), '試合ごとの得点')
    need([g['day'] for g in matches] == sorted(g['day'] for g in matches) and matches[-1]['day'] <= m['day'], '試合の日付')
    need(m['goals'] <= m['on_target'] <= m['shots'], '得点・枠内・本数の大小')
    need(league['inside_goals'] <= league['goals'] <= league['on_target'] <= league['shots']
         and league['inside_goals'] <= league['inside_shots'] <= league['shots']
         and m['shots'] <= league['shots'] and m['goals'] <= league['goals'], 'リーグの合計')
    rates = [p['goals']/p['shots'] for p in m['top']]
    need(rates == sorted(rates, reverse=True) and all(p['shots'] >= m['least'] for p in m['top']), '決定率の順')
    goals = [p['goals'] for p in m['scorers']]
    need(goals == sorted(goals, reverse=True), '得点の順')
    need(1 <= m['rank'] <= m['among'], '順位')
    if m['rank'] <= len(m['top']):
        row = m['top'][m['rank']-1]
        spot = m['penalties']
        need((row['name'], row['shots'], row['goals']) == (m['name'], m['shots']-spot['shots'], m['goals']-spot['goals']), '決定率の順位と本人の数字')
    need(m['next']['day'] > m['day'] and 1 <= m['next']['place'] <= m['teams'] and 1 <= m['place'] <= m['teams'], '次の試合')
    # この回の問い「少ないシュートで決められるのはなぜか」が成り立つ材料に限る。
    if 'field' in m:
        need(m['field'].count([m['shots'], m['goals']]) >= 1 and len(m['field']) >= m['among'], '全員の点')
        need([p['day'] for p in m['points']] == sorted(p['day'] for p in m['points']), 'シュートの順番')
        need(all(sum(p['day'] == g['day'] for p in m['points']) == g['shots']
                 and sum(p['day'] == g['day'] and p['goal'] for p in m['points']) == g['goals'] for g in m['matches']), '試合ごとのシュート')
    if m.get('view') == 'ueda':
        return keeper(m).validate_material(m)
    if not (m['shots'] >= m['least'] and m['rank'] <= 3 and m['shots_rank'] > 10
            and percent(m['goals'], m['shots']) > percent(league['goals'], league['shots'])
            and m['scorers'][0]['name'] != m['name'] and m['scorers'][0]['goals'] > m['goals']):
        raise ValueError('「少ないシュートで決められる」の問いに合う材料ではありません')


def facts(m):
    """台本と画面で使う、材料から計算した数字。"""
    league = m['league_totals']
    inside = sum(p['inside'] for p in m['points'])
    inside_goals = sum(p['inside'] and p['goal'] for p in m['points'])
    average = percent(league['goals'], league['shots'])
    expected = m['shots']*league['goals']/league['shots']
    outer_shots = league['shots']-league['inside_shots']
    outer_goals = league['goals']-league['inside_goals']
    scored = [g for g in m['matches'] if g['goals']]
    return dict(rate=percent(m['goals'], m['shots']), average=average, inside=inside, outside=m['shots']-inside,
                inside_goals=inside_goals, inside_share=percent(inside, m['shots']),
                league_share=percent(league['inside_shots'], league['shots']),
                per_inner=round(league['inside_shots']/league['inside_goals'], 1),
                per_outer=round(outer_shots/outer_goals, 1), per_mine=round(inside/inside_goals, 1),
                # 同じ場所から、リーグの平均どおりに決めた時の得点。場所の良さだけで、どこまで説明できるか。
                placed=round(inside*league['inside_goals']/league['inside_shots']+(m['shots']-inside)*outer_goals/outer_shots, 1),
                on_share=percent(m['on_target'], m['shots']), league_on_share=percent(league['on_target'], league['shots']),
                expected=round(expected, 1), low=math.floor(expected), high=math.ceil(expected),
                fewer=percent(m['goals']-2, m['shots']), on_rate=percent(m['goals'], m['on_target']),
                league_on=percent(league['goals'], league['on_target']), scored=scored,
                win=sum(g['scored'] > g['against'] for g in scored), draw=sum(g['scored'] == g['against'] for g in scored),
                loss=sum(g['scored'] < g['against'] for g in scored),
                best=max(scored, key=lambda g: (g['goals'], g['day'])), starts=sum(g['start'] for g in m['matches']),
                per_game=round(inside/m['games'], 1))


# ---------------------------------------------------------------- 題と説明
def day_label(day):
    d = date.fromisoformat(day)
    return f'{d.month}月{d.day}日'


def clock_words(value):
    if not value:
        return ''
    hour, minute = map(int, value.split(':'))
    return f'の{hour}時'+(f'{minute}分' if minute else '')


def title(m):
    if keeper(m):
        text = keeper(m).title(m)
        weekly.check_public_names(text)
        return text
    text = f"{m['name']}はなぜ少ないシュートで決められるのか {m['shots']}本で{m['goals']}得点の決定率{facts(m)['rate']}%"
    weekly.check_public_names(text)
    return text


def cover(m):
    if keeper(m):
        return keeper(m).cover(m)
    return dict(sport='soccer', tag='欧州サッカー', period='', head=['少ない本数で', 'なぜ決まる'],
                sub=f"{m['name']}　決定率{facts(m)['rate']}%", mood='指さし')


def description(m, chapters=None):
    if keeper(m):
        first, rest = keeper(m).description_lines(m)
        return '\n'.join([title(m), '', first, '', *(chapters+[''] if chapters else []), *rest, '出典：ESPN https://www.espn.com/soccer/',
                          '音声：VOICEVOX ずんだもん / 四国めたん', '立ち絵: 坂本アヒル', '#欧州サッカー #'+m['name']])
    f = facts(m)
    lines = [title(m), '',
             f"{m['name']}（{m['club']}）の今季のシュート{m['shots']}本を、1本ずつの記録で調べます。", '']
    if chapters:
        lines += chapters+['']
    lines += [f"集計の範囲：今季の{m['league']}のリーグ戦{m['season_games']}試合（{day_label(m['day'])}の試合まで）。カップ戦と欧州の大会は含みません。",
              f"決定率は得点÷シュート。順位はPKを除いて計算した、シュート{m['least']}本以上の{m['among']}人の中の順位です。",
              f"リーグ平均{f['average']}%と、エリアの中・外の数字はPKを含みます。オウンゴールは含みません。",
              'シュートの本数は ESPN の集計です。リーグの公式サイトとは数え方が違い、選手によって数本ずれます。',
              '出典：ESPN https://www.espn.com/soccer/',
              '音声：VOICEVOX ずんだもん / 四国めたん',
              '立ち絵: 坂本アヒル', '#欧州サッカー #'+m['name']]
    return '\n'.join(lines)


# ---------------------------------------------------------------- 台本
def dialogue(m):
    validate_material(m)
    if keeper(m):
        script = Script()
        return script.document(m, keeper(m).dialogue(m, script))
    import review_render_v3
    from metan_tone import fix
    f = facts(m)
    name, club, nxt, league = m['name'], m['club'], m['next'], m['league']
    surname = name.split('・')[-1]
    leader = m['scorers'][0]
    panels, segments = {}, []
    chapters = [dict(id='opening', title='今回の問い')]
    memo = list(m.get('memo') or [])

    def note(kind, text):
        return dict(kind=kind, text=text) if text else None

    def card(key, chapter, heading, rows, atomic=(), /, **v2):
        panels[key] = dict(type='soccer_weekly', heading=heading, rows=rows,
                           atomic=list(dict.fromkeys(a for a in atomic if a)), v2=v2)
        return key, chapter

    def say(who, text, ref):
        segments.append(dict(kind='talk', speaker=who, text=fix(text) if who == 2 else text, panel=ref[0], chapter=ref[1],
                             meta=dict(who='ずんだもん' if who == 3 else 'めたん')))

    def z(text, ref):
        say(3, text, ref)

    def t(text, ref):
        say(2, text, ref)

    def call(kind, panel):
        return [dict(kind=kind, text='コレスポ', speaker=who, panel=panel, meta=dict(who=person))
                for who, person in ((3, 'ずんだもん'), (2, 'めたん'))]

    def chapter(ident, label):
        chapters.append(dict(id=ident, title=label))
        return ident

    # 1. 始まり
    ref = card('opening', 'opening', f"{name}の決定率",
               [f"シュート{m['shots']}本で{m['goals']}得点", f"決定率{f['rate']}%（PKを除くと{m['least']}本以上の{m['among']}人で{m['rank']}位）",
                f"{league}の平均は{f['average']}%"], [name, club], layout='week_hook',
               tiles=[dict(label='今季のシュート', value=m['shots'], unit='本'), dict(label='今季の得点', value=m['goals'], unit='点')],
               rows=[[f"決定率 {f['rate']}%", f"PKを除くと{m['among']}人で{m['rank']}位（{m['least']}本以上）", club],
                     [f"リーグ平均 {f['average']}%", '全選手の得点÷シュート', ''],
                     [name, f"{club}　{m['games']}試合に出場", club]],
               club=club, aside=note('投稿者メモ', memo[0] if memo else ''))
    z(f'{name}のゴール、今季はずっと気になっていたのだ！', ref)
    t(f"今季の{league}で{m['shots']}本打って、{m['goals']}得点。決定率は{f['rate']}%よ。", ref)
    t(f"PKを除くと、シュートを{m['least']}本以上打った{m['among']}人の中で、{m['rank']}番目に高いの。"
      if m['rank'] > 1 else f"PKを除くと、シュートを{m['least']}本以上打った{m['among']}人の中で、いちばん高いの。", ref)
    z('たくさん打つ選手という感じではないのに、不思議なのだ。どうしてそんなに決まるのだ？', ref)
    t(f"実際、本数はリーグで{m['shots_rank']}番目なの。今日は、少ないシュートで決められる理由を、数字で順番に見ていくわ。", ref)
    ref = card('ahead', 'opening', 'このあと分かること', ['どこから打っているのか', 'ほかの点取り屋との違い', 'この決定率は続くのか'], [],
               layout='week_teaser', title='このあと分かること',
               rows=['どこから打っているのか', 'ほかの点取り屋との違い', 'この決定率は続くのか'], club=club,
               aside=note('集計の範囲', f"今季のリーグ戦{m['season_games']}試合。{day_label(m['day'])}の試合まで。本数はESPNの集計です。"))
    t('このあと分かるのは3つ。どこから打っているのか、点取り屋と何が違うのか、そしてこの率が続くのかよ。', ref)

    # 1本ずつの再生（打った順）
    rich = 'field' in m
    if rich:
        part = chapter('replay', f"{m['shots']}本を再生")
        ref = card('replay', part, f"今季の{m['shots']}本を打った順に", [f"{m['shots']}本で{m['goals']}得点", f"平均の選手なら約{f['expected']}点"],
                   [name, club], layout='week_replay', title=f"今季の{m['shots']}本を打った順に", pause=1.8, name=surname, goals=m['goals'], average=f['average'],
                   points=[dict(p, label=f"{date.fromisoformat(p['day']).month}/{date.fromisoformat(p['day']).day}") for p in m['points']], club=club,
                   aside=note('図の見方', '光る線は、得点になった印です。実際のボールの軌道ではありません。'))
        first = next(g for g in m['matches'] if g['shots'])
        t(f"では、今季の{m['shots']}本を、打った順に流すわ。光ったら得点よ。", ref)
        if first['goals'] == first['shots'] and first['goals'] > 1:
            z('えっ、いきなり全部入ったのだ！', ref)
            t(f"そうなの。最初の{first['rival']}戦は、{first['shots']}本打って{first['goals']}得点。そのあとは、外れる日もあるわ。", ref)
        else:
            z('どんどん打っていくのだ。', ref)
            t(f"最初に打ったのは{first['rival']}戦ね。左の2本の棒も見ていて。", ref)
        z('左の「平均の選手」を、どんどん引きはなしていくのだ！', ref)
        t(f"平均の選手が同じ{m['shots']}本を打つと、約{f['expected']}点。{name}は{m['goals']}点よ。", ref)

    # 2. どこから打っているか
    part = chapter('place', 'どこから打つ')
    shot_rows = [f"エリアの中{f['inside']}本、外{f['outside']}本", f"得点{m['goals']}本のうちエリアの中{f['inside_goals']}本"]
    mapping = dict(layout='week_shotmap', title=f"{name}のシュート{m['shots']}本", points=m['points'], club=club)
    if not rich:
     ref = card('map_ask', part, mapping['title'], [f"今季のシュート{m['shots']}本の場所"], [name], reveal=False, **mapping,
               aside=note('図の見方', '丸1つがシュート1本。右がねらうゴールです。'))
     z('まずは打っている場所が気になるのだ。ゴールのすぐ近くばかりなのかな？', ref)
     t(f"これが今季の{m['shots']}本の場所よ。右にゴールがある、ピッチの半分の図ね。丸1つがシュート1本なの。", ref)
    ref = card('map', part, mapping['title'], shot_rows, [name], reveal=True, **({} if rich else dict(before='map_ask')), **mapping,
               aside=note('投稿者メモ', memo[1] if len(memo) > 1 else ''))
    t(('その場所をまとめるわ。' if rich else '色を付けるわ。')+f"{m['shots']}本のうち{f['inside']}本が、ペナルティエリアの中からよ。", ref)
    if f['inside_goals'] == m['goals']:
        t(f"そして{m['goals']}得点は、全部エリアの中から決めているの。外から打った{f['outside']}本は、入っていないわ。", ref)
        z('遠くから打って決めたゴールは、まだ無いのだ。', ref)
    else:
        t(f"{m['goals']}得点のうち、エリアの中からは{f['inside_goals']}点よ。", ref)
        z('得点も、ほとんどがゴールの近くなのだ。', ref)
    share = '高い' if f['inside_share'] > f['league_share']+3 else '低い' if f['inside_share'] < f['league_share']-3 else 'あまり変わらない'
    ref = card('rates', part, 'リーグ全体と比べる',
               [f"エリアの中の割合　{name}{f['inside_share']}%、リーグ{f['league_share']}%",
                f"1点に要る本数　リーグの中{f['per_inner']}本、外{f['per_outer']}本",
                f"{name}はエリアの中で{f['per_mine']}本に1点"], [name], layout='week_rates', title='リーグ全体と比べる',
               groups=[dict(head='シュートのうち、エリアの中の割合',
                            rows=[dict(name=name, value=f['inside_share'], text=f"{f['inside_share']}%", on=True),
                                  dict(name='リーグ全体', value=f['league_share'], text=f"{f['league_share']}%", on=False)]),
                       dict(head='1点が入るまでの本数（短いほど決まりやすい）',
                            rows=[dict(name='リーグのエリアの中', value=f['per_inner'], text=f"{f['per_inner']}本", on=False),
                                  dict(name='リーグのエリアの外', value=f['per_outer'], text=f"{f['per_outer']}本", on=False),
                                  dict(name=f'{surname}のエリアの中', value=f['per_mine'], text=f"{f['per_mine']}本", on=True)])],
               club=club, aside=note('言葉の説明', 'ペナルティエリアは、ゴール前の大きな四角。PKもここに入ります。'))
    z('でも、ほかの選手だってゴールの近くから打っていると思うのだ。', ref)
    t(f"そこで比べるわ。リーグ全体では、シュートのうちエリアの中は{f['league_share']}%。"
      f"{name}は{f['inside_share']}%だから、中で打つ割合が{share}の。" if share != 'あまり変わらない' else
      f"そこで比べるわ。エリアの中の割合は、{name}が{f['inside_share']}%、リーグ全体が{f['league_share']}%。あまり変わらないの。", ref)
    t(f"リーグ全体で1点が入るまでの本数は、エリアの中なら{f['per_inner']}本。外からだと{f['per_outer']}本もかかるわ。", ref)
    z('打つ場所が違うだけで、こんなに入りやすさが変わるのだ！', ref)
    if f['per_mine'] < f['per_inner']:
        t(f"でも、場所だけでは足りないの。同じ場所から平均どおりに決めても、{m['shots']}本で約{f['placed']}点。{name}は{m['goals']}点よ。", ref)
        z('打つ場所のほかにも、理由があるのだ？', ref)
    else:
        t(f"{name}のエリアの中は、{f['per_mine']}本に1点。中どうしで比べると、リーグ全体より多くかかっているわ。", ref)

    # 3. ほかの点取り屋との比べ
    part = chapter('compare', '点取り屋と比べる')
    on_better, in_better = f['on_share'] > f['league_on_share'], f['on_rate'] > f['league_on']
    answer = leader['shots']
    step = max(4, round(answer*.35))
    options = [answer+(k-answer % 3)*step for k in range(3)]
    question = f"{leader['name']}の{leader['goals']}得点。シュートは何本？"
    ref = card('choice', part, question, [f'{v}本' for v in options], [leader['name']], layout='week_choice',
               title=f"{leader['goals']}得点を取るのに、何本打った？", sub=f"得点1位　{leader['name']}（{leader['club']}）",
               options=[str(v) for v in options], unit='本', club=club,
               aside=note('ヒント', f"{name}は{m['shots']}本で{m['goals']}得点です。"))
    t(f"ここで問題よ。今季いちばん点を取っているのは、{leader['name']}の{leader['goals']}得点。シュートは何本打ったと思う？", ref)
    low = min(options)
    z('点の取り方がうまい人なら、きっと少ないのだ。いちばん少ない数字を選ぶのだ！' if low != answer
      else 'きっとたくさん打っているのだ。いちばん多い数字を選ぶのだ！', ref)
    shown = m['scorers']+[dict(name=name, club=club, games=m['games'], shots=m['shots'], on_target=m['on_target'], goals=m['goals'])]
    ref = card('scorers', part, '得点の多い3人と比べる',
               [f"{p['name']} / {p['shots']}本（枠内{p['on_target']}本、{p['goals']}得点）" for p in shown],
               [v for p in shown for v in (p['name'], p['club'])], layout='week_bars', title=f'得点の多い3人と{name}', unit='本',
               note='今季のリーグ戦。並びは得点の多い順で、いちばん下が'+name+'。',
               rows=[dict(name=p['name'], club=p['club'], value=p['shots'], target=p['on_target'], goals=p['goals'],
                          note=f"{p['club']}　{p['games']}試合", on=p['name'] == name) for p in shown], club=club,
               aside=note('補足', '枠内は、ゴールの枠に飛んだシュートの数。キーパーが止めた分も入ります。'))
    t(f"{'残念。' if low != answer else ''}答えは{answer}本よ。"
      + (f"{name}の{m['shots']}本の、倍以上も打っているの。" if answer >= 2*m['shots'] else f"{name}の{m['shots']}本より、ずっと多いの。"), ref)
    t('得点の多い順に並べると、'+'、'.join(f"{p['name']}が{p['shots']}本で{p['goals']}得点" for p in m['scorers'])+'ね。', ref)
    z(f'ほかの選手は棒がとても長いのだ。{name}の棒だけ、ぐっと短いのだ。', ref)
    t(f"そう。{name}は{m['shots']}本で{m['goals']}得点。本数ではなく、決める割合の高さで点を取っているの。", ref)
    leader_rate = percent(leader['goals'], leader['shots'])
    t(f"{leader['name']}の決定率も{leader_rate}%と高いけれど、{name}の{f['rate']}%はそれより上よ。" if leader_rate < f['rate'] else
      f"{leader['name']}の決定率は{leader_rate}%。率でも本数でも、点を重ねているのね。", ref)
    if rich:
        crowd = m['field']
        high = 10*math.ceil(max(s for s, _ in crowd)/10)
        most = 5*math.ceil(max(g for _, g in crowd)/5)
        named = [dict(shots=p['shots'], goals=p['goals'], name=p['name'], side='rm') for p in m['scorers']]
        rest = list(crowd)
        for p in named+[dict(shots=m['shots'], goals=m['goals'])]:
            if [p['shots'], p['goals']] in rest:
                rest.remove([p['shots'], p['goals']])
        chart = dict(layout='week_field', title=f"シュート{m['least']}本以上の{len(crowd)}人", low=m['least'], high=high, most=most, average=f['average'], club=club,
                     players=[dict(shots=s, goals=g) for s, g in rest]+named+[dict(shots=m['shots'], goals=m['goals'], name=name, on=True)])
        rows = [f"{len(crowd)}人のシュートと得点", f"リーグの平均は{f['average']}%"]
        ref = card('field_ask', part, chart['title'], rows, [], reveal=False, **chart,
                   aside=note('図の見方', '丸1つが選手1人。斜めの線より上ほど、平均よりよく決めています。'))
        t(f"シュートを{m['least']}本以上打った{len(crowd)}人を、全員並べてみるわ。横がシュートの本数、縦が得点よ。", ref)
        z(f'{name}は、この中のどこにいるのだ？', ref)
        ref = card('field', part, chart['title'], rows, [name], reveal=True, before='field_ask', **chart,
                   aside=note('図の見方', '丸1つが選手1人。斜めの線より上ほど、平均よりよく決めています。'))
        near = [g for s, g in rest+[[p['shots'], p['goals']] for p in named] if s <= m['shots']]
        t('ここよ。'+(f"シュートが{m['shots']}本以下の中では、いちばん得点が多いの。" if not near or max(near) < m['goals'] else '平均の線より、ずっと上ね。'), ref)
        z('まわりの選手より、ひとりだけ高い所にいるのだ！', ref)
    ref = card('target', part, '枠に飛ぶ割合と、入る割合',
               [f"枠に飛ぶ割合　{name}{f['on_share']}%、リーグ{f['league_on_share']}%", f"枠に飛んで入る割合　{name}{f['on_rate']}%、リーグ{f['league_on']}%"],
               [name], layout='week_rates', title='枠に飛ぶ割合と、入る割合',
               groups=[dict(head=head, rows=[dict(name=name, value=mine, text=f'{mine}%', on=True), dict(name='リーグ全体', value=all_, text=f'{all_}%', on=False)])
                       for head, mine, all_ in (('シュートが枠に飛ぶ割合', f['on_share'], f['league_on_share']), ('枠に飛んだシュートが入る割合', f['on_rate'], f['league_on']))],
               club=club, aside=note('図の見方', f"枠に飛んだのは{m['shots']}本のうち{m['on_target']}本。そこから{m['goals']}点です。"))
    z('その割合の高さは、どこから来ているのだ？', ref)
    t(f"まず、枠に飛ぶ割合。{name}は{f['on_share']}%で、リーグ全体は{f['league_on_share']}%よ。", ref)
    t(f"そして枠に飛んだシュートが入る割合は、{f['on_rate']}%。リーグ全体では{f['league_on']}%なの。", ref)
    if on_better and in_better:
        z('枠にも飛ぶし、飛んだらよく入るのだ！', ref)
    elif on_better:
        z('枠に飛ばすのがうまいのだ！', ref)
    else:
        z('枠に飛んだ時に、そのまま入ることが多いのだ！', ref)

    # 4. いつ決めたか
    part = chapter('when', 'いつ決めた')
    scored, best = f['scored'], f['best']
    ref = card('matches', part, f"得点した{len(scored)}試合",
               [f"{day_label(g['day'])} {g['rival']} {g['scored']}-{g['against']} {g['goals']}得点" for g in scored],
               [name, *[g['rival'] for g in scored]], layout='week_matches', title=f"{club}の全{len(m['matches'])}試合と、{surname}の得点",
               name=surname, rows=[dict(date=f"{date.fromisoformat(g['day']).month}/{date.fromisoformat(g['day']).day}", rival=g['rival'],
                                        score=f"{g['scored']}-{g['against']}", goals=g['goals'], played=g['played']) for g in m['matches']],
               club=club, aside=note('チームの成績', f"{club}は今、{league}で{m['place']}位です。"))
    z('点を取った試合は、チームも勝てているのだ？', ref)
    record = f"{f['win']}勝"+(f"{f['draw']}分け" if f['draw'] else '')+(f"{f['loss']}敗" if f['loss'] else '')
    t(f"得点した試合は{len(scored)}つで、{record}。"+('負けた試合は無いわ。' if not f['loss'] else ''), ref)
    others = [g for g in scored if g is not best]
    if best['goals'] >= 2:
        t(f"日付で見ると、{day_label(best['day'])}の{best['rival']}戦で{best['goals']}得点。ほかは"
          + '、'.join(g['rival'] for g in others)+f"との試合で、{'1点ずつ' if all(g['goals'] == 1 for g in others) else '合わせて'+str(m['goals']-best['goals'])+'点'}よ。", ref)
        z(f"{best['rival']}戦の活躍が、とても大きいのだ。", ref)
        t(f"そこは大事なところね。{m['goals']}得点のうち{best['goals']}点が1試合に集まっているの。"
          f"その試合を除くと、得点は{m['goals']-best['goals']}点になるわ。", ref)
    else:
        t('決めたのは'+'、'.join(g['rival'] for g in scored)+'との試合よ。1試合に1点ずつなの。', ref)
        z('いろいろな試合で、少しずつ積み上げたのだ。', ref)
    t(f"出場した{m['games']}試合のうち、先発は{f['starts']}試合。得点が無かった出場試合は{m['games']-len(scored)}つあるの。", ref)

    # 5. この率は続くのか
    part = chapter('future', 'この率は続く？')
    ref = card('future', part, 'この決定率は続くのか',
               [f"{name}の決定率{f['rate']}%", f"得点が2点少なければ{f['fewer']}%", f"リーグ平均{f['average']}%（{m['shots']}本なら約{f['expected']}点）"],
               [name], layout='week_rates', title='この決定率は続くのか',
               groups=[dict(head=f"{m['shots']}本打った時の決定率",
                            rows=[dict(name=f"今の{surname}（{m['goals']}得点）", value=f['rate'], text=f"{f['rate']}%", on=True),
                                  dict(name=f"2点少なければ（{m['goals']-2}得点）", value=f['fewer'], text=f"{f['fewer']}%", on=False),
                                  dict(name=f"リーグ平均（約{f['expected']}得点）", value=f['average'], text=f"{f['average']}%", on=False)])],
               club=club, aside=note('計算の方法', f"{m['shots']}本にリーグ平均の{f['average']}%を掛けると、約{f['expected']}点です。"))
    z('この調子なら、これからも同じように決めてくれそうなのだ！', ref)
    t(f"そこは慎重に見たいところよ。リーグ全体の決定率は{f['average']}%。平均の率なら、{m['shots']}本で{f['low']}点から{f['high']}点なの。", ref)
    t(f"{name}の{m['goals']}得点は、それを大きく上回っているわ。", ref)
    t(f"でも本数が少ないうちは、率は大きく動くの。得点が2点少ない{m['goals']-2}点だったら、決定率は{f['fewer']}%になるわ。", ref)
    z('ほんの少しの違いで、そんなに下がるのだ…', ref)
    # 決定率は「枠に飛ぶ割合×飛んで入る割合」。平均より高いなら、少なくともどちらかは平均より高い。
    reason, spoken = (('枠に飛ぶ割合も、入る割合も高い', '枠に飛ぶ割合も、そこから入る割合も高い') if on_better and in_better else
                      ('枠に飛ぶ割合が高い', '枠に飛ぶ割合が高い') if on_better else ('枠に飛んで入る割合が高い', '枠に飛んだシュートが入る割合が高い'))
    placed = f"場所だけなら約{f['placed']}点"
    keep = f"{int(f['rate']//10*10)}%台が続くとは言えない"
    steps = [dict(name=f"平均の選手が{m['shots']}本打つと", value=f['expected']), dict(name='打つ場所の良さ', value=round(f['placed']-f['expected'], 1)),
             dict(name=reason.replace('が高い', 'の高さ').replace('も高い', 'の高さ').replace('割合も、', '・'), value=round(m['goals']-f['placed'], 1))]
    if rich and all(s['value'] > 0 for s in steps):
        ref = card('answer', part, f"{m['goals']}得点の組み立て", [f"{s['name']} {s['value']}点" for s in steps], [name], layout='week_build',
                   title=f"{m['goals']}得点の組み立て", rows=steps, total=m['goals'], name=surname, club=club,
                   aside=note('シュートの本数', f"今季は1試合あたり約{round(m['shots']/m['games'], 1)}本。本数が少ないぶん、率は動きやすいです。"))
        t(f"答えを組み立てるわ。平均の選手が{m['shots']}本打つと、約{f['expected']}点。打つ場所の良さで、{steps[1]['value']}点増えるの。"
          f"残りの{steps[2]['value']}点は、{spoken}から。合わせて{m['goals']}点よ。", ref)
    else:
     ref = card('answer', part, 'この回の答え', [placed, reason, 'ただ、'+keep], [], layout='week_teaser',
               title='この回の答え', rows=[placed, reason, keep], club=club,
               aside=note('シュートの本数', f"今季は1試合あたり約{round(m['shots']/m['games'], 1)}本。本数が少ないぶん、率は動きやすいです。"))
     t(f"答えをまとめるわ。打つ場所だけなら、約{f['placed']}点。{spoken}から、{m['goals']}点まで伸びているの。", ref)
    t(f"ただ、{m['shots']}本ではまだ少ないわ。{int(f['rate']//1)}%の決定率がこのまま続くとは言えないの。", ref)
    z('すごい数字だけれど、この先どうなるのか楽しみなのだ。', ref)

    # 6. 次の試合
    part = chapter('next', '次の試合')
    home, away = (club, nxt['rival']) if nxt['home'] else (nxt['rival'], club)
    when = day_label(nxt['day'])+clock_words(nxt['time'])
    shown_when = f"{date.fromisoformat(nxt['day']).month}/{date.fromisoformat(nxt['day']).day}"+(f" {nxt['time']}" if nxt['time'] else '')
    sides = dict(home=dict(name=home), away=dict(name=away))
    faced = round(nxt['inside_faced'], 1)
    ref = card('next', part, '次の試合（日本時間）', [f'{when}（日本時間）{home} 対 {away}', f"{nxt['rival']}は{nxt['place']}位"],
               [home, away], layout='week_hook',
               tiles=[dict(label='エリア内の本数（1試合）', value=f['per_game'], unit='本'),
                      dict(label=f"{nxt['rival']}の順位", value=nxt['place'], unit='位')],
               rows=[[shown_when, f'日本時間　{home} 対 {away}', nxt['rival']],
                     ['見るところ', 'エリアの中で何本打てるか', club],
                     [f"打たれる{faced}本", f"{nxt['rival']}の1試合あたり（エリア内）", nxt['rival']]],
               aside=note('言葉の説明', 'エリア内は、ペナルティエリアの中のことです。'), **sides)
    z('次の試合でも、同じように打てるのか確かめたいのだ。', ref)
    t(f"次は{when}、日本時間ね。{club}は{nxt['rival']}と戦うわ。{nxt['rival']}は今{nxt['place']}位よ。", ref)
    t(f"見るところは1つ。{name}が、エリアの中で何本打てるか。今季ここまでは、1試合あたりおよそ{f['per_game']}本なの。", ref)
    rank = nxt['inside_faced_rank']
    order = f"多いほうから{rank}番目" if rank <= m['teams']//2 else f"少ないほうから{m['teams']-rank+1}番目"
    t(f"{nxt['rival']}がエリアの中で打たれるシュートは、1試合あたり{faced}本。{m['teams']}クラブの中で{order}よ。", ref)
    ref = card('closing', part, 'コメントで教えてほしい', [f'{name}は{nxt["rival"]}戦で決める？', f'{when}（日本時間）'], [name],
               layout='week_ask', title='コメントで教えてほしい', question=f"{name}は{nxt['rival']}戦で決める？",
               sub=f'{shown_when}（日本時間）　{home} 対 {away}', **sides)
    z(f"{name}は{nxt['rival']}戦で決めると思うか、コメントで教えてほしいのだ！", ref)
    t(review_render_v3.INSEASON_OUTRO_TEXT, ref)

    weekly.set_grounds(panels, segments)
    public = title(m)+' '+' '.join(s['text'] for s in segments)+' '+' '.join(p['heading']+' '+' '.join(p['rows']) for p in panels.values())
    weekly.check_public_names(public)
    segments = cast_looks.dress(call('intro', 'opening')+segments+call('outro', 'closing'), short=False)
    return dict(kind=KIND, label=m['day'], top=f'{name}のシュートを調べる', title=title(m), cover=cover(m), chapters=chapters,
                panels=panels, segments=segments, soccer_player_long_material=m,
                sanity_materials=[dict(source='soccer_player_long_material', sport='soccer', date_jst=m['day'], facts=m)])


def estimate(doc):
    """原稿の文字数からの見積もり（実音声の測定ではない）。既存の掛け合いと同じ式。"""
    import short_common
    return sum(len(s['text'])/7.5+.4 if s['kind'] != 'outro' else short_common.OUTRO_SECONDS for s in doc['segments'])


def fit_closing(segments, durations):
    """同時発声の合成後に測る。短ければ最後のコマを保ち、長い声は切らない。"""
    start = len(segments)
    while start and segments[start-1].get('panel') == 'closing':
        start -= 1
    seconds = sum(durations[start:])
    if not seconds or seconds > 20:
        raise ValueError(f'選手の長編の締めが範囲外です: {seconds:.2f}秒')
    if seconds < 12:
        durations[-1] += 12 - seconds


def check_turns(doc):
    from itertools import groupby
    import warnings
    talk = [s for s in doc['segments'] if s['kind'] == 'talk']
    total = sum(len(s['text']) for s in talk)
    share = sum(len(s['text']) for s in talk if s['speaker'] == 3) / max(total, 1)
    run = max((len(list(group)) for _, group in groupby(talk, lambda s: s['speaker'])), default=0)
    m = doc['soccer_player_long_material']
    if share < .33 or (m.get('view') == 'ueda' and share > .42) or run > 3:
        message = f'ずんだもんの割合 {share:.1%}、同じ人の連続 {run}行'
        if (m['name'], m['day']) in {('鈴木唯人', '2026-12-21'), ('鈴木彩艶', '2026-12-22'),
                                     ('日本人選手', '2026-12-22')}:
            warnings.warn(message)
        else:
            raise ValueError(message)
    return share, run


def validate_document(doc):
    """材料から全文と全札を作り直し、書換え・材料外の数字を止める。"""
    check_turns(doc)
    expected = dialogue(doc['soccer_player_long_material'])
    for key in ('title', 'panels', 'segments', 'top', 'chapters', 'label', 'sanity_materials'):
        if doc.get(key) != expected.get(key):
            raise ValueError('選手の長編の確定台本と不一致: '+key)


def metadata(doc, timeline_path=None):
    validate_document(doc)
    m = doc['soccer_player_long_material']
    return dict(snippet=dict(title=title(m), description=description(m, weekly.rendered_chapters(doc, timeline_path)),
                             categoryId='17', tags=['欧州サッカー', m['name'], m['league'], 'データ分析'],
                             defaultLanguage='ja', defaultAudioLanguage='ja'))


def validate_upload(args, now=None):
    now = (now or datetime.now(JST)).astimezone(JST)
    if os.environ.get(SWITCH) != 'on':
        raise ValueError('選手の長編の公開変数が無効です')
    doc = load(args.narration)
    validate_document(doc)
    m = load(args.games)
    if m != doc['soccer_player_long_material']:
        raise ValueError('投稿用の材料と台本が一致しません')
    if args.force:
        raise ValueError('選手の長編は二重投稿を許可しません')
    if args.video_date != m['day']:
        raise ValueError('投稿日の鍵が材料の日と一致しません')
    # 次の試合が始まると「次は」の章と数字が古くなる。
    nxt = m['next']
    start = datetime.fromisoformat(f"{nxt['day']}T{nxt['time'] or '00:00'}+09:00")
    if now >= start:
        raise ValueError('次の試合が始まった後は投稿しません')
    when = getattr(args, 'publish_at', None) or ''
    if 'T' in when and not now < datetime.fromisoformat(when.replace('Z', '+00:00')) < start:
        raise ValueError('公開の予約は、今より後で次の試合の開始より前にします')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--key', required=True)
    ap.add_argument('--data', type=Path, default=DATA)
    ap.add_argument('--out-dir', type=Path, default=ROOT/'build/soccer_player_long')
    ap.add_argument('--collect', action='store_true', help='ESPN から材料を集め直して --data に書く')
    ap.add_argument('--player', help='--collect の時：ESPN の英語名')
    ap.add_argument('--club', help='--collect の時：クラブの日本語名')
    ap.add_argument('--league', default=LEAGUE)
    ap.add_argument('--memo', action='append', default=[], help='--collect の時：右上の投稿者メモ（2つまで）')
    ap.add_argument('--view', choices=('shots', 'keeper', 'year'), default='shots', help='--collect の時：keeper はキーパーのセーブ率の回、year は1年の日本人ゴールの回')
    ap.add_argument('--year', type=int, help='--view year の時：集計する年')
    ap.add_argument('--before', help='--view keeper の時：昨季そのクラブにいたキーパーの ESPN の英語名')
    ap.add_argument('--moved', default='', help='--view keeper の時：そのキーパーの移籍が発表された日 YYYY-MM-DD')
    ap.add_argument('--rich', action='store_true', help='--collect の時：1本ずつの再生・全員の図・得点の組み立てを入れる')
    args = ap.parse_args(argv)
    stored = load(args.data) if args.data.exists() else dict(
        about='長編「選手1人の深掘り」の材料（scripts/soccer_player_long.py --collect が ESPN の全試合の記録から作る）。', players={})
    if args.collect:
        memo = args.memo or (stored['players'].get(args.key) or {}).get('memo', [])
        if args.view == 'keeper':
            import soccer_keeper_long
            material = soccer_keeper_long.gather(args.player, args.club, args.league, args.before, memo, moved=args.moved)
        elif args.view == 'year':
            import soccer_year_long
            material = soccer_year_long.gather(args.year, memo)
        else:
            material = gather(args.player, args.club, args.league, memo, rich=args.rich)
        validate_material(material)
        stored['players'][args.key] = material
        save(args.data, stored)
        print('材料を書きました: '+args.key)
    material = stored['players'][args.key]
    doc = dialogue(material)
    validate_document(doc)
    save(args.out_dir/'material.json', material)
    save(args.out_dir/'dialogue.json', doc)
    save(args.out_dir/'metadata.json', metadata(doc))
    print(title(material))
    print(f'見積もり {estimate(doc):.0f}秒')
    output = os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output, 'a', encoding='utf8') as stream:
            stream.write(f"video_date={material['day']}\n")


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf8')
    main()
