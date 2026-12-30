"""架空の試合の映像をぼかした地。服の色だけを、その回に出るクラブのユニフォームに塗り替える（12/22 本人）。

映像は自作の注文文から動画モデル（Google Flow の Veo 3.1 Lite、12/22。back/ の walk 以外と bench・crowd・huddle・keeper・lineup・stadium、mlb/ の bullpen・dugout・onway は Muse、12/24。club/ も Muse、12/29）で作った物で、実際の中継・選手・クラブの映像は使わない。
素材は assets/match_ground/*.mp4。1コマに［服を抜いた景色｜主役の服の明るさ｜相手の服の明るさ］が横に並んでいて、
「景色 ＋ 主役の色×明るさ ＋ 相手の色×明るさ」で色が付く。ぼかした後でも足し算なので、縁に元の色が残らない。
素材の作り方は scripts/build_match_ground.py。back/ は無地の背中の後ろ姿で、主役の背番号を重ねる（顔は映さない）。野球の映像（12/23）は mlb/ の下に同じ形で置く。
"""
from functools import lru_cache
import json
from pathlib import Path
import math
import os
import random
import re
import shutil
import subprocess

from PIL import Image, ImageFilter

import numpy as np

HOME = Path(__file__).resolve().parent.parent/'assets/match_ground'
SIZES = dict(tall=(360, 640), wide=(640, 360))
FPS = 24
SPEED = .55                          # 中継の再生のようにゆっくり
JOIN = 1.4                           # 前の場面の終わりと次の場面の頭を重ねる長さ（画面の秒）
TURN = 13.0                          # 1つの場面を見せる長さ（画面の秒）。素材は8秒なので SPEED で14.5秒ぶんある
SHORTS = ('soccer_preview_story', 'soccer_shots_story', 'soccer_results_story', 'soccer_race_story')      # この地を使うショートの台本
NOTE = '背景の試合の映像はAIで作った架空のものです。'
NAVY = dict(tall=np.array((8, 13, 32), np.float32), wide=np.array((12, 22, 62), np.float32))      # 横は今までの長編の青みを残す


def shots(shape, sport='soccer'):
    """その向きの素材の名前。無ければ空（呼ぶ側は描いた地に戻す）。野球は 'mlb/tall_…' の名前で返す。"""
    folder = 'mlb/' if sport == 'mlb' else ''
    return sorted(folder+p.stem for p in (HOME/folder).glob(f'{shape}_*.mp4'))


def shape_of(name):
    return name.split('/')[-1].split('_')[0]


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
    im = plate(clock, LAST['one'], LAST['two'], (1080, 1920), LAST['shot'], .22, LAST['sport'], LAST.get('seed', 0))
    if im is not None:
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


@lru_cache(maxsize=1)
def _teams_of_players():
    """日本人選手の名前 → いまの球団名。毎日更新される名簿（data/roster_snapshot.json）から引く。"""
    import notability_engine as ne
    path = Path(__file__).resolve().parent.parent/'data/roster_snapshot.json'
    if not path.exists():
        return {}
    team = {row['name']: ne.MLB_TEAM_NAME_JP.get(str(row.get('team_id'))) for row in json.loads(path.read_text(encoding='utf-8'))['players'].values()}
    return {p['name_jp']: team[p['name_en']] for p in ne.JP_PLAYERS_MLB if team.get(p['name_en'])}


def mlb_story(doc):
    """野球の話題の回の、主役と相手の球団。記録の球団 → 題の球団 → 題の選手の球団 → 材料に出てくる順。どれも無い回は白と紺になる。"""
    import notability_engine as ne
    from ps_brand_components import TEAM_SECONDARY_COLORS
    known = {name: (ne.MLB_TEAM_COLOR[i], TEAM_SECONDARY_COLORS.get(i)) for i, name in ne.MLB_TEAM_NAME_JP.items() if i in ne.MLB_TEAM_COLOR}
    known.update(NPB)
    material = doc.get('followup_material') or {}
    text = '\n'.join(_words([doc.get('title') or '', material.get('hook') or {}, material.get('items') or [],
                             [[s.get('text'), (s.get('meta') or {}).get('rows')] for s in doc.get('segments') or []]]))
    names = [ne.MLB_TEAM_NAME_JP[str(doc['team_id'])]] if str(doc.get('team_id')) in ne.MLB_TEAM_NAME_JP else []
    pattern, title = '|'.join(map(re.escape, sorted(known, key=len, reverse=True))), doc.get('title') or ''
    names += re.findall(pattern, title)
    if not names:
        # 移籍の回は題に新しい球団が出るので、題に球団が無い時だけ選手の所属を使う。
        of = _teams_of_players()
        names += [of[n] for n in sorted((n for n in of if n in title), key=title.index)]
    names += re.findall(pattern, text)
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


