"""できあがったサイトの本文で、選手・クラブ・用語の名前から、そのページへリンクを張る。

公開の最後に動かす。ページごとに同じ名前は最初の1回だけ（トップの日程は全部）。ページが無い名前・見出し・すでにリンクの中の文字には張らない。
MLB の選手のページには、その選手が出てくる話題の一覧も足す。
"""
import argparse
from html import escape, unescape
from pathlib import Path
import re

import generate_home as home
from generate_player_pages import PLAYER_SLUGS
from generate_soccer_profiles import slug

TERMS = {'OPS': 'ops', '防御率': 'era', 'WHIP': 'whip', 'ゲーム差': 'games-behind', 'インターリーグ': 'interleague', 'xG': 'xg', 'クリーンシート': 'clean-sheet'}
SKIP = ('a', 'h1', 'h2', 'h3', 'head', 'title', 'script', 'style', 'button', 'select', 'label', 'nav', 'iframe', 'noscript', 'summary', 'svg')
FOLDERS = ('topics', 'archive', 'players', 'clubs')
PAGES = ('index.html', 'soccer.html')
FOOTER = ('<footer class="site-policy" style="margin:40px auto 24px;max-width:960px;padding:16px 0 0;border-top:1px solid rgba(128,148,184,.35);display:flex;flex-wrap:wrap;gap:8px 20px;font-size:13px">'
          '<a href="/about.html">運営者情報・掲載方針</a><a href="/privacy.html">プライバシーポリシー</a><a href="/terms.html">利用規約</a><a href="/contact.html">お問い合わせ・訂正</a><span>© コレスポ</span></footer>\n')
TOKEN = re.compile(r'(<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>|<[^>]+>)', re.S | re.I)


def targets(site):
    """名前→リンク先。実際にページができている物だけ。"""
    site, found = Path(site), {}
    for name, page in PLAYER_SLUGS.items():
        found[name] = f'/players/{page}.html'
    for player in home.ne.JP_PLAYERS_SOCCER:
        found[player['name_jp']] = f'/players/{slug(player["name_en"])}.html'
    clubs = {}
    for page in (site/'clubs').glob('*.html'):
        title = re.search(r'<h1>([^<]+)<small>', page.read_text(encoding='utf-8'))
        if title:
            clubs[unescape(title[1])] = f'/clubs/{page.name}'
    terms = {word: f'/glossary.html#{anchor}' for word, anchor in TERMS.items()}
    return {name: url for name, url in {**found, **clubs, **terms}.items() if (site/url.split('#')[0].lstrip('/')).exists()}


def pattern(names):
    """長い名前から探す。カタカナ・英字の語の途中（「シリーズ」の「リーズ」など）には当てない。"""
    def whole(name):
        kana = '[ァ-ヺー]'
        before = f'(?<!{kana})(?<!{kana}・)' if re.match(kana, name) else '(?<![A-Za-z0-9])' if name[0].isascii() else ''
        after = f'(?!・?{kana})' if re.search(kana+'$', name) else '(?![A-Za-z0-9])' if name[-1].isascii() else ''
        return before+re.escape(name)+after
    return re.compile('|'.join(whole(n) for n in sorted(names, key=len, reverse=True)))


def link(html, urls, here='', every=False):
    """(リンクを張った本文, 出てきた名前)。here はそのページ自身の道。"""
    find, done, depth, out = pattern(urls), set(), [], []

    def put(match):
        name = match[0]
        if urls[name] == here or (name in done and not every):
            return name
        done.add(name)
        return f'<a class="named" href="{urls[name]}">{name}</a>'
    for part in TOKEN.split(html):
        tag = re.match(r'<(/?)([a-zA-Z0-9]+)', part)
        if tag and tag[2].lower() in SKIP and not part.lower().startswith(('<script', '<style')):
            if tag[1]:
                if tag[2].lower() in depth:
                    del depth[len(depth)-1-depth[::-1].index(tag[2].lower()):]
            elif not part.endswith('/>'):
                depth.append(tag[2].lower())
        elif not part.startswith('<') and not depth:
            part = find.sub(put, part)
        out.append(part)
    return ''.join(out), done


def topic_list(rows):
    return ('<h2>この選手が出てくる話題</h2>\n<ul class="playerlist">'+''.join(f'<li><a href="/topics/{name}">{escape(title)}</a></li>' for name, title in rows)+'</ul>\n')


def add_footer(site):
    """足元に運営者情報・プライバシーポリシーへの入口が無いページへ足す。"""
    added = 0
    for page in sorted(Path(site).rglob('*.html')):
        text = page.read_text(encoding='utf-8')
        last = text.rfind('</body>')
        footers = ''.join(re.findall(r'<footer\b.*?</footer>', text, re.S))
        if last >= 0 and 'privacy.html' not in footers:
            page.write_text(text[:last]+FOOTER+text[last:], encoding='utf-8')
            added += 1
    print(f'[info] 足元の案内：{added}ページに足しました')
    return added


def run(site):
    site = Path(site)
    urls = targets(site)
    pages = [site/p for p in PAGES if (site/p).exists()]+[p for folder in FOLDERS for p in sorted((site/folder).glob('*.html'))]
    count, topics = 0, {}
    for page in pages:
        text = page.read_text(encoding='utf-8')
        body = re.search(r'<body\b.*', text, re.S)
        if not body or 'class="named"' in text:
            continue
        here = '/'+page.relative_to(site).as_posix()
        new, done = link(body[0], urls, here, every=page == site/'index.html')
        if page.parent.name == 'topics' and page.name != 'index.html':
            title = re.search(r'<h1[^>]*>(.*?)</h1>', text, re.S)
            for name in done | {n for n in PLAYER_SLUGS if title and n in title[1]}:
                if title and name in PLAYER_SLUGS:
                    topics.setdefault(PLAYER_SLUGS[name], []).append((page.name, unescape(re.sub('<[^>]+>', '', title[1])).strip()))
        count += len(done)
        page.write_text(text[:body.start()]+new, encoding='utf-8')
    for name, rows in topics.items():
        page = site/'players'/f'{name}.html'
        text = page.read_text(encoding='utf-8') if page.exists() else ''
        if text and 'この選手が出てくる話題' not in text:
            at = text.find('<h2>取り上げた試合')
            page.write_text(text[:at]+topic_list(rows)+text[at:] if at >= 0 else text, encoding='utf-8')
    print(f'[info] 名前のリンク：行き先{len(urls)}件、{len(pages)}ページに{count}か所')
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', default='public')
    folder = parser.parse_args().site
    run(folder)
    add_footer(folder)
