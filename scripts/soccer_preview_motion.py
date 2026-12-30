"""予告の掛け合いの縦の画面。問い（ずんだもん）で枠を出し、答え（めたん）で数字が入る。

動きは「折れ線が今の順位まで走る」「棒が勝点まで伸びる」「丸が1試合ずつ入る」など、数字の意味と同じ動きだけにし、
答えの途中で止まる。回転・めくり・弾みは使わない。部品は週まとめの長尺（longform_v2_week）と同じ物を使う。
"""
from functools import lru_cache
import json
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import longform_v2 as v2
import longform_v2_week as week
import style_v2 as s2

W, H = 1080, 1920
L, R = 72, 930                      # 右の端は YouTube のボタンの内側
TOP, BOTTOM = 236, 978              # 上の札の下から、字幕の上まで
SOFT = (196, 206, 226)
RED = (255, 104, 104)
WIPE = .42                          # 画面の切り替えの長さ
MARK = dict(W=('勝', s2.ACCENT, v2.NAVY), D=('分', (150, 162, 188), v2.NAVY), L=('負', (74, 44, 62), RED))


class Stage(week.Stage):
    """縦の大きさで描き、止まった形の字の位置を検査用に残す。"""
    def __init__(self):
        super().__init__(W, H)
        self.texts = []
        self.drop = 0

    def reach(self):
        """止まった形で字と図が使う上下の端。"""
        ends = []
        for item in self.items:
            if 'lay' in item:
                box = item['box']
            else:
                probe = Image.new('RGBA', self.size, (0, 0, 0, 0))
                item['draw'](ImageDraw.Draw(probe), 1)
                box = probe.getbbox()
            if box:
                ends.append((box[1], box[3]))
        return ends

    def lower(self, drop):
        self.drop = drop
        for row in self.texts:
            a, b, c, d = row['box']
            row['box'] = [a, b+drop, c, d+drop]

    def paste(self, im, t):
        area = im.crop((0, self.drop, W, H))
        super().paste(area, t)
        im.paste(area, (0, self.drop))

    def note(self, d, xy, value, font, anchor, role):
        self.texts.append(dict(role=role, box=[round(v) for v in d.textbbox(xy, str(value), font=font, anchor=anchor)], text=str(value)))


def put(st, d, xy, value, size, width, color=s2.WHITE, weight='Black', anchor='lm', role='national_fact', minimum=40):
    f, _ = v2.fit(d, value, size, width, weight, minimum)
    d.text(xy, value, font=f, fill=color, anchor=anchor)
    st.note(d, xy, value, f, anchor, role)
    return d.textlength(str(value), font=f)


def small(st, d, xy, value, size=34, width=800, color=SOFT, anchor='lm'):
    return put(st, d, xy, value, size, width, color, 'Bold', anchor, 'supplement', 30)


def number(st, d, xy, value, size, color=s2.ACCENT, anchor='ls', note=True):
    f = s2.num(size)
    d.text(xy, str(value), font=f, fill=color, anchor=anchor)
    if note:
        st.note(d, xy, value, f, anchor, 'national_fact')
    return d.textlength(str(value), font=f)


def colors(scene):
    """クラブの色。似た色どうしなら、相手を中立の青にする。"""
    hero = scene['hero']
    side = 'away' if hero == 'home' else 'home'
    one, two = week.club_color(scene['teams'][hero]), week.club_color(scene['teams'][side])
    if sum(abs(a-b) for a, b in zip(one, two)) < 120:
        two = week.NEUTRAL
    return {hero: one, side: two}


def person(st, d, scene, side, xy, size=46, width=300):
    """クラブ名の右に、所属する日本人選手の名前。クラブ名に使える幅を減らす分を返す。"""
    name = (scene.get('people') or {}).get(side)
    if not name:
        return 0
    return small(st, d, xy, name, size, width, s2.ACCENT, 'rm')+30


def rival(scene):
    return 'away' if scene['hero'] == 'home' else 'home'


