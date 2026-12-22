"""朝の結果（昨夜の日本人選手まとめ）の縦の画面。部品・切り替え・光は予告（soccer_preview_motion）と同じ物を使う。"""
import longform_v2 as v2
import longform_v2_week as week
import soccer_preview_motion as base
import style_v2 as s2
from soccer_preview_motion import L, MARK, R, RED, SOFT, number, put, small
from soccer_shots_motion import FAINT, ruler


def flag(d, x, middle, name, h):
    """旗を描いて、次の字の左端を返す。表に無いクラブは字を左へ詰める。"""
    return week.flag(d, x, middle-h/2, name, h)[2]+22 if week.flag_club(name) else x


def night(ask, tell, v):
    """得点・アシストした選手と、出場した人数。名前と数字は1コマ目から見せる。"""
    tones = base.colors(v)
    d = ask.layer(0, 'fade', 0)
    small(ask, d, (L, 266), v['day'], 44, R-L, s2.WHITE)
    rows = v['rows']
    height = {1: 520, 2: 250, 3: 160}[len(rows)]
    for i, row in enumerate(rows):
        top = 306+i*(height+20)
        box = (L, top, R, top+height)
        week.glass(d, box)
        week.tint(d, box, tones[v['hero']] if row['club'] == v['teams'][v['hero']] else week.club_color(row['club']), 'left', .9)
        found = [(row[k], unit) for k, unit in (('goals', '得点'), ('assists', 'アシスト')) if row[k]]
        if len(rows) == 1:
            x = flag(d, L+44, top+76, row['club'], 60)
            small(ask, d, (x, top+76), row['club'], 46, 560, s2.WHITE)
            put(ask, d, (L+44, top+188), row['name'], 128, R-L-88)
            step = (R-L-88)/len(found)
            for k, (value, unit) in enumerate(found):
                size, end = 224, top+height-44
                wide = number(ask, d, (L+38+k*step, end), value, size)
                put(ask, d, (L+38+k*step+wide+18, end-6), unit, 100 if len(found) == 1 else 62, step-wide-40, anchor='ls')
            continue
        middle = top+height/2
        x = flag(d, L+36, middle, row['club'], 62 if len(rows) == 2 else 52)
        put(ask, d, (x, middle), row['name'], 88 if len(rows) == 2 else 72, R-(330 if len(found) == 1 else 470)-x)
        right = R-36
        for value, unit in reversed(found):
            size = 60 if len(rows) == 2 and len(found) == 1 else 40
            right -= put(ask, d, (right, middle+height*.24), unit, size, 200, anchor='rs')+10
            right -= number(ask, d, (right, middle+height*.27), value, round(height*.72), anchor='rs')+22
    ask.layer(.1, 'fade', .3).line((L, 846, R, 846), fill=(255, 255, 255, 56), width=2)
    put(ask, ask.layer(.1, 'mask', .45), (L, 910), '出場した日本人選手', 60, 580)
    d = tell.layer(.15, 'mask', .5)
    unit = put(tell, d, (R, 946), '人', 64, 80, anchor='rs')
    number(tell, d, (R-unit-12, 950), v['count'], 116, s2.ACCENT, 'rs')


RUN, HOLD = 2.2, .3                     # 試合の時計が端まで動く長さと、動き出すまでの間


def full(v):
    return 120 if any(int(g['minute'].split('+')[0]) > 90 for g in v['goals']) else 90


def when(minute, end):
    """時計の位置（0〜1）。終わりの追加時間には少しだけ幅を取る。"""
    base_, _, extra = str(minute).partition('+')
    return (int(base_)+min(4, int(extra or 0)*.8))/(end+4)


