"""長編のサムネイル（1280×720）。全部の長編で同じ形にする。

11/30 本人「長編のサムネどれも腕が無いんですけど！？」「サムネ周り、タイトルとかも改善して」。
前の形の問題:
  ・立ち絵に腕が無い（体に眉・目・口だけを重ねていた。11/22 にも同じ指摘）
  ・2人が小さく棒立ち。表情も腕の動きも無い
  ・字が多く小さい。「破／り」のように言葉の途中で折れる
いまの形（12/30 本人「濃いめいいね」「フォントが簡素な気がする」）:
  ・背景に、本編と同じ架空の試合の1コマを透かす。選手が見えるよう、字は下に寄せる
  ・見出しは極太の Dela Gothic One を斜めに。白い行と、大きい黄色の行（数字の入る行か最後の行）
  ・その下に赤い札で補足を1行（一覧の小ささでも読める字で）。左上に「何の回か（札）・期間」。
    番組名は、すぐ下にチャンネル名が出るので置かない（12/30 APSC の助言）
  ・右に2人を大きく。手前のずんだもんが驚き（両腕を上げる）か指さし、めたんは右奥でマイクを持つ
    （めたんを手前にするとずんだもんの顔が隠れ、めたんの指さしは手前の腕に隠れるため）
  ・右下は再生時間の表示と重なるので、字を置かない（立ち絵だけ）
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import caption_breaks
import match_ground
import video_common as vc

W, H = 1280, 720
BG = (11, 14, 20)
TEXT = (242, 240, 230)
DIM = (176, 184, 200)
ACCENT = (255, 176, 32)
JP = (73, 197, 182)
INK = (8, 10, 15)
SPORT_COLOR = {"soccer": (120, 214, 96), "mlb": ACCENT}

TEXT_X = 44
TEXT_W = 740          # 見出しが使ってよい幅（指さしの手の手前まで）
BOTTOM = 608          # 見出しの下端。この下に補足の札
ZUNDA_X = 812         # 上げた手が見出しに掛からない位置
HEAD_FONT = Path(__file__).resolve().parents[1] / "assets/fonts/cover/DelaGothicOne-Regular.ttf"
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


# 背景の場面。（素材, 秒, 切り取る左, 上, 幅の割合）。主役が文字の上・2人の左に来るように選んだ。
PHOTOS = {
    "打つ": ("mlb/wide_homer", 1.5, .10, .14, .85),
    "見送る": ("mlb/wide_homer", 6, .13, .14, .85),
    "打席へ": ("mlb/wide_onway", 6, .14, .10, .85),
    "ブルペン": ("mlb/wide_bullpen", 1.5, .14, .14, .85),
    "ベンチ": ("mlb/wide_dugout", 6, .15, .05, .85),
    "シュート": ("wide_shoot", 6, .03, .12, .85),
    "競り合い": ("wide_header", 6, .15, .12, .85),
    "ドリブル": ("wide_dribble", 6, .13, .12, .85),
    "喜び": ("wide_joy", 6, .08, .10, .85),
}
PICK = {"mlb": ("打つ", "見送る", "打席へ", "ベンチ"), "soccer": ("シュート", "競り合い", "ドリブル", "喜び")}
KITS = {"mlb": ((30, 60, 120), (150, 155, 165)), "soccer": ((34, 74, 170), (238, 238, 238))}


def pick(sport, words):
    """指定の無い回の背景。投手だけの回はブルペン、ほかは見出しの言葉から毎回同じ場面を選ぶ。"""
    if sport == "mlb" and re.search("投手|防御率|奪三振", words) and not re.search("打|OPS", words):
        return "ブルペン"
    return PICK[sport][sum(map(ord, words)) % len(PICK[sport])]


def _photo(sport, name, kits=None):
    """本編と同じ架空の試合の1コマを透かして敷く。文字の後ろ（左下）ほど暗い。"""
    scene, seconds, left, top, k = PHOTOS[name]
    one, two = (tuple(c) for c in (kits or KITS[sport]))
    pic = Image.fromarray(match_ground.frame(scene, seconds, one, two).astype("uint8"))
    w, h = pic.size
    pic = pic.crop((int(left * w), int(top * h), int((left + k) * w), int((top + k) * h))).resize((W, H), Image.LANCZOS)
    # 素材はぼかしてあるので、選手の輪郭を少し立てて明るくする（一覧の小ささで場面が分かるように）。
    pic = ImageEnhance.Brightness(pic.filter(ImageFilter.UnsharpMask(6, 130, 2))).enhance(1.22)
    x = np.linspace(0, 1, W)[None, :, None]
    y = np.linspace(0, 1, H)[:, None, None]
    dark = (np.interp(x, (0, .5, .72, 1), (.95, .8, .2, .05))
            * np.interp(y, (0, .12, .32, .55, 1), (.35, .08, .0, .55, .86)))
    show = 1 - dark
    im = Image.fromarray((np.asarray(pic, float) * show + np.array(BG) * (1 - show)).astype("uint8")).convert("RGBA")
    _glow(im, (1010, 330), 280, SPORT_COLOR.get(sport, ACCENT))
    return im


@functools.lru_cache(maxsize=64)
def head_font(size):
    return ImageFont.truetype(str(HEAD_FONT), size)


def _has(ch):
    """見出しの書体にその字があるか（無い字は四角で出る）。"""
    f = head_font(40)
    return ch.isspace() or bytes(f.getmask(ch)) != bytes(f.getmask("\uffff"))


def _width(text, size):
    """斜めにして詰めた1行の幅。"""
    return sum(head_font(size).getlength(c) for c in text) - size * .07 * (len(text) - 1) + size * .34


def head_lines(text, max_lines=2, top=150):
    """文節で折る。言葉の途中では折らない。収まる一番大きい字を選ぶ。"""
    if isinstance(text, (list, tuple)):
        return [str(t) for t in text if t]
    for lines in (max_lines, max_lines + 1):
        for size in range(top, 71, -8):
            try:
                rows = caption_breaks.wrap(text, lambda t: _width(t, size), TEXT_W)
            except ValueError:
                continue
            if len(rows) <= lines:
                return rows
    raise ValueError(f"見出しが3行に収まりません: {text}")


def _row(text, size, fill):
    """見出しの1行。極太・斜め・縦に少し伸ばす・上から下へ色を変える・濃い縁と影。"""
    k, shear, tall = 2, .16, 1.15
    big = size * k
    f = head_font(big) if all(map(_has, text)) else vc.font(int(big * .96))
    edge, pad = int(big * .10), int(big * .10) + 34
    xs, x = [], 0
    for ch in text:
        xs.append(x)
        x += f.getlength(ch) - big * .07
    _, up, _, low = f.getbbox(text)
    w, h = int(x + big * .1) + 2 * pad, low - up + 2 * pad

    def mask(stroke):
        m = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(m)
        for at, ch in zip(xs, text):
            d.text((pad + at, pad - up), ch, font=f, fill=255, stroke_width=stroke)
        return m

    im = Image.new("RGBA", (w, h))
    im.paste((0, 0, 0, 255), (8, 12), mask(edge).filter(ImageFilter.GaussianBlur(7)))
    im.paste((10, 14, 24, 255), (0, 0), mask(edge))
    t = np.clip((np.arange(h) - pad) / max(1, h - 2 * pad), 0, 1)[:, None, None]
    color = np.array(fill[0]) * (1 - t) + np.array(fill[1]) * t
    im.paste(Image.fromarray(np.broadcast_to(color, (h, w, 3)).astype("uint8")), (0, 0), mask(0))
    lean = int(h * shear)
    im = im.transform((w + lean, h), Image.AFFINE, (1, shear, -lean, 0, 1, 0), Image.BICUBIC)
    im = im.resize((im.width // k, int(im.height * tall / k)), Image.LANCZOS)
    return im.crop(im.getbbox())


def _fit(text, size, fill):
    while True:
        im = _row(text, size, fill)
        if im.width <= TEXT_W + 20:
            return im
        if size <= 54:
            raise ValueError(f"見出しの1行が長すぎます: {text}")
        size = max(54, min(size - 4, int(size * (TEXT_W + 20) / im.width)))


NUMBER = re.compile(r"[0-9０-９]")


WHITE = ((255, 255, 255), (222, 230, 242))
YELLOW = ((255, 240, 70), (255, 158, 16))


def render(*, sport: str, tag: str, period: str, head, sub: str = "",
           mood: str = "驚き", photo: str = "", kits=None, out=None):
    rows = head_lines(head)
    if photo and photo not in PHOTOS:
        raise ValueError(f"背景の場面がありません: {photo}")
    if shutil.which("ffmpeg"):
        im = _photo(sport, photo or pick(sport, "".join(rows) + sub), kits)
    else:
        print("ffmpeg が無いので、表紙の背景は無地にします")
        im = _background(sport)
    color = SPORT_COLOR.get(sport, ACCENT)

    # 立ち絵。めたんを右奥（右端で少し切れる）、ずんだもんを手前（文字の側）に。
    metan = figure("四国めたん", mood, 730)
    zunda = figure("ずんだもん", mood, 640)
    im.alpha_composite(metan, (W - metan.width + 112, 84))
    im.alpha_composite(zunda, (ZUNDA_X + (24 if mood == "指さし" else 0), 158))

    # 札（何の回か）・期間。
    d = ImageDraw.Draw(im)
    f = vc.font(40)
    x = TEXT_X + d.textlength(tag, font=f) + 36
    d.rounded_rectangle([TEXT_X, 34, x, 96], 12, fill=color)
    d.text((TEXT_X + 18, 65), tag, font=f, fill=INK, anchor="lm")
    if period:
        vc.pop_text(d, (x + 18, 38), period, f, TEXT, stroke=INK, stroke_w=7, shadow=(0, 0, 0))

    # 見出し。下の端から積む。数字の入る行を大きく黄色に（無ければ最後の行）。
    hot = ([i for i, r in enumerate(rows) if NUMBER.search(r)] or [len(rows) - 1])[-1]
    sizes = (190, 128) if len(rows) <= 2 else (136, 96)
    y = BOTTOM if sub else BOTTOM + 82
    for i in reversed(range(len(rows))):
        line = _fit(rows[i], sizes[i != hot], YELLOW if i == hot else WHITE)
        y -= line.height - 8
        im.alpha_composite(line, (TEXT_X - 12, y))
    if y < 104:
        raise ValueError(f"見出しが高すぎます: {rows}")

    if sub:
        d = ImageDraw.Draw(im)
        size = 56
        while size > 24 and d.textlength(sub, font=vc.font(size)) > TEXT_W - 36:
            size -= 2
        f = vc.font(size)
        d.rounded_rectangle([TEXT_X, BOTTOM + 10, TEXT_X + d.textlength(sub, font=f) + 36, BOTTOM + 92], 12, fill=(206, 28, 40))
        d.text((TEXT_X + 18, BOTTOM + 51), sub, font=f, fill="white", anchor="lm")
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
    p.add_argument("--photo", choices=sorted(PHOTOS), default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    if a.doc:
        spec = json.loads(Path(a.doc).read_text(encoding="utf-8"))["cover"]
    else:
        if not (a.sport and a.tag and a.head):
            p.error("--doc か、--sport・--tag・--head が要ります")
        spec = dict(sport=a.sport, tag=a.tag, period=a.period, sub=a.sub, mood=a.mood, photo=a.photo,
                    head=a.head.split("｜") if "｜" in a.head else a.head)
    render(out=a.out, **spec)
    print(a.out)


if __name__ == "__main__":
    main()
