"""架空の試合の映像をぼかした地。服の色だけを、その回に出るクラブのユニフォームに塗り替える（12/22 本人）。

映像は自作の注文文から動画モデル（Google Flow の Veo 3.1 Lite、12/22）で作った物で、実際の中継・選手・クラブの映像は使わない。
素材は assets/match_ground/*.mp4。1コマに［服を抜いた景色｜主役の服の明るさ｜相手の服の明るさ］が横に並んでいて、
「景色 ＋ 主役の色×明るさ ＋ 相手の色×明るさ」で色が付く。ぼかした後でも足し算なので、縁に元の色が残らない。
素材の作り方は scripts/build_match_ground.py。野球の映像（12/23）は mlb/ の下に同じ形で置く。
"""
from functools import lru_cache
from pathlib import Path
import math
import os
import re
import shutil
import subprocess

from PIL import Image

import numpy as np

HOME = Path(__file__).resolve().parent.parent/'assets/match_ground'
SIZES = dict(tall=(360, 640), wide=(640, 360))
FPS = 24
SPEED = .55                          # 中継の再生のようにゆっくり
JOIN = 1.4                           # 終わりと頭を重ねてつなぐ長さ（画面の秒）
SHORTS = ('soccer_preview_story', 'soccer_shots_story', 'soccer_results_story', 'soccer_race_story')      # この地を使うショートの台本
NOTE = '背景の試合の映像はAIで作った架空のものです。'
NAVY = dict(tall=np.array((8, 13, 32), np.float32), wide=np.array((12, 22, 62), np.float32))      # 横は今までの長編の青みを残す


def shots(shape, sport='soccer'):
    """その向きの素材の名前。無ければ空（呼ぶ側は描いた地に戻す）。野球は 'mlb/tall_…' の名前で返す。"""
    folder = 'mlb/' if sport == 'mlb' else ''
    return sorted(folder+p.stem for p in (HOME/folder).glob(f'{shape}_*.mp4'))


def shape_of(name):
    return name.split('/')[-1].split('_')[0]


def sink_source(im):
    """ショートの二人の間の、出典の字の後ろを柔らかく沈める（白い服が重なると読めないため）。"""
    from PIL import ImageDraw, ImageFilter
    import short_cast
    box = (short_cast.SOURCE_X-26, short_cast.SOURCE_TOP-36, short_cast.SOURCE_RIGHT+26, short_cast.SOURCE_TOP+136)
    back = Image.new('L', (box[2]-box[0], box[3]-box[1]))
    ImageDraw.Draw(back).rounded_rectangle((22, 26, back.width-22, back.height-26), 30, fill=135)
    im.paste((8, 13, 32), box[:2], back.filter(ImageFilter.GaussianBlur(14)))


DESK = 1475          # 二人の胸上の下端（characters.desk_busts と同じ）


def desk(im, tone):
    """ショートの二人の手前の実況席。胸上の絵が芝の上に浮いて見えないように下端を受ける。"""
    from PIL import ImageDraw
    w, h = im.size
    shade = Image.new('RGBA', (w, h-DESK), (8, 13, 32, 135))
    im.paste(shade, (0, DESK), shade)
    ImageDraw.Draw(im).rectangle((0, DESK, w, DESK+7), fill=tone)


STORY = {}          # 画面にクラブの札を出さない回（得点王・野球の話題）の、服の色に使うクラブ
LAST = {}           # いまの動画の本編で最後に敷いた縦の地。締めの画面が同じ試合を続けて流す
MLB_SHORTS = ('mlb_market_topic', 'mlb_season_insight')      # サッカーと同じ画面の部品で描く、野球の話題のショート
# 日本の球団のユニフォームで目に付く色（主・副）。移籍の回の服の色にだけ使う。
NPB = {'阪神': ('#ffe100', '#1a1a1a'), '巨人': ('#f97709', '#1a1a1a'), '中日': ('#003595', '#ffffff'), 'DeNA': ('#0055a5', '#ffffff'),
       '広島': ('#e50012', '#ffffff'), 'ヤクルト': ('#0a2c5c', '#98c145'), 'ソフトバンク': ('#f9ca00', '#1a1a1a'),
       '日本ハム': ('#01609a', '#ffffff'), '楽天': ('#870010', '#ffffff'), '西武': ('#1f366a', '#ffffff'),
       'ロッテ': ('#ffffff', '#221815'), 'オリックス': ('#0a1c40', '#b08f32')}


