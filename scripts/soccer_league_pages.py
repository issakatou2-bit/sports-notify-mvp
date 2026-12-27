"""順位表、日程、選手の記録からリーグのページを組み立てる。"""
from datetime import timedelta
from html import escape

import generate_home as home
from generate_player_pages import SITE_URL
import soccer_leaders
from soccer_season import table

PATHS = {'eng.1': 'premier-league', 'ger.1': 'bundesliga', 'esp.1': 'la-liga',
         'ita.1': 'serie-a', 'fra.1': 'ligue-1'}
NOTES = {
    'Champions League': ('cl', 'CL'), 'Champions League qualifying': ('clq', 'CL予選'),
    'Europa League': ('el', 'EL'), 'Europa League qualifying': ('elq', 'EL予選'),
    'Conference League': ('conf', 'カンファレンスリーグ'),
    'Conference League qualifying': ('confq', 'カンファレンスリーグ予選'),
    'Relegation': ('down', '降格'), 'Relegated': ('down', '降格'),
    'Relegation playoff': ('play', '入れ替え戦'), 'Relegation playoffs': ('play', '入れ替え戦')}
STYLE = """
  body { overflow-wrap: anywhere; }
  .scroll { overflow-x: auto; margin: .7rem 0; }
  table { width: 100%; border-collapse: collapse; white-space: nowrap; font-size: .86rem; font-variant-numeric: tabular-nums; }
  th, td { padding: .55rem .5rem; border-bottom: 1px solid var(--border); text-align: right; }
  th { background: var(--surface-raised); }
  td:first-child, th:first-child, .standings :is(td,th):nth-child(2) { text-align: left; }
  .tag { color: var(--jp); display: block; font-size: .8rem; }
  .tag a { color: inherit; }
  .mark { border-left: 4px solid; padding-left: .4rem; display: inline-block; margin-right: .5rem; }
  .cl { border-color: #4997ff } .clq { border-color: #93c9ff }
  .el { border-color: #f49435 } .elq { border-color: #ffcb80 }
  .conf { border-color: #44c883 } .confq { border-color: #98dc9a }
  .down { border-color: #ff5864 } .play { border-color: #d989cc }
  summary { cursor: pointer; color: var(--accent); padding: .6rem 0; }
  .legend { font-size: .8rem; }
  .standings tr > :last-child { background: var(--surface-raised); font-weight: bold; }
  @media (max-width: 540px) {
    .standings tr > :nth-child(n+4):nth-child(-n+6) { display: none; }
    .standings tr > * { padding: .5rem .25rem; font-size: .79rem; }
    .standings td:nth-child(2) { white-space: normal; min-width: 7rem; }
  }
  .fixture { display: grid; gap: .25rem; }
  .fixture > span { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 .5rem; }
  .fixture .tag { border-radius: .3rem; background: var(--surface-raised); padding: 0 .35rem; }
"""


def link(code, label):
    return f'<a href="/soccer/{PATHS[code]}.html">{label}</a>'


def crumbs(path, label):
    steps = [('コレスポ', ''), ('欧州サッカー', 'soccer/')]
    if path != 'soccer/':
        steps.append((label, path))
    return {'@type': 'BreadcrumbList', 'itemListElement': [
        dict({'@type': 'ListItem'}, position=i, name=name, item=SITE_URL+url)
        for i, (name, url) in enumerate(steps, 1)]}


def standings(entries, links, slugs):
    rows, legend = [], {}
    for en, stats, note in entries:
        rank = stats['rank']
        if note in NOTES:
            color, word = NOTES[note]
            rank = f'<span class="mark {color}" title="{word}">{rank}</span>'
            legend[color] = f'<span class="mark {color}">{word}</span>'
        team = jp(en, links)
        names = home.club(en)[1]
        if names:
            team += '<span class="tag">◆ '+'・'.join(player(n, slugs) for n in names)+'</span>'
        rows.append([rank, team, *(stats[k] for k in ('gamesPlayed', 'wins', 'ties', 'losses', 'difference', 'points'))])
    grid = table(['順位', 'チーム', '試合', '勝', '分', '敗', '得失点差', '勝点'], rows)
    return '<div class="standings">'+grid+'</div>', ' '.join(legend.values())


def player(name, slugs):
    return f'<a href="/players/{slugs[name]}.html">{escape(name)}</a>'


