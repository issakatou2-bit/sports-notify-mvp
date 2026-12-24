"""立ち絵と吹き出し（v4 のショート・掛け合い・長編で共通）。

10/9 本人「一旦デフォルトのずんだもんとめたんに差し替えましょう。今後の動画全部。
デフォルトってのは、よく見るやつで、前使ってたやつです」→ assets/portraits/ の
坂本アヒルさんの立ち絵（部品つき。目・口・眉を組み合わせて表情を作る。video_common.face）。
掛け合いの配置は本人が選んだ案1：横いっぱいの吹き出し＋その上に2人の上半身。
絵を差し替えるときは、この1ファイルだけを変える。
"""

import short_common
import functools
import math
import os

from PIL import Image, ImageDraw, ImageFilter

import review_render_v3 as r3
import video_common as vc
from portrait_facing import source_facing

PORTRAIT_DIR = str(r3.ROOT / "assets/portraits")
NAMES = {"metan": "四国めたん", "zundamon": "ずんだもん", "kiritan": "東北きりたん", "ui": "雨衣"}
COLORS = {"metan": (236, 120, 178), "zundamon": (118, 190, 84), "kiritan": (166, 68, 70), "ui": (100, 140, 183)}
SPEAKERS = {2: "metan", 3: "zundamon", 108: "kiritan"}
PORTRAIT_CAST = ("metan", "zundamon")  # Names/colors also include voices without a puppet.
# v4 の表情の名前 → 部品の組み合わせ（眉, 目, 口）
FACE_PARTS = {
    "base": ("基本", "開", "閉"),
    "talk": ("基本", "開", "開"),
    "smile": ("基本", "開", "笑"),
    "surprise": ("上げ", "見開", "大"),
    "question": ("上げ", "開", "開"),
    "listen": ("上げ", "開", "閉"),
    "jitome": ("困り", "開", "閉"),
    "sad": ("困り", "開", "閉"),        # 不調・負け。汗は苦笑いに見えるので付けない（10/14 本人）     # ジト目は本人NG（10/8）。負けの日は困り眉
    "pose-smile": ("基本", "笑", "笑"),
}
for _k, _v in FACE_PARTS.items():
    vc.FACES.setdefault("v4_" + _k, _v)
    for _level, _mouth in enumerate(('閉', '開', '大')):
        vc.FACES.setdefault(f'v4_{_k}:mouth{_level}', (_v[0], _v[1], _mouth))
        vc.FACES.setdefault(f'v4_{_k}:mouth{_level}:blink', (_v[0], '閉', _mouth))

_ZP = "差分_頭_正面向き_"
# 短編の表情（眉、目、閉じた時の口、右腕、左腕、重ね）。
SHORT_FACES = {
    # 驚きは両手を口元へ。ばんざいは腕と顔の前後関係に違和感がある（12/11 本人）。
    "zundamon_surprise": ("上げ", "見開", "大", "差分_右腕_口元", "差分_左腕_口元", ()),
    "zundamon_exclaim": ("上げ", "開", _ZP+"口_ほあ", "基本", "基本", ()),
    "zundamon_question": ("上げ", "開", _ZP+"口_んー", "考え", "基本", ()),
    "zundamon_impressed": ("基本", _ZP+"目_にっこり", _ZP+"口_むふ", "基本", "基本",
                          (_ZP+"顔色_ほっぺ赤め",)),
    "zundamon_sad": ("困り", _ZP+"目_＞＜", _ZP+"口_んえー", "基本", "基本", ()),
    "zundamon_retort": (_ZP+"眉_怒り眉", "開", _ZP+"口_むくー", "指", "基本", ()),
    "zundamon_retort_eyes": (_ZP+"眉_怒り眉", "開", "閉", "基本", "基本", ()),
    "metan_number": ("基本", "開", "閉", "指", "基本", ()),
    # 数字の説明が続く時は、2回目ごとにこの顔にして同じ顔が続かないようにする（12/1）。
    "metan_number_alt": ("差分_眉_ごきげん", "開", "差分_口_ほほえみ", "指", "基本", ()),
    "metan_lecture": ("差分_眉_ごきげん", "差分_目_目閉じ", "差分_口_ほほえみ", "基本", "考え", ()),
    "metan_ahem": ("基本", "差分_目_目閉じ", "差分_口_む", "基本", "基本", ()),
    "metan_surprise": ("上げ", "見開", "差分_口_わあー", "上げ", "上げ", ()),
    "metan_sad": ("差分_眉_こまり", "開", "差分_口_△", "考え", "基本", ()),
    "surprise_eyes": ("上げ", "見開", "閉", "基本", "基本", ()),
}
for _mood, (_brow, _eye, _closed, _right, _left, _overlays) in SHORT_FACES.items():
    for _level, _mouth in enumerate((_closed, "開", "大")):
        vc.FACES[f"v4_{_mood}:mouth{_level}"] = (_brow, _eye, _mouth, _right, _left, _overlays)