def flow(ask, tell, v):
    """試合の時計が左から右へ動き、得点の所で点とスコアが入る。上がホーム、下がアウェイ。"""
    goals, end = v['goals'], full(v)
    axis, x0, x1 = 606, L+118, R-8
    at = [when(g['minute'], end) for g in goals]
    d = ask.layer(0, 'fade', .2)
    for i, side in enumerate(('home', 'away')):
        y = 290+i*104
        x = flag(d, L, y, v['teams'][side], 60)
        put(ask, d, (x, y), v['teams'][side], 72, R-170-x)
        week.flag(d, L, axis-60 if i == 0 else axis+16, v['teams'][side], 44)
    d = ask.layer(.15, 'wipe', .5)
    d.rounded_rectangle((x0, axis-5, x1, axis+5), 5, fill=(255, 255, 255, 70))
    half = x0+(x1-x0)*47/(end+4)
    d.line((half, axis-20, half, axis+20), fill=(255, 255, 255, 120), width=3)

    def clock(d, u):
        pos = s2.clamp((u*(RUN+HOLD)-HOLD)/RUN)
        d.rounded_rectangle((x0, axis-5, x0+max(10, (x1-x0)*pos), axis+5), 5, fill=s2.WHITE)
        if pos < 1:
            x = x0+(x1-x0)*pos
            d.ellipse((x-13, axis-13, x+13, axis+13), fill=s2.WHITE)
        for i, side in enumerate(('home', 'away')):
            count = sum(g['side'] == side and p <= pos for g, p in zip(goals, at))
            d.text((R, 324+i*104), str(count), font=s2.num(112), fill=s2.WHITE, anchor='rs')
    tell.live(0, RUN+HOLD, clock)
    for i, side in enumerate(('home', 'away')):
        tell.note(ruler(), (R, 324+i*104), v['score'][side], s2.num(112), 'rs', 'national_fact')
    lanes = dict(home=[], away=[])
    for goal, p in zip(goals, at):
        x, color = x0+(x1-x0)*p, s2.ACCENT if goal['japanese'] else s2.WHITE
        d = tell.layer(HOLD+RUN*p, 'fade', .16)
        r = 17 if goal['japanese'] else 12
        d.ellipse((x-r, axis-r, x+r, axis+r), fill=color, outline=v2.NAVY, width=3)
        wide = d.textlength(goal['minute'], font=s2.num(42))
        middle, used = min(x, R-4-wide/2), lanes[goal['side']]
        lane = next((k for k, right in enumerate(used) if right < middle-wide/2-10), len(used))     # 近い時刻は外側の段へ
        used[lane:lane+1] = [middle+wide/2]
        number(tell, d, (middle, axis-30-lane*38 if goal['side'] == 'home' else axis+62+lane*38), goal['minute'], 42, color, 'ms')
    rows = v['events']
    top, bottom = 748, 968
    size = {1: 92, 2: 72, 3: 56}[len(rows)]
    left = max(ruler().textlength(e['minute'], font=s2.num(round(size*1.05))) for e in rows)+round(size*.6)+28     # 名前の左端をそろえる
    for i, event in enumerate(rows):
        y = top+(bottom-top)/len(rows)*(i+.5)
        d = tell.layer(HOLD+RUN*when(event['minute'], end), 'mask', .45)
        if len(rows) == 1:
            put(tell, d, (L, y-46), event['name'], 104, R-L)
            wide = number(tell, d, (L, y+92), event['minute'], 96)
            put(tell, d, (L+wide+10, y+88), '分', 56, 60, anchor='ls')
            put(tell, d, (L+wide+92, y+88), event['label'], 76, R-L-wide-92, s2.ACCENT, anchor='ls')
            continue
        wide = number(tell, d, (L, y+size*.36), event['minute'], round(size*1.05))
        put(tell, d, (L+wide+6, y+size*.34), '分', round(size*.6), 60, anchor='ls', minimum=30)
        put(tell, d, (L+left, y), event['name'], size, 290)
        put(tell, d, (R, y), event['label'], round(size*.86), R-L-left-306, s2.ACCENT, anchor='rm', minimum=30)


