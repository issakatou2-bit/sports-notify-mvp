"""日本人選手と、その所属クラブのページ（public/players/<選手>.html・public/clubs/<クラブ>.html）を作る。

試合・メンバー表・順位は ESPN、動画は data/published_videos.json。集めた数字だけを並べ、作文はしない。
名簿は notability_engine.JP_PLAYERS_SOCCER。generate_player_pages.py の後、generate_archive_pages.py（sitemap）の前に動かす。
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
import unicodedata

import generate_home as home
from generate_home import API, COMPETITIONS, JST, ROOT, fetch, ne
from generate_player_pages import HEAD, SITE_URL, STYLE, analytics_script
import site_videos

BASE = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
TABLE = 'https://site.api.espn.com/apis/v2/sports/soccer/{}/standings'
LEAGUES = {'eng.1': 'プレミアリーグ', 'ger.1': 'ブンデスリーガ', 'esp.1': 'ラ・リーガ', 'ita.1': 'セリエA', 'fra.1': 'リーグ・アン',
           'eng.2': 'イングランド2部', 'ned.1': 'オランダ1部', 'bel.1': 'ベルギー1部'}
CUPS = {'eng.fa': 'FAカップ', 'eng.league_cup': 'リーグカップ', 'esp.copa_del_rey': '国王杯', 'ita.coppa_italia': 'コッパ・イタリア', 'fra.coupe_de_france': 'フランス杯',
        'ger.dfb_pokal': 'ドイツ杯', 'uefa.champions': 'CL', 'uefa.europa': 'EL', 'uefa.europa.conf': 'カンファレンスリーグ'}
NAMES = {**LEAGUES, **CUPS}
PLAYED = ('STATUS_FULL_TIME', 'STATUS_FINAL_AET', 'STATUS_FINAL_PEN')
BACK, AHEAD, LAST, NEXT = 60, 30, 5, 5
LOOK = """
  .facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(88px, 1fr)); gap: 0.6rem; padding: 0; margin: 0 0 1.4rem; }
  .facts div { border-top: 2px solid var(--border); padding-top: 0.4rem; }
  .facts dt { font-size: 0.78rem; color: var(--text-dim); } .facts dd { margin: 0; font-size: 1.25rem; font-weight: 700; }
  .rows { list-style: none; padding: 0; margin: 0; }
  .rows li { display: grid; grid-template-columns: 6.6em minmax(0, 1fr) auto; gap: 0 0.8rem; align-items: baseline; border-bottom: 1px solid var(--border); padding: 0.65rem 0; }
  .rows small { color: var(--text-dim); display: block; font-size: 0.78rem; }
  .rows b { font-weight: 700; } .rows .did { font-size: 0.86rem; color: var(--jp); font-weight: 700; text-align: right; }
  .crumbs { font-size: 0.82rem; color: var(--text-dim); margin: 0 0 1rem; } .source { font-size: 0.8rem; color: var(--text-dim); margin-top: 1.6rem; }
  .rows .score { white-space: nowrap; margin: 0 0.35em; } .rows b a, .named { color: inherit; text-decoration: underline dotted; text-decoration-color: var(--jp); text-underline-offset: 0.25em; }
  h1 small { display: block; font-size: 0.85rem; color: var(--text-dim); font-weight: 400; }
