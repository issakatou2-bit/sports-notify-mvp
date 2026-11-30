"""長編のサムネイル（1280×720）。全部の長編で同じ形にする。

11/30 本人「長編のサムネどれも腕が無いんですけど！？」「サムネ周り、タイトルとかも改善して」。
前の形の問題:
  ・立ち絵に腕が無い（体に眉・目・口だけを重ねていた。11/22 にも同じ指摘）
  ・2人が小さく棒立ち。表情も腕の動きも無い
  ・字が多く小さい。「破／り」のように言葉の途中で折れる
いまの形:
  ・左に「何の回か（札）・期間」、大きい見出しを2行まで（文節で折る）、小さい補足を1行
  ・右に2人を大きく。手前のずんだもんが驚き（両腕を上げる）か指さし、めたんは右奥でマイクを持つ
    （めたんを手前にするとずんだもんの顔が隠れ、めたんの指さしは手前の腕に隠れるため）
  ・右下は再生時間の表示と重なるので、字を置かない（立ち絵だけ）
"""
from __future__ import annotations

import argparse
import functools
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

import caption_breaks
import video_common as vc

W, H = 1280, 720
BG = (11, 14, 20)
TEXT = (242, 240, 230)
DIM = (176, 184, 200)
ACCENT = (255, 176, 32)
JP = (73, 197, 182)
INK = (8, 10, 15)
SPORT_COLOR = {"soccer": (120, 214, 96), "mlb": ACCENT}

TEXT_X = 64
TEXT_W = 670          # 見出しが使ってよい幅（指さしの手の手前まで）
ZUNDA_X = 760         # 上げた手が見出しに掛からない位置
PORTRAITS = str(Path(__file__).resolve().parents[1] / "assets/portraits")

# 表情は（眉, 目, 口, 右腕, 左腕）。ジト目・三白眼・汗は使わない（本人NG）。
MOODS = {
    # めたんの「目_笑」は＞＜なので使わない。
    "驚き": {"ずんだもん": ("上げ", "見開", "大", "上げ", "上げ"),
           "四国めたん": ("基本", "開", "笑", "基本", "基本")},
    "指さし": {"ずんだもん": ("上げ", "開", "大", "指", "基本"),
            "四国めたん": ("基本", "開", "笑", "基本", "基本")},
    "残念": {"ずんだもん": ("困り", "開", "閉", "考え", "基本"),
           "四国めたん": ("困り", "開", "閉", "考え", "基本")},
}


@functools.lru_cache(maxsize=16)
def figure(who: str, mood: str, height: int):
    """腕つきの全身。部品が欠けていたら止める（腕の無い絵を出さない）。"""
    parts = vc._parts(who, PORTRAITS)
    if not parts or "1枚" in parts:
        raise RuntimeError(f"{who} の部品がありません")
    tags = MOODS[mood][who]
    art = parts["体"]
    # 腕を先に。顔は腕の上（配布元の重ね順）。
    for group, tag in (("右腕", tags[3]), ("左腕", tags[4]),
                       ("眉", tags[0]), ("目", tags[1]), ("口", tags[2])):
        part = (parts.get(group) or {}).get(tag)
        if part is None:
            raise RuntimeError(f"{who} の {group}_{tag} がありません")
        art = Image.alpha_composite(art, part)
    art = art.crop(art.getbbox())
    k = height / art.height
    return art.resize((max(1, int(art.width * k)), height), Image.LANCZOS)


def _glow(im, center, radius, color):
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, y = center
    d.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color + (70,))
    im.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius // 3)))


def _background(sport: str):
    im = Image.new("RGBA", (W, H), BG + (255,))
    d = ImageDraw.Draw(im)
    # 斜めの細い帯。動きを少しだけ。
    for i in range(-H, W, 46):
        d.line([(i, H), (i + H, 0)], fill=(16, 20, 29, 255), width=18)
    _glow(im, (1010, 330), 330, SPORT_COLOR.get(sport, ACCENT))
    return im


