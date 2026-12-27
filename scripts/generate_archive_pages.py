"""
archive/*.json から、日付ごとの静的HTMLページを生成する。

なぜ静的ページにするのか:
  これまでアーカイブは archive.html が JavaScript で JSON を読み込んで
  表示する作りだった。この方式だとURLが1つしか存在しないため、
  何日分データが溜まっても検索エンジンからは「1ページのサイト」に見える。
  日付ごとに独立したURL(/archive/2026-07-28.html)を持たせることで、
  「ホワイトソックス アストロズ 7/28」のような検索に個別にヒットしうる
  状態を作る。ページ数だけで検索掲載やAdSense承認が決まるわけではない。

生成物:
  public/archive/YYYY-MM-DD.html  … 各日のページ(JSON-LD構造化データ入り)
  public/archive/index.html       … 日付一覧ページ
  public/archive/index.json       … 日付一覧(既存のarchive.htmlが参照する)

使い方:
  python3 scripts/generate_archive_pages.py --archive-dir archive --out-dir public/archive
"""

import argparse
import html
import json
import pathlib
import re
from datetime import datetime

import site_videos
from site_analytics import analytics_script
from site_theme import THEME_HEAD

SITE_URL = "https://collespo.com/"

# archive/2026-07-28.json のような命名だけを対象にする(index.json等を除外するため)
DATE_FILE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.json$")

STYLE = """
  :root {
    color-scheme: dark;
    --bg: #0B0E14;
    --surface: #12161F;
    --surface-raised: #171C27;
    --border: #232838;
    --text: #F2F0E6;
    --text-dim: #8891A3;
    --accent: #FFB020;
    --jp: #49C5B6;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0 auto;
    padding: 1.5rem 1.25rem 3rem;
    max-width: 720px;
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Hiragino Sans", sans-serif;
    line-height: 1.8;
  }
  a { color: var(--accent); }
  .home-link {
    display: inline-block;
    font-size: 0.85rem;
    color: var(--text-dim);
    text-decoration: none;
    margin-bottom: 1.2rem;
  }
  h1 {
    font-family: 'Oswald', sans-serif;
    font-size: 1.5rem;
    color: var(--accent);
    margin: 0 0 0.3rem;
  }
  .lead { color: var(--text-dim); font-size: 0.85rem; margin: 0 0 2rem; }
  .game {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1.1rem 1.2rem;
    margin-bottom: 1.5rem;
  }
  .game h2 {
    font-size: 1.15rem;
    margin: 0 0 0.4rem;
  }
  .time {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    color: var(--text-dim);
  }
  .result {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.95rem;
    color: var(--text);
    background: var(--surface-raised);
    border-radius: 6px;
    padding: 0.5rem 0.8rem;
    margin: 0.6rem 0;
  }
  .result .winner { color: var(--accent); font-family: 'Inter', sans-serif; font-size: 0.8rem; }
  .badges { margin: 0.5rem 0 0.8rem; }
  .badge {
    display: inline-block;
    font-size: 0.72rem;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-raised);
    color: var(--text-dim);
    margin-right: 6px;
  }
  .badge.jp { color: var(--jp); border-color: var(--jp); }
  .summary { font-size: 0.95rem; margin: 0 0 0.9rem; }
  .watch { font-size: 0.85rem; margin: 0.6rem 0 0; }
  .ad-label { display: inline-block; margin-left: 6px; font-size: 9.5px;
              color: var(--text-dim); border: 1px solid var(--border);
              border-radius: 3px; padding: 1px 5px; vertical-align: middle; }
  mark { background: linear-gradient(transparent 58%, rgba(255,176,32,0.32) 58%);
         color: var(--text); font-weight: 600; padding: 0 1px; }
  ul.reasons { padding-left: 1.1rem; margin: 0; }
  ul.reasons li { font-size: 0.87rem; color: var(--text-dim); }
  /* ライバル関係の由来。理由の一部だが、読み物として少し目立たせる */
  .origin { display: block; margin-top: 0.2rem; padding-left: 0.6rem;
            border-left: 2px solid var(--accent-dim);
            color: var(--text); font-size: 0.86rem; line-height: 1.65; }
  /* その日の動画。縦型ショートなので、横幅を絞って中央に置く */
  .day-video { margin: 1.2rem 0 1.8rem; }
  .day-video h2 { font-size: 1rem; color: var(--accent); margin: 0 0 .5rem; }
  .day-video iframe { width: 100%; max-width: 320px; aspect-ratio: 9 / 16;
    border: 0; border-radius: 10px; display: block; }
  .day-video p { margin: .6rem 0 0; font-size: .85rem; }
  .day-video a { color: var(--accent); }
  .video { margin-top: 1rem; }
  .video iframe {
    width: 100%;
    aspect-ratio: 16 / 9;
    border: 0;
    border-radius: 8px;
  }
  .video p { font-size: 0.78rem; color: var(--text-dim); margin: 0.4rem 0 0; }
  nav.pager {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    margin-top: 2.5rem;
    font-size: 0.85rem;
  }
  nav.pager span { color: var(--text-dim); }
  ul.datelist { list-style: none; padding: 0; }
  ul.datelist li {
    border-bottom: 1px solid var(--border);
    padding: 0.7rem 0;
  }
  ul.datelist .sub { display: block; font-size: 0.8rem; color: var(--text-dim); }
"""

