"""長編の札。週まとめと共通の座標、動き、文字、色を使う。"""
import re

import fact_motion as fm
from longform_v2_week import v2, X0, X1, Y0, Y1, SOFT, s2, glass, heading, text, places


def quantity(word, k):
    match = re.fullmatch(r'(約?)(\d+(?:\.\d+)?)([%％本点個人勝回枚打席試合]*)', word)
    if not match or re.fullmatch(r'(?:19|20)\d{2}', word):
        return word
    prefix, value, unit = match.groups()
    return prefix + fm.counted(value, unit, k) + unit


def number(st, d, xy, word, size, width, color, weight, anchor, *, innings=False):
    # 最終値で字の大きさを固定。途中値は画像だけに描き、照合には元の値を渡す。
    # 投球回の .1 と .2 はアウト数。小数として刻むと存在しない回数になる。
    if st.moving and not innings and quantity(word, 0) != word:
        font, _ = v2.fit(d, word, size, width, weight, 22)
        st.numbers.append((xy, word, font, width, color, anchor))
    else:
        text(d, xy, word, size, width, color, weight, anchor)


def animate(im, st, elapsed, keep):
    k = fm.grow(elapsed + fm.GROW[0])
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    if hasattr(st, 'underline'):
        d.rounded_rectangle((X0, Y0+76, X0+max(8, st.underline*k), Y0+83), 3, fill=s2.ACCENT)
    for xy, word, font, width, color, anchor in st.numbers:
        shown = quantity(word, k)
        if font.getlength(shown) > width:
            raise ValueError('途中の値が札の幅を超えます ' + shown)
        d.text(xy, shown, font=font, fill=color, anchor=anchor)
    im.info['fact_values'] = [entry[1] for entry in st.numbers]
    for x, cy, end in st.bars:
        d.rounded_rectangle((x, cy-14, x+max(1, (end-x)*k), cy+14), 9, fill=s2.ACCENT)
    # 月ごとに点へ到達してから値を置く。休みをまたぐ線は結ばない。
    for j, (name, color, points) in enumerate(st.series):
        dim = .26*(1-keep[j])
        tone = tuple(round(c+(g-c)*dim) for c,g in zip(color,fm.GROUND))
        text(d, (X0+60+480*j,Y0+170), name, 48, 460, tone)
        edge = X0+115+(X1-X0-230)*min(1, elapsed/.95)
        for prev, x, y, n, offset in points:
            if prev and prev[0] < edge:
                u = min(1, (edge-prev[0])/(x-prev[0]))
                d.line((*prev, prev[0]+(x-prev[0])*u, prev[1]+(y-prev[1])*u), fill=tone, width=8)
            if x <= edge:
                d.ellipse((x-13,y-13,x+13,y+13), fill=tone)
                text(d, (x,y+offset), n, 38, 100, tone, 'Black', 'mm')
    return k < 1 or bool(st.series and elapsed < .95)


