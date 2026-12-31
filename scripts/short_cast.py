"""縦のショートで情報、字幕、左右の胸上を分けて描く。"""
from contextvars import ContextVar
from functools import lru_cache
import re

from PIL import Image, ImageChops, ImageDraw

import review_render_v3 as r3

# 12/30 本人「下のスペースを持て余してる」：情報の下に台詞欄、その下の右に二人、左に投稿者メモ、いちばん下にクレジット。
CAPTION = (64, 1140, 930, 1314)
NAME_BAND = 36                              # 台詞欄の上に続く、名前の帯の高さ
CAPTION_PAD = 40
BODY_BOTTOM = CAPTION[1] - NAME_BAND - 12
SOURCE_TOP, CREDIT_BOTTOM = 1862, 1916
CREDIT_SIZE = 20
MEMO = (64, 1420, 470, 1570)
VOICE_COLORS = dict(zundamon=(140, 214, 90), metan=(255, 140, 196))
TAIL = dict(zundamon=650, metan=830)        # 台詞欄の下の印。話している方の頭の上を指す
DEFERRED = ContextVar('short_cast_footer', default=None)
BODY_ROLES = {'header', 'source', 'caption', 'ticker', 'face'}


def compact_body(im, background, *, reserve_bottom=0):
    entries = [row for row in im.info.get('v3_layout', []) if row['role'] not in BODY_ROLES]
    if not entries:
        return
    bottom = max(reserve_bottom, max(row['box'][3] for row in entries)) + 4
    if bottom <= BODY_BOTTOM:
        return
    top = max(236, min(row['box'][1] for row in entries) - 4)
    if bottom <= top:
        return
    scale = (BODY_BOTTOM - top) / (bottom - top)
    right = max(r3.SAFE_RIGHT + 2, max(row['box'][2] for row in entries) + 4)
    area = (0, top, right, bottom)
    center = (r3.LEFT + r3.SAFE_RIGHT) / 2
    x0 = round(center * (1 - scale))
    original = im.crop(area)
    ground = background().crop(area)
    channels = ImageChops.difference(original, ground).split()
    difference = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    foreground = difference.point(lambda value: 255 if value > 1 else 0)
    dimensions = (round(right * scale), BODY_BOTTOM - top)
    body = original.resize(dimensions, Image.Resampling.LANCZOS)
    mask = foreground.resize(dimensions, Image.Resampling.LANCZOS)
    im.paste(ground, area[:2])
    im.paste(body, (x0, top), mask)
    adjusted = set()
    for key in ('v3_layout', 'v4_badges'):
        for row in im.info.get(key, ()):
            if id(row) in adjusted or row.get('role') in BODY_ROLES or 'box' not in row:
                continue
            a, b, c, d = row['box']
            if b < top:
                continue
            row['box'] = [round(x0 + a * scale), round(top + (b - top) * scale),
                          round(x0 + c * scale), round(top + (d - top) * scale)]
            adjusted.add(id(row))
    if 'preview_body' in im.info:
        a, b, c, d = im.info['preview_body']
        im.info['preview_body'] = [round(x0 + a * scale), round(top + (b - top) * scale),
                                   round(x0 + c * scale), round(top + (d - top) * scale)]
    im.info['short_cast_body_scale'] = scale


@lru_cache(maxsize=256)
def caption_pages(chunks):
    import bubble_styles
    return tuple(''.join(rows) for chunk in chunks
                 for rows in bubble_styles.page_lines(chunk, CAPTION, size=48, vertical_inset=38,
                                                         margin=CAPTION_PAD+64))


def caption_at(ctx, elapsed):
    if not ctx.get('text') or ctx.get('hide_caption'):
        return ''
    pages = caption_pages(tuple(ctx.get('caption_units') or r3.caption_chunks(ctx['text'])))
    cursor = max(0, elapsed) / max(.1, ctx['duration']) * sum(map(len, pages))
    for page in pages:
        cursor -= len(page)
        if cursor < 0:
            return page
    return pages[-1] if pages else ''


