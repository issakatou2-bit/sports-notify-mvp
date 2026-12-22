#!/usr/bin/env python3
"""
YouTubeチャンネルのバナー画像を作って設定する。

12/22 に作り直した。前の「今日の一戦を、もっと面白く。」では、日本人選手のチャンネルだと
伝わらなかった。動画と同じ地・字体・キャラにして、誰の何を届けるかを書く。

サイズについて:
  2048×1152 で作る。YouTubeはこの1枚をテレビ・PC・スマホで
  それぞれ違う範囲に切って使う。どの端末でも必ず見える範囲は
  中央の 1235×338 だけなので、文字とキャラはそこへ収める。

使い方:
  python3 scripts/channel_banner.py --out build/banner.png
  python3 scripts/channel_banner.py --write     # 実際に設定する
"""

import argparse
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ.setdefault('COLLESPO_STYLE', 'v2')
os.environ.setdefault('COLLESPO_SOCCER_LOOK', 'v6')
os.environ.setdefault('COLLESPO_SHORT_LOOK', 'v4')

W, H = 2048, 1152
# どの端末でも切られずに残る範囲(YouTubeの仕様)
SAFE_W, SAFE_H = 1235, 338
SAFE = ((W - SAFE_W) // 2, (H - SAFE_H) // 2, (W + SAFE_W) // 2, (H + SAFE_H) // 2)

NAME = 'コレスポ'
WHO = 'MLB・欧州サッカーの日本人選手'
WHAT = 'ゴール・成績・移籍を数字で毎日'
CREDIT = '立ち絵: 坂本アヒル'
CHANNEL_ID = 'UCpZ_j8X8uOex5VvKwwTJj3Q'
CAST = (('zundamon', 'smile', 'left'), ('metan', 'smile', 'right'))


def background():
    """動画と同じ紺の地。上下はテレビでしか見えないので、暗く落とすだけ。"""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new('RGB', (W, H), (8, 14, 30))
    glow = Image.new('RGB', (W, H), (8, 14, 30))
    d = ImageDraw.Draw(glow)
    d.rectangle((0, SAFE[1] - 60, W, SAFE[3] + 60), fill=(13, 25, 54))
    for x in (120, 1500):
        d.polygon([(x, H), (x + 260, H), (x + 760, 0), (x + 500, 0)], fill=(20, 36, 74))
    return Image.blend(im, glow.filter(ImageFilter.GaussianBlur(46)), .9)


def build():
    """画像と、置いた字・キャラの範囲（試験で安全域に収まることを見る）を返す。"""
    from PIL import ImageDraw
    import characters
    import soccer_v5_cards as cards
    im = background()
    d = ImageDraw.Draw(im)
    boxes = {}
    x0, y0, x1, y1 = SAFE

    right = x1
    for who, face, side in reversed(CAST):
        art = characters.bust(who, face, 600, side=side)
        a, b, c, e = art.getbbox()
        art = art.crop((a, b, c, e))
        at = (right - art.width, y1 - art.height)
        im.paste(art, at, art)
        boxes[who] = (*at, right, y1)
        right = at[0] - 8

    def put(key, y, value, size, color, weight=700):
        f = cards.jp(size, weight)
        d.text((x0, y), value, font=f, fill=color)
        boxes[key] = d.textbbox((x0, y), value, font=f)

    put('name', y0 - 12, NAME, 124, cards.LIME, 900)
    put('who', y0 + 148, WHO, 46, cards.CHALK, 800)
    put('what', y0 + 214, WHAT, 40, cards.CHALK)
    put('credit', y0 + 296, CREDIT, 20, cards.MUTED)
    return im, boxes


def upload(path: pathlib.Path) -> int:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build as gbuild
    from googleapiclient.http import MediaFileUpload
    keys = [os.environ.get(k) for k in ('YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN')]
    if not all(keys):
        print('[error] YouTube認証情報が未設定です', file=sys.stderr)
        return 1
    creds = Credentials(None, refresh_token=keys[2], token_uri='https://oauth2.googleapis.com/token',
                        client_id=keys[0], client_secret=keys[1])
    yt = gbuild('youtube', 'v3', credentials=creds, cache_discovery=False)
    url = yt.channelBanners().insert(
        media_body=MediaFileUpload(str(path), mimetype='image/png'), body={}).execute().get('url')
    if not url:
        print('[error] バナーのURLが返りませんでした', file=sys.stderr)
        return 1
    items = yt.channels().list(part='brandingSettings', id=CHANNEL_ID).execute().get('items') or []
    if not items:
        # 空のまま書き戻すと、紹介文など他の設定を消す。
        print('[error] 今の設定を読めないため、書き換えずに終えます', file=sys.stderr)
        return 1
    settings = items[0]['brandingSettings']
    print('[info] 前のバナー:', (settings.get('image') or {}).get('bannerExternalUrl'))
    settings.setdefault('image', {})['bannerExternalUrl'] = url
    yt.channels().update(part='brandingSettings',
                         body={'id': CHANNEL_ID, 'brandingSettings': settings}).execute()
    print('バナーを設定しました')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='build/banner.png')
    ap.add_argument('--write', action='store_true', help='作った画像をチャンネルへ設定する')
    args = ap.parse_args()
    im, _ = build()
    p = pathlib.Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    im.save(p)
    print(f'[info] バナーを作りました({W}×{H}) -> {p}')
    if args.write:
        return upload(p)
    print('(--write を付けるとチャンネルへ設定します)')
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
