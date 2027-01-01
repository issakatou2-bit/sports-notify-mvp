"""欧州サッカーv5「ピッチとマフラー」。207の形/色/時刻表、実材料のみ。

既存v4の関数・書体・色は変更しない。幅と字の実際の箱を測り、入らなければ停止する。
"""

import short_common
import motion
from functools import lru_cache
import math
import os
from pathlib import Path
import re

from PIL import Image, ImageColor, ImageDraw
from PIL import ImageFont
import soccer_look
soccer_look.activate()
import review_render_v3 as r3
import soccer_v4_cards as original
import club_display_names

L,R=72,r3.SAFE_RIGHT
TOP,BOTTOM=236,1150
SLANT=.21
PITCH=(8,27,21)
GRASS=(12,36,28)
CHALK=(240,246,240)
LIME=(196,244,76)
MUTED=(150,180,166)
DARK=(18,28,24)
BOARD=(20,48,36)
FONT_DIR=Path(__file__).resolve().parents[1]/'assets/fonts/soccer-v5'
LINE_COLORS=original.LINE_COLORS
# 新しい見た目（11/10 Argon と作った濃紺＋黄1色、scripts/style_v2.py）。切替 COLLESPO_STYLE=v2 の時だけ。
# 既定値は下の関数の引数に入るので、関数の定義より前で入れ替える。斜めの札は真っ直ぐに。
STYLE_V2=os.environ.get('COLLESPO_STYLE')=='v2'
if STYLE_V2:
    import style_v2
    SLANT=0.
    PITCH=style_v2.NAVY_OUT
    GRASS=(12,22,46)
    CHALK=style_v2.WHITE
    LIME=style_v2.ACCENT
    MUTED=style_v2.GREY
    DARK=(8,14,30)
    BOARD=(16,28,56)   # 地より一段明るいだけ。のっぺりした箱に見せない


@lru_cache(maxsize=128)
def jp(size,weight=700):
    f=ImageFont.truetype(str(FONT_DIR/'NotoSansJP-VF.ttf'),size)
    f.set_variation_by_axes([weight])
    return f


@lru_cache(maxsize=96)
def num(size):
    if STYLE_V2:
        return style_v2.num(size)
    return ImageFont.truetype(str(FONT_DIR/'BarlowCondensed-ExtraBoldItalic.ttf'),size)


@lru_cache(maxsize=4096)
def has_glyph(ch,number=False):
    f=num(40) if number else jp(40)
    found,missing=f.getmask(ch),f.getmask('\U0010ffff')
    return (found.size,bytes(found))!=(missing.size,bytes(missing))


def screen_text(value,number=False):
    # 原稿・保存する原文は変えず、表示だけ書体に無い絵文字等を外す。
    return ''.join(ch for ch in str(value) if ch.isspace() or has_glyph(ch,number))


def base_ascent(size,number=False,weight=700):
    """数字まじりの文の基準線。日本語の字（数字だけの時は数字の字）の上端からの高さ。"""
    return (num(size) if number else jp(size,weight)).getmetrics()[0]


def measure(value,size,number=False,weight=700):
    """本文内の数字もBarlow。送り幅と実際の張り出しを同じ字列で測る。
    数字と日本語は同じ基準線にそろえる（本人 11/15「数字と文字が上下ずれてる」：上端でそろえると数字が沈む）。"""
    parts=[str(value)] if number else [s for s in re.split(r'(\d[\d.,:+\-]*)',str(value)) if s]
    runs=[];x=0;boxes=[];ascent=base_ascent(size,number,weight)
    for part in parts:
        numeric=number or part[0].isdigit()
        f=num(size if number else round(size*1.12)) if numeric else jp(size,weight)
        b=f.getbbox(part,anchor='ls');runs.append((part,f,x));boxes.append((x+b[0],b[1]+ascent,x+b[2],b[3]+ascent));x+=f.getlength(part)
    if not boxes:return runs,0,(0,0,0,0)
    box=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
    return runs,max(x,box[2]-box[0]),box


def mix(a,b,k):
    return tuple(round(x+(y-x)*k) for x,y in zip(a,b))


def contrast(a,b):
    def lum(rgb):
        channels=[c/255 for c in rgb]
        channels=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in channels]
        return sum(c*k for c,k in zip(channels,(.2126,.7152,.0722)))
    hi,lo=sorted((lum(a),lum(b)),reverse=True)
    return (hi+.05)/(lo+.05)


def colors(club):
    # mainのv2表（data/club_colors.json）を読んだ値を使う。明るいグラデーションを加えない。
    base=ImageColor.getrgb(club['primary']) if club.get('primary') else (70,78,78)
    second=ImageColor.getrgb(club['secondary']) if club.get('secondary') else (184,194,188)
    woven=mix(base,(255,255,255) if sum(base)<600 else (0,0,0),.18)
    requested=ImageColor.getrgb(club['ink']) if club.get('ink') else CHALK
    choices=(requested,(0,0,0),(255,255,255))
    ink=max(choices,key=lambda c:min(contrast(c,base),contrast(c,woven)))
    while min(contrast(ink,base),contrast(ink,woven))<4.5:
        woven=mix(woven,base,.5)
        ink=max(choices,key=lambda c:min(contrast(c,base),contrast(c,woven)))
    # 2色目は内側の帯で保持。白地+淡い2色目にも読める無彩色の外縁を独立して足す。
    outline=max(((0,0,0),CHALK),key=lambda c:contrast(c,base))
    return base,second,ink,outline,woven


