"""
公開した MLB の話題ショートごとに、サイトへ「疑問に答えるページ」を1枚作る。

なぜ作るのか（12/4 本人「ぜひ」）:
  店名を知らない人の疑問に答える記事を毎日出し、検索に出る回数を1年で約9倍にした
  寿司店の例を参考にした。コレスポの話題ショートは、確かめた数字と出典を材料に持っている。
  その材料をそのまま、表・出典・動画つきの読み物にする（中身の無いページの量産にはしない）。

材料:
  data/mlb_market_followups.json の events（確かめた数字と出典）
  data/published_videos.json の mlb_market_topic（公開済みの回だけ。非公開・予約前は載せない）

生成物:
  public/topics/{key}.html … 話題ごとのページ
  public/topics/index.html … 一覧

使い方:
  python scripts/generate_topic_pages.py --out-dir public/topics
"""

import argparse
import html
import json
import pathlib
import re

import site_videos
from generate_player_pages import HEAD, STYLE
from site_analytics import analytics_script
from video_visibility import is_public

SITE_URL = "https://collespo.com/"
KIND = "mlb_market_topic"

TOPIC_STYLE = """
  table.rows { width: 100%; border-collapse: collapse; margin: 0.6rem 0 0.8rem; font-size: 0.95rem; }
  table.rows th, table.rows td { border-bottom: 1px solid var(--border); padding: 0.45rem 0.3rem; text-align: left; }
  table.rows th { color: var(--text-dim); font-weight: 500; width: 45%; }
  .sources { font-size: 0.8rem; color: var(--text-dim); }
  .sources a { word-break: break-all; }
  .checked { font-size: 0.8rem; color: var(--text-dim); }
"""

# めたんの話し言葉を、読み物の言い切りへ。数字・固有名詞には触れない。
_ENDINGS = (("のよ。", "。"), ("だったわ。", "だった。"), ("わ。", "。"), ("の。", "。"), ("よ。", "。"), ("ね。", "。"))


def plain(text: str) -> str:
    out = text
    for spoken, written in _ENDINGS:
        out = out.replace(spoken, written)
    return out


def published(ledger: dict) -> dict:
    """話題の鍵 -> 公開済みの台帳の行。予約前・非公開・保留は除く。"""
    rows = {}
    for key, entry in (ledger.get(KIND) or {}).items():
        if (isinstance(entry, dict) and is_public(entry) and not entry.get("held")
                and re.fullmatch(r"[A-Za-z0-9_-]{6,}", str(entry.get("video_id") or ""))
                and key.startswith("followup-")):
            rows[key[len("followup-"):]] = entry
    return rows


def clean_title(title: str) -> str:
    return re.sub(r"\s*#Shorts\s*$", "", title or "").strip()


def render_topic(key: str, data: dict, entry: dict) -> str:
    title = clean_title(entry.get("title") or data.get("title") or key)
    first = plain(data["items"][0]["text"])
    description = f"{first} 確かめた数字と出典を、表と動画でまとめています。"
    head = HEAD.format(
        title=html.escape(f"{title} | コレスポ"),
        description=html.escape(description[:150]),
        canonical=f"{SITE_URL}topics/{key}.html",
        style=STYLE + site_videos.VIDEO_STYLE + TOPIC_STYLE,
        extra_head=site_videos.video_jsonld([entry]) + analytics_script(),
    ).replace('<meta property="og:type" content="profile" />', '<meta property="og:type" content="article" />')
    body = [head, f"<h1>{html.escape(title)}</h1>",
            f'<p class="lead">{html.escape(first)}</p>',
            site_videos.render_videos([entry])]
    for item in data["items"]:
        body.append(f"<h2>{html.escape(item['head'])}</h2>")
        body.append(f"<p>{html.escape(plain(item['text']))}</p>")
        if item.get("rows"):
            body.append('<table class="rows">' + "".join(
                f"<tr><th>{html.escape(str(a))}</th><td>{html.escape(str(b))}</td></tr>"
                for a, b in item["rows"]) + "</table>")
        links = " ".join(f'<a href="{html.escape(u)}" rel="noopener" target="_blank">{i}</a>'
                         for i, u in enumerate(item.get("sources") or [], 1))
        if links:
            body.append(f'<p class="sources">出典（{html.escape(item.get("source_names", ""))}）: {links}</p>')
    body.append(f'<p class="checked">数字を確かめた日: {html.escape(data["checked_on"])}</p>')
    body.append('<p class="lead"><a href="./">ほかの話題を見る</a> ／ <a href="../players/">日本人選手から探す</a></p>')
    body.append("</body></html>")
    return "\n".join(body)


def render_index(rows: list) -> str:
    head = HEAD.format(
        title="MLBの話題を数字で読む | コレスポ",
        description="日本人選手の契約・成績・ロックアウトなど、MLBの話題を確かめた数字と出典でまとめています。",
        canonical=f"{SITE_URL}topics/",
        style=STYLE,
        extra_head=analytics_script(),
    )
    body = [head, "<h1>MLBの話題を数字で読む</h1>",
            '<p class="lead">動画で取り上げた話題を、数字の表と出典つきで読めます。</p>',
            '<ul class="playerlist">']
    for key, title, checked in rows:
        body.append(f'<li><a href="{key}.html">{html.escape(title)}</a>'
                    f'<span class="sub">確かめた日 {html.escape(checked)}</span></li>')
    body += ["</ul>", "</body></html>"]
    return "\n".join(body)


def build(out_dir: pathlib.Path, followups: dict, ledger: dict) -> list:
    rows = []
    events = followups.get("events") or {}
    for key, entry in published(ledger).items():
        data = events.get(key)
        if not data or not data.get("items") or not data.get("checked_on"):
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{key}.html").write_text(render_topic(key, data, entry), encoding="utf-8")
        rows.append((key, clean_title(entry.get("title") or data.get("title") or key), data["checked_on"]))
    rows.sort(key=lambda r: r[2], reverse=True)
    if rows:
        (out_dir / "index.html").write_text(render_index(rows), encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="public/topics")
    parser.add_argument("--followups", default="data/mlb_market_followups.json")
    args = parser.parse_args()
    followups = json.loads(pathlib.Path(args.followups).read_text(encoding="utf-8"))
    rows = build(pathlib.Path(args.out_dir), followups, site_videos.load_published_videos())
    print(f"[info] 話題のページを{len(rows)}件生成しました -> {args.out_dir}")


if __name__ == "__main__":
    main()
