"""週まとめの長尺の画面。動きのある札（12/22 本人「トレンド的な動き」「もっとおしゃれな感じ」）。

札は「部品」の集まりで、部品ごとに出る時刻と出方が決まっている。出そろったら止まり、説明の間は動かない。
- up：下から少し上がりながら現れる。mask：行の中から字がせり上がる。wipe：左から開く。fade：その場で現れる。
- live：線・棒・数字など、時間で中身が変わる部品。
回転・めくり・弾みは使わない。字が入らなければ省略せず止める（longform_v2.fit と同じ）。
"""
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re

from PIL import Image, ImageChops, ImageDraw

import caption_breaks
import longform_v2 as v2
import source_card
import style_v2 as s2

X0, Y0, X1, Y1 = v2.AREA
W, H = v2.W, v2.H
RADIUS = 26
GLASS, GLASS_ON, EDGE = (255, 255, 255, 16), (255, 255, 255, 34), (255, 255, 255, 46)
SOFT = (176, 188, 212)
WIPE = 1.15          # 章の切り替えの長さ
FADE = .2            # 章の途中で画面が替わる時、前の画面が消えるまで
WIPE_HOLD = .62      # 章の頭の札は、この後に動き出す
NEUTRAL = (74, 92, 138)
SHOT_OFF = (92, 106, 142)


# ---------------------------------------------------------------- 部品の入れ物
class Stage:
    def __init__(self, width=W, height=H):
        self.size = width, height
        self.items = []
        self.subjects = []
        self.end = 0
        self.flat = self.part = None

    def layer(self, at=0, effect='up', dur=.5):
        lay = Image.new('RGBA', self.size, (0, 0, 0, 0))
        self.items.append(dict(lay=lay, at=at, dur=dur, effect=effect))
        self.end = max(self.end, at+dur)
        return ImageDraw.Draw(lay)

    def live(self, at, dur, draw):
        """draw(d, u)。u は 0〜1（1 が止まった形）。"""
        self.items.append(dict(draw=draw, at=at, dur=dur, effect='live'))
        self.end = max(self.end, at+dur)
        draw(ImageDraw.Draw(Image.new('RGBA', self.size)), 1)     # 字が入るかを最初に確かめる

    def seal(self):
        for item in self.items:
            if 'lay' in item:
                item['box'] = item['lay'].getbbox()
                item['lay'] = item['lay'].crop(item['box']) if item['box'] else None
        return self

    def at(self, t):
        if t >= self.end and self.flat is not None:
            return self.flat
        out = Image.new('RGBA', self.size, (0, 0, 0, 0))
        for item in self.items:
            u = s2.clamp((t-item['at'])/item['dur']) if item['dur'] else float(t >= item['at'])
            if t < item['at']:
                continue
            if item['effect'] == 'live':
                lay = Image.new('RGBA', self.size, (0, 0, 0, 0))
                item['draw'](ImageDraw.Draw(lay), u)
                out.alpha_composite(lay)
                continue
            if item['lay'] is None:
                continue
            x, y, right, bottom = item['box']
            lay, e = item['lay'], s2.ease_sharp(u)
            if item['effect'] == 'up':
                y += round((1-e)*54)
                lay = faded(lay, s2.clamp(u*2.2))
            elif item['effect'] == 'fade':
                lay = faded(lay, u)
            elif item['effect'] == 'wipe':
                lay = lay.crop((0, 0, max(1, round(lay.width*e)), lay.height))
            elif item['effect'] == 'mask':
                shift = round((1-e)*lay.height)
                if shift >= lay.height:
                    continue
                lay = lay.crop((0, 0, lay.width, lay.height-shift))
                y += shift
            out.alpha_composite(lay, (x, min(y, self.size[1]-1)))
        if t >= self.end:
            self.flat = out
        return out

    def paste(self, im, t):
        """動きの途中は毎コマ重ね、止まったら切り抜いた1枚を使い回す。"""
        if t >= self.end and self.part is not None:
            part, box = self.part
        else:
            lay = self.at(t)
            box = lay.getbbox()
            if not box:
                return
            part = lay.crop(box)
            if t >= self.end:
                self.part = part, box
        im.paste(part, box[:2], part)


def faded(lay, alpha):
    if alpha >= 1:
        return lay
    lay = lay.copy()
    lay.putalpha(lay.getchannel('A').point(lambda v: round(v*alpha)))
    return lay


# ---------------------------------------------------------------- 色と字
@lru_cache(maxsize=1)
def _clubs():
    import soccer_v4_cards
    # 1部の外のクラブ（表の lower）は旗にだけ使う。背景のユニフォームの対象は1部の96クラブのまま。
    lower = json.loads((Path(__file__).resolve().parent.parent/'data/club_colors.json').read_text(encoding='utf-8'))['lower']
    return {**{key: c for c in lower for key in (c['team_en'], c['name_jp'])}, **soccer_v4_cards.load_clubs()}


@lru_cache(maxsize=256)
def club_color(name):
    """ユニフォームの1色目。白や黒に近い色は2色目、表に無いクラブは中立の青。"""
    import club_display_names as names
    from PIL import ImageColor
    row = names.lookup(name) or {}
    club = _clubs().get(row.get('id')) or _clubs().get(name) or {}
    for key in ('primary', 'secondary'):
        if club.get(key):
            color = ImageColor.getrgb(club[key])
            light = .3*color[0]+.59*color[1]+.11*color[2]
            if 34 < light < 214:
                return color
    return NEUTRAL


@lru_cache(maxsize=64)
def kit_colors(one, two=None):
    """試合の地に出る2クラブのシャツの色（白や黒もそのまま）。似た色なら相手を2色目か白・紺に替える。"""
    import match_ground
    from PIL import ImageColor

    def pair(name):
        club = flag_club(name) if name else None
        rows = [ImageColor.getrgb(club[k]) for k in ('primary', 'secondary') if club and club.get(k)]
        return [match_ground.dress(club['team_en'], club['primary']), *rows] if rows and club.get('team_en') else rows
    hero = (pair(one) or [NEUTRAL])[0]
    for color in pair(two)+[(240, 242, 246), (28, 38, 78)]:
        if sum(abs(a-b) for a, b in zip(hero, color)) >= 150:
            return hero, color
    return hero, NEUTRAL


@lru_cache(maxsize=256)
def flag_club(name):
    """旗に使うクラブの行（色と3文字の略称）。表に無いクラブは None。"""
    import club_display_names as names
    row = names.lookup(name) or {}
    club = _clubs().get(row.get('id')) or _clubs().get(name)
    return club if club and club.get('abbr') else None


def flag(d, x, y, name, h=48):
    """クラブの旗：1色目の地、竿の側に2色目の帯、3文字の略称。公式の紋章は使わない。描いた枠を返す。"""
    from PIL import ImageColor
    club = flag_club(name)
    if not club:
        return None
    w, band = round(h*1.9), round(h*.3)
    base = ImageColor.getrgb(club['primary'])
    second = ImageColor.getrgb(club['secondary']) if club.get('secondary') else s2.WHITE
    light = .3*base[0]+.59*base[1]+.11*base[2]
    d.rounded_rectangle((x, y, x+w, y+h), 7, fill=base)
    d.rounded_rectangle((x, y, x+band, y+h), 7, fill=second)
    d.rectangle((x+band-8, y, x+band, y+h), fill=second)
    d.rounded_rectangle((x, y, x+w, y+h), 7, outline=(255, 255, 255, 150), width=2)
    f = s2.num(round(h*.72))
    while d.textlength(club['abbr'], font=f) > w-band-12:
        f = s2.num(f.size-2)
    d.text((x+band+(w-band)/2, y+h/2+1), club['abbr'], font=f, fill=v2.NAVY if light > 150 else s2.WHITE, anchor='mm')
    return x, y, x+w, y+h


def text(d, xy, value, size, width, color=s2.WHITE, weight='Bold', anchor='lm', minimum=22):
    f, _ = v2.fit(d, value, size, width, weight, minimum)
    d.text(xy, value, font=f, fill=color, anchor=anchor)
    return d.textlength(str(value), font=f)


def places(top, bottom, count, gap, limit):
    height = min(limit, (bottom-top-gap*(count-1))//max(1, count))
    return [(top+i*(height+gap), height) for i in range(count)]


def glass(d, box, on=False, radius=RADIUS):
    d.rounded_rectangle(box, radius, fill=GLASS_ON if on else GLASS, outline=s2.ACCENT+(235,) if on else EDGE,
                        width=3 if on else 2)


def tint(d, box, color, side='left', strength=.72, radius=RADIUS):
    """クラブの色が、端から中央へ溶けていく板。"""
    x0, y0, x1, y1 = map(round, box)
    w, h = x1-x0, y1-y0
    ramp = Image.linear_gradient('L').rotate(90 if side == 'right' else 270).resize((w, h))
    ramp = ramp.point(lambda v: round((v/255)**1.35*255*strength))
    shape = Image.new('L', (w, h), 0)
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w-1, h-1), radius, fill=255)
    lay = Image.new('RGBA', (w, h), color+(0,))
    lay.putalpha(ImageChops.multiply(ramp, shape))
    d._image.alpha_composite(lay, (x0, y0))