def draw(st, v):
    kind, rows = v['chart'], v['data']
    if kind in ('lineup','film'):
        import story_scenes
        return story_scenes.DRAW[kind](st, v)
    waiting = v.get('_waiting')
    follow = v.get('_follow')
    st.moving = follow and not waiting
    st.numbers, st.bars, st.series = [], [], []
    # 順位や投球回は数えないので、1枚札では従来の題の下線だけを伸ばす。
    if kind == 'big' and st.moving:
        d = st.layer()
        st.underline = text(d, (X0,Y0+34), v['title'], 56, X1-X0, s2.WHITE, 'Black')
    else:
        heading(st, v['title'])
    top = Y0+110
    colors = (s2.ACCENT, (128,215,255), (255,185,152))
    if kind in ('big','pair','triple'):
        assert len(rows)=={'big':1,'pair':2,'triple':3}[kind]
        w = (X1-X0+20)//len(rows)
        for i,(label,value,detail) in enumerate(rows):
            x = X0+i*w
            mid = x+(w-20)/2
            d = st.layer(.2+i*.22)
            glass(d,(x,top,x+w-20,Y1),True)
            for y,word,size,c in [(115,label,68,s2.WHITE),(317,value,242,colors[i]),(525,detail,52,SOFT)]:
                if waiting and (y != 115 or any(c.isdigit() for c in word)):
                    if y == 317:
                        text(d,(mid,top+y),'？',140,w-80,SOFT,'Black','mm')
                    continue
                if y == 317:
                    number(st,d,(mid,top+y),word,size,w-80,c,'Black','mm',
                           innings='投球回' in label or '投球回' in v['title'])
                else:
                    text(d,(mid,top+y),word,size,w-80,c,'Black','mm')
    elif kind=='months':
        labels,*series = rows
        maximum = max(1,max(float(n) for row in series for n in row[1:] if n!="休"))
        glass(st.layer(.1),(X0,top,X1,Y1))
        for i,label in enumerate(labels):
            x = X0+115+i*(X1-X0-230)/(len(labels)-1)
            text(st.layer(.2),(x,Y1-55),label,42,145,SOFT,anchor='mm')
        for j,row in enumerate(series):
            color = colors[j]
            if st.moving:
                points = []
                st.series.append((row[0], color, points))
            else:
                text(st.layer(.2),(X0+60+480*j,top+60),row[0],48,460,color)
            if waiting:
                continue
            prev = None
            for i,n in enumerate(row[1:]):
                x = X0+115+i*(X1-X0-230)/(len(labels)-1)
                if n == '休':
                    prev = None
                    continue
                y = Y1-160-float(n)/maximum*300
                above = j == 0
                if len(series)==2 and series[1-j][i+1]!='休':
                    other = float(series[1-j][i+1])
                    above = float(n)>other or (float(n)==other and j==0)
                offset = -39 if above else 39
                if st.moving:
                    points.append((prev, x, y, n, offset))
                else:
                    d = st.layer(.25+.13*i,'fade')
                    if prev:
                        d.line((*prev,x,y),fill=color,width=8)
                    d.ellipse((x-13,y-13,x+13,y+13),fill=color)
                    text(d,(x,y+offset),n,38,100,color,'Black','mm')
                prev = x,y
    elif kind=='games':
        cols = (len(rows)+1)//2
        w = (X1-X0)//cols
        for i,(label,n) in enumerate(rows):
            x,y = X0+i%cols*w,top+i//cols*322
            d = st.layer(.2+.08*i)
            glass(d,(x,y,x+w-10,y+305),not waiting and n=='0')
            text(d,(x+w/2-5,y+74),label,38,w-32,SOFT,anchor='mm')
            if waiting:
                n = '？'
            number(st,d,(x+w/2-5,y+193),n,98,w-30,s2.ACCENT if n=='0' else s2.WHITE,'Black','mm')
    else:
        scale = max([float(r[1]) for r in rows]+[.001]) if kind!='table' else None
        for i,((y,h),row) in enumerate(zip(places(top,Y1,len(rows),10,205),rows)):
            d = st.layer(.15+i*.09)
            glass(d,(X0,y,X1,y+h),i==0 and not follow,16)
            cy = y+h/2
            if kind=='table':
                w = (X1-X0)/len(row)
                for j,item in enumerate(row):
                    if waiting and i and (j or any(c.isdigit() for c in item)):
                        item = '？'
                    number(st,d,(X0+w*(j+.5),cy),item,min(66,int(h*.62)),w-34,
                         s2.ACCENT if i==0 and not follow else s2.WHITE,'Bold','mm',
                         innings='投球回' in rows[0][j] and '打席' not in item)
                continue
            name,n = row
            text(d,(X0+38,cy),name,42,300)
            if waiting:
                text(d,(X1-38,cy),'？',44,160,SOFT,'Black','rm')
                continue
            x = X0+350
            end = x+770*float(n)/scale
            d.line((x,cy,x+770,cy),fill=SOFT,width=2)
            if kind == 'bars' and st.moving:
                st.bars.append((x, cy, end))
            elif kind=='bars':
                d.rounded_rectangle((x,cy-14,max(x+1,end),cy+14),9,fill=colors[0])
            else:
                d.ellipse((end-16,cy-16,end+16,cy+16),fill=colors[1])
            number(st,d,(X1-38,cy),n,44,160,colors[0],'Black','rm')