def head_lines(d, text, max_lines=2, sizes=(150, 138, 124, 112, 100, 92, 84, 78)):
    """文節で折る。言葉の途中では折らない。収まる一番大きい字を選ぶ。"""
    if isinstance(text, (list, tuple)):
        rows = [str(t) for t in text if t]
        for size in sizes:
            if all(d.textlength(r, font=vc.font(size)) <= TEXT_W for r in rows):
                return size, rows
        return sizes[-1], rows
    # 2行で収まる一番大きい字。無理なら3行（長い名前が2つ並ぶ回）。
    for lines in (max_lines, max_lines + 1):
        for size in sizes:
            f = vc.font(size)
            try:
                rows = caption_breaks.wrap(text, lambda s: d.textlength(s, font=f), TEXT_W)
            except ValueError:
                continue
            if len(rows) <= lines:
                return size, rows
    raise ValueError(f"見出しが3行に収まりません: {text}")


NUMBER = re.compile(r"[0-9０-９]")


def render(*, sport: str, tag: str, period: str, head, sub: str = "",
           mood: str = "驚き", out=None):
    im = _background(sport)
    color = SPORT_COLOR.get(sport, ACCENT)

    # 立ち絵。めたんを右奥（右端で少し切れる）、ずんだもんを手前（文字の側）に。
    metan = figure("四国めたん", mood, 820)
    zunda = figure("ずんだもん", mood, 740)
    im.alpha_composite(metan, (W - metan.width + 120, 40))
    im.alpha_composite(zunda, (ZUNDA_X + (24 if mood == "指さし" else 0), 112))

    d = ImageDraw.Draw(im)
    # 札（何の回か）と期間。
    f = vc.font(46)
    bw = d.textlength(tag, font=f) + 40
    d.rounded_rectangle([TEXT_X, 42, TEXT_X + bw, 42 + 72], 14, fill=color)
    d.text((TEXT_X + 20, 42 + 6), tag, font=f, fill=INK)
    if period:
        vc.pop_text(d, (TEXT_X + bw + 22, 50), period, vc.font(44), TEXT,
                    stroke=INK, stroke_w=6)

    # 見出し。数字の入る行を目立つ色に（無ければ最後の行）。
    size, rows = head_lines(d, head)
    hot = [i for i, r in enumerate(rows) if NUMBER.search(r)] or [len(rows) - 1]
    y = {1: 200, 2: 150}.get(len(rows), 136)
    for i, row in enumerate(rows):
        vc.pop_text(d, (TEXT_X, y), row, vc.font(size),
                    ACCENT if i == hot[-1] else TEXT,
                    stroke=INK, stroke_w=12, shadow=(0, 0, 0), shadow_off=(7, 8))
        y += size + 22
    # 補足は番組名に重ならないときだけ（見出しが3行の回は省く）。
    if sub and y + 10 + 50 <= H - 104:
        s = 50
        while s > 30 and d.textlength(sub, font=vc.font(s)) > TEXT_W:
            s -= 4
        vc.pop_text(d, (TEXT_X, y + 10), sub, vc.font(s), DIM,
                    stroke=INK, stroke_w=7, shadow=(0, 0, 0))
    vc.pop_text(d, (TEXT_X, H - 92), "コレスポ", vc.font(52), JP,
                stroke=INK, stroke_w=8, shadow=(0, 0, 0))
    im = im.convert("RGB")
    if out:
        im.save(out)
    return im


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--doc", help="台本（dialogue.json）。中の cover を使う")
    p.add_argument("--sport", choices=sorted(SPORT_COLOR))
    p.add_argument("--tag")
    p.add_argument("--period", default="")
    p.add_argument("--head", help="見出し。｜で行を指定できる")
    p.add_argument("--sub", default="")
    p.add_argument("--mood", choices=sorted(MOODS), default="驚き")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    if a.doc:
        spec = json.loads(Path(a.doc).read_text(encoding="utf-8"))["cover"]
    else:
        if not (a.sport and a.tag and a.head):
            p.error("--doc か、--sport・--tag・--head が要ります")
        spec = dict(sport=a.sport, tag=a.tag, period=a.period, sub=a.sub, mood=a.mood,
                    head=a.head.split("｜") if "｜" in a.head else a.head)
    render(out=a.out, **spec)
    print(a.out)


if __name__ == "__main__":
    main()
