"""横から撮った試合中継をぼかした地（12/22 本人「スローインとかの横から映してるところをぼやかして背景に」）。

実際の中継の映像・写真は使わない。観客席・広告の帯・芝・選手を自分で描いてぼかす。広告の帯に字や印は入れない。
選手の服は、その回に出るクラブの色。カメラがゆっくり横へ流れ、奥ほど遅く動く。文字が読めるように暗い紺を重ねる。
"""
from functools import lru_cache
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import numpy as np

NAVY = (8, 13, 32)
SPARE = 160                       # 横に流す分の余り（half の大きさ）


def mix(a, b, u):
    return tuple(round(x+(y-x)*u) for x, y in zip(a, b))


def _blur(im, r):
    """透明の縁が黒くならないように、色を前もって掛けてからぼかす。"""
    alpha = im.getchannel('A')
    rgb = Image.composite(im.convert('RGB'), Image.new('RGB', im.size), alpha).filter(ImageFilter.GaussianBlur(r))
    soft = alpha.filter(ImageFilter.GaussianBlur(r))
    a = np.asarray(soft, np.float32)[..., None]/255
    out = np.asarray(rgb, np.float32)/np.maximum(a, 1/255)
    im = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    im.putalpha(soft)
    return im


@lru_cache(maxsize=8)
def stands(w, h, one, two):
    """観客席。頭の粒の列と通路、屋根の下の照明。"""
    rng = np.random.default_rng(22)
    im = Image.new('RGB', (w, h), (14, 18, 34))
    d = ImageDraw.Draw(im)
    coats = [(34, 40, 60), (54, 58, 76), (88, 92, 108), (150, 152, 160), (22, 26, 44), one, one, mix(one, (255, 255, 255), .25), two]
    y, step = h*.24, 6.5
    while y < h:
        light = .45+.55*(y/h)
        x = -rng.integers(0, 6)
        while x < w:
            aisle = abs((x-y*.35) % 190-95) > 88
            if not aisle and rng.random() < .93:
                coat = mix((10, 13, 26), coats[rng.integers(len(coats))], light)
                skin = mix((10, 13, 26), [(226, 184, 152), (196, 150, 118), (120, 84, 64)][rng.integers(3)], light)
                d.ellipse((x-step*.5, y+step*.35, x+step*.75, y+step*1.8), fill=coat)
                d.ellipse((x-step*.2, y-step*.35, x+step*.45, y+step*.4), fill=skin)
            x += step*(1.05+rng.random()*.25)
        y += step*1.15
        step *= 1.022
    im = im.filter(ImageFilter.GaussianBlur(3.4)).convert('RGBA')
    glow = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    for i in range(9):                                       # 屋根の照明の玉ぼけ
        x, y, r = 30+i*w/8.4+rng.integers(-14, 14), h*(.10+.05*rng.random()), 13+rng.integers(0, 9)
        g.ellipse((x-r, y-r, x+r, y+r), fill=(232, 240, 255, 120), outline=(255, 255, 255, 170), width=2)
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(14)))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(1.6)))
    return im.convert('RGB')


@lru_cache(maxsize=8)
def boards(w, h, one, two):
    """広告の帯。字は入れず、光る色の面だけ。"""
    im = Image.new('RGB', (w, h), (18, 24, 44))
    d = ImageDraw.Draw(im)
    tones = [one, (232, 238, 248), (24, 60, 150), two, (210, 250, 60), (18, 26, 52)]
    x, i = 0, 0
    while x < w:
        wide = (120, 86, 150, 104)[i % 4]
        d.rectangle((x, 0, x+wide-3, h), fill=tones[i % len(tones)])
        d.rounded_rectangle((x+wide*.2, h*.34, x+wide*.78, h*.66), 5, fill=mix(tones[i % len(tones)], (255, 255, 255) if sum(tones[i % len(tones)]) < 420 else (30, 40, 70), .75))
        x += wide
        i += 1
    return im.filter(ImageFilter.GaussianBlur(3.6))


