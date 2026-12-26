"""サイトの背景で流す、切れ目のない長いループを作る。素材と服の色の付け方はショートと同じ（match_ground）。

py scripts/build_site_ground.py            # web/bg/ に mp4（縦横3本ずつ）と、止めた時の1枚を書く
"""
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

import match_ground as ground

OUT = Path(__file__).resolve().parents[1]/'web/bg'
BLUE, WHITE, RED, NAVY, SKY, GOLD = (0, 46, 122), (240, 242, 246), (196, 24, 40), (24, 34, 74), (108, 171, 221), (242, 190, 30)
# 1本に5場面（約65秒）。先頭は日本代表の青。a は野球を1場面まぜる。b と c はサッカーだけで、サッカーのページではこの2本から選ぶ。
LOOPS = dict(
    wide_a=(('wide_run', BLUE, WHITE), ('wide_save', GOLD, RED), ('wide_dribble', RED, WHITE), ('mlb/wide_homer', WHITE, NAVY), ('wide_joy', BLUE, WHITE)),
    wide_b=(('wide_shoot', BLUE, WHITE), ('wide_header', SKY, RED), ('wide_high', WHITE, NAVY), ('wide_throw', RED, WHITE), ('wide_play', BLUE, GOLD)),
    tall_a=(('tall_run', BLUE, WHITE), ('tall_save', GOLD, RED), ('mlb/tall_pitch', WHITE, NAVY), ('tall_dribble', RED, WHITE), ('tall_joy', BLUE, WHITE)),
    tall_b=(('tall_lineup', BLUE, WHITE), ('tall_shoot', SKY, RED), ('tall_tackle', NAVY, GOLD), ('tall_header', WHITE, NAVY), ('tall_crowd', BLUE, WHITE)),
    wide_c=(('wide_joy', BLUE, WHITE), ('wide_tackle', NAVY, GOLD), ('wide_save', GOLD, SKY), ('wide_run', RED, WHITE), ('wide_shoot', SKY, NAVY)),
    tall_c=(('tall_joy', BLUE, WHITE), ('tall_high', RED, WHITE), ('tall_run', SKY, NAVY), ('tall_throw', NAVY, GOLD), ('tall_save', GOLD, BLUE)))


def frames(scenes):
    """場面の終わりを次の場面の頭に重ね、最後の場面は最初の場面へつなぐ。"""
    turn, join = int(ground.TURN*ground.FPS), int(ground.JOIN*ground.FPS)
    for i, scene in enumerate(scenes):
        following = scenes[(i+1) % len(scenes)]
        for k in range(turn):
            now = draw(scene, k+join)
            if k >= turn-join:
                u = (k-turn+join)/join
                now = now+(draw(following, k-turn+join)-now)*(u*u*(3-2*u))
            yield now.astype(np.uint8)


def draw(scene, k):
    name, one, two = scene
    return ground.paint(name, k/ground.FPS, one, two)


def build(name):
    w, h = ground.SIZES[name.split('_')[0]]
    OUT.mkdir(exist_ok=True)
    pipe = subprocess.Popen([ground._ffmpeg(), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(ground.FPS), '-i', '-',
                             '-c:v', 'libx264', '-preset', 'slower', '-crf', '31', '-pix_fmt', 'yuv420p', '-g', '96', '-movflags', '+faststart', '-an', str(OUT/f'{name}.mp4')], stdin=subprocess.PIPE)
    for i, image in enumerate(frames(LOOPS[name])):
        if not i and name.endswith('_a'):
            Image.fromarray(image).save(OUT/f'{name[:-2]}.jpg', quality=72)
        pipe.stdin.write(image.tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise SystemExit(f'{name} を書けませんでした')
    print(name, (OUT/f'{name}.mp4').stat().st_size//1024, 'KB')


if __name__ == '__main__':
    for one in sys.argv[1:] or LOOPS:
        build(one)