def para(box):
    x,y,right,bottom=box;cut=round((bottom-y)*SLANT)
    return [(x+cut,y),(right,y),(right-cut,bottom),(x,bottom)]


def rec(im,role,box,text='',**extra):
    r3.record_box(im,role,box,text)
    im.info['v3_layout'][-1].update(extra)


def fit(value,size,width,number=False,minimum=18,weight=700):
    value=screen_text(value,number)
    while True:
        f=num(size) if number else jp(size,weight)
        runs,length,b=measure(value,size,number,weight)
        if width is None or length<=width:return f,size,length,b
        if size<=minimum:raise ValueError('字が幅に入りません（描画停止）: '+value)
        size-=1


def ticker_line(value,width,size=28,minimum=18):
    """下の帯の1行。入らない時だけ「大会名 順位争い｜」を省く（12/31 CLの長い題で描画が止まった）。"""
    try:
        fit(value,size,width,minimum=minimum);return value
    except ValueError:
        head,bar,rest=value.partition('｜')
        if not bar:raise
        day,space,_=head.partition('　')
        return day+space+rest if space else rest


def text(im,x,y,value,size=36,color=CHALK,width=None,number=False,role='text',club_id=None,minimum=18,weight=700):
    value=screen_text(value,number)
    if role=='text' and club_id is None:
        for name in im.info.get('soccer_club_names',()):
            if name in value:raise ValueError('クラブ名は札と一緒に描く: '+value)
    f,size,w,b=fit(value,size,width,number,minimum,weight)
    # 斜体の負のbearingと右側の張り出しも含めて、実際の字の左上を合わせる。
    x,y=round(x),round(y)
    d=ImageDraw.Draw(im)
    ascent=base_ascent(size,number,weight)
    for part,font,offset in measure(value,size,number,weight)[0]:
        d.text((x-b[0]+offset,y-b[1]+ascent),part,font=font,fill=color,anchor='ls')
    box=[x,y,x+b[2]-b[0],y+b[3]-b[1]]
    rec(im,role,box,value,club_id=club_id,v5_font=size,v5_advance=w,v5_color=color)
    return box


def tag_width(club,height):
    f=num(max(14,round(height*.78)))
    b=f.getbbox(club['abbr'])
    return math.ceil(max(f.getlength(club['abbr']),b[2]-b[0])+height*SLANT+height*.82+22)


def scarf(im,box,club,variant=None,label=True,fringe=False,inline=False):
    variant=variant or os.environ.get('COLLESPO_SOCCER_BADGE','B')
    if variant not in ('A','B'):raise ValueError('札の案はAかBだけです')
    x,y,right,bottom=map(round,box);w,h=right-x,bottom-y
    base,second,ink,outline,woven=colors(club)
    layer=Image.new('RGB',(w,h),base);d=ImageDraw.Draw(layer)
    if variant=='A':
        period=max(8,round(h*.3))
        for sx in range(0,w,period):d.rectangle((sx,0,sx+max(2,round(period*.35)),h),fill=woven)
        # 織り目は主色の小さな濃淡のみ。略称の下に2色目の帯を通さない。
        if h>=60:
            for yy in range(3,h,8):d.line((0,yy,w,yy),fill=mix(base,woven,.08),width=1)
    sk=round(h*SLANT);band=max(4,round(h*.36))
    if STYLE_V2:
        # 新しい見た目：主色の真っ直ぐな札だけ。2色目の帯と外の線を重ねない（Argon 11/11「二重でうるさい」）
        band=0
        layer=Image.new('RGB',(w,h),base)
    else:
        d.polygon([(sk+3,0),(sk+3+band,0),(3+band,h),(3,h)],fill=second)
        d.polygon([(w-4,0),(w,0),(w-sk,h),(w-sk-4,h)],fill=second)
    mask=Image.new('L',(w,h),0);shape=para((0,0,w-1,h-1))
    ImageDraw.Draw(mask).polygon(shape,fill=255)
    im.paste(layer,(x,y),mask)
    if not STYLE_V2:
        ImageDraw.Draw(im).line(para((x,y,right-1,bottom-1))+[para((x,y,right-1,bottom-1))[0]],fill=outline,width=2)
    if fringe:
        if h<60:raise ValueError('房は大きい札だけ')
        for yy in range(y+5,bottom-3,7):
            fx=x+round((bottom-yy)*SLANT)
            ImageDraw.Draw(im).line((fx-10,yy,fx-2,yy),fill=second,width=2)
        rec(im,'decoration',(x-10,y,right,bottom))
    rec(im,'team_badge',box,club_id=club['team_en'])
    if label:
        left=x+sk+band+8;right_text=right-sk-9;room=right_text-left
        f,size,_,b=fit(club['abbr'],max(14,round(h*.78)),room,True,minimum=10)
        tx=left+(room-(b[2]-b[0]))/2;ty=y+(h-(b[3]-b[1]))/2
        text(im,tx,ty,club['abbr'],size,ink,width=room,number=True,role='badge',minimum=10)
    im.info.setdefault('v4_badges',[]).append(dict(club_id=club['team_en'],abbr=club['abbr'],base=base,ink=ink,box=list(box),inline=inline))
    im.info.setdefault('v5_contrasts',[]).append(dict(club=club['team_en'],base=base,secondary=second,ink=ink,outline=outline,
        text_ratio=min(contrast(ink,base),contrast(ink,woven)),edge_ratio=contrast(outline,base),variant=variant))
    return w


