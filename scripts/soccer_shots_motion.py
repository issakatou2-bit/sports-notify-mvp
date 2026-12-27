"""シュートの分析の縦の画面。部品・切り替え・光は予告（soccer_preview_motion）と同じ物を使う。"""
from PIL import Image, ImageDraw

import longform_v2_week as week
import soccer_preview_motion as base
import style_v2 as s2
from soccer_preview_motion import H, L, R, SOFT, W, number, put, small

DIM = (150, 162, 188)
RED = base.RED
FAINT = (255, 255, 255, 64)


def ruler():
    return ImageDraw.Draw(Image.new('RGBA', (W, H)))


def hero(ask, v, name, how):
    """選手名と、割合の大きな数字。数字の右端を返す。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 306), v['name'], 120, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 292), name, 56, 300, s2.WHITE, 'rm')
    small(ask, ask.layer(0, 'fade', 0), (R, 346), how, 34, 300, SOFT, 'rm')
    size = s2.num(270)
    form = '.0f' if v['rate'] == round(v['rate']) else '.1f'
    final = format(v['rate'], form)

    def draw(d, u):
        wide = d.textlength(final, font=size)
        s2.settle(d, (L-6, 640), final, size, u)
        d.text((L+wide+14, 638), '%', font=s2.num(130), fill=s2.WHITE, anchor='ls')
    ask.live(0, 1.4, draw)
    ask.note(ruler(), (L-6, 640), final, size, 'ls', 'national_fact')


def rate(ask, tell, v):
    """決定率の大きな数字と、上位3人の棒。"""
    hero(ask, v, '決定率', '得点÷シュート')
    d = tell.layer(.2, 'mask', .45)
    put(tell, d, (R, 500), f"{v['shots']}本", 72, 260, anchor='rm')
    d = tell.layer(1.2, 'mask', .45)
    put(tell, d, (R, 594), f"{v['goals']}得点", 72, 260, s2.ACCENT, anchor='rm')
    top = max(p['rate'] for p in v['top'])
    for i, row in enumerate(v['top']):
        y, mine = 708+i*78, row['name'] == v['name']
        start = 2.4+.25*i
        d = tell.layer(start, 'fade', .25)
        put(tell, d, (L, y), str(i+1), 52, 60, s2.ACCENT if mine else SOFT)
        week.flag(d, L+50, y-24, row['club'], 48)
        put(tell, d, (L+156, y), row['name'].split('・')[-1], 50, 230, s2.WHITE if mine else SOFT)

        def bar(d, u, y=y, row=row, mine=mine):
            end = 470+max(24, 330*row['rate']/top*s2.ease_out(u))
            d.rounded_rectangle((470, y-26, end, y+26), 12, fill=s2.ACCENT if mine else DIM)
        tell.live(start, .7, bar)
        number(tell, tell.layer(start+.4, 'fade', .3), (R, y+24), f"{row['rate']:.1f}", 58, s2.ACCENT if mine else s2.WHITE, 'rs')
    small(tell, tell.layer(2.4, 'fade', .3), (L, 948), f"シュート{v['least']}本以上の{v['among']}人で比較", 34)


def half(ask, tell, v):
    """枠内率の大きな数字と、シュート1本を1つの丸で並べた図。枠内の分だけ光る。"""
    hero(ask, v, '枠内率', '枠内÷シュート')
    put(tell, tell.layer(.2, 'mask', .45), (R, 500), f"{v['shots']}本", 72, 260, anchor='rm')
    put(tell, tell.layer(1.6, 'mask', .45), (R, 594), f"枠内{v['on_target']}本", 60, 270, s2.ACCENT, anchor='rm')
    across = (v['shots']+1)//2
    step = (R-L)/across
    size = min(64, step-10)

    def field(d, u):
        shown, lit = s2.clamp(u/.45)*v['shots'], s2.clamp((u-.5)/.5)*v['on_target']
        for k in range(v['shots']):
            if k >= shown:
                break
            x, y = L+(k % across)*step, 724+(k//across)*(size+26)
            d.ellipse((x, y, x+size, y+size), fill=s2.ACCENT if k < lit else FAINT)
    tell.live(.2, 2.6, field)
    small(tell, tell.layer(.2, 'fade', .3), (L, 930), '丸1つがシュート1本。光っているのが枠内', 38, R-L)


def each(ask, tell, v):
    """1試合あたりの枠内シュートの上位5人。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 292), v.get('head', '1試合あたりの枠内シュート'), 62, R-L)
    top = max(p['each'] for p in v['top'])
    left = 600 if max(len(p['name'].split('・')[-1]) for p in v['top']) > 6 else 500      # 長い名前の時は棒を右へ寄せる
    for i, row in enumerate(v['top']):
        y, mine = 404+i*108, row['name'] == v['name']
        d = ask.layer(.05+.05*i, 'fade', .25)
        put(ask, d, (L, y), str(i+1), 60, 60, s2.ACCENT if mine else SOFT)
        week.flag(d, L+54, y-28, row['club'], 56)
        put(ask, d, (L+176, y), row['name'].split('・')[-1], 54, left-L-190, s2.WHITE if mine else SOFT, minimum=36)
        start = .3+.3*(len(v['top'])-1-i)

        def bar(d, u, y=y, row=row, mine=mine):
            end = left+max(24, (770-left)*row['each']/top*s2.ease_out(u))
            d.rounded_rectangle((left, y-30, end, y+30), 14, fill=s2.ACCENT if mine else DIM)
        tell.live(start, .7, bar)
        number(tell, tell.layer(start+.4, 'fade', .3), (R, y+28), f"{row['each']:.2f}", 68, s2.ACCENT if mine else s2.WHITE, 'rs')
    small(tell, tell.layer(.3, 'fade', .3), (L, 938), f"{v['least']}試合以上に出た選手で比較", 38, R-L)


def count(ask, tell, v):
    """受けた回数の大きな数字と、1回を1つの丸で並べた図。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 306), v['name'], 120, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 292), '受けたファウル', 50, 330, s2.WHITE, 'rm')
    small(ask, ask.layer(0, 'fade', 0), (R, 346), '今季のリーグ戦', 34, 300, SOFT, 'rm')
    wide = number(ask, ask.layer(0, 'fade', 0), (L-6, 640), v['count'], 270, s2.ACCENT)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+20, 600), '回', 110, 120)
    put(tell, tell.layer(.2, 'mask', .45), (R, 500), f"{v['games']}試合で", 72, 300, anchor='rm')
    put(tell, tell.layer(2.6, 'mask', .45), (R, 594), f"1試合 {v['each']:.2f}回", 60, 340, s2.ACCENT, anchor='rm')
    across = -(-v['count']//2)
    step = (R-L)/across
    size = min(64, step-10)

    def field(d, u):
        for k in range(round(u*v['count'])):
            x, y = L+(k % across)*step, 724+(k//across)*(size+26)
            d.ellipse((x, y, x+size, y+size), fill=s2.ACCENT)
    tell.live(.2, 2.2, field)
    small(tell, tell.layer(.2, 'fade', .3), (L, 930), '丸1つがファウル1回', 38, R-L)


def field(ask, tell, v):
    """受けた場所。上が相手のゴール。右の数は、相手の陣地と自分の陣地の回数。"""
    line, top, foot = (255, 255, 255, 120), 282, 916
    scale = (foot-top)/105
    right = L+68*scale
    middle, centre = (top+foot)/2, (L+right)/2
    d = ask.layer(0, 'fade', .2)
    d.rectangle((L, top, right, foot), fill=(255, 255, 255, 14))
    d = ask.layer(.05, 'wipe', .6)
    d.rectangle((L, top, right, foot), outline=line, width=4)
    d.line((L, middle, right, middle), fill=line, width=4)
    d.ellipse((centre-9.15*scale, middle-9.15*scale, centre+9.15*scale, middle+9.15*scale), outline=line, width=4)
    for a, b in ((top, top+16.5*scale), (foot-16.5*scale, foot)):
        d.rectangle((centre-20.16*scale, a, centre+20.16*scale, b), outline=line, width=4)
    d.rectangle((centre-3.66*scale, top-16, centre+3.66*scale, top), outline=s2.WHITE, width=5)
    for i, shot in enumerate(sorted(v['points'], key=lambda s: -s['x'])):
        x, y = right-shot['y']/100*(right-L), foot-shot['x']/100*(foot-top)
        fill = s2.ACCENT if shot['x'] > 50 else s2.WHITE

        def dot(d, u, x=x, y=y, fill=fill):
            d.ellipse((x-13, y-13, x+13, y+13), fill=fill[:3]+(round(255*u),), outline=(12, 20, 48, round(255*u)), width=2)
        tell.live(.1+i*.09, .3, dot)
    for y, name, value, fill, at in (((top+middle)/2, '相手の陣地', v['front'], s2.ACCENT, .1), ((middle+foot)/2, '自分の陣地', v['back'], s2.WHITE, 1.6)):
        d = tell.layer(at, 'mask', .45)
        put(tell, d, (right+48, y-86), name, 54, R-right-48, SOFT)
        wide = number(tell, d, (right+42, y+92), value, 170, fill)
        put(tell, d, (right+wide+58, y+62), '回', 72, 90)


def team(ask, tell, v):
    """同じクラブの中で、受けた回数の多い3人。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 300), f"{v['club']}の中で", 76, R-L)
    most = v['rows'][0]['count']
    for i, row in enumerate(v['rows']):
        y = 440+i*176
        put(ask, ask.layer(.05+.1*i, 'mask', .45), (L, y), row['name'], 62, 420, s2.WHITE if row['mine'] else SOFT)
        ask.layer(.1+.1*i, 'wipe', .4).rounded_rectangle((L, y+42, R, y+106), 14, fill=(255, 255, 255, 26))

        def bar(d, u, y=y, row=row):
            d.rounded_rectangle((L, y+42, L+max(28, (R-L)*row['count']/most*s2.ease_out(u)), y+106), 14, fill=s2.ACCENT if row['mine'] else DIM)
        start = .1+.7*i
        tell.live(start, .8, bar)
        d = tell.layer(start+.3, 'fade', .3)
        put(tell, d, (R, y+24), '回', 50, 60, anchor='rs')
        number(tell, d, (R-62, y+26), row['count'], 92, s2.ACCENT if row['mine'] else s2.WHITE, 'rs')