@lru_cache(maxsize=4)
def grass(w, h):
    """芝とタッチライン。望遠なので刈り目は横に寝て見える。"""
    im = Image.new('RGB', (w, h), (40, 104, 50))
    d = ImageDraw.Draw(im)
    for i, (top, end) in enumerate(((0, .16), (.16, .42), (.42, .78), (.78, 1))):
        d.rectangle((0, h*top, w, h*end), fill=(40, 104, 50) if i % 2 else (54, 128, 60))
    d.polygon([(0, h*.50), (w, h*.46), (w, h*.495), (0, h*.54)], fill=(236, 244, 236))
    noise = np.random.default_rng(5).normal(0, 9, (h, w, 1))
    im = Image.fromarray(np.clip(np.asarray(im, np.float32)+noise, 0, 255).astype(np.uint8))
    shade = Image.linear_gradient('L').resize((w, h)).point(lambda p: 255-round(p*.5))
    im = ImageChops.multiply(im, Image.merge('RGB', (shade,)*3))
    return im.filter(ImageFilter.GaussianBlur(5))


def _limb(d, points, wide, color):
    d.line(points, fill=color, width=round(wide), joint='curve')
    for x, y in points:
        d.ellipse((x-wide/2, y-wide/2, x+wide/2, y+wide/2), fill=color)