def club_name(im,x,y,club,size=36,color=CHALK,suffix='',width=None,display_name=None):
    value=(display_name or club_display_names.display(club))+suffix
    while True:
        runs,length,b=measure(value,size);h=b[3]-b[1];w=tag_width(club,h)
        if width is None or w+12+length<=width:break
        short=club_display_names.display(club,short=True)+suffix
        if not display_name and value!=short:
            value=short
            continue
        if size<=18:raise ValueError('クラブ名が幅に入りません（描画停止）: '+value)
        size-=1
    # 札と字の実寸・上端・高さを同じ値から算出する。
    box=[round(x),round(y),round(x)+w,round(y)+h]
    scarf(im,box,club,inline=True)
    b=text(im,x+w+12,y,value,size,color,club_id=club['team_en'])
    return b[2]


def panel(im,box,fill=BOARD,edge=None):
    d=ImageDraw.Draw(im)
    d.polygon(para(box),fill=fill)
    if STYLE_V2 and fill==BOARD:
        # 札の上辺だけ細い光（見本の補足帯と同じ控えめな縁）
        d.line((box[0],box[1],box[2],box[1]),fill=(52,66,100),width=2)
    if edge:d.line(para(box)+[para(box)[0]],fill=edge,width=2)
    rec(im,'card',box)


@lru_cache(maxsize=12)
def _background(tints=()):
    if STYLE_V2:
        # 芝の縞・ピッチの線をやめ、中心が明るい濃紺に粒子。試合結果の両クラブ色は薄く左右に残す。
        im=style_v2.background(0).convert('RGB')
        if len(tints)==2:
            a,b=tints;tint=Image.new('RGBA',im.size,(0,0,0,0));d=ImageDraw.Draw(tint)
            d.polygon([(0,236),(1080,236),(760,1150),(0,1150)],fill=tuple(a)+(26,))
            d.polygon([(1080,236),(1080,1150),(760,1150)],fill=tuple(b)+(26,))
            im=Image.alpha_composite(im.convert('RGBA'),tint).convert('RGB')
        return im
    im=Image.new('RGB',(1080,1920),PITCH);d=ImageDraw.Draw(im)
    for y in range(0,1920,144):d.rectangle((0,y,1080,y+71),fill=GRASS)
    if len(tints)==2:
        # 試合結果だけ、両クラブの色を暗くして斜めに分ける。
        a,b=tints;d.polygon([(0,236),(1080,236),(760,1150),(0,1150)],fill=mix(PITCH,a,.17))
        d.polygon([(1080,236),(1080,1150),(760,1150)],fill=mix(PITCH,b,.17))
    line=(32,62,46)
    d.line((0,660,1080,660),fill=line,width=3)
    d.ellipse((210,320,870,1000),outline=line,width=3)
    d.rectangle((-120,420,140,890),outline=line,width=3)
    d.rectangle((940,420,1200,890),outline=line,width=3)
    return im


@lru_cache(maxsize=64)
def _coloured(name,team,primary,secondary,league):
    """色が空のクラブ（ゴール速報・クラブ話題・残留争い）は、登録済みの色の表から名前の一致で引く。国の代表は引かない。"""
    club=dict(team_en=team,primary=primary,secondary=secondary)
    if primary or league=='親善試合':return club
    from soccer_slots_v4 import clubs_for
    return next((c for n in (team,name) for c in clubs_for([n]).values() if c.get('primary')),club)


def match_ground(t,clubs):
    """この回のクラブの服の、ぼかした試合の地の指定（12/22 本人「コレスポ全体をこのデザインに」）。使わない時は None。"""
    import match_ground as ground
    clubs=clubs or ground.STORY
    sport=next((c.get('sport') for c in clubs.values()),None) or 'soccer'
    if not STYLE_V2 or not clubs or not ground.short_on(sport):return None
    import review_render_v3 as r3
    pair=ground.fixture(clubs)
    kits=ground.kits_of({name:_coloured(name,club.get('team_en') or name,club.get('primary'),club.get('secondary'),club.get('league')) for name,club in pair.values()})
    clock=r3._PROGRAM_CLOCK[0] if r3._PROGRAM_CLOCK[0] is not None else t
    return (*kits,round(float(clock),3),sum(map(ord,''.join(sorted(pair)))),sport)