def nextgame(ask, tell, v):
    """次のリーグ戦の日と時刻と相手。時刻は日本時間で、まだ決まっていない試合は日だけ。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 306), '次のリーグ戦', 96, R-L)
    for i, name in enumerate((v['club'], v['rival'])):
        d = ask.layer(.1+.15*i, 'mask', .45)
        week.flag(d, L, 590+i*130, name, 92)
        put(ask, d, (L+190, 636+i*130), name, 84, R-L-190)
    d = tell.layer(.1, 'mask', .5)
    put(tell, d, (L, 450), v['day'], 150, R-L-(250 if v.get('time') else 0), s2.ACCENT)
    if v.get('time'):
        small(tell, d, (R, 412), '日本時間', 40, 230, anchor='rm')
        put(tell, d, (R, 486), v['time'], 100, 230, s2.WHITE, anchor='rm')
    if v.get('note'):
        small(tell, tell.layer(1.6, 'fade', .3), (L, 842), v['note'], 42, R-L, s2.WHITE)
    d = tell.layer(3.0, 'up', .4)
    d.rounded_rectangle((L, 880, R, 958), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 919), v.get('ask') or f"{v['name']}のどこに注目？　コメントで", 48, R-L-60, (12, 20, 48), anchor='mm')


def streak(ask, tell, v):
    """負けていない試合の数と、開幕からの全試合の勝ち・引き分け・負け。負けていない所だけ明るくする。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['club'], 92, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 300), v['name'], 56, 300, s2.ACCENT, 'rm')
    wide = number(ask, ask.layer(0, 'fade', 0), (L-6, 610), v['run'], 270, s2.ACCENT)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+20, 500), '試合', 80, 200)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+20, 585), '負けなし', 80, 330)
    d = tell.layer(3.8, 'mask', .45)
    put(tell, d, (R, 440), '今の順位', 44, 200, SOFT, anchor='rm')
    put(tell, d, (R, 606), '位', 70, 80, anchor='rs')
    number(tell, d, (R-78, 610), v['place'], 170, s2.WHITE, 'rs')
    across = -(-len(v['marks'])//2)
    step = (R-L)/across
    size = min(92, step-12)
    old = len(v['marks'])-v['run']
    for i, mark in enumerate(v['marks']):
        word, fill, ink = base.MARK[mark]
        x, y = L+(i % across)*step, 672+(i//across)*(size+20)
        d = tell.layer(.1+i*.1, 'fade', .16)
        faded = i < old
        d.ellipse((x, y, x+size, y+size), fill=fill[:3]+(90,) if faded else fill, outline=base.RED if mark == 'L' else None, width=4)
        put(tell, d, (x+size/2, y+size/2-1), word, 48, size, SOFT if faded else ink, anchor='mm')
    small(tell, tell.layer(.2, 'fade', .3), (L, 934), f"明るい丸が負けなしの{v['run']}試合　右下が最新", 38, R-L)


def split(ask, tell, v):
    """負けの数が同じ2つのクラブ。棒の長さが試合の数で、引き分けの所だけ色を変える。"""
    full = R-L
    for i, row in enumerate(v['rows']):
        y, mine = 300+i*330, i == 1
        d = ask.layer(.05+.1*i, 'mask', .45)
        put(ask, d, (L, y), f"{row['place']}位", 68, 130, s2.ACCENT if mine else SOFT)
        week.flag(d, L+150, y-34, row['club'], 68)
        put(ask, d, (L+296, y), row['club'], 68, 360)
        d = tell.layer(.3+.3*i, 'fade', .3)
        put(tell, d, (R, y+22), '点', 44, 50, SOFT, anchor='rs')
        number(tell, d, (R-54, y+26), row['points'], 96, s2.WHITE, 'rs')
        total, x = row['win']+row['draw']+row['loss'], L
        for key, word, fill, ink, at in (('win', '勝', DIM, (12, 20, 48), .1), ('draw', '分', s2.ACCENT, (12, 20, 48), .4 if mine else 5.0), ('loss', '敗', (196, 70, 84), s2.WHITE, .1 if mine else 3.0)):
            wide = full*row[key]/total
            d = tell.layer(at, 'wipe', .5)
            d.rounded_rectangle((x+3, y+66, x+wide-3, y+186), 14, fill=fill)
            put(tell, d, (x+wide/2, y+126), f'{row[key]}{word}', 66, wide-16, ink, anchor='mm')
            x += wide
    small(tell, tell.layer(.1, 'fade', .3), (L, 906), '勝ちは勝点3、引き分けは勝点1', 48, R-L, s2.WHITE)


def draws(ask, tell, v):
    """引き分けの相手と、その相手の今の順位。下位のクラブだけ光らせる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 288), '引き分けの相手', 72, 560)
    small(ask, ask.layer(.05, 'fade', .3), (R, 292), '今の順位', 44, 240, SOFT, 'rm')
    step = 588/len(v['rows'])
    for i, row in enumerate(sorted(v['rows'], key=lambda r: r['place'])):
        y, low = 372+i*step, row['place'] >= v['line']
        if low:
            tell.layer(1.0+.12*i, 'wipe', .4).rounded_rectangle((L-14, y-step/2+4, R+14, y+step/2-4), 14, fill=s2.ACCENT[:3]+(44,))
        d = tell.layer(.05+.1*i, 'fade', .25)
        week.flag(d, L, y-28, row['club'], 56)
        put(tell, d, (L+122, y), row['club'], 56, 370, s2.WHITE if low else SOFT)
        number(tell, d, (650, y+24), row['score'], 62, s2.WHITE if low else SOFT, 'ms')
        put(tell, d, (R, y+22), '位', 42, 50, SOFT, anchor='rs')
        number(tell, d, (R-52, y+24), row['place'], 66, s2.ACCENT if low else SOFT, 'rs')


def keeper(ask, tell, v):
    """先発した試合のうちの無失点と、セーブ率。平均の位置に線を引く。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 300), v['name'], 110, 560)
    small(ask, ask.layer(.05, 'fade', .3), (R, 308), f"先発{v['games']}試合", 56, 330, s2.WHITE, 'rm')
    d = tell.layer(.9, 'mask', .45)
    put(tell, d, (L, 470), '無失点', 66, 300)
    put(tell, d, (R, 510), '試合', 60, 130, anchor='rs')
    number(tell, d, (R-138, 516), v['clean'], 170, s2.ACCENT, 'rs')
    step = (R-L)/v['games']

    def marks(d, u):
        for k in range(v['games']):
            x = L+k*step
            d.rounded_rectangle((x, 550, x+step-10, 594), 10, fill=s2.ACCENT if k < round(u*v['clean']) else FAINT)
    tell.live(1.0, .8, marks)
    d = tell.layer(3.6, 'mask', .45)
    put(tell, d, (L, 710), 'セーブ率', 66, 300)
    put(tell, d, (R, 750), '%', 80, 90, anchor='rs')
    number(tell, d, (R-92, 756), v['rate'], 170, s2.ACCENT, 'rs')
    tell.layer(3.6, 'wipe', .4).rounded_rectangle((L, 790, R, 850), 14, fill=(255, 255, 255, 26))

    def bar(d, u):
        d.rounded_rectangle((L, 790, L+max(28, (R-L)*v['rate']/100*s2.ease_out(u)), 850), 14, fill=s2.ACCENT)
    tell.live(3.7, .8, bar)
    d = tell.layer(5.2, 'fade', .3)
    x = L+(R-L)*v['average']/100
    d.line((x, 780, x, 868), fill=s2.WHITE, width=7)
    small(tell, d, (x, 906), f"リーグ平均 {v['average']}%", 46, 400, s2.WHITE, 'mm')


def average(ask, tell, v):
    """リーグ平均との差。2本の棒の長さが、そのまま倍率に見える。"""
    full = R-L
    for i, (name, value, mine) in enumerate(((v['name'], v['rate'], True), ('リーグ平均', v['average'], False))):
        y = 290+i*220
        put(ask, ask.layer(.05+.1*i, 'mask', .45), (L, y), name, 70, 560)
        d = ask.layer(.15+.1*i, 'wipe', .4)
        d.rounded_rectangle((L, y+56, R, y+136), 16, fill=(255, 255, 255, 26))

        def bar(d, u, y=y, value=value, mine=mine):
            d.rounded_rectangle((L, y+56, L+max(32, full*value/max(v['rate'], v['average'])*s2.ease_out(u)), y+136), 16, fill=s2.ACCENT if mine else DIM)
            s2.settle(d, (R, y+38), f'{value:.1f}%', s2.num(88), u, s2.WHITE, 'rs')
        side = ask if mine else tell      # 本人の値は前の画面で出ているので、問いの間から見せる（空の棒だけにしない）
        side.live(.3 if mine else .1, .9, bar)
        side.note(ruler(), (R, y+38), f'{value:.1f}%', s2.num(88), 'rs', 'national_fact')
    ask.layer(.35, 'fade', .3).line((L, 690, R, 690), fill=(255, 255, 255, 56), width=2)
    if 'gap' in v:      # 差をポイントで言う回（順位は次の画面で答えるので、ここでは出さない）
        put(tell, tell.layer(2.3, 'fade', .3), (L, 812), '平均との差', 62, 420)
        put(tell, tell.layer(2.3, 'fade', .3), (R, 812), f"{v['gap']:+.1f}", 128, 420, s2.ACCENT, anchor='rm')
        return
    put(tell, tell.layer(2.3, 'mask', .45), (L, 850), '平均のおよそ', 66, 420)
    d = tell.layer(2.4, 'mask', .5)
    put(tell, d, (R, 912), '倍', 80, 90, anchor='rs')
    number(tell, d, (R-96, 940), f"{v['times']:.1f}", 240, s2.ACCENT, 'rs')


# ピッチの図。上がゴール。1m を同じ長さで縦横に使う（105m×68m）。
SCALE, GOAL_Y = 19.0, 296
CENTER = (L+R)/2


# ESPN の目盛りと、ゴールラインからの距離(m)。目盛りは場所で縮尺が違い、エリアの線は83.0
# （日本人選手の219本で、「エリアの外」は82.9まで、「中」は83.1から。PKは88.5。12/22 に照合）。
DEPTH = ((100, 0), (94.2, 5.5), (88.5, 11), (83, 16.5), (50, 52.5))
BOX = 83


def spot(shot):
    """攻める向きを上にした図の位置。ESPN の y は、攻める側から見て右が小さい。"""
    x = max(50, min(100, shot['x']))
    (a, near), (b, far) = next(pair for pair in zip(DEPTH, DEPTH[1:]) if pair[1][0] <= x)
    deep = near+(far-near)*(a-x)/(a-b)
    return CENTER-(shot['y']-50)*20.16/28.9*SCALE, GOAL_Y+deep*SCALE