def closing(clock):
    """締めの画面の地。本編の試合をそのまま続け、題字と登録の札が読めるよう暗くする。本編で敷いていなければ None。"""
    if not LAST:
        return None
    im = plate(clock, LAST['one'], LAST['two'], (1080, 1920), LAST['shot'], .22, LAST['sport'])
    if im is not None:
        sink_source(im)
        desk(im, LAST['tone'])
    return im


def short_on(sport='soccer'):
    return os.environ.get('COLLESPO_SHORT_GROUND', 'broadcast') == 'broadcast' and bool(shots('tall', sport))


def _words(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _words(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _words(v)
    elif isinstance(value, str) and not value.startswith('http'):
        yield value


def mlb_story(doc):
    """野球の話題の回の、主役と相手の球団。記録の球団 → 題 → 材料に出てくる順。球団が出ない回は白と紺になる。"""
    import notability_engine as ne
    from ps_brand_components import TEAM_SECONDARY_COLORS
    known = {name: (ne.MLB_TEAM_COLOR[i], TEAM_SECONDARY_COLORS.get(i)) for i, name in ne.MLB_TEAM_NAME_JP.items() if i in ne.MLB_TEAM_COLOR}
    known.update(NPB)
    material = doc.get('followup_material') or {}
    text = '\n'.join(_words([doc.get('title') or '', material.get('hook') or {}, material.get('items') or [],
                             [[s.get('text'), (s.get('meta') or {}).get('rows')] for s in doc.get('segments') or []]]))
    names = [ne.MLB_TEAM_NAME_JP[str(doc['team_id'])]] if str(doc.get('team_id')) in ne.MLB_TEAM_NAME_JP else []
    names += re.findall('|'.join(map(re.escape, sorted(known, key=len, reverse=True))), text)
    found = {n: dict(team_en=n, primary=known[n][0], secondary=known[n][1], sport='mlb') for n in dict.fromkeys(names) if n in known}
    return found or {'MLB': dict(team_en='MLB', primary=None, secondary=None, sport='mlb')}


NATIONAL = {'日本': (0, 46, 122)}


def lead(clubs, *names):
    """この回の主役と相手を表の先頭に置く。服の色は先頭の2クラブから決まる（全クラブの表をそのまま渡すと無関係な服になる）。"""
    first = {n: clubs[n] for n in names if n in clubs}
    return {**first, **{n: c for n, c in clubs.items() if n not in first}}


def fixture(clubs):
    """表の頭の、別々の2クラブ。和名と英語名の両方で入っているので、同じクラブは1つに数える。"""
    found = {}
    for name, club in clubs.items():
        found.setdefault(club.get('team_en') or name, (name, club))
        if len(found) == 2:
            break
    return found


def kits_of(clubs):
    """主役と相手の服の色。主役の色が分からない時は白、相手と見分けにくい時は相手の2色目。"""
    from PIL import ImageColor
    found = [[NATIONAL[name]] if name in NATIONAL else
             [ImageColor.getrgb(club[k]) for k in ('primary', 'secondary') if club.get(k)]
             for name, club in fixture(clubs).values()]
    hero = found[0][0] if found and found[0] else (240, 242, 246)
    others = [c for pair in found[1:] for c in pair]+[(240, 242, 246), (28, 38, 78)]
    return hero, next(c for c in others if sum(abs(a-b) for a, b in zip(hero, c)) >= 150)


OTHER_LOOK = ('long_highlight',)     # サッカーの置き場から出すが、下地の違う回


def soccer_short(kind, sport):
    """投稿の種類が、サッカーの共通の下地（soccer_v5_cards.canvas）で描くショートか。"""
    return kind == 'daily' and sport == 'soccer' or kind in (
        'soccer_race', 'soccer_leaders', 'soccer_week', 'soccer_results', 'soccer_voices', 'soccer_national',
        'soccer_national_topic', 'soccer_analysis_topic', 'soccer_club_topic', 'soccer_stake')


def used(doc, soccer_short=False):
    """この台本の動画にこの地が映るか。映る回は YouTube の「AIの使用」を申告し、説明欄に NOTE を足す。"""
    if doc.get('program') in MLB_SHORTS:
        return short_on('mlb')
    if doc.get('program') in SHORTS or (soccer_short and doc.get('program') not in OTHER_LOOK):
        return short_on()
    panels = doc.get('panels')
    grounds = isinstance(panels, dict) and any(p.get('ground') for p in panels.values() if isinstance(p, dict))
    return bool(grounds and os.environ.get('COLLESPO_LONG_GROUND', 'match') == 'match' and shots('wide'))


def _ffmpeg():
    found = shutil.which('ffmpeg')
    if found:
        return found
    # 投稿だけの作業場所には無い。映像を読む時だけ要る。
    return __import__('imageio_ffmpeg').get_ffmpeg_exe()


@lru_cache(maxsize=3)
def _load(name):
    w, h = SIZES[shape_of(name)]
    raw = subprocess.run([_ffmpeg(), '-v', 'error', '-i', str(HOME/f'{name}.mp4'), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w*3, 3)
    if len(frames) < 24:
        raise ValueError(f'試合の地の素材が短すぎます: {name}')
    return frames[:, :, :w].copy(), frames[:, :, w:2*w, 1].copy(), frames[:, :, 2*w:, 1].copy()


def _at(part, place):
    i = int(place)
    u = place-i
    a = part[min(i, len(part)-1)].astype(np.float32)
    return a if u < .02 else a+(part[min(i+1, len(part)-1)].astype(np.float32)-a)*u


def _mix(name, seconds):
    """seconds の時点の3枚。終わりの JOIN 秒は頭と重ねて、切れ目なく回す。"""
    parts = _load(name)
    span = (len(parts[0])-1)/FPS/SPEED
    turn = span-JOIN
    t = seconds % turn
    now = [_at(p, (t+JOIN)*FPS*SPEED) for p in parts]
    if t > turn-JOIN:
        u = (t-turn+JOIN)/JOIN
        u = u*u*(3-2*u)
        head = [_at(p, (t-turn+JOIN)*FPS*SPEED) for p in parts]
        now = [a+(b-a)*u for a, b in zip(now, head)]
    return now


def kit(color):
    """真っ黒・真っ白の服は、照明の下の布らしく少しだけ寄せる。"""
    c = np.array(color, np.float32)
    return np.clip(c*.92+14, 0, 244)


def frame(name, seconds, one, two):
    """色を付けた1コマ（素材の大きさ、0〜255 の実数）。"""
    scene, a, b = _mix(name, seconds)
    return np.clip(scene+(a[..., None]*kit(one)+b[..., None]*kit(two))/160, 0, 255)


@lru_cache(maxsize=8)
def _veil(shape, w, h):
    """文字の後ろを濃紺で沈める割合。人物の後ろは少し明るく残す。"""
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None]
    if shape == 'tall':
        keys = ((0, .70), (.10, .62), (.34, .52), (.52, .50), (.62, .40), (.80, .34), (1, .70))
        v = np.interp(y[:, 0], *zip(*keys))[:, None]+.10*(2*x-1)**2
    else:
        keys = ((0, .74), (.18, .70), (.40, .62), (.80, .64), (1, .74))
        v = np.interp(y[:, 0], *zip(*keys))[:, None]+.08*(2*x-1)**2
    return np.clip(v, 0, .94).astype(np.float32)[..., None]


def plate(clock, one, two, size, shot=0, veil=0.0, sport='soccer'):
    """画面の大きさの1コマ。one が主役、two が相手の服の色。shot で場面を替える。素材が無ければ None。"""
    shape = 'tall' if size[1] > size[0] else 'wide'
    names = shots(shape, sport)
    if not names:
        return None
    im = frame(names[shot % len(names)], clock, one, two)
    dark = np.clip(_veil(shape, im.shape[1], im.shape[0])+veil, 0, .96)
    im = Image.fromarray((im*(1-dark)+NAVY[shape]*dark).astype(np.uint8))
    # 一辺の余りを切ってから拡大する（素材と画面の縦横比はほぼ同じ）。
    w, h = im.size
    want = min(w, round(h*size[0]/size[1]))
    tall = min(h, math.ceil(want*size[1]/size[0]))
    left, top = (w-want)//2, (h-tall)//2
    return im.crop((left, top, left+want, top+tall)).resize(size, Image.BICUBIC)