def name_band(im, speaker):
    """台詞欄に、話し手の名前・色の線・頭の上への印を足す。12/30 本人「どっちが喋ってるかわかるようにする」。"""
    import characters
    import style_v2 as s2
    if speaker not in VOICE_COLORS:
        return
    x0, y0, x1, y1 = CAPTION
    color, tip = VOICE_COLORS[speaker], TAIL[speaker]
    im.paste((8, 12, 26), (x0, y0-NAME_BAND, x1, y0), Image.new('L', (x1-x0, NAME_BAND), 205))
    d = ImageDraw.Draw(im)
    d.rectangle((x1-9, y0-NAME_BAND, x1, y1), fill=color)
    d.text((x1-32, y0-NAME_BAND//2+8), characters.NAMES[speaker], font=s2.jp(26, 'Bold'), fill=color, anchor='rm')
    d.polygon([(tip-20, y1), (tip+20, y1), (tip+6, y1+30)], fill=(12, 17, 34))
    d.line([(tip-20, y1), (tip+6, y1+30), (tip+20, y1)], fill=color, width=3)
    im.info['caption_speaker'] = dict(who=speaker, tip=tip)


def caption(im, speaker, elapsed, alpha=1):
    import bubble_styles
    import short_common
    line = caption_at(r3._CAPTION, elapsed)
    # 重複の判定と記録は、字幕がまだ見えない（alpha 0）出始めにも行う（出始めだけ記録が抜けていた）。
    duplicate = bool(line) and short_common.duplicate_caption(im, line)
    if line and alpha > 0 and not duplicate:
        before = im.copy() if alpha < 1 else None
        bubble_styles.draw(im, speaker, line, style='slant', box=CAPTION, seconds=elapsed, pad=CAPTION_PAD)
        name_band(im, speaker)
        if before is not None:
            im.paste(Image.blend(before, im, alpha))
    return bool(line and alpha > 0)


_KANA = re.compile(r'[ァ-ヺー]+')


def _joined_dot(text, i):
    """「ラ・リーガ」「デ・ヨング」のように、前が2字以下のカタカナの「・」は名前の中なので折らない。"""
    before = _KANA.search(text[:i][::-1])
    after = _KANA.match(text, i + 1)
    if not (before and before.start() == 0 and after):
        return False
    return len(before.group()) <= 2


def _source_tokens(text):
    """出典の折り返し単位。媒体名の区切り「・」でも折り、英字の媒体名（Sportiva）を途中で切らない。"""
    out, cur, text = [], '', str(text)
    for i, c in enumerate(text):
        cur += c
        if c == '・' and _joined_dot(text, i):
            continue
        if c in '　、：・' or (c == ' ' and cur.strip()):
            out.append(cur)
            cur = ''
    if cur:
        out.append(cur)
    return out


def source(im, text, color):
    """音声・立ち絵・出典を画面のいちばん下に横1列で置く。入らない時だけ2列。"""
    if not text:
        return
    from PIL import ImageFilter
    draw = ImageDraw.Draw(im)
    text = str(text).replace('\n', '　')
    letters = ''.join(text.split())
    for size, lines in ((CREDIT_SIZE, 1), (18, 1), (18, 2)):
        rows, size = r3._lines(draw, text, size, r3.SAFE_RIGHT-r3.LEFT, lines, size, tokens=_source_tokens)
        if ''.join(''.join(rows).split()) == letters:
            break
    else:
        raise ValueError('出典が横2列に収まりません')
    step = size+3
    # 字の下の張り出しは字体で違う（Linux の Noto は手元より数px下がる）ので、実際の字の下端を測ってそろえる。
    ink = draw.textbbox((0, 0), rows[-1], font=r3.font(size))[3]
    top = CREDIT_BOTTOM-4-ink-step*(len(rows)-1)
    shade = Image.new('L', im.size, 0)
    ImageDraw.Draw(shade).rectangle((0, top-3, im.width, im.height), fill=200)
    im.paste((8, 13, 32), (0, 0), shade.filter(ImageFilter.GaussianBlur(3)))
    color = tuple(max(a, b) for a, b in zip(color[:3], (206, 213, 228)))
    for i, row in enumerate(rows):
        before = len(im.info.get('v3_layout', []))
        r3._text(draw, (r3.LEFT, top+i*step), row, font=r3.font(size), fill=color, role='source')
        for entry in im.info.get('v3_layout', [])[before:]:
            entry['floor_credit'] = True


def memo(im, rows, t, accent, white=(255, 255, 255)):
    """二人の左の「投稿者メモ」。本題に入らない短い補足を、手で折った2行までで置く（本人 12/24）。"""
    import style_v2 as s2
    probe = ImageDraw.Draw(im)
    room = MEMO[2]-MEMO[0]-40
    for size in (36, 34, 32, 30):
        body = s2.jp(size, 'Bold')
        text_wide = max(probe.textlength(row, font=body) for row in rows)
        if text_wide <= room:
            break
    if len(rows) > 2 or text_wide > room:
        raise ValueError('投稿者メモが二人の左に収まりません: '+'／'.join(rows))
    shown = s2.clamp((t-.5)/.35)
    if not shown:
        return
    label = s2.jp(22, 'Bold')
    lay = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    x, top = MEMO[:2]
    wide, high = max(round(text_wide), 180)+40, 54+46*len(rows)
    d.rounded_rectangle((x, top, x+wide, top+high), 14, fill=(8, 13, 32, 215))
    marks = [((x+20, top+10), '投稿者メモ', label, accent)]+[((x+20, top+42+46*i), row, body, white) for i, row in enumerate(rows)]
    for xy, text, font, fill in marks:
        d.text(xy, text, font=font, fill=tuple(fill)[:3]+(255,))
        r3.record_box(im, 'memo', d.textbbox(xy, text, font=font), text)
    lay.putalpha(lay.getchannel('A').point(lambda a: round(a*shown)))
    im.paste(lay, (0, 0), lay)


def finish_mlb(im, t, footer):
    import characters
    compact_body(im, lambda: r3.background(t, None))
    im.info['short_cast'] = True
    speaker, elapsed, line, clock = footer['presenter']
    ctx = r3._CAPTION
    characters.desk_busts(im, speaker, line, elapsed, clock, ctx['duration'], caption=ctx)
    if footer.get('source'):
        source(im, *footer['source'])
    # この配置では流れる帯を使わない。切替で前の帯が復活するのも防ぐ。
    r3.LAST_TICKER[0] = None
    if not im.info.get('v3_outro'):
        caption(im, speaker, elapsed)
    r3.progress(ImageDraw.Draw(im))
    return im


def closing(draw, looks=None):
    """締めの画面を描き、二人の胸上と出典を本編と同じ所に置く。draw は r3.outro を呼ぶだけの関数。"""
    import characters
    import cast_looks
    import review_render_v3 as r3
    footer = {}
    token = DEFERRED.set(footer)
    try:
        im = draw()
    finally:
        DEFERRED.reset(token)
    speaker, elapsed, line, clock = footer['presenter']
    characters.desk_busts(im, speaker, line, elapsed, clock, r3._CAPTION['duration'],
                          caption=dict(r3._CAPTION, looks={who: cast_looks.SHORT.get(name, name) for who, name in (looks or cast_looks.OUTRO).items()}))
    text, color = footer['source']
    text = text.removeprefix('音声: ').replace('　出典: ', ' / ')
    source(im, text+'　立ち絵: 坂本アヒル', color)
    im.info['short_cast'] = True     # 出典と胸上は本編と同じ所。点検もその位置で照らす。
    return im