@lru_cache(maxsize=3)
def _plate(one,two,clock,shot,sport='soccer'):
    import match_ground as ground
    im=ground.plate(clock,one,two,(1080,1920),0,.10,sport,shot)
    ground.LAST.update(one=one,two=two,shot=0,seed=shot,sport=sport,tone=one)
    return im


def backdrop(info):
    """その画面に実際に敷いた地。札を詰める・横に入れる処理が、札と地を見分けるために使う。"""
    if isinstance(info.get('v5_ground'), dict):
        import topic_backdrop
        return topic_backdrop.plate(**info['v5_ground'])
    if info.get('v5_ground'):return _plate(*info['v5_ground'])
    return _background(tuple(info.get('v5_tints',())))


def canvas(t,clubs,label='欧州サッカー',tints=(),*,video=None):
    spec=video or match_ground(t,clubs)
    im=backdrop(dict(v5_ground=spec)).copy() if spec else motion.background(_background(tuple(tints)).copy(),t)
    im.info=dict(soccer_v5=True,v3_layout=[],soccer_club_names=tuple(sorted({n for n,c in clubs.items() if n in (c.get('name_jp'),c['team_en']) and len(n)>=2},key=len,reverse=True)),v5_elapsed=t,v5_ground=spec)
    d=ImageDraw.Draw(im)
    if STYLE_V2:
        # 上の札は文字だけ＋細い線（差し色の四角を置かない）
        text(im,L,168,'コレスポ',40,role='header',weight=900,width=260)
        text(im,L+250,175,label,30,MUTED,role='header',width=R-L-250)
        d.line((L,224,R,224),fill=(46,58,86),width=2)
        return im
    d.polygon(para((L,168,L+12,206)),fill=LIME)
    text(im,L+30,168,'コレスポ',40,role='header',weight=900,width=260)
    text(im,L+310,175,label,30,MUTED,role='header',width=R-L-310)
    d.line((L,224,R,224),fill=(49,74,56),width=3)
    return im


_KANA_RUN=re.compile(r'[ァ-ヺー・]+$')


def _dot_break(current):
    """行末のカタカナ名の中で、折ってよい「・」の直後の位置。無ければ None。

    「リンカーン・レッド・イン／プス」と名前の途中で折れ、投稿前検査で毎日の回が止まった（12/17）。
    名前が1行に入らないときは「・」の後ろで折る。「ラ・リーガ」のように前が2字以下の「・」は名前の中なので折らない。
    """
    m=_KANA_RUN.search(current)
    if not m:return None
    run=m.group()
    for i in range(len(run)-1,-1,-1):
        if run[i]=='・' and len(re.search(r'[ァ-ヺー]*$',run[:i]).group())>=3 and m.start()+i+1<len(current):
            return m.start()+i+1
    return None


def lines(value,size,width):
    out=[];current=''
    for part in str(value).split('\n'):
        for ch in part:
            if current and measure(current+ch,size)[1]>width:
                cut=_dot_break(current) if re.fullmatch(r'[ァ-ヺー・]',ch) else None
                if cut and measure(current[cut:]+ch,size)[1]<=width:
                    out.append(current[:cut]);current=current[cut:]
                else:
                    out.append(current);current=''
            if measure(ch,size)[1]>width:raise ValueError('文字が行幅に入りません')
            current+=ch
        if current:out.append(current);current=''
    return out


def _body_effect(im,t):
    # 内容層のみ。固定の見出し・出典・字幕・立ち絵はこのあと描く。
    clubs=im.info.get('v4_badges',[])
    palettes=[]
    for club in clubs:
        if club['base'] not in palettes:palettes.append(tuple(club['base']))
    im.info['v5_wipe_colors']=palettes[:2] or [GRASS,LIME]
    cards=[e for e in im.info['v3_layout'] if e['role']=='card']
    # 外札を1つの窓で切り、札ごと0.07秒ずらす。移動した画素は札の窓内に限定。
    outer=[c for c in cards if not any(c is not o and c['box']!=o['box'] and o['box'][0]<=c['box'][0] and o['box'][1]<=c['box'][1] and c['box'][2]<=o['box'][2] and c['box'][3]<=o['box'][3] for o in cards)]
    for i,c in enumerate(outer):
        x,y,right,bottom=map(round,c['box']);w,h=right-x,bottom-y
        k=r3.ease_out((t-.45-i*.07)/.35)
        if k<1:
            old=im.crop((x,y,right,bottom));blank=_background(tuple(im.info.get('v5_tints',()))).crop((x,y,right,bottom))
            blank.paste(old,(round(-90*(1-k)),round(90*SLANT*(1-k))))
            im.paste(blank,(x,y))
    if 1.6<=t<2.2:
        k=(t-1.6)/.6
        for c in outer:
            x,y,right,bottom=map(round,c['box']);w,h=right-x,bottom-y
            beam=Image.new('RGBA',(w,h),(0,0,0,0));d=ImageDraw.Draw(beam)
            at=round(-120+k*(w+h*SLANT+240))
            d.polygon([(at,0),(at+60,0),(at+60-round(h*SLANT),h),(at-round(h*SLANT),h)],fill=(240,255,232,32))
            base=im.crop((x,y,right,bottom)).convert('RGBA');base.alpha_composite(beam)
            im.paste(base.convert('RGB'),(x,y))


