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


def read(path, w, h, start, end, at=.5, lift=0.0, top=.5, drop=0.0):
    foot, lift = 1 if lift else top, lift or drop
    foot = 0 if drop else foot
    cmd = [ground._ffmpeg(), '-v', 'error', '-ss', str(start), '-i', path, *(['-t', str(end-start)] if end else []),
           '-vf', f'scale={round(w*(1+lift))*2}:{round(h*(1+lift))*2}:force_original_aspect_ratio=increase:flags=lanczos,crop={w*2}:{h*2}:(iw-ow)*{at}:(ih-oh)*{foot}',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    raw = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h*2, w*2, 3)


DEEP = []           # --deep の時だけ中身が入る
PLAIN = []          # --plain の時だけ中身が入る


def deep(r, g, b, pink):
    """影の中の赤紫。明るさでなく色みの割合で決め、明るい服のすぐ近くだけに限る（客席の点を拾わない）。"""
    top = np.maximum(r, b)
    tone = np.clip(((np.minimum(r, b)-g)/np.maximum(top, .02)-.12)/.16, 0, 1)*np.clip((top-.05)/.05, 0, 1)
    im = Image.fromarray((pink*255).astype(np.uint8), 'L')
    near = im.resize((im.width//8, im.height//8), Image.BOX).filter(ImageFilter.MaxFilter(9)).resize(im.size, Image.BILINEAR)
    return np.maximum(pink, tone*np.clip(np.asarray(near, np.float32)/255*3, 0, 1))


def masks(rgb):
    """赤紫の服と水色の服の割合（0〜1）。芝の緑・肌・客席の暗い色は入れない。"""
    if PLAIN:
        return (np.zeros(rgb.shape[:2], np.float32),)*2
    x = rgb.astype(np.float32)/255
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    pink = np.clip((np.minimum(r, b)-g-.10)/.16, 0, 1)*np.clip((r-.16)/.10, 0, 1)
    if DEEP:
        pink = deep(r, g, b, pink)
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
        rows.append(((at[0]+at[-1])/2/w, (top+.60*span)/h, .48*span/h))
    a = np.array(rows)
    k = np.exp(-.5*(np.arange(-12, 13)/5)**2)
    k /= k.sum()
    pad = np.pad(a, ((12, 12), (0, 0)), 'edge')
    return np.stack([np.convolve(pad[:, i], k, 'valid') for i in range(3)], axis=1)


def leg_track(frames, track, waist=1.45, slack=.5):
    """後ろ姿の、裾（上着の下端の明るさの段差）と、短パンと靴下の間（肌だけの行）の高さ。

    歩くたびに上下するのでコマごとに、走ると左右の膝の高さが違うので足ごとに測る。
    waist と slack は、番号の中心から裾までの長さの見当と、その上下に探す幅（番号の高さの何倍か）。"""
    hem, knees = [], ([], [])
    for rgb, (cx, cy, tall) in zip(frames, track):
        m, light = half(masks(rgb)[0]), half(rgb.max(axis=2).astype(np.float32))
        h, w = m.shape
        cx, cy, tall = cx*w, cy*h, tall*h
        row = light[:, int(cx-.55*tall):int(cx+.55*tall)].mean(axis=1)
        mid = int(cy+waist*tall)
        spots = range(mid-int(slack*tall), mid+int(slack*tall))
        line = max(spots, key=lambda y: row[y-5:y].mean()-row[y:y+5].mean())
        at = np.arange(line+int(.65*tall), min(h, line+int(1.75*tall)))
        hem.append((line+1)/h*640)
        for knee, x0, x1 in ((knees[0], cx-1.1*tall, cx), (knees[1], cx, cx+1.1*tall)):
            wide = (m[at, int(x0):int(x1)] > .5).sum(axis=1)
            # いつもの膝の高さに近い、服のいちばん細い行から、同じ細さが続く範囲の真ん中。
            i = j = int(np.argmin(wide+.25*np.abs(at-line-tall)))
            while i and wide[i-1] <= wide[j]+1:
                i -= 1
            k = j
            while k+1 < len(at) and wide[k+1] <= wide[j]+1:
                k += 1
            knee.append((at[i]+at[k])/2/h*640)
    # 1コマだけの測り違いを、前後の5コマの真ん中の値で消す。
    if slack < .5:         # 目で見当をつけた素材は、体との比をならして急に飛ばないようにする
        ratio = (np.array(hem)/640-track[:, 1])/track[:, 2]
        ratio = np.median(np.stack([np.pad(ratio, 12, 'edge')[n:n+len(ratio)] for n in range(25)]), axis=0)
        hem = list((track[:, 1]+ratio*track[:, 2])*640)
    middle = [np.median(np.stack([np.pad(np.array(v), 2, 'edge')[n:n+len(v)] for n in range(5)]), axis=0) for v in knees]
    return hem, *middle


PANTS = np.array((206, 208, 212), np.float32)      # 野球のズボンの白（明るさの中央）


def pants_track(frames, line=()):
    """野球の後ろ姿の、体の中心・番号の高さ・裾。裾は前後の9コマの真ん中の値にして、1コマだけの測り違いを消す。

    line＝目で測った裾の高さ（最初と最後のコマ）。手すりなど、裾より濃い横線が近くにある素材で使う。"""
    track = back_track(frames)
    if line:
        return [(cx, tall, float(y)) for (cx, _, tall), y in zip(track, np.linspace(line[0], line[-1], len(track)))]
    hem = np.pad(np.array(leg_track(frames, track)[0])/640, 4, 'edge')
    return [(cx, tall, float(np.median(hem[i:i+9]))) for i, (cx, _, tall) in enumerate(track)]


def white_pants(scene, one, place, knee):
    """裾より下の服を白いズボンにして景色へ移す。knee は裾から靴下までの長さ（番号の高さの何倍か）。"""
    h, w = one.shape
    cx, tall, hem = place[0]*w, place[1]*h, place[2]*h
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    # 腕を曲げた側へ中心がずれるので、足の左右の端から取り直す。
    legs = one[int(hem+.4*tall):int(hem+1.4*tall)] > 40
    at = np.nonzero(legs.sum(axis=0) > 2)[0]
    at = at[np.abs(at-cx) < 1.5*tall]
    if len(at):
        cx = (at[0]+at[-1])/2
    reach = tall*np.clip(.82+.5*(y-hem)/tall, .82, 1.5)          # 袖口まで白くしない
    low = np.clip((y-hem)/2+.5, 0, 1)*np.clip((hem+knee*tall-y)/2+.5, 0, 1)*np.clip((reach-np.abs(x-cx))/3+.5, 0, 1)
    return scene+(one*low)[..., None]*PANTS/160, one*(1-low)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('source')
    p.add_argument('name')
    p.add_argument('--blur', type=float, default=5)
    p.add_argument('--start', type=float, default=0)
    p.add_argument('--end', type=float, default=0)
    p.add_argument('--erase', default='', help='消す場所 左,上,右,下（素材の2倍の大きさ＝1280x720 での位置）')
    p.add_argument('--top', type=float, default=.5, help='縦長の元から横を切り出す位置（0＝上端、1＝下端）')
    p.add_argument('--at', type=float, default=.5, help='横長の元から縦を切り出す位置（0＝左端、1＝右端）')
    p.add_argument('--lift', type=float, default=0, help='絵を上へずらす割合（.04＝縦横を1.04倍に広げて下端をそろえる。番号が字幕の帯にかかる素材）')
    p.add_argument('--drop', type=float, default=0, help='絵を下へずらす割合（.25＝縦横を1.25倍に広げて上端をそろえる。胸の印を数字の札の下に出す素材）')
    p.add_argument('--back', action='store_true', help='中央の選手の無地の背中に番号を置く場所も書き出す（<名前>.json）')
    p.add_argument('--deep', action='store_true', help='影の中の暗い赤紫も服とみなす（夜の通路など、服のしわが暗い素材）')
    p.add_argument('--plain', action='store_true', help='服を塗り替えない（キーパーの服は、クラブの服と色が違うため）')
    p.add_argument('--legs', action='store_true', help='--back と一緒に。上着・短パン・靴下が同じ色の素材で、裾と膝の高さも書き出す（<名前>_legs.json）')
    p.add_argument('--pants', type=float, default=0, help='野球：ズボンを白くする。値は裾から靴下までの長さ（番号の高さの何倍か。長ズボンは9）')
    p.add_argument('--hem', default='', help='--pants と一緒に。裾の高さを目で測った値 最初,最後（0〜1）')
    p.add_argument('--waist', type=float, default=0, help='--legs と一緒に。番号の中心から裾までの長さの見当（番号の高さの何倍か。丈の短い上着は .8）')
    p.add_argument('--spread', type=float, default=0, help='--legs と一緒に。蹴り足が横へ出る素材で、足を塗り分ける幅（胴の半分の何倍か。ふだんは1.45）')
    p.add_argument('--tracks', action='store_true', help='映像は書き出さず、番号・裾・膝の場所だけ測り直す')
    a = p.parse_args()
    w, h = ground.SIZES[ground.shape_of(a.name)]
    frames = read(a.source, w, h, a.start, a.end, a.at, a.lift, a.top, a.drop)
    if a.erase:
        box = [int(v) for v in a.erase.split(',')]
        frames = [erase(rgb, box) for rgb in frames]
    level = []
    for i in (0, 1):
        found = [rgb.max(axis=2)[masks(rgb)[i] > .8] for rgb in frames[::12]]
        found = np.concatenate(found) if found else np.array([])
        level.append(float(np.median(found)) if len(found) > 200 else 200.0)
        print('服', i, '画素', len(found), '明るさの中央', round(level[-1]))
    PLAIN[:] = [True] if a.plain else []
    DEEP[:] = [True] if a.deep else []      # 明るさの基準（上の中央値）には影を数えない。数えると服の色が実物より明るく出る
    out = ground.HOME/f'{a.name}.mp4'
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.back:
        import json
        track = back_track(frames)
        out.with_suffix('.json').write_text(json.dumps([[round(float(v), 5) for v in row] for row in track]), encoding='utf-8')
        print('番号の場所', track[0].round(3), track[-1].round(3))
        if a.legs:
            hem, left, right = ([round(float(v), 1) for v in row] for row in leg_track(frames, track, *((a.waist, .25) if a.waist else ())))
            print('裾', min(hem), max(hem), *(f'{n}膝 {min(v)}〜{max(v)} 隣のコマとの差 {max(abs(np.diff(v))):.1f}' for n, v in (('左', left), ('右', right))))
            out.with_name(out.stem+'_legs.json').write_text(json.dumps(dict(every=1, hem=hem, side=hem, knee=left, right=right, **(dict(spread=a.spread) if a.spread else {}))), encoding='utf-8')
    if a.tracks:
        return
    low = pants_track(frames, [float(v) for v in a.hem.split(',') if v]) if a.pants else []
    if low:
        print('裾', round(min(v[2] for v in low), 3), round(max(v[2] for v in low), 3))
    pipe = subprocess.Popen([ground._ffmpeg(), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w*3}x{h}',
                             '-r', str(ground.FPS), '-i', '-', '-c:v', 'libx264', '-crf', '20', '-preset', 'slow',
                             '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(out)], stdin=subprocess.PIPE)
    for i, rgb in enumerate(frames):
        scene, one, two = split(rgb, a.blur, level)
        if low:
            scene, one = white_pants(scene, one, low[i], a.pants)
        row = np.concatenate([scene, *(np.repeat(x[..., None], 3, axis=2) for x in (one, two))], axis=1)
        pipe.stdin.write(np.clip(row, 0, 255).astype(np.uint8).tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise SystemExit('書き出しに失敗')
    print(out, len(frames), 'コマ', round(out.stat().st_size/1e6, 2), 'MB')


if __name__ == '__main__':
    main()