def pitch(ask, tell, v):
    line = (255, 255, 255, 120)
    d = ask.layer(0, 'fade', .2)
    d.rectangle((L, GOAL_Y, R, 912), fill=(255, 255, 255, 14))
    d = ask.layer(.05, 'wipe', .6)
    d.line((L, GOAL_Y, R, GOAL_Y), fill=line, width=4)
    for half, deep in ((20.16, 16.5), (9.16, 5.5)):
        d.line([(CENTER-half*SCALE, GOAL_Y), (CENTER-half*SCALE, GOAL_Y+deep*SCALE), (CENTER+half*SCALE, GOAL_Y+deep*SCALE), (CENTER+half*SCALE, GOAL_Y)],
               fill=line, width=4)
    d.rectangle((CENTER-3.66*SCALE, GOAL_Y-34, CENTER+3.66*SCALE, GOAL_Y), outline=s2.WHITE, width=6)
    d.arc((CENTER-9.15*SCALE, GOAL_Y+(11-9.15)*SCALE, CENTER+9.15*SCALE, GOAL_Y+(11+9.15)*SCALE), 37, 143, fill=line, width=4)
    d.ellipse((CENTER-5, GOAL_Y+11*SCALE-5, CENTER+5, GOAL_Y+11*SCALE+5), fill=line)
    first = v.get('opening')      # 動画の最初の画面。誰の何の図かと、決まらなかったシュートを問いの間から出す
    small(ask, ask.layer(0 if first else .2, 'fade', .3), (L, 262), f'{first}のシュート' if first else 'ゴール前を上から見た図', 34, 340)
    order = [s for s in v['points'] if not s['goal']]+[s for s in v['points'] if s['goal']]
    misses = sum(not s['goal'] for s in order)
    for i, shot in enumerate(order):
        x, y = spot(shot)
        at = .1+i*.09 if not shot['goal'] else 3.3+(i-misses)*.2

        def dot(d, u, x=x, y=y, goal=shot['goal'], on=shot.get('on'), away=v.get('away') and not shot['inside']):
            if v.get('away') and (v.get('plain') or not goal):      # plain＝黄緑を「外」だけに使い、得点と混ざらないようにする
                d.ellipse((x-15, y-15, x+15, y+15), fill=s2.ACCENT[:3]+(round(255*u),) if away else (255, 255, 255, round(70*u)), outline=(12, 20, 48, round(255*u)) if away else (255, 255, 255, round(230*u)), width=3)
                return
            if on and not goal:
                d.ellipse((x-14, y-14, x+14, y+14), fill=(255, 255, 255, round(255*u)), outline=(12, 20, 48, round(255*u)), width=2)
            elif goal:
                r = 15+22*(1-s2.ease_out(u))
                d.ellipse((x-r-9, y-r-9, x+r+9, y+r+9), fill=s2.ACCENT+(70,))
                d.ellipse((x-r, y-r, x+r, y+r), fill=s2.ACCENT, outline=(12, 20, 48), width=3)
            else:
                d.ellipse((x-13, y-13, x+13, y+13), fill=(255, 255, 255, round(70*u)), outline=(255, 255, 255, round(230*u)), width=3)
        if first and not shot['goal']:
            ask.live(i*.03, .2, dot)
        else:
            tell.live(at, .3, dot)
    if v.get('on_target'):
        for x, name, count, fill, ink, at in ((L+4, '枠の外', v['shots']-v['on_target'], (255, 255, 255, 70), SOFT, .1),
                                              (L+290, '止められた', v['on_target']-v['goals'], s2.WHITE, s2.WHITE, .1), (L+650, '得点', v['goals'], s2.ACCENT, s2.ACCENT, 3.3)):
            d = tell.layer(at, 'fade', .3)
            d.ellipse((x, 931, x+28, 959), fill=fill, outline=s2.WHITE if fill != s2.ACCENT else None, width=3)
            small(tell, d, (x+42, 945), f'{name} {count}本', 38, 290, ink)
        return
    if v.get('away'):
        for x, name, count, fill, ink, at in ((L+4, 'エリアの外', v['away'], s2.ACCENT, s2.ACCENT, 1.5), (L+480, 'エリアの中', v['inside'], (255, 255, 255, 70), SOFT, .1)):
            d = tell.layer(at, 'fade', .3)
            d.ellipse((x, 931, x+28, 959), fill=fill, outline=s2.WHITE if fill != s2.ACCENT else None, width=3)
            put(tell, d, (x+42, 945), f'{name} {count}本', 44, 360, ink)
        return
    d = tell.layer(.1, 'fade', .3)
    d.ellipse((L+4, 932, L+30, 958), fill=(255, 255, 255, 70), outline=s2.WHITE, width=3)
    put(tell, d, (L+46, 945), f"シュート {v['shots']}本", 44, 330)
    d = tell.layer(3.3, 'fade', .3)
    d.ellipse((L+444, 930, L+474, 960), fill=s2.ACCENT)
    put(tell, d, (L+490, 945), f"うち得点 {v['goals']}本", 44, 360, s2.ACCENT)


def dots(ask, tell, v):
    """シュート1本を1つの丸で並べ、得点になった分だけ光らせる。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 272), '丸1つがシュート1本', 38)
    d = ask.layer(0, 'fade', .2)
    for x, name, fill in ((452, '得点', s2.ACCENT), (590, '枠内', s2.WHITE), (728, '枠の外', FAINT)):
        d.ellipse((x, 257, x+30, 287), fill=fill)
        small(ask, d, (x+40, 272), name, 38, 150)
    step, size, across = 48, 38, 18
    for i, row in enumerate(v['rows']):
        y = 356+i*344
        d = ask.layer(.05+.1*i, 'mask', .45)
        week.flag(d, L, y-32, row['club'], 64)
        put(ask, d, (L+142, y), row['name'], 72, 290)
        start = 2.6 if i == 0 else 5.2
        # 本数は問いの間から出し、丸は枠だけ置く（見出しだけの空の画面にしない。12/24）。
        put(ask, d, (R, y), f"{row['shots']}本で{row['goals']}得点", 60, 480, s2.ACCENT if i else s2.WHITE, anchor='rm')
        for k in range(row['shots']):
            x, top = L+(k % across)*step, y+62+(k//across)*step
            d.ellipse((x, top, x+size, top+size), outline=(255, 255, 255, 110), width=3)

        def field(d, u, y=y, row=row, start=start):
            shown = s2.clamp(u/.6)*row['shots']
            lit = s2.clamp((u-.6)/.4)*row['on_target']      # 得点 → 枠内 の順に色が付く
            for k in range(row['shots']):
                if k >= shown:
                    break
                x, top = L+(k % across)*step, y+62+(k//across)*step
                d.ellipse((x, top, x+size, top+size), fill=FAINT if k >= lit else s2.ACCENT if k < row['goals'] else s2.WHITE)
        tell.live(start, 1.3, field)
    d = tell.layer(.3, 'mask', .45)
    small(tell, d, (L, 936), f"{v['rows'][1]['name']}のシュートの本数は、リーグ{v['shots_rank']}番目", 42, R-L, s2.WHITE)


def more(ask, tell, v):
    put(ask, ask.layer(0, 'mask', .45), (L, 306), v['name'], 120, R-L)
    small(ask, ask.layer(.1, 'fade', .3), (L, 408), '今季のリーグ戦', 48, R-L, s2.WHITE)
    d = ask.layer(.15, 'mask', .5)
    wide = number(ask, d, (L-6, 830), v['goals'], 440, s2.ACCENT)
    put(ask, d, (L+wide+24, 780), '得点', 110, 400)
    d = tell.layer(3.2, 'up', .4)
    d.rounded_rectangle((L, 880, R, 958), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 919), '今季は何点取る？　コメントで', 48, R-L-60, (12, 20, 48), anchor='mm')


def record(row):
    """「2勝1分」。0の所は書かない。"""
    return ''.join(f'{row[k]}{word}' for k, word in (('win', '勝'), ('draw', '分'), ('loss', '敗')) if row[k])


def lineup(ask, tell, v):
    """開幕からの全試合を1列ずつ。上の3段が3人の先発、下が結果。3人がそろった列だけ光らせる。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 292), f"{v['club']}の日本人3人", 72, R-L)
    x = L-4
    for k, word in (('win', '勝'), ('draw', '分')):
        x += number(ask, ask.layer(0, 'fade', 0), (x, 540), v[k], 230, s2.ACCENT)+10
        put(ask, ask.layer(0, 'fade', 0), (x, 498), word, 100, 110)
        x += 124
    put(ask, ask.layer(0, 'fade', 0), (R, 440), '3人とも', 52, 260, anchor='rm')
    put(ask, ask.layer(0, 'fade', 0), (R, 510), '先発すると', 52, 260, anchor='rm')
    left = L+236
    step = (R-left)/len(v['games'])
    size = min(44, step-6)
    for i, name in enumerate(v['names']):
        put(ask, ask.layer(0, 'fade', 0), (L, 640+i*76), name, 50, 216)
    put(ask, ask.layer(0, 'fade', 0), (L, 640+3*76+10), '結果', 50, 216, SOFT)
    for k, game in enumerate(v['games']):
        x, full = left+k*step+(step-size)/2, all(game['starts'])

        def column(d, u, x=x, game=game, full=full):
            if full:
                d.rounded_rectangle((x-6, 640-40, x+size+6, 640+3*76+48), 12, fill=s2.ACCENT[:3]+(round(70*u),))
            for i, on in enumerate(game['starts']):
                y = 640+i*76-size/2
                fill = s2.ACCENT if full else s2.WHITE
                d.rounded_rectangle((x, y, x+size, y+size), 8, fill=fill[:3]+(round((255 if full else 150)*u),) if on else (255, 255, 255, round(34*u)))
        tell.live(.1+k*.12, .25, column)
        word, fill, ink = base.MARK[game['mark']]
        d = tell.layer(.2+k*.12, 'fade', .2)
        y = 640+3*76+10-size/2
        d.ellipse((x-1, y, x+size+1, y+size+2), fill=fill if full else fill[:3]+(120,))
        small(tell, d, (x+size/2, y+size/2), word, 36, size, ink if full else SOFT, 'mm')
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), '四角が先発した試合。今季のリーグ戦、右が最新', 38, R-L)


def compare(ask, tell, v):
    """そろった試合とほかの試合の、1試合の得点と失点。得点は同じ長さ、失点だけが違う。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 276), '1試合あたりの得点と失点', 46, R-L, s2.WHITE)
    most = max(row[k] for row in v['rows'] for k in ('each', 'lost'))
    left, wide = L+150, R-L-150-170
    for i, row in enumerate(v['rows']):
        y, mine = 368+i*300, i == 0
        d = ask.layer(.05+.1*i, 'mask', .45)
        put(ask, d, (L, y), row['name'], 66, 430, s2.ACCENT if mine else s2.WHITE)
        put(tell, tell.layer(.1 if not mine else .4, 'fade', .3), (R, y), record(row), 66, 330, s2.ACCENT if mine else SOFT, anchor='rm')
        for j, (key, word, at) in enumerate((('each', '得点', 2.6), ('lost', '失点', 4.6))):
            line = y+84+j*92
            put(ask, ask.layer(.1+.1*i, 'fade', .3), (L, line), word, 54, 130, SOFT)
            ask.layer(.1+.1*i, 'wipe', .4).rounded_rectangle((left, line-30, left+wide, line+30), 12, fill=(255, 255, 255, 26))
            fill = (196, 70, 84) if key == 'lost' else s2.ACCENT if mine else DIM

            def bar(d, u, row=row, key=key, line=line, fill=fill):
                if row[key]:
                    d.rounded_rectangle((left, line-30, left+max(24, wide*row[key]/most*s2.ease_out(u)), line+30), 12, fill=fill)
            tell.live(at, .7, bar)
            d = tell.layer(at+.3, 'fade', .3)
            number(tell, d, (R-54, line+30), format(row[key], v.get('form', 'g')), 84, s2.ACCENT if mine and key == 'lost' else s2.WHITE, 'rs')
            put(tell, d, (R, line+28), '点', 44, 50, SOFT, anchor='rs')


def wins(ask, tell, v):
    """勝った試合の相手とスコア。主役のアシストを札で添える。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['club']}の勝ち試合", 76, R-L)
    for i, row in enumerate(v['rows']):
        y = 384+i*196
        d = ask.layer(.1+.1*i, 'mask', .45)
        week.flag(d, L, y+6, row['rival'], 88)
        wide = put(ask, d, (L+176, y+28), f"{row['rival']}戦", 64, 330)
        small(ask, d, (L+196+wide, y+34), f"今{row['place']}位", 40, 200)
        number(ask, d, (R, y+104), row['score'], 132, s2.WHITE, 'rs')
        d = tell.layer(.7+.5*i, 'up', .35)
        d.rounded_rectangle((L+176, y+72, L+540, y+130), 30, fill=s2.ACCENT)
        small(tell, d, (L+358, y+101), f"{v['name']} アシスト", 42, 336, (12, 20, 48), 'mm')
    d = tell.layer(4.0, 'mask', .45)
    put(tell, d, (L, 846), v['name'], 84, 380)
    put(tell, d, (L, 920), '今季はチーム最多', 44, 380, SOFT)
    d = tell.layer(4.2, 'mask', .45)
    put(tell, d, (R, 910), 'アシスト', 64, 270, anchor='rs')
    number(tell, d, (R-286, 916), v['assists'], 200, s2.ACCENT, 'rs')