def fixtures(games, links):
    first, rest = [], []
    for game in games:
        teams, tagged = [], False
        for side in game['sides']:
            team = jp(side['name'], links)
            names = home.club(side['name'])[1]
            if names:
                team += '<span class="tag">'+escape('・'.join(names))+'</span>'
                tagged = True
            teams.append(f'<span>{team}</span>')
        (first if tagged else rest).append(f'<li><span>{when(game)}</span><span class="fixture">{"".join(teams)}</span></li>')
    out = '<ul class="rows">'+''.join(first)+'</ul>' if first else ''
    if rest:
        out += '<details><summary>ほかの試合</summary><ul class="rows">'+''.join(rest)+'</ul></details>'
    return out


def players(clubs, games, links, slugs):
    items = []
    for c in clubs:
        game = next((r for r in games if any(s['id'] == c['id'] for s in r['sides'])), None)
        upcoming = ''
        if game:
            other = next(s for s in game['sides'] if s['id'] != c['id'])
            upcoming = f'<br>次戦 {when(game)} 対 {jp(other["name"], links)}'
        for name in c['players']:
            stats = c['records'].get(name, {}).get('roster', {})
            line = '　'.join(f'{stats[k]}{word}' for k, word in
                            [('appearances', '試合出場'), ('totalGoals', '得点'), ('goalAssists', 'アシスト')] if k in stats)
            items.append(f'<li>{player(name, slugs)}　{jp(c["en"], links)}<span class="sub">{line}{upcoming}</span></li>')
    return '<ul class="playerlist">'+''.join(items)+'</ul>'


def leaders(raw):
    body = []
    for key, word in [('goals', '得点'), ('assists', 'アシスト')]:
        rows = [[r['rank'], ('◆ ' if r['jp'] else '')+escape(r['name_jp'] or r['name']), r['value']]
                for r in soccer_leaders.parse_section(raw, key)[:10] if r['value'] is not None]
        if rows:
            body += [f'<h2>{word}上位</h2>', table(['順位', '選手', word], rows)]
    return body


def render(data, clubs, links, slugs, now, past_rows):
    entries, games = data['entries'], data['games']
    future = [g for g in games if g['status'] == 'STATUS_SCHEDULED' and now <= g['start']]
    upcoming = [g for g in future if g['start'] < now+timedelta(days=14)]
    past = [g for g in games if g['played'] and now-timedelta(days=7) <= g['start'] <= now][-20:][::-1]
    top = leaders(data['leaders'])
    if not (entries or upcoming or past or top):
        return []
    summary = []
    if len(entries) >= 2:
        first, second = entries[:2]
        gap = first[1]['points']-second[1]['points']
        summary.append(f'首位の{jp(first[0], links)}と2位の{jp(second[0], links)}の勝点差は{gap}。')
    if entries:
        summary.append(f'コレスポで追っている日本人選手は{sum(len(c["players"]) for c in clubs)}人です。')
    body = [f'<h1>{data["label"]}<small>{data["season"]}</small></h1>', '<p>'+''.join(summary)+'</p>']
    if upcoming:
        body += ['<h2>次の試合（日本時間・2週間）</h2><p class="legend">上がホーム、下がアウェーです。</p>', fixtures(upcoming, links)]
    legend = ''
    if entries:
        grid, legend = standings(entries, links, slugs)
        body += ['<h2>順位表</h2>', grid, '<p class="legend">'+legend+' ◆ 日本人選手</p>']
    if clubs:
        body += ['<h2>日本人選手の今季リーグ戦</h2>', players(clubs, future, links, slugs)]
    if past:
        body += ['<h2>直近7日間の結果</h2>', past_rows(past, links)]
    body += top
    body.append(f'<p class="source">出典：ESPN。{now:%Y年%m月%d日 %H:%M} 時点（日本時間）。</p>')
    if legend:
        body += ['<h2>順位表の見方</h2>', '<p>順位の左の色は、ESPNが各チームに付けた大会や降格などの注記を表します。</p>']
    return body


def when(row, clock=True):
    d = row['start']
    return f'{d.month}/{d.day}（{"月火水木金土日"[d.weekday()]}）' + ('<small>'+(f'{d.hour}:{d.minute:02}' if row['fixed'] else '時刻未定')+'</small>' if clock else '')


def jp(name, clubs=None):
    label = escape(home.club(name)[0])
    page = (clubs or {}).get(name)
    return f'<a href="/clubs/{page}.html">{label}</a>' if page else label