"""


def slug(text):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')


def plain(text):
    return re.sub(r'[^a-z]', '', unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower())


def month_list(now):
    day, months = now-timedelta(days=BACK), []
    while day.strftime('%Y%m') <= (now+timedelta(days=AHEAD)).strftime('%Y%m'):
        months.append(day.strftime('%Y%m'))
        day = (day.replace(day=1)+timedelta(days=32)).replace(day=1)
    return months


def ask_all(urls, get=fetch, allow=.1):
    """まとめて取る。1割を超えて失敗したら、欠けたページを出さないように止める。"""
    def one(url):
        try:
            return json.loads(get(url))
        except (OSError, ValueError) as error:
            print(f'[warn] 取れません {url}: {error}')
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(one, urls))
    if sum(f is None for f in found) > len(urls)*allow:
        raise ValueError(f'ESPN の取得に{sum(f is None for f in found)}/{len(urls)}件失敗しました')
    return found


def matches(boards):
    """大会ごとの日程から、クラブの番号→試合の一覧。"""
    found = {}
    for league, board in boards:
        for event in (board or {}).get('events', []):
            match = event['competitions'][0]
            sides = sorted(match['competitors'], key=lambda s: s['homeAway'] != 'home')
            found[event['id']] = dict(
                id=event['id'], league=league, start=datetime.fromisoformat(event['date'].replace('Z', '+00:00')).astimezone(JST), fixed=match.get('timeValid', True),
                status=event['status']['type']['name'], sides=[dict(id=s['team']['id'], name=s['team']['displayName'], score=s.get('score'), pens=s.get('shootoutScore')) for s in sides])
    by_club = defaultdict(list)
    for row in sorted(found.values(), key=lambda r: r['start']):
        for side in row['sides']:
            by_club[side['id']].append(row)
    return by_club


def person(player, squad):
    """ESPN の名簿の中の本人。つづりが違う時（Ko と Kou）は、同じ姓の日本国籍が1人だけなら本人とみなす。"""
    exact = [a for a in squad if plain(a['displayName']) == plain(player['name_en'])]
    family = [a for a in squad if a.get('citizenship') == 'Japan' and plain(a.get('lastName') or '') == plain(player['name_en'].split()[-1])]
    return next((rows[0]['id'] for rows in (exact, family) if len(rows) == 1), None)


def appearance(summary, club, athlete):
    """その試合での出場。メンバー表がまだ無い時は None。"""
    lineup = next((r.get('roster') or [] for r in summary.get('rosters') or [] if r['team']['id'] == club), [])
    if not any(p.get('starter') for p in lineup):
        return None
    me = next((p for p in lineup if p['athlete']['id'] == athlete), None)
    if not me:
        return 'メンバー外'
    stats = {s['name']: int(s.get('value') or 0) for s in me.get('stats') or []}
    if not (me.get('starter') or me.get('subbedIn')):
        return 'ベンチ'
    did = ['先発' if me.get('starter') else '途中出場']
    did += [f'{n}{word}' for n, word in ((stats.get('totalGoals', 0), '得点'), (stats.get('goalAssists', 0), 'アシスト')) if n]
    if (me.get('position') or {}).get('abbreviation') == 'G' and me.get('starter'):
        did += [f'{stats["saves"]}セーブ'] if stats.get('saves') else []
    return ' '.join(did)


def standing(entry):
    s = {x['name']: x for x in entry['stats']}
    number = {k: int(s[k]['value']) for k in ('rank', 'gamesPlayed', 'wins', 'ties', 'losses', 'points')}
    return dict(number, difference=s['pointDifferential']['displayValue'])


def when(row, clock=True):
    d = row['start']
    return f'{d.month}/{d.day}（{"月火水木金土日"[d.weekday()]}）' + ('<small>'+(f'{d.hour}:{d.minute:02}' if row['fixed'] else '時刻未定')+'</small>' if clock else '')


def jp(name, clubs=None):
    label = escape(home.club(name)[0])
    page = (clubs or {}).get(name)
    return f'<a href="/clubs/{page}.html">{label}</a>' if page else label


def next_rows(rows, clubs):
    return '<ul class="rows">'+''.join(
        f'<li><span>{when(r)}</span><span><b>{jp(r["sides"][0]["name"], clubs)} 対 {jp(r["sides"][1]["name"], clubs)}</b><small>{NAMES[r["league"]]}</small></span></li>' for r in rows)+'</ul>'


def score(row):
    a, b = row['sides']
    pens = f'<small>PK {a["pens"]}-{b["pens"]}</small>' if row['status'] == 'STATUS_FINAL_PEN' and a['pens'] is not None and b['pens'] is not None else ''
    return f'<span class="score">{a["score"]}-{b["score"]}</span>', pens


def past_rows(rows, clubs, did=None):
    out = []
    for r in rows:
        goals, pens = score(r)
        note = f'<span class="did">{escape(did[r["id"]])}</span>' if did and did.get(r['id']) else ''
        out.append(f'<li><span>{when(r, False)}</span><span><b>{jp(r["sides"][0]["name"], clubs)}{goals}{jp(r["sides"][1]["name"], clubs)}</b><small>{NAMES[r["league"]]}</small>{pens}</span>{note}</li>')
    return '<ul class="rows">'+''.join(out)+'</ul>'


def page(path, title, description, crumbs, body, videos=(), schema=None):
    extra = site_videos.video_jsonld(videos)+analytics_script()
    if schema:
        extra += '<script type="application/ld+json">'+json.dumps({'@context': 'https://schema.org', **schema}, ensure_ascii=False).replace('<', '\\u003c')+'</script>'
    head = HEAD.format(title=escape(title), description=escape(description), canonical=SITE_URL+path, style=STYLE+LOOK+site_videos.VIDEO_STYLE, extra_head=extra)
    return head+f'<p class="crumbs">{crumbs}</p>\n'+'\n'.join(body)+'\n</body></html>'


def related_videos(rows):
    return ['<h2>関連する動画</h2>', site_videos.render_videos(rows[-6:][::-1])] if rows else []


def club_videos(name, ledger):
    whole = re.compile(rf'(?<![ァ-ヺー]){re.escape(name)}(?![ァ-ヺー])')
    return list({e['video_id']: e for _, _, e in site_videos.published_entries(ledger) if whole.search(str(e.get('title') or ''))}.values())


def club_page(c, clubs, slugs, ledger, today):
    t, name, league = c['table'], c['name'], LEAGUES[c['league']]
    body = [f'<h1>{escape(name)}<small>{league}</small></h1>']
    if t:
        body.append('<dl class="facts">'+''.join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in (
            ('順位', f'{t["rank"]}位'), ('勝点', t['points']), ('試合', t['gamesPlayed']), ('勝-分-敗', f'{t["wins"]}-{t["ties"]}-{t["losses"]}'), ('得失点差', t['difference'])))+'</dl>')
    body.append('<h2>コレスポで追っている日本人選手</h2><ul class="playerlist">'+''.join(
        f'<li><a href="/players/{slugs[p]}.html">{escape(p)}</a>'+(f'<span class="sub">直近の試合（{d["day"]}）：{escape(d["did"])}</span>' if (d := c['latest'].get(p)) else '')+'</li>' for p in c['players'])+'</ul>')
    if c['next']:
        body += ['<h2>次の試合（日本時間）</h2>', next_rows(c['next'], clubs)]
    if c['past']:
        body += ['<h2>直近の結果</h2>', past_rows(c['past'], clubs)]
    if any(r['league'] in ('uefa.champions', 'uefa.europa') for r in c['next']+c['past']):
        body.append('<p><a href="/watch-champions-league.html">CL・ELを見る方法と料金（広告を含みます）</a></p>')
    videos = club_videos(name, ledger)
    body += related_videos(videos)
    body.append(f'<p class="source">出典：ESPN。{today:%Y年}{today.month}月{today.day}日 {today.hour}:{today.minute:02} 時点。順位は{league}。日付は日本時間。</p><p><a href="/clubs/">ほかのクラブを見る</a></p>')
    return page(f'clubs/{c["slug"]}.html', f'{name} 次の試合・順位と日本人選手 | コレスポ', f'{name}（{league}）の次の試合の日本時間、直近の結果、順位と、所属する{"・".join(c["players"])}の出場。',
                '<a href="/">コレスポ</a> › <a href="/clubs/">クラブ</a> › '+escape(name), body, videos,
                {'@type': 'SportsTeam', 'name': name, 'alternateName': c['en'], 'sport': 'Soccer', 'url': f'{SITE_URL}clubs/{c["slug"]}.html'})


def player_page(p, c, clubs, slugs, ledger, today, out):
    name, league = p['name_jp'], LEAGUES[c['league']]
    body = [f'<h1>{escape(name)}<small>{escape(p["name_en"])}</small></h1>',
            f'<p class="team-line">所属：<a href="/clubs/{c["slug"]}.html"><strong>{escape(c["name"])}</strong></a>（{league}'+(f' {c["table"]["rank"]}位' if c['table'] else '')+'）'
            + ('<br>プレミアリーグの公式発表で離脱中' if name in out else '')+'</p>']
    did = c['did'].get(name)
    if did:
        body += [f'<h2>クラブの直近{len(did)}試合での出場</h2>', past_rows([r for r in c['past'] if r['id'] in did], clubs, did)]
    if c['next']:
        body += [f'<h2>{escape(c["name"])}の次の試合（日本時間）</h2>', next_rows(c['next'], clubs)]
    videos = site_videos.player_videos(name, ledger)
    body += related_videos(videos)
    mates = [q for q in c['players'] if q != name]
    if mates:
        body.append('<h2>同じクラブの日本人選手</h2><p>'+'・'.join(f'<a href="/players/{slugs[q]}.html">{escape(q)}</a>' for q in mates)+'</p>')
    body.append(f'<p class="source">出典：ESPN（メンバー表と試合の記録）。{today:%Y年}{today.month}月{today.day}日 {today.hour}:{today.minute:02} 時点。代表の試合は入れていません。</p><p><a href="/players/">ほかの選手を見る</a></p>')
    return page(f'players/{slugs[name]}.html', f'{name} 次の試合と直近の出場 | コレスポ', f'{name}（{c["name"]}）の直近の試合での先発・途中出場・得点と、次の試合の日本時間。',
                '<a href="/">コレスポ</a> › <a href="/players/">日本人選手</a> › '+escape(name), body, videos,
                {'@type': 'Person', 'name': name, 'alternateName': p['name_en'], 'memberOf': {'@type': 'SportsTeam', 'name': c['name']}, 'url': f'{SITE_URL}players/{slugs[name]}.html'})


def collect(now, get=fetch):
    """名簿の選手がいるクラブごとに、順位・これからの試合・終わった試合・出場をまとめる。"""
    months = month_list(now)
    asks = [(c, m) for c in COMPETITIONS for m in months]
    by_club = matches([(c, b) for (c, _), b in zip(asks, ask_all([API.format(*a) for a in asks], get))])
    clubs = {}
    for league, table in zip(LEAGUES, ask_all([TABLE.format(x) for x in LEAGUES], get, 0)):
        for entry in (e for group in table['children'] for e in group['standings']['entries']):
            team = entry['team']
            name, players = home.club(team['displayName'])
            if players:
                clubs[team['id']] = dict(id=team['id'], league=league, en=team['displayName'], name=name, slug=slug(team['displayName']), players=players, table=standing(entry), did={}, latest={})
    roster = {p['name_jp']: p for p in ne.JP_PLAYERS_SOCCER}
    lost = set(roster)-{p for c in clubs.values() for p in c['players']}
    if lost:
        print('::warning::所属クラブが順位表に見つかりません:', '・'.join(sorted(lost)))
    squads = ask_all([f'{BASE}{c["league"]}/teams/{c["id"]}/roster' for c in clubs.values()], get)
    for c in clubs.values():
        rows = by_club.get(c['id'], [])
        c['next'] = [r for r in rows if r['start'] > now-timedelta(hours=2) and r['status'] not in PLAYED and r['status'].startswith(('STATUS_SCHEDULED', 'STATUS_FIRST', 'STATUS_HALF', 'STATUS_SECOND'))][:NEXT]
        c['past'] = [r for r in rows if r['status'] in PLAYED][-LAST:][::-1]
    games = {r['id']: r['league'] for c in clubs.values() for r in c['past']}
    summaries = dict(zip(games, ask_all([f'{BASE}{x}/summary?event={i}' for i, x in games.items()], get)))
    for c, squad in zip(clubs.values(), squads):
        for name in c['players']:
            athlete = person(roster[name], (squad or {}).get('athletes') or [])
            if not athlete:
                print(f'[info] {name} は ESPN の{c["name"]}の名簿に見つからないので、出場の表を出しません')
                continue
            did = {r['id']: appearance(summaries[r['id']], c['id'], athlete) for r in c['past'] if summaries.get(r['id'])}
            c['did'][name] = {k: v for k, v in did.items() if v}
            last = next((r for r in c['past'] if c['did'][name].get(r['id'])), None)
            if last:
                c['latest'][name] = dict(day=f'{last["start"].month}/{last["start"].day}', did=c['did'][name][last['id']])
    return clubs


def by_league(clubs, line):
    out = []
    for league, label in LEAGUES.items():
        rows = sorted((c for c in clubs.values() if c['league'] == league), key=lambda c: c['table']['rank'])
        if rows:
            out.append(f'<h2>{label}</h2><ul class="playerlist">'+''.join(line(c) for c in rows)+'</ul>')
    return '\n'.join(out)


def write(clubs, site, ledger, now, out=()):
    site = Path(site)
    today = now.astimezone(JST)
    slugs = {p['name_jp']: slug(p['name_en']) for p in ne.JP_PLAYERS_SOCCER}
    links = {c['en']: c['slug'] for c in clubs.values()}
    roster = {p['name_jp']: p for p in ne.JP_PLAYERS_SOCCER}
    for folder in ('clubs', 'players'):
        (site/folder).mkdir(parents=True, exist_ok=True)
    made = 0
    for c in clubs.values():
        (site/'clubs'/f'{c["slug"]}.html').write_text(club_page(c, links, slugs, ledger, today), encoding='utf-8')
        for name in c['players']:
            (site/'players'/f'{slugs[name]}.html').write_text(player_page(roster[name], c, links, slugs, ledger, today, out), encoding='utf-8')
            made += 1
    sub = lambda c: f'{c["table"]["rank"]}位 / '+'・'.join(c['players'])  # noqa: E731
    (site/'clubs/index.html').write_text(page('clubs/', '日本人選手がいる欧州サッカーのクラブ | コレスポ', '日本人選手が所属する欧州のクラブごとに、順位・次の試合の日本時間・直近の結果をまとめています。',
                                              '<a href="/">コレスポ</a> › クラブ', ['<h1>日本人選手がいるクラブ</h1>', by_league(
                                                  clubs, lambda c: f'<li><a href="{c["slug"]}.html">{escape(c["name"])}</a><span class="sub">{escape(sub(c))}</span></li>')]), encoding='utf-8')
    index = site/'players/index.html'
    if index.exists():
        text = index.read_text(encoding='utf-8')
        soccer = '<h2 id="soccer">欧州サッカー</h2>\n'+by_league(clubs, lambda c: ''.join(
            f'<li><a href="{slugs[p]}.html">{escape(p)}</a><span class="sub">{escape(c["name"])}'+(f' / 直近の試合（{c["latest"][p]["day"]}）：{escape(c["latest"][p]["did"])}' if p in c['latest'] else '')+'</span></li>'
            for p in c['players'])).replace('<h2>', '<h3>').replace('</h2><ul', '</h3><ul')
        text = text.replace('<ul class="playerlist">', soccer+'\n<h2 id="mlb">MLB</h2>\n<ul class="playerlist">', 1)
        text = re.sub(r'<p class="lead">選手ごとに.*?</p>', '<p class="lead">欧州サッカーは直近の出場と次の試合、MLBは所属チームの注目試合をまとめています。</p>', text, count=1)
        index.write_text(text.replace('MLBでプレーする日本人選手ごとに、コレスポが注目試合として取り上げた記録をまとめています。', '欧州サッカーとMLBの日本人選手ごとに、直近の出場・次の試合・注目試合の記録をまとめています。'), encoding='utf-8')
    print(f'[info] クラブ{len(clubs)}件・サッカー選手{made}人のページを作りました')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', default='public')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    out = home.injured(json.loads((ROOT/'data/soccer_availability.json').read_text(encoding='utf-8')))
    write(collect(now), args.site, site_videos.load_published_videos(ROOT/'data/published_videos.json'), now, out)


if __name__ == '__main__':
    main()
