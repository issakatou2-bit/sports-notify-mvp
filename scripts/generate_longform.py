#!/usr/bin/env python3
"""
対話の台本から、16:9の通常動画を作る。

なぜ短編と別の台本にするのか:
  画面の比が違う(1080×1920 と 1920×1080)。座標がまるごと変わるので、
  同じ関数に両方を通すと分岐だらけになる。
  下地・色・フォントは generate_weekly.py と同じものを使う。

画面の作り(初版から作り直した):

    ┌──────────────────────────────────────────┐
    │ 話題                                     │
    │        ┌────────────────────┐            │
    │        │   いま話している    │            │  ← 中央の札
    │  立ち  │   ことの、事実      │  立ち      │
    │  絵    └────────────────────┘  絵        │
    │        ┌────────────────────┐            │
    │        │  台詞               │            │
    │        └────────────────────┘            │
    │ コレスポ                      音声:VOICEVOX│
    └──────────────────────────────────────────┘

  初版は左右に人・下に台詞だけで、**画面の中央が丸ごと空いていた**。
  そして台詞の箱が高さを持たず、3行でフッターに重なり、4行で
  画面の外へ出て、5行を超えたぶんは黙って捨てていた。

  中央の札は、台本を書いたモデルが選ぶ。ただし**中身は選ばせない**。
  中身は generate_dialogue.panels() が事実から組み立てたもので、
  モデルは「どれを出すか」の鍵を指すだけ。画面に映る数字が
  台詞と違う根拠を持つ、ということが起きないようにしてある。

使い方(2段階。短編と同じ流れ):
  python3 scripts/generate_dialogue.py --out build/lf/dialogue.json
  python3 scripts/synthesize_narration.py \
      --narration build/lf/dialogue.json --out-dir build/lf/audio
  python3 scripts/generate_longform.py \
      --dialogue build/lf/dialogue.json --audio-dir build/lf/audio \
      --out build/lf
"""

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from PIL import Image  # noqa: E402

import video_common  # noqa: E402

# 週次動画と同じ寸法・色・フォントを使う。
# 同じチャンネルの通常動画が、2つ別の見た目を持つ理由が無い。
from generate_weekly import (  # noqa: E402
    W, H, FPS, ANIM_END, SURF, TEXT, DIM, ACCENT, JP,
    base, font, wrap,
)

# 話者ごとの色と置き場所。
#
# 左右に分けるのは、聞かなくても誰が喋っているか分かるようにするため。
# 音を切って見ている人には、これしか手がかりが無い。
# flip は左右を反転するか。素材はどちらも同じ向きに描かれているので、
# 片方をそのまま置くと外を向く。内側を向かせる。
# 色はキャラクターのイメージ色（髪の色）にする。
# 台詞の帯と名前の札に使うので、**聞かなくても・読まなくても**
# どちらが喋っているかが色で分かる。
ZUNDA = (150, 222, 130)      # 明るい優しい緑
METAN = (242, 152, 196)      # ピンク

SPEAKERS = {
    3: {"name": "ずんだもん", "color": ZUNDA, "side": "left",
        "flip": True},
    2: {"name": "四国めたん", "color": METAN, "side": "right",
        "flip": False},
}
DEFAULT_SPEAKER = 3

# 画面の割りつけ。ここを1か所にまとめておく。
# 初版は箱の高さを中身から足し算していたので、行が増えると
# 下へ伸びて画面の外に出た。置ける場所を先に決めて、
# 中身をそこへ収めるほうにする。
# 中央の列。**前より横に広げた。**
#
# 台詞が4〜5行になると、目が何度も左右に往復して読みにくい。
# 横に伸ばして縦を詰めると、2〜3行で収まる。
COL_X0, COL_X1 = 400, 1520

# 情報の札は**黒板**にする。
#
# ここは「いま話していることの事実」が出る場所で、台詞の箱とは
# 役目が違う。同じ暗い灰色だと2つの箱が同じものに見えていた。
# 深い緑に木の枠を回すと、板に書いてあるものとして読める。
PANEL_BG = (26, 42, 35)
PANEL_EDGE = (104, 82, 56)
PANEL_Y0, PANEL_Y1 = 92, 604        # 情報の札（画面の上半分）
TALK_Y0, TALK_Y1 = 668, 1004        # 台詞（縦を詰めて横に伸ばした）

# 立ち絵。**全身は要らない。**
# 両端に寄せて、足元は画面の外へ出す。そのぶん顔が大きくなる。
PORTRAIT_H = 900
PORTRAIT_X = 130                    # 左右の中心（前は196）
# 高さ900・幅453のとき、左は -96〜356、右は 1564〜2016。
# 札は 400〜1520 なので重ならない。ここを緩めると被る。
PORTRAIT_BOTTOM = 1080 + 130        # 足元を画面の外へ

TALK_PAD = 28
TALK_SIZES = (46, 40, 34)           # 少し小さく。横に広いので読める
TALK_LEAD = 14                      # 行間

# 名前は台詞の箱の上端に付ける。
#
# 初版は立ち絵の足元に置いていて、フッターと重なっていた。
# 立ち絵を画面の下端まで伸ばすと、そこにはもう場所が無い。
# 箱の上に付けると、名前と台詞が繋がって読める。
NAME_H = 46


def _speaker(seg: dict) -> dict:
    sid = seg.get("speaker")
    return SPEAKERS.get(sid) or SPEAKERS[DEFAULT_SPEAKER]

# ---------------------------------------------------------------------------
# 立ち絵と表情
# ---------------------------------------------------------------------------
#
# 1枚の絵のままだと、3分のあいだ2人が微動だにしない。
# PSDに目(閉じ目つき)・眉・口が別の層で入っていたので、
# build_portrait_parts.py で部品に分けて書き出してある。
#
#   assets/portraits/<名前>/体.png  目_*.png  眉_*.png  口_*.png
#
# 部品はどれも全画面の大きさなので、(0,0)に重ねるだけでよい。
# ずれようがない。