@lru_cache(maxsize=48)
def player(kind, h, shirt, shorts, blur, seed=0):
    """選手1人。kind は throw（両手で頭の上に球）・run・stand。"""
    scale = 4
    s = h*scale/200
    im = Image.new('RGBA', (round(170*s), round(270*s)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    skin = [(224, 178, 146), (150, 104, 78), (236, 196, 164)][seed % 3]
    hair = [(30, 24, 24), (20, 18, 20), (96, 68, 44)][seed % 3]
    dark = mix(shirt, (0, 0, 0), .28)

    def p(x, y):
        return (85+x)*s, (62+y)*s
    legs = dict(throw=(((-8, 104), (-26, 142), (-52, 178)), ((8, 104), (22, 144), (20, 192))),
                run=(((-7, 104), (-32, 132), (-62, 128)), ((8, 104), (34, 134), (30, 180))),
                stand=(((-9, 104), (-13, 146), (-15, 192)), ((9, 104), (13, 146), (17, 192))))[kind]
    arms = dict(throw=(((-17, 42), (-14, 4), (-30, -28)), ((17, 42), (24, 4), (-2, -34))),
                run=(((-18, 42), (-38, 66), (-18, 88)), ((18, 42), (40, 62), (52, 36))),
                stand=(((-19, 42), (-30, 74), (-27, 104)), ((19, 42), (31, 72), (24, 98))))[kind]
    for hip, knee, foot in legs:
        _limb(d, [p(*hip), p(*knee)], 17*s, skin)
        _limb(d, [p(*knee), p(*foot)], 13*s, shirt)                        # 靴下
        fx, fy = p(*foot)
        d.ellipse((fx-12*s, fy-4*s, fx+13*s, fy+9*s), fill=(240, 240, 240))
    _limb(d, [p(-9, 100), p(-14, 122)], 24*s, shorts)
    _limb(d, [p(9, 100), p(14, 122)], 24*s, shorts)
    d.rounded_rectangle((*p(-22, 34), *p(22, 106)), 12*s, fill=shirt)
    d.rounded_rectangle((*p(8, 38), *p(22, 104)), 8*s, fill=dark)
    d.rectangle((*p(-7, 20), *p(7, 38)), fill=skin)
    for shoulder, elbow, hand in arms:
        _limb(d, [p(*elbow), p(*hand)], 10*s, skin)
        _limb(d, [p(*shoulder), p(*[a+(b-a)*.7 for a, b in zip(shoulder, elbow)])], 16*s, shirt)
    d.ellipse((*p(-14, -10), *p(14, 25)), fill=skin)
    d.pieslice((*p(-16, -14), *p(16, 24)), 180, 365, fill=hair)
    if kind == 'throw':
        d.ellipse((*p(-36, -62), *p(-2, -28)), fill=(246, 248, 250))
        d.ellipse((*p(-25, -50), *p(-14, -39)), fill=(60, 66, 84))
    # 照明は上から：肩と頭を明るく、脚へ向けて暗く。左の縁に光を足す。
    im = im.resize((im.width//scale, im.height//scale), Image.LANCZOS)
    alpha = np.asarray(im.getchannel('A'), np.float32)/255
    rgb = np.asarray(im.convert('RGB'), np.float32)
    down = np.linspace(1.22, .62, im.height, dtype=np.float32)[:, None, None]
    edge = np.clip(alpha-np.roll(alpha, max(2, round(h*.022)), 1), 0, 1)[..., None]
    rgb = np.clip(rgb*down+edge*120, 0, 255).astype(np.uint8)
    lit = Image.fromarray(rgb)
    lit.putalpha(im.getchannel('A'))
    im = lit
    pad = Image.new('RGBA', (im.width+round(blur*6), im.height+round(blur*6)), (0, 0, 0, 0))
    pad.paste(im, (round(blur*3), round(blur*3)))
    return _blur(pad, blur)


@lru_cache(maxsize=4)
def _shade(w, h):
    """文字の後ろを暗く。下の人物の後ろは少し明るく残す。"""
    keys = ((0, .72), (.10, .66), (.34, .58), (.52, .56), (.62, .46), (.80, .40), (1, .74))
    y = np.linspace(0, 1, h, dtype=np.float32)
    v = np.interp(y, *zip(*keys))[:, None]
    x = np.abs(np.linspace(-1, 1, w, dtype=np.float32))[None]
    return Image.fromarray(np.clip((v+.12*x**2)*255, 0, 255).astype(np.uint8))


@lru_cache(maxsize=4)
def _shadow(w, h):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((w*.15, h*.3, w*.85, h*.7), fill=(4, 18, 10, 190))
    return im.filter(ImageFilter.GaussianBlur(h*.12))


def plate(clock, one, two, size=(1080, 1920)):
    """1コマ。半分の大きさで重ねてから拡大する。one が主役のクラブの色、two が相手。"""
    W, H = size
    w, h = W//2, H//2
    pan = math.sin(clock*math.tau/34-math.pi/2)              # -1〜1 をゆっくり往復
    im = Image.new('RGB', (w, h), NAVY)
    edge, band = round(h*.50), 66                            # 観客席・広告・芝の境
    im.paste(stands(w+SPARE, edge, one, two), (round(-SPARE/2-pan*20), 0))
    im.paste(boards(w+SPARE*2, band, one, two), (round(-SPARE-pan*30), edge))
    im.paste(grass(w+SPARE, h-edge-band), (round(-SPARE/2-pan*34), edge+band))
    light = sum(one) > 560
    shorts = mix(one, (20, 24, 40), .8) if light else mix(one, (255, 255, 255), .82)
    away = two if two != one else (236, 240, 246)
    other = mix(away, (16, 22, 44), .7)

    def put(kind, x, foot, tall, shirt, pants, blur, slide, seed, sway=0):
        art = player(kind, tall, shirt, pants, blur, seed)
        left = round(x*w-art.width/2-pan*slide)
        under = _shadow(round(tall*.8), round(tall*.16))
        im.paste(under, (round(left+art.width/2-under.width/2), round(foot*h-under.height*.5)), under)
        im.paste(art, (left, round(foot*h-tall*1.29-blur*3+sway)), art)
    put('stand', .10, .70, 250, away, other, 8, 40, 0)
    put('run', .93, .715, 262, one, shorts, 8, 42, 2)
    put('throw', .52, .765, 330, one, shorts, 6.5, 48, 1, math.sin(clock*math.tau/9)*4)     # 主役：タッチラインの外から投げる
    put('stand', .97, 1.02, 520, away, other, 17, 84, 1)                                      # 手前の選手は大きくぼける
    im = Image.composite(Image.new('RGB', (w, h), NAVY), im, _shade(w, h))
    return im.resize((W, H), Image.BICUBIC)
