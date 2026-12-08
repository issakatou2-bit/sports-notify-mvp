"""英語版ウィキペディアの言語間リンクから、杯戦の未登録クラブの表示案を作る。"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import club_display_names as clubs

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/club_display_names.json'
API = 'https://en.wikipedia.org/w/api.php'
USER_AGENT = 'collespo-club-names/1.0'
REASON = '杯戦のAPI表記を自動登録（英語版ウィキペディアの日本語版リンク）。所属は名簿で別途照合。'
ABBR = re.compile(r'(?:[\s・]*(?:AFC|BSC|RCD|PFC|RFC|FC|CF|SC|AC|AS|SS|SV|FK|SK|CD|UD|CA))+$', re.I)
KATAKANA = re.compile(r'^[ァ-ヶー・]+$')
FOOTBALL = re.compile(r'football\s+clubs?\b', re.I)
NAME_KEYS = ('id', 'current', 'display', 'short', 'legacy')


def fetch(url):
    request = Request(url, headers={'User-Agent': USER_AGENT})
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode('utf-8'))


def api(params):
    query = dict(params)
    query.setdefault('format', 'json')
    return fetch(API + '?' + urlencode(query))


def known_keys(data):
    keys = set()
    rows = list(data.get('clubs') or []) + list(data.get('extra_clubs') or [])
    for row in rows:
        for value in [row.get(key) for key in NAME_KEYS] + list(row.get('aliases') or []):
            if isinstance(value, str) and clubs.normalize(value):
                keys.add(clubs.normalize(value))
    return keys


def is_football(categories):
    for entry in categories:
        title = entry.get('title') if isinstance(entry, dict) else str(entry)
        if title and FOOTBALL.search(title):
            return True
    return False


def japanese_title(langlinks):
    for link in langlinks:
        if isinstance(link, dict) and link.get('lang') == 'ja':
            return link.get('*') or link.get('title') or link.get('text') or ''
    return ''


def display_from(title):
    value = unicodedata.normalize('NFKC', title).strip()
    value = re.sub(r'\s*[（(][^）)]*[）)]', '', value).strip()
    for _ in range(4):
        stripped = ABBR.sub('', value).strip(' 　・')
        if stripped == value:
            break
        value = stripped
    return value


def reading_from(display):
    if not KATAKANA.fullmatch(display):
        return None
    return display.replace('・', '') or None


def core(value):
    value = unicodedata.normalize('NFKD', value or '')
    value = ''.join(c for c in value if not unicodedata.combining(c)).casefold()
    value = re.sub(r'\(.*?\)', ' ', value)
    words = [w for w in re.split(r'[^a-z0-9]+', value)
             if w and w not in {'fc', 'afc', 'cf', 'sc', 'ac', 'as', 'ss', 'sv', 'fk', 'sk', 'cd', 'ud', 'ca', 'club', 'football'}]
    return ''.join(words)


def same_club(name, title):
    a, b = core(name), core(title)
    return bool(a and b) and (a in b or b in a)


def propose(name, league):
    try:
        found = api(dict(action='query', list='search', srsearch=name + ' football club', srlimit=1))
    except Exception as exc:
        return None, '英語版の検索に失敗（' + type(exc).__name__ + '）'
    hits = (found.get('query') or {}).get('search') or []
    if not hits:
        return None, '英語版に候補記事がありません'
    title = hits[0].get('title')
    if not title:
        return None, '英語版の候補記事名がありません'
    if not same_club(name, title):
        # 検索の先頭が別のクラブのことがある。名前の芯が記事名に入っている時だけ採る。
        return None, '英語版の候補記事（' + title + '）が別のクラブかもしれません'
    try:
        detail = api(dict(action='query', prop='langlinks|categories', lllang='ja', cllimit='max', titles=title))
    except Exception as exc:
        return None, '英語版の記事取得に失敗（' + type(exc).__name__ + '）'
    pages = (detail.get('query') or {}).get('pages') or {}
    page = next((p for p in pages.values() if p.get('title') == title), None)
    if page is None and pages:
        page = next(iter(pages.values()))
    if not page or 'missing' in page:
        return None, '英語版の記事が見つかりません'
    if not is_football(page.get('categories') or []):
        return None, 'サッカークラブの記事ではありません'
    ja = japanese_title(page.get('langlinks') or [])
    if not ja:
        return None, '日本語版の言語間リンクがありません'
    display = display_from(ja)
    if not display:
        return None, '日本語版の記事名から表記を取り出せません'
    reading = reading_from(display)
    if not reading:
        return None, '日本語版の記事名にカタカナ以外が残るため採用しません'
    row = dict(id=name, league=league, current=display, display=display, short=display,
               reading=reading, legacy=display, aliases=[title] if title != name else [],
               reason=REASON, source='https://ja.wikipedia.org/wiki/' + ja.replace(' ', '_'))
    return row, None


def save(data):
    text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    with DATA.open('w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('names', nargs='*', help='登録したいクラブの英字名')
    ap.add_argument('--from-selection', type=Path, help='soccer_selectionの出力JSON')
    ap.add_argument('--league', default='CUP', help='extra_clubsのleague（既定CUP）')
    args = ap.parse_args(argv)
    names = list(args.names)
    if args.from_selection:
        saved = json.loads(args.from_selection.read_text(encoding='utf-8'))
        missing = (saved.get('club_registration_check') or {}).get('missing') or []
        for row in missing:
            name = row.get('club') if isinstance(row, dict) else None
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
    data = json.loads(DATA.read_text(encoding='utf-8'))
    extras = data.setdefault('extra_clubs', [])
    known = known_keys(data)
    added = []
    seen = set()
    for name in names:
        key = clubs.normalize(name)
        if not key or key in seen:
            continue
        seen.add(key)
        if clubs.lookup(name) or key in known:
            print('追加しない: ' + name + ' / 既に登録済み')
            continue
        row, reason = propose(name, args.league)
        if row is None:
            print('追加しない: ' + name + ' / ' + reason)
            continue
        extras.append(row)
        for value in [row['id'], row['current'], row['display'], row['short'], row['legacy'], *row['aliases']]:
            if clubs.normalize(value):
                known.add(clubs.normalize(value))
        added.append(name)
        print('追加: ' + name + ' → ' + row['display'] + ' / 読み ' + row['reading'])
    if added:
        save(data)
    return 0


if __name__ == '__main__':
    sys.exit(main())