# 表情。(眉, 目, 口) の組み合わせ。
#
# 「ジト目」は、めたんの素材に相当するものが無い(閉じ目の別型しか
# ない)。片方だけ目が閉じる表情になるので、困り顔は
# **眉だけで作る**。素材に無いものを無理に当てない。
# (眉, 目, 口, 右腕, 左腕)。腕まで動かすと、絵がぐっと生きる。
#
# 「問い」と「驚き」を分けてあるのが肝。
#
# 分けていなかったときは、**?で終わる文をすべて驚きにしていた。**
# ずんだもんは聞き手なので台詞のほとんどが問いで、
# 10行中9行が両手を挙げた驚き顔になっていた。
# 台詞は驚いていないのに絵だけ驚いている、という状態。
#
# 問いは眉を上げるだけ。腕は下ろしたまま。
# 驚きは、本当に驚く言葉があるときだけに取っておく。
EXPRESSIONS = {
    "基本": ("基本", "開", "閉", "基本", "基本"),
    "問い": ("上げ", "開", "閉", "基本", "基本"),
    "笑顔": ("基本", "笑", "笑", "基本", "基本"),
    "驚き": ("上げ", "見開", "大", "上げ", "上げ"),
    "困り": ("困り", "開", "閉", "考え", "考え"),
}
DEFAULT_EXPR = "基本"
# ずんだもんの驚きは両手を口元へ。ばんざいは腕と顔の前後関係に違和感がある（12/11 本人）。
SURPRISE_ARMS = {"ずんだもん": ("差分_右腕_口元", "差分_左腕_口元")}

# 台詞から表情を決める言葉。
#
# モデルに選ばせることもできるが、鍵を1つ増やすと台本の書式が
# 増えて、外したときに落ちる場所も増える。書かれた台詞から引く。
# 外しても「基本」に落ちるだけで、壊れない。
NEG_WORDS = video_common.NEG_WORDS
POS_WORDS = (
    "素晴らし", "見事", "最高", "良かった", "よかった", "面白", "楽し",
    "うれし", "嬉し", "完璧", "好調", "快投", "圧巻",
)
SURPRISE_WORDS = ("すごい", "すさまじ", "驚", "まさか", "えっ", "そんなに")


def expression_for(text: str, mood: str = "") -> str:
    """台詞に合う表情。当たらなければ基本。

    順番が大事。**否定を先に見る。**

    語を先勝ちで当てていたら、
    「いい投手ばっかりなのに、打線が点を取らないのだ」で
    ずんだもんが笑顔になった。「いい」に当たったため。
    この文の要点は後半で、「Aはいいのに、Bが悪い」は
    Bの話をしている。

    mood は札から来る（コメントの賛否）。**書かれた語より
    データのほうが確か**なので、否定のコメントを読んでいる間は
    笑顔にしない。
    """
    t = " ".join(str(text or "").split())
    neg = any(w in t for w in NEG_WORDS)
    # 「〜のに、〜ない」の形。前半が肯定でも、言いたいのは後半。
    if "のに" in t and ("ない" in t.split("のに", 1)[1]
                        or "なか" in t.split("のに", 1)[1]):
        neg = True
    pos = any(w in t for w in POS_WORDS)
    if mood == "否定":
        pos = False
        neg = True
    elif mood == "肯定" and not neg:
        pos = True

    if neg:
        return "困り"
    # 「66万回以上も見られてるのだ」の「も」。数のあとに付く「も」は、
    # 多さに驚いている印。これが無いと、驚くべき数字を平然と言う。
    if re.search(r"[0-9０-９万千百]+(?:回|件|人|本|点|勝|試合)?"
                 r"(?:以上|近く|ほど|くらい|余り)?も", t):
        return "驚き"
    if any(w in t for w in SURPRISE_WORDS) or "！" in t or "!" in t:
        return "驚き"
    # ただの問いかけ。眉を上げるだけで、腕は下ろしたまま。
    if t.rstrip().endswith(("？", "?")):
        return "問い"
    if pos:
        return "笑顔"
    return DEFAULT_EXPR


def panel_mood(panel) -> str:
    """いま出ている札から、場の空気を取る。

    コメントの札には賛否が入っている（local_voices が付けている）。
    画面に否定のコメントが出ているあいだ、2人が笑っているのは
    おかしい。取れないときは空で返して、台詞だけで決める。
    """
    p = panel or {}
    if p.get("type") == "quote":
        return str(p.get("tone") or "")
    return ""


_FACE_CACHE: dict = {}
_DARK_CACHE: dict = {}


def _face(who: str, portrait_dir: str, expr: str, blink: bool, mouth: int,
          flip: bool):
    """表情つきの立ち絵。無ければ None。

    組み合わせごとに1度だけ組んで持っておく。3分の動画でも
    出てくる組み合わせは20通りほどしかない。
    """
    ck = (who, portrait_dir, expr, blink, mouth, flip)
    if ck in _FACE_CACHE:
        return _FACE_CACHE[ck]
    # 部品の読み込みは共通のもの。短編も同じところを使う。
    arms = SURPRISE_ARMS.get(who, ()) if expr == "驚き" else ()
    parts = video_common._parts(who, portrait_dir, arms)
    if not parts:
        _FACE_CACHE[ck] = None
        return None

    if "1枚" in parts:
        art = parts["1枚"]
    else:
        br, ey, mo, ra, la = (EXPRESSIONS.get(expr)
                              or EXPRESSIONS[DEFAULT_EXPR])
        if arms:
            ra, la = arms
        if blink:
            ey = "閉"
        # 喋っているあいだだけ口が動く。表情の口は、閉じている
        # ときのぶんとして使う。
        if mouth == 1:
            mo = "開"
        elif mouth >= 2:
            mo = "大"
        art = parts["体"]
        # 腕を先に。顔は腕の上に来る(髪や手が顔にかかる絵があるため、
        # 配布元の重ね順に合わせる)
        for g, tag in (("右腕", ra), ("左腕", la),
                       ("眉", br), ("目", ey), ("口", mo)):
            group = "差分" if tag.startswith("差分_") else g
            part = (parts.get(group) or {}).get(tag)
            if part is not None:
                art = Image.alpha_composite(art, part)

    k = PORTRAIT_H / art.height
    art = art.resize((max(1, int(art.width * k)), PORTRAIT_H), Image.LANCZOS)
    if flip:
        art = art.transpose(Image.FLIP_LEFT_RIGHT)
    _FACE_CACHE[ck] = art
    return art


