"""長編の札のうち、ピッチの図（lineup）と、3Dで描いた場面（film）。"""
from functools import lru_cache
import io
import json
import math
from pathlib import Path
import shutil
import subprocess

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIM = ROOT/'assets/sim'
# 左から右へ攻める。0〜1 の位置（奥が左サイド）。
SPOTS = {'GK': (.05, .5), '左SB': (.27, .10), '左CB': (.21, .36), '右CB': (.21, .64), '右SB': (.27, .87),
         '左ボランチ': (.45, .33), '右ボランチ': (.45, .67), '左': (.70, .11), 'トップ下': (.66, .5), '右': (.70, .87), 'FW': (.90, .5)}
FAR = 150          # 奥の辺を左右から縮める幅
KINDS = ('lineup', 'film')
ROLES = {'先発': (190, 255, 60), '途中出場': (70, 170, 255)}


def check(kind, rows):
    """台本の検査から呼ぶ。描く前に、足りない人・映像・見出しで止める。"""
    if kind == 'lineup' and (any(len(r) != 3 for r in rows) or sorted(r[0] for r in rows) != sorted(SPOTS)):
        raise ValueError('先発の図は、11の役割を1人ずつ')
    if kind == 'film':
        name, *marks = rows
        if len(name) != 2 or not (SIM/f'{name[0]}.mp4').exists() or any(len(r) != 2 or r[1] not in ROLES for r in marks):
            raise ValueError('3Dの場面は [映像名, 注記] と [見出し, 先発か途中出場]')
        if len(meta(name[0])['at']) != len(marks):
            raise ValueError('3Dの場面の数と見出しの数')


@lru_cache(maxsize=4)
def meta(name):
    """at＝場面ごとの秒、frames・fps＝長さ。映像と同じ名前の json。"""
    return json.loads((SIM/f'{name}.json').read_text(encoding='utf-8'))


@lru_cache(maxsize=2)
def _frames(name, size):
    """圧縮したまま1コマずつ持つ（長い映像でもメモリを使いすぎない）。"""
    raw = subprocess.run([shutil.which('ffmpeg') or 'ffmpeg', '-v', 'error', '-i', str(SIM/f'{name}.mp4'), '-vf', f'scale={size[0]}:{size[1]}:flags=lanczos',
                          '-f', 'image2pipe', '-c:v', 'mjpeg', '-q:v', '2', '-'], capture_output=True, check=True).stdout
    parts = [b'\xff\xd8\xff'+p for p in raw.split(b'\xff\xd8\xff')[1:]]
    if abs(len(parts)-meta(name)['frames']) > 1:
        raise ValueError(f'3Dの場面のコマ数 {len(parts)}')
    return parts


@lru_cache(maxsize=1)
def _mask(size):
    m = Image.new('L', size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0]-1, size[1]-1), 26, fill=255)
    return m


def shirt(d, x, y, colors, r=30):
    """無地の縦じまの服。紋章・番号・広告は入れない。"""
    body = [(x-r*.62, y-r), (x-r*.25, y-r), (x, y-r*.78), (x+r*.25, y-r), (x+r*.62, y-r), (x+r*1.2, y-r*.45), (x+r*.86, y-r*.02),
            (x+r*.62, y-r*.2), (x+r*.62, y+r), (x-r*.62, y+r), (x-r*.62, y-r*.2), (x-r*.86, y-r*.02), (x-r*1.2, y-r*.45)]
    d.polygon(body, fill=colors[0])
    for k in (-.42, .0, .42):
        d.rectangle((x+r*(k-.1), y-r*(.72 if k == 0 else .92), x+r*(k+.1), y+r-2), fill=colors[1])
    d.line(body+body[:1], fill=(8, 16, 44), width=3)


