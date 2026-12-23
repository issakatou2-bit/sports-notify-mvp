"""動画モデルで作った架空の試合（服は赤紫と水色の単色）から、色を塗り替えられる地の素材を作る。手元で1回だけ動かす。

  py -3 -X utf8 scripts/build_match_ground.py 元.mp4 tall_throw [--blur 5] [--start 0] [--end 5]
野球は名前を mlb/tall_pitch のように書く。
出力は assets/match_ground/<名前>.mp4（［服を抜いた景色｜主役の服の明るさ｜相手の服の明るさ］を横に並べた1本、音なし）。
"""
import argparse
import subprocess

from PIL import Image, ImageFilter

import numpy as np

import match_ground as ground


def read(path, w, h, start, end, at=.5):
    cmd = [ground._ffmpeg(), '-v', 'error', '-ss', str(start), '-i', path, *(['-t', str(end-start)] if end else []),
           '-vf', f'scale={w*2}:{h*2}:force_original_aspect_ratio=increase:flags=lanczos,crop={w*2}:{h*2}:(iw-ow)*{at}:(ih-oh)/2',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    raw = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h*2, w*2, 3)


def masks(rgb):
    """赤紫の服と水色の服の割合（0〜1）。芝の緑・肌・客席の暗い色は入れない。"""
    x = rgb.astype(np.float32)/255
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    pink = np.clip((np.minimum(r, b)-g-.10)/.16, 0, 1)*np.clip((r-.16)/.10, 0, 1)
    sky = np.clip((np.minimum(g, b)-r-.10)/.16, 0, 1)*np.clip((b-g+.16)/.10, 0, 1)*np.clip((b-.16)/.10, 0, 1)
    return pink, sky*(1-pink)


def wash(rgb, m, reach=7):
    """服の中の白い文字・番号・胸の印を服とみなす割合。服に囲まれた白だけで、短パンや肌には広げない。"""
    im = Image.fromarray((m*255).astype(np.uint8), 'L')
    # 4分の1に縮めて塞ぐ（元の大きさのままだと1コマに何秒もかかる）。
    small = im.resize((im.width//4, im.height//4), Image.BOX).filter(ImageFilter.MaxFilter(reach)).filter(ImageFilter.MinFilter(reach))
    closed = np.asarray(small.resize(im.size, Image.BILINEAR), np.float32)/255
    x = rgb.astype(np.float32)
    pale = np.clip((x.min(axis=2)-85)/40, 0, 1)
    return np.maximum(m, closed*pale)


def erase(rgb, box):
    """決まった場所に出る放送局ふうの印を、左右の絵でつないで消す。"""
    x0, y0, x1, y1 = box
    out = rgb.astype(np.float32)
    left, right = out[y0:y1, x0-14:x0].mean(axis=1), out[y0:y1, x1:x1+14].mean(axis=1)
    u = np.linspace(0, 1, x1-x0, dtype=np.float32)[None, :, None]
    out[y0:y1, x0:x1] = left[:, None]*(1-u)+right[:, None]*u
    return out.astype(np.uint8)


def soft(a, r):
    if a.ndim == 3:
        return np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32)
    return np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(r)), np.float32)


def half(a):
    """縦横を半分に縮める（4画素の平均）。"""
    return (a[0::2, 0::2]+a[1::2, 0::2]+a[0::2, 1::2]+a[1::2, 1::2])/4


def split(rgb, blur, level):
    """1コマを3枚に分け、素材の大きさで返す。明るさは服の中央値が160になるようにそろえる（match_ground.frame が160で割る）。"""
    found = masks(rgb)
    whole = [half(wash(rgb, m)) for m in found]
    found = [half(m) for m in found]
    scene = half(rgb.astype(np.float32))
    top = scene.max(axis=2)
    parts, rest = [], np.ones(top.shape, np.float32)
    for m, w, mid in zip(found, whole, level):
        # 文字を埋めた所の明るさは、まわりの服の明るさを借りる。
        near = soft(top*m, 6)/np.maximum(soft(m*255, 6)/255, .04)
        parts.append(soft(np.clip((top*m+near*(w-m))/mid*160, 0, 255), blur/2))
        rest = rest-w
    # 服の縁に残る赤紫・水色の照り返しを、灰色へ寄せる。
    gray = scene.mean(axis=2, keepdims=True)
    for m in found:
        scene = scene+(gray-scene)*np.clip(soft(m*255, 3)[..., None]/255*3, 0, 1)*.6
    return [soft(scene*np.clip(rest, 0, 1)[..., None], blur/2), *parts]