class Kit(tuple):
    """シャツの色（r, g, b）に、短パン・靴下・縞を添えた物。色だけを使う所ではふつうの組として働く。"""
    shorts = socks = other = None
    bands = ()

    def _all(self):
        return tuple(self), self.shorts, self.socks, self.other, self.bands

    def __eq__(self, new):
        return self._all() == new._all() if isinstance(new, Kit) else tuple(self) == new

    def __ne__(self, new):
        return not self == new

    __hash__ = tuple.__hash__


@lru_cache(maxsize=1)
def _dresses():
    return json.loads((Path(__file__).resolve().parent.parent/'data/soccer_kits.json').read_text(encoding='utf-8'))['clubs']


def dress(name, primary=None):
    """クラブのホームの服（data/soccer_kits.json）。表に無い時は primary の1色、それも無ければ None。"""
    from PIL import ImageColor
    import club_display_names as names
    found = _dresses().get((names.lookup(name) or {}).get('id')) or _dresses().get(name) or {}
    shirt = found.get('shirt') or primary
    if not shirt:
        return None
    one = Kit(ImageColor.getrgb(shirt))
    for part in ('shorts', 'socks', 'other'):
        if found.get(part):
            setattr(one, part, ImageColor.getrgb(found[part]))
    one.bands = tuple(map(tuple, found.get('bands') or ()))
    return one


def kits_of(clubs):
    """主役と相手の服の色。主役の色が分からない時は白、相手と見分けにくい時は相手の2色目。"""
    from PIL import ImageColor

    def colors(name, club):
        if name in NATIONAL:
            return [NATIONAL[name]]
        rows = [ImageColor.getrgb(club[k]) for k in ('primary', 'secondary') if club.get(k)]
        if club.get('sport') == 'mlb' or not rows:
            return rows
        return [dress(club.get('team_en') or name, club.get('primary')), *rows]
    found = [colors(name, club) for name, club in fixture(clubs).values()]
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
    """この台本の動画か表紙にこの地が映るか。映る回は YouTube の「AIの使用」を申告し、説明欄に NOTE を足す。"""
    if doc.get('program') in MLB_SHORTS:
        return short_on('mlb')
    if (doc.get('long_material') or {}).get('player') or doc.get('program') in SHORTS or (soccer_short and doc.get('program') not in OTHER_LOOK):
        return short_on()
    if isinstance(doc.get('cover'), dict) and doc['cover'].get('head'):
        return True      # 長編の表紙の背景にも、この試合の1コマを敷く（longform_cover）
    panels = doc.get('panels')
    grounds = isinstance(panels, dict) and any(p.get('ground') for p in panels.values() if isinstance(p, dict))
    return bool(grounds and os.environ.get('COLLESPO_LONG_GROUND', 'match') == 'match' and shots('wide', (doc.get('story_material') or {}).get('sport', 'soccer')))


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
    if len(frames)/FPS/SPEED < TURN+JOIN-.1:
        raise ValueError(f'試合の地の素材が短すぎます: {name}')
    return frames[:, :, :w].copy(), frames[:, :, w:2*w, 1].copy(), frames[:, :, 2*w:, 1].copy()


def _at(part, place):
    i = int(place)
    u = place-i
    a = part[min(i, len(part)-1)].astype(np.float32)
    return a if u < .02 else a+(part[min(i+1, len(part)-1)].astype(np.float32)-a)*u


