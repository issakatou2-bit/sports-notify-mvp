"""話題ショートの再現映像。台詞をまたぐ時刻も、声から決まったコマ数で数える。"""
from functools import lru_cache
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

import match_ground


ROOT = Path(__file__).resolve().parents[1]
SIZE = (1080, 1920)
FPS = 30
BLOCK = FPS // 2
FADE = 320
FRAME_BYTES = SIZE[0] * SIZE[1] * 3


def position(starts, index, elapsed, counts):
    """秒指定で再生開始、continue は前の行の続き、null は暗くした最終コマ。"""
    if starts[index] is None:
        return None
    frame = round(elapsed * FPS)
    while starts[index] == 'continue':
        index -= 1
        if index < 0 or starts[index] is None:
            raise ValueError('背景映像の開始秒がありません')
        frame += counts[index]
    return round(starts[index] * FPS) + frame


@lru_cache(maxsize=1)
def _block(file, block):
    # 全編のRGBを抱えず、半秒ずつ読む。末尾は素材の長さによらず最後のコマを使う。
    path = (ROOT / file).resolve()
    if not path.is_relative_to(ROOT / 'assets') or path.suffix != '.mp4':
        raise ValueError('背景映像は assets 内の mp4 を指定してください')
    seek = ['-sseof', '-0.5'] if block is None else ['-ss', str(block * BLOCK / FPS)]
    cmd = [match_ground._ffmpeg(), '-v', 'error', *seek, '-i', str(path), '-an',
           '-frames:v', str(BLOCK), '-s', '1080x1920', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
    raw = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True).stdout
    if len(raw) % FRAME_BYTES or (block is None and not raw):
        raise ValueError('背景映像のコマを読み取れません')
    return raw


@lru_cache(maxsize=1)
def _last(file):
    return _block(file, None)[-FRAME_BYTES:]


@lru_cache(maxsize=2)
def _shade(dim):
    w, h = SIZE
    veil = np.clip(match_ground._veil('tall', w, h)[:, :, 0] + .10, 0, .96)
    if not dim:
        # 上の番組名と下の二人の後ろだけを沈め、白い球と細い軌道は明るく残す。
        veil *= np.interp(np.arange(h), [220, 360, 950, 1150], [1, 0, 0, 1])[:, None]
    return Image.fromarray(np.round(veil * 255).astype(np.uint8))


@lru_cache(maxsize=1)
def _fade():
    ramp = np.linspace(0, 255, FADE, dtype=np.float32)[:, None]
    return Image.fromarray(np.broadcast_to(ramp, (FADE, SIZE[0])).round().astype(np.uint8))


@lru_cache(maxsize=2)
def plate(file, frame):
    """静止中もキャラや字幕を焼き込まない。描く側でコピーして使う。"""
    if frame is None:
        raw = _last(file)
    else:
        block, offset = divmod(frame, BLOCK)
        start = offset * FRAME_BYTES
        raw = _block(file, block)[start:start + FRAME_BYTES] or _last(file)
    image = Image.frombytes('RGB', SIZE, raw)
    navy = tuple(map(int, match_ground.NAVY['tall']))
    # 打ち出しは低く、着地点も元の絵では字幕の下。球を追う間にゆっくり構図を戻す。
    if frame is not None:
        lift = 420 - min(140, round(140 * frame / (2 * FPS)))
        image = image.crop((0, lift, SIZE[0], lift + SIZE[1]))
        image.paste(navy, (0, SIZE[1] - lift, *SIZE))
        # 持ち上げた絵の下端が横一線に見えないよう、紺へなだらかに溶かす。
        image.paste(navy, (0, SIZE[1] - lift - FADE), _fade())
    image.paste(navy, (0, 0, *SIZE), _shade(frame is None))
    # 実況席を使う版では、通常の試合と同じく主役の球団色を使う。
    if hasattr(match_ground, 'desk'):
        match_ground.desk(image, match_ground.kits_of(match_ground.STORY)[0])
    return image