def back_track(frames):
    """中央の選手の無地の背中に番号を置く場所。肩の線と肩幅から決め、震えないように前後のコマとならす。"""
    rows = []
    for rgb in frames:
        m = half(masks(rgb)[0]) > .5
        h, w = m.shape
        wide = m.sum(axis=1)
        top = int(np.argmax(wide > .55*np.percentile(wide[wide > 0], 97)))      # 肩
        span = float(np.percentile(wide[top:top+int(h*.12)], 80))                 # 袖までの幅
        body = m[top+int(.35*span):top+int(1.0*span)]
        at = np.nonzero(body.sum(axis=0) > body.shape[0]*.6)[0]
        rows.append(((at[0]+at[-1])/2/w, (top+.66*span)/h, .50*span/h))
    a = np.array(rows)
    k = np.exp(-.5*(np.arange(-12, 13)/5)**2)
    k /= k.sum()
    pad = np.pad(a, ((12, 12), (0, 0)), 'edge')
    return np.stack([np.convolve(pad[:, i], k, 'valid') for i in range(3)], axis=1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('source')
    p.add_argument('name')
    p.add_argument('--blur', type=float, default=5)
    p.add_argument('--start', type=float, default=0)
    p.add_argument('--end', type=float, default=0)
    p.add_argument('--erase', default='', help='消す場所 左,上,右,下（素材の2倍の大きさ＝1280x720 での位置）')
    p.add_argument('--at', type=float, default=.5, help='横長の元から縦を切り出す位置（0＝左端、1＝右端）')
    p.add_argument('--down', type=float, default=0, help='絵を下げる割合。空いた上は、ぼけた客席の折り返しで埋める')
    p.add_argument('--back', action='store_true', help='中央の選手の無地の背中に番号を置く場所も書き出す（<名前>.json）')
    a = p.parse_args()
    w, h = ground.SIZES[ground.shape_of(a.name)]
    frames = read(a.source, w, h, a.start, a.end, a.at)
    if a.erase:
        box = [int(v) for v in a.erase.split(',')]
        frames = [erase(rgb, box) for rgb in frames]
    if a.down:
        d = round(h*2*a.down)
        frames = [np.concatenate([rgb[:d][::-1], rgb[:h*2-d]]) for rgb in frames]
    level = []
    for i in (0, 1):
        found = [rgb.max(axis=2)[masks(rgb)[i] > .8] for rgb in frames[::12]]
        found = np.concatenate(found) if found else np.array([])
        level.append(float(np.median(found)) if len(found) > 200 else 200.0)
        print('服', i, '画素', len(found), '明るさの中央', round(level[-1]))
    out = ground.HOME/f'{a.name}.mp4'
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.back:
        import json
        track = back_track(frames)
        out.with_suffix('.json').write_text(json.dumps([[round(float(v), 5) for v in row] for row in track]), encoding='utf-8')
        print('番号の場所', track[0].round(3), track[-1].round(3))
    pipe = subprocess.Popen([ground._ffmpeg(), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w*3}x{h}',
                             '-r', str(ground.FPS), '-i', '-', '-c:v', 'libx264', '-crf', '20', '-preset', 'slow',
                             '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(out)], stdin=subprocess.PIPE)
    for rgb in frames:
        scene, one, two = split(rgb, a.blur, level)
        row = np.concatenate([scene, *(np.repeat(x[..., None], 3, axis=2) for x in (one, two))], axis=1)
        pipe.stdin.write(np.clip(row, 0, 255).astype(np.uint8).tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise SystemExit('書き出しに失敗')
    print(out, len(frames), 'コマ', round(out.stat().st_size/1e6, 2), 'MB')


if __name__ == '__main__':
    main()
