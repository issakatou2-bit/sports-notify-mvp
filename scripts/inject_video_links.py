"""
サイトの各ページへ、関連するYouTube動画へのリンクを差し込む。

なぜ必要か:
  これまでサイトからYouTubeへの導線が一つも無かった。動画の説明文には
  サイトのURLを載せていたので、YouTube→サイトは繋がっていたが、
  逆向きが完全に切れていた。サイトを見に来た人は、同じ内容を
  動画で見られることを知らないまま帰っていたことになる。

  用語集はとくに相性が良い。「OPSとは」を調べに来た人に、
  同じ説明の動画を出せる。検索から来た人が次に触れるものを用意できる。

差し込む先:
  ・用語集 … 用語ごとに、その用語を扱った資産動画へ
  ・トップと各ページ … チャンネル全体へのリンク

動画IDは data/published_assets.json から読む。まだ投稿していない
トピックのリンクは出さない(存在しないURLを踏ませないため)。

使い方(サイトを public/ へ組み立てた後に実行する):
  python3 scripts/inject_video_links.py --site public
"""

import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import pathlib
import re

# 用語集の見出し(dt)と、それを扱っている資産動画のトピック。
# 見出しの文字列に、ここのキーが含まれていれば対応づける。
TERM_TO_TOPIC = {
    "OPS": "mlb_stats",
    "ERA": "mlb_stats",
    "防御率": "mlb_stats",
    "WHIP": "mlb_stats",
    "RBI": "mlb_stats",
    "打点": "mlb_stats",
    "打率": "mlb_stats",
    "ゲーム差": "mlb_terms",
    "ワイルドカード": "mlb_terms",
    "地区": "mlb_league",
    "ア・リーグ": "mlb_league",
    "ナ・リーグ": "mlb_league",
    "インターリーグ": "mlb_league",
    "ポストシーズン": "mlb_postseason",
    "ワールドシリーズ": "mlb_postseason",
    "DH": "mlb_position",
    "指名打者": "mlb_position",
    "先発": "mlb_position",
}

STYLE = """
<style>
  .yt-link { display:inline-flex; align-items:center; gap:.35rem;
    margin-top:.4rem; font-size:.8rem; color:var(--accent);
    text-decoration:none; border:1px solid var(--accent-dim);
    border-radius:6px; padding:.2rem .5rem; }
  .yt-link:hover { background:var(--accent-dim); }
  .yt-channel { margin:2rem 0; padding:1rem; border:1px solid var(--border);
    border-radius:10px; background:var(--surface); }
  .yt-channel a { color:var(--accent); }
  .yt-channel p { margin:.3rem 0 0; font-size:.85rem; color:var(--text-dim); }
  .ch-list { list-style:none; margin:.6rem 0 0; padding:0; }
  .ch-list li { padding:.35rem 0; border-top:1px solid var(--border); }
  .ch-list li:first-child { border-top:0; }
  .ch-list span { display:block; font-size:.78rem; color:var(--text-dim); }
</style>
"""

FEED_DAYS = 14


def feed_is_alive(path, now=None) -> bool:
    """配信（RSS）の最新の回が FEED_DAYS 日以内か。回が無い・読めない時は False。"""
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8")
        if "<item>" not in text:
            return False
        items = text[text.index("<item>"):]
        dates = re.findall(r"<pubDate>([^<]+)</pubDate>", items) or re.findall(r"<lastBuildDate>([^<]+)<", text)
        newest = max(parsedate_to_datetime(d.strip()) for d in dates)
        return (now or datetime.now(timezone.utc)) - newest <= timedelta(days=FEED_DAYS)
    except (OSError, ValueError, TypeError):
        return False