def _presenter(im,t):
    import characters
    ctx=r3._CAPTION;clock=r3._PROGRAM_CLOCK[0]
    elapsed=clock-ctx['start'] if clock is not None else t
    line=r3.current_sentence(elapsed,ctx['text'],ctx['duration']) if ctx['text'] else ''
    import solo_host
    speaker,cast=solo_host.presentation('metan',('metan',))
    characters.place_busts(im, speaker, line, elapsed, ctx['duration'] or 1, cast, caption=ctx)
    # 新しい見た目では古い画面でも字幕を暗い真っ直ぐな帯にそろえる（白い吹き出しを残さない）
    styled = os.environ.get('COLLESPO_BUBBLE') in ('slant','glass') or STYLE_V2
    if line and not ctx.get('hide_caption') and styled:
        characters.bubble(im,speaker,line)
    if line and not ctx.get('hide_caption') and not styled:
        box=characters.BUBBLE
        ImageDraw.Draw(im).polygon(para(box),fill=CHALK)
        x,y,right,bottom=box
        color=characters.COLORS[speaker] if speaker=='ui' else LIME
        ImageDraw.Draw(im).polygon(para((x+28,y-18,x+240,y+26)),fill=color)
        text(im,x+54,y-8,characters.NAMES[speaker],24,DARK,role='caption',width=180)
        # 同じ読んでいる区間を、3行以内で全文表示する。切り捨てない。
        size=48
        while True:
            rows=lines(line,size,right-x-116)
            if len(rows)<=3 and len(rows)*(size+10)<=bottom-y-42:break
            if size<=24:raise ValueError('字幕が安全域に入りません')
            size-=1
        top=y+30+(bottom-y-42-len(rows)*(size+10))//2
        for i,row in enumerate(rows):text(im,x+62,top+i*(size+10),row,size,DARK,width=right-x-116,role='caption')
        im.info['duo_caption']=dict(box=list(box),speaker=speaker,font_size=size,rows=len(rows))
    total=ctx.get('total',0)
    if total and clock is not None:
        ImageDraw.Draw(im).rectangle((L,222,L+round((R-L)*max(0,min(1,clock/total))),226),fill=LIME)


def finish(im,t,spec):
    _body_effect(im,t)
    width=860 if im.info.get('v3_outro') and soccer_look.focus() else 610
    # 締めは中央右にめたんが立つので、出典は左の480幅に2行で収める（12/15 頭が出典の右端にかかっていた）。
    if im.info.get('v3_outro'):width=480
    source=spec.get('source','');body=lines(source,22,width)
    # 折り返すなら「音声」と「出典」の間で折る（11/26 めたんの名前で長くなり football-data. / org と途中で折れた）。
    parts=[p for p in source.split('　') if p]
    if len(body)>1 and len(parts)==2 and all(len(lines(p,22,width))==1 for p in parts):body=parts
    if len(body)>2:raise ValueError('出典が2行に入りません')
    for i,line in enumerate(body):text(im,L,1166+i*28,line,22,MUTED,width=width,role='source')
    # 締めの画面は帯を出さない。中央のめたんが帯の字に重なっていた（12/15 第三者講評の指摘を実物で確認）。
    if im.info.get('v3_outro'):
        _presenter(im,t)
        return im
    d=ImageDraw.Draw(im);d.rectangle((L,1400,R,1440),fill=PITCH)
    if STYLE_V2:
        # 新しい見た目：下の帯は縞と黄の二重線をやめ、上だけ細い線
        d.line((L,1400,R,1400),fill=(46,58,86),width=2)
    else:
        d.line((L,1402,R,1402),fill=LIME,width=2);d.line((L,1438,R,1438),fill=LIME,width=2)
    if spec.get('ticker'):
        value=ticker_line(spec['ticker'],R-L);text(im,L,1405,value,28,CHALK,width=R-L,role='ticker')
    _presenter(im,t)
    return im


def heading(im,value,sub=None):
    text(im,L,262,value,40,CHALK,width=R-L,weight=900)
    if sub:text(im,L,324,sub,28,MUTED,width=R-L)


def stat(im,box,value,unit,accent=LIME):
    panel(im,box)
    x,y,right,bottom=box
    size=min(250,round((bottom-y)*.7))
    f,size,_,b=fit(value,size,right-x-120,True)
    w=b[2]-b[0]
    text(im,x+(right-x-w)/2,y+30,value,size,accent,number=True)
    text(im,x+64,bottom-64,unit,32,CHALK,width=right-x-128)