def faced(ask, tell, v):
    """勝った試合のシュートの本数。1本を1つの丸で並べる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['rival']}戦は{v['score']}", 84, R-L)
    small(tell, tell.layer(.3, 'fade', .3), (L, 362), 'シュートの本数。丸1つが1本', 40, R-L)
    across = 13
    step = (R-L)/across
    size = min(46, step-10)
    for i, (name, count, fill, at) in enumerate(((v['club'], v['shots'], s2.ACCENT, .5), (v['rival'], v['faced'], s2.WHITE, 1.5))):
        y = 448+i*216
        d = ask.layer(.1+.1*i, 'mask', .45)
        week.flag(d, L, y-34, name, 68)
        put(ask, d, (L+146, y), name, 64, 400)
        d = tell.layer(at, 'fade', .3)
        put(tell, d, (R, y+26), '本', 52, 60, anchor='rs')
        number(tell, d, (R-66, y+30), count, 110, fill, 'rs')

        def field(d, u, y=y, count=count, fill=fill):
            for k in range(round(u*count)):
                x, top = L+(k % across)*step, y+54+(k//across)*(size+10)
                d.ellipse((x, top, x+size, top+size), fill=fill)
        tell.live(at, .9, field)
    d = tell.layer(4.2, 'mask', .45)
    put(tell, d, (L, 906), '今の順位', 60, 300, SOFT)
    put(tell, d, (R, 936), '位', 72, 80, anchor='rs')
    number(tell, d, (R-84, 938), v['place'], 116, s2.WHITE, 'rs')


def earned(ask, tell, v):
    """勝点の合計が、開幕から1試合ずつ伸びていく棒。先発した試合だけ光る。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['name'], 110, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 304), v['club'], 46, 280, s2.WHITE, 'rm')
    put(ask, ask.layer(0, 'fade', 0), (L, 410), '先発しない試合', 52, 360, SOFT)
    wide = number(ask, ask.layer(0, 'fade', 0), (L-4, 598), v['lost'], 170, RED)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+14, 566), '戦全敗', 84, 270)
    d = tell.layer(.9, 'mask', .45)
    put(tell, d, (R, 410), '先発した試合', 52, 330, SOFT, anchor='rm')
    number(tell, d, (R, 598), v['points'], 170, s2.ACCENT, 'rs')
    put(tell, d, (R-100, 566), '勝点', 84, 200, anchor='rm')
    step, base_y = (R-L)/len(v['games']), 850
    size, tall = min(46, step-10), 190/v['points']
    for i, game in enumerate(v['games']):
        x, (word, fill, ink) = L+i*step+(step-size)/2, base.MARK[game['mark']]

        def bar(d, u, x=x, game=game):
            top = base_y-max(6, game['points']*tall*s2.ease_out(u))
            d.rounded_rectangle((x, top, x+size, base_y), 8, fill=s2.ACCENT if game['start'] else (255, 255, 255, 70))
        tell.live(.1+i*.1, .3, bar)
        d = tell.layer(.15+i*.1, 'fade', .2)
        d.ellipse((x, 866, x+size, 866+size), fill=fill if game['start'] else fill[:3]+(130,))
        small(tell, d, (x+size/2, 866+size/2-1), word, 34, size, ink if game['start'] else SOFT, 'mm')
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), '棒は勝点の合計。黄緑が先発した試合、右が最新', 38, R-L)


def rivals(ask, tell, v):
    """対戦した相手の今の順位。1位から最下位までの並びのうち、当たった所だけ点く。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), '対戦相手の今の順位', 76, R-L)
    step = (R-L)/v['size']
    for i, row in enumerate(v['rows']):
        y, mine = 384+i*290, i == 0
        d = ask.layer(.1+.1*i, 'mask', .45)
        put(ask, d, (L, y+6), row['name'], 60, 400, s2.ACCENT if mine else s2.WHITE)
        d = tell.layer(1.6+.4*i, 'fade', .3)
        put(tell, d, (R, y+26), '位', 48, 60, SOFT, anchor='rs')
        wide = number(tell, d, (R-56, y+30), f"{row['average']:g}", 100, s2.ACCENT if mine else s2.WHITE, 'rs')
        put(tell, d, (R-76-wide, y+24), '平均', 44, 100, SOFT, anchor='rs')
        for k in range(v['size']):
            x, met = L+k*step, k+1 in row['places']
            tell.layer(0, 'fade', .2).rounded_rectangle((x+3, y+62, x+step-3, y+142), 10, fill=(255, 255, 255, 22))
            if met:
                d = tell.layer(.2+.4*i+.05*k, 'fade', .2)
                d.rounded_rectangle((x+3, y+62, x+step-3, y+142), 10, fill=s2.ACCENT if mine else DIM)
                small(tell, d, (x+step/2, y+102), str(k+1), 36, step-6, (12, 20, 48), 'mm')
        small(tell, tell.layer(.1, 'fade', .3), (L, y+176), '1位', 34, 80)
        small(tell, tell.layer(.1, 'fade', .3), (R, y+176), f"{v['size']}位", 34, 80, anchor='rm')
    d = tell.layer(4.6, 'up', .35)
    week.flag(d, L+96, 546, v['leader'], 52)
    small(tell, d, (L+216, 572), f"首位の{v['leader']}とも対戦", 42, 560, s2.WHITE)


def report(ask, tell, v):
    """報道と、直近の試合の出番。報じた媒体を先に見せる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 300), v['name'], 120, 560)
    small(ask, ask.layer(.05, 'fade', .3), (R, 308), v['club'], 50, 300, s2.WHITE, 'rm')
    for i, (at, head, word) in enumerate(((.8, f"{v['month']}月の報道（ドイツ・{v['paper']}）", '冬の移籍を認める'), (6.0, f"直近の{v['rival']}戦　{v['score']}", 'ベンチで出番なし'))):
        y = 410+i*270
        d = tell.layer(at, 'mask', .45)
        d.rounded_rectangle((L, y, R, y+236), 22, fill=(255, 255, 255, 30))
        d.rounded_rectangle((L, y, L+12, y+236), 6, fill=s2.ACCENT if not i else RED)
        put(tell, d, (L+44, y+66), head, 46, R-L-80, SOFT)
        put(tell, d, (L+44, y+158), word, 92, R-L-80)
    small(tell, tell.layer(1.2, 'fade', .3), (L, 948), '移籍の話は報道で、クラブの発表ではありません', 38, R-L)


def ladder(ask, tell, v):
    """主役のクラブの順位の大きな数字と、上位4クラブの勝点。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['club'], 100, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 304), v['name'], 60, 300, s2.WHITE, 'rm')
    wide = number(ask, ask.layer(0, 'fade', 0), (L-6, 590), v['place'], 270, s2.ACCENT)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+14, 552), '位', 120, 130)
    week.flag(ask.layer(0, 'fade', 0), R-300, 424, v['club'], 156)
    top = max(r['points'] for r in v['rows'])
    for i, row in enumerate(v['rows']):
        y, mine = 676+i*70, row['club'] == v['club']
        at = .1+.15*i
        d = tell.layer(at, 'fade', .25)
        put(tell, d, (L, y), str(row['place']), 50, 50, s2.ACCENT if mine else SOFT)
        week.flag(d, L+50, y-23, row['club'], 46)
        put(tell, d, (L+150, y), row['club'], 42, 300, s2.WHITE if mine else SOFT)

        def bar(d, u, y=y, row=row, mine=mine):
            d.rounded_rectangle((540, y-23, 540+max(24, 270*row['points']/top*s2.ease_out(u)), y+23), 12, fill=s2.ACCENT if mine else DIM)
        tell.live(at, .6, bar)
        number(tell, tell.layer(at+.3, 'fade', .3), (R, y+22), row['points'], 56, s2.ACCENT if mine else s2.WHITE, 'rs')
    small(tell, tell.layer(.1, 'fade', .3), (L, 950), '数字は勝点', 36)


def tiers(ask, tell, v):
    """今の順位の上半分と下半分に分けた相手との勝敗。丸の下が相手の順位。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 276), '相手の今の順位で分けた成績', 46, R-L, s2.WHITE)
    for i, row in enumerate(v['rows']):
        y, mine = 372+i*300, i == 1
        d = ask.layer(.05+.1*i, 'mask', .45)
        put(ask, d, (L, y), row['name'], 66, 470, s2.ACCENT if mine else s2.WHITE)
        at = 3.2 if mine else .3
        put(tell, tell.layer(at, 'fade', .3), (R, y), record(row), 66, 300, s2.ACCENT if mine else SOFT, anchor='rm')
        step = min(118, (R-L)/len(row['marks']))
        size = step-16
        for k, game in enumerate(row['marks']):
            word, fill, ink = base.MARK[game['mark']]
            x, top = L+k*step, y+56
            d = tell.layer(at+.1+k*.1, 'fade', .2)
            d.ellipse((x, top, x+size, top+size), fill=s2.ACCENT if mine else fill, outline=RED if game['mark'] == 'L' else None, width=4)
            put(tell, d, (x+size/2, top+size/2-1), word, 50, size, (12, 20, 48) if mine else ink, anchor='mm')
            small(tell, d, (x+size/2, top+size+32), f"{game['place']}位", 38, step-4, SOFT, 'mm')
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), '丸の下は、対戦した相手の今の順位', 38, R-L)