def opponent(ask, d, v, y, width, name_y, name_width):
    """最初の札の右側。元の文字を縮めず、空いている所だけ使う。"""
    side = rival(v)
    club = '対 ' + v['teams'][side]
    name = v['people'].get(side)
    if d.textlength(club, font=s2.jp(34, 'Bold')) <= width:
        small(ask, d, (R, y), club, 34, width, anchor='rm')
    if name and d.textlength(name, font=s2.jp(46, 'Bold')) <= name_width:
        person(ask, d, v, side, (R, name_y), width=name_width)


# ---------------------------------------------------------------- 画面（ask＝問いの間に出す物、tell＝答えで入る物）
def table(ask, tell, v):
    """節ごとの順位の折れ線。線の先と大きな数字が、同じ速さで今の順位まで動く。"""
    path = [v['previous']]+v['history']
    count = v['teams_count']
    x0, x1, y0, y1 = 110, R-34, 640, 930
    d = ask.layer(0, 'fade', 0)
    put(ask, d, (L, 306), v['teams'][v['hero']], 104, R-L-person(ask, d, v, v['hero'], (R, 316), 54))

    def at(i, rank):
        return x0+(x1-x0)*i/(len(path)-1), y0+(y1-y0)*(rank-1)/(count-1)

    d = ask.layer(0, 'fade', 0)
    for rank in sorted({1, count//2, count}):
        y = at(0, rank)[1]
        d.line((x0, y, R, y), fill=(255, 255, 255, 40), width=2)
        small(ask, d, (x0-14, y), str(rank), 30, 60, anchor='rm')
    for x, word, side in ((x0, '昨季', 'lm'), (x1+20, '今', 'rm')):
        small(ask, d, (x, 962), word, 30, 100, anchor=side)
    small(ask, d, (R, 420), f"昨季は{v['previous']}位", 48, 380, s2.WHITE, 'rm')
    if v.get('opening'):
        opponent(ask, d, v, 500, 438, 562, 438)
    tone, hold, run = s2.ACCENT, .2, 1.3

    def draw(d, u):
        u = s2.clamp((u*(hold+run)-hold)/run)       # 最初の一瞬は昨季の順位を見せる
        pos = s2.ease_out(u)*(len(path)-1)
        i = min(int(pos), len(path)-2)
        part = pos-i
        now = path[i]+(path[i+1]-path[i])*part
        points = [at(k, path[k]) for k in range(i+1)]+[at(pos, now)]
        if len(points) > 1:
            under = points+[(points[-1][0], y1+16), (points[0][0], y1+16)]
            d.polygon(under, fill=(255, 255, 255, 30))
            d.line(points, fill=s2.WHITE, width=9, joint='curve')
        x, y = points[-1]
        for r, alpha in ((26, 70), (15, 255)):
            d.ellipse((x-r, y-r, x+r, y+r), fill=tone+(alpha,))
        shown = str(v['rank'] if u >= 1 else round(now))
        wide = d.textlength(str(v['rank']), font=s2.num(250))
        # 1けたの間も「位」のすぐ左に置く（左端に置くと「3　位」と間があく）。
        room = max(0, wide-d.textlength(shown, font=s2.num(250)))
        d.text((L-6+room, 602), shown, font=s2.num(250), fill=tone if u >= 1 else s2.WHITE, anchor='ls')
        d.text((L+max(wide, d.textlength(shown, font=s2.num(250)))+12, 600), '位', font=s2.jp(84), fill=s2.WHITE, anchor='ls')
    ask.live(0, hold+run, draw)
    st = ImageDraw.Draw(Image.new('RGBA', (W, H)))
    ask.note(st, (L-6, 602), str(v['rank']), s2.num(250), 'ls', 'national_fact')
    d = tell.layer(.9, 'mask', .45)
    text = tell.layer(.9, 'mask', .45)
    wide = number(tell, text, (R-60, 596), v['points'], 130, s2.WHITE, 'rs')
    put(tell, text, (R-60, 590), '点', 52, 60, anchor='ls')
    small(tell, d, (R-60-wide-22, 562), '勝点', 46, 200, SOFT, 'rm')


def gap(ask, tell, v):
    """勝点の棒。2本が伸びて、その差が大きな数字になる。"""
    tones = colors(v)
    order = [v['hero'], rival(v)]
    order.sort(key=lambda s: -v['points'][s])
    top = max(v['points'].values())
    full = R-L-150
    for i, side in enumerate(order):
        y = 268+i*204
        d = ask.layer(0, 'fade', 0) if v.get('opening') else ask.layer(.08+.08*i, 'mask', .45)
        x = L
        if v['ranks'][side]:
            rank = f"{v['ranks'][side]}位"
            x += put(ask, d, (L, y+36), rank, 60, 200, s2.ACCENT)+26
        put(ask, d, (x, y+36), v['teams'][side], 72, R-x-person(ask, d, v, side, (R, y+38)))
        d = ask.layer(.2+.08*i, 'wipe', .4)
        d.rounded_rectangle((L, y+92, L+full, y+166), 16, fill=(255, 255, 255, 26))

        def bar(d, u, side=side, y=y):
            e = s2.ease_out(u)
            end = L+max(32, full*v['points'][side]/max(1, top)*e)
            d.rounded_rectangle((L, y+92, end, y+166), 16, fill=tones[side], outline=(255, 255, 255, 120), width=2)
            s2.settle(d, (R, y+162), v['points'][side], s2.num(92), u, s2.WHITE, 'rs')
        tell.live(.1+.35*i, .9, bar)
        tell.note(ImageDraw.Draw(Image.new('RGBA', (W, H))), (R, y+162), v['points'][side], s2.num(92), 'rs', 'national_fact')
    d = ask.layer(.35, 'fade', .3)
    d.line((L, 690, R, 690), fill=(255, 255, 255, 56), width=2)
    put(ask, d, (L, 850), '勝点の差', 72, 400, anchor='lm')

    def total(d, u):
        s2.settle(d, (R, 948), v['gap'], s2.num(260), u, anchor='rs')
    tell.live(1.5, .6, total)
    tell.note(ImageDraw.Draw(Image.new('RGBA', (W, H))), (R, 948), v['gap'], s2.num(260), 'rs', 'national_fact')


def form(ask, tell, v):
    """直近5試合。古い順に1つずつ入る。"""
    size, step = 128, 174
    small(ask, ask.layer(0, 'fade', .2), (L, 278), 'リーグ戦の直近5試合　右が最新', 38)
    for i, side in enumerate((v['hero'], rival(v))):
        y = 356+i*318
        put(ask, ask.layer(.05+.08*i, 'mask', .45), (L, y), v['teams'][side], 76, R-L)
        d = ask.layer(.15+.08*i, 'up', .4)
        for k in range(5):
            x = L+k*step
            d.ellipse((x, y+66, x+size, y+66+size), outline=(255, 255, 255, 90), width=4)
        for k, mark in enumerate(v['form'][side]):
            word, fill, ink = MARK[mark]
            x = L+k*step
            d = tell.layer(.15+i*1.1+k*.17, 'fade', .16)
            d.ellipse((x, y+66, x+size, y+66+size), fill=fill, outline=RED if mark == 'L' else None, width=4)
            put(tell, d, (x+size/2, y+64+size/2), word, 68, size, ink, anchor='mm')


def h2h(ask, tell, v):
    """前回の対戦。2チームの色の板に、得点が下からせり上がる。"""
    tones = colors(v)
    small(ask, ask.layer(0, 'fade', .2), (L, 278), f"リーグ戦の前回　{v['date']}", 40)
    order = ('home', 'away')
    best = max(v['score'].values())
    for i, side in enumerate(order):
        y = 334+i*320
        box = (L, y, R, y+296)
        d = ask.layer(.05+.1*i, 'up', .42)
        week.glass(d, box)
        week.tint(d, box, tones[side], 'left', .95)
        put(ask, d, (L+44, y+148), v['teams'][side], 80, 540)
        won = v['score'][side] == best and len(set(v['score'].values())) == 2
        d = ask.layer(.3, 'fade', .2)
        d.line((R-230, y+40, R-230, y+256), fill=(255, 255, 255, 60), width=2)
        d = tell.layer(.35+.3*i, 'mask', .5)
        number(tell, d, (R-115, y+254), v['score'][side], 250, s2.ACCENT if won else s2.WHITE, 'ms')
        if won:
            tell.live(.95, .4, lambda d, u, box=box: d.rounded_rectangle(box, week.RADIUS, outline=s2.ACCENT+(round(255*u),), width=6))


def player(ask, tell, v):
    """日本人選手の今季。得点とアシストの板。"""
    tones = colors(v)
    d = ask.layer(0, 'fade', 0)
    club_width = small(ask, d, (L, 278), v['teams'][v['hero']], 44)
    name_width = put(ask, d, (L, 372), v['name'], 140, R-L)
    if v.get('opening'):
        opponent(ask, d, v, 278, R-L-club_width-24, 372, R-L-name_width-24)
    tiles = [(k, u) for k, u in ((v['goals'], '得点'), (v['assists'], 'アシスト')) if k]
    wide = (R-L-24*(len(tiles)-1))/len(tiles)
    for i, (value, unit) in enumerate(tiles):
        x = L+i*(wide+24)
        box = (x, 482, x+wide, 938)
        d = ask.layer(.1+.1*i, 'up', .42)
        week.glass(d, box)
        week.tint(d, box, tones[v['hero']], 'left', .9)
        put(ask, d, (x+wide/2, 872), unit, 68, wide-40, anchor='mm')

        def count(d, u, x=x, value=value):
            s2.settle(d, (x+wide/2, 800), value, s2.num(300), u, anchor='ms')
        tell.live(.3+.45*i, .6, count)
        tell.note(ImageDraw.Draw(Image.new('RGBA', (W, H))), (x+wide/2, 800), value, s2.num(300), 'ms', 'national_fact')


def kickoff(ask, tell, v):
    """開始時刻と、コメントの呼びかけ。"""
    tones = colors(v)
    for i, side in enumerate(('home', 'away')):
        y = 256+i*150
        box = (L, y, R, y+132)
        d = ask.layer(.05+.1*i, 'up', .42)
        week.glass(d, box)
        week.tint(d, box, tones[side], 'left', .95)
        put(ask, d, (L+44, y+66), v['teams'][side], 76, R-L-90-person(ask, d, v, side, (R-36, y+68)))
    d = ask.layer(.25, 'mask', .45)
    small(ask, d, (L, 606), f"日本時間　{v['day']}　{v['half']}", 48, R-L, s2.WHITE)
    number(tell, tell.layer(.35, 'mask', .55), (L-4, 868), v['time'], 270, s2.ACCENT)
    d = tell.layer(1.0, 'up', .4)
    d.rounded_rectangle((L, 890, R, 958), 34, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 923), 'どちらが勝つか、コメントで', 44, R-L-60, v2.NAVY, anchor='mm')


SCENES = dict(table=table, gap=gap, form=form, h2h=h2h, player=player, kickoff=kickoff)


@lru_cache(maxsize=16)
def _stages(key):
    v = json.loads(key)
    ask, tell = Stage(), Stage()
    SCENES[v['kind']](ask, tell, v)
    ask, tell = ask.seal(), tell.seal()
    settle(ask, tell)
    return ask, tell


def settle(ask, tell):
    """問いと答えを同じ幅だけ下げ、上の札と台詞欄の真ん中に置く。場面は台詞欄が上にあった頃の高さで描いてある。"""
    import short_cast
    ends = ask.reach()+tell.reach()
    if ends:
        above, below = min(a for a, _ in ends)-TOP, short_cast.BODY_BOTTOM-max(b for _, b in ends)
        drop = max(0, min(80, (below-above)//2))
        ask.lower(drop)
        tell.lower(drop)


def stages(scene):
    return _stages(json.dumps(scene, ensure_ascii=False, sort_keys=True))


def cues(scene, asking):
    """部品の動きに合わせた小さな効果音 [(区間の頭からの秒, 種類, 案, 追加の音量dB)]。"""
    if asking:
        return [(.2, 'rise', 'a', -9), (1.5, 'stop', 'a', -5)] if scene['kind'] in ('table', 'rate') else []
    found = CUES.get(scene['kind'], [])
    return found(scene) if callable(found) else found


CUES = dict(gap=[(.1, 'rise', 'a', -10), (1.95, 'stop', 'a', -4)],
                form=[(.15+i*1.1+k*.17, 'pop', 'a', -12) for i in range(2) for k in range(5)],
                h2h=[(.45, 'pop', 'a', -8), (.75, 'pop', 'a', -5)],
                player=[(.75, 'pop', 'a', -7)], kickoff=[(.45, 'impact', 'a', -10)])


# ---------------------------------------------------------------- 地と切り替え
@lru_cache(maxsize=16)
def _light(one, two):
    """左上から主役の色、右下から相手の色が差す光。"""
    small_ = Image.new('RGBA', (W//8, H//8), (0, 0, 0, 0))
    d = ImageDraw.Draw(small_)
    w, h = small_.size
    d.ellipse((-w*.55, -h*.05, w*.75, h*.36), fill=one+(165,))
    d.ellipse((w*.5, h*.26, w*1.5, h*.62), fill=two+(140,))
    small_ = small_.filter(ImageFilter.GaussianBlur(20))
    fade = Image.linear_gradient('L').rotate(180).resize((w, h)).point(lambda p: min(255, round(p*1.5)))
    small_.putalpha(ImageChops.multiply(small_.getchannel('A'), fade))
    return small_.resize((W, H), Image.BICUBIC)


def ground(im, scene, clock=0.0, shot=0):
    """問いごとに場面（shot）を替え、斜めの帯と一緒に中継のカメラが切り替わったように見せる。"""
    tones = colors(scene)
    if os.environ.get('COLLESPO_SHORT_GROUND', 'broadcast') == 'broadcast':
        import broadcast_ground
        import match_ground
        kits = week.kit_colors(*(scene['teams'].get(side) for side in (scene['hero'], rival(scene))))
        light = match_ground.plate(clock, *kits, (W, H), shot)
        if light is None:                                    # 映像の素材が無い時は、描いた中継の地
            light = broadcast_ground.plate(clock, tones[scene['hero']], tones[rival(scene)], (W, H))
        else:
            match_ground.LAST.update(one=kits[0], two=kits[1], shot=shot, sport='soccer', tone=tones[scene['hero']])
        light = light.convert('RGBA')
    else:
        light = _light(tones[scene['hero']], tones[rival(scene)])
    head = im.crop((0, 0, W, TOP))
    im.paste(light, (0, 0), light)
    im.paste(head, (0, 0), head.convert('L').point(lambda p: max(0, min(255, (p-70)*3))))     # 上の札の白い字を色で染めない




def flags(im, scene):
    """上の札の右に、出てくるクラブの旗。主役が左。"""
    names = [scene['teams'][side] for side in (scene['hero'], rival(scene)) if scene['teams'].get(side)]
    names = [name for name in names if week.flag_club(name)]
    d = ImageDraw.Draw(im, 'RGBA')
    for i, name in enumerate(names):
        box = week.flag(d, R-(len(names)-i)*FLAG_W-(len(names)-1-i)*14, 162, name, FLAG_H)
        r3_box(im, box, week.flag_club(name)['abbr'])


FLAG_H, FLAG_W = 54, 103


def r3_box(im, box, value):
    import review_render_v3 as r3
    r3.record_box(im, 'decoration', [round(v) for v in box], value)


def body(im, scene, t, asking, delay=0):
    ask, tell = stages(scene)
    ask.paste(im, t-delay if asking else 1e9)
    if not asking:
        tell.paste(im, t)


def wipe(old, new, t, color):
    """斜めの帯が左から右へ通り、通った所から次の画面になる。"""
    e = s2.clamp(t/WIPE)
    e = e*e*(3-2*e)
    import short_cast
    bottom = short_cast.BODY_BOTTOM
    lean, height = 260, bottom-TOP
    x = -lean-150+(W+lean+300)*e
    mask = Image.new('L', (W, height), 0)
    ImageDraw.Draw(mask).polygon([(-lean-400, 0), (x+lean, 0), (x, height), (-lean-400, height)], fill=255)
    area = (0, TOP, W, bottom)
    out = Image.composite(new.crop(area), old.crop(area), mask).convert('RGBA')
    bands = Image.new('RGBA', out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(bands)
    for shift, wide, fill in ((0, 118, color+(255,)), (118, 20, s2.ACCENT+(255,))):
        d.polygon([(x+lean+shift, 0), (x+lean+shift+wide, 0), (x+shift+wide, height), (x+shift, height)], fill=fill)
    out.alpha_composite(bands)
    new.paste(out.convert(new.mode), (0, TOP))


def frame(t, seg, doc, clubs, *, cast, source):
    """1コマ。字幕・二人・出典は、ほかの話題ショートと同じ部品で上に重ねる。"""
    import review_render_v3 as r3
    import short_cast
    import soccer_v5_cards as cards
    from duo import ZUNDA
    scene = seg['meta']['scene']
    asking = seg['speaker'] == ZUNDA
    im = cards.canvas(t, clubs, doc['screen_title'])
    plain = im.copy() if asking and seg['meta']['panel'] and t < WIPE else None
    clock = r3._PROGRAM_CLOCK[0] if r3._PROGRAM_CLOCK[0] is not None else t
    ground(im, scene, clock, seg['meta']['panel'])
    flags(im, scene)
    body(im, scene, t, asking, .16 if seg['meta']['panel'] else 0)
    if plain is not None:
        before = next(s['meta']['scene'] for s in doc['segments'] if s['meta'].get('panel') == seg['meta']['panel']-1)
        ground(plain, before, clock, seg['meta']['panel']-1)
        flags(plain, before)
        body(plain, before, 1e9, False)
        wipe(plain, im, t, colors(scene)[scene['hero']])
        im.info['v2_slide'] = dict(phase='enter')
    ask, tell = stages(scene)
    im.info.update(soccer_readable=True, semantic_items=[], short_cast=True, readable_motion='問いで枠、答えで数字。斜めの帯0.42秒で切り替え')
    im.info['v3_layout'] += [dict(row) for row in ask.texts+([] if asking else tell.texts)]
    ctx = r3._CAPTION
    line = r3.current_sentence(t, ctx['text'], ctx['duration']) if ctx['text'] else ''
    speaker = 'zundamon' if asking else 'metan'
    cast(im, speaker, line, t, clock, ctx['duration'], caption=dict(ctx, looks=seg['meta'].get('looks')))
    short_cast.caption(im, speaker, t)
    short_cast.source(im, source.removeprefix('音声: ').replace('　出典: ', ' / ')+'　立ち絵: 坂本アヒル', SOFT)
    note = (doc.get('topic_summary') or {}).get('memo') or doc.get('memo')
    if note and seg['meta']['panel'] < 2:
        short_cast.memo(im, note, 9 if seg['meta']['panel'] or not asking else t, s2.ACCENT)
    im.info['readable_zones'] = dict(body=[L, TOP, R, short_cast.BODY_BOTTOM], caption=short_cast.CAPTION,
                                     portrait=[0, short_cast.CAPTION[3], W, H])
    im.info['timeline_scene'] = scene['kind']
    return im


def track_cues(segments, seconds):
    """動画全体の効果音。画面の切り替わりと、部品の動き。"""
    out, at = [], 0.0
    for seg, length in zip(segments, seconds):
        scene = seg['meta'].get('scene')
        if scene:
            asking = bool(seg['meta'].get('duo_ask'))
            if asking and seg['meta']['panel']:
                out.append((at, 'transition', 'b', -10))
            out += [(round(at+when, 3), kind, variant, db) for when, kind, variant, db in cues(scene, asking) if when < length]
        at += length
    return out