NUMBER_BLUR = 1.3                    # 背番号のぼかし（素材の画素）。景色より少し弱くして、うっすら読めるようにする
EPISODE = dict(seed='', text='', number='')     # いまの動画。場面の並びと、最初に出す場面を決める
# 話の中身に合う場面を最初に出す（12/23 本人「直近の名シーンがうっすら分かると面白い」）。上から順に探す。
# 「|」でつないだ場面は、その中から動画ごとに替える。
PLAYS = dict(soccer=(('save|keeper', 'セーブ|無失点|クリーンシート|キーパー'), ('header', 'ヘディング|ヘッド'), ('freekick', 'フリーキック|直接FK'),
                     ('dribble', 'ドリブル'), ('tackle', 'タックル|ファウル|守備'), ('shoot', 'シュート|決定率|枠内'), ('joy|crowd', 'ゴール|得点|決勝点'),
                     ('bench', 'ベンチ|控え|出場機会'), ('lineup|stadium', '先発|スタメン|開幕|次の試合|順位')),
             mlb=(('homer', '本塁打|ホームラン'), ('pitch|bullpen', '投手|先発|抑え|セーブ|奪三振|防御率|登板'), ('slide', '盗塁'), ('wall', '外野手|守備'),
                  ('bat|onway', '安打|打率|打者|打席'), ('dugout', '移籍|契約|残留|ベンチ')))
BACK_PLAYS = (('spot', 'PK|ペナルティキック'), ('sub', '途中出場|交代|ベンチ'), ('dribble', 'ドリブル'), ('cheer', 'ゴール|得点|決勝点'))     # 番号つきの後ろ姿
HAPPY = ('joy', 'crowd', 'cheer')
GLOOM = re.compile('敗れ|敗戦|黒星|連敗|負け(?!な)|(?<!だ)けが|負傷|離脱|手術|退場|降格|解雇|戦力外')      # 喜ぶ場面を出さない回


def episode(doc):
    """動画を描き始める前に1回呼ぶ。同じ動画の中では並びが変わらず、別の動画では変わる。"""
    first = ' '.join(str(s.get('text') or '') for s in (doc.get('segments') or [])[:2])
    text = f"{doc.get('title') or doc.get('headline') or ''} {first}"
    EPISODE.update(seed=text+str(doc.get('date') or ''), text=text, number=str((doc.get('topic_summary') or {}).get('number') or ''))


# 本物の服を着た架空の選手の映像（Muse、12/29）。服は塗り替えず、その球団が主役の回だけに出す。
CLUB = {'ドジャース': ('club/tall_lad_trot',), 'ホワイトソックス': ('club/tall_cws_bat', 'club/tall_cws_trot')}


def club_shots(shape, sport):
    """この回の主役の球団だけの映像。無い球団・横の画面・サッカーでは空。"""
    hero = next(iter(STORY), '') if sport == 'mlb' and shape == 'tall' else ''
    return [n for n in CLUB.get(hero, ()) if (HOME/f'{n}.mp4').exists()]


def order(shape, sport='soccer', seed=0):
    """この動画で見せる場面の並び。話に合う場面が先頭、残りは動画ごとに混ぜる。"""
    names, club = _all_order(shape, sport, seed), club_shots(shape, sport)
    # 表紙は動画の頭（1.6秒）から切り出す。球団の印が表紙に出ないよう、2番目と4番目の場面に入れる。
    random.Random(f"{EPISODE['seed']}|club").shuffle(club)
    for i, name in enumerate(club):
        names.insert(1+2*i, name)
    return names


def _all_order(shape, sport, seed):
    if EPISODE['number'] and sport == 'soccer':
        # 主役の選手の背番号が分かる回は、番号つきの後ろ姿から始める（12/23 本人「〜〜選手だながうっすら分かると面白い」）。
        backs = [f'back/{p.stem}' for p in sorted((HOME/'back').glob(f'{shape}_*.mp4'))]
        if GLOOM.search(EPISODE['text']):
            backs = [n for n in backs if n.split('_', 1)[1] not in HAPPY]
        fit = [n for play, words in BACK_PLAYS for n in backs if n.endswith('_'+play) and re.search(words, EPISODE['text'])]
        # 話に合う後ろ姿があっても、同じ選手の回が続くと同じ絵になるので、半分はほかから選ぶ。
        pick = random.Random(f"{EPISODE['seed']}|back")
        backs = fit if fit and pick.random() < .5 else backs
        return backs and [pick.choice(backs)]+_order(shape, sport, seed) or _order(shape, sport, seed)
    return _order(shape, sport, seed)