# その日ページに並べる動画。
#
# 以前は「注目試合」と「日本人選手の成績」の2つだけを見ていた。
# その頃はその2本しか無かったが、今は1日7本出している。
# 残りの5本はどこからも辿れず、作った日にしか存在しない扱いになっていた。
# 検索から入ってくるのはこのページなので、その日の分は全部ここに置く。
DAY_VIDEO_KINDS = (
    ("daily", "この日の注目試合(MLB)"),
    ("daily_soccer", "この日の注目試合(欧州サッカー)"),
    ("morning", "この日の日本人選手の成績"),
    ("morning_player", "この日の1人"),
    ("morning_voices", "この日のコメント欄"),
    ("morning_local", "この日の現地での注目度"),
    ("morning_press", "この日の現地の報道"),
    # 記録の名前は "morning_postseason"。"postseason" で引いていたため、
    # 9/2から進出争いの動画が1本もこのページに載っていなかった。
    # 見出しは時期で変わるので、動画の題から決める（_day_label）。
    ("morning_postseason", "この日の進出争い"),
    ("soccer_race", "この日の欧州サッカー順位争い"),
    # 9/14から長編は「数字で」の回。海外の反応ではない。
    ("longform", "この日の長編（3分）"),
)


def _day_label(kind: str, label: str, video: dict) -> str:
    """時期で変わる見出し。**題に「進出争い」が無ければポストシーズン。**"""
    if kind == "morning_postseason" and "進出争い" not in (
            video.get("title") or "進出争い"):
        return "この日のポストシーズン"
    return label


def load_published_videos(path: str = "data/published_videos.json") -> dict:
    """日付ものの動画の投稿記録。無ければ空(その場合は何も埋め込まない)。"""
    return site_videos.load_published_videos(path)


def is_scheduled(entry: dict) -> bool:
    """
    まだ公開時刻が来ていない動画かどうか。

    予約投稿は公開時刻まで非公開のままなので、それを知らずに並べると
    リンクを踏んだ人が見られない動画に当たる。埋め込まない方がよい。
    読めない値は予約時刻を判断できない。一覧への採用は別途
    video_visibility.exclusion_reasonで不正な予約記録を除外する。
    """
    import video_visibility
    return video_visibility.is_scheduled(entry)


HEAD_TMPL = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{title}</title>
<meta name="description" content="{description}" />
<link rel="canonical" href="{canonical}" />
<!-- 個別ページが共有されたときもカードが出るようにする。
     og:title / og:description はページごとの値をそのまま使い、
     画像だけ共通のものを指す。 -->