def _dimmed(art):
    """喋っていない側。消さずに落とす(そこに居るので)。"""
    ck = id(art)
    if ck not in _DARK_CACHE:
        veil = Image.new("RGBA", art.size, (10, 12, 20, 165))
        _DARK_CACHE[ck] = Image.alpha_composite(art, veil)
    return _DARK_CACHE[ck]


BOTH = "両方"

# 冒頭の札では、2人を右へ寄せて並べる。
# 文字は左に置くので、対話中と同じ左右の位置だと大きい文字に被る。
# サムネイルと同じ並びにすると、押して開いた人が見比べられる。
INTRO_ART_X = 1330
INTRO_GAP = 90


def paste_portraits(im, talking: str, portrait_dir: str, state: dict,
                    layout: str = "対話"):
    """2人を貼る。喋っているほうだけ明るい。

    state は {名前: {"expr":…, "blink":bool, "mouth":0〜2}}。
    talking が BOTH なら2人とも明るい(冒頭で同時に喋るとき)。
    立ち絵が無い日は、下地の側で丸と名前を描いてある。
    """
    arts = []
    for s in SPEAKERS.values():
        who = s["name"]
        st = state.get(who) or {}
        art = _face(who, portrait_dir, st.get("expr", DEFAULT_EXPR),
                    bool(st.get("blink")), int(st.get("mouth", 0)),
                    bool(s.get("flip")))
        if art is None:
            continue
        if talking != BOTH and who != talking:
            art = _dimmed(art)
        arts.append((s, art))

    if layout == "冒頭" and arts:
        span = sum(a.width for _, a in arts) - INTRO_GAP * (len(arts) - 1)
        x = INTRO_ART_X - span // 2
        for _, art in arts:
            im.paste(art, (int(x), H - PORTRAIT_H), art)
            x += art.width - INTRO_GAP
        return im

    for s, art in arts:
        x = PORTRAIT_X if s["side"] == "left" else W - PORTRAIT_X
        im.paste(art, (int(x - art.width / 2), H - PORTRAIT_H), art)
    return im


# ---------------------------------------------------------------------------
# 台詞の割りつけ
# ---------------------------------------------------------------------------