# 配置（案1）。吹き出しは横いっぱい、2人の上半身は吹き出しの右上に立つ。
BUBBLE = (r3.LEFT, 1230, r3.SAFE_RIGHT, 1396)
BUST_ACTIVE, BUST_IDLE = 192, 192        # 交代しても位置を固定し、本文の下に収める
BUST_BOTTOM = BUBBLE[1] + 22             # 上半身の下端（吹き出しに少しかかる）


@functools.lru_cache(maxsize=2)
def _source_facing(who):
    art = vc.face(NAMES[who], 1000, "v4_base", PORTRAIT_DIR)
    return source_facing(art) if art is not None else None


def figure(who, face="base", height=1000, side=None):
    """全身（長編の立ち絵）。"""
    side = side or ("left" if who == "zundamon" else "right")
    inward = "right" if side == "left" else "left"
    measured = _source_facing(who)
    return vc.face(NAMES[who], height, "v4_" + face, PORTRAIT_DIR,
                   flip=measured is not None and measured != inward)


@functools.lru_cache(maxsize=4)
def inward_facing(who, side):
    art = figure(who, height=1000, side=side)
    return source_facing(art) if art is not None else None


@functools.lru_cache(maxsize=64)
def bust(who, face, height, dim=False, side=None, full=False):
    if who == 'ui':
        import solo_host
        return solo_host.portrait(face, height)
    art = figure(who, face, height, side)
    if art is None:
        return None
    if not full:
        art = art.crop((0, 0, art.width, int(art.height * 0.5)))
    return art


def reserved_width(duo=False):
    """右下の上半身が横に占める幅（出典をその手前で折るため）。"""
    cast = ("zundamon", "metan") if duo else ("metan",)
    widths = [bust(w, "base", BUST_ACTIVE).width for w in cast]
    return sum(widths) - 30 * (len(widths) - 1) + 20


# 11/22 本人「キャラの大きさ8割くらい」：864→691。顔が安全域（下1440・右930）に入る所まで上げた。
CORNER_HEIGHT = 691
# 11/25 ずんだもんは顎を1440の内側に保つため745（めたんより約8%大きい）にしていた。
# 11/27 本人「めたずんのサイズ揃えたい」「ずんだもんをひとまわり小さく」→見本の案A：めたんと同じ691。
# 足は下端に付けたまま、顔の中心の横位置（x≈176）を保つ。顎は1471（話す時の上下3pxで1474）になるので、
# 隅の胸上の顔だけ安全域の下限を shorts_safe_area.CORNER_FACE_BOTTOM（1480）にする。
CORNER_HEIGHTS = {'zundamon': CORNER_HEIGHT, 'metan': CORNER_HEIGHT}
# x, y and the visible face within the full-height rig. Hair and clothing may extend out.
CORNERS = {
    'zundamon': ('left', -50, 1236, (.40, .15, .73, .34)),
    'metan': ('right', 692, 1240, (.28, .07, .70, .26)),
}


