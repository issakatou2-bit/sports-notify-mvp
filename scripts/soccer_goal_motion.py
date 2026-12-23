"""ゴール速報の縦の画面。部品・切り替え・光は予告（soccer_preview_motion）と朝の結果（soccer_results_motion）と同じ物を使う。

冒頭は板を置かない。背景の後ろ姿の背番号（match_ground）が、大きな数字の下に見えるようにするため。
"""
import longform_v2 as v2
import longform_v2_week as week
import soccer_preview_motion as base
import soccer_results_motion as results
import style_v2 as s2
from soccer_preview_motion import L, R, SOFT, number, put, rival, small
from soccer_shots_motion import FAINT, ruler


def moment(ask, tell, v):
    """この試合だけの意味を1つの数字で。名前と数字は1コマ目から見せる。"""
    d = ask.layer(0, 'fade', 0)
    club = v['teams'][v['hero']]
    x = results.flag(d, L, 268, club, 52)
    small(ask, d, (x, 268), club, 44, R-x, s2.WHITE)
    put(ask, d, (L, 366), v['name'], 124, R-L)
    if v['lead']:
        small(ask, d, (L, 462), v['lead'], 46, R-L, s2.WHITE)
    end = 690 if v['lead'] else 654
    wide = number(ask, d, (L-6, end), v['big'], 230)
    upper, lower = v['unit']
    x = L+wide+20
    if upper:
        put(ask, d, (x, end-138), upper, 64, R-x)
    put(ask, d, (x, end-4), lower, 104, R-x, anchor='ls')
    step = (R-L)/len(v['facts'])
    for i, (label, value) in enumerate(v['facts']):
        d = tell.layer(.9+.5*i, 'mask', .45)
        x = L+i*step
        d.rounded_rectangle((x, 782, x+8, 906), 4, fill=s2.ACCENT)
        small(tell, d, (x+28, 804), label, 42, step-56, s2.WHITE)
        put(tell, d, (x+28, 872), value, 68, step-56)
    small(tell, tell.layer(.9, 'fade', .3), (L, 952), f"{v['teams'][rival(v)]}戦", 40, R-L, s2.WHITE)


def flow(ask, tell, v):
    """試合の時計。得点の所で点とスコアが入る。相手の退場は赤い札で示す。"""
    results.flow(ask, tell, v)
    x0, x1 = L+118, R-8
    for red in v['reds']:
        p = results.when(red['minute'], results.full(v))
        x = x0+(x1-x0)*p
        d = tell.layer(results.HOLD+results.RUN*p, 'fade', .16)
        d.rounded_rectangle((x-10, 590, x+10, 622), 4, fill=(226, 48, 48), outline=s2.WHITE, width=2)      # 線の上（得点の数字は線の上下）


def pair(ask, tell, v):
    """同じ試合で決めた2人。交代で代わった2人なら、間にその時刻。"""
    tone = base.colors(v)[v['hero']]
    small(ask, ask.layer(0, 'fade', .2), (L, 278), v['head'], 48, R-L, s2.WHITE)
    high = 236 if v['swap'] else 290
    for i, row in enumerate(v['rows']):
        top = 330+i*(high+(140 if v['swap'] else 28))
        st, at = (ask, .05) if i else (tell, .1)
        d = st.layer(at, 'up', .42)
        box = (L, top, R, top+high)
        week.glass(d, box)
        week.tint(d, box, tone, 'left', .95)
        put(st, d, (L+44, top+high*.33), row['name'], 92, R-L-88)
        d = tell.layer(.5+1.6*i, 'mask', .45)
        put(tell, d, (L+44, top+high*.75), row['done'], 60, R-L-88, s2.ACCENT)
    if v['swap']:
        d = tell.layer(1.4, 'mask', .45)
        middle = 330+high+70
        d.polygon([(L+60, middle-26), (L+112, middle-26), (L+86, middle+26)], fill=s2.ACCENT)
        put(tell, d, (L+140, middle), f"{v['swap']}分に交代", 60, R-L-140)


