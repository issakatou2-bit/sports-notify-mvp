"""長編の右上に出す「情報源」の札（12/30 本人「情報を出すときに情報源を空きスペースにポップさせると、信頼感が高そう」）。

- 記事の題・媒体・日付だけを、元のページどおりに出す。記事の写真は通信社などの物なので載せない。
- その話をしている台詞の間だけ出す。場面の切り替わりの重ねで、出入りはなめらかになる。
"""
from functools import lru_cache

from PIL import Image, ImageDraw

import style_v2 as s2

X0, X1, TOP, BOTTOM = 1476, 1886, 104, 552      # 章の札の下から、めたんの頭の上まで
GAP, RISE = 16, .35
INK, SOFT, SITE, PAPER = (14, 22, 44), (90, 100, 124), (0, 87, 184), (246, 248, 252)
KEYS = {'line', 'site', 'date', 'title', 'url', 'note'}


def attach(segments, articles):
    """台詞の一部（line）で、札を出す台詞を1つに決めて meta.source に付ける。"""
    for a in articles:
        if not set(a) <= KEYS or any(not str(a.get(k) or '').strip() for k in KEYS-{'note'}) or not a['url'].startswith('https://'):
            raise ValueError('情報源の項目 '+str(a.get('title')))
        hits = [s for s in segments if a['line'] in s['text']]
        if len(hits) != 1 or 'source' in hits[0].setdefault('meta', {}):
            raise ValueError(f"情報源の台詞が1つに決まらない {a['line']} {len(hits)}")
        hits[0]['meta']['source'] = {k: a[k] for k in ('site', 'date', 'title', 'note') if a.get(k)}
    return segments


def credits(articles):
    """説明欄に載せる、元の記事のリンク。"""
    return ['参考：', *(f"{a['site']}「{a['title']}」{a['url']}" for a in articles)] if articles else []


@lru_cache(maxsize=8)
def _card(site, date, title, note, top):
    import caption_breaks
    import longform_v2 as v2
    import longform_v2_week as week
    probe, width = ImageDraw.Draw(Image.new('RGB', (8, 8))), X1-X0-52
    for size in range(30, 23, -1):
        f = s2.jp(size, 'Bold')
        rows = [r for r in caption_breaks.wrap(title, lambda v: probe.textlength(v, font=f), width, splitter=week.short_phrases) if r]
        step = round(size*1.36)
        height = 96+step*len(rows)+(34 if note else 0)+16
        if top+height <= BOTTOM and all(probe.textlength(r, font=f) <= width for r in rows):
            break
    else:
        raise ValueError('情報源の札が入りません: '+title)
    im = Image.new('RGBA', (X1-X0, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, X1-X0-1, height-1), 16, fill=PAPER, outline=s2.ACCENT, width=4)
    week.pill(d, 24, 38, '情報源', 22)
    d.text((X1-X0-24, 38), date, font=s2.jp(24, 'Bold'), fill=SOFT, anchor='rm')
    d.text((26, 76), site, font=v2.fit(d, site, 25, width, 'Black', 18)[0], fill=SITE, anchor='lm')
    for i, row in enumerate(rows):
        d.text((26, 96+step*(i+.5)), row, font=f, fill=INK, anchor='lm')
    if note:
        d.text((26, height-30), note, font=s2.jp(23, 'Medium'), fill=SOFT, anchor='lm')
    return im


def paint(im, seg, t, top=TOP):
    """im の右上へ貼る。長い台詞の2画面目からは、動かさず置いたまま。"""
    a = (seg.get('meta') or {}).get('source')
    if not a:
        return None
    card = _card(a['site'], a['date'], a['title'], a.get('note', ''), top)
    lines = seg.get('_lines')
    first = not lines or str(seg['text']).startswith(''.join(lines[0])[:4])
    u = s2.ease_out(s2.clamp(t/RISE)) if first else 1
    if u < 1:
        card = card.copy()
        card.putalpha(card.getchannel('A').point(lambda p: round(p*u)))
    y = top+round((1-u)*26)
    im.paste(card, (X0, y), card)
    return X0, y, X1, y+card.height