def corner_busts(im, speaker, line, elapsed, clock, duration, *, caption=None):
    portraits, layers = [], []
    for who, (side, x, base_y, facial) in CORNERS.items():
        active = who == speaker
        speaking = active and bool(line) and 0 <= elapsed < duration
        face = expression(who, speaker, line, elapsed, clock, volume=True, short=True, caption=caption)
        dy = speaking_offset(elapsed, speaking)
        y = base_y + dy
        # 顔の位置は保ち、同じ部品付き立ち絵の下半分までキャンバスに描く。
        height = CORNER_HEIGHTS[who]
        art = bust(who, face, height, side=side, full=True)
        im.paste(art, (x, y), art)
        alpha = art.getchannel('A')
        a, b, c, d = alpha.crop((0, 0, art.width, height // 2)).getbbox()
        lo, hi = max(0, -x), min(art.width, im.width - x)
        cut = min(art.height, im.height - y)
        shown = alpha.crop((lo, 0, hi, cut)).getbbox()
        bottom_y = im.height - y - 1
        edge = alpha.crop((lo, bottom_y, hi, bottom_y + 1)).point(lambda value: 255 if value >= 128 else 0)
        contact = edge.getbbox()
        floor = [x + lo + contact[0], x + lo + contact[2]] if contact else []
        left, top, right, bottom = facial
        face_box = [x + round(art.width * left), y + round(height * top),
                    x + round(art.width * right), y + round(height * bottom)]
        ink = [max(0, x + a), y + b, min(im.width, x + c), y + d]
        visible = [x + lo + shown[0], y + shown[1], x + lo + shown[2], y + shown[3]]
        portraits.append(dict(who=who, box=visible, face=face_box, ink=ink, floor=floor, active=active))
        layers.append(dict(who=who, face=face, height=height, dim=False, side=side,
                           active=active, dy=dy, at=[x, y], cut=cut, corner=True, full=True,
                           facing=inward_facing(who, side), ink=ink))
        im.info.setdefault('v3_layout', []).append({'role': 'face', 'box': list(face_box), 'text': '', 'corner_face': True})
    im.info.update(duo_portraits=portraits, duo_layer=layers)


# 12/22 本人「小さすぎるかな？ずんだもんは１．２倍。めたんは１．３倍」。元は2人とも420。
DESK_HEIGHTS = dict(zundamon=504, metan=546)
# 12/24 本人「もうちょっと左右に離して」。絵の左右には余白があるので、見えている所が画面の端へ寄るまで外へ出す。
# めたんの顔は右のボタンの列（930より右）にかからない所で止める。
DESK_X = dict(zundamon=-53, metan=736)


def desk_busts(im, speaker, line, elapsed, clock, duration, *, caption=None):
    """既存の内向き素材の胸上を、字幕と出典の下で左右に置く。"""
    layers, portraits = [], []
    for who, (side, _, _, face_ratio) in CORNERS.items():
        active, height = who == speaker, DESK_HEIGHTS[who]
        face = expression(who, speaker, line, elapsed, clock, volume=True, short=True, caption=caption)
        dy = speaking_offset(elapsed, active and bool(line) and 0 <= elapsed < duration)
        art = bust(who, face, height, side=side)
        x = DESK_X[who]
        y = 1475 - art.height + dy
        im.paste(art, (x, y), art)
        a, b, c, d = art.getbbox()
        ink = [x+a, y+b, x+c, y+d]
        left, top, right, bottom = face_ratio
        face_box = [x+round(art.width*left), y+round(height*top),
                    x+round(art.width*right), y+round(height*bottom)]
        r3.record_box(im, 'face', face_box)
        portraits.append(dict(who=who, box=ink, face=face_box, ink=ink, active=active))
        layers.append(dict(who=who, face=face, height=height, dim=False, side=side, at=[x,y],
                           cut=art.height, active=active, dy=dy, facing=inward_facing(who, side)))
    im.info.update(duo_portraits=portraits, duo_layer=layers)


def redraw(im, layer):
    """place_busts が記録した立ち絵を描き直す（札の演出で消えた分を戻す）。"""
    for r in layer or ():
        art = bust(r["who"], r["face"], r["height"], r["dim"], r.get("side"), r.get("full", False))
        if art is not None:
            art = art.crop((0, 0, art.width, min(art.height, r["cut"])))
            im.paste(art, tuple(r["at"]), art)
    # 動く札を重ねた後にも、雨衣の頭の記号を最前面へ戻す。
    for r in layer or ():
        if r['who'] == 'ui' and r.get('effect'):
            import ui_puppet
            x, y = r['at']; art = bust(r['who'], r['face'], r['height'], r['dim'])
            fan_effect(im, r['effect'], ui_puppet.head_box([x,y,x+art.width,y+art.height]), r['elapsed'])
    return im


def portrait_strip():
    """立ち絵が出うる右下の範囲（画面の切り替え中も、ここは次の画面のまま保つ）。"""
    return (r3.SAFE_RIGHT - reserved_width(True) - 10, BUST_BOTTOM - BUST_ACTIVE // 2 - 12,
            r3.SAFE_RIGHT + 40, BUBBLE[3] + 12)


def zunda_face(line):
    if "？" in line or "?" in line:
        return "question"
    if any(w in line for w in ("記録", "初めて", "自己最多", "！")):
        return "surprise"
    if any(w in line for w in ("勝った", "勝利", "本塁打", "好投")):
        return "smile"
    return "base"


def expression(who, speaker, line, elapsed, clock, *, volume=False, short=False, caption=None):
    """散歩と同様、話し始めだけ聞き手が反応する。体の位置は固定。"""
    import lipsync
    active = who == speaker
    mood = zunda_face(line) if line else "base"
    if not active:
        if line and 0 <= elapsed < 1.4:
            mood = "listen"
        else:
            mood = "base"
    level = lipsync.at(clock, 3 if who == "zundamon" else 2, volume=volume) if active and line else 0
    if short and who in PORTRAIT_CAST and speaker in PORTRAIT_CAST and short_parts_enabled():
        selected = caption.get("short_expression") if caption and line else None
        if selected is None:
            selected = short_mood(speaker, caption["text"] if caption and line else line)
        if active:
            mood = selected
        elif mood == "listen" and selected in ("zundamon_surprise", "metan_surprise", "surprise_eyes"):
            mood = "surprise_eyes"
    blink = (clock + (0.5 if who == "metan" else 1.1)) % 3.9 < .13
    looks = (caption or {}).get("looks") or {}
    if who in looks:                         # 台本が二人の顔を決めている回（cast_looks）
        import cast_looks
        name = looks[who]
        return f"{name}:mouth{level}" + (":blink" if blink and name in cast_looks.BLINKS else "")
    return f"{mood}:mouth{level}" + (":blink" if blink and mood not in SHORT_FACES else "")


def speaking_offset(elapsed, speaking):
    """APSCの話者だけの穏やかな上下。発話頭は基準位置。"""
    return round(3 * math.sin(max(0, elapsed) * math.tau / 2.6)) if speaking else 0


def place_busts(im, speaker, line, elapsed, duration, cast=("zundamon", "metan"), *, caption=None):
    """右下に上半身を並べ、話者の口と位置、聞き手の表情を更新する。"""
    import lipsync
    voice_mode = lipsync.enabled()
    clock = r3._PROGRAM_CLOCK[0]
    level = lipsync.at(clock if clock is not None else elapsed,
                       3 if speaker == 'zundamon' else 2) if voice_mode else None
    arts = []
    ui_fan = None
    closing = bool(im.info.get('v3_outro') and (not line or r3._CAPTION.get('hide_caption')))
    for index, who in enumerate(cast):
        active = who == speaker
        mood = zunda_face(line) if who == "zundamon" else r3.face_for(line, elapsed, duration)
        fan = fan_mood(line) if active else None
        if who == 'ui' and active and EXPR == 'fan' and not fan and 'ホールド' in line:
            name = next((n for n in fan_names() if n in line), None)
            if name:
                fan = ('pose-smile', 'sparkle', name+'・ホールド')
        if who == 'ui' and fan and fan[0] == 'sad' and not fan[1]:
            fan = (fan[0], 'sad', fan[2])
        if fan:
            mood = fan[0]
        if mood == "talk":
            mood = "base"
        face = expression(who, speaker, line, elapsed, clock if clock is not None else elapsed,
                          short=True, caption=caption)
        if fan and who != 'ui' and face.split(':', 1)[0] not in SHORT_FACES:
            face = face.replace(face.split(':', 1)[0], fan[0], 1)
        if who == 'ui':
            ui_fan = fan
            import ui_puppet
            face = ui_puppet.state(mood, line, elapsed, clock if clock is not None else elapsed,
                                   duration, level, fan)
        side = "right" if index == len(cast) - 1 else "left"
        full = closing and who != 'ui'
        height = 748 if full else BUST_ACTIVE if active else BUST_IDLE
        art = bust(who, face, height, not active, side, full)
        arts.append((who, active, art, face, side, height, full))
    x = r3.SAFE_RIGHT - 30 if len(arts) > 1 else r3.SAFE_RIGHT
    # 吹き出しの無い画面（締め）は、吹き出しの場所まで下げて、上の札・ボタンにかけない
    bottom = BUST_BOTTOM if line and not r3._CAPTION.get("hide_caption") else BUBBLE[3]
    # 締めは顔を安全域へ置き、体の途中で切らずに画面下まで描く。
    if closing:
        bottom = im.height
    records, layer = [], []
    for who, active, art, face, side, height, full in reversed(arts):
        if art is None:
            continue
        x -= art.width - (30 if len(arts) > 1 else 0)
        dy = speaking_offset(elapsed, active and bool(line) and elapsed < duration and not closing)
        y = bottom - art.height + dy
        im.paste(art, (x, y), art)
        records.append(dict(who=who, active=active, box=[x, y, x + art.width, y + art.height]))
        if who != 'ui' or not closing:
            r3.record_box(im, "face", (x, y, x + art.width, y + min(round(height * .35), art.height)))
        # 吹き出しの枠に重なる下の端は描き直さない（吹き出しが上に来るように）
        cut = art.height if bottom != BUST_BOTTOM else max(1, BUBBLE[1] - y)
        layer.append(dict(who=who, face=face, height=height, full=full,
                          dim=not active, side=side, at=[x, y], cut=cut, active=active,
                          dy=dy, facing=inward_facing(who, side) if who in PORTRAIT_CAST else None))
    active_box = next((r["box"] for r in records if r["active"]), None)
    fan = ui_fan if speaker == 'ui' else fan_mood(line)
    if fan and active_box:
        if speaker == 'ui':
            for record in layer:
                if record['who'] == 'ui':
                    record.update(effect=fan[1], elapsed=elapsed)
            import ui_puppet
            active_box = ui_puppet.head_box(active_box)
        fan_effect(im, fan[1], active_box, elapsed)
        im.info["fan_expr"] = dict(face=fan[0], effect=fan[1], reason=fan[2], line=line)
    im.info["duo_portraits"] = records
    im.info["duo_layer"] = layer      # 札の演出（video_common.short_effects）のあとに描き直す
    return records



# ------------------------------------------------------------------ 日本人選手寄りの表情（COLLESPO_EXPR=fan）
# 本人 10/12「通常は普通でいい。日本人選手寄りの表情変化が欲しい。山本の先発の時はキラキラしたり」。
# 日本人選手の名前が出る台詞だけに感情を乗せる（ほかの話題は今までどおり）。理由はその台詞の中の言葉。
# 目や顔の絵は描き換えない（10/9 本人 NG）。キラキラ・汗は顔の外に重ねる効果としてコードで描く。
# ジト目は使わない（10/8 本人 NG）。jitome は困り眉の組み合わせ。
EXPR = os.environ.get("COLLESPO_EXPR", "")
FAN_RULES = (  # 上から順に見る。(表情, 効果, 言葉)
    ("surprise", "burst", ("自己最多", "初めて", "初の", "新記録", "記録を")),
    ("pose-smile", "sparkle", ("本塁打", "ホームラン", "勝ち投手", "完封", "好投", "無失点", "適時打", "決勝打",
                               "白星", "セーブ", "ゴール", "得点を", "アシスト", "マルチ安打", "猛打賞")),
    ("sad", None, ("無安打", "0安打", "敗戦投手", "黒星", "降板", "失点", "敗れ", "敗退", "出場なし")),
    ("smile", "sparkle", ("先発", "登板予定", "出場予定", "スタメン", "期待")),
)
_FAN_WORDS = {face: words for face, _, words in FAN_RULES}
_SHORT_SAD_WORDS = vc.NEG_WORDS + _FAN_WORDS["sad"]

def short_parts_enabled():
    return os.environ.get("COLLESPO_EXPR_PARTS", "on").lower() != "off"


def short_mood(speaker, line, meta=None):
    """台詞全体と台本の印から、ショートの話者の表情を選ぶ。"""
    from topic_dialogue import REACTIONS

    text = str(line or "").strip()
    meta = meta or {}
    if not text or speaker not in PORTRAIT_CAST:
        return "base"
    if speaker == "zundamon" and "また始まったのだ" in text:
        return "zundamon_retort"
    if speaker == "metan" and "こほん" in text:
        return "metan_ahem"
    reaction = speaker == "zundamon" and (meta.get("reaction_word") or text.startswith(REACTIONS))
    if reaction or any(word in text for word in _FAN_WORDS["surprise"]):
        return f"{speaker}_surprise"
    if any(word in text for word in _SHORT_SAD_WORDS):
        return f"{speaker}_sad"
    if speaker == "metan":
        if meta.get("lecture", text.startswith("ちなみに")):
            return "metan_lecture"
        return "metan_number" if meta.get("big") else "base"
    if any(word in text for word in ("なるほど", "さすが", "すごい")):
        return "zundamon_impressed"
    if text.endswith(("？", "?")):
        return "zundamon_question"
    if "！" in text or "!" in text:
        return "zundamon_exclaim"
    return "smile" if zunda_face(text) == "smile" else "base"


class ShortExpressionPlan:
    """動画ごとに、台詞順で大きな身振りを1回ずつ選ぶ。"""

    def __init__(self, segments):
        self.moods = []
        used = set()
        numbers = 0
        speakers = {2: "metan", 3: "zundamon", "2": "metan", "3": "zundamon",
                    "metan": "metan", "zundamon": "zundamon"}
        for row in segments:
            speaker = speakers.get(row.get("speaker", 2))
            mood = short_mood(speaker, row.get("text"), row.get("meta"))
            if mood in ("zundamon_surprise", "metan_surprise"):
                mood = "surprise_eyes" if "surprise" in used else mood
                used.add("surprise")
            elif mood == "zundamon_retort":
                mood = "zundamon_retort_eyes" if "retort" in used else mood
                used.add("retort")
            elif mood == "metan_number":
                mood = "metan_number_alt" if numbers % 2 else mood
                numbers += 1
            self.moods.append(mood)

    def at(self, index):
        return self.moods[index] if 0 <= index < len(self.moods) else None


@functools.lru_cache(maxsize=1)
def fan_names():
    """日本人選手の呼び方（フルネームと新聞の名字）。名簿は notability_engine と press_names の1か所から。"""
    names = set()
    try:
        import press_names
        for full, short in press_names.SURNAME.items():
            names.update((full, short))
    except Exception:
        pass
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import notability_engine as ne
        names.update(p["name_jp"] for p in ne.JP_PLAYERS_MLB if p.get("name_jp"))
    except Exception:
        pass
    return tuple(sorted((n for n in names if len(n) >= 2), key=len, reverse=True))


def fan_mood(line):
    """(表情, 効果, 理由) か None。COLLESPO_EXPR=fan のときだけ。日本人選手の名前が無い台詞は None。"""
    if EXPR != "fan" or not line:
        return None
    import fan_events
    fact = fan_events.mood()
    if fact:
        return fact
    text = str(line)
    who = next((n for n in fan_names() if n in text), None)
    if not who:
        return None
    for face, effect, words in FAN_RULES:
        hit = next((w for w in words if w in text), None)
        if hit:
            return face, effect, f"{who}・{hit}"
    return None


def _star(draw, cx, cy, r, fill):
    k = r * 0.28
    draw.polygon([(cx, cy - r), (cx + k, cy - k), (cx + r, cy), (cx + k, cy + k),
                  (cx, cy + r), (cx - k, cy + k), (cx - r, cy), (cx - k, cy - k)], fill=fill)


def fan_effect(im, effect, box, elapsed):
    """立ち絵の頭のまわりに、小さな効果を重ねる（顔そのものは描き換えない）。"""
    x0, y0, x1, _ = box
    w = x1 - x0
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if effect in ("sparkle", "burst"):
        spots = ((0.10, 0.10, 26), (0.86, 0.06, 20), (0.95, 0.30, 14), (0.02, 0.34, 16))
        if effect == "burst":
            spots += ((0.50, -0.02, 30), (0.70, 0.18, 18), (0.26, 0.20, 18))
        for i, (fx, fy, r) in enumerate(spots):
            pulse = 0.55 + 0.45 * math.sin(elapsed * math.pi * 2 / 0.9 + i * 1.7)
            a = int(255 * max(0.0, pulse))
            _star(d, x0 + fx * w, y0 + fy * w, r * (0.8 + 0.3 * pulse), (255, 236, 150, a))
            _star(d, x0 + fx * w, y0 + fy * w, r * 0.45, (255, 255, 255, a))
    elif effect == "sweat":
        cx, cy = x0 + 0.86 * w, y0 + 0.16 * w + 6 * math.sin(elapsed * math.pi * 2 / 1.4)
        d.ellipse((cx - 11, cy, cx + 11, cy + 24), fill=(140, 200, 255, 230))
        d.polygon([(cx - 10, cy + 8), (cx + 10, cy + 8), (cx, cy - 16)], fill=(140, 200, 255, 230))
        d.ellipse((cx - 4, cy + 8, cx + 2, cy + 15), fill=(255, 255, 255, 220))
    elif effect == 'sad':
        # 雨衣のみ。顔は描き換えず、頭の横に小さな沈んだ線を重ねる。
        for i in range(3):
            x = x0 + w*(.87+.045*i)
            y = y0 + w*(.20+.025*i)
            d.line((x,y,x,y+w*.06), fill=(153,185,214,200), width=3)
    im.alpha_composite(layer) if im.mode == "RGBA" else im.paste(layer, (0, 0), layer)

def caption_layout():
    """標準吹き出しの実際の幅・基本字サイズ・収まる行数。"""
    import fan_events
    x0, y0, x1, y1 = BUBBLE
    size = 48
    return (x1 - x0 - (120 if fan_events.enabled() else 80), size,
            min(3, (y1 - y0 - 44) // round(size * 1.36)))


def bubble(im, speaker, text):
    """横いっぱいの吹き出し（白地・話者の色の枠・名前の札）。数字は濃い金色。3行まで、入らなければ字を小さく。"""
    if not text:
        return
    if os.environ.get("COLLESPO_BUBBLE") in ("slant", "glass"):
        import bubble_styles
        return bubble_styles.draw(im, speaker, text)
    if r3.STYLE_V2:
        # 新しい見た目：白い吹き出しをやめ、サッカーと同じ暗い真っ直ぐな字幕帯（数字は黄）
        import bubble_styles
        return bubble_styles.draw(im, speaker, text, style='slant')
    x0, y0, x1, y1 = BUBBLE
    color = COLORS[speaker]
    base = im.convert("RGBA")
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0 + 6, y0 + 10, x1 + 6, y1 + 10), radius=28, fill=(0, 0, 0, 110))
    base.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(base)
    d.rounded_rectangle((x0, y0, x1, y1), radius=28, fill=(250, 247, 238), outline=color, width=6)
    f = r3.font(28); w = d.textlength(NAMES[speaker], font=f) + 40
    d.rounded_rectangle((x0 + 28, y0 - 24, x0 + 28 + w, y0 + 24), radius=24, fill=color)
    name_ink=(255,255,255)
    if __import__('caption_breaks').enabled():
        import bubble_styles
        name_ink=max((bubble_styles.WHITE,bubble_styles.SHADOW),key=lambda ink:float(bubble_styles.contrast(ink,color)))
        im.info['name_tag']=dict(speaker=speaker,color=list(color),ink=list(name_ink),contrast=float(bubble_styles.contrast(name_ink,color)))
    d.text((x0 + 28 + w / 2, y0), NAMES[speaker], font=f, fill=name_ink, anchor="mm")
    room = y1 - y0 - 44
    import fan_events
    rows = []
    for size in ((caption_layout()[1],) if r3._CAPTION.get('phrase_wrap') else (48, 44, 40, 36, 33)):
        try:rows = r3._caption_lines(d, text, size, x1 - x0 - (120 if fan_events.enabled() else 80))
        except ValueError:continue
        lh = round(size * 1.36)
        if len(rows) <= 3 and len(rows) * lh <= room:
            break
    if __import__('caption_breaks').enabled() and (not rows or len(rows)>3):raise ValueError('吹き出しを文節でページ分割してください')
    if r3._CAPTION.get('phrase_wrap') and (not rows or len(rows)>3 or len(rows)*lh>room):raise ValueError('吹き出しを文節でページ分割してください')
    y = y0 + 30 + (room - min(3, len(rows)) * lh) // 2
    for row in rows[:3]:
        x = x0 + 40
        for part, isnum in row:
            fnt = r3.num_font(round(size * 1.15)) if isnum else r3.font(size)
            focus = isnum and fan_events.number_focus(part)
            drawn = r3.num_font(round(size * 1.15 * 1.06)) if focus else fnt
            import motion
            motion.draw_number(d,(x,y+size),part,drawn,(155,79,8) if focus else (196,132,16) if isnum else (30,30,34))
            reserve = r3.num_font(round(size * 1.15 * 1.06)) if isnum and fan_events.enabled() else fnt
            if isnum:reserve=motion.reserve_font(reserve)
            x += d.textlength(part, font=reserve)
        y += lh
    im.paste(base.convert(im.mode))
    r3.record_box(im, "caption", (x0, y0, x1, y1), text)
    # 配置の検査（v3_rules）は、字幕の右端をここから読む
    im.info["duo_caption"] = dict(box=list(BUBBLE), speaker=speaker, font_size=size, rows=min(3, len(rows)))


def presenter(im, t, cast=("metan",)):
    """v4 の立ち絵と吹き出し（1人でも2人でも同じ形）。読んでいる文は r3._CAPTION から。"""
    ctx = r3._CAPTION
    clock = r3._PROGRAM_CLOCK[0]
    elapsed = (clock - ctx["start"]) if clock is not None else t
    if ctx.get('phrase_wrap'):
        line = r3.current_sentence(elapsed, ctx['text'], ctx['duration'], caption_layout=caption_layout()) if ctx['text'] else ''
    else:
        line = r3.current_sentence(elapsed, ctx["text"], ctx["duration"]) if ctx["text"] else ""
    speaker = SPEAKERS.get(ctx.get("speaker"), "metan") if __import__('caption_breaks').enabled() else "zundamon" if ctx.get("speaker") == 3 else "metan"
    import solo_host
    speaker, cast = solo_host.presentation(speaker, cast)
    if speaker not in cast:
        cast = tuple(cast) + (speaker,)
    import short_cast
    deferred = short_cast.DEFERRED.get()
    if deferred is not None and speaker in PORTRAIT_CAST:
        deferred['presenter'] = (speaker, elapsed, line, clock if clock is not None else elapsed)
        return
    place_busts(im, speaker, line, elapsed, ctx["duration"] or 1, cast, caption=ctx)
    if line and not ctx.get("hide_caption") and not im.info.get('v3_outro') and not short_common.duplicate_caption(im, line):
        bubble(im, speaker, line)
    r3.progress(ImageDraw.Draw(im))