def chips(im,y,values,height=126):
    values=[v for v in values if v and str(v[0])!=''][:4]
    if not values:return y
    gap=14;w=(R-L-gap*(len(values)-1))//len(values)
    for i,(value,unit) in enumerate(values):
        x=L+i*(w+gap);panel(im,(x,y,x+w,y+height))
        f,size,_,b=fit(value,64,w-66,True)
        text(im,x+(w-(b[2]-b[0]))/2,y+12,value,size,LIME,number=True,width=w-66)
        text(im,x+30,y+height-44,unit,26,CHALK,width=w-60)
    return y+height


def sentence(im,x,y,value,size,color,width,clubs,role='text',max_lines=1):
    """引用と同じ分割・札部品で、見出しと理由を収める。"""
    from soccer_v5_program import quote_lines, _quote_rows
    value=screen_text(value)
    for fitted in range(size,17,-1):
        try:rows=quote_lines(value,fitted,width,clubs)
        except ValueError:continue
        if len(rows)<=max_lines:break
    else:raise ValueError('札つきの文が幅に入りません: '+value)
    before=len(im.info.get('v3_layout',[]))
    _quote_rows(im,x,y,rows,fitted,color)
    if role!='text':
        for row in im.info['v3_layout'][before:]:
            if row['role']=='text':row['role']=role


def cover(t,spec,clubs):
    im=canvas(t,clubs,spec.get('label','欧州サッカー'))
    heading(im,spec['kicker'])
    if spec.get('club_first'):
        club_name(im,L+20,348,clubs[spec['club']],64,width=R-L-40)
        text(im,L+20,440,spec['name']+'の所属クラブ',30,MUTED,width=R-L-40)
        text(im,L+20,505,spec['big_label'],38,CHALK,width=R-L-40)
        stat(im,(L,574,R,930),spec['big'],spec.get('unit',''))
    else:
        text(im,L+20,340,spec['name'],72,width=R-L-40,weight=900)
        club_name(im,L+20,450,clubs[spec['club']],36,width=R-L-40)
        stat(im,(L,538,R,930),spec.get('big') or '—',spec.get('unit',''),CHALK if spec.get('unit')=='日本時間' else LIME)
        if spec.get('context') and not spec.get('chips'):
            panel(im,(L,986,R,1120))
            sentence(im,L+36,1008,spec['context'],28,MUTED,R-L-260,clubs,max_lines=2)
    chips(im,982,spec.get('chips',[]))
    # 数字以外の補足がない表紙は主札を下へ中央配置し、空きは透かしで埋めない。
    if not spec.get('chips'):im.info['v5_allow_centered']=True
    return finish(im,t,spec)


def preview(t,spec,clubs):
    im=canvas(t,clubs,spec.get('label','欧州サッカー　予告'))
    heading(im,spec['league']+'　'+spec['date'],'キックオフは日本時間')
    interest=spec.get('interest') or {};details=bool(interest.get('reasons') or interest.get('player'))
    if details:
        panel(im,(L,350,R,520))
        text(im,L+276,364,spec['time'],106,CHALK,width=360,number=True)
        text(im,L+38,486,'キックオフ',24,MUTED,width=240)
    else:stat(im,(L,392,R,654),spec['time'],'キックオフ',CHALK)
    y=548 if details else 716
    for side in ('home','away'):
        club=clubs[spec[side]]
        panel(im,(L,y,R,y+(134 if details else 174)),fill=mix(PITCH,colors(club)[0],.28))
        club_name(im,L+42,y+18,clubs[spec[side]],40 if details else 46,width=R-L-200)
        rank=(spec.get('ranks') or {}).get(side)
        if rank:text(im,R-138,y+26,str(rank)+'位',32,MUTED,width=98)
        offset=82 if details else 100
        text(im,L+36,y+offset,'ホーム' if side=='home' else 'アウェー',24,MUTED,width=120)
        names='・'.join((spec.get('jp') or {}).get(side,[]))
        if names:text(im,L+176,y+offset,names,26 if details else 30,LIME,width=R-L-224)
        y+=158 if details else 206
    if details:
        panel(im,(L,882,R,1120))
        if interest.get('reasons'):text(im,L+46,894,'注目理由',22,MUTED,width=300,role='interest')
        for i,row in enumerate(interest.get('reasons',[])):
            sentence(im,L+46,926+i*35,row['text'],28,LIME,R-L-96,clubs,role='interest')
        player=interest.get('player')
        if player:
            import soccer_match_interest
            text(im,L+46,1008,'期待選手 '+player['name'],30,width=R-L-220,role='interest')
            text(im,L+46,1056,soccer_match_interest.stats_label(player)+' '+soccer_match_interest.player_numbers(player),28,width=R-L-230,role='interest')
    return finish(im,t,spec)


