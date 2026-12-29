"""順位争いの縦の画面（12/23）。部品・切り替え・背景の試合は予告（soccer_preview_motion）と同じ物を使う。"""
import longform_v2 as v2
import longform_v2_week as week
import soccer_preview_motion as base
import style_v2 as s2
from soccer_preview_motion import L, R, SOFT, number, put, small
from soccer_results_motion import flag
from soccer_shots_motion import ruler


def ladder(ask, tell, v):
    """線の前後の順位表。線までの勝点は1コマ目から大きく出し、答えで主役と線の間を矢印が走る。"""
    tones = base.colors(v)
    d = ask.layer(0, 'fade', 0)
    put(ask, d, (L, 284), v['name'], 92, 560)
    small(ask, d, (R, 270), v['day'], 34, 290, s2.WHITE, 'rm')
    unit = '勝点の差は' if v['side'] == 'inside' else f"{v['label']}まで勝点"
    if v['diff']:
        wide = ruler().textlength(str(v['diff']), font=s2.num(210))
        number(ask, d, (R, 494), v['diff'], 210, anchor='rs')
        put(ask, d, (L, 428), unit, 72, R-L-wide-30)
    else:
        put(ask, d, (L, 428), f"{'すぐ下' if v['side'] == 'inside' else v['label']}と勝点が同じ", 88, R-L, s2.ACCENT)
    rows, top, bottom = v['rows'], 530, 972
    hero = next(i for i, r in enumerate(rows) if r['club'] == v['club'])
    edge = next(i for i, r in enumerate(rows) if r['club'] == v['border'])
    cut = next((i for i, r in enumerate(rows) if r['position'] > v['line']), len(rows))      # この行の上に線
    hole = (1 if hero > edge else len(rows)-1) if v['skipped'] else None                       # この行の上に「ほかN」
    gap, high = 34, (bottom-top-34*bool(v['skipped'])-46)/len(rows)
    middles, y = [], top
    for i, row in enumerate(rows):
        if i == cut:
            line = ask.layer(.1, 'wipe', .5)
            line.line((L, y+23, R, y+23), fill=s2.ACCENT, width=4)
            wide = line.textlength(v['label'], font=s2.jp(30))+36
            line.rounded_rectangle((L, y+2, L+wide, y+44), 21, fill=s2.ACCENT)
            put(ask, line, (L+wide/2, y+22), v['label'], 30, 300, v2.NAVY, anchor='mm', minimum=30)
            y += 46
        if i == hole:
            small(ask, ask.layer(.1, 'fade', .3), ((L+R)/2, y+gap/2), f"ほか{v['skipped']}クラブ", 30, 300, anchor='mm')
            y += gap
        mine = i == hero
        d = ask.layer(0, 'fade', 0)
        box = (L, round(y+3), R-86, round(y+high-3))
        if mine:
            week.glass(d, box)
            week.tint(d, box, tones[v['hero']], 'left', .95)
        middle = y+high/2
        put(ask, d, (L+100, middle), f"{row['position']}位", 50, 90, s2.ACCENT if mine else s2.WHITE, anchor='rm')
        x = flag(d, L+112, middle, row['club'], 46)
        put(ask, d, (x, middle), row['club'], 54, R-86-106-x, s2.WHITE if mine or i == edge else SOFT, minimum=34)
        number(ask, d, (R-106, middle+22), row['points'], 62, s2.ACCENT if mine else s2.WHITE, 'rs')
        middles.append(middle)
        y += high
    start, end = middles[hero], middles[edge]
    way = 1 if end > start else -1

    def arrow(d, u):
        at = start+(end-start)*s2.ease_out(u)
        x = R-42
        d.line((x, start, x, at-way*18), fill=s2.ACCENT, width=12)
        d.ellipse((x-14, start-14, x+14, start+14), fill=s2.ACCENT)
        d.polygon([(x-26, at-way*26), (x+26, at-way*26), (x, at+way*8)], fill=s2.ACCENT)
    tell.live(.9, 1.1, arrow)


MONTHS = 1.7