def chip(d, x, y, club, h=52, w=10):
    d.rounded_rectangle((x, y-h//2, x+w, y+h//2), w//2, fill=club_color(club))


def pill(d, x, y, value, size, anchor='l', on=True):
    f = s2.jp(size, 'Black')
    w, h = d.textlength(value, font=f)+size*1.1, round(size*1.62)
    x0 = x if anchor == 'l' else x-w if anchor == 'r' else x-w/2
    d.rounded_rectangle((x0, y-h/2, x0+w, y+h/2), h/2, fill=s2.ACCENT if on else (255, 255, 255, 40))
    d.text((x0+w/2, y), value, font=f, fill=v2.NAVY if on else s2.WHITE, anchor='mm')
    return w


def heading(st, value, at=0.0):
    d = st.layer(at, 'mask', .45)
    f, _ = v2.fit(d, value, 56, X1-X0)
    d.text((X0, Y0+34), value, font=f, fill=s2.WHITE, anchor='lm')
    end = X0+d.textlength(value, font=f)
    st.live(at+.1, .5, lambda d, u: d.rounded_rectangle((X0, Y0+76, X0+max(8, (end-X0)*s2.ease_sharp(u)), Y0+83), 3, fill=s2.ACCENT))


# ---------------------------------------------------------------- 札
def lead(st, v):
    """冒頭：今週いちばんの場面を、時刻と意味で大きく。"""
    d = st.layer(0, 'fade', .3)
    glass(d, v2.AREA)
    tint(d, v2.AREA, club_color(v['club']), 'left', .8)
    text(st.layer(.1, 'mask', .45), (X0+64, Y0+74), v['meta'], 38, 1100, SOFT)
    d = st.layer(.15, 'mask', .55)
    value = v['big']
    size = 330 if len(value) <= 3 else 280
    d.text((X0+54, Y0+430), value, font=s2.num(size), fill=s2.ACCENT, anchor='ls')
    x = X0+54+d.textlength(value, font=s2.num(size))+18
    d.text((x, Y0+430), v['unit'], font=s2.jp(84), fill=s2.WHITE, anchor='ls')
    d = st.layer(.42, 'mask', .5)
    width = X1-x-150
    f, _ = v2.fit(d, v['label'], 150, width)
    d.text((X1-60, Y0+426), v['label'], font=f, fill=s2.WHITE, anchor='rs')
    text(st.layer(.6, 'mask', .5), (X0+60, Y0+548), v['name'], 124, X1-X0-360, weight='Black')
    flag(st.layer(.7, 'fade', .3), X1-60-190, Y0+498, v['club'], 100)
    d = st.layer(.8, 'up', .45)
    d.line((X0+64, Y0+638, X1-60, Y0+638), fill=EDGE, width=2)
    text(d, (X0+64, Y0+690), v['score'], 44, X1-X0-130, s2.WHITE)


def _number(st, at, x, base, value, unit, size, unit_size, color=s2.ACCENT):
    """色が満ちて止まる数字。値は最初から変えない。"""
    def draw(d, u):
        full = d.textlength(str(value), font=s2.num(size))
        s2.settle(d, (x+full, base), value, s2.num(size), u, color, 'rs')
        if unit:
            d.text((x+full+14, base), unit, font=s2.jp(unit_size), fill=s2.WHITE, anchor='ls')
    st.live(at, .7, draw)


def hook(st, v):
    """数と名前。左に数字の板、右に名前の板。"""
    tiles, rows = v['tiles'], v['rows']
    left = 500
    for i, ((y, h), tile) in enumerate(zip(places(Y0, Y1, len(tiles), 20, 750), tiles)):
        d = st.layer(.08*i, 'up')
        glass(d, (X0, y, X0+left, y+h), on=False)
        text(d, (X0+44, y+h-54), tile['label'], 38, left-80, SOFT)
        size = min(240, round(h*.55))
        _number(st, .15+.08*i, X0+40, y+h-104, tile['value'], tile['unit'], size, round(size*.34),
                s2.ACCENT if i == len(tiles)-1 else s2.WHITE)
    x = X0+left+20
    for i, ((y, h), (name, note, club)) in enumerate(zip(places(Y0, Y1, len(rows), 20, 750), rows)):
        d = st.layer(.2+.1*i, 'up')
        glass(d, (x, y, X1, y+h))
        if club:
            tint(d, (x, y, X1, y+h), club_color(club), 'left', .62)
        size = min(72, h//2-14)
        text(d, (x+48, y+h*.36), name, size, X1-x-90, weight='Black')
        text(d, (x+50, y+h*.70), note, min(38, round(size*.6)), X1-x-90, (224, 230, 242), 'Medium')


def teaser(st, v):
    """このあと分かること。"""
    heading(st, v['title'])
    for i, ((y, h), value) in enumerate(zip(places(Y0+116, Y1-20, len(v['rows']), 24, 190), v['rows'])):
        d = st.layer(.2+.16*i, 'up')
        glass(d, (X0, y, X1, y+h))
        d.text((X0+50, y+h//2), str(i+1), font=s2.num(110), fill=s2.ACCENT, anchor='lm')
        text(d, (X0+160, y+h//2), value, 58, X1-X0-220, weight='Black')


GOAL_SWEEP = (.9, 2.6)      # 時間軸が走り出す秒と、走り切るまでの長さ


def minute_value(value):
    return sum(map(int, str(value).split('+')))


def goal_times(v):
    """得点ごとの、時間軸が通る秒。"""
    last = max([90]+[minute_value(e['minute']) for e in v['events']])+2
    return [GOAL_SWEEP[0]+GOAL_SWEEP[1]*minute_value(e['minute'])/last for e in v['events']], last


def goal(st, v):
    """上に得点、下に時間軸。線が得点の時刻を通ると、点と得点が入る。"""
    heading(st, v['title'])
    box = (X0, Y0+108, X1, Y0+318)
    d = st.layer(.1, 'up')
    glass(d, box)
    tint(d, (X0, box[1], (X0+X1)//2, box[3]), club_color(v['home']['name']), 'left', .85)
    one, two = club_color(v['home']['name']), club_color(v['away']['name'])
    if sum(abs(a-b) for a, b in zip(one, two)) < 120:       # 同じ色どうしは見分けがつかないので、片方を中立の色に
        two = NEUTRAL
    tint(d, ((X0+X1)//2, box[1], X1, box[3]), two, 'right', .85)
    mid, cy = (X0+X1)//2, (box[1]+box[3])//2
    flag(d, X0+36, box[1]+24, v['home']['name'], 52)
    flag(d, X1-36-round(52*1.9), box[1]+24, v['away']['name'], 52)
    text(d, (mid-190, cy+14), v['home']['name'], 56, 440, weight='Black', anchor='rm')
    text(d, (mid+190, cy+14), v['away']['name'], 56, 440, weight='Black', anchor='lm')
    d.text((mid, cy-4), '-', font=s2.num(110), fill=SOFT, anchor='mm')
    times, last = goal_times(v)
    if not v['events']:
        times = []
    final = dict(home=v['home']['score'], away=v['away']['score'])
    # 得点の行が全部そろっている試合だけ、線に合わせて得点を進める。
    whole = all(sum(e['side'] == s for e in v['events']) == final[s] for s in final)

    def score(d, u):
        now = u*(sum(GOAL_SWEEP)+.05)
        for side, x in (('home', mid-104), ('away', mid+104)):
            value = sum(e['side'] == side and at <= now for e, at in zip(v['events'], times)) if whole and u < 1 else final[side]
            won = final[side] > final['away' if side == 'home' else 'home']
            d.text((x, cy-6), str(value), font=s2.num(150), fill=(s2.ACCENT if won and u >= 1 else s2.WHITE)+(round(255*s2.clamp(now/.3)),), anchor='mm')
    st.live(0, sum(GOAL_SWEEP)+.05, score)

    events = v['events']
    if not events:
        for (y, h), row in zip(places(box[3]+30, Y1, len(v['people']), 16, 120), v['people']):
            d = st.layer(.5, 'up')
            glass(d, (X0, y, X1, y+h))
            text(d, (X0+44, y+h//2), row, 46, X1-X0-90)
        return
    sides = {e['side'] for e in events}
    axis, left, right = Y0+(536 if len(sides) == 2 else 600 if 'home' in sides else 430), X0+60, X1-60

    def at_x(minute):
        return left+(right-left)*minute/last

    def line(d, u):
        end = left+(right-left)*s2.clamp((u*GOAL_SWEEP[1])/GOAL_SWEEP[1])
        d.line((left, axis, right, axis), fill=(255, 255, 255, 46), width=6)
        d.line((left, axis, end, axis), fill=(255, 255, 255, 220), width=6)
        if 0 < u < 1:
            d.ellipse((end-9, axis-9, end+9, axis+9), fill=s2.WHITE)
    st.live(GOAL_SWEEP[0], GOAL_SWEEP[1], line)
    d = st.layer(.6, 'fade', .3)
    for minute, name in ((0, '開始'), (45, '45分'), (90, '90分')):
        d.line((at_x(minute), axis-12, at_x(minute), axis+12), fill=(255, 255, 255, 120), width=3)
        d.text((at_x(minute), axis+(-30 if sides == {'away'} else 30)), name, font=s2.jp(22, 'Medium'), fill=SOFT, anchor='mm')
    # 上がホーム、下がアウェー。時刻が近い得点は、重ならない所まで横へずらして線で結ぶ。
    for side, sign in (('home', -1), ('away', 1)):
        rows = [(e, t) for e, t in zip(events, times) if e['side'] == side]
        if not rows:
            continue
        gap = 16
        width = min(400, ((X1-X0)-gap*(len(rows)-1))//len(rows))
        xs = [min(max(at_x(minute_value(e['minute']))-width/2, X0), X1-width) for e, _ in rows]
        for i in range(1, len(xs)):
            xs[i] = max(xs[i], xs[i-1]+width+gap)
        xs[-1] = min(xs[-1], X1-width)
        for i in range(len(xs)-2, -1, -1):
            xs[i] = min(xs[i], xs[i+1]-width-gap)
        for (e, t), x in zip(rows, xs):
            on = e['on']
            y0, y1 = (axis-196, axis-44) if sign < 0 else (axis+44, axis+196)
            px = at_x(minute_value(e['minute']))
            d = st.layer(t, 'fade', .18)
            near = y1 if sign < 0 else y0
            d.line((px, axis, min(max(px, x+30), x+width-30), near), fill=s2.ACCENT if on else SOFT, width=4)
            r = 17 if on else 12
            d.ellipse((px-r, axis-r, px+r, axis+r), fill=s2.ACCENT if on else SOFT, outline=v2.NAVY, width=4)
            d = st.layer(t, 'up', .45)
            glass(d, (x, y0, x+width, y1), on, 20)
            size = 60
            d.text((x+24, y0+46), e['minute'], font=s2.num(size), fill=s2.ACCENT if on else s2.WHITE, anchor='lm')
            mx = x+24+d.textlength(e['minute'], font=s2.num(size))+6
            d.text((mx, y0+56), '分', font=s2.jp(28, 'Bold'), fill=SOFT, anchor='lm')
            if e.get('label'):
                f, _ = v2.fit(d, e['label'], 36, x+width-22-mx-40, minimum=20)
                d.text((x+width-22, y0+50), e['label'], font=f, fill=s2.ACCENT, anchor='rm')
            text(d, (x+24, y0+112), e['who'], 44 if on else 34, width-46, s2.WHITE if on else SOFT, 'Black' if on else 'Bold', minimum=18)


def quiz(st, v):
    """答えを見せる前に、候補の名前だけを出す。"""
    heading(st, v['title'])
    rows = v['rows']
    for i, ((y, h), (name, club)) in enumerate(zip(places(Y0+116, Y1, len(rows), 18, 140), rows)):
        d = st.layer(.15+.09*i, 'up')
        glass(d, (X0, y, X1, y+h))
        tint(d, (X0, y, X1, y+h), club_color(club), 'left', .55)
        flag(d, X0+40, y+h//2-32, club, 64)
        used = text(d, (X0+192, y+h//2), name, 56, 480, weight='Black')
        text(d, (X0+192+used+34, y+h//2+6), club, 30, 460, SOFT, 'Medium')
        d.text((X1-50, y+h//2), '?', font=s2.num(84), fill=s2.ACCENT, anchor='rm')


def bars(st, v):
    """選手ごとの比べ。1本＝1升で、得点・枠内・枠の外の色が分かれたまま伸びる（12/22 本人）。"""
    heading(st, v['title'])
    rows = v['rows']
    top = max(r['value'] for r in rows)
    left, full = X0+440, X1-X0-440-250
    d, x = st.layer(.3, 'fade', .3), X1
    for label, color in (('枠の外', SHOT_OFF), ('枠内', s2.WHITE), ('得点', s2.ACCENT)):
        x -= d.textlength(label, font=s2.jp(34, 'Bold'))
        d.text((x, Y0+36), label, font=s2.jp(34, 'Bold'), fill=s2.WHITE, anchor='lm')
        x -= 42
        d.rounded_rectangle((x, Y0+20, x+32, Y0+52), 7, fill=color)
        x -= 34
    for i, ((y, h), row) in enumerate(zip(places(Y0+116, Y1-54, len(rows), 18, 118), rows)):
        st.subjects.append(((row['name'], str(row['value'])+v['unit']), (X0, y, X1, y+h)))
        on, at = row.get('on', row['value'] == top), .15+.09*(len(rows)-1-i)
        d = st.layer(at, 'up')
        flag(d, X0, y+h*.34-23, row['club'], 46)
        text(d, (X0+400, y+h*.34), row['name'], 48, 300, s2.WHITE if on else v2.LABEL, 'Black', 'rm')
        text(d, (X0+400, y+h*.79), row['note'], 26, 390, SOFT, 'Medium', 'rm', minimum=18)
        pad, cell = round(h*.16), full/top

        def bar(d, u, y=y, h=h, on=on, pad=pad, row=row):
            shown = round(row['value']*s2.ease_out(u))
            for k in range(shown):
                color = s2.ACCENT if k < row['goals'] else s2.WHITE if k < row['target'] else SHOT_OFF
                d.rounded_rectangle((left+cell*k+3, y+pad, left+cell*(k+1)-3, y+h-pad), 10, fill=color)
            x = left+full+24
            total = str(row['value'])
            s2.settle(d, (x, y+h*.30), total, s2.num(58), u, s2.ACCENT if on else s2.WHITE, 'lm')
            d.text((x+8+d.textlength(total, font=s2.num(58)), y+h*.30+18), v['unit'], font=s2.jp(30), fill=SOFT, anchor='ls')
            if u >= 1:
                detail = f"枠内{row['target']}"+(f"・{row['goals']}得点" if row['goals'] else '')
                text(d, (x, y+h*.82), detail, 30, 226, s2.WHITE)
        st.live(at+.1, .8, bar)
    text(st.layer(.5, 'fade', .3), (X0, Y1-18), v['note'], 25, X1-X0, SOFT, 'Medium')


def games(st, v):
    """リーグの試合の一覧。話している試合へ、枠が移る。"""
    rows = v['games']
    spots = places(Y0+116, Y1, len(rows), 18, 200)
    settled = -9 if v.get('before') else 0      # 同じ一覧の2試合目は、枠だけが移る
    heading(st, v['title'], settled)
    where = {row['id']: spot for row, spot in zip(rows, spots)}
    for i, ((y, h), row) in enumerate(zip(spots, rows)):
        d = st.layer(settled+.12+.1*i, 'up')
        on = row['id'] == v['focus']
        glass(d, (X0, y, X1, y+h))
        mid = X0+500
        tint(d, (X0, y, mid, y+h), club_color(row['home']['name']), 'left', .62)
        color = s2.WHITE if on or not v['focus'] else v2.LABEL
        size, cy = min(76, h//2+4), y+h*.35
        score = f"{row['home']['score']} - {row['away']['score']}"
        d.text((mid, cy), score, font=s2.num(size), fill=s2.ACCENT if on else color, anchor='mm')
        half = d.textlength(score, font=s2.num(size))/2+26
        used = text(d, (mid-half, cy), row['home']['name'], 40, 500-half-132, color, 'Black', 'rm', 20)
        flag(d, mid-half-used-14-76, cy-20, row['home']['name'], 40)
        used = text(d, (mid+half, cy), row['away']['name'], 40, 500-half-132, color, 'Black', 'lm', 20)
        flag(d, mid+half+used+14, cy-20, row['away']['name'], 40)
        text(d, (X1-34, cy), row['note'], 28, 330, SOFT, 'Medium', 'rm', 18)
        text(d, (X0+40, y+h*.77), row['people'], min(36, h//3), X1-X0-80, color, 'Bold', minimum=20)
    if v['focus'] in where:
        new, old = where[v['focus']], where.get(v.get('before'))
        start = 0 if old else .12+.1*len(rows)

        def frame(d, u):
            e = s2.ease_sharp(u)
            y, h = (old[0]+(new[0]-old[0])*e, old[1]) if old else new
            d.rounded_rectangle((X0, y, X1, y+h), RADIUS, outline=s2.ACCENT+(round(255*(1 if old else e)),), width=5)
        st.live(start, .35, frame)


def ranks(st, v):
    """日本人選手のいるクラブの順位。左が上位、右が下位。"""
    heading(st, v['title'])
    width = (X1-X0-28)//2
    for column, (head, rows) in enumerate(v['columns']):
        x = X0+column*(width+28)
        text(st.layer(.1, 'fade', .3), (x+4, Y0+122), head, 34, width, SOFT)
        for i, ((y, h), row) in enumerate(zip(places(Y0+154, Y1, len(rows), 16, 170), rows)):
            d = st.layer(.15+.09*i+.12*column, 'up')
            on = row.get('on')
            glass(d, (x, y, x+width, y+h), on)
            tint(d, (x+3, y+3, x+width-3, y+h-3), club_color(row['club']), 'left', .6, RADIUS-3)
            v2.number_with_unit(d, x+34, y+h//2+32, row['rank'], '位', 88, s2.ACCENT if on else s2.WHITE, 30)
            flag(d, x+width-24-91, y+h*.27-24, row['club'], 48)
            text(d, (x+205, y+h*.27), row['club'], 42, width-335, weight='Black')
            text(d, (x+205, y+h*.55), row['league'], 25, width-230, SOFT, 'Medium', minimum=18)
            text(d, (x+205, y+h*.80), row['people'], 28, width-230, s2.WHITE, 'Bold', minimum=18)


def fixtures(st, v):
    """次の試合。日付・対戦・日本人選手。"""
    heading(st, v['title'])
    rows = v['rows']
    for i, ((y, h), row) in enumerate(zip(places(Y0+116, Y1-48, len(rows), 16, 150), rows)):
        d = st.layer(.15+.09*i, 'up')
        on = row.get('on')
        glass(d, (X0, y, X1, y+h), on)
        tint(d, (X0+3, y+3, X1-3, y+h-3), club_color(row['clubs'][0]), 'left', .5, RADIUS-3)
        d.text((X0+44, y+h//2), row['date'], font=s2.num(min(74, h-30)), fill=s2.ACCENT if on else s2.WHITE, anchor='lm')
        for k, club in enumerate(row['clubs']):
            flag(d, X0+256+k*94, y+h//2-22, club, 44)
        text(d, (X0+466, y+h*.34), row['match'], 44, 655, weight='Black')
        text(d, (X0+466, y+h*.75), row['people'], 30, 655, (224, 230, 242), 'Medium', minimum=18)
        if row.get('tag'):
            pill(d, X1-36, y+h//2, row['tag'], 30, 'r')
    text(st.layer(.5, 'fade', .3), (X0, Y1-14), v['note'], 25, X1-X0, SOFT, 'Medium')


def people(st, v):
    """出場の無かった選手。名前とクラブ、分かっている事情。"""
    heading(st, v['title'])
    rows = v['rows']
    cols = 1 if len(rows) <= 5 else 2
    lines = -(-len(rows)//cols)
    width = (X1-X0-20*(cols-1))//cols
    spots = places(Y0+116, Y1, lines, 16, 130)
    for i, row in enumerate(rows):
        x, (y, h) = X0+(i//lines)*(width+20), spots[i % lines]
        d = st.layer(.12+.06*(i % lines), 'up')
        glass(d, (x, y, x+width, y+h))
        tint(d, (x, y, x+width, y+h), club_color(row['club']), 'left', .5)
        color = s2.ACCENT if row['on'] else v2.LABEL
        if cols == 1:
            text(d, (x+40, y+h*.36), row['name'], 46, 560, weight='Black')
            text(d, (x+40, y+h*.77), row['club'], 28, 560, SOFT, 'Medium')
            text(d, (x+width-40, y+h//2), row['note'], 36, 640, color, anchor='rm')
        else:
            text(d, (x+34, y+h*.33), f"{row['name']}　{row['club']}", 34, width-60, minimum=18)
            text(d, (x+34, y+h*.74), row['note'], 26, width-60, color, 'Medium', minimum=18)


ASIDE = (1476, 104, 1886, 520)      # 章の札の下、二人の頭の上（12/22 本人「スペースが空いてる」）


def short_phrases(value):
    """文節。名前を「・」でつないだ長い文節は、その後ろでも折る（「ラ・リーガ」の中では折らない）。"""
    return tuple(p for part in caption_breaks.phrases(value) for p in re.split(r'(?<=[^ラ]・)', part) if p)


def aside(st, note):
    """右上のひと言。kind は「補足」「ヒント」「ずんだもんのひとこと」など。字は32px以上、最大7行。"""
    x0, y0, x1, y1 = ASIDE
    size, line = 34, 50
    f = s2.jp(size, 'Bold')
    probe = ImageDraw.Draw(Image.new('RGB', (8, 8)))
    rows = [r for r in caption_breaks.wrap(note['text'], lambda v: probe.textlength(v, font=f), x1-x0-60,
                                              splitter=short_phrases) if r]
    if y0+92+line*len(rows)+18 > y1:
        raise ValueError('右上のひと言が枠に入りません: '+note['text'])
    box = (x0, y0, x1, y0+92+line*len(rows)+18)
    d = st.layer(.45, 'up')
    glass(d, box)
    pill(d, x0+26, y0+46, note['kind'], 26)
    for i, row in enumerate(rows):
        v2.rich(d, x0+30, y0+88+line*i, row, size)
    return box[3]


# ---------------------------------------------------------------- 選手1人の長編（scripts/soccer_player_long.py）
def shotmap(st, v):
    """右がねらうゴールの、ピッチの半分。問いの画面は薄い点だけ、答えの画面で得点に色が付く。"""
    import soccer_shots_motion as shots
    reveal = v['reveal']
    held = -9 if reveal else 0      # 答えの画面は、ピッチと点を置いたまま色だけ付ける
    heading(st, v['title'], held)
    top, bottom, goal = Y0+128, Y1, X1-34
    scale = 720/52.5                # 1m の長さ。左の端がハーフライン
    left, middle = goal-720, (top+bottom)/2
    line = (255, 255, 255, 120)
    d = st.layer(held, 'fade', .2)
    d.rectangle((left, top, goal, bottom), fill=(255, 255, 255, 14))
    d = st.layer(held+.05, 'wipe', .6)
    d.rectangle((left, top, goal, bottom), outline=line, width=4)
    for half, deep in ((20.16, 16.5), (9.16, 5.5)):
        d.rectangle((goal-deep*scale, middle-half*scale, goal, middle+half*scale), outline=line, width=4)
    r = 9.15*scale
    d.arc((goal-11*scale-r, middle-r, goal-11*scale+r, middle+r), 127, 233, fill=line, width=4)
    d.arc((left-r, middle-r, left+r, middle+r), -90, 90, fill=line, width=4)
    d.ellipse((goal-11*scale-5, middle-5, goal-11*scale+5, middle+5), fill=line)
    d.rectangle((goal, middle-3.66*scale, goal+22, middle+3.66*scale), outline=s2.WHITE, width=5)

    def place(shot):
        x, y = shots.spot(shot)     # 縦長の図の位置を、ゴールからの距離と左右の m に戻して横に倒す
        return goal-(y-shots.GOAL_Y)/shots.SCALE*scale, middle+(x-shots.CENTER)/shots.SCALE*scale
    order = [s for s in v['points'] if not s['goal']]+[s for s in v['points'] if s['goal']]
    for i, shot in enumerate(order):
        x, y = place(shot)
        if not reveal:
            st.layer(.3+.04*i, 'fade', .2).ellipse((x-12, y-12, x+12, y+12), fill=(255, 255, 255, 40), outline=(255, 255, 255, 190), width=3)
        elif not shot['goal']:
            st.layer(held, 'fade', .2).ellipse((x-12, y-12, x+12, y+12), fill=(196, 204, 220, 255), outline=(12, 20, 48), width=2)
        else:
            st.layer(held, 'fade', .2).ellipse((x-12, y-12, x+12, y+12), fill=(255, 255, 255, 40), outline=(255, 255, 255, 190), width=3)
    if reveal:
        for i, shot in enumerate(s for s in order if s['goal']):
            x, y = place(shot)
            d = st.layer(.15+.14*i, 'fade', .25)
            d.ellipse((x-23, y-23, x+23, y+23), fill=s2.ACCENT+(70,))
            d.ellipse((x-15, y-15, x+15, y+15), fill=s2.ACCENT, outline=(12, 20, 48), width=3)
    goals = sum(s['goal'] for s in order)
    inside = sum(s['inside'] for s in order)
    wide = left-X0-30
    box = (X0, top, left-30, bottom)
    glass(st.layer(held+.1, 'fade', .25), box)
    if not reveal:
        d = st.layer(.2, 'mask', .45)
        text(d, (X0+40, top+80), '今季のシュート', 44, wide-60, SOFT)
        d.text((X0+40, top+360), str(len(order)), font=s2.num(250), fill=s2.WHITE, anchor='ls')
        d.text((X0+58+d.textlength(str(len(order)), font=s2.num(250)), top+360), '本', font=s2.jp(76, 'Bold'), fill=s2.WHITE, anchor='ls')
        text(st.layer(.4, 'fade', .3), (X0+40, bottom-60), '丸1つがシュート1本', 36, wide-60, SOFT, 'Medium')
        return
    for i, (label, value, color) in enumerate((('エリアの中', inside, s2.WHITE), ('エリアの外', len(order)-inside, s2.WHITE),
                                              ('得点', goals, s2.ACCENT))):
        y = top+40+i*170
        d = st.layer(.2+.2*i, 'up')
        text(d, (X0+40, y+70), label, 44, 260, color)
        d.text((left-130, y+120), str(value), font=s2.num(150), fill=color, anchor='rs')
        d.text((left-118, y+120), '本', font=s2.jp(48, 'Bold'), fill=s2.WHITE, anchor='ls')
    d = st.layer(.3, 'fade', .3)
    for x, label, fill in ((X0+40, '得点', s2.ACCENT), (X0+220, '得点以外', (196, 204, 220))):
        d.ellipse((x, bottom-56, x+28, bottom-28), fill=fill)
        text(d, (x+42, bottom-42), label, 34, 120)


BUILD_STEP = 2.2      # 台詞が1段ずつ追いつく間隔


def replay_times(v):
    """1本ずつの出る時刻。得点は間を長く取り、試合が替わる所でひと呼吸置く。"""
    out, t, day, first = [], .9, None, v['points'][0]['day']
    for shot in v['points']:
        if day not in (None, shot['day']):
            t += .22+(v['pause'] if day == first else 0)      # 最初の試合の後は、台詞が追いつくまで待つ
        out.append(t)
        t += .85 if shot['goal'] else .36
        day = shot['day']
    return out, t


def replay(st, v):
    """今季のシュートを打った順に1本ずつ流す。得点と、平均の選手が同じ本数で取る点を、左の2本の棒で競わせる。"""
    import soccer_shots_motion as shots
    heading(st, v['title'])
    top, bottom, goal = Y0+128, Y1, X1-34      # 縮尺と置き場所は shotmap と同じ
    scale = 720/52.5
    left, middle = goal-720, (top+bottom)/2
    line = (255, 255, 255, 120)
    d = st.layer(0, 'fade', .3)
    d.rectangle((left, top, goal, bottom), fill=(255, 255, 255, 14), outline=line, width=4)
    for half, deep in ((20.16, 16.5), (9.16, 5.5)):
        d.rectangle((goal-deep*scale, middle-half*scale, goal, middle+half*scale), outline=line, width=4)
    r = 9.15*scale
    d.arc((goal-11*scale-r, middle-r, goal-11*scale+r, middle+r), 127, 233, fill=line, width=4)
    d.arc((left-r, middle-r, left+r, middle+r), -90, 90, fill=line, width=4)
    mouth = (goal, middle-3.66*scale, goal+24, middle+3.66*scale)
    d.rectangle(mouth, outline=s2.WHITE, width=5)
    spots = []
    for shot in v['points']:
        x, y = shots.spot(shot)
        spots.append((max(left+20, goal-(y-shots.GOAL_Y)/shots.SCALE*scale), middle+(x-shots.CENTER)/shots.SCALE*scale))
    times, end = replay_times(v)
    glass(st.layer(0, 'fade', .3), (X0, top, left-30, bottom))
    total, average, most = len(v['points']), v['average']/100, max(v['goals'], 1)

    def draw(d, u):
        now = u*end if u < 1 else end+9
        done = [i for i, at in enumerate(times) if at <= now]
        for i in done:
            x, y, late, shot = *spots[i], now-times[i], v['points'][i]
            if not shot['goal']:
                d.ellipse((x-11, y-11, x+11, y+11), fill=(196, 204, 220, 255), outline=(12, 20, 48), width=2)
                continue
            glow = s2.clamp(1-(late-.3)/.6)
            if glow > 0:                       # 打った所からゴールへ伸びる線と、光るゴール
                e = s2.ease_out(s2.clamp(late/.22))
                d.line((x, y, x+(goal+10-x)*e, y+(middle-y)*e), fill=s2.ACCENT+(round(255*glow),), width=8)
                if late > .2:
                    d.rectangle(mouth, fill=s2.ACCENT+(round(200*glow),))
            d.ellipse((x-22, y-22, x+22, y+22), fill=s2.ACCENT+(70,))
            d.ellipse((x-14, y-14, x+14, y+14), fill=s2.ACCENT, outline=(12, 20, 48), width=3)
        goals = sum(v['points'][i]['goal'] for i in done)
        if done:
            shot = v['points'][done[-1]]
            flag(d, X0+36, top+30, shot['rival'], 48)
            text(d, (X0+148, top+54), f"{shot['label']} {shot['rival']}戦", 40, left-30-X0-170, s2.WHITE)
        d.text((X0+36, top+322), str(goals), font=s2.num(230), fill=s2.ACCENT, anchor='ls')
        d.text((X0+54+d.textlength(str(goals), font=s2.num(230)), top+322), '点', font=s2.jp(70), fill=s2.WHITE, anchor='ls')
        text(d, (left-60, top+298), f'{len(done)}/{total}本目' if done else f'全{total}本', 44, 260, SOFT, 'Bold', 'rm')
        for i, (name, value, on) in enumerate(((v['name'], goals, True), ('平均の選手', len(done)*average, False))):
            x, y = X0+36, top+386+i*116
            text(d, (x, y), name, 36, 320, s2.WHITE if on else SOFT, 'Black')
            d.text((left-60, y), f'{value}点' if on else f'{value:.1f}点', font=s2.jp(42, 'Black'), fill=s2.ACCENT if on else s2.WHITE, anchor='rm')
            d.rounded_rectangle((x, y+30, left-60, y+62), 10, fill=(255, 255, 255, 22))
            wide = (left-60-x)*value/most
            if wide > 1:
                d.rounded_rectangle((x, y+30, x+max(20, wide), y+62), 10, fill=s2.ACCENT if on else (150, 162, 188))
    st.live(0, end, draw)


def field(st, v):
    """全員を点で並べる。横がシュートの本数、縦が得点。斜めの線がリーグの平均。問いの画面には主役を出さず、答えの画面で足す。"""
    held = -9 if v['reveal'] else 0
    heading(st, v['title'], held)
    left, right, top, bottom = X0+90, X1-20, Y0+140, Y1-70
    low, high, most = v['low'], v['high'], v['most']

    def at(shots_, goals):
        return left+(shots_-low)/(high-low)*(right-left), bottom-goals/most*(bottom-top)
    d = st.layer(held+.1, 'fade', .3)
    for value in range(0, most+1, 5):
        y = at(low, value)[1]
        d.line((left, y, right, y), fill=(255, 255, 255, 40), width=2)
        d.text((left-18, y), str(value), font=s2.num(36), fill=SOFT, anchor='rm')
    for value in range(low, high+1, 10):
        d.text((at(value, 0)[0], bottom+32), str(value), font=s2.num(36), fill=SOFT, anchor='mm')
    text(d, (left+10, top-22), '得点', 32, 200, SOFT)
    text(d, (at((high-5 if (high-low) % 10 == 0 else high-3), 0)[0], bottom+32), 'シュート（本）', 32, 300, SOFT, anchor='mm')
    rate = v['average']/100
    st.live(held+.4, .8, lambda d, u: d.line((*at(low, low*rate), *at(low+(high-low)*max(.01, s2.ease_out(u)), (low+(high-low)*max(.01, s2.ease_out(u)))*rate)),
                                        fill=(255, 255, 255, 170), width=4))
    text(st.layer(held+1.1, 'fade', .3), (right-6, at(high, high*rate)[1]+72), f"リーグの平均 {v['average']}%", 32, 420, s2.WHITE, anchor='rm')
    seen = {}
    others = sorted((p for p in v['players'] if not p.get('on')), key=lambda p: (p['shots'], p['goals']))
    placed = []
    for p in others:                           # 同じ値の選手は少し横へずらし、人数が見えるようにする
        n = seen[p['shots'], p['goals']] = seen.get((p['shots'], p['goals']), -1)+1
        x, y = at(p['shots'], p['goals'])
        placed.append((x+n*9, y, p))

    def rise(d, u):
        for i, (x, y, p) in enumerate(placed):
            e = s2.ease_out(s2.clamp((u*2.2-i/len(placed)*1.2)))
            if e > 0:
                yy = bottom-(bottom-y)*e
                d.ellipse((x-13, yy-13, x+13, yy+13), fill=(176, 188, 212, 200), outline=(12, 20, 48), width=2)
    st.live(held+1.2, 2.2, rise)
    for x, y, p in placed:
        if p.get('name'):
            side = p.get('side', 'rm')
            text(st.layer(held+3.4, 'fade', .3), (x+(-26 if side == 'rm' else 26), y), p['name'], 32, 420, s2.WHITE, anchor=side)
    if not v['reveal']:
        return
    me = next(p for p in v['players'] if p.get('on'))
    x, y = at(me['shots'], me['goals'])

    def star(d, u):
        yy = bottom-(bottom-y)*s2.ease_out(u)
        d.line((x, bottom, x, yy), fill=s2.ACCENT+(110,), width=4)
        d.ellipse((x-32, yy-32, x+32, yy+32), fill=s2.ACCENT+(70,))
        d.ellipse((x-20, yy-20, x+20, yy+20), fill=s2.ACCENT, outline=(12, 20, 48), width=3)
    st.live(.15, .8, star)
    d = st.layer(.75, 'fade', .3)
    text(d, (x, y-62), me['name'], 44, 420, s2.ACCENT, 'Black', 'mm')


TIMELINE_STEP = .68      # 1試合ぶんを積む間隔
RESULTS = dict(win='勝', draw='分', loss='負')


def timeline(st, v):
    """キーパーの全試合を左から順に積む。下から止めた本数、その上に決められた本数。moving でない時は最初から並んでいて、on の試合だけ明るい。"""
    heading(st, v['title'], 0 if v['moving'] else -9)
    rows, moving = v['rows'], v['moving']
    top, base = Y0+232, Y1-112
    wide = (X1-X0)/len(rows)
    high = min(46, (base-top)//max(r['saves']+r['conceded'] for r in rows))
    marked = any(r['on'] for r in rows)
    d = st.layer(0 if moving else -9, 'fade', .3)
    d.line((X0, base+4, X1, base+4), fill=(255, 255, 255, 90), width=3)
    x = X0+4
    for label, fill in ((v['words'][0], s2.ACCENT), (v['words'][1], (160, 172, 198))):
        d.rounded_rectangle((x, Y0+112, x+34, Y0+136), 6, fill=fill)
        x += 46+text(d, (x+46, Y0+124), label, 34, 300)+44
    end = .5+TIMELINE_STEP*len(rows)

    def draw(d, u):
        now = u*end if moving and u < 1 else end+9
        done = [i for i in range(len(rows)) if .5+TIMELINE_STEP*i <= now]
        for i in done:
            row, late = rows[i], now-.5-TIMELINE_STEP*i
            dim = marked and not row['on']
            cx, count = X0+wide*(i+.5), row['saves']+row['conceded']
            for k in range(count):
                e = s2.clamp((late-k*.05)/.14)
                if e <= 0:
                    break
                y = base-high*(k+1)+(1-s2.ease_out(e))*-26
                color = s2.ACCENT if k < row['saves'] else (160, 172, 198)
                d.rounded_rectangle((cx-wide*.36, y+3, cx+wide*.36, y+high-3), 7, fill=color+(round((70 if dim else 255)*e),))
            if not count:                    # 枠に1本も飛んでこなかった試合
                d.text((cx, base-14), '0', font=s2.num(40), fill=(90, 102, 134) if dim else SOFT, anchor='ms')
            box = flag(d, round(cx-wide*.455), base+16, row['rival'], round(wide*.48))
            if dim and box:                  # 話していない試合は札も薄くする
                box = (box[0], box[1], box[2]+1, box[3]+1)
                part = d._image.crop(box)
                part.putalpha(part.getchannel('A').point(lambda a: a*3//10))
                d._image.paste(part, box)
            strong = row['on'] or not marked
            text(d, (cx, base+90), RESULTS[row['result']], 34, 80, (s2.ACCENT if row['result'] == 'win' else s2.WHITE) if strong else (120, 132, 158), 'Black', 'mm')
        if v.get('run') is not None and len(done) > v['run']:      # 負けなしの帯
            a, b = X0+wide*v['run']+6, X0+wide*(done[-1]+1)-6
            d.rounded_rectangle((a, Y0+206, b, Y0+214), 4, fill=s2.ACCENT)
            if b-a > 330:
                text(d, ((a+b)/2, Y0+182), f"{len(done)-v['run']}試合負けなし", 36, b-a-20, s2.ACCENT, 'Black', 'mm')
        saves, conceded = (sum(rows[i][key] for i in done if rows[i]['on'] or not marked) for key in ('saves', 'conceded'))
        x = X1
        for value, color in ((conceded, (190, 200, 222)), (saves, s2.ACCENT)):
            d.text((x, Y0+72), '本', font=s2.jp(34), fill=SOFT, anchor='rs')
            d.text((x-42, Y0+72), str(value), font=s2.num(92), fill=color, anchor='rs')
            x -= 190

    st.live(0 if moving else -9, end if moving else .3, draw)


def dots(st, v):
    """人を点で並べる図。縦と横の意味は軸の名前で示す。横の点線が平均。問いの画面には主役を出さず、答えの画面で足す。"""
    held = -9 if v['reveal'] else 0
    heading(st, v['title'], held)
    left, right, top, bottom = X0+110, X1-20, Y0+150, Y1-70
    (x0, x1, xs), (y0, y1, ys) = v['x']['range'], v['y']['range']

    def at(p):
        return left+(p['x']-x0)/(x1-x0)*(right-left), bottom-(p['y']-y0)/(y1-y0)*(bottom-top)
    d = st.layer(held+.1, 'fade', .3)
    for value in range(y0, y1+1, ys):
        y = at(dict(x=x0, y=value))[1]
        d.line((left, y, right, y), fill=(255, 255, 255, 40), width=2)
        d.text((left-18, y), f"{value}{v['y']['unit']}", font=s2.num(34), fill=SOFT, anchor='rm')
    for value in range(x0, x1+1, xs):
        d.text((at(dict(x=value, y=y0))[0], bottom+32), str(value), font=s2.num(36), fill=SOFT, anchor='mm')
    text(d, (left+10, top-26), v['y']['label'], 32, 500, SOFT)
    text(d, (right-6, top-26), v['x']['label'], 32, 700, SOFT, anchor='rm')
    line = at(dict(x=x0, y=v['average']['value']))[1]
    st.live(held+.4, .8, lambda d, u: d.line((left, line, left+(right-left)*max(.01, s2.ease_out(u)), line), fill=(255, 255, 255, 170), width=4))
    text(st.layer(held+1.1, 'fade', .3), (left+14, line+26), v['average']['label'], 32, 460, s2.WHITE)
    spots = [(*at(p), p) for p in sorted((p for p in v['players'] if not p.get('on')), key=lambda p: p['x'])]

    def rise(d, u):
        for i, (x, y, p) in enumerate(spots):
            e = s2.ease_out(s2.clamp(u*2.2-i/len(spots)*1.2))
            if e > 0:
                yy = bottom-(bottom-y)*e
                d.ellipse((x-15, yy-15, x+15, yy+15), fill=(176, 188, 212, 220), outline=(12, 20, 48), width=2)
    st.live(held+1.2, 2.2, rise)
    me = next(p for p in v['players'] if p.get('on'))
    probe = ImageDraw.Draw(Image.new('L', (8, 8)))

    def clear(x, y, name, size, reach, avoid):
        """ほかの丸と平均の線に重ならない名前の置き場所（右・左・上・下の順に試す）。"""
        w, h = probe.textlength(name, font=s2.jp(size, 'Black')), size*1.2
        ways = ((x+reach, y, 'lm', x+reach), (x+reach, y+16, 'lm', x+reach), (x-reach, y+16, 'rm', x-reach-w), (x-reach, y, 'rm', x-reach-w), (x, y-reach-h*.4, 'mm', x-w/2), (x, y+reach+h*.4, 'mm', x-w/2))
        def free(way):
            a, b = way[3], way[1]-h/2
            return a > left-60 and a+w < X1 and not b < line < b+h and not any(a-18 < q < a+w+18 and b-18 < r < b+h+18 for q, r in avoid)
        return next((way for way in ways if free(way)), ways[2])[:3]
    for x, y, p in spots:
        if p.get('name'):
            tx, ty, side = clear(x, y, p['name'], 32, 28, [(a, b) for a, b, q in spots if q is not p]+[at(me)])
            text(st.layer(held+3.4, 'fade', .3), (tx, ty), p['name'], 32, 420, s2.WHITE, anchor=side)
    if not v['reveal']:
        return
    x, y = at(me)

    def star(d, u):
        yy = bottom-(bottom-y)*s2.ease_out(u)
        d.line((x, bottom, x, yy), fill=s2.ACCENT+(110,), width=4)
        d.ellipse((x-34, yy-34, x+34, yy+34), fill=s2.ACCENT+(70,))
        d.ellipse((x-21, yy-21, x+21, yy+21), fill=s2.ACCENT, outline=(12, 20, 48), width=3)
    st.live(.15, .8, star)
    tx, ty, side = clear(x, y, me['name'], 44, 46, [(a, b) for a, b, _ in spots])
    text(st.layer(.75, 'fade', .3), (tx, ty), me['name'], 44, 520, s2.ACCENT, 'Black', side)


def build(st, v):
    """得点の組み立て。上の段の終わりから次の段が伸び、最後の段で合計になる。"""
    heading(st, v['title'])
    x, wide = X0+560, X1-X0-560-240
    total, start = v['total'], 0
    for i, ((y, h), row) in enumerate(zip(places(Y0+116, Y1-10, len(v['rows'])+1, 18, 160), v['rows']+[None])):
        at, on = .2+BUILD_STEP*i, row is None
        value, base = (total, 0) if on else (row['value'], start)
        d = st.layer(at, 'up')
        glass(d, (X0, y, X1, y+h), on)
        text(d, (X0+34, y+h//2), f"{v['name']}の得点" if on else row['name'], 42, 500, s2.ACCENT if on else s2.WHITE, 'Black')
        label = f'{total}点' if on else f"{'+' if i else ''}{row['value']}点"

        def bar(d, u, y=y, h=h, value=value, base=base, on=on, label=label):
            a = x+wide*base/total
            if base:
                d.line((a, y-18, a, y+h/2), fill=(255, 255, 255, 90), width=3)
            d.rounded_rectangle((a, y+h/2-32, a+max(14, wide*value/total*s2.ease_out(u)), y+h/2+32), 12, fill=s2.ACCENT if on else (150, 162, 188))
            s2.settle(d, (X1-28, y+h/2), label, s2.jp(58, 'Black'), u, s2.ACCENT if on else s2.WHITE, 'rm')
        st.live(at+.25, .8, bar)
        start += 0 if on else row['value']


def rates(st, v):
    """名前つきの横棒の比べ。まとまりごとに、いちばん大きい値が端まで伸びる。"""
    heading(st, v['title'])
    groups = v['groups']
    count = sum(len(g['rows']) for g in groups)
    head, gap = 66, 26
    step = min(150, (Y1-Y0-122-head*len(groups)-gap*(len(groups)-1))//count)
    y, order = Y0+122, 0
    # 右の文字が長い時は、棒を文字の手前で止める（全部の棒を同じ比で縮める）。
    wide = max(s2.jp(min(64, step-18), 'Black').getlength(r['text']) for g in groups for r in g['rows'])
    full = min(560, int(X1-30-wide-28-(X0+530)))
    for group in groups:
        text(st.layer(.1+.1*order, 'fade', .3), (X0+4, y+head//2), group['head'], 36, X1-X0, SOFT)
        y += head
        top = max(r['value'] for r in group['rows'])
        for row in group['rows']:
            st.subjects.append(((row['name'], row['text']), (X0, y+4, X1, y+step-4)))
            on, at = row['on'], .2+.14*order
            d = st.layer(at, 'up')
            glass(d, (X0, y+4, X1, y+step-4), on, 18)
            text(d, (X0+34, y+step//2), row['name'], 40, 470, s2.WHITE if on else v2.LABEL, 'Black')
            tall = min(58, step-30)

            def bar(d, u, y=y, row=row, on=on, top=top, tall=tall):
                x = X0+530
                end = x+max(24, full*row['value']/top*s2.ease_out(u))
                d.rounded_rectangle((x, y+(step-tall)//2, end, y+(step+tall)//2), 12, fill=s2.ACCENT if on else (150, 162, 188))
                s2.settle(d, (X1-30, y+step//2), row['text'], s2.jp(min(64, step-18), 'Black'), u, s2.ACCENT if on else s2.WHITE, 'rm')
            st.live(at+.1, .7, bar)
            y += step
            order += 1
        y += gap


def choice(st, v):
    """本数当ての3択。答えは次の画面。"""
    heading(st, v['title'])
    text(st.layer(.1, 'fade', .3), (X0+4, Y0+150), v['sub'], 42, X1-X0, SOFT)
    width = (X1-X0-2*28)//3
    for i, value in enumerate(v['options']):
        x = X0+i*(width+28)
        d = st.layer(.2+.14*i, 'up')
        glass(d, (x, Y0+220, x+width, Y1-20))
        mid = x+width//2
        d.text((mid, Y0+300), 'ABC'[i], font=s2.num(84), fill=s2.ACCENT, anchor='mm')
        d.text((mid, Y0+590), value, font=s2.num(230), fill=s2.WHITE, anchor='ms')
        d.text((mid, Y0+660), v['unit'], font=s2.jp(52, 'Bold'), fill=SOFT, anchor='mm')


def matches(st, v):
    """クラブの全試合を2列に。主役が得点した試合だけ明るく、得点の数だけ玉を置く。"""
    heading(st, v['title'])
    rows = v['rows']
    across = (len(rows)+1)//2
    width = (X1-X0-20)//2
    spots = places(Y0+116, Y1-46, across, 10, 92)
    for i, row in enumerate(rows):
        x, (y, h) = X0+(i//across)*(width+20), spots[i % across]
        st.subjects.append(((row['rival'], row['score'], row['date']), (x, y, x+width, y+h)))
        on = row['goals'] > 0
        d = st.layer(.12+.05*(i % across)+.2*(i//across), 'up')
        glass(d, (x, y, x+width, y+h), on, 16)
        color, cy = s2.WHITE if on else (128, 140, 166), y+h//2
        d.text((x+18, cy), row['date'], font=s2.num(36), fill=color, anchor='lm')
        flag(d, x+116, cy-20, row['rival'], 40)
        text(d, (x+204, cy), row['rival'], 32, 222, color, 'Black' if on else 'Medium', minimum=18)
        d.text((x+484, cy), row['score'], font=s2.num(44), fill=color, anchor='mm')
        if on:
            for k in range(row['goals']):
                cx = x+width-26-k*36
                d.ellipse((cx-15, cy-15, cx+15, cy+15), fill=s2.ACCENT)
        elif not row['played']:
            text(d, (x+width-16, cy), '出場なし', 24, 110, color, 'Medium', 'rm', 18)
    if v.get('summary'):
        d = st.layer(.85, 'up')
        glass(d, (X0, Y0+380, X1, Y1-100))
        text(d, ((X0+X1)//2, Y0+515), v['summary'], 68, X1-X0-80, s2.WHITE, 'Black', 'mm')
    d = st.layer(.5, 'fade', .3)
    d.ellipse((X0+4, Y1-30, X0+32, Y1-2), fill=s2.ACCENT)
    text(d, (X0+46, Y1-16), f"{v['name']}の得点。左の列から日付順。スコアは{v['club']}の点が先", 30, X1-X0-60, SOFT, 'Medium')


def ask(st, v):
    """字幕の上に次の動画、右上の人物の頭上に登録ボタンの場所を残す。"""
    d = st.layer(0, 'fade', .2)
    text(d, (X0+32, 170), v['title'], 38, 1150, s2.ACCENT)
    text(d, (X0+32, 264), v['question'], 64, X1-X0-64, weight='Black')
    text(d, (X0+32, 354), v['sub'], 36, X1-X0-64, SOFT, 'Medium')
    d.rounded_rectangle((112, 475, 726, 821), radius=18, outline=(255, 255, 255, 75), width=2)
    text(d, (419, 648), '次に見る', 36, 500, SOFT, anchor='mm')


RACE_STEP = .42          # 1点ぶんの間隔


def race_orders(rows):
    """決めた日の順の (日, 行の番号) と、k 点目まで積んだ時の並び（多い順、同じ数なら先に届いた順）。"""
    marks = sorted((day, i) for i, r in enumerate(rows) for day in r['days'])
    counts, reached, orders = [0]*len(rows), [0]*len(rows), [[]]
    for k, (_, i) in enumerate(marks):
        counts[i] += 1
        reached[i] = k
        orders.append(sorted((n for n in range(len(rows)) if counts[n]), key=lambda n: (-counts[n], reached[n])))
    return marks, orders


def race(st, v):
    """1年のゴールを決めた順に積み、多い順に並べ替わっていく図。四角1つが1点。"""
    heading(st, v['title'])
    rows = v['rows']
    marks, orders = race_orders(rows)
    top, step = Y0+118, min(60, (Y1-Y0-124)/len(rows))
    most, left = max(len(r['days']) for r in rows), X0+352
    cell = min(96, (X1-left-90)/most)
    end = .6+RACE_STEP*len(marks)+.3

    def draw(d, u):
        now = u*end if u < 1 else end+9
        k = min(len(marks), max(0, int((now-.6)/RACE_STEP)+1)) if now >= .6 else 0
        month = int((marks[k-1][0] if k else marks[0][0])[5:7]) if k < len(marks) or u < 1 else int(v['until'][5:7])
        d.text((X1-150, Y0+66), f'{month}月', font=s2.jp(58, 'Black'), fill=s2.WHITE, anchor='rs')
        d.text((X1-42, Y0+66), str(k), font=s2.num(84), fill=s2.ACCENT, anchor='rs')
        d.text((X1, Y0+66), '点', font=s2.jp(34), fill=SOFT, anchor='rs')
        if not k:
            return
        moved = s2.ease_out(s2.clamp((now-.6-RACE_STEP*(k-1))/(RACE_STEP*.8)))
        before, after = orders[k-1], orders[k]
        shown = {i: sum(m[1] == i for m in marks[:k]) for i in after}
        for place, i in enumerate(after):
            row, fresh = rows[i], marks[k-1][1] == i
            was = before.index(i) if i in before else place
            y = top+step*(was+(place-was)*moved)+step/2
            lead_, seen = place == 0, moved if i not in before else 1
            color = s2.ACCENT if lead_ else (176, 188, 212)
            tall = round(step*.72)
            if seen > .5:
                flag(d, X0, y-tall/2, row['club'], tall)
                text(d, (X0+82, y), row['name'], round(step*.78), left-X0-100, s2.WHITE if lead_ else (224, 230, 242), 'Black' if lead_ else 'Bold', minimum=18)
            for n in range(shown[i]):
                part = moved if fresh and n == shown[i]-1 else 1
                x = left+cell*n
                d.rounded_rectangle((x+3, y-step*.36, x+3+max(6, (cell-6)*part), y+step*.36), 7, fill=color)
            d.text((left+cell*shown[i]+16, y+1), str(shown[i]), font=s2.num(round(step*.86)), fill=s2.ACCENT if lead_ else s2.WHITE, anchor='lm')
    st.live(0, end, draw)


def outcome(pair):
    return '勝ち' if pair[0] > pair[1] else '負け' if pair[0] < pair[1] else '引き分け'


def worth(st, v):
    """得点した試合の結果と、その選手の得点を引いた時の結果。右端が増えた勝ち点。"""
    heading(st, v['title'])
    d = st.layer(.1, 'fade', .3)
    for x, label in ((X0+760, '試合の結果'), (X0+1040, 'ゴールが無ければ'), (X1-90, '勝ち点')):
        text(d, (x, Y0+118), label, 30, 270, SOFT, anchor='mm')
    for i, ((y, h), row) in enumerate(zip(places(Y0+146, Y1-10, len(v['rows']), 16, 176 if len(v['rows']) > 2 else 236), v['rows'])):
        at, cy, gain = .2+.22*i, y+h/2, row['worth'] > 0
        d = st.layer(at, 'up')
        glass(d, (X0, y, X1, y+h), gain, 20)
        d.text((X0+26, cy), row['date'], font=s2.num(46), fill=s2.WHITE, anchor='lm')
        flag(d, X0+150, round(cy-24), row['club'], 48)
        text(d, (X0+262, y+h*.36), row['name'], min(54, round(h*.34)), 340, weight='Black')
        text(d, (X0+262, y+h*.72), f"{row['rival']}戦"+(f"　{row['count']}得点" if row['count'] > 1 else ''), 30, 340, SOFT)
        for x, pair, color, late in ((X0+760, row['final'], s2.WHITE, 0), (X0+1040, row['less'], (190, 200, 222), .35)):
            lay = st.layer(at+.15+late, 'fade', .3)
            lay.text((x, y+h*.36), f'{pair[0]}-{pair[1]}', font=s2.num(min(100, round(h*.52))), fill=color, anchor='mm')
            text(lay, (x, y+h*.81), outcome(pair), min(32, round(h*.25)), 200, color, anchor='mm')
        text(st.layer(at+.4, 'fade', .3), (X0+898, cy), '→', 50, 60, SOFT, anchor='mm')
        lay = st.layer(at+.8, 'mask', .4)
        lay.text((X1-40, cy), f"＋{row['worth']}" if gain else '0', font=s2.jp(min(84, round(h*.6)), 'Black'), fill=s2.ACCENT if gain else SOFT, anchor='rm')


def worthrank(st, v):
    """増やした勝ち点の順位。hidden の数だけ、上の名前を伏せておく。下の順位から出る。"""
    held = -9 if v.get('before') else 0
    heading(st, v['title'], held)
    rows, top = v['rows'], max(r['value'] for r in v['rows'])
    for i, ((y, h), row) in enumerate(zip(places(Y0+112, Y1-6, len(rows), 10, 104), rows)):
        at, cy = held+.2+.14*(len(rows)-1-i), y+h/2
        d = st.layer(at, 'up')
        glass(d, (X0, y, X1, y+h), row['on'] and i >= v['hidden'], 18)
        place = 1+sum(r['value'] > row['value'] for r in rows)
        d.text((X0+56, cy), str(place), font=s2.num(round(h*.74)), fill=s2.ACCENT if place <= 2 else s2.WHITE, anchor='mm')
        if i < v['hidden']:
            text(d, (X0+260, cy), '？', round(h*.6), 90, SOFT, 'Black')
            continue
        flag(d, X0+112, round(cy-h*.3), row['club'], round(h*.6))
        text(d, (X0+260, cy), f"{row['name']}（{row['goals']}）", 42, 430, s2.WHITE, 'Black' if row['on'] else 'Bold')

        def bar(d, u, cy=cy, h=h, row=row):
            x = X0+710
            d.rounded_rectangle((x, cy-h*.27, x+max(20, 500*row['value']/top*s2.ease_out(u)), cy+h*.27), 11, fill=s2.ACCENT if row['on'] else (150, 162, 188))
            s2.settle(d, (X1-30, cy), f"＋{row['value']}", s2.jp(round(h*.62), 'Black'), u, s2.ACCENT if row['on'] else s2.WHITE, 'rm')
        st.live(at+.1, .6, bar)


LAYOUTS = dict(week_race=race, week_worth=worth, week_worthrank=worthrank, week_lead=lead, week_hook=hook, week_teaser=teaser, week_goal=goal, week_quiz=quiz, week_bars=bars,
               week_games=games, week_ranks=ranks, week_fixtures=fixtures, week_people=people,
               week_replay=replay, week_field=field, week_build=build, week_timeline=timeline, week_dots=dots,
               week_shotmap=shotmap, week_rates=rates, week_choice=choice, week_matches=matches, week_ask=ask)


@lru_cache(maxsize=4)
def _stage(key):
    v = json.loads(key)
    st = Stage()
    if v['layout'] == 'week_story':
        from story_panels import draw
        draw(st, v)
    else:
        LAYOUTS[v['layout']](st, v)
    st.below = aside(st, v['aside'])+source_card.GAP if v.get('aside') else source_card.TOP      # 情報源の札を置く高さ
    return st.seal()


def stage(v):
    return _stage(json.dumps(v, ensure_ascii=False, sort_keys=True))


def cues(v):
    """部品の動きに合わせた小さな効果音 [(秒, 種類, 案, 追加の音量dB)]。"""
    if v['layout'] == 'week_goal' and v['events']:
        return [(at, 'pop', 'a', -4 if e['on'] else -12) for e, at in zip(v['events'], goal_times(v)[0])]
    if v['layout'] == 'week_bars':
        return [(.25, 'rise', 'a', -8), (1.35, 'stop', 'a', -4)]
    if v['layout'] == 'week_replay':
        return [(at+(.2 if s['goal'] else 0), 'impact' if s['goal'] else 'pop', 'a', -7 if s['goal'] else -16) for at, s in zip(replay_times(v)[0], v['points'])]
    if v['layout'] == 'week_timeline':
        return [(.5+TIMELINE_STEP*i, 'pop', 'a', -13) for i in range(len(v['rows']))]+[(.5+TIMELINE_STEP*len(v['rows']), 'stop', 'a', -6)] if v['moving'] else []
    if v['layout'] == 'week_race':
        count = sum(len(r['days']) for r in v['rows'])
        return [(.6+RACE_STEP*i, 'pop', 'a', -13) for i in range(count)]+[(.6+RACE_STEP*count, 'stop', 'a', -6)]
    if v['layout'] == 'week_worth':
        return [(1.0+.22*i, 'pop', 'a', -10) for i, row in enumerate(v['rows']) if row['worth']]
    if v['layout'] == 'week_worthrank':
        return [] if v.get('before') else [(.2, 'rise', 'a', -9)]
    if v['layout'] in ('week_field', 'week_dots'):
        return [(.15, 'rise', 'a', -6), (.85, 'impact', 'a', -9)] if v['reveal'] else [(1.2, 'rise', 'a', -9)]
    if v['layout'] == 'week_build':
        steps = len(v['rows'])
        return [(.45+BUILD_STEP*i, 'rise', 'a', -9) for i in range(steps)]+[(.45+BUILD_STEP*steps, 'impact', 'a', -7)]
    return [(.15, 'impact', 'a', -9)] if v['layout'] == 'week_lead' else []


def sounds(v, panel_since, chapter_start):
    """この画面で鳴らす音。同じ札が続く間は、もう鳴った音を返さない。"""
    out = []
    if panel_since == 0:
        out.append((0.0, 'pop', 'b', -10) if v.get('before') else (0.0, 'transition', 'a' if chapter_start else 'b', -6 if chapter_start else -10))
    held = WIPE_HOLD if chapter_start and panel_since == 0 else 0
    out += [(round(at+held-panel_since, 3), kind, variant, db) for at, kind, variant, db in cues(v) if at+held >= panel_since]
    return sorted(out)


# ---------------------------------------------------------------- 地と章の切り替え
@lru_cache(maxsize=1)
def _mesh():
    """濃紺の中に、青と紫と青緑の光がにじむ地。少し大きく作り、ゆっくり動かす。"""
    import numpy as np
    w, h = W+160, H+90
    y, x = np.mgrid[0:h:4, 0:w:4].astype(np.float32)
    rgb = np.zeros(x.shape+(3,), np.float32)+np.array((8, 13, 32), np.float32)
    for cx, cy, r, color in ((.10, .05, .62, (30, 62, 150)), (.92, .30, .52, (74, 44, 140)), (.70, 1.05, .55, (10, 92, 104)),
                             (.25, .95, .45, (22, 34, 92))):
        fall = np.exp(-(((x/w-cx)*w/h)**2+(y/h-cy)**2)/(2*(r*.55)**2))[..., None]
        rgb += np.array(color, np.float32)*fall*.62
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    noise = np.random.default_rng(7).integers(-3, 4, (h, w, 1))
    im = Image.fromarray(np.clip(np.asarray(im, dtype=np.int16)+noise, 0, 255).astype(np.uint8))
    # ピッチの線（センターサークルとハーフライン）を、人物の後ろに薄く。
    lines = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lines)
    cx, cy = 1760, 620
    for r in (330, 14):
        d.ellipse((cx-r, cy-r, cx+r, cy+r), outline=(255, 255, 255, 34), width=5)
    d.line((cx, 0, cx, h), fill=(255, 255, 255, 34), width=5)
    im = im.convert('RGBA')
    im.alpha_composite(lines)
    return im.convert('RGB')


def background(clock):
    im = _mesh()
    dx, dy = 80+70*math.sin(clock*math.tau/46), 45+40*math.cos(clock*math.tau/38)
    return im.crop((round(dx), round(dy), round(dx)+W, round(dy)+H))


def match(panel, clock):
    """章に出てくるクラブの服の、うっすらした試合の地。素材が無い時と切った時は今までの地。"""
    if os.environ.get('COLLESPO_LONG_GROUND', 'match') != 'match' or not panel.get('ground'):
        return background(clock)
    import match_ground
    ground = panel['ground']
    if ground.get('sport') == 'mlb':
        clubs = match_ground.mlb_story(dict(title=ground['team']))
        names = tuple('mlb/wide_'+k for k in ground['shots'])
        im = match_ground.plate(clock, *match_ground.kits_of(clubs), (W, H), sport='mlb', sequence=names)
    else:
        im = match_ground.plate(clock, *kit_colors(*ground['clubs']), (W, H), ground['shot'])
    return im if im is not None else background(clock)


SLANT = 300


def still_visible(t):
    """章の帯がまだ通っていない右側（前の画面を残す所）。帯が渡り切ったら None。上の帯と字幕は新しい画面のまま。"""
    if t >= .32:
        return None
    edge = s2.ease_out(t/.32)*(W+SLANT*2)-SLANT
    mask = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(mask)
    d.polygon(((edge, H), (edge+SLANT, 0), (W+SLANT*2, 0), (W+SLANT*2, H)), fill=255)
    return keep_new_bars(mask)


def keep_new_bars(mask):
    d = ImageDraw.Draw(mask)
    d.rectangle((0, 0, W, 74), fill=0)
    d.rectangle((0, v2.CAP[1], v2.CAP[2], H), fill=0)
    return mask


def fading_out(t):
    """章の途中で画面が替わる時は、前の画面を短く消す（空の画面に急に切り替わらない）。"""
    return keep_new_bars(Image.new('L', (W, H), round(255*(1-s2.clamp((t+1/30)/FADE))))) if t < FADE else None


def chapter_wipe(im, t, number, name):
    """章の頭：斜めの帯が左から入り、章の名前を見せて右へ抜ける。"""
    if t >= WIPE:
        return im
    slant = SLANT

    def band(d, start, end, color):
        a, b = start*(W+slant*2)-slant, end*(W+slant*2)-slant
        if b > a:
            d.polygon(((a, H), (a+slant, 0), (b+slant, 0), (b, H)), fill=color)
    enter, leave = s2.ease_out(t/.32), s2.ease_out((t-.72)/(WIPE-.72)) if t > .72 else 0
    late, gone = s2.ease_out((t-.06)/.32), s2.ease_out((t-.66)/(WIPE-.72)) if t > .66 else 0
    d = ImageDraw.Draw(im, 'RGBA')
    band(d, leave, enter, s2.ACCENT)
    band(d, min(gone, 1), late, (12, 20, 48))
    u = s2.clamp((t-.14)/.3)
    if u > 0 and gone < .5:
        lay = Image.new('RGBA', (W, 300), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        ld.text((200, 160), str(number), font=s2.num(230), fill=s2.ACCENT, anchor='lm')
        x = 200+ld.textlength(str(number), font=s2.num(230))+60
        text(ld, (x, 164), name, 150, W-x-200, weight='Black')
        shift = round((1-s2.ease_sharp(u))*300)
        lay = faded(lay.crop((0, 0, W, 300-shift)) if shift else lay, 1-s2.clamp(gone*2))
        im.paste(lay, (0, 390+shift), lay)
    return im


def render(t, seg, topic, panel, *, chapters, progress, panel_t, chapter_t, clock):
    import generate_longform as gl
    import longform_render_v3 as v3
    v, who = panel['v2'], gl._speaker(seg)
    index = v3.chapter_index(seg, chapters)
    opening = index and abs(chapter_t-panel_t) < .001
    held = WIPE_HOLD if opening else 0
    im = match(panel, panel_t if v['layout'] == 'week_story' else clock)
    is_card = seg.get('kind') in ('intro', 'outro')
    v2.portraits(im, who['name'], is_card, seg.get('text', ''), t, clock, (seg.get('meta') or {}).get('looks'))
    # 動画の1コマ目を空の画面にしない。
    early = .35 if abs(clock-panel_t) < .001 else 0
    motion = panel.get('_story')
    if motion:
        import story_motion
        entering = story_motion.paint(im, v, motion, clock)
    else:
        board = stage(v)
        board.paste(im, panel_t-held+early)
        entering = panel_t-held < board.end
        if not entering and panel.get('_player_pages'):
            import story_motion
            story_motion.player_focus(im, board, clock, panel['_player_pages'])
    # 答えを伏せている間も、出典の札の場所は完成した札に合わせて動かさない。
    source_card.paint(im, seg, t, stage(v).below)
    d = ImageDraw.Draw(im, 'RGBA')
    v2.header(d, topic, chapters, index, progress)
    if motion and motion.get('door') and clock >= motion['door'][0]:
        start, target = motion['door']
        number = v3.chapter_index(target, chapters)
        if number:
            im = chapter_wipe(im, clock-start, number+1, v3._chapter_title(chapters[number]))
            d = ImageDraw.Draw(im, 'RGBA')
    elif not motion and index and chapter_t < WIPE:
        name = chapters[index]['title'] if isinstance(chapters[index], dict) else chapters[index]
        im = chapter_wipe(im, chapter_t, index+1, name)
        d = ImageDraw.Draw(im, 'RGBA')
    if not is_card:
        v2.caption(d, seg, who['name'], radius=20)
    d.text((v2.CAP[0], 1062), v3.CREDIT, font=s2.jp(18, 'Medium'), fill=SOFT, anchor='lm')
    im.info['longform_v2'] = dict(layout=v['layout'], entering=entering)
    im.info['own_motion'] = True
    if motion:
        return im
    if index and chapter_t < WIPE:
        im.info['still_visible'] = still_visible(chapter_t)
    elif abs(clock-panel_t) >= .001:
        im.info['still_visible'] = fading_out(panel_t)
    return im