@motion.slot('jp_roster')
def jp_roster(t,spec,clubs):
    im=canvas(t,clubs,spec.get('label','欧州サッカー'))
    heading(im,spec['title'])
    rows=spec['rows'];step=min(108,(1118-350)//max(1,len(rows)))
    if step<84:raise ValueError('一覧は次の画面が必要です')
    top=1118-len(rows)*step
    for i,row in enumerate(rows):
        y=top+i*step;panel(im,(L,y,R,y+step-10))
        text(im,L+30,y+10,row['name'],34,width=250)
        club_name(im,L+30,y+53,clubs[row['club']],24,MUTED,width=310)
        x=L+350
        if row.get('note'):text(im,x,y+26,row['note'],26,MUTED,width=R-x-40)
        else:
            for value,unit in row.get('values',[]):
                box=text(im,x,y+12,value,50,LIME,number=True,width=70)
                x=box[2]+8;text(im,x,y+37,unit,24,width=98);x+=jp(24).getlength(unit)+30
    return finish(im,t,spec)


def jp_player(t,spec,clubs):
    im=canvas(t,clubs,spec.get('label','欧州サッカー'))
    heading(im,spec['kicker'])
    text(im,L+20,340,spec['name'],68,width=R-L-40,weight=900)
    club_name(im,L+20,440,clubs[spec['club']],36,width=R-L-40)
    if spec.get('big'):stat(im,(L,520,R,810),spec['big'],spec.get('unit',''))
    chips(im,862,spec.get('chips',[]))
    for i,line in enumerate(spec.get('notes',[])):
        text(im,L+30,1032+i*36,line,28,MUTED,width=R-L-60)
    return finish(im,t,spec)


@motion.slot('standings')
def standings(t,spec,clubs):
    import characters
    table_right=R-characters.reserved_width()
    im=canvas(t,clubs,spec.get('label','欧州サッカー　順位争い'));heading(im,spec['title'])
    rows={r['position']:r for r in spec['rows']};shown=[p for a,b in spec['shown'] for p in range(a,b+1) if p in rows]
    labels=dict(spec.get('lines',[]));line_count=sum(p in labels for p in shown)
    available=1115-386-(100 if spec.get('gap') else 0)-line_count*42
    step=min(104,available//max(1,len(shown)))
    if step<43:raise ValueError('順位表は次の画面が必要です')
    top=1115-len(shown)*step-line_count*42-(100 if spec.get('gap') else 0)
    text(im,table_right-225,top-42,'試合',24,MUTED,width=64);text(im,table_right-112,top-42,'勝点',24,MUTED,width=80)
    y=top
    for p in shown:
        row=rows[p];highlight=row['team']==spec.get('focus') or row['team'] in spec.get('highlights',[])
        panel(im,(L,y,R,y+step-8),mix(BOARD,LIME,.1) if highlight else BOARD)
        size=min(38,max(22,step-22))
        text(im,L+22,y+9,p,size+8,CHALK,number=True,width=60)
        club_name(im,L+88,y+12,clubs[row['team']],size,LIME if highlight else CHALK,width=table_right-L-348)
        text(im,table_right-230,y+9,row['played'],size+8,MUTED,width=65,number=True)
        text(im,table_right-110,y+9,row['points'],size+8,LIME if highlight else CHALK,width=80,number=True)
        y+=step
        if p in labels:
            label=labels[p];kind=original._line_kind(label);color=LINE_COLORS.get(kind,MUTED)
            label='残留ライン　この下は降格圏' if kind=='残留' else label+'の線' if kind in ('CL','EL') and '線' not in label else label
            ImageDraw.Draw(im).line((L,y-4,R,y-4),fill=color,width=3)
            text(im,L+22,y+4,label,24,color,width=table_right-L-44);y+=42
    if spec.get('gap'):
        panel(im,(L,y+18,R,y+92),mix(BOARD,LIME,.12))
        club_name(im,L+26,y+36,clubs[spec['focus']],30,LIME,suffix=spec['gap'],width=table_right-L-52)
    im.info['soccer_standings']=dict(shown=shown,lines=labels)
    return finish(im,t,spec)


def outro(t,spec,exclude,credit,tagline):
    import match_ground as ground
    if ground.LAST:
        import review_render_v3 as r3
        return r3.outro(t,None,exclude,credit,tagline)
    im = canvas(t, {}, '欧州サッカー')
    im.info['v3_outro'] = True
    text(im, L+20, 440, 'コレスポ', 100, CHALK, width=R-L-40, weight=900)
    text(im, L+20, 640, short_common.OUTRO_LINE, 42, MUTED, width=R-L-40)
    # 高評価・登録のお願い（11/16 本人）。review_render_v3.outro と同じ札。
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((L+20, 760, L+640, 844), radius=14, fill=(16, 28, 56), outline=(52, 66, 100), width=2)
    d.rectangle((L+20, 774, L+26, 830), fill=(214, 250, 70))
    text(im, L+50, 780, short_common.OUTRO_CTA, 40, CHALK, width=580, role='supplement')
    return finish(im, t, dict(spec, source=credit))


def scarf_transition(previous,image,t):
    """0.6秒。地と中身だけを入れ替え、固定部分は次画面のまま。"""
    if previous is None or t>=.6:return image.tobytes()
    old=Image.frombytes('RGB',image.size,previous);new=image.copy()
    x0,y0,x1,y1=0,TOP,1080,BOTTOM
    w,h=x1-x0,y1-y0;k=max(0,min(1,t/.6));k=k*k*(3-2*k)
    band=170;lead=-h*SLANT+k*(w+h*SLANT+band)
    mask=Image.new('L',(w,h),0);d=ImageDraw.Draw(mask)
    trail=lead-band
    d.polygon([(0,0),(trail+h*SLANT,0),(trail,h),(0,h)],fill=255)
    oldbody=old.crop((x0,y0,x1,y1));newbody=new.crop((x0,y0,x1,y1));oldbody.paste(newbody,(0,0),mask)
    colors_=image.info.get('v5_wipe_colors') or [GRASS,LIME]
    d=ImageDraw.Draw(oldbody)
    for i in range(5):
        x=lead-band+i*band/5
        color=colors_[i%len(colors_)]
        d.polygon([(x+h*SLANT,0),(x+band/5+h*SLANT,0),(x+band/5,h),(x,h)],fill=color)
        for yy in range(0,h,9):
            px=lead+SLANT*(h-yy)
            d.line((px-12,yy,px,yy),fill=CHALK,width=2)
    new.paste(oldbody,(x0,y0))
    # 胸から上の立ち絵は中身の下端に重なる。ワイプの後に同じ絵を描き戻す。
    import characters
    # 元画面の半透明の縁もそのまま保持する。立ち絵の二重合成はしない。
    for item in image.info.get('duo_layer',[]):
        art=characters.bust(item['who'],item['face'],item['height'],item['dim'],item.get('side'),item.get('full',False))
        if art is None:continue
        art=art.crop((0,0,art.width,min(art.height,item['cut'])))
        x,y=item['at'];region=(x,y,x+art.width,y+art.height)
        mask=art.getchannel('A').point(lambda value:255 if value else 0)
        new.paste(image.crop(region),(x,y),mask)
    return new.tobytes()


def check_frame(im,clubs):
    if im.info.get('soccer_readable'):
        import soccer_readable
        return soccer_readable.check_frame(im,clubs)
    import v3_rules
    import characters
    errors=v3_rules.check_layout(im)+v3_rules.check_spacing(im)+original.check_club_badges(im,clubs)
    # v5は平行四辺形の切欠きもあるため、数字なしの空札/文字の箱は独立して記録する。
    for item in im.info.get('v5_contrasts',[]):
        if item['text_ratio']<4.5 or item['edge_ratio']<3:errors.append(dict(contrast=item))
    for e in im.info.get('v3_layout',[]):
        if e['role'] in ('header','caption','ticker','source','card','team_badge','badge','decoration','face'):continue
        if e['box'][2]>R+1 or e['box'][3]>BOTTOM+1:errors.append(dict(overflow=e))
    for panel_ in im.info.get('v5_quote_panels',[]):
        x,y,right,bottom=panel_['box']
        for e in panel_['contents']:
            a,b,c,d=e['box']
            if not (y<=b<=d<=bottom and a>=x+(bottom-b)*SLANT-2 and c<=right-(d-y)*SLANT+2):
                errors.append(dict(outside_quote_panel=e))
    faces={p['who']:p['face'][3] for p in im.info.get('duo_portraits') or [] if p.get('face')}
    # 安全域内でも右下の立ち絵に数字/字が隠れる配置は止める。実際のアルファで判定。
    for item in im.info.get('duo_layer',[]):
        art=characters.bust(item['who'],item['face'],item['height'],item['dim'],item.get('side'),item.get('full',False))
        if art is None:continue
        alpha=art.getchannel('A').crop((0,0,art.width,min(art.height,item['cut'])))
        px,py=item['at']
        for e in im.info.get('v3_layout',[]):
            # 帯と出典の字も隠れたら止める（12/15 締めの帯が立ち絵の下に隠れていたのに通った）。
            if e['role'] not in ('text','badge','team_badge','ticker','source'):continue
            if e['role']=='team_badge' and not any(b.get('inline') and b['box']==e['box'] for b in im.info.get('v4_badges',[])):continue
            x,y,right,bottom=e['box']
            if bottom> BOTTOM and e['role'] not in ('ticker','source'):continue
            # 実況席の締めは、出典を二人の胸の上に後から重ねる（加藤さん 12/24）。顔より下だけ許し、投稿前の check_sample と同じ線でみる。
            if e['role']=='source' and im.info.get('short_cast') and not item.get('corner') and y>=faces.get(item['who'],bottom)-4:continue
            region=(max(0,round(x-px)),max(0,round(y-py)),min(alpha.width,round(right-px)),min(alpha.height,round(bottom-py)))
            if region[2]<=region[0] or region[3]<=region[1]:continue
            crop=alpha.crop(region)
            if crop.getbbox():errors.append(dict(covered_by_presenter=e))
    return errors
