"""トップページに、日本人選手がいるクラブの次の試合と、最新の動画を入れる。

web/index.html の印（<!--home:fixtures--> など）の間を置き換える。日程は ESPN、動画は data/published_videos.json。
取れなかった時は印の間の元の文を残し、サイトの公開は止めない。
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
import io
import json
from pathlib import Path
import re
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'scripts')]
import notability_engine as ne
import soccer_availability
import club_display_names

JST = timezone(timedelta(hours=9))
API = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard?dates={}&limit=300'
# 名簿の選手がいるリーグと、そのクラブが出る大会。
COMPETITIONS = ('eng.1', 'ger.1', 'esp.1', 'ita.1', 'fra.1', 'eng.2', 'ned.1', 'bel.1', 'eng.fa', 'eng.league_cup',
                'esp.copa_del_rey', 'ita.coppa_italia', 'fra.coupe_de_france', 'ger.dfb_pokal', 'uefa.champions', 'uefa.europa', 'uefa.europa.conf')
DAYS = 14
# 動画の名簿に無いクラブの、トップページだけで使う日本語名。
CLUBS = {'FC Cologne': 'ケルン', 'Brest': 'ブレスト', 'Fortuna Sittard': 'フォルトゥナ・シッタート', 'Anderlecht': 'アンデルレヒト', 'Standard Liege': 'スタンダール・リエージュ',
         'Cardiff City': 'カーディフ', 'Derby County': 'ダービー', 'Lincoln City': 'リンカーン', 'Middlesbrough': 'ミドルズブラ', 'Portsmouth': 'ポーツマス',
         'Sheffield United': 'シェフィールド・U', 'Stoke City': 'ストーク', 'Swansea City': 'スウォンジー', 'Watford': 'ワトフォード',
         'West Bromwich Albion': 'ウェスト・ブロム', 'Wrexham': 'レクサム', 'Barrow': 'バロウ', 'Blackpool': 'ブラックプール', 'Millwall': 'ミルウォール', 'Shrewsbury Town': 'シュルーズベリー',
         'Charlton Athletic': 'チャールトン', 'West Ham United': 'ウェストハム', 'Wolverhampton Wanderers': 'ウルバーハンプトン', 'Wigan Athletic': 'ウィガン', 'Oldham Athletic': 'オールダム',
         'Cercle Brugge KSV': 'セルクル・ブルージュ', 'Girona': 'ジローナ', 'Mallorca': 'マジョルカ', 'Metz': 'メス', 'Nantes': 'ナント', 'Cremonese': 'クレモネーゼ', 'Hellas Verona': 'ベローナ',
         'Barcelona': 'バルセロナ', 'Panathinaikos': 'パナシナイコス', 'Olympiacos': 'オリンピアコス', 'Jagiellonia Bialystok': 'ヤギェロニア・ビャウィストク', 'Kauno Zalgiris': 'カウノ・ジャルギリス',
         'Slavia Prague': 'スラヴィア・プラハ', 'Viktoria Plzen': 'ヴィクトリア・プルゼニ', 'Hertha Berlin': 'ヘルタ・ベルリン', 'SV Darmstadt 98': 'ダルムシュタット', 'Norwich City': 'ノリッジ', 'Preston North End': 'プレストン',
         'Union St.-Gilloise': 'ユニオン・サン＝ジロワーズ', 'OH Leuven': 'ルーヴェン', 'KV Mechelen': 'メヘレン', 'KV Kortrijk': 'コルトレイク', 'KAA Gent': 'ヘント', 'Racing Genk': 'ヘンク', 'FC Lugano': 'ルガーノ',
         'PEC Zwolle': 'ズヴォレ', 'Telstar': 'テルスター', 'AZ Alkmaar': 'AZ', 'Go Ahead Eagles': 'ゴー・アヘッド・イーグルス', 'Willem II': 'ヴィレムII', 'Valenciennes': 'ヴァランシエンヌ', 'AS Nancy Lorraine': 'ナンシー'}
SHORTS = ('mlb_market_topic', 'soccer_analysis_topic', 'soccer_results', 'soccer_goal_short', 'soccer_club_topic', 'daily_soccer', 'soccer_race')


def fetch(url, tries=3):
    for left in range(tries-1, -1, -1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'collespo/1.0'}), timeout=20) as response:
                return response.read()
        except OSError:
            if not left:
                raise
            time.sleep(2)


def injured(data):
    """けがで離脱中の選手。1試合だけの出場停止は入れない。"""
    return {name for name in soccer_availability.unavailable(data) if 'uspen' not in (data['players'][name].get('reason') or '')}


def club(name):
    """(画面の名前, 日本人選手)。名前の一部だけが同じ別のクラブ（Charlton Athletic など）を当てない。"""
    known = name in CLUBS or club_display_names.lookup(name)
    return CLUBS.get(name) or (ne.club_name_jp(name) if known else name), [p['name_jp'] for p in ne.jp_players_for_club(name)] if known else []


def fixtures(now, get=fetch, out=()):
    """これからの試合。(時刻, 時刻が決まっているか, [(クラブ, [選手]), …ホームが先]) を早い順に。"""
    last = now+timedelta(days=DAYS)
    months = sorted({now.strftime('%Y%m'), last.strftime('%Y%m')})

    def one(ask):
        try:
            return json.loads(get(API.format(*ask)))['events']
        except (OSError, ValueError, KeyError) as error:
            print(f'[warn] 日程を取れません {ask}: {error}')
            return None
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(one, [(c, m) for c in COMPETITIONS for m in months]))
    missing = sum(a is None for a in answers)
    if missing > len(answers)//4 or answers[0] is None:
        raise ValueError(f'日程の取得に{missing}件失敗しました')
    rows = {}
    for event in (e for a in answers for e in a or []):
        start, match = datetime.fromisoformat(event['date'].replace('Z', '+00:00')), event['competitions'][0]
        if not now-timedelta(hours=2) <= start <= last or event['status']['type']['name'] not in ('STATUS_SCHEDULED', 'STATUS_FIRST_HALF', 'STATUS_HALFTIME', 'STATUS_SECOND_HALF'):
            continue
        sides = [club(side['team']['displayName']) for side in sorted(match['competitors'], key=lambda s: s['homeAway'] != 'home')]
        if any(players for _, players in sides):
            rows[event['id']] = (start.astimezone(JST), match.get('timeValid', True), [(name, [p+('（離脱中）' if p in out else '') for p in players]) for name, players in sides])
    return sorted(rows.values(), key=lambda r: (r[0], r[2][0][0]))


def fixtures_html(rows):
    if not rows:
        raise ValueError('これからの試合がありません')
    days = {}
    for row in rows:
        days.setdefault(row[0].date(), []).append(row)
    out = []
    for day, games in days.items():
        out.append(f'<section class="match-day"><h2>{day.month}/{day.day}（{"月火水木金土日"[day.weekday()]}）</h2><ul>')
        for start, fixed, sides in games:
            when = f'{start.hour}:{start.minute:02}' if fixed else '未定'
            cells = ''.join(f'<span class="club"><b>{escape(name)}</b>' + (f'<i>{escape("・".join(players))}</i>' if players else '') + '</span>' for name, players in sides)
            out.append(f'<li><time datetime="{start.isoformat()}">{when}</time>{cells}</li>')
        out.append('</ul></section>')
    note = '。「離脱中」はプレミアリーグの選手だけに付けています' if any('（離脱中）' in p for r in rows for _, ps in r[2] for p in ps) else ''
    return '\n'.join(out)+f'\n<button id="moreMatches" class="home-retry" type="button" hidden>この先の試合を見る</button>\n<p class="match-source">日本時間。日程の出典：ESPN{note}</p>'


def videos(now, published, get=fetch, count=3):
    """公開済みで、今も見られるショートを新しい順に (番号, 題, 表紙の絵)。"""
    rows = []
    for kind in SHORTS:
        for row in (published.get(kind) or {}).values():
            at = row.get('publish_at') or row.get('published_at') if isinstance(row, dict) else None
            if at and row.get('video_id') and '#Shorts' in (row.get('title') or '') and datetime.fromisoformat(at.replace('Z', '+00:00')) <= now:
                rows.append((datetime.fromisoformat(at.replace('Z', '+00:00')), row['video_id']))
    found = []
    for _, ident in sorted(rows, reverse=True)[:12]:
        try:      # 非公開にした動画はここで断られる。題は YouTube の今の題を使う。
            title = json.loads(get(f'https://www.youtube.com/oembed?url=https://youtu.be/{ident}&format=json', 1))['title']
            found.append((ident, re.sub(r'\s*#Shorts\s*$', '', title), get(f'https://i.ytimg.com/vi/{ident}/oar2.jpg', 1)))
        except (OSError, ValueError, KeyError) as error:
            print(f'[info] {ident} は出しません: {error}')
        if len(found) == count:
            break
    return found


def small(data):
    try:
        from PIL import Image
    except ImportError:
        return data
    image = Image.open(io.BytesIO(data)).convert('RGB')
    image.thumbnail((360, 640))
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=82)
    return out.getvalue()


def videos_html(rows, site):
    if not rows:
        raise ValueError('出せる動画がありません')
    folder = Path(site)/'home'
    folder.mkdir(exist_ok=True)
    out = []
    for ident, title, art in rows:
        (folder/f'{ident}.jpg').write_bytes(small(art))
        out.append(f'<a href="https://www.youtube.com/shorts/{ident}" target="_blank" rel="noopener"><img src="home/{ident}.jpg" width="360" height="640" loading="lazy" alt=""><span>{escape(title)}</span></a>')
    return '<div class="latest-videos">'+''.join(out)+'</div>'


def fill(page, name, make):
    """印の間を make() の中身に替える。作れなければ元のまま。"""
    pattern = re.compile(f'(<!--home:{name}-->).*?(<!--/home:{name}-->)', re.S)
    if len(pattern.findall(page)) != 1:
        raise SystemExit(f'web/index.html に home:{name} の印がありません')
    try:
        body = make()
    except (OSError, ValueError, KeyError) as error:
        print(f'::warning::トップページの {name} を更新できません: {error}')
        return page
    return pattern.sub(lambda m: f'{m[1]}\n{body}\n{m[2]}', page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', default='public')
    parser.add_argument('--published', default='data/published_videos.json')
    args = parser.parse_args()
    path, now = Path(args.site)/'index.html', datetime.now(timezone.utc)
    page = path.read_text(encoding='utf-8')
    page = fill(page, 'fixtures', lambda: fixtures_html(fixtures(now, out=injured(soccer_availability.load()))))
    page = fill(page, 'videos', lambda: videos_html(videos(now, json.loads(Path(args.published).read_text(encoding='utf-8'))), args.site))
    path.write_text(page, encoding='utf-8')
    print(f'トップページ：試合 {page.count("<li><time ")}件、動画 {page.count("youtube.com/shorts/")}本')


if __name__ == '__main__':
    main()
