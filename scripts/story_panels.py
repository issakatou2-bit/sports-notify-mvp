"""長編の札。週まとめと共通の座標、動き、文字、色を使う。"""
from longform_v2_week import X0, X1, Y0, Y1, SOFT, s2, glass, heading, text, places


def draw(st, v):
    kind, rows = v['chart'], v['data']
    if kind in ('lineup','film'):
        import story_scenes
        return story_scenes.DRAW[kind](st, v)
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
            text(st.layer(.2),(X0+60+480*j,top+60),row[0],48,460,color)
            prev = None
            for i,n in enumerate(row[1:]):
                x = X0+115+i*(X1-X0-230)/(len(labels)-1)
                if n == '休':
                    prev = None
                    continue
                y = Y1-160-float(n)/maximum*300
                d = st.layer(.25+.13*i,'fade')
                if prev:
                    d.line((*prev,x,y),fill=color,width=8)
                d.ellipse((x-13,y-13,x+13,y+13),fill=color)
                above = j == 0
                if len(series)==2 and series[1-j][i+1]!='休':
                    other = float(series[1-j][i+1])
                    above = float(n)>other or (float(n)==other and j==0)
                text(d,(x,y+(-39 if above else 39)),n,38,100,color,'Black','mm')
                prev = x,y
    elif kind=='games':
        cols = (len(rows)+1)//2
        w = (X1-X0)//cols
        for i,(label,n) in enumerate(rows):
            x,y = X0+i%cols*w,top+i//cols*322
            d = st.layer(.2+.08*i)
            glass(d,(x,y,x+w-10,y+305),n=='0')
            text(d,(x+w/2-5,y+74),label,38,w-32,SOFT,anchor='mm')
            text(d,(x+w/2-5,y+193),n,98,w-30,s2.ACCENT if n=='0' else s2.WHITE,'Black','mm')
    else:
        scale = max([float(r[1]) for r in rows]+[.001]) if kind!='table' else None
        for i,((y,h),row) in enumerate(zip(places(top,Y1,len(rows),10,205),rows)):
            d = st.layer(.15+i*.09)
            glass(d,(X0,y,X1,y+h),i==0,16)
            cy = y+h/2
            if kind=='table':
                w = (X1-X0)/len(row)
                for j,item in enumerate(row):
                    text(d,(X0+w*(j+.5),cy),item,min(66,int(h*.62)),w-34,
                         s2.ACCENT if i==0 else s2.WHITE,'Bold','mm')
                continue
            name,n = row
            text(d,(X0+38,cy),name,42,300)
            x = X0+350
            end = x+770*float(n)/scale
            d.line((x,cy,x+770,cy),fill=SOFT,width=2)
            if kind=='bars':
                d.rounded_rectangle((x,cy-14,max(x+1,end),cy+14),9,fill=colors[0])
            else:
                d.ellipse((end-16,cy-16,end+16,cy+16),fill=colors[1])
            text(d,(X1-38,cy),n,44,160,colors[0],'Black','rm')
