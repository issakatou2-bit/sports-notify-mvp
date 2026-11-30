"""公開済みの長編の表紙を、新しい形（longform_cover）で作り直す。

11/30 本人「長編のサムネどれも腕が無いんですけど！？差し替えできますか？」。
表は data/longform_covers.json（動画ごとの見出し。末尾が「｜」の題は直した題も持つ）。

    python scripts/longform_cover_backfill.py --out build/longform_covers [--offset 0 --limit 23]

描いた絵の一覧（sheet.png）と、reset_thumbnail.py に渡す「動画ID=画像」を pairs.txt、
題を直す「動画ID<TAB>題」を titles.txt に書く。付け直しは reset_thumbnail.py / retitle.py が行う。
使用枠: サムネ1本で約51単位（確認1＋設定50）、題1本で約51単位。
"""
import argparse
import json
from pathlib import Path

from PIL import Image

import longform_cover

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "data/longform_covers.json"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="build/longform_covers")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=0, help="0 なら全部")
    a = p.parse_args()
    rows = json.loads(TABLE.read_text(encoding="utf-8"))["rows"]
    rows = rows[a.offset:a.offset + a.limit] if a.limit else rows[a.offset:]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pairs, titles, thumbs = [], [], []
    for row in rows:
        path = out / f"{row['video_id']}.png"
        thumbs.append(longform_cover.render(out=path, **row["cover"]))
        pairs.append(f"{row['video_id']}={path.as_posix()}")
        if row.get("title"):
            titles.append(f"{row['video_id']}\t{row['title']}")
        print(f"{row['day']} {row['video_id']} {row['cover']['head']}")
    (out / "pairs.txt").write_text("\n".join(pairs) + "\n", encoding="utf-8")
    (out / "titles.txt").write_text("\n".join(titles) + ("\n" if titles else ""), encoding="utf-8")
    cols, tw, th = 4, 480, 270
    sheet = Image.new("RGB", (cols * tw, max(1, (len(thumbs) + cols - 1) // cols) * th), "white")
    for i, im in enumerate(thumbs):
        sheet.paste(im.resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
    sheet.save(out / "sheet.png")
    print(f"{len(pairs)}枚・題{len(titles)}本")


if __name__ == "__main__":
    main()