def dropped(ask, tell, v):
    """上位5クラブが、下半分の相手との試合で落とした勝点。0のクラブだけ光る。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['below']}位以下に落とした勝点", 72, R-L)
    top = max(r['dropped'] for r in v['rows'])
    for i, row in enumerate(v['rows']):
        y, mine = 396+i*104, row['club'] == v['club']
        d = ask.layer(.05+.08*i, 'fade', .3)
        put(ask, d, (L, y), str(row['place']), 54, 50, s2.ACCENT if mine else SOFT)
        week.flag(d, L+52, y-30, row['club'], 60)
        put(ask, d, (L+176, y), row['club'], 48, 344, s2.ACCENT if mine else s2.WHITE)
        at = 1.6 if mine else 3.4+.15*i

        def bar(d, u, y=y, row=row):
            if row['dropped']:
                d.rounded_rectangle((612, y-28, 612+max(24, 210*row['dropped']/top*s2.ease_out(u)), y+28), 12, fill=(196, 70, 84))
        tell.live(at, .6, bar)
        number(tell, tell.layer(at+.2, 'fade', .3), (R, y+30), row['dropped'], 92 if mine else 76, s2.ACCENT if mine else s2.WHITE, 'rs')
    small(tell, tell.layer(.3, 'fade', .3), (L, 930), '引き分けは2、負けは3。左の数字は今の順位', 38, R-L)


def scored(ask, tell, v):
    """主役が得点した試合の相手とスコア。得点の数だけ玉を並べる。"""
    put(ask, ask.layer(0, 'fade', .2), (L, 306), v['name'], 110, 520)
    number(ask, ask.layer(.1, 'mask', .45), (R-150, 370), v['goals'], 160, s2.ACCENT, 'rs')
    put(ask, ask.layer(.1, 'mask', .45), (R, 336), '得点', 64, 140, anchor='rm')
    for i, row in enumerate(v['rows']):
        y = 462+i*98
        d = tell.layer(2.4+.25*i, 'mask', .4)
        word, fill, ink = base.MARK[row['mark']]
        d.ellipse((L, y-34, L+68, y+34), fill=fill)
        put(tell, d, (L+34, y-1), word, 42, 64, ink, anchor='mm')
        week.flag(d, L+90, y-30, row['rival'], 60)
        put(tell, d, (L+224, y), row['rival'], 42, 340)
        for k in range(row['goals']):
            d.ellipse((R-286+k*40, y-15, R-256+k*40, y+15), fill=s2.ACCENT)
        number(tell, d, (R, y+30), row['score'], 84, s2.WHITE, 'rs')
    small(tell, tell.layer(2.4, 'fade', .3), (L, 948), f"黄緑の玉が{v['name']}の得点", 38, R-L)


def versus(ask, tell, v):
    """打つ側とキーパーの2人。上が得点の数、下が外からの枠内を止めた数。"""
    for i, (name, club, word) in enumerate(((v['name'], v['club'], '今季の得点'), (v['keeper'], v['rival'], '外からの枠内を止めた'))):
        y = 306+i*348
        d = ask.layer(0, 'fade', 0)
        week.flag(d, L, y-50, club, 100)
        put(ask, d, (L+222, y), name, 100, 560)
        small(ask, d, (L, y+94), word, 46, 420, SOFT)
    d = ask.layer(0, 'fade', 0)
    number(ask, d, (R, 580), v['goals'], 250, RED, 'rs')
    small(ask, d, (R-150, 556), f"{v['shots']}本打って", 56, 330, s2.WHITE, 'rm')
    ask.layer(0, 'fade', 0).line((L, 594, R, 594), fill=(255, 255, 255, 56), width=2)
    d = tell.layer(.3, 'mask', .45)
    number(tell, d, (R, 930), v['saved'], 220, s2.ACCENT, 'rs')
    small(tell, d, (R-210, 906), f"{v['outer']}本中", 56, 330, s2.WHITE, 'rm')


def odds(ask, tell, v):
    """1点に要る本数。丸1つがシュート1本で、最後の1つだけ光る。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 268), '1点が入るまでの本数。丸1つがシュート1本', 40, R-L, s2.WHITE)
    across = 11
    step = (R-L)/across
    size = step-16
    for name, row, y, at in (('エリアの外から', v['outer'], 376, .5), ('エリアの中から', v['inner'], 736, 3.4)):
        d = ask.layer(.05, 'mask', .45)
        put(ask, d, (L, y), name, 66, 480)
        d = tell.layer(at, 'fade', .3)
        put(tell, d, (R, y+22), '本に1点', 48, 190, SOFT, anchor='rs')
        number(tell, d, (R-196, y+26), row['per'], 100, s2.ACCENT, 'rs')

        def field(d, u, y=y, row=row):
            for k in range(round(u*row['per'])):
                x, top, last = L+(k % across)*step, y+52+(k//across)*(size+14), k == row['per']-1
                d.ellipse((x, top, x+size, top+size), fill=s2.ACCENT if last else (255, 255, 255, 90))
        tell.live(at, .9, field)
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), 'リーグ全体のシュートと得点から計算', 38, R-L)


def stops(ask, tell, v):
    """エリアの外から枠に飛んだシュート。止めた分を光らせ、入った分は赤い輪。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 300), v['name'], 110, 600)
    week.flag(ask.layer(.05, 'fade', .3), R-180, 256, v['club'], 92)
    small(ask, ask.layer(.05, 'fade', .3), (L, 396), 'エリアの外から枠に飛んだシュート', 46, R-L, s2.WHITE)
    across = 8
    step = (R-L)/across
    size = step-18
    for k in range(v['outer']):
        x, y, saved = L+(k % across)*step, 446+(k//across)*(size+18), k < v['saved']

        def ball(d, u, x=x, y=y, saved=saved):
            if saved:
                d.ellipse((x, y, x+size, y+size), fill=s2.ACCENT[:3]+(round(255*u),))
            else:
                d.ellipse((x+3, y+3, x+size-3, y+size-3), outline=RED[:3]+(round(255*u),), width=6)
        tell.live(.6+.12*k, .25, ball)
    d = tell.layer(2.6, 'mask', .45)
    small(tell, d, (L, 800), f"{v['outer']}本のうち", 60, 330, s2.WHITE)
    wide = number(tell, d, (R-300, 900), v['saved'], 250, s2.ACCENT, 'rs')
    put(tell, d, (R, 866), '本止めた', 68, 280, anchor='rm')
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), f"赤い輪が失点。出場した{v['games']}試合", 38, R-L)


def sides(ask, tell, v):
    """次に当たる2クラブの順位・勝点・得点・失点。少ない失点だけ光らせる。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 268), '今季のリーグ戦', 42, R-L)
    centre = (L+R)/2
    for i, row in enumerate(v['rows']):
        x = L+215 if not i else R-215
        d = ask.layer(.05+.1*i, 'mask', .45)
        week.flag(d, x-84, 306, row['club'], 92)
        put(ask, d, (x, 446), row['club'], 56, 400, anchor='mm')
    for k, (word, key, at) in enumerate((('失点', 'against', .8), ('得点', 'scored', .2), ('勝点', 'points', .2), ('順位', 'place', 3.0))):
        y = 546+k*106
        put(ask, ask.layer(.1, 'fade', .3), (centre, y), word, 48, 130, SOFT, anchor='mm')
        better = min if key in ('against', 'place') else max
        top = better(r[key] for r in v['rows'])
        for i, row in enumerate(v['rows']):
            d = tell.layer(at, 'fade', .3)
            number(tell, d, (L+215 if not i else R-215, y+34), row[key], 96, s2.ACCENT if row[key] == top else s2.WHITE, 'ms')
    small(tell, tell.layer(.2, 'fade', .3), (L, 958), '黄緑は良いほう', 36, R-L)


def winners(ask, tell, v):
    """決勝点を決めた時間。0分から試合の終わりまでの線の上に、決めた所を光らせる。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['name'], 110, 560)
    week.flag(ask.layer(0, 'fade', 0), R-172, 256, v['club'], 88)
    for i, row in enumerate(v['rows']):
        y, at = 400+i*286, .1+2.7*i
        clock = row['clock'].replace("'", '')
        d = tell.layer(at, 'mask', .45) if i else ask.layer(0, 'fade', 0)
        block = tell if i else ask
        small(block, d, (L, y+6), f"{row['month']}月{row['date']}日　{row['rival']}戦", 46, 520, s2.WHITE)
        wide = number(block, d, (L-4, y+160), clock, 132, s2.ACCENT)
        put(block, d, (L+wide+14, y+134), '分', 66, 80)
        put(block, d, (R, y+8), '決勝ヘッド', 52, 300, s2.ACCENT, anchor='rm')
        number(block, d, (R, y+160), row['score'], 120, s2.WHITE, 'rs')
        block.layer(0 if not i else at, 'fade', 0 if not i else .3).rounded_rectangle((L, y+190, R, y+214), 12, fill=(255, 255, 255, 40))
        spot = L+(R-L)*min(1, sum(map(int, clock.split('+')))/96)

        def run(d, u, y=y, spot=spot):
            x = L+(spot-L)*s2.ease_out(u)
            d.rounded_rectangle((L, y+190, max(L+24, x), y+214), 12, fill=DIM)
            d.ellipse((x-20, y+182, x+20, y+222), fill=s2.ACCENT)
        tell.live(at, .9, run)
    small(tell, tell.layer(.2, 'fade', .3), (L, 948), '線は試合の時間。黄緑の丸が決めた所', 38, R-L)


def clutch(ask, tell, v):
    """終盤の決勝点の数だけ玉を並べ、2回決めた選手の分を光らせる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['least']}分から後の決勝点", 76, R-L)
    d = tell.layer(.3, 'mask', .45)
    wide = number(tell, d, (L-4, 520), v['late'], 190, s2.WHITE)
    put(tell, d, (L+wide+16, 484), '回', 84, 100)
    small(tell, d, (R, 484), '今季のリーグ全体', 48, 420, SOFT, 'rm')
    step = (R-L)/v['late']
    lit = sum(r['goals'] for r in v['rows'])
    for k in range(v['late']):
        x, size = L+k*step, step-12
        ask.layer(.2+.04*k, 'fade', .2).ellipse((x, 560, x+size, 560+size), fill=(255, 255, 255, 90))
        if k < lit:
            tell.layer(4.0+.15*k, 'fade', .2).ellipse((x, 560, x+size, 560+size), fill=s2.ACCENT)
    small(tell, tell.layer(3.8, 'fade', .3), (L, 688), '2回決めた選手', 46, R-L)
    for i, row in enumerate(v['rows']):
        y = 772+i*106
        d = tell.layer(4.0+.5*i, 'mask', .4)
        week.flag(d, L, y-36, row['club'], 72)
        put(tell, d, (L+164, y), row['name'], 66, 440, s2.ACCENT if not i else s2.WHITE)
        put(tell, d, (R, y+24), '回', 50, 60, SOFT, anchor='rs')
        number(tell, d, (R-62, y+30), row['goals'], 96, s2.ACCENT if not i else s2.WHITE, 'rs')


