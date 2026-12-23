"""背景の試合で主役が着る服の表 data/soccer_kits.json を作る（年に1度、服が替わった時に手で回す）。

    py -3 -X utf8 scripts/build_soccer_kits.py <画像の置き場>

ウィキペディアの各クラブの記事の Kit 欄（ホーム）から、短パン・靴下の色と、胴の縞の位置を数える。画像そのものは入れない。
縞のクラブと、札の色と違う地の色のクラブは、胴の画像を並べて目で見て決めた（下の表）。背中の柄は表と違うことがあるが、確かめていない。
"""
from collections import Counter
from pathlib import Path
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
API = 'https://en.wikipedia.org/w/api.php?'
STRIPED = ('ブレントフォード ハル・シティ ニューカッスル サンダーランド ボーンマス コベントリー バルセロナ アトレティコ・マドリード レアル・ベティス アラベス '
           'デポルティボ レアル・ソシエダ アスレティック・ビルバオ エスパニョール レバンテ マラガ インテル ACミラン ユベントス サッスオーロ アタランタ '
           'レッチェ ウディネーゼ ボローニャ レバークーゼン ブレーメン アンジェ ニース カリアリ ジェノア').split(' ')
SHIRT = {'アウクスブルク': '#EDE6DA', 'リヨン': '#FFFFFF', 'エルチェ': '#FFFFFF', 'ラージョ・バジェカーノ': '#FFFFFF', 'パルマ': '#FFFFFF', 'フロジノーネ': '#F5D661'}
FIELDS = 'body1 pattern_b1 shorts1 pattern_sh1 socks1 pattern_so1'.split()


def get(url):
    for wait in (0, 60, 180, 400):          # 続けて取ると断られる。間隔を空け、だめなら待つ
        time.sleep(wait)
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'kit-pattern-check/1.0'}), timeout=30).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise SystemExit('断られ続けたので止めました。時間を置いてやり直してください。')


def ask(**query):
    time.sleep(2)
    return json.loads(get(API+urllib.parse.urlencode(dict(action='query', format='json', **query))))['query']


def fields(titles):
    """記事ごとの Kit 欄（最初に出てくる物＝ホーム）。"""
    found = {}
    for i in range(0, len(titles), 20):
        q = ask(prop='revisions', rvprop='content', rvslots='main', redirects=1, titles='|'.join(titles[i:i+20]))
        back = {r['to']: r['from'] for r in q.get('redirects', [])}
        for p in q['pages'].values():
            row = found.setdefault(back.get(p['title'], p['title']), {})
            for k, v in re.findall(rf"\b({'|'.join(FIELDS)})\s*=\s*([^|\n}}]*)", p['revisions'][0]['slots']['main']['*']):
                row.setdefault(k, v.strip())
    return found


def image_name(part, pattern):
    return f"Kit {part}{'' if pattern.startswith('_') else ' '}{pattern}".replace('_', ' ')+'.png'


def download(names, folder):
    names = sorted(n for n in names if not (folder/n).exists())
    for i in range(0, len(names), 45):
        for p in ask(prop='imageinfo', iiprop='url', titles='|'.join('File:'+n for n in names[i:i+45]))['pages'].values():
            if p.get('imageinfo'):
                data = get(p['imageinfo'][0]['url'])
                (folder/p['title'][5:]).write_bytes(data)
                time.sleep(4)


def painted(folder, part, base, pattern, size):
    """地の色に模様を重ねた絵。"""
    base = base[:6] if re.fullmatch('[0-9a-fA-F]{6}.*', base or '') else 'ffffff'
    im = Image.new('RGBA', size, '#'+base)
    path = folder/image_name(part, pattern) if pattern else None
    if path and path.exists():
        top = Image.open(path).convert('RGBA')
        im.alpha_composite(top.crop((0, 0, *size)) if top.size != size else top)
    return np.asarray(im.convert('RGB')).astype(int)


def rgb(color):
    return np.array([int(color[i:i+2], 16) for i in (1, 3, 5)])