def layout_talk(d, text: str):
    """台詞を、置ける高さに収まる形にする。

    戻り値は (文字の大きさ, [1画面ぶんの行, ...])。
    **入り切らなくても捨てない。** 入らなければ画面を分ける。
    初版は lines[:5] で黙って切っていて、長い台詞は
    読み上げだけが続いて画面が止まって見えた。
    """
    import caption_breaks
    import bubble_styles
    if bubble_styles.selected():
        return 36,bubble_styles.page_lines(text,bubble_styles.longform_box(legacy=True))
    avail_w = COL_X1 - COL_X0 - TALK_PAD * 2
    avail_h = TALK_Y1 - TALK_Y0 - TALK_PAD * 2
    for size in TALK_SIZES:
        try:
            lines = caption_breaks.wrap(text,lambda s:video_common.text_width(d,s,font(size)),avail_w) if caption_breaks.enabled() else wrap(d,text,font(size),avail_w)
        except ValueError:continue
        per = max(1, avail_h // (size + TALK_LEAD))
        if len(lines) <= per:
            return size, [lines]
    # いちばん小さくしても入らない。画面を分ける。
    size = TALK_SIZES[-1]
    lines = caption_breaks.wrap(text,lambda s:video_common.text_width(d,s,font(size)),avail_w) if caption_breaks.enabled() else wrap(d,text,font(size),avail_w)
    per = max(1, avail_h // (size + TALK_LEAD))
    if caption_breaks.enabled():
        measure=lambda s:video_common.text_width(d,s,font(size))
        values=caption_breaks.pages(text,fits=lambda s:len(caption_breaks.wrap(s,measure,avail_w))<=per)
        return size,[caption_breaks.wrap(s,measure,avail_w) for s in values]
    return size, [lines[i:i + per] for i in range(0, len(lines), per)]


def paginate(segs: list) -> list:
    """長い台詞を、複数の画面に割る。尺は文字数で按分する。

    音は1つの読み上げのまま。画面だけが途中で切り替わる。
    読んでいるところと画面が合うように、行数ではなく
    文字数で分ける(行によって字数が違うため)。
    """
    from PIL import ImageDraw
    d = ImageDraw.Draw(Image.new("RGB", (W, H)))
    out = []
    for s in segs:
        size, pages = layout_talk(d, s.get("text", ""))
        if len(pages) == 1:
            out.append({**s, "_size": size, "_lines": pages[0], "_share": 1.0})
            continue
        chars = [sum(len(x) for x in pg) or 1 for pg in pages]
        total = sum(chars)
        for pg, c in zip(pages, chars):
            out.append({**s, "_size": size, "_lines": pg,
                        "_share": c / total})
    return out


# ---------------------------------------------------------------------------
# 中央の札
# ---------------------------------------------------------------------------
def _block(d, text, y, y_max, sizes, fill=TEXT, lead=16, dry=False):
    """札の中の文章。置ける高さに収まる大きさを選んで描く。

    札ごとに「何行まで」と決め打ちしていたが、行の長さは日によって
    変わる。高さから決めるほうが外れない。

    dry=True のときは描かずに、書き終わりの y だけ返す。
    札の高さを中身に合わせるための下見に使う。
    """
    x, w = COL_X0 + 40, COL_X1 - COL_X0 - 80
    lines, size = [], sizes[-1]
    for s in sizes:
        lines, size = wrap(d, str(text), font(s), w), s
        if len(lines) * (s + lead) <= y_max - y:
            break
    per = max(1, (y_max - y) // (size + lead))
    for ln in lines[:per]:
        if not dry:
            d.text((x, y), ln, font=font(size), fill=fill)
        y += size + lead
    return y


def _one(d, text, y, size, fill=TEXT, dry=False):
    """1行だけ置く。戻り値は次の y。"""
    if not dry:
        d.text((COL_X0 + 40, y), str(text), font=font(size), fill=fill)
    return y + size + 14


# ---------------------------------------------------------------------------
# 札。すべて「上から順に置いて、書き終わりの y を返す」形にしてある。
#
# 初版は下端を PANEL_Y1 に貼り付けていたので、中身が短い札ほど
# 真ん中に穴が空いた。上から流して、札の高さを中身に合わせる。
# ---------------------------------------------------------------------------

def _panel_score(d, p, y, dry=False):
    inn = p.get("innings") or []
    n = len(inn)
    name_w = 260
    x0 = COL_X0 + 40
    right = COL_X1 - 40
    cell = max(40, min(74, (right - x0 - name_w) / max(1, n + 1)))
    rows = [(p.get("away", ""), "away", p.get("away_score")),
            (p.get("home", ""), "home", p.get("home_score"))]

    for i, ig in enumerate(inn):
        cx = x0 + name_w + cell * i + cell / 2
        t = str(ig.get("num", i + 1))
        if not dry:
            d.text((cx - d.textlength(t, font=font(26)) / 2, y),
                   t, font=font(26), fill=DIM)
    rx = x0 + name_w + cell * n + cell / 2
    if not dry:
        d.text((rx - d.textlength("計", font=font(26)) / 2, y),
               "計", font=font(26), fill=DIM)

    y += 58
    win = None
    a, h = p.get("away_score"), p.get("home_score")
    if isinstance(a, int) and isinstance(h, int):
        win = "away" if a > h else ("home" if h > a else None)
    for nm, side, total in rows:
        col = ACCENT if side == win else TEXT
        f = font(40)
        if not dry:
            nm = nm if d.textlength(nm, font=f) <= name_w - 20 else nm[:7]
            d.text((x0, y), nm, font=f, fill=col)
            for i, ig in enumerate(inn):
                v = ig.get(side)
                t = "-" if v is None else str(v)
                cx = x0 + name_w + cell * i + cell / 2
                fv = font(40)
                d.text((cx - d.textlength(t, font=fv) / 2, y),
                       t, font=fv, fill=TEXT if v else DIM)
            t = "-" if total is None else str(total)
            fb = font(64)
            d.text((rx - d.textlength(t, font=fb) / 2, y - 12),
                   t, font=fb, fill=col)
        y += 96

    if win:
        wn = p.get("away") if win == "away" else p.get("home")
        y = _one(d, f"{wn}の勝ち", y + 6, 38, ACCENT, dry)
    return y


def _panel_views(d, p, y, dry=False):
    y = _block(d, p.get("title", ""), y, y + 190, (42, 36, 32), dry=dry)
    v = int(p.get("views") or 0)
    big = f"{v / 10000:.1f}万回" if v >= 10000 else f"{v:,}回"
    y = _one(d, big, y + 10, 96, ACCENT, dry)
    return _one(d, "再生", y - 6, 32, DIM, dry)


def _panel_quote(d, p, y, dry=False):
    y = _block(d, "「" + str(p.get("text", "")) + "」", y, y + 300,
               (46, 42, 38, 34, 30), dry=dry)
    chips = []
    if p.get("tone"):
        chips.append(p["tone"])
    if p.get("likes"):
        chips.append(f"高評価 {int(p['likes']):,}")
    if p.get("replies"):
        chips.append(f"返信 {int(p['replies'])}")
    if chips:
        y = _one(d, "　·　".join(chips), y + 12, 30, DIM, dry)
    return y


def _panel_stat(d, p, y, dry=False):
    y = _block(d, p.get("name", ""), y, y + 130, (52, 44, 38), dry=dry)
    y = _one(d, p.get("stat", ""), y + 8, 34, DIM, dry)
    y = _one(d, p.get("value", ""), y + 4, 92, ACCENT, dry)
    if p.get("rank"):
        y = _one(d, f"{p['rank']}", y + 6, 40, TEXT, dry)
    # 用語の意味は**画面にだけ**出す。
    #
    # ユーザーの案:「単語とかの意味とか解説は画面に表示させるだけに
    # するとか。気になる人は動画止めて見れればいい」。
    # 声で説明すると、そこで話が止まる。3分の回でそれを何度もやると
    # 用語集を読み上げているのと変わらなくなる。
    if p.get("note"):
        y = _block(d, p["note"], y + 14, y + 140, (30, 26, 22),
                   fill=DIM, dry=dry)
    return y


def _panel_star(d, p, y, dry=False):
    y = _block(d, p.get("name", ""), y, y + 130, (56, 46, 40), dry=dry)
    if p.get("team"):
        y = _block(d, p["team"], y + 4, y + 100, (34, 30), fill=DIM, dry=dry)
    return _block(d, p.get("line", ""), y + 14, y + 200, (46, 40, 34),
                  fill=ACCENT, dry=dry)


def _panel_group(d, p, y, dry=False):
    """何人かの名前と数字を並べる札。

    「30本トリオが完成した」のようなコメントは、**誰のことかが
    画面に出ていないと伝わらない。**口で3人の名前を読み上げても
    耳では残らない。並べて出せば、そのまま伝わる。

    名前を左、数字を右にして1人1行。初版は名前と数字を別々の行に
    置いたので、3人で札からはみ出した。同じ行に置けば収まるし、
    数字が縦に揃うので、誰が上かも見た目で分かる。
    """
    y = _one(d, p.get("head", ""), y, 40, DIM, dry)
    y += 6
    rows = (p.get("rows") or [])[:4]
    fn, fv = font(48), font(52)
    for row in rows:
        name = str(row.get("name", ""))
        val = str(row.get("value", ""))
        if not dry:
            # 数字の場所は動かさない。名前が長い日は名前のほうを詰める。
            vw = d.textlength(val, font=fv)
            room = (COL_X1 - 40 - vw) - (COL_X0 + 40) - 30
            while name and d.textlength(name, font=fn) > room:
                name = name[:-1]
            d.text((COL_X0 + 40, y + 4), name, font=fn, fill=TEXT)
            d.text((COL_X1 - 40 - vw, y), val, font=fv, fill=ACCENT)
        y += 74
    return y


def _panel_topic(d, p, y, dry=False):
    """札が指定されていないとき。空白にはしない。"""
    y = _block(d, p.get("topic") or "MLB", y, y + 260, (56, 48, 40), dry=dry)
    return _one(d, "コレスポ", y + 10, 36, ACCENT, dry)


_PANELS = {"score": _panel_score, "views": _panel_views,
           "quote": _panel_quote, "stat": _panel_stat,
           "star": _panel_star, "topic": _panel_topic,
           "group": _panel_group}

_TITLES = {"score": "回ごとの得点",
           "views": "この日いちばん見られた（MLB公式）",
           "stat": "確かめた数字（MLB公式）",
           "star": "目立った選手",
           "group": "そろっている顔ぶれ（MLB公式）",
           "topic": "今日の話"}


def render_panel(d, panel, topic):
    kind = (panel or {}).get("type")
    if kind not in _PANELS:
        kind, panel = "topic", {"topic": topic}
    fn = _PANELS[kind]
    title = (f"{panel.get('source') or '現地のコメント欄'}（翻訳）"
             if kind == "quote" else _TITLES.get(kind, ""))
    try:
        # 下見。中身の高さを測ってから札の大きさを決める。
        top = PANEL_Y0 + (84 if title else 40)
        bottom = fn(d, panel, top, dry=True)
    except Exception as e:                       # noqa: BLE001
        # 札が1枚描けないだけで動画を落とさない。
        # ただし黙って空にはしない(何が起きたか分からなくなる)。
        print(f"[warn] 札を描けません({kind}): {e}")
        kind, panel, title = "topic", {"topic": topic}, _TITLES["topic"]
        fn = _PANELS["topic"]
        top = PANEL_Y0 + 84
        bottom = fn(d, panel, top, dry=True)

    # 札の大きさは毎回同じにする。
    #
    # 中身に合わせて縮めていたが、そうすると札の下端が台詞ごとに
    # 動いて、画面が落ち着かない。**ここは「何かが出る場所」**で、
    # 見ている人にそう分かってほしい。場所が動くと、そう見えない。
    #
    # 代わりに、中身が短い日は上下の真ん中へ寄せる。
    # 中身に合わせて縮めた理由(下に穴が空く)は、これで消える。
    d.rounded_rectangle([COL_X0, PANEL_Y0, COL_X1, PANEL_Y1], 26,
                        fill=PANEL_BG, outline=PANEL_EDGE, width=2)
    d.rounded_rectangle([COL_X0, PANEL_Y0, COL_X0 + 8, PANEL_Y1], 4,
                        fill=ACCENT)
    if title:
        d.text((COL_X0 + 40, PANEL_Y0 + 28), title, font=font(32), fill=DIM)
    slack = (PANEL_Y1 - 34) - bottom
    fn(d, panel, top + max(0, int(slack / 2)))


def draw_top_strip(d, topic="", score=None):
    """最上部。**動画のあいだ、ずっと同じものが出ている帯。**

    途中から見た人・音を切って見ている人が、
    「何の試合の話か」「どっちが勝ったか」だけは分かるようにする。
    札は台詞に合わせて変わるので、そこには置けない。

    score は {away, home, away_score, home_score}。無ければ話題だけ。
    """
    left = topic[:40] if topic else ""
    if score and score.get("away") and score.get("home"):
        a, h = score.get("away_score"), score.get("home_score")
        x, f = 60, font(32)
        for name, val, win in (
                (score["away"], a, isinstance(a, int) and isinstance(h, int)
                 and a > h),
                (score["home"], h, isinstance(a, int) and isinstance(h, int)
                 and h > a)):
            if name is score["home"]:
                d.text((x, 40), "−", font=f, fill=DIM)
                x += d.textlength("−", font=f) + 16
            col = ACCENT if win else TEXT
            d.text((x, 40), str(name), font=f, fill=col)
            x += d.textlength(str(name), font=f) + 14
            fb = font(40)
            d.text((x, 36), "-" if val is None else str(val),
                   font=fb, fill=col)
            x += d.textlength(str(val), font=fb) + 24
    elif left:
        d.text((60, 40), left, font=font(32), fill=DIM)

    t = "コレスポ  collespo.com"
    d.text((W - 60 - d.textlength(t, font=font(32)), 40),
           t, font=font(32), fill=DIM)


def render_intro(p, topic="", day=""):
    """冒頭の札。サムネイルと同じ見た目にする。

    押して開いた人が「さっき見たやつだ」と確かめられるようにしたい。
    サムネイルで見た絵と、開いて最初に出る絵が別物だと、
    そこで一度迷わせることになる。

    立ち絵はここでは描かない(呼び出し側が貼る)。
    """
    im, d = base(p)
    head = f"{day}　{topic}" if (day and topic) else (topic or day)
    if head:
        size = 52
        while size > 30 and d.textlength(head, font=font(size)) > W - 140:
            size -= 4
        video_common.pop_text(d, (70, 66), head, font(size), ACCENT,
                              stroke=(8, 10, 15), stroke_w=5,
                              shadow=(0, 0, 0), shadow_off=(3, 4))
    y = 190
    # サムネイルと同じ 80 / 100 / 156。
    for text, size, color in (("公式ハイライトの", 80, TEXT),
                              ("コメント欄を", 100, TEXT),
                              ("読み解く", 156, ACCENT)):
        video_common.pop_text(d, (70, y), text, font(size), color,
                              stroke=(8, 10, 15), stroke_w=10,
                              shadow=(0, 0, 0), shadow_off=(6, 7))
        y += size + 24
    video_common.pop_text(d, (70, H - 132), "by コレスポ", font(50), JP,
                          stroke=(8, 10, 15), stroke_w=6, shadow=(0, 0, 0))
    return im


def r3_time():
    import review_render_v3 as r3
    return r3._PROGRAM_CLOCK[0] or 0


def render_stage(p, seg, portrait_dir="", topic="", panel=None,
                 score=None):
    """立ち絵以外の全部。下地・札・台詞・名前。

    立ち絵と分けてあるのは、**こちらは途中で止まるが、立ち絵は
    最後まで動く**ため。まばたきも口も1枚ごとに変わるので、
    一緒に描くと3分ぶん全部を描き直すことになる。
    止まったあとの下地を1枚持っておいて、その上に立ち絵だけ貼る。
    """
    im, d = base(p)
    who = _speaker(seg)

    draw_top_strip(d, topic, score)
    render_panel(d, panel, topic)

    # 立ち絵が無い日は、色の丸と名前で代用する。
    # 絵が無いから作れない、にはしない。
    for s in SPEAKERS.values():
        if video_common._parts(s["name"], portrait_dir):
            continue
        talking = s["name"] == who["name"]
        x = PORTRAIT_X if s["side"] == "left" else W - PORTRAIT_X
        col = s["color"] if talking else (52, 58, 72)
        r = 74 if talking else 62
        cy = H - PORTRAIT_H + 200
        d.ellipse([x - r, cy - r, x + r, cy + r], fill=col)
        f = font(38 if talking else 32)
        d.text((x - d.textlength(s["name"], font=f) / 2, cy + r + 24),
               s["name"], font=f, fill=col if talking else DIM)

    import bubble_styles
    if bubble_styles.selected():
        import characters
        key=characters.SPEAKERS.get(seg.get('speaker'),'metan')
        lines=seg.get('_lines')
        text=''.join(lines) if lines is not None else seg.get('text','')
        if text:bubble_styles.draw(im,key,text,seconds=r3_time(),box=bubble_styles.longform_box(legacy=True),episode='longform')
        from PIL import ImageDraw
        d=ImageDraw.Draw(im)
    else:
        # 台詞。置ける場所は決まっている。中身をそこへ収める。
        size = seg.get("_size")
        lines = seg.get("_lines")
        if lines is None:
            size, pages = layout_talk(d, seg.get("text", ""))
            lines = pages[0]

        # 箱の高さは**毎回同じ**にする。
        #
        # 中身に合わせて縮めていたので、1行の台詞のときだけ箱が小さくなって
        # 札との間に穴が空いた。札と同じで、ここも「台詞が出る場所」。
        # 場所が動くと、そう見えない。
        # 代わりに、行が少ない日は上下の真ん中へ寄せる。
        y0 = TALK_Y0
        d.rounded_rectangle([COL_X0, y0, COL_X1, TALK_Y1], 24, fill=SURF)
        # 喋っている側の縁に色の帯。吹き出しの尻尾の代わり。
        left = who["side"] == "left"
        if left:
            d.rounded_rectangle([COL_X0, y0, COL_X0 + 10, TALK_Y1], 5,
                                fill=who["color"])
        else:
            d.rounded_rectangle([COL_X1 - 10, y0, COL_X1, TALK_Y1], 5,
                                fill=who["color"])

        # 名前の札。箱の上端に、喋っている側から出す。
        #
        # 文字が札の中で上に寄っていた。anchor="lm"（左・上下中央）で
        # 置くと、書体が変わっても真ん中のまま。座標の足し算で合わせると
        # フォントを替えたときにずれる。
        nm, fn = who["name"], font(32)
        nw = d.textlength(nm, font=fn) + 48
        nx = COL_X0 + 24 if left else COL_X1 - 24 - nw
        ny0, ny1 = y0 - NAME_H + 8, y0 + 12
        d.rounded_rectangle([nx, ny0, nx + nw, ny1], 13, fill=who["color"])
        d.text((nx + 24, (ny0 + ny1) / 2), nm, font=fn, fill=(16, 22, 18),
               anchor="lm")

        # 1行ずつ出す。ANIM_END までに出し切る。
        shown = len(lines) if p >= ANIM_END else max(
            1, int(len(lines) * (p / ANIM_END)))
        # 上下の真ん中から書き出す。
        block = len(lines) * (size + TALK_LEAD) - TALK_LEAD
        yy = y0 + max(TALK_PAD, ((TALK_Y1 - TALK_Y0) - block) // 2)
        for ln in lines[:shown]:
            d.text((COL_X0 + TALK_PAD, yy), ln, font=font(size), fill=TEXT)
            yy += size + TALK_LEAD
        import render_timeline
        render_timeline.subtitle(im, ''.join(lines), visible=bool(lines[:shown]))

    # 音声の表記。立ち絵が画面の下端まで来ているので、
    # 左右の隅ではなく中央の列の下に置く(重ならない唯一の場所)。
    cr = "音声: VOICEVOX ずんだもん / 四国めたん"
    fc = font(26)
    d.text(((COL_X0 + COL_X1) / 2 - d.textlength(cr, font=fc) / 2, 1026),
           cr, font=fc, fill=DIM)
    return im


def render_line(p, seg, portrait_dir="", topic="", panel=None,
                state=None, score=None):
    """1枚まるごと。下地に立ち絵を重ねる。

    書き出しの輪は render_stage と paste_portraits を別々に
    呼ぶ(下地を使い回すため)。こちらは検査と、1枚だけ見たいとき用。
    """
    im = render_stage(p, seg, portrait_dir, topic, panel, score)
    who = _speaker(seg)["name"]
    if state is None:
        expr = expression_for(seg.get("text", ""), panel_mood(panel))
        state = {s["name"]: {"expr": expr if s["name"] == who
                             else DEFAULT_EXPR}
                 for s in SPEAKERS.values()}
    return paste_portraits(im, who, portrait_dir, state)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dialogue", default="build/lf/dialogue.json")
    ap.add_argument("--audio-dir", default="build/lf/audio")
    ap.add_argument("--out", default="build/lf")
    ap.add_argument("--portrait-dir", default="assets/portraits",
                    help="立ち絵の置き場。無ければ丸と名前で代用する")
    ap.add_argument("--require-audio", action="store_true")
    args = ap.parse_args()
    import ui_voice_queue
    ui_voice_queue.configure(args)
    __import__('slant_by_episode').set_episode('longform')

    try:
        dia = json.loads(
            pathlib.Path(args.dialogue).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"[info] 台本を読めません({e})。作りません")
        return 0
    topic = dia.get("top") or ""
    # 冒頭の札に出す日付。サムネイルと揃える。
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    _n = _dt.now(_tz(_td(hours=9)))
    day_label = f"{_n.month}月{_n.day}日"
    cards = dia.get("panels") or {}
    # 最上部の帯に出す試合。札から借りる。
    # ここに無い日は、話題だけを出す。
    score = cards.get("score")

    manifest = pathlib.Path(args.audio_dir) / "manifest.json"
    if manifest.exists():
        segs = json.loads(manifest.read_text(encoding="utf-8"))["segments"]
    else:
        print(f"[warn] 音声manifestがありません: {manifest}")
        segs = [{**s, "file": None, "duration": 0.0}
                for s in dia.get("segments", [])]
    if not segs:
        print("[info] 台詞がありません")
        return 0

    # 音声のmanifestは、台本の並びをそのまま持っている。
    # 札の指定は台本側にあるので、無くしていないか確かめてから移す。
    keys = [s.get("panel") for s in dia.get("segments", [])]
    if len(keys) == len(segs):
        for s, k in zip(segs, keys):
            s.setdefault("panel", k)
    else:
        print(f"[warn] 台本{len(keys)}行と音声{len(segs)}区間が合いません。"
              f"札は既定のものになります")

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    video_path = out_dir / "collespo_longform.mp4"
    import render_timeline
    landscape_record = 'scheduled_long_material' in dia
    timeline = render_timeline.Recorder(FPS, segs, dia, landscape=landscape_record)
    segs = [dict(s, _source_line_ids=[s.get('index', i) + 1]) for i, s in enumerate(segs)]

    # 冒頭。2人ぶんの「コレスポ」を1つに重ねて、1枚の札にする。
    # 重ねられなかったら(音が無い日など)、そのまま前へ出さずに落とす。
    body = [s for s in segs if s.get("kind") not in ("intro", "outro")]
    for kind, where, label in (("intro", 0, "冒頭"), ("outro", None, "締め")):
        pair = [s for s in segs if s.get("kind") == kind]
        if len(pair) < 2:
            continue
        mixed = video_common.mix_wavs(
            [s.get("file") for s in pair], out_dir / f"{kind}.wav")
        if not mixed:
            print(f"[info] {label}の音を重ねられませんでした。出しません")
            continue
        dur = max(float(s.get("duration") or 0) for s in pair)
        card = {"kind": kind, "text": "", "speaker": 3, "panel": pair[0].get("panel"),
                "file": str(mixed), "duration": dur}
        card['_source_line_ids'] = [n for s in pair for n in s['_source_line_ids']]
        if where == 0:
            body.insert(0, card)
        else:
            body.append(card)
        print(f"[info] {label}: 2人ぶんを重ねました({dur:.1f}秒)")
    segs = body

    # 台詞ごとの尺。読み終わりに息継ぎを足す。
    durations = [max(1.6, float(s.get("duration") or 0)
                     + video_common.SEGMENT_TAIL) for s in segs]
    if 'soccer_player_long_material' in dia or 'story_material' in dia:
        import soccer_player_long
        soccer_player_long.fit_closing(segs, durations)
    total = sum(durations)

    audio_files = [s["file"] for s in segs if s.get("file")]
    if args.require_audio and not audio_files:
        print("::error::音声が作れませんでした。無音のまま出しません")
        return 1

    # 音を尺に合わせる。足りないぶんは無音で埋める。
    #
    # 素のまま繋ぐと、音は読み上げぶんしか無いのに画面には息継ぎが
    # 入るので、音のほうが短くなる。-shortest を付けてあるので
    # ffmpeg がそこで終わり、こちらは書き続けて配管が壊れる。
    # 初回はそれで BrokenPipeError になった。
    audio_path = video_common.build_narration_track(segs, durations, out_dir)

    # 画面の割りつけは、音を繋いだ**あと**でやる。
    # 長い台詞は画面を分けるので、音の区間数と画面の数が変わる。
    # 新デザイン「電光掲示板」（10/8 本人「長編のデザイン感は良い」）。COLLESPO_LONGFORM_STYLE=v3 のときだけ。
    # 描画は longform_render_v3（Opus-18 の下書き＋エマの直し）。尺は変えない。
    v3 = os.environ.get("COLLESPO_LONGFORM_STYLE") == "v3"
    if v3:
        import longform_render_v3 as lr3
    pages = []
    for s, dur in zip(segs, durations):
        for pg in (lr3.paginate([s]) if v3 else paginate([s])):
            pages.append((pg, dur * pg["_share"]))
    split = len(pages) - len(segs)
    print(f"[info] {len(segs)}台詞 / {total:.0f}秒"
          + (f"（うち{split}回、長い台詞で画面を分けました）" if split else ""))

    shown = sum(1 for pg, _ in pages if pg.get("panel"))
    print(f"[info] 中央の札: {len(cards)}枚のうち {shown}回指定あり")

    chapters = dia.get("chapters")
    if v3 and audio_path:
        audio_path = lr3.add_sound(audio_path, pages, cards, out_dir, topic=topic, chapters=chapters)
        rows = lr3.timeline(pages, cards, FPS)
        video_total = sum(r["frames"] for r in rows) / FPS or 1.0

    cmd = ["ffmpeg", "-y", "-nostats", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-framerate", str(FPS), "-i", "-"]
    if audio_path:
        cmd += ["-i", str(audio_path)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio_path:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += [str(video_path)]

    err = open(out_dir / "ffmpeg_error.log", "wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=err)
    last = None
    current = None                      # 指定が無ければ直前の札が残る
    # まばたきは動画1本ぶんの通し番号で決める。区間ごとに作ると
    # 台詞が変わるたびに必ず1回まばたきすることになる。
    frame_counts = video_common.segment_frame_counts([d for _, d in pages], FPS)
    total_frames = sum(frame_counts)
    blinks = {s["name"]: video_common.blink_frames(total_frames, FPS,
                                                   s["name"])
              for s in SPEAKERS.values()}
    frame0 = 0
    try:
        for i, ((seg, dur), n) in enumerate(zip(pages, frame_counts)):
            timeline.select(seg, i, page=i)
            if seg.get("panel"):
                current = cards.get(seg["panel"])
            fade = 0 if i == 0 else int(video_common.FADE_SECONDS * FPS)
            is_intro = seg.get("kind") in ("intro", "outro")
            talking = _speaker(seg)["name"]
            expr = expression_for(seg.get("text", ""),
                                  panel_mood(current))
            if is_intro:
                # 冒頭は2人とも喋る。笑顔で揃える。
                expr, talking = "笑顔", ""
            # 口は読み上げの音そのものから取る。喋っている側だけ動く。
            mouth = video_common.mouth_levels(seg.get("file"), FPS, n)
            stage = None                # 止まったあとの下地
            last_frame = None
            for k in range(n):
                if v3:
                    # 新デザインは背景が動き続けるので、下地を使い回さない
                    r, tk = rows[i], k / FPS
                    im = lr3.render_line(tk, seg, args.portrait_dir, topic, r["panel"], None, score,
                                         chapters=chapters, progress=(r["start"] + tk) / video_total,
                                         panel_t=r["panel_since"] + tk, chapter_t=r["chapter_since"] + tk,
                                         dur=dur, record_layout=landscape_record,
                                         clock=r["start"] + tk)
                    last_frame = video_common.crossfade(last, im, k, fade, (W, H))
                    timeline.write(proc.stdin, last_frame, im, overlap=last is not None and k < fade)
                    continue
                p, settled = video_common.anim_step(k, n)
                if __import__('bubble_styles').selected():
                    __import__('review_render_v3').set_program_clock((frame0+k)/FPS)
                if settled and stage is not None and not __import__('bubble_styles').selected():
                    im = stage.copy()
                elif is_intro:
                    im = render_intro(p, topic, day_label)
                    if settled:
                        stage = im.copy()
                else:
                    im = render_stage(p, seg, args.portrait_dir, topic,
                                      current, score)
                    if settled:
                        stage = im.copy()
                state = {}
                for s in SPEAKERS.values():
                    nm = s["name"]
                    state[nm] = {
                        "expr": expr if (is_intro or nm == talking)
                        else DEFAULT_EXPR,
                        "blink": (frame0 + k) in blinks[nm],
                        "mouth": mouth[k] if (is_intro or nm == talking)
                        else 0,
                    }
                paste_portraits(im, talking or BOTH,
                                args.portrait_dir, state,
                                "冒頭" if is_intro else "対話")
                last_frame = video_common.crossfade(last, im, k, fade, (W, H))
                timeline.write(proc.stdin, last_frame, im, overlap=last is not None and k < fade)
            last = last_frame
            frame0 += n
    except BrokenPipeError:
        # ffmpeg が先に終わっている。何を言って終わったかを出す。
        # これを出さないと、こちらの traceback しか残らない。
        print("::error::ffmpegが先に終了しました。以下はその出力です")
        err.flush()
        print((out_dir / "ffmpeg_error.log").read_text(
            encoding="utf-8", errors="replace")[:800])
        return 1
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.wait()
        err.close()

    if proc.returncode or not video_path.exists():
        print("::error::動画を書き出せませんでした")
        print((out_dir / "ffmpeg_error.log").read_text(
            encoding="utf-8", errors="replace")[:600])
        return 1
    mb = video_path.stat().st_size / 1024 / 1024
    timeline.save(video_path, args.audio_dir)
    print(f"[info] 動画を出力しました -> {video_path} "
          f"({total:.0f}秒 / {mb:.1f}MB)")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