def entries(ask, tell, v):
    """試合ごとの出番。横が0分から90分で、出ていた所だけ色を付ける。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), v['name'], 84, 400)
    d = tell.layer(.9, 'mask', .45)
    for x, word, count, color in ((R-296, '先発', v['starts'], s2.WHITE), (R, '途中から', v['bench'], s2.ACCENT)):
        wide = number(tell, d, (x, 318), count, 84, color, 'rs')
        small(tell, d, (x-wide-12, 296), word, 42, 200, SOFT, 'rm')
    step, left = 560/len(v['rows']), L+306
    for i, row in enumerate(v['rows']):
        y, scored = 372+i*step, row['goals']
        d = ask.layer(.1+.05*i, 'fade', .2)
        small(ask, d, (L, y+step/2-4), row['rival'], 32, 296, s2.WHITE if scored else SOFT)
        d.rounded_rectangle((left, y+7, R, y+step-9), 8, fill=(255, 255, 255, 34))
        a, b = (left+(R-left)*row[k]/90 for k in ('into', 'out'))

        def bar(d, u, y=y, a=a, b=b, scored=scored):
            d.rounded_rectangle((a, y+7, max(a+8, a+(b-a)*s2.ease_out(u)), y+step-9), 6, fill=s2.ACCENT if scored else DIM)
        tell.live(.2+.1*i, .4, bar)
    small(tell, tell.layer(.2, 'fade', .3), (L, 956), '色の所が出ていた時間。黄緑は得点した試合', 36, R-L)


def swing(ask, tell, v):
    """決勝点が有る今と、無い時の勝点・順位・首位との差。"""
    week.flag(ask.layer(0, 'fade', .2), L, 252, v['club'], 80)
    put(ask, ask.layer(0, 'mask', .45), (L+184, 292), v['club'], 76, 500)
    top = v['leader']['points']
    for i, (word, points, place, at) in enumerate((('今', v['points'], v['place'], .1), ('2点が無ければ', v['less'], v['down'], 4.0))):
        y, color = 392+i*286, RED if i else s2.ACCENT
        d = tell.layer(at, 'mask', .45)
        block, rail = (tell, d) if i else (ask, ask.layer(.1, 'mask', .45))
        put(block, rail, (L, y+10), word, 62, 420, SOFT if i else s2.WHITE)
        ask.layer(.15+.1*i, 'fade', .3).rounded_rectangle((L, y+66, R, y+146), 16, fill=(255, 255, 255, 30))
        put(tell, d, (R, y+22), '位', 52, 60, SOFT, anchor='rs')
        wide = number(tell, d, (R-60, y+28), place, 100, color, 'rs')
        number(tell, d, (R-120-wide, y+28), points, 100, s2.WHITE, 'rs')
        small(tell, d, (R-250-wide, y+4), '勝点', 42, 100, SOFT, 'rm')
        end = L+(R-L)*points/top

        def bar(d, u, y=y, end=end, i=i):
            d.rounded_rectangle((L, y+66, L+max(32, (end-L)*s2.ease_out(u)), y+146), 16, fill=DIM if i else s2.ACCENT)
        tell.live(at+.1, .7, bar)
        small(tell, tell.layer(at+.5, 'fade', .3), (R, y+186), f"首位の{v['leader']['club']}と勝点{top-points}差", 44, R-L, s2.WHITE, 'rm')
    small(tell, tell.layer(4.2, 'fade', .3), (L, 948), '2試合とも引き分けだった場合の計算', 38, R-L)


def ironrun(ask, tell, v):
    """続けて先発した試合の大きな数字と、1試合ずつの玉。最後の1つだけ、先発を外れた試合。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['name'], 110, 560)
    week.flag(ask.layer(0, 'fade', 0), R-172, 256, v['club'], 88)
    wide = number(ask, ask.layer(0, 'fade', 0), (L-6, 580), v['run'], 270, s2.ACCENT)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+22, 470), '試合', 84, 220)
    put(ask, ask.layer(0, 'fade', 0), (L+wide+22, 556), '続けて先発', 76, 420)
    across, left = 17, L+158
    step, y = (R-86-left)/across, 654
    size = step-8
    for order, s in enumerate(v['seasons']):
        tall = -(-s['games']//across)*(size+8)
        small(tell, tell.layer(.1, 'fade', .2), (L, y+tall/2), f"{s['year']}-{(s['year']+1)%100:02d}", 38, 150)
        number(tell, tell.layer(.3+.5*order, 'fade', .2), (R, y+tall/2+22), s['starts'], 62, s2.ACCENT, 'rs')

        def balls(d, u, s=s, top=y):
            for k in range(round(u*s['games'])):
                x, yy = left+(k % across)*step, top+(k//across)*(size+8)
                if k < s['starts']:
                    d.ellipse((x, yy, x+size, yy+size), fill=s2.ACCENT)
                else:
                    d.ellipse((x+2, yy+2, x+size-2, yy+size-2), outline=RED, width=6)
        tell.live(.1+.5*order, .5, balls)
        y += tall+22
    small(tell, tell.layer(.2, 'fade', .3), (L, 956), '玉1つが1試合。赤い輪が、外れた試合', 36, R-L)


def everpresent(ask, tell, v):
    """同じ節の数の間に、先発した試合の多い4人。全部先発した1人だけ光る。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['run']}節のうち先発した数", 72, R-L)
    d = tell.layer(.4, 'mask', .45)
    small(tell, d, (L, 426), 'この間に先発した選手', 48, 470, SOFT)
    put(tell, d, (R, 456), '人', 60, 70, SOFT, anchor='rs')
    number(tell, d, (R-74, 462), v['people'], 130, s2.WHITE, 'rs')
    low = min(r['starts'] for r in v['rows'])-8
    for i, row in enumerate(v['rows']):
        y, mine = 548+i*104, row['name'] == v['name']
        at = 3.4 if mine else 1.4+.2*i
        d = ask.layer(.15+.1*i, 'fade', .3)
        week.flag(d, L, y-28, row['club'], 56)
        put(ask, d, (L+124, y), row['name'], 48, 372, s2.ACCENT if mine else SOFT)

        def bar(d, u, y=y, row=row, mine=mine):
            d.rounded_rectangle((620, y-26, 620+max(24, 170*(row['starts']-low)/(v['run']-low)*s2.ease_out(u)), y+26), 12, fill=s2.ACCENT if mine else DIM)
        tell.live(at, .6, bar)
        number(tell, tell.layer(at+.3, 'fade', .3), (R, y+30), row['starts'], 84, s2.ACCENT if mine else s2.WHITE, 'rs')
    small(tell, tell.layer(1.4, 'fade', .3), (L, 948), f'棒の左の端は{low}試合', 36, R-L)


def wholegame(ask, tell, v):
    """1試合を1マスにして、途中で交代した試合だけ色を落とす。"""
    small(ask, ask.layer(0, 'fade', .2), (L, 276), '1マスが1試合。暗いマスが途中交代', 44, R-L, s2.WHITE)
    across = 14
    step = (R-L)/across

    rail = ask.layer(.1, 'fade', .3)
    for k in range(v['run']):
        x, y = L+(k % across)*step, 330+(k//across)*58
        rail.rounded_rectangle((x+3, y+3, x+step-3, y+53), 9, fill=(255, 255, 255, 30))

    def cells(d, u):
        for k in range(round(u*v['run'])):
            x, y = L+(k % across)*step, 330+(k//across)*58
            d.rounded_rectangle((x+3, y+3, x+step-3, y+53), 9, fill=(255, 255, 255, 60) if k in v['offs'] else s2.ACCENT)
    tell.live(.1, 1.0, cells)
    for x, word, count, color, at in ((L, '途中で交代', len(v['offs']), s2.WHITE, .9), (L+400, '最後まで出場', v['full'], s2.ACCENT, 2.3)):
        d = tell.layer(at, 'mask', .45)
        small(tell, d, (x, 742), word, 50, 380, SOFT)
        wide = number(tell, d, (x-4, 930), count, 190, color)
        put(tell, d, (x+wide+12, 896), '試合', 60, 140)


def bookings(ask, tell, v):
    """季ごとの警告の枚数。5枚目の枠が出場停止。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), '1シーズンの警告', 80, R-L)
    wide, tall = 88, 122
    for i, row in enumerate(v['rows']):
        y = 392+i*180
        small(ask, ask.layer(.05+.1*i, 'fade', .3), (L, y+tall/2), f"{row['year']}-{(row['year']+1)%100:02d}", 48, 200, s2.WHITE)
        for k in range(5):
            x = L+226+k*(wide+20)
            d = ask.layer(.1+.1*i, 'fade', .3)
            d.rounded_rectangle((x, y, x+wide, y+tall), 12, fill=(255, 255, 255, 24), outline=RED if k == 4 else (255, 255, 255, 70), width=5 if k == 4 else 2)
            if k < row['yellow']:
                tell.layer(1.7+.25*i+.12*k, 'up', .25).rounded_rectangle((x, y, x+wide, y+tall), 12, fill=(255, 214, 10))
        number(tell, tell.layer(1.9+.25*i, 'fade', .3), (R, y+tall/2+34), row['yellow'], 96, s2.WHITE, 'rs')
    small(tell, tell.layer(.3, 'fade', .3), (L, 948), '赤い枠の5枚目で、1試合の出場停止', 40, R-L, s2.WHITE)


YELLOW = (255, 214, 10)


def reach(ask, tell, v):
    """2人の警告の枚数。最後の枠が出場停止。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 296), '今季の警告', 92, R-L)
    wide = (R-L-4*22)/v['limit']
    for i, row in enumerate(v['rows']):
        y = 372+i*286
        put(ask, ask.layer(0, 'fade', 0), (L, y+36), row['name'], 68, 500)
        number(ask, ask.layer(0, 'fade', 0), (R-58, y+66), row['yellow'], 100, s2.ACCENT, 'rs')
        put(ask, ask.layer(0, 'fade', 0), (R, y+58), '枚', 48, 60, SOFT, anchor='rs')
        for k in range(v['limit']):
            x, last = L+k*(wide+22), k == v['limit']-1
            box = (x, y+88, x+wide, y+248)
            ask.layer(0, 'fade', 0).rounded_rectangle(box, 14, fill=YELLOW if k < row['yellow'] else (255, 255, 255, 24), outline=RED if last else None, width=6)
            if last:
                put(tell, tell.layer(2.6+.3*i, 'up', .3), (x+wide/2, y+148), '出場', 44, wide-12, anchor='mm')
                put(tell, tell.layer(2.6+.3*i, 'up', .3), (x+wide/2, y+196), '停止', 44, wide-12, anchor='mm')
    small(tell, tell.layer(.3, 'fade', .3), (L, 950), f"{v['limit']}枚目で、次の1試合に出られない", 42, R-L, s2.WHITE)


def reachclubs(ask, tell, v):
    """あと1枚の選手の数を、クラブごとに黄色い札で並べる。1人だけのクラブはまとめる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), 'あと1枚の選手', 84, 620)
    d = tell.layer(.3, 'mask', .45)
    number(tell, d, (R-60, 330), v['held'], 96, s2.WHITE, 'rs')
    put(tell, d, (R, 324), '人', 54, 60, SOFT, anchor='rs')
    many, one = [r for r in v['rows'] if r['count'] > 1], [r for r in v['rows'] if r['count'] == 1]
    for i, row in enumerate(many[:4]):
        y, at, top = 398+i*128, 2.0+.35*i, not i
        d = ask.layer(.1+.1*i, 'fade', .3)          # 問いの間はクラブだけ見せる
        week.flag(d, L, y, row['club'], 68)
        put(ask, d, (L+152, y+36), row['club'], 52, 290)
        d = tell.layer(at, 'mask', .4)
        for k in range(row['count']):
            tell.layer(at+.1+.1*k, 'up', .25).rounded_rectangle((L+464+k*72, y-6, L+464+k*72+56, y+78), 9, fill=YELLOW)
        number(tell, d, (R, y+74), row['count'], 92, s2.ACCENT if top else s2.WHITE, 'rs')
    if one:
        y = 398+len(many[:4])*128+16
        d = tell.layer(3.4, 'fade', .3)
        small(tell, d, (L, y+18), f'1人ずつの{len(one)}クラブ', 42, R-L)
        for k, row in enumerate(one[:8]):
            week.flag(d, L+(k % 4)*((R-L)/4), y+62+(k//4)*84, row['club'], 60)


def cardtimes(ask, tell, v):
    """警告を受けた試合の出番。横が0分から試合の終わりで、黄色い札が警告の時間。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['name']}の警告", 84, R-L)
    left, end = L+270, R-14
    where = lambda t: left+(end-left)*min(t, 97)/97
    for k, word in ((0, '0分'), (45, '45'), (90, '90')):
        small(ask, ask.layer(.1, 'fade', .3), (where(k), 364), word, 32, 90, SOFT, 'mm')
    for i, row in enumerate(v['rows']):
        y = 432+i*126
        d = ask.layer(.1+.08*i, 'fade', .3)
        small(ask, d, (L, y+46), row['rival'], 40, 256, s2.WHITE)
        d.rounded_rectangle((left, y+26, end, y+66), 9, fill=(255, 255, 255, 34))

        def bar(d, u, y=y, row=row):
            a, b = where(row['into']), where(row['out'])
            d.rounded_rectangle((a, y+26, a+max(8, (b-a)*s2.ease_out(u)), y+66), 9, fill=DIM)
        tell.live(.3+.15*i, .4, bar)
        extra = sum(map(int, row['clock'].split('+')))
        x = where(extra)
        d = tell.layer(1.6+.4*i, 'up', .3)
        d.rounded_rectangle((x-17, y+16, x+17, y+76), 7, fill=YELLOW)
        number(tell, d, (x+16, y+8), f"{row['clock']}分"[:-1], 44, s2.ACCENT if extra >= 89 else s2.WHITE, 'rs')
    small(tell, tell.layer(.3, 'fade', .3), (L, 956), '灰色が出ていた時間。黄色が警告を受けた分', 38, R-L)


def banned(ask, tell, v):
    """次の試合で警告を受けると、その次の試合が出場停止になる流れ。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['limit']}枚目を受けると", 84, R-L)
    for i, row in enumerate(v['rows']):
        y, block, at = 372+i*300, tell if i else ask, 2.6 if i else .1
        d = block.layer(at, 'up' if i else 'mask', .45)
        d.rounded_rectangle((L, y, R, y+222), 22, fill=(255, 255, 255, 30), outline=RED if i else (255, 255, 255, 70), width=6 if i else 2)
        small(block, d, (L+34, y+52), row['day'], 46, 330, SOFT)
        week.flag(d, L+34, y+106, row['rival'], 76)
        put(block, d, (L+196, y+146), row['rival'], 66, 330)
        if i:
            put(block, d, (R-34, y+112), '出場停止', 66, 280, (255, 120, 120), anchor='rm')
        else:
            tell.layer(1.0, 'up', .3).rounded_rectangle((R-150, y+46, R-60, y+176), 12, fill=YELLOW)
    d = tell.layer(2.3, 'fade', .3)
    d.polygon(((L+R)/2-34, 610, (L+R)/2+34, 610, (L+R)/2, 654), fill=s2.WHITE)
    small(tell, tell.layer(3.4, 'fade', .3), (L, 950), '日付は日本時間。リーグ戦の1試合だけ', 40, R-L)


YEAR_ROWS, YEAR_STEP = 8, .36


def startrow(ask, tell, v):
    """全試合を1つずつの四角で並べ、先発だけ光らせる。最後の月の先発0を大きく。下に監督の話を2つ。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 300), v['name'], 110, 560)
    small(ask, ask.layer(0, 'fade', 0), (R, 304), v['club'], 46, 320, s2.WHITE, 'rm')
    put(ask, ask.layer(0, 'fade', 0), (L, 470), f"{v['month']}月の先発", 84, 420, SOFT)
    put(ask, ask.layer(0, 'fade', 0), (R, 500), '試合', 72, 160, anchor='rs')
    number(ask, ask.layer(0, 'fade', 0), (R-170, 512), 0, 220, RED, 'rs')
    step = (R-L)/len(v['games'])
    for i, game in enumerate(v['games']):
        x = L+i*step
        d = ask.layer(0, 'fade', 0)
        d.rounded_rectangle((x+3, 570, x+step-3, 640), 10, fill=s2.ACCENT if game['start'] else (255, 255, 255, 40))
        if not i or v['games'][i-1]['month'] != game['month']:
            small(ask, d, (x+4, 668), f"{game['month']}月", 36, 2*step, s2.WHITE if game['month'] == v['month'] else SOFT)
    small(ask, ask.layer(0, 'fade', 0), (R, 716), '黄緑が先発した試合', 36, 420, anchor='rm')
    for i, (word, at) in enumerate((('身長は問題', .3), ('プレーには満足', 5.2))):
        y, d = 760+i*104, tell.layer(at, 'up', .4)
        d.rounded_rectangle((L, y, R, y+88), 20, fill=s2.WHITE if i else (196, 70, 84))
        small(tell, d, (L+32, y+45), '監督の話', 38, 170, (70, 82, 112) if i else s2.WHITE)
        put(tell, d, (R-32, y+45), word, 58, R-L-250, (12, 20, 48) if i else s2.WHITE, anchor='rm')


def headshots(ask, tell, v):
    """相手のヘディングのシュートの本数を、いる時間・いない時間・平均の3本の棒で比べる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), 'ヘディングで打たれた数', 78, R-L)
    small(ask, ask.layer(0, 'fade', .2), (L, 356), '90分あたり', 44, R-L)
    most = max(row['each'] for row in v['rows'])
    for i, row in enumerate(v['rows']):
        y, mine = 420+i*184, i == 0
        put(ask, ask.layer(.1+.1*i, 'fade', .3), (L, y+26), row['name'], 60, 500, s2.ACCENT if mine else s2.WHITE)
        ask.layer(.1+.1*i, 'wipe', .4).rounded_rectangle((L, y+66, R-240, y+134), 14, fill=(255, 255, 255, 26))
        at = (1.2, 3.6, 5.6)[i]

        def bar(d, u, row=row, y=y, mine=mine):
            d.rounded_rectangle((L, y+66, L+max(28, (R-240-L)*row['each']/most*s2.ease_out(u)), y+134), 14, fill=s2.ACCENT if mine else DIM)
        tell.live(at, .7, bar)
        d = tell.layer(at+.2, 'fade', .3)
        number(tell, d, (R-62, y+136), format(row['each'], '.1f'), 110, s2.ACCENT if mine else s2.WHITE, 'rs')
        put(tell, d, (R, y+130), '本', 48, 56, SOFT, anchor='rs')