def _order(shape, sport, seed):
    names = shots(shape, sport)
    kind = {n: n.split('_', 1)[1] for n in names}
    if GLOOM.search(EPISODE['text']):
        names = [n for n in names if kind[n] not in HAPPY] or names
    random.Random(f"{EPISODE['seed']}|{seed}").shuffle(names)
    for play, words in PLAYS.get(sport, ()):
        lead_ = next((n for n in names if kind[n] in play.split('|')), None)
        if lead_ and re.search(words, EPISODE['text']):
            names.remove(lead_)
            return [lead_, *names]
    return names


def scene_at(seconds, shot, count):
    """いま何番目の場面か・その場面の何秒目か・左右を返すか。shot（画面の切り替え）と時間のどちらが進んでも次の場面へ移る。

    並びを一巡したら左右を返すので、同じ絵が戻るまでは count×2 場面かかる。"""
    step = int(seconds//TURN)
    at = shot+step
    return at % count, seconds-step*TURN, bool(at//count % 2)


@lru_cache(maxsize=4)
def _track(name):
    """無地の背中が映る素材だけにある、コマごとの番号の置き場所（中心の横・縦、字の高さ。画面に対する割合）。"""
    path = HOME/f'{name}.json'
    return np.array(json.loads(path.read_text(encoding='utf-8')), np.float32) if path.exists() else None


@lru_cache(maxsize=4)
def _digits(number):
    from PIL import ImageDraw, ImageFont
    font = ImageFont.truetype(str(HOME.parent/'fonts/Oswald[wght].ttf'), 400)
    font.set_variation_by_axes([600])
    x0, y0, x1, y1 = font.getbbox(number)
    im = Image.new('L', (x1-x0, y1-y0))
    ImageDraw.Draw(im).text((-x0, -y0), number, font=font, fill=255)
    return im


def _number(name, place, shape, number, flip):
    """背中の番号の濃さ（0〜1）。その素材に背中の場所が無ければ None。"""
    track = _track(name) if number else None
    if track is None:
        return None
    h, w = shape
    i = min(int(place), len(track)-1)
    cx, cy, tall = track[i]+(track[min(i+1, len(track)-1)]-track[i])*(place-int(place))
    im = _digits(str(number))
    k = tall*h/im.height
    # 小数の位置へ置く（整数に丸めると、ゆっくりの動きで番号だけが震える）。
    x, y = (1-cx if flip else cx)*w-im.width*k/2, cy*h-im.height*k/2
    small = im.transform((w, h), Image.AFFINE, (1/k, 0, -x/k, 0, 1/k, -y/k), Image.BICUBIC)
    return np.asarray(small.filter(ImageFilter.GaussianBlur(NUMBER_BLUR)), np.float32)/255


def shade(scene, a):
    """素材の景色に残った、主役の服の影（暗い赤紫）を服の側へ移す。水色や白の服で、短パンや脇が赤紫に汚れて見えた（12/23）。"""
    r, g, b = scene[..., 0], scene[..., 1], scene[..., 2]
    top = np.maximum(r, b)
    near = np.asarray(Image.fromarray(np.clip(a*4, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(26)), np.float32)/255
    # 服の近くの、濃い赤紫だけ。白っぽい広告板・肌・客席は変えない。
    k = np.clip((np.minimum(r, b)-g-3)/12, 0, 1)*np.clip((.66-g/np.maximum(top, 1))/.16, 0, 1)*np.clip(near*5, 0, 1)
    k = np.asarray(Image.fromarray((k*255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.6)), np.float32)/255
    over = np.clip(np.minimum(r, b)-g, 0, None)*np.clip(near*5, 0, 1)            # 縁に残る薄い赤紫は灰色へ
    return (scene-over[..., None]*np.array((1, 0, 1), np.float32))*(1-k[..., None]), a+k*top*.8


@lru_cache(maxsize=4)
def _legs(name):
    """後ろ姿の素材の、裾と膝の高さ（コマごと。膝は左と右）。短パン・靴下・縞を塗り分ける素材だけにある。"""
    path = HOME/f'{name}_legs.json'
    if not path.exists():
        return None
    row = json.loads(path.read_text(encoding='utf-8'))
    at = np.arange(len(_track(name)))/row['every']
    return np.stack([np.interp(at, range(len(row[k])), row[k]) for k in ('hem', 'side', 'knee', 'right' if 'right' in row else 'knee')], axis=1).astype(np.float32)/640


@lru_cache(maxsize=8)
def _spread(name):
    """足を塗り分ける横幅（胴の半分の何倍か）。蹴り足が横へ出る素材だけ、裾から下を広げる。"""
    return json.loads((HOME/f'{name}_legs.json').read_text(encoding='utf-8')).get('spread', 1.45)


def _parts(name, place, a, b, bands, panel, flip):
    """主役の服を、短パン・靴下・縞・残りのシャツに分ける。靴（相手の色で塗られる所）は濃い灰色にするので、その分も返す。

    panel＝番号の後ろを無地にする（縞が番号と同じくらい明るくて読めない時）。"""
    track, legs = _track(name), _legs(name)
    h, w = a.shape
    i = min(int(place), len(track)-1)
    j, u = min(i+1, len(track)-1), place-int(place)
    cx, cy, tall = track[i]+(track[j]-track[i])*u
    hem, side, *knees = (legs[i]+(legs[j]-legs[i])*u)*h
    cx, cy, tall = (1-cx if flip else cx)*w, cy*h, tall*h
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    half = .78*tall                                     # 胴の幅の半分
    reach = 1.45+(_spread(name)-1.45)*np.clip((y-hem)/tall, 0, 1)
    near = np.clip((reach*half-np.abs(x-cx))/4+.5, 0, 1)     # 遠くの味方は分けない
    line = hem-(hem-side)*np.clip(((x-cx)/half)**2, 0, 1.3)
    low = np.clip((y-line)/3+.5, 0, 1)*near
    knee = np.where(x < cx, *(knees[::-1] if flip else knees))
    sock = np.clip((y-knee)/3+.5, 0, 1)*near
    shorts, socks, shirt = a*(low-sock).clip(0, 1), a*sock, a*(1-low)
    stripe = np.zeros_like(a)
    if bands:
        v = (x-cx)/(2*half)+.5
        v = v if flip else 1-v                          # 表は正面から見た並び。背中では左右が逆になる
        for start, end in bands:
            stripe = np.maximum(stripe, np.clip(np.minimum(v-start, end-v)*2*half/2+.5, 0, 1))
        if panel:
            ink = _digits(str(EPISODE.get('number') or '0'))
            plain = np.minimum(ink.width/ink.height*tall/2+7-np.abs(x-cx), .5*tall+7-np.abs(y-cy))
            stripe = stripe*(1-np.clip(plain/2+.5, 0, 1))
        stripe = stripe*shirt
    boot = b*sock
    return [shirt-stripe, b-boot, shorts, socks, stripe, boot]


def _layers(name, seconds, flip=False, bands=(), panel=False):
    """景色・主役のシャツ・相手の服・背番号・短パン・靴下・縞の7枚。塗り分けない素材では後ろの3枚は空。"""
    place = seconds*FPS*SPEED
    if name.startswith('club/'):
        # 胸の字と印が裏返しにならないように、左右は返さない。塗り替える服も無い。
        scene, none, _ = (_at(p, place) for p in _load(name))
        return [scene, *[np.zeros_like(none)]*6]
    scene, a, b = (p[:, ::-1] if flip else p for p in (_at(p, place) for p in _load(name)))
    if not name.startswith('mlb/'):
        scene, a = shade(scene, a)
    ink = _number(name, place, a.shape, EPISODE.get('number'), flip)
    none = np.zeros_like(a)
    if ink is None:
        return [scene, a, b, none, none, none, none]
    if _legs(name) is None:
        return [scene, a*(1-ink), b, a*ink, none, none, none]
    a, b, shorts, socks, stripe, boot = _parts(name, place, a, b, bands, panel, flip)
    return [scene+boot[..., None]*.32, a*(1-ink), b, (a+stripe)*ink, shorts, socks, stripe*(1-ink)]


def _play(names, seconds, shot, bands=(), panel=False):
    """seconds の時点の7枚。場面の終わりの JOIN 秒は次の場面の頭と重ねて、切れ目なくつなぐ。"""
    i, t, flip = scene_at(seconds, shot, len(names))
    now = _layers(names[i], t+(JOIN if seconds >= TURN else 0), flip, bands, panel)
    if t > TURN-JOIN:
        u = (t-TURN+JOIN)/JOIN
        u = u*u*(3-2*u)
        j, _, turned = scene_at((seconds//TURN+1)*TURN, shot, len(names))
        now = [a+(b-a)*u for a, b in zip(now, _layers(names[j], t-TURN+JOIN, turned, bands, panel))]
    return now


def kit(color):
    """真っ黒・真っ白の服は、照明の下の布らしく少しだけ寄せる。"""
    c = np.array(color, np.float32)
    return np.clip(c*.92+14, 0, 244)


def frame(name, seconds, one, two, shot=0):
    """色を付けた1コマ（素材の大きさ、0〜255 の実数）。name は素材の名前か、場面の並び。"""
    more = [getattr(one, k, None) or one for k in ('shorts', 'socks', 'other')]
    panel = abs(_light(more[2])-_light(number_color(one))) < 110
    return _color(_play([name] if isinstance(name, str) else name, seconds, shot, getattr(one, 'bands', ()), panel), one, two, more)


def paint(name, seconds, one, two):
    """1つの素材の、頭から seconds 秒の1コマ（場面のつなぎなし）。サイトの背景のループを作る時に使う。"""
    return _color(_layers(name, seconds), one, two, (one, one, one))


def _color(layers, one, two, more):
    scene, *parts = layers
    for part, color in zip(parts, (kit(one), kit(two), number_color(one), *map(kit, more))):
        if part.any():
            scene = scene+part[..., None]*color/160
    return np.clip(scene, 0, 255)


def _light(color):
    return .299*color[0]+.587*color[1]+.114*color[2]


def number_color(shirt):
    """番号は、濃い服なら白、白や黄の服なら濃紺。"""
    return np.array((22, 28, 52) if _light(shirt) > 165 else (246, 248, 250), np.float32)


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


def plate(clock, one, two, size, shot=0, veil=0.0, sport='soccer', seed=0, sequence=None):
    """画面の大きさの1コマ。one が主役、two が相手の服の色。素材が無ければ None。

    場面は13秒ごとに次へ移り、shot（何枚目の画面か）が進んでも次へ移る。seed は並びを変える番号。"""
    shape = 'tall' if size[1] > size[0] else 'wide'
    names = order(shape, sport, seed) if sequence is None else sequence
    if not names:
        return None
    # 野球の横素材は背中が大きく映る。白に近い上着だけ、色相を保って光を抑える。
    if sport == 'mlb' and shape == 'wide' and _light(one) > 200:
        one = tuple(c * 200 / _light(one) for c in one)
    im = frame(names, max(0.0, clock), one, two, shot)
    dark = np.clip(_veil(shape, im.shape[1], im.shape[0])+veil, 0, .96)
    im = Image.fromarray((im*(1-dark)+NAVY[shape]*dark).astype(np.uint8))
    # 一辺の余りを切ってから拡大する（素材と画面の縦横比はほぼ同じ）。
    w, h = im.size
    want = min(w, round(h*size[0]/size[1]))
    tall = min(h, math.ceil(want*size[1]/size[0]))
    left, top = (w-want)//2, (h-tall)//2
    return im.crop((left, top, left+want, top+tall)).resize(size, Image.BICUBIC)