def balls(st, at, dur, total, lit, top):
    """1本を1つの丸で並べ、数えた分だけ光らせる。"""
    size = min(118, (R-L-16*(total-1))/total) if total <= 8 else 60
    across = min(total, int((R-L+16)//(size+16)))

    def field(d, u):
        shown, on = s2.clamp(u/.5)*total, s2.clamp((u-.5)/.5)*lit
        for k in range(total):
            if k >= shown:
                break
            x, y = L+(k % across)*(size+16), top+(k//across)*(size+10)
            d.ellipse((x, y, x+size, y+size), fill=s2.ACCENT if k < on else FAINT)
    st.live(at, dur, field)


def hero(ask, tell, v, value, unit):
    d = ask.layer(0, 'fade', .2)
    x = flag(d, L, 280, v['club'], 58)
    small(ask, d, (x, 280), v['club'], 46, 600, s2.WHITE)
    put(ask, ask.layer(.05, 'mask', .45), (L, 376), v['name'], 112, R-L)
    f = s2.num(250)

    def count(d, u):
        d.text((L-6, 684), str(round(value*s2.ease_out(u))), font=f, fill=s2.ACCENT, anchor='ls')
    tell.live(.2, .7, count)
    tell.note(ruler(), (L-6, 684), value, f, 'ls', 'national_fact')
    wide = ruler().textlength(str(value), font=f)
    put(tell, tell.layer(.3, 'mask', .45), (L+wide+18, 678), unit, 84, R-L-wide-18, anchor='ls')


def tries(ask, tell, v):
    """シュートの多かった選手。光っている丸が枠に飛んだ分。"""
    hero(ask, tell, v, v['shots'], '本のシュート')
    if v['team']:
        small(tell, tell.layer(.8, 'fade', .3), (R, 732), f"チーム全体では{v['team']}本", 40, 500, s2.WHITE, 'rm')
    balls(tell, 1.2, 2.2, v['shots'], v['on_target'], 768)
    put(tell, tell.layer(3.0, 'mask', .45), (L, 940), f"枠に飛んだのは{v['on_target']}本", 56, R-L, s2.ACCENT)


def saves(ask, tell, v):
    """キーパー。丸1つが止めたシュート1本。"""
    hero(ask, tell, v, v['saves'], '本を止めた')
    balls(tell, 1.0, 1.8, v['saves'], v['saves'], 768)
    clean = not v['conceded']
    put(tell, tell.layer(2.6, 'mask', .45), (L, 940), '無失点' if clean else f"失点は{v['conceded']}", 64, R-L, s2.ACCENT if clean else s2.WHITE)


def people(ask, tell, v):
    """出場した選手。クラブの旗・本人の記録・チームの勝ち負け。"""
    rows = v['rows']
    top, bottom = 250, 972-(44 if v['more'] else 0)
    high = min(170, (bottom-top)/len(rows))
    size = min(66, round(high*.6))
    for i, row in enumerate(rows):
        y = top+high*(i+.5)
        d = ask.layer(.04*i, 'fade', .2)
        if i:
            d.line((L, y-high/2, R, y-high/2), fill=(255, 255, 255, 36), width=2)
        ink = s2.ACCENT if row['star'] else s2.WHITE
        flag(d, L, y, row['club'], round(size*.86))
        back = tell.layer(.15+.22*i, 'fade', .22)
        wide = small(tell, back, (660, y), row['note'], 40, 234, ink, 'rm')
        x = L+round(size*.86*1.9)+22
        put(ask, d, (x, y), row['name'], size, min(300, 660-wide-16-x), ink, minimum=34)
        d = back
        word, fill, tone = MARK[row['mark']]
        x, r = 722, size*.52
        d.ellipse((x-r, y-r, x+r, y+r), fill=fill, outline=RED if row['mark'] == 'L' else None, width=3)
        put(tell, d, (x, y-1), word, round(size*.62), r*2, tone, anchor='mm', minimum=24)
        number(tell, d, (R, y+size*.42), row['score'], round(size*1.25), s2.WHITE, 'rs')
    if v['more']:
        small(tell, tell.layer(1.6, 'fade', .3), (L, 950), f"ほか{v['more']}人が出場", 36, R-L)


def vote(ask, tell, v):
    """コメントの呼びかけ。候補の名前を並べる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 296), '昨夜いちばん良かったのは？', 72, R-L)
    names = v['names']
    high = min(136, 500/len(names))
    for i, name in enumerate(names):
        y = 366+i*high
        d = ask.layer(.1+.08*i, 'up', .4)
        week.glass(d, (L, y, R, y+high-16))
        put(ask, d, (L+40, y+(high-16)/2), name, 70, R-L-80)
    d = tell.layer(.5, 'up', .4)
    d.rounded_rectangle((L, 884, R, 962), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 923), 'コメントで教えてください', 48, R-L-60, v2.NAVY, anchor='mm')


def ticks(v):
    """得点が入る時だけ小さな音。日本人選手の得点は少し大きくする。"""
    return [(round(HOLD+RUN*when(g['minute'], full(v)), 2), 'pop', 'a', -5 if g['japanese'] else -13) for g in v['goals']]


base.SCENES.update(night=night, flow=flow, tries=tries, saves=saves, people=people, vote=vote)
base.CUES.update(night=[(.2, 'pop', 'a', -6)], flow=ticks, tries=[(.25, 'rise', 'a', -10), (2.4, 'pop', 'a', -8)],
                 saves=[(.25, 'rise', 'a', -10), (2.0, 'pop', 'a', -8)],
                 people=[(.15+.22*i, 'pop', 'a', -13) for i in range(4)], vote=[(.5, 'pop', 'a', -8)])
frame = base.frame
track_cues = base.track_cues