def headgoals(ask, tell, v):
    """ヘディングの失点を1つずつ。下に、コーナーキックからと流れの中からの数。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), 'ヘディングの失点', 84, 640)
    d = tell.layer(.3, 'mask', .45)
    number(tell, d, (R-66, 330), len(v['rows']), 110, s2.WHITE, 'rs')
    put(tell, d, (R, 322), 'つ', 56, 62, SOFT, anchor='rs')
    for i, row in enumerate(v['rows']):
        y = 372+i*112
        d = ask.layer(.1+.1*i, 'mask', .45)
        week.flag(d, L, y+10, row['rival'], 70)
        put(ask, d, (L+166, y+26), f"{row['rival']}戦", 50, 380)
        small(ask, d, (L+166, y+76), f"{row['day']} {row['clock']}分・{v['who']}は{'出場中' if row['on'] else '控え'}", 36, 420)
        d = tell.layer(2.8+.35*i if row['corner'] else 5.2, 'up', .35)
        d.rounded_rectangle((R-262, y+12, R, y+84), 36, fill=s2.WHITE if row['corner'] else s2.ACCENT)
        small(tell, d, (R-131, y+48), 'コーナーから' if row['corner'] else 'クロスから', 40, 230, (12, 20, 48), 'mm')
    many, half = sum(r['corner'] for r in v['rows']), (R-L-20)/2
    for k, (word, count, at) in enumerate((('コーナー', many, 4.0), ('流れの中', len(v['rows'])-many, 5.4))):
        x, d = L+k*(half+20), tell.layer(at, 'up', .4)
        d.rounded_rectangle((x, 830, x+half, 960), 24, fill=(12, 20, 48, 190))
        put(tell, d, (x+28, 896), word, 58, half-190)
        number(tell, d, (x+half-28, 944), count, 130, s2.ACCENT if k else s2.WHITE, 'rs')


def starts(ask, tell, v):
    """先発した試合とほかの試合の結果を丸で並べ、1試合あたりの勝点を比べる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), v.get('title') or f"{v['who']}の先発とチームの結果", 76, R-L)
    size = min(76, (R-L)/max(r['games'] for r in v['rows'])-10)
    for i, row in enumerate(v['rows']):
        y, mine, at = 384+i*300, i == 0, .3+3.4*i
        put(ask, ask.layer(.1+.1*i, 'mask', .45), (L, y+24), f"{row['name']}（{row['games']}）", 60, 520, s2.ACCENT if mine else s2.WHITE)
        put(tell, tell.layer(at, 'mask', .4), (R, y+24), record(row), 60, 330, anchor='rm')
        for k, mark in enumerate(sorted(row['marks'], key='WDL'.index)):
            x, (word, fill, ink) = L+k*(size+10), base.MARK[mark]
            ask.layer(.1+.1*i, 'fade', .3).ellipse((x, y+74, x+size, y+74+size), fill=(255, 255, 255, 26))
            d = tell.layer(at+.1+.06*k, 'fade', .2)
            d.ellipse((x, y+74, x+size, y+74+size), fill=fill)
            small(tell, d, (x+size/2, y+73+size/2), word, 48, size, ink, 'mm')
        d = tell.layer(at+.7, 'fade', .3)
        put(tell, d, (L, y+214), '1試合あたりの勝点', 48, 480, SOFT)
        number(tell, d, (R, y+252), format(row['each'], '.2f'), 100, s2.ACCENT if mine else s2.WHITE, 'rs')


def goalline(ask, tell, v):
    """全試合の得点を、試合ごとに四角で積む。主力が出た試合は光らせ、離脱後は赤で囲う。"""
    put(ask, ask.layer(0, 'fade', 0), (L, 296), f"{v['club']}の得点", 92, R-L)
    step, floor = (R-L)/len(v['games']), 862
    size, gone = step-8, next(i for i, g in enumerate(v['games']) if not g['played'])
    ask.layer(0, 'fade', 0).rounded_rectangle((L+gone*step-2, 556, R+6, floor+50), 16, fill=(196, 70, 84, 60), outline=RED, width=4)
    for i, game in enumerate(v['games']):
        x, d = L+i*step+4, ask.layer(0, 'fade', 0) if game['played'] else tell.layer(2.6+.2*(i-gone), 'fade', .3)
        for k in range(game['scored']):
            y = floor-(k+1)*42
            d.rounded_rectangle((x, y, x+size, y+36), 8, fill=s2.ACCENT if game['played'] else s2.WHITE)
        d.rounded_rectangle((x, floor+2, x+size, floor+8), 3, fill=(255, 255, 255, 120))
        small(ask, d, (x+size/2, floor+30), str(game['scored']), 38, step, s2.WHITE, 'mm')
    small(ask, ask.layer(0, 'fade', 0), (L, 368), f"{v['who']}が出た{gone}試合", 42, 420)
    number(ask, ask.layer(0, 'fade', 0), (L-2, 512), v['full'], 124, s2.ACCENT)
    put(ask, ask.layer(0, 'fade', 0), (L+146, 488), '点', 60, 70)
    small(ask, ask.layer(0, 'fade', 0), (R, 368), f"離脱後の{len(v['games'])-gone}試合", 42, 330, s2.WHITE, 'rm')
    d = tell.layer(2.6, 'up', .4)
    number(tell, d, (R-80, 512), v['other'], 124, RED, 'rs')
    put(tell, d, (R, 488), '点', 60, 70, anchor='rm')
    small(tell, tell.layer(.3, 'fade', .3), (L, 944), '四角1つが1点。左から開幕の順', 40, R-L)


def involved(ask, tell, v):
    """チームの得点を1点ずつ並べ、本人の得点とアシストの分だけ色を変える。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), f"{v['total']}点の内わけ", 84, R-L)
    small(ask, ask.layer(0, 'fade', .2), (L, 356), f"{v['who']}が出た試合の、チームの得点", 42, R-L)
    wide = 10
    step = (R-L)/wide
    size, mine = step-12, v['goals']+v['assists']
    for k in range(v['total']):
        x, y = L+(k % wide)*step+6, 410+(k//wide)*(step+4)
        ask.layer(.1+.01*k, 'fade', .3).rounded_rectangle((x, y, x+size, y+size), 12, fill=(255, 255, 255, 60))
        if k < mine:
            goal = k < v['goals']
            tell.layer((.6 if goal else 3.2)+.12*(k if goal else k-v['goals']), 'up', .25).rounded_rectangle((x, y, x+size, y+size), 12, fill=s2.ACCENT if goal else s2.WHITE)
    top = 410+-(-v['total']//wide)*(step+4)+26
    for i, (word, count, at, fill) in enumerate((('得点', v['goals'], .6, s2.ACCENT), ('アシスト', v['assists'], 3.2, s2.WHITE))):
        x, d = L+i*(R-L)*.42, tell.layer(at, 'up', .35)
        d.rounded_rectangle((x, top+12, x+40, top+52), 8, fill=fill)
        put(tell, d, (x+56, top+34), word, 56, 230)
        number(tell, d, (x+(250 if not i else 400), top+66), count, 100, fill, 'rs')
    d = tell.layer(6.2, 'up', .4)
    d.rounded_rectangle((L, 850, R, 960), 26, fill=(12, 20, 48, 190))
    put(tell, d, (L+32, 906), f"{v['who']}が関わった得点", 56, 520)
    number(tell, d, (R-84, 948), mine, 112, s2.ACCENT, 'rs')
    put(tell, d, (R-28, 942), '点', 50, 56, anchor='rs')


def drop(ask, tell, v):
    """離脱の前と後の1試合あたりの本数を、上下の棒で比べる。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), '1試合あたりの本数', 84, R-L)
    for i, row in enumerate(v['rows']):
        y, at = 372+i*300, (.3, 5.0)[i]
        put(ask, ask.layer(.1+.1*i, 'mask', .45), (L, y+28), row['name'], 64, 500)
        for k, (word, key) in enumerate(((f"{v['who']}が出た試合", 'before'), ('離脱後', 'after'))):
            line, when = y+78+k*106, at+(1.6 if k else 0)
            small(ask, ask.layer(.1+.1*i, 'fade', .3), (L, line+10), word, 38, 420, s2.ACCENT if not k else RED)
            ask.layer(.1+.1*i, 'wipe', .4).rounded_rectangle((L, line+34, R-240, line+84), 12, fill=(255, 255, 255, 26))

            def bar(d, u, row=row, key=key, line=line, k=k):
                d.rounded_rectangle((L, line+34, L+max(28, (R-240-L)*row[key]/row['before']*s2.ease_out(u)), line+84), 12, fill=RED if k else s2.ACCENT)
            tell.live(when, .7, bar)
            d = tell.layer(when+.2, 'fade', .3)
            number(tell, d, (R-62, line+86), format(row[key], '.1f'), 92, RED if k else s2.ACCENT, 'rs')
            put(tell, d, (R, line+82), '本', 46, 56, SOFT, anchor='rs')