def season(ask, tell, v):
    """今季の歩み。棒1本が1試合で、高さが出場した時間。決めた試合だけ光る。"""
    small(ask, ask.layer(0, 'fade', 0), (L, 278), f"{v['name']}　今季のリーグ戦", 48, R-L, s2.WHITE)
    games = v['games']
    top, bottom, gap = 670, 884, 10 if len(games) <= 20 else 5
    step = min(120, (R-L+gap)/len(games))
    ask.layer(0, 'fade', .2).line((L, bottom+3, R, bottom+3), fill=(255, 255, 255, 110), width=3)

    def box(i, grow=1.0):
        high = max(10, (bottom-top)*min(90, games[i]['minutes'])/90)*grow
        return L+i*step, bottom-high, L+(i+1)*step-gap, bottom

    def bars(d, u):
        for i in range(len(games)):
            e = s2.ease_out(s2.clamp(u*2-i/len(games)))
            if e:
                d.rounded_rectangle(box(i, e), 6, fill=FAINT)
    ask.live(.1, .9, bars)
    for i, game in enumerate(games):
        if game['count']:
            d = tell.layer(.5+1.2*(i+1)/len(games), 'fade', .16)
            x0, y0, x1, y1 = box(i)
            d.rounded_rectangle((x0, y0, x1, y1), 6, fill=s2.ACCENT)
            for k in range(game['count']):
                x, y, r = (x0+x1)/2, y0-24-k*32, 12
                d.ellipse((x-r, y-r, x+r, y+r), fill=s2.WHITE)
    small(ask, ask.layer(.1, 'fade', .3), (L, 936), '棒の高さは出場時間　光っているのが決めた試合' if v['goal'] else '棒の高さは出場時間　光っているのがアシストした試合', 34, R-L)
    size, total = s2.num(230), sum(g['count'] for g in games)

    def count(d, u):
        lit = sum(g['count'] for i, g in enumerate(games) if u*1.7 >= .5+1.2*(i+1)/len(games))
        d.text((L-6, 556), str(total if u >= 1 else lit), font=size, fill=s2.ACCENT, anchor='ls')
    tell.live(0, 1.7, count)
    tell.note(ruler(), (L-6, 556), total, size, 'ls', 'national_fact')
    x = L-6+ruler().textlength(str(total), font=size)+18
    put(tell, tell.layer(0, 'mask', .45), (x, 550), v['unit'], 76, 590-x, anchor='ls')
    for i, (label, value) in enumerate(v['rows']):
        d = tell.layer(.3+.4*i, 'mask', .45)
        y = 366+i*80
        wide = put(tell, d, (R, y), value, 60, 210, anchor='rm')
        small(tell, d, (R-wide-18, y), label, 40, 320-wide, s2.WHITE, 'rm')


def shots(ask, tell, v):
    """両チームのシュート。丸1つが1本で、光っているのが枠に飛んだ分。"""
    for i, side in enumerate((v['hero'], rival(v))):
        top = 256+i*346
        d = ask.layer(.05*i, 'fade', .2)
        x = results.flag(d, L, top+34, v['teams'][side], 60)
        put(ask, d, (x, top+34), v['teams'][side], 68, R-250-x)
        d = tell.layer(.2+.9*i, 'mask', .45)
        unit = put(tell, d, (R, top+62), '本', 56, 60, anchor='rs')
        number(tell, d, (R-unit-10, top+66), v['shots'][side], 104, s2.WHITE, 'rs')
        total, lit = v['shots'][side], v['on_target'][side]
        across = max(10, -(-total//2))
        cell = (R-L+12)/across
        size = min(74, cell-12)

        def field(d, u, top=top, total=total, lit=lit, across=across, cell=cell, size=size):
            shown, on = s2.clamp(u/.5)*total, s2.clamp((u-.5)/.5)*lit
            for k in range(total):
                if k < shown:
                    x, y = L+(k % across)*cell, top+104+(k//across)*(size+10)
                    d.ellipse((x, y, x+size, y+size), fill=s2.ACCENT if k < on else FAINT)
        tell.live(.2+.9*i, 1.6, field)
        under = top+104+-(-total//across)*(size+10)+28
        put(tell, tell.layer(1.4+.9*i, 'mask', .45), (L, under), f'枠内 {lit}本', 48, R-L, s2.ACCENT)


def final(ask, tell, v):
    """試合結果と、主役の一行。"""
    tones = base.colors(v)
    best = max(v['score'].values())
    for i, side in enumerate(('home', 'away')):
        y = 256+i*216
        box = (L, y, R, y+196)
        d = ask.layer(.05+.08*i, 'up', .42)
        week.glass(d, box)
        week.tint(d, box, tones[side], 'left', .95)
        put(ask, d, (L+44, y+98), v['teams'][side], 80, 560)
        won = v['score'][side] == best and len(set(v['score'].values())) == 2
        number(ask, d, (R-104, y+162), v['score'][side], 176, s2.ACCENT if won else s2.WHITE, 'ms')
    put(tell, tell.layer(.15, 'mask', .45), (L, 748), v['name'], 92, R-L)
    put(tell, tell.layer(.35, 'mask', .45), (L, 836), v['done'], 60, R-L, s2.ACCENT)
    d = tell.layer(.9, 'up', .4)
    d.rounded_rectangle((L, 890, R, 964), 37, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 926), '日本人選手のゴールはすぐ速報', 46, R-L-60, v2.NAVY, anchor='mm')


base.SCENES.update(moment=moment, goal_flow=flow, pair=pair, season=season, team_shots=shots, final=final)
base.CUES.update(moment=lambda v: [(.9+.5*i, 'pop', 'a', -8) for i in range(len(v['facts']))], goal_flow=results.ticks,
                 pair=lambda v: [(.5, 'pop', 'a', -8), (2.1, 'pop', 'a', -6)],
                 season=lambda v: [(round(.5+1.2*(i+1)/len(v['games']), 2), 'pop', 'a', -9) for i, g in enumerate(v['games']) if g['count']],
                 team_shots=[(.2, 'rise', 'a', -12), (1.1, 'rise', 'a', -12)], final=[(.35, 'pop', 'a', -8)])
frame = base.frame
track_cues = base.track_cues
