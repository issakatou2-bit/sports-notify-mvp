"""話題ショートの数字の札に付ける動き。

棒は伸びて出る、要の数字は数え上がる、読んでいる行だけが明るくなる。動くのは札が出た時と、
話が次の行へ移った時だけ。読んでいる行は字幕に出ている言葉から決め、分からない時は全部同じ明るさにする。
COLLESPO_FACT_MOTION=off で止まった札に戻る。
"""
import os
import re

GROW = (.22, .95)      # 札が入った直後から伸び切るまで（秒）
FADE = .24             # 明るい行が入れ替わる時間（秒）
DIM = .42              # 読んでいない行を地の色へ寄せる割合
GROUND = (8, 12, 28)
COUNT_FROM = .4       # 数え上げの始まり。0 から数えると、一瞬「0本」と読める


def enabled():
    return os.environ.get('COLLESPO_FACT_MOTION') != 'off'


def grow(t):
    """0から1。答えの区間は時刻が1秒進んでいるので、必ず伸び切った形になる。"""
    if not enabled():
        return 1.0
    k = max(0.0, min(1.0, (t - GROW[0]) / (GROW[1] - GROW[0])))
    return 1 - (1 - k) ** 3


def repeated(segments, index):
    """直前の掛け合いと同じ札が続く時は、もう一度伸ばさない。"""
    def card(seg):
        meta = seg['meta']
        return [meta.get(k) for k in ('head', 'rows', 'big')]
    return 2 <= index < len(segments) and bool(segments[index]['meta'].get('rows')) and card(segments[index]) == card(segments[index - 2])


def counted(value, unit, k):
    """数え上げの途中の字。年・順位・1けた・分数などは数え上げない。"""
    value = str(value)
    if k >= 1 or unit in ('年', '位', '歳', '月', '日') or not re.fullmatch(r'\d+(?:\.\d+)?', value) or float(value) < 10:
        return value
    places = len(value.partition('.')[2])
    return f'{float(value) * (COUNT_FROM + (1 - COUNT_FROM) * k):.{places}f}'


def mentions(line, label, value):
    """0=出てこない、1=名前の頭、2=名前、3=数字。数の一部（189 の 89）は数字と見なさない。"""
    label, value = re.sub(r'\s', '', str(label)), re.sub(r'\s', '', str(value))
    line = re.sub(r'\s', '', str(line))
    if value and re.search(r'(?<![\d.])' + re.escape(value) + r'(?!\d|\.\d)', line):
        return 3
    if len(label) >= 2 and label in line:
        return 2
    head = re.match(r'[一-龥々]{2}|[ァ-ヺー]{3,}', label)
    return 1 if head and head.group() in line else 0


SEVERAL = 'several'     # 2行以上を並べて話している


def spoken(line, rows):
    """言葉が指す行。どの行でもなければ None、2行以上を同じ強さで指せば SEVERAL。"""
    scores = [mentions(line, label, value) for label, value in rows]
    best = max(scores, default=0)
    if not best:
        return None
    found = [i for i, score in enumerate(scores) if score == best]
    if best == 3:
        # 「57試合で20本」と「20本」の両方に当たる時は、長いほうの行の話。
        found = [i for i in found if not any(rows[i][1] != rows[j][1] and str(rows[i][1]) in str(rows[j][1]) for j in found)]
    return found[0] if len(found) == 1 else SEVERAL


def active(elapsed, rows, pages):
    """elapsed 秒に明るくする行。次の行の話が始まるまでは直前の行のまま、並べて話す時は全部明るくする。"""
    found = None
    for start, line in pages:
        if start > elapsed:
            break
        row = spoken(line, rows)
        found = found if row is None else None if row == SEVERAL else row
    return found


def caption_pages():
    """今の区間の言葉と、それを読み始める時刻。review_render_v3.current_sentence と同じく字数で割る。

    字幕の1枚に2つの話が入ることがあるので、句点と読点でも分ける。
    """
    import review_render_v3 as r3
    text = r3._CAPTION['text']
    pages = r3._CAPTION.get('caption_units') or r3.caption_chunks(text) if text else []
    parts = [part for page in pages for part in re.findall(r'[^。、！？!?]+[。、！？!?]*|[。、！？!?]+', page)]
    total, run, out = max(1, sum(map(len, parts))), 0, []
    for part in parts:
        out.append((run / total * max(.1, r3._CAPTION['duration'] or 0), part))
        run += len(part)
    return out


def weights(elapsed, rows, pages):
    """行ごとの (明るさを保つ割合, 印の濃さ)。切り替わりの前後を平均して、ふわっと移す。"""
    samples = [active(elapsed - FADE * i / 7, rows, pages) for i in range(8)]
    keep = [sum(a is None or a == i for a in samples) / 8 for i in range(len(rows))]
    mark = [sum(a == i for a in samples) / 8 for i in range(len(rows))]
    return keep, mark


def spotlight(im, rows, boxes, color):
    """札を描いたあと、字幕と立ち絵を描く前に呼ぶ。字の位置や大きさは変えない。"""
    if not enabled():
        return
    import review_render_v3 as r3
    from PIL import Image, ImageDraw
    clock = r3._PROGRAM_CLOCK[0]
    pages = caption_pages()
    if clock is None or not pages:
        return
    elapsed = clock - r3._CAPTION['start']
    keep, mark = weights(elapsed, rows, pages)
    for box, k, m in zip(boxes, keep, mark):
        x, y, right, bottom = map(round, box)
        if k < 1:
            part = im.crop((x, y, right, bottom))
            im.paste(Image.blend(part, Image.new('RGB', part.size, GROUND), DIM * (1 - k)), (x, y))
        if m > 0:
            under = im.getpixel((x + 4, (y + bottom) // 2))
            tone = tuple(round(a + (b - a) * m) for a, b in zip(under, color))
            middle, half = (y + bottom) / 2, (bottom - y - 20) / 2 * m
            ImageDraw.Draw(im).rectangle((x, round(middle - half), x + 8, round(middle + half)), fill=tone)
    im.info['fact_spotlight'] = active(elapsed, rows, pages)