<meta property="og:type" content="article" />
<meta property="og:site_name" content="コレスポ" />
<meta property="og:locale" content="ja_JP" />
<meta property="og:url" content="{canonical}" />
<meta property="og:title" content="{title}" />
<meta property="og:description" content="{description}" />
<meta property="og:image" content="https://collespo.com/icons/og-image.png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{title}" />
<meta name="twitter:description" content="{description}" />
<meta name="twitter:image" content="https://collespo.com/icons/og-image.png" />
<link rel="apple-touch-icon" href="{root}icons/icon-192.png" />
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@500;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-3009257813842371"
     crossorigin="anonymous"></script>
<style>{style}</style>
{extra_head}
</head>
<body>
<a class="home-link" href="{root}">&larr; コレスポ トップへ</a>
""".replace('</head>', THEME_HEAD + '\n</head>')


def parse_date_files(archive_dir: pathlib.Path) -> list:
    """archive配下の YYYY-MM-DD.json を、日付の新しい順に並べて返す。"""
    entries = []
    for p in sorted(archive_dir.glob("*.json")):
        m = DATE_FILE_RE.match(p.name)
        if not m:
            continue  # index.json など、日付形式でないものは対象外
        try:
            datetime.strptime(p.stem, "%Y-%m-%d")
        except ValueError:
            continue
        entries.append((f"{m.group(1)}-{m.group(2)}-{m.group(3)}", p))
    entries.sort(key=lambda x: x[0], reverse=True)
    return entries


def game_datetime_iso(archive_date: str, start_time_jst: str):
    """
    'MM/DD HH:MM'(JST) と アーカイブ日付から ISO8601(+09:00) を組み立てる。
    アーカイブ日付は「生成日」であり、試合日は基本その翌日になる。年末年始に
    年をまたぐケース(12月生成→1月の試合)があるため、月が巻き戻っていたら
    翌年として扱う。組み立てられない場合はNoneを返す(構造化データ側で省略)。
    """
    if not start_time_jst or " " not in start_time_jst:
        return None
    try:
        md, hm = start_time_jst.split(" ", 1)
        month, day = (int(x) for x in md.split("/"))
        hour, minute = (int(x) for x in hm.split(":"))
        year, arc_month, _ = (int(x) for x in archive_date.split("-"))
        if month < arc_month:  # 12月生成 → 1月の試合
            year += 1
        return datetime(year, month, day, hour, minute).strftime(
            "%Y-%m-%dT%H:%M:00+09:00"
        )
    except (ValueError, TypeError):
        return None


def build_jsonld(games: list, archive_date: str) -> str:
    """
    試合ごとの SportsEvent 構造化データを組み立てる。
    データとして確実に持っている項目(名称・開始日時・対戦チーム)だけを書き、
    会場など保持していない情報は捏造しない。Googleはイベントに会場（location）を
    必須としているため、会場を持たない試合は書かない（11/21 Search Consoleの指摘）。
    """
    events = []
    for g in games:
        if not g.get("venue"):
            continue
        iso = game_datetime_iso(archive_date, g.get("start_time_jst"))
        event = {
            "@context": "https://schema.org",
            "@type": "SportsEvent",
            "name": g.get("matchup", ""),
            "sport": "Baseball" if g.get("league") == "MLB" else "Soccer",
            "competitor": [
                {"@type": "SportsTeam", "name": g.get("home_team_name", "")},
                {"@type": "SportsTeam", "name": g.get("away_team_name", "")},
            ],
        }
        if iso:
            event["startDate"] = iso
        event["location"] = {"@type": "Place", "name": g["venue"]}
        events.append(event)
    if not events:
        return ""
    return (
        '<script type="application/ld+json">'
        + json.dumps(events, ensure_ascii=False).replace("<", "\\u003c")
        + "</script>"
    )


def render_badges(g: dict) -> str:
    badges = []
    for p in g.get("jp_starters") or []:
        badges.append(
            f'<span class="badge jp">JP先発: {html.escape(p.get("name", ""))}</span>'
        )
    if g.get("same_division"):
        badges.append('<span class="badge">同地区対決</span>')
    if g.get("rivalry_type") == "historic":
        badges.append('<span class="badge">伝統の好カード</span>')
    if g.get("rivalry_type") == "city":
        badges.append('<span class="badge">同都市対決</span>')
    badges.append(f'<span class="badge">{html.escape(g.get("league", ""))}</span>')
    return '<div class="badges">' + "".join(badges) + "</div>"


def team_badge_html(abbr, color) -> str:
    if not abbr or not color:
        return ""
    r, g, b = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    fg = "#111" if luminance > 0.6 else "#fff"
    return (
        f'<span style="display:inline-flex;align-items:center;justify-content:center;'
        f'width:26px;height:18px;border-radius:4px;background:{color};color:{fg};'
        f"font-family:'JetBrains Mono',monospace;font-size:9px;font-weight:600;"
        f'margin-right:4px;">{html.escape(abbr)}</span>'
    )


def render_game(g: dict) -> str:
    parts = ['<article class="game">']
    home_badge = team_badge_html(g.get("home_abbr"), g.get("home_color"))
    away_badge = team_badge_html(g.get("away_abbr"), g.get("away_color"))
    parts.append(
        f'<h2>{home_badge}{html.escape(g.get("home_team_name", ""))} vs '
        f'{away_badge}{html.escape(g.get("away_team_name", ""))}</h2>'
    )
    if g.get("start_time_jst"):
        parts.append(
            f'<div class="time">{html.escape(g["start_time_jst"])} (JST)</div>'
        )

    final_score = g.get("final_score")
    if final_score:
        home_name = g.get("home_team_name", "")
        away_name = g.get("away_team_name", "")
        # 引き分けはサッカーでは3割前後ある。home/awayの2択で書いていたので、
        # 引き分けが away の勝利として表示されていた。
        winner = final_score.get("winner")
        if winner == "home":
            verdict = f"{html.escape(home_name)}勝利"
        elif winner == "away":
            verdict = f"{html.escape(away_name)}勝利"
        else:
            verdict = "引き分け"
        parts.append(
            '<div class="result">'
            f'{html.escape(home_name)} {final_score.get("home")} - '
            f'{final_score.get("away")} {html.escape(away_name)}'
            f'　<span class="winner">{verdict}</span>'
            "</div>"
        )

    parts.append(render_badges(g))

    if g.get("ai_summary"):
        # AIが【】で囲んだ要点だけをマーカー表示にする。
        # 先にエスケープしてからタグを差し込むことで、生成文が
        # そのままHTMLとして解釈されることを防いでいる。
        summary = re.sub(
            r"【([^】]{1,40})】", r"<mark>\1</mark>", html.escape(g["ai_summary"])
        )
        parts.append(f'<p class="summary">{summary}</p>')

    visible_reasons = [
        r for r in g.get("reasons", []) if r.get("visible", True) and r.get("text")
    ]
    if visible_reasons:
        parts.append('<ul class="reasons">')
        for r in visible_reasons:
            # ライバル関係の理由文は「見出し — 由来」の形。動画では尺の都合で
            # 見出ししか出せないが、サイトは長さの制約が無いので由来まで見せる。
            # ここがコレスポで一番「読む価値」のある部分になる。
            head, sep, origin = r["text"].partition(" — ")
            if sep:
                parts.append(
                    f'<li>{html.escape(head)}'
                    f'<span class="origin">{html.escape(origin)}</span></li>'
                )
            else:
                parts.append(f'<li>{html.escape(r["text"])}</li>')
        parts.append("</ul>")

    # MLB公式ハイライト動画。試合終了後の生成でのみIDが入るため、
    # 無ければ何も出さない(過去日のページほど埋まりやすい)。
    video_id = g.get("highlight_video_id")
    if video_id:
        parts.append('<div class="video">')
        parts.append(
            f'<iframe src="https://www.youtube.com/embed/{html.escape(video_id)}" '
            f'title="{html.escape(g.get("matchup", ""))} ハイライト" '
            'loading="lazy" allowfullscreen></iframe>'
        )
        parts.append("<p>MLB公式チャンネルのハイライト映像</p>")
        parts.append("</div>")

    # チャンピオンズリーグは日本ではWOWOWが独占放送しているため、
    # その試合に限って視聴導線を添える(広告リンクであることを明示する)。
    if g.get("league") == "チャンピオンズリーグ":
        parts.append(
            '<p class="watch">日本での中継: '
            '<a href="https://px.a8.net/svt/ejp?a8mat=4B8ACW+2LH2R6+5DFW+5YRHE" '
            'rel="nofollow noopener" target="_blank">WOWOWオンデマンド</a>'
            '<img border="0" width="1" height="1" '
            'src="https://www13.a8.net/0.gif?a8mat=4B8ACW+2LH2R6+5DFW+5YRHE" alt="">'
            '<span class="ad-label">広告</span></p>'
        )

    detail_query = f'{g.get("home_team_name", "")} {g.get("away_team_name", "")} 速報'
    detail_url = "https://search.yahoo.co.jp/search?p=" + detail_query.replace(" ", "+")
    parts.append(
        f'<p><a href="{html.escape(detail_url)}" target="_blank" rel="noopener">'
        "試合経過・詳細を検索(スポナビ等)</a></p>"
    )

    parts.append("</article>")
    return "\n".join(parts)


def is_thin_day(data: dict, day_videos=()) -> bool:
    """注目試合が無い日。読む文が無い（動画があってもリンクだけ）ので、検索には出さない。

    12/17 の点検で、sitemap の 190 URL のうち 21 がこの1行だけのページだった。
    中身の無いページが多いと、サイト全体の評価（AdSense の審査も）を下げる。
    URL は残す（前後の日のリンクが切れないように）が、noindex にして sitemap から外す。
    """
    return not [g for g in data.get("games", []) if g.get("is_notable")]


def thin_robots(games, day_videos) -> str:
    return '<meta name="robots" content="noindex,follow" />\n' if not games else ""


def render_day_page(archive_date: str, data: dict, prev_date, next_date, videos=None) -> str:
    games = [g for g in data.get("games", []) if g.get("is_notable")]
    jp_date = display_date(archive_date, games)

    if games:
        top = games[0].get("matchup", "")
        description = (
            f"{jp_date}にコレスポが選んだ注目試合。{top}"
            + ("ほか、" if len(games) > 1 else "。") +
            "なぜ注目なのかの理由つきで振り返ります。"
        )
    else:
        description = f"{jp_date}の注目試合の記録です。"

    # その日の動画があれば埋め込む。サイトと動画が別々に存在していて
    # 相互に行き来できない状態だったので、ここで繋ぐ。
    # アーカイブページは検索から入ってくる本命なので、効き目が大きい。
    videos = load_published_videos() if videos is None else videos
    day_videos = [entry for date, _, entry in site_videos.published_entries(videos)
                  if date == archive_date]

    head = HEAD_TMPL.format(
        title=html.escape(f"{jp_date}の注目試合" +
                          (f"｜{games[0].get('matchup', '')}" if games else "") + " | コレスポ"),
        description=html.escape(description),
        canonical=f"{SITE_URL}archive/{archive_date}.html",
        root="../",
        style=STYLE + site_videos.VIDEO_STYLE,
        extra_head=thin_robots(games, day_videos) + build_jsonld(games, archive_date) + breadcrumb(archive_date, jp_date)[1]
                   + site_videos.video_jsonld(day_videos) + analytics_script(),
    )

    body = [head]
    body.append(breadcrumb(archive_date, jp_date)[0])
    body.append(f"<h1>{jp_date}の注目試合</h1>")

    body.append(site_videos.render_videos(day_videos))

    body.append(
        f'<p class="lead">{"コレスポが選んだこの日の注目カードです。" if games else "この日に公開した動画です。" if day_videos else ""}'
        f'<a href="./">アーカイブ一覧へ</a></p>'
    )

    if games:
        for g in games:
            body.append(render_game(g))
    elif not day_videos:
        body.append('<p class="lead">この日は注目試合がありませんでした。</p>')

    # 前後の日へのリンク。クローラーが日付ページを辿れるようにする狙いもある
    body.append('<nav class="pager">')
    if prev_date:
        body.append(f'<a href="{prev_date}.html">&larr; {prev_date}</a>')
    else:
        body.append("<span></span>")
    if next_date:
        body.append(f'<a href="{next_date}.html">{next_date} &rarr;</a>')
    else:
        body.append("<span></span>")
    body.append("</nav>")
    body.append("</body></html>")
    return "\n".join(body)


def breadcrumb(archive_date=None, label=None):
    """Visible navigation and structured data describe the same hierarchy."""
    items = [("コレスポ", SITE_URL), ("注目試合アーカイブ", f"{SITE_URL}archive/")]
    if archive_date:
        items.append((label, f"{SITE_URL}archive/{archive_date}.html"))
    links = [f'<a href="{html.escape(url)}">{html.escape(name)}</a>'
             for name, url in items[:-1]]
    nav = ('<nav aria-label="パンくず">' + ' › '.join(links +
           [f'<span aria-current="page">{html.escape(items[-1][0])}</span>']) + '</nav>')
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": url}
        for i, (name, url) in enumerate(items, 1)]}
    script = '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + '</script>'
    return nav, script


def discovery_details(games):
    """Related names aid discovery; affiliation is not proof of participation."""
    matchups, players, leagues = [], [], []
    for game in games:
        if game.get('matchup'):
            matchups.append(str(game['matchup']))
        if game.get('league'):
            leagues.append(str(game['league']))
        for player in (game.get('jp_players') or []) + (game.get('jp_starters') or []):
            name = player.get('name', '') if isinstance(player, dict) else player
            if isinstance(name, str) and name:
                players.append(name)
    return {key: list(dict.fromkeys(values)) for key, values in
            [('matchups', matchups), ('players', players), ('leagues', leagues)]}


def render_index_page(entries: list, summaries: dict, labels: dict = None, details: dict = None) -> str:
    head = HEAD_TMPL.format(
        title="MLB・欧州サッカーの注目試合アーカイブ | コレスポ",
        description="球団・クラブ・日本人選手名から、過去の注目試合を探せます。"
        "コレスポが選んだカードと注目理由、公開済みの関連動画を日ごとに。",
        canonical=f"{SITE_URL}archive/",
        root="../",
        style=STYLE,
        extra_head=breadcrumb()[1] + '<link rel="stylesheet" href="../archive-discovery.css">'
                   '<script src="../archive-discovery.js" defer></script>' + analytics_script(),
    )
    body = [head]
    body.append(breadcrumb()[0])
    body.append('<main class="archive-discovery"><header class="archive-intro">'
                '<p class="archive-eyebrow">MLB / 欧州サッカー</p>'
                '<h1>あの試合を、もう一度。</h1>'
                '<p>注目カードと、その試合を選んだ理由。<br>コレスポの記録を、日付や名前から探せます。</p>'
                '<nav aria-label="関連するページ"><a href="../standings.html">いまの順位を見る →</a>'
                '<a href="../players/">日本人選手の成績を見る →</a></nav></header>'
                '<section class="archive-search" aria-labelledby="archive-search-label" hidden>'
                '<label id="archive-search-label" for="archive-query">球団・クラブ・選手名で絞り込む</label>'
                '<div><input id="archive-query" type="search" placeholder="例：カブス　今永" '
                'aria-describedby="archive-search-help" aria-controls="archive-list">'
                '<button type="button" id="archive-reset">クリア</button></div>'
                '<p id="archive-search-help">複数の言葉はスペースで区切れます。関連する選手名は、出場を保証するものではありません。</p>'
                '<p id="archive-count" role="status" aria-live="polite"></p></section>')
    body.append('<h2 class="archive-list-title">注目試合アーカイブ</h2><ul id="archive-list" class="archive-list">')
    for date_str, _ in entries:
        y, m, d = date_str.split("-")
        label = (labels or {}).get(date_str) or f"{y}年{int(m)}月{int(d)}日"
        item = (details or {}).get(date_str, {})
        matchups = item.get('matchups') or ([summaries[date_str]] if summaries.get(date_str) else [])
        players = item.get('players', [])
        leagues = item.get('leagues', [])
        search = ' '.join([date_str, label] + matchups + players + leagues)
        body.append(f'<li data-archive-entry data-search="{html.escape(search)}">'
                    f'<a class="archive-card" href="{date_str}.html">'
                    f'<span class="archive-date">{html.escape(label)}</span>'
                    f'<span class="archive-leagues">{html.escape(" / ".join(leagues))}</span>'
                    '<h3>' + html.escape(' / '.join(matchups[:2]) or 'この日の記録') + '</h3>')
        if len(matchups) > 2:
            body.append(f'<p>ほか{len(matchups) - 2}カード</p>')
        if players:
            body.append('<p class="archive-players">関連する選手：' + html.escape('・'.join(players)) + '</p>')
        body.append('<span class="archive-open">注目理由と関連動画を読む →</span></a></li>')
    body.append('</ul><p id="archive-empty" hidden>該当する記録がありません。言葉を短くするか、別の名前でお試しください。</p></main>')
    body.append("</body></html>")
    return "\n".join(body)


def display_date(archive_date: str, games: list) -> str:
    """
    ページに出す日付。ファイル名ではなく、実際の試合日(JST)を使う。

    アーカイブのファイル名は生成した日(JST)で、中身はその翌日の試合。
    19時に配信して、扱うのは翌朝から始まる試合なので必ず1日ずれる。
    ファイル名をそのまま見出しにしていたため、
    「2026年8月11日の注目試合」の下に 08/12 の試合が並んでいた。
    YouTubeのタイトルは既に翌日の日付を使っていて、そちらとも
    食い違っていた。

    URLは archive/2026-08-11.html のまま変えない。
    既に検索に載っているものを動かすと、その評価が消える。
    表示だけを実際の試合日に合わせる。

    試合が1件も無ければ、判断材料が無いのでファイル名の日付を使う。
    """
    for g in games:
        s = (g.get("start_time_jst") or "").strip()
        m = re.match(r"(\d{2})/(\d{2})", s)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            year = int(archive_date.split("-")[0])
            # 12月31日の回が1月1日の試合を扱うと、年をまたぐ
            if archive_date[5:7] == "12" and month == 1:
                year += 1
            return f"{year}年{month}月{day}日"
    y, mo, d = archive_date.split("-")
    return f"{y}年{int(mo)}月{int(d)}日"


def render_sitemap(entries: list, site_root: pathlib.Path = None, thin=()) -> str:
    """
    sitemap.xml を組み立てる。日付ページは数が増えていく一方で、トップから
    直接リンクされているわけではないため、クローラーに存在を伝える手段として
    用意する。記録の日付は最終更新日ではないため、lastmodを推測しない。
    """
    urls = [
        (SITE_URL, None),
        (f"{SITE_URL}archive/", None),
        (f"{SITE_URL}glossary.html", None),
        (f"{SITE_URL}soccer.html", None),
        (f"{SITE_URL}score.html", None),
        (f"{SITE_URL}about.html", None),
        (f"{SITE_URL}contact.html", None),
        (f"{SITE_URL}services.html", None),
        (f"{SITE_URL}team-post-guide.html", None),
        (f"{SITE_URL}football-competitions.html", None),
        (f"{SITE_URL}watch-champions-league.html", None),
        (f"{SITE_URL}sports-reading.html", None),
        (f"{SITE_URL}privacy.html", None),
        (f"{SITE_URL}terms.html", None),
        (f"{SITE_URL}standings.html", None),
        (f"{SITE_URL}quiz.html", None),
        (f"{SITE_URL}lineup.html", None),
        (f"{SITE_URL}players/", None),
    ]
    # 選手ページ(generate_player_pages.pyが生成する分)もsitemapに含める。
    # パスは site_root から導出する(固定文字列にすると、実行時の
    # カレントディレクトリ次第で見つからず、静かに漏れてしまうため)。
    players_dir = (site_root or pathlib.Path("public")) / "players"
    if players_dir.exists():
        for f in sorted(players_dir.glob("*.html")):
            if f.name != "index.html":
                urls.append((f"{SITE_URL}players/{f.name}", None))
    # クラブとリーグのページ。
    for folder in ('clubs', 'soccer'):
        directory = (site_root or pathlib.Path("public")) / folder
        if (directory / "index.html").exists():
            urls.append((f"{SITE_URL}{folder}/", None))
            urls += [(f"{SITE_URL}{folder}/{f.name}", None) for f in sorted(directory.glob("*.html")) if f.name != "index.html"]
    # 話題のページ（generate_topic_pages.py、12/4〜）。公開済みの回だけが public/topics にある。
    topics_dir = (site_root or pathlib.Path("public")) / "topics"
    if (topics_dir / "index.html").exists():
        urls.append((f"{SITE_URL}topics/", None))
        for f in sorted(topics_dir.glob("*.html")):
            if f.name != "index.html":
                urls.append((f"{SITE_URL}topics/{f.name}", None))
    thin = set(thin)
    urls += [(f"{SITE_URL}archive/{d}.html", None) for d, _ in entries if d not in thin]

    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for loc, lastmod in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{html.escape(loc)}</loc>")
        if lastmod:
            lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive-dir", default="archive")
    parser.add_argument("--out-dir", default="public/archive")
    parser.add_argument(
        "--site-root",
        default="public",
        help="sitemap.xmlを書き出す先(サイトのルートに相当するディレクトリ)",
    )
    args = parser.parse_args()

    archive_dir = pathlib.Path(args.archive_dir)
    out_dir = pathlib.Path(args.out_dir)
    if not archive_dir.exists():
        raise FileNotFoundError(f"{archive_dir} が見つからないため、公開用一覧は更新しません")

    entries = parse_date_files(archive_dir)
    if not entries:
        raise RuntimeError("アーカイブ対象のJSONがないため、公開用一覧は更新しません")

    # Build navigation only from records that can actually generate a page.
    records = {}
    for date_str, path in entries:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("games"), list) or not all(
                    isinstance(game, dict) for game in data["games"]):
                raise ValueError("games must be a list of objects")
            records[date_str] = data
        except (ValueError, OSError) as error:
            raise RuntimeError(f"{path} の内容を確認してください。公開用一覧は更新しません。") from error
    out_dir.mkdir(parents=True, exist_ok=True)

    # entriesは新しい順。prev/nextは日付の前後で結びたいので、日付昇順の配列も作る
    asc = list(reversed(entries))
    date_to_index = {d: i for i, (d, _) in enumerate(asc)}

    summaries = {}
    # 一覧に出す日付も、ファイル名ではなく実際の試合日にする。
    # 個別ページだけ直すと、一覧では8月11日、開いたら8月12日になる。
    labels = {}
    details = {}
    generated = 0
    thin = set()
    videos = load_published_videos()
    for date_str, path in entries:
        data = records[date_str]

        i = date_to_index[date_str]
        prev_date = asc[i - 1][0] if i > 0 else None
        next_date = asc[i + 1][0] if i + 1 < len(asc) else None

        page = render_day_page(date_str, data, prev_date, next_date, videos)
        (out_dir / f"{date_str}.html").write_text(page, encoding="utf-8")
        generated += 1

        notable = [g for g in data.get("games", []) if g.get("is_notable")]
        day_videos = [e for d, _, e in site_videos.published_entries(videos) if d == date_str]
        if is_thin_day(data, day_videos):
            thin.add(date_str)
        if notable:
            summaries[date_str] = notable[0].get("matchup", "")
        labels[date_str] = display_date(date_str, notable)
        details[date_str] = discovery_details(notable)

    (out_dir / "index.html").write_text(
        render_index_page(entries, summaries, labels, details), encoding="utf-8"
    )
    # 既存のarchive.html(JSで一覧を描画する方)が参照するため、日付一覧も出力する
    (out_dir / "index.json").write_text(
        json.dumps([d for d, _ in entries], ensure_ascii=False), encoding="utf-8"
    )

    print(f"[info] アーカイブページを{generated}件生成しました -> {out_dir}")

    site_root = pathlib.Path(args.site_root)
    site_root.mkdir(parents=True, exist_ok=True)
    (site_root / "sitemap.xml").write_text(
        render_sitemap(entries, site_root, thin), encoding="utf-8"
    )
    (site_root / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8"
    )
    print(f"[info] sitemap.xml / robots.txt を出力しました -> {site_root}")


if __name__ == "__main__":
    main()