def lineup(st, v):
    """基本の先発。後ろから順に持ち場へ動き、最後に話題の場所へ輪が付く。"""
    from longform_v2_week import X0, X1, Y0, Y1, s2, heading, pill
    watch, tag = v.get('spot') or (None, None)
    top = Y0+110

    def spot(x, y):
        inset = FAR*(1-y**1.12)
        return X0+inset+x*(X1-X0-2*inset), top+14+y**1.12*(Y1-top-28)
    heading(st, v['title'])
    d = st.layer(0, 'fade', .3)
    for i in range(12):                      # 刈り跡
        d.polygon([spot(i/12, 0), spot((i+1)/12, 0), spot((i+1)/12, 1), spot(i/12, 1)], fill=(24, 104, 62, 205) if i % 2 else (30, 120, 70, 205))

    def path(*points):
        d.line([spot(*p) for p in points], fill=(255, 255, 255, 165), width=4, joint='curve')
    path((0, 0), (1, 0), (1, 1), (0, 1), (0, 0))
    path((.5, 0), (.5, 1))
    path(*[(.5+9.15/105*math.cos(a/30*math.pi), .5+9.15/68*math.sin(a/30*math.pi)) for a in range(61)])
    for side in (0, 1):
        for deep, half in ((16.5, 20.16), (5.5, 9.16)):
            x = abs(side-deep/105)
            path((side, .5-half/68), (x, .5-half/68), (x, .5+half/68), (side, .5+half/68))
    order = sorted(v['data'], key=lambda r: SPOTS[r[0]][0])

    def walk(d, u):
        for i, (role, name, detail) in enumerate(order):
            e = s2.ease_out(s2.clamp(u*2.1-i/len(order)*1.1))
            if e <= 0:
                continue
            x, y = spot(SPOTS[role][0]-.16*(1-e), SPOTS[role][1])
            on = role == watch
            d.ellipse((x-34, y+22, x+34, y+38), fill=(4, 24, 14, 120))
            shirt(d, x, y, ((232, 176, 28), (60, 52, 20)) if role == 'GK' else ((0, 87, 184), (245, 247, 250)))
            if e < .999:
                continue
            f, g = s2.jp(30, 'Black'), s2.jp(25, 'Bold')
            w = max(d.textlength(name, font=f), d.textlength(detail, font=g))+26
            d.rounded_rectangle((x-w/2, y+36, x+w/2, y+104), 10, fill=(8, 18, 48, 230), outline=s2.ACCENT if on else None, width=3)
            d.text((x, y+54), name, font=f, fill=s2.ACCENT if on else s2.WHITE, anchor='mm')
            d.text((x, y+86), detail, font=g, fill=(206, 216, 236), anchor='mm')
    st.live(.3, 2.6, walk)
    if watch:
        x, y = spot(*SPOTS[watch])

        def ring(d, u):
            r = 1+.5*(1-s2.ease_out(u))
            d.ellipse((x-52*r, y-38*r, x+52*r, y+34*r), outline=s2.ACCENT+(round(255*u),), width=4)
        st.live(3.2, .6, ring)
        pill(st.layer(3.5, 'fade', .3), x+66, y-4, tag, 28)


LAST_TAG = 2.6      # 最後の1点の札を出しておく秒


def film(st, v):
    """3Dの場面。見出しと数え札は、場面が進む時刻に合わせて替わる。"""
    from longform_v2_week import X0, X1, Y0, Y1, SOFT, s2, heading, text
    top = Y0+110
    size = X1-X0, Y1-top
    heading(st, v['title'])
    (name, note), *marks = v['data']
    info = meta(name)
    long = info['frames']/info['fps']

    def play(d, u):
        t, parts = u*long, _frames(name, size)
        with Image.open(io.BytesIO(parts[min(len(parts)-1, int(t*info['fps']+.001))])) as im:
            d._image.paste(im.convert('RGBA'), (X0, top), _mask(size))
        done = sum(at <= t for at in info['at'])
        if done and t < info['at'][-1]+LAST_TAG:          # 全部飛ばした後は、全体を見せるので札を外す
            label, kind = marks[done-1]
            d.rounded_rectangle((X0+22, top+20, X0+640, top+132), 18, fill=(8, 18, 48, 230))
            d.text((X0+46, top+78), str(done), font=s2.num(84), fill=s2.ACCENT, anchor='lm')
            x = X0+58+d.textlength('10', font=s2.num(84))
            text(d, (X0+58+d.textlength(str(done), font=s2.num(84)), top+92), '点目', 28, 70, SOFT)
            text(d, (x+76, top+58), label, 38, X0+622-x-76, s2.WHITE, 'Black')
            text(d, (x+76, top+102), kind, 28, 230, ROLES[kind])
        wide = min(580, d.textlength(note, font=s2.jp(27, 'Medium')))
        d.rounded_rectangle((X0+22, Y1-64, X0+58+wide, Y1-18), 12, fill=(8, 18, 48, 220))
        text(d, (X0+40, Y1-41), note, 27, 580, (222, 230, 244), 'Medium')
    st.live(.2, long, play)


DRAW = dict(lineup=lineup, film=film)