def yearrace(ask, tell, v):
    """1年のゴールを決めた順に積む。start 点目の次から stop 点目までを、問いの頭から動かす。上から8人だけ出す。"""
    rows, start, stop = v['rows'], v['start'], v['stop']
    marks, orders = week.race_orders(rows)
    put(ask, ask.layer(0, 'fade', 0), (L, 290), f"{v['year']}年の日本人ゴール", 68, R-L)
    left, top, step = L+404, 424, 65
    cell = min(78, (R-left-64)/max(len(r['days']) for r in rows))
    pace = min(YEAR_STEP, 4/(stop-start))
    lag = .5 if start else 0          # 最初の画面を空にしない
    end = lag+pace*(stop-start)+.2
    font, digits = s2.jp(44, 'Black'), s2.num(56)

    def draw(d, u):
        now = u*end
        k = stop if u >= 1 else start+min(stop-start, max(0, int((now-lag)/pace)+1)) if now >= lag else start
        month = int(marks[max(0, k-1)][0][5:7])
        d.text((L, 374), f'{month}月', font=s2.jp(56, 'Black'), fill=s2.WHITE, anchor='lm')
        d.text((R-52, 398), str(k), font=s2.num(92), fill=s2.ACCENT, anchor='rs')
        d.text((R, 392), '点', font=s2.jp(44, 'Black'), fill=SOFT, anchor='rs')
        if not k:
            return
        moved = 1 if u >= 1 or k == start else s2.ease_out(s2.clamp((now-lag-pace*(k-start-1))/(pace*.8)))
        before, after = orders[k-1], orders[k]
        for place, i in enumerate(after):
            row, was = rows[i], before.index(i) if i in before else place
            at = was+(place-was)*moved
            if at > YEAR_ROWS-.5:
                continue
            y, lead = top+step*at+step/2, not place
            count = sum(m[1] == i for m in marks[:k])
            week.flag(d, L, round(y-20), row['club'], 40)
            size = font
            while d.textlength(row['name'], font=size) > left-L-104:
                size = s2.jp(size.size-2, 'Black')
            d.text((L+92, y), row['name'], font=size, fill=s2.ACCENT if lead else s2.WHITE, anchor='lm')
            for n in range(count):
                part = moved if marks[k-1][1] == i and n == count-1 else 1
                x = left+cell*n
                d.rounded_rectangle((x, y-22, x+max(6, (cell-6)*part), y+22), 8, fill=s2.ACCENT if lead else DIM)
            d.text((left+cell*count+10, y+1), str(count), font=digits, fill=s2.ACCENT if lead else s2.WHITE, anchor='lm')
    ask.live(0, end, draw)
    for place, i in enumerate(orders[stop][:YEAR_ROWS]):
        ask.note(ruler(), (L+92, top+step*place+step/2), rows[i]['name'][:4], s2.jp(40, 'Black'), 'lm', 'national_fact')
    ask.note(ruler(), (R-52, 398), str(stop), s2.num(92), 'rs', 'national_fact')
    rest = len(orders[stop])-YEAR_ROWS
    small(ask, ask.layer(0, 'fade', 0), (L, 966), f'四角1つが1点。5大リーグの全{len(marks)}点'+(f'（ほか{rest}人）' if rest > 0 else ''), 36, R-L)


def yearworth(ask, tell, v):
    """ゴールで増やした勝ち点の上から5人。下の順位から出し、1位は答えの中で出す。"""
    put(ask, ask.layer(0, 'mask', .45), (L, 290), '増やした勝ち点', 88, R-L)
    top = v['rows'][0]['worth']
    for i, row in enumerate(v['rows']):
        y, block, at = 408+i*98, ask if i else tell, .1+.12*(len(v['rows'])-i) if i else .2
        color = s2.WHITE if i else s2.ACCENT
        d = block.layer(at, 'mask', .4)
        week.flag(d, L, y-30, row['club'], 60)
        put(block, d, (L+136, y), row['name'], 52, 330, color)
        number(block, d, (R, y+32), f"+{row['worth']}", 86, color, 'rs')

        def bar(d, u, y=y, row=row, i=i):
            d.rounded_rectangle((L+486, y-24, L+486+max(20, 200*row['worth']/top*s2.ease_out(u)), y+24), 10, fill=DIM if i else s2.ACCENT)
        block.live(at, .5, bar)
    d = tell.layer(3.2, 'up', .4)
    d.rounded_rectangle((L, 888, R, 966), 38, fill=s2.WHITE)
    put(tell, d, ((L+R)/2, 927), v['ask'], 48, R-L-60, (12, 20, 48), anchor='mm')


SCENES = dict(goalline=goalline, involved=involved, drop=drop, startrow=startrow, headshots=headshots, headgoals=headgoals, starts=starts, yearrace=yearrace, yearworth=yearworth, reach=reach, reachclubs=reachclubs, cardtimes=cardtimes, banned=banned, winners=winners, clutch=clutch, entries=entries, swing=swing, ironrun=ironrun, everpresent=everpresent, wholegame=wholegame, bookings=bookings, versus=versus, odds=odds, stops=stops, sides=sides, ladder=ladder, tiers=tiers, dropped=dropped, scored=scored, earned=earned, rivals=rivals, report=report, lineup=lineup, compare=compare, wins=wins, faced=faced, streak=streak, split=split, draws=draws, keeper=keeper, count=count, field=field, team=team, nextgame=nextgame, rate=rate, half=half, each=each, average=average, pitch=pitch, dots=dots, more=more)
CUES = dict(goalline=[(2.6, 'stop', 'a', -6)], involved=[(.6, 'pop', 'a', -9), (3.2, 'rise', 'a', -10), (6.2, 'pop', 'a', -9)], drop=[(.3, 'rise', 'a', -10), (1.9, 'stop', 'a', -6), (5.0, 'rise', 'a', -10)],
            startrow=[(.3, 'stop', 'a', -6), (5.2, 'pop', 'a', -9)], headshots=[(1.2, 'rise', 'a', -10), (3.6, 'rise', 'a', -10)], headgoals=[(2.8, 'pop', 'a', -9), (5.2, 'stop', 'a', -6)], starts=[(.3, 'rise', 'a', -11), (3.7, 'rise', 'a', -11)],
            yearrace=[(.3, 'rise', 'a', -11)], yearworth=[(.2, 'pop', 'a', -9)], reach=[(2.6, 'stop', 'a', -6)], reachclubs=[(.3, 'rise', 'a', -10), (2.0, 'pop', 'a', -9)], cardtimes=[(1.6+.4*i, 'pop', 'a', -10) for i in range(4)], banned=[(1.0, 'pop', 'a', -9), (2.6, 'stop', 'a', -6)],
            winners=[(2.8, 'pop', 'a', -9)], clutch=[(.3, 'rise', 'a', -10), (4.0, 'pop', 'a', -9)], entries=[(.2, 'rise', 'a', -11)], swing=[(.2, 'rise', 'a', -10), (4.0, 'stop', 'a', -6)],
            ironrun=[(.1, 'rise', 'a', -11)], everpresent=[(.4, 'pop', 'a', -9), (3.4, 'stop', 'a', -6)], wholegame=[(.1, 'rise', 'a', -11), (2.3, 'pop', 'a', -9)], bookings=[(1.7, 'pop', 'a', -9)],
            versus=[(.3, 'pop', 'a', -9)], odds=[(.5, 'rise', 'a', -10), (3.4, 'pop', 'a', -9)], stops=[(.6, 'rise', 'a', -10), (2.6, 'stop', 'a', -6)], sides=[(.8, 'pop', 'a', -9), (3.0, 'pop', 'a', -9)],
            ladder=[(.1, 'rise', 'a', -11)], tiers=[(.3, 'rise', 'a', -11), (3.2, 'pop', 'a', -9)], dropped=[(1.6, 'pop', 'a', -9), (3.4, 'rise', 'a', -10)], scored=[(2.4, 'pop', 'a', -9)],
            earned=[(.1, 'rise', 'a', -11), (.9, 'pop', 'a', -9)], rivals=[(.2, 'rise', 'a', -11), (4.6, 'pop', 'a', -9)], report=[(.8, 'pop', 'a', -9), (6.0, 'stop', 'a', -6)],
            lineup=[(.1, 'rise', 'a', -11)], compare=[(2.6, 'pop', 'a', -9), (4.6, 'stop', 'a', -6)], wins=[(.7, 'pop', 'a', -9), (1.2, 'pop', 'a', -9), (4.2, 'stop', 'a', -6)], faced=[(1.5, 'rise', 'a', -10), (4.2, 'pop', 'a', -9)],
            streak=[(.1, 'rise', 'a', -11), (3.8, 'stop', 'a', -6)], split=[(.4, 'pop', 'a', -9), (5.0, 'pop', 'a', -9)], draws=[(1.0, 'rise', 'a', -10)], keeper=[(.9, 'pop', 'a', -9), (3.6, 'rise', 'a', -10)],
            count=[(.3, 'rise', 'a', -10)], field=[(.2, 'pop', 'a', -9), (1.6, 'pop', 'a', -9)], team=[(.1, 'rise', 'a', -10)], nextgame=[(.1, 'stop', 'a', -6), (3.0, 'pop', 'a', -9)],
            half=[(.3, 'rise', 'a', -10)], each=[(1.5, 'pop', 'a', -9)], rate=[(2.4+.25*i, 'pop', 'a', -10) for i in range(3)], average=[(.1, 'rise', 'a', -10), (2.4, 'stop', 'a', -4)],
            pitch=[(3.3+.2*i, 'pop', 'a', -9) for i in range(4)], dots=[(2.6, 'rise', 'a', -11), (5.2, 'rise', 'a', -9)],
            more=[(3.2, 'pop', 'a', -8)])
SCENES['numbers'] = __import__('long_link').numbers
base.SCENES.update(SCENES)
base.CUES.update(CUES)
frame = base.frame
track_cues = base.track_cues