def bands(body, shirt):
    """胴の中央の列を、シャツの色に近い列と、もう1色の列に分ける。(もう1色, [(始まり, 終わり)…]) を0〜1で返す。"""
    cols = np.median(body[30:54, 5:33], axis=0)
    far = np.abs(cols-rgb(shirt)).sum(axis=1)
    other = np.median(cols[far > .6*far.max()], axis=0)
    mine = np.abs(cols-other).sum(axis=1) < far
    runs, start = [], None
    for i, on in enumerate([*mine, False]):
        if on and start is None:
            start = i
        if not on and start is not None:
            runs.append([round(start/len(mine), 3), round(i/len(mine), 3)])
            start = None
    return '#%02X%02X%02X' % tuple(int(v) for v in other), runs


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    clubs = [c for v in json.loads((ROOT/'data/club_colors.json').read_text(encoding='utf-8'))['leagues'].values() for c in v['clubs']]
    title = {c['team_en']: urllib.parse.unquote(next(s['url'] for s in c['sources'] if '/wiki/' in s['url'] and 'File:' not in s['url'])
                                                .split('/wiki/')[1]).replace('_', ' ') for c in clubs}
    kit = fields(sorted(set(title.values())))
    parts = dict(body=('body1', 'pattern_b1'), shorts=('shorts1', 'pattern_sh1'), socks=('socks1', 'pattern_so1'))
    download({image_name(part, row[key]) for row in kit.values() for part, (_, key) in parts.items() if row.get(key)}, folder)
    # 短パン・靴下の絵の中で、布が描かれる所（余白を数えないため、色のはっきりした物から取る）。
    near = lambda name, *colors: np.any([np.abs(np.asarray(Image.open(folder/name).convert('RGB')).astype(int)-c).max(axis=2) < 12 for c in colors], axis=0)
    cloth = dict(shorts=near('Kit shorts osasuna2627h.png', (0, 0, 0x55)), socks=near('Kit socks celta2627hl.png', (0x90, 0xcc, 0xff), (0xf6, 0xf1, 0xea)))
    out = {}
    for c in clubs:
        row, one = kit.get(title[c['team_en']], {}), {}
        name = c['name_jp']
        if name in SHIRT:
            one['shirt'] = SHIRT[name]
        shirt = SHIRT.get(name) or c['primary']
        for part, mask in cloth.items():
            base, key = parts[part]
            if not row.get(base) and not row.get(key):
                continue
            im = painted(folder, part, row.get(base), row.get(key), mask.shape[::-1])
            one[part] = '#%02X%02X%02X' % Counter(map(tuple, im[mask].tolist())).most_common(1)[0][0]
            if np.abs(rgb(one[part])-rgb(shirt)).sum() < 110:
                del one[part]                # シャツとほぼ同じ色なら、シャツの色で塗る
        if name in STRIPED:
            one['other'], one['bands'] = bands(painted(folder, 'body', row.get('body1'), row.get('pattern_b1'), (38, 59)), shirt)
        out[c['team_en']] = one
    missing = set(STRIPED) | set(SHIRT)
    missing -= {c['name_jp'] for c in clubs}
    if missing:
        raise SystemExit(f'クラブの表に無い名前：{missing}')
    about = '背景の試合で主役が着るホームの服。短パン・靴下・縞の色と位置（胴を正面から見た左から右、0〜1）。書いていない所はシャツと同じ色。作り方は scripts/build_soccer_kits.py。'
    lines = ',\n'.join(f'  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}' for k, v in out.items())
    head = json.dumps(dict(checked=time.strftime('%Y-%m-%d'), about=about), ensure_ascii=False)[1:-1]
    (ROOT/'data/soccer_kits.json').write_text(f'{{{head},\n "clubs": {{\n{lines}\n}}}}\n', encoding='utf-8', newline='\n')
    print(len(out), 'クラブ', sum('bands' in v for v in out.values()), '縞')


if __name__ == '__main__':
    main()