def path(ask, tell, v):
    """月末の順位を結ぶ線。上ほど上位。"""
    points, count = v['path'], v['clubs']
    x0, x1, y0, y1 = 150, R-60, 420, 880
    d = ask.layer(0, 'fade', .2)
    x = flag(d, L, 290, v['club'], 62)
    put(ask, d, (x, 290), v['club'], 84, R-x)

    def at(i, rank):
        return x0+(x1-x0)*i/(len(points)-1), y0+(y1-y0)*(rank-1)/(count-1)
    for rank in (1, count//2, count):
        y = at(0, rank)[1]
        d.line((x0-20, y, R, y), fill=(255, 255, 255, 44), width=2)
        small(ask, d, (x0-34, y), f'{rank}位', 32, 90, anchor='rm')
    for i, p in enumerate(points):
        small(ask, d, (at(i, 1)[0], 944), f"{p['month']}月末" if p['month'] else '今', 38 if len(points) < 6 else 32, 160, s2.WHITE, 'mm')

    def draw(d, u):
        pos = s2.ease_out(u)*(len(points)-1)
        i = min(int(pos), len(points)-2)
        now = [at(k, points[k]['rank']) for k in range(i+1)]
        a, b = at(i, points[i]['rank']), at(i+1, points[i+1]['rank'])
        now.append((a[0]+(b[0]-a[0])*(pos-i), a[1]+(b[1]-a[1])*(pos-i)))
        d.polygon(now+[(now[-1][0], y1+16), (now[0][0], y1+16)], fill=(255, 255, 255, 26))
        d.line(now, fill=s2.WHITE, width=9, joint='curve')
        for k in range(i+1 if u < 1 else len(points)):
            x, y = at(k, points[k]['rank'])
            tone = s2.ACCENT if points[k]['month'] is None or points[k]['month'] == v['mark'] else s2.WHITE
            d.ellipse((x-15, y-15, x+15, y+15), fill=tone, outline=v2.NAVY, width=4)
    tell.live(.15, MONTHS, draw)
    for i, p in enumerate(points):
        x, y = at(i, p['rank'])
        big = p['month'] is None or p['month'] == v['mark']
        size = 92 if big else 60
        d = tell.layer(.15+MONTHS*(1-(1-i/(len(points)-1))**.4), 'fade', .18)
        under = y-34-size*.8 < 350
        number(tell, d, (x, y+34+size*.75 if under else y-30), p['rank'], size, s2.ACCENT if big else s2.WHITE, 'ms')


def coming(ask, tell, v):
    """次の試合。日付と相手、勝った時の勝点。"""
    tones = base.colors(v)
    for i, side in enumerate(('home', 'away')):
        box = (L, 256+i*156, R, 256+i*156+138)
        d = ask.layer(.05+.1*i, 'up', .42)
        week.glass(d, box)
        week.tint(d, box, tones[side], 'left', .95)
        x = flag(d, L+36, box[1]+69, v['teams'][side], 60)
        put(ask, d, (x, box[1]+69), v['teams'][side], 72, R-x-(190 if i else 30))
    put(tell, tell.layer(.2, 'mask', .4), (R-36, 256+156+69), f"{v['position']}位", 64, 160, s2.ACCENT, anchor='rm')
    d = ask.layer(.2, 'fade', .3)
    small(ask, d, (L, 640), f"{'' if v.get('cup') else 'リーグ戦の'}次の試合　{v['where']}", 42, R-L, s2.WHITE)
    if v.get('time'):
        small(ask, d, (R, 640), '日本時間', 42, 200, s2.WHITE, 'rm')
    d, x = tell.layer(.35, 'mask', .5), L-4
    for value, unit in ((v['month'], '月'), (v['day'], '日')):
        x += number(tell, d, (x, 850), value, 210)+10
        x += put(tell, d, (x, 844), unit, 84, 100, anchor='ls')+22
    if v.get('time'):
        put(tell, d, (R, 844), v['time'], 100, R-x-10, s2.ACCENT, anchor='rs')
    d = tell.layer(2.6, 'up', .4)
    d.rounded_rectangle((L, 882, R, 966), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 923), f"勝てば勝点{v['win']}", 56, R-L-60, v2.NAVY, anchor='mm')


def neighbors(ask, tell, v):
    """同じリーグの、ほかの日本人選手のチーム。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 272), '日本人選手のいるチームの順位', 42, R-L, s2.WHITE)
    rows, top, bottom = v['rows'], 316, 968
    high = min(240, (bottom-top)/len(rows))
    for i, row in enumerate(rows):
        y = top+i*high
        d = ask.layer(.05*i, 'fade', .2)
        d.line((L, y, R, y), fill=(255, 255, 255, 50), width=2)
        x = flag(d, L, y+high*.33, row['club'], 50)
        put(ask, d, (x, y+high*.33), row['club'], 60, R-200-x, s2.ACCENT if row['mine'] else s2.WHITE, minimum=36)
        small(ask, d, (L, y+high*.74), row['names']+('（離脱中）' if row['out'] else ''), 42, R-200-L)
        d = tell.layer(.2+.25*i, 'mask', .4)
        unit = put(tell, d, (R, y+high/2+34), '位', 48, 60, anchor='rs')
        number(tell, d, (R-unit-8, y+high/2+38), row['position'], 110, s2.ACCENT if row['mine'] else s2.WHITE, 'rs')


def forecast(ask, tell, v):
    """予想の呼びかけ。"""
    tones = base.colors(v)
    d = ask.layer(0, 'mask', .45)
    x = flag(d, L, 300, v['teams']['home'], 66)
    put(ask, d, (x, 300), v['teams']['home'], 80, R-x)
    put(ask, ask.layer(.05, 'mask', .45), (L, 408), v['guess'].removeprefix(v['teams']['home']+'は'), 84, R-L)
    for i, word in enumerate(v['options']):
        box = (L, 494+i*180, R, 494+i*180+160)
        d = ask.layer(.15+.1*i, 'up', .4)
        week.glass(d, box)
        week.tint(d, box, tones[v['hero']] if i == 0 else (110, 120, 150), 'left', .95)
        put(ask, d, (L+48, box[1]+80), word, 88, R-L-96)
    d = tell.layer(.5, 'up', .4)
    d.rounded_rectangle((L, 884, R, 962), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 923), '予想をコメントで教えてください', 46, R-L-60, v2.NAVY, anchor='mm')


base.SCENES.update(ladder=ladder, path=path, coming=coming, neighbors=neighbors, forecast=forecast)
base.CUES.update(ladder=[(.9, 'rise', 'a', -9), (1.9, 'stop', 'a', -6)], path=[(.15, 'rise', 'a', -10), (1.75, 'stop', 'a', -6)],
                 coming=[(.35, 'impact', 'a', -10), (2.6, 'pop', 'a', -8)],
                 neighbors=lambda v: [(.2+.25*i, 'pop', 'a', -12) for i in range(len(v['rows']))], forecast=[(.5, 'pop', 'a', -8)])
frame = base.frame
track_cues = base.track_cues