def episodes_are_alive(folder, now=None) -> bool:
    """回の置き場（YYYY-MM-DD.mp3）の最新が FEED_DAYS 日以内か。毎日の公開では配信のファイルがこの処理より後にできるので、置き場で見る。"""
    days = sorted(p.stem for p in pathlib.Path(folder).glob("????-??-??.mp3"))
    if not days:
        return False
    newest = datetime.strptime(days[-1], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - newest <= timedelta(days=FEED_DAYS)


def load_channels(path: str = "data/channels.json", site=None, now=None, root=".") -> list:
    """
    出し先の一覧。URLが空のものは出さない。

    手元で確かめられたURLだけを置いている。SNSのアカウント名は
    GitHubのSecretsにあってリポジトリには無いので、埋めるまでは
    その行が出ないだけになる。存在しないURLを踏ませるよりよい。
    """
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return [c for c in (d.get("channels") or []) if c.get("url")
            and (site is None or not c.get("feed") or feed_is_alive(pathlib.Path(site) / c["feed"], now))
            and (site is None or not c.get("episodes") or episodes_are_alive(pathlib.Path(root) / c["episodes"], now))]


def channel_block(channels: list) -> str:
    """
    どこで見られるかを、1か所にまとめて出す。

    なぜ要るのか:
      YouTubeの説明文にはサイトのURLが載っている。サイトの用語集からは
      動画へ行ける。だがそれ以外は繋がっていなかった。
      同じ内容を7本の動画と音声とSNSで出しているのに、どれか1つに
      辿り着いた人は、他があることを知らないまま帰っていた。

      好きな形で受け取れる方を選んでもらう。押し付けずに、並べておく。
    """
    if not channels:
        return ""
    rows = []
    for c in channels:
        rows.append(
            f'  <li><a href="{c["url"]}" target="_blank" rel="noopener">'
            f'{c["name"]}</a><span>{c.get("what", "")}</span></li>')
    return ('<div class="yt-channel">' + chr(10)
            + "  <strong>コレスポは、こちらでも出しています</strong>" + chr(10)
            + '  <ul class="ch-list">' + chr(10)
            + chr(10).join(rows) + chr(10)
            + "  </ul>" + chr(10)
            + '  <p style="margin-top:.9rem"><a href="/about.html#works">制作者のほかの作品</a></p>' + chr(10)
            + "</div>" + chr(10))


def load_published(path: str) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("assets") or {}
    except (json.JSONDecodeError, OSError):
        return {}


def inject_glossary(html: str, published: dict) -> tuple:
    """用語ごとに、その用語を扱った動画へのリンクを <dd> の末尾へ足す"""
    count = 0

    def repl(m):
        nonlocal count
        term, dd_open, body, dd_close = m.groups()
        topic = None
        for key, t in TERM_TO_TOPIC.items():
            if key in term:
                topic = t
                break
        if not topic or topic not in published:
            return m.group(0)
        url = published[topic].get("url")
        if not url:
            return m.group(0)
        count += 1
        link = (f'<a class="yt-link" href="{url}" target="_blank" '
                f'rel="noopener">▶ 動画で見る</a>')
        return f"{term}{dd_open}{body}{link}{dd_close}"

    html = re.sub(r"(<dt>[^<]*</dt>\s*)(<dd[^>]*>)(.*?)(</dd>)",
                  repl, html, flags=re.S)
    return html, count


def add_channel_block(html: str, block: str = "") -> str:
    """チャンネルへの導線を、本文の末尾(戻るリンクの手前)へ置く"""
    if "yt-channel" in html or not block:
        return html
    if "</head>" in html and "ch-list" not in html:
        html = html.replace("</head>", STYLE + "</head>", 1)
    # The back link is at the top of some interactive pages: do not put promotions before the content.
    m = re.search(r'<a class="back"', html)
    if m and '<h1' not in html[:m.start()]:
        m = None
    if m:
        return html[:m.start()] + block + html[m.start():]
    if '<footer class="site-footer">' in html:
        return html.replace('<footer class="site-footer">', block + '<footer class="site-footer">', 1)
    return html.replace("</body>", block + "</body>", 1)


def add_site_theme(html: str) -> str:
    """Shared assets also apply to nested archive and player pages."""
    if '</head>' not in html or 'site-theme.js' in html:
        return html
    assets = ('<script src="/site-theme.js"></script>\n'
              '<link rel="stylesheet" href="/site-theme.css">\n')
    return html.replace('</head>', assets + '</head>', 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", default="public")
    parser.add_argument("--published", default="data/published_assets.json")
    parser.add_argument("--channels", default="data/channels.json")
    args = parser.parse_args()

    site = pathlib.Path(args.site)
    if not site.exists():
        print(f"[info] {site} が無いためスキップします")
        return

    published = load_published(args.published)
    print(f"[info] 投稿済みの資産動画: {len(published)}本")
    channels = load_channels(args.channels, site)
    block = channel_block(channels)
    print(f"[info] 出し先: {', '.join(c['name'] for c in channels) or 'なし'}")

    # 用語集: 用語ごとのリンク
    g = site / "glossary.html"
    if g.exists() and published:
        html = g.read_text(encoding="utf-8")
        if "</head>" in html and "yt-link" not in html:
            html = html.replace("</head>", STYLE + "</head>", 1)
        html, n = inject_glossary(html, published)
        html = add_channel_block(html, block)
        g.write_text(html, encoding="utf-8")
        print(f"[info] 用語集に{n}件の動画リンクを差し込みました")

    # 主要ページ: チャンネルへの導線
    #
    # 以前は用語集と3ページだけだった。いちばん人が来るトップページに
    # 出し先が1つも載っていなかったので、そこを含めて主要ページに置く。
    added = []
    for name in ("index.html", "about.html", "quiz.html", "lineup.html",
                 "score.html", "soccer.html", "glossary.html"):
        p = site / name
        if not p.exists():
            continue
        html = p.read_text(encoding="utf-8")
        new = add_channel_block(html, block)
        if new != html:
            p.write_text(new, encoding="utf-8")
            added.append(name)
    if added:
        print(f"[info] チャンネル導線を追加: {', '.join(added)}")

    # 絶対パスなら、日別/選手ページでも同じアイコンを参照できる。
    for page in site.rglob('*.html'):
        html = page.read_text(encoding='utf-8')
        original = html
        if not re.search(r'rel=[\"\']icon[\"\']', html) and '</head>' in html:
            html = html.replace('</head>', '<link rel="icon" type="image/png" sizes="96x96" href="/icons/icon-96.png">\n</head>', 1)
        html = add_site_theme(html)
        if html != original:
            page.write_text(html, encoding='utf-8')


if __name__ == "__main__":
    main()
