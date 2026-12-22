"""欧州サッカー結果のv4ショート。本番と保存材料の試作で同じ描画/声/尺を使う。"""

import short_common
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

from PIL import ImageDraw
import soccer_results as results
import soccer_result_facts as facts
import soccer_look
soccer_look.activate()
import soccer_v4_cards as cards
import review_render_v3 as r3
import short_v4_cards as v4
import video_common as vc
import v3_rules as rules

ROOT=Path(__file__).resolve().parents[1]
FPS=30
ROWS_PER_PAGE=7
CREDIT='音声: VOICEVOX:四国めたん　出典: '+results.SOURCE


def resolve_clubs(data):
    """色表の既存名/Japanese aliasで一意に解決。未知の色を推測しない。"""
    clubs=cards.load_clubs();unique={c['team_en']:c for c in clubs.values()}
    for game in data['games']:
        for side in ('home','away'):
            team=game[side];jp=team['name_jp']
            hits=[c for c in unique.values() if c['league']==game['league'] and (
                results.club_key(c['team_en'])==results.club_key(team['name_en']) or c.get('name_jp')==jp)]
            if len(hits)==1:
                club=dict(hits[0],name_jp=jp)
            else:
                club={'team_en':team['name_en'],'name_jp':jp,'abbr':team['abbr'],'primary':None,'secondary':None,'league':game['league'],'sources':[]}
            clubs[jp]=club;clubs[team['name_en']]=club
    return lead_first(clubs,data)


def lead_first(clubs,data):
    """いちばん活躍した日本人選手のクラブと相手を先頭に（後ろの試合の服の色になる）。"""
    if not data['games']:return clubs
    star=min(data.get('players') or [],key=results.rank_key,default={})
    game=next((g for g in data['games'] if str(g.get('id'))==str(star.get('event_id'))),data['games'][0])
    side=star.get('side') if star.get('side') in ('home','away') else 'home'
    return __import__('match_ground').lead(clubs,game[side]['name_jp'],game['away' if side=='home' else 'home']['name_jp'])


def spoken_minute(minute):
    """「90+5」→「後半のアディショナルタイム」。ふつうの分は「79分」。"""
    base,_,extra=str(minute).partition('+')
    if extra:return ('前半' if int(base)<=45 else '後半')+'のアディショナルタイム'
    return f'{base}分'


def roster_pages(data):
    """一覧は出場した選手だけ（得点・アシストの多い順。7人まで）。出場なしは名前を1行に。"""
    played=[p for p in data['players'] if p['status']!='none']
    absent=[p['name'] for p in data['players'] if p['status']=='none']
    return [dict(start=0,count=min(len(played),ROWS_PER_PAGE),more=max(0,len(played)-ROWS_PER_PAGE),absent=absent)]


def narration(data):
    if not data.get('can_make'):return {'label':data['date_jst'],'segments':[],'duration_budget':{'limit':results.LIMIT,'grace':0}}
    lead=next(p for p in data['players'] if p['status']!='none')
    game=next(g for g in data['games'] if g['id']==lead['event_id'])
    intro=f"{lead['name']}{results.action(lead)}。{game['home']['name_jp']}対{game['away']['name_jp']}は、{game['score']['home']}対{game['score']['away']}。"
    segments=[{'kind':'intro','text':intro,'speaker':2,'meta':{'event_id':game['id']}}]
    by_side={side:[g for g in game['goals'] if g['side']==side] for side in ('home','away')}
    pages=max(1,max(math.ceil(len(rows)/4) for rows in by_side.values()))
    for page in range(pages):
        goals=[g for side in ('home','away') for g in by_side[side][page*4:page*4+4]]
        jp_goals=[g for g in goals if g['japanese_goal']]
        result_text=''.join(f"{facts.goal_name(g,game)}は{spoken_minute(g['minute'])}にゴール。" for g in jp_goals)
        if not result_text:result_text='得点経過は画面のとおりです。' if game['goals_complete'] else '確認できた得点経過です。'
        segments.append({'kind':'result','text':result_text,'speaker':2,'meta':{'event_id':game['id'],'goals':goals,'page':page+1}})
    for meta in roster_pages(data):
        rows=[p for p in data['players'] if p['status']!='none'][:meta['count']]
        said=[p for p in rows if p['name']!=lead['name'] and (p.get('goals') or p.get('assists'))][:2]
        text=''.join(p['name']+('が'+str(p['goals'])+'得点' if p.get('goals') else 'が'+str(p['assists'])+'アシスト')+'。' for p in said)
        if not said:text+=f"日本人選手は{len(rows)+meta['more']}人が出場しました。"
        # 出場なしの選手は画面の1行だけ。読み上げで名前を出さない（クラブの結果を本人のことと読ませない）
        segments.append({'kind':'roster','text':text,'speaker':2,'meta':dict(meta,page=1)})
    segments.append({'kind':'outro','text':r3.OUTRO_TEXT,'speaker':2,'meta':{}})
    import sanity_sources
    return sanity_sources.attach({'label':data['date_jst'],'segments':segments,
        'duration_budget':{'limit':results.LIMIT,'grace':0}}, data, sport='soccer')


def program_spec(data):
    day=results.date.fromisoformat(data['date_jst'])
    import host_split
    return {'source':host_split.credit(CREDIT),'ticker':data.get('result_ticker') or f"日本時間{day.month}月{day.day}日の夜〜翌朝の試合　欧州の日本人選手の結果",'label':'欧州サッカー　結果'}


def cover(t,data,game,clubs,spec):
    lead=next(p for p in data['players'] if p['status']!='none')
    im=cards.canvas(t,clubs,spec['label']);v4.panel(im,(cards.L,258,cards.R,1120))
    cards.plain(im,cards.L+28,282,lead['name']+results.action(lead),64,r3.GOLD,width=cards.R-cards.L-56)
    cards.club_name(im,cards.L+28,390,clubs[lead['club']],42,width=cards.R-cards.L-56)
    value=lead['goals'] if lead.get('goals') else lead['assists'] if lead.get('assists') else None
    if value is not None:
        v4.stat(im,cards.L+28,470,value,'得点' if lead.get('goals') else 'アシスト',250,width=cards.R-cards.L-70,unit_size=62)
    else:
        cards.plain(im,cards.L+28,520,results.STATUS[lead['status']],100,r3.GOLD,width=cards.R-cards.L-56)
    for side,y in (('home',816),('away',938)):
        v4.panel(im,(cards.L+24,y-14,cards.R-24,y+98))
        cards.club_name(im,cards.L+44,y+12,clubs[game[side]['name_jp']],44,width=cards.R-cards.L-220)
        v4.text(im,cards.R-148,y,game['score'][side],102,r3.GOLD,width=98,number=True)
    return cards.finish(im,t,spec)


def timeline(t,game,clubs,spec,goals):
    im=cards.canvas(t,clubs,spec['label']);v4.panel(im,(cards.L,258,cards.R,1128))
    cards.plain(im,cards.L+28,282,game['league_jp']+'　試合終了',34,r3.GOLD,width=cards.R-cards.L-56)
    for side,y in (('home',352),('away',450)):
        cards.club_name(im,cards.L+28,y,clubs[game[side]['name_jp']],44,width=cards.R-cards.L-240)
        v4.text(im,cards.R-150,y-16,game['score'][side],106,r3.GOLD,width=110,number=True)
    left,right=cards.L+60,cards.R-60;mid=800;half=(left+right)/2;d=ImageDraw.Draw(im)
    d.line((left,mid,right,mid),fill=(196,206,212),width=4)
    d.line((half,mid-20,half,mid+20),fill=r3.GOLD,width=3)
    cards.plain(im,left,mid+30,'前半',24,width=80);cards.plain(im,half+12,mid+30,'後半',24,width=80)
    groups={side:[g for g in goals if g['side']==side] for side in ('home','away')}
    width=220
    for side,rows in groups.items():
        placed=[]
        for g in sorted(rows,key=lambda g:int(g['minute'].split('+')[0])):
            minute=int(g['minute'].split('+')[0]);x=left+(right-left)*min(minute,90)/90
            lx=min(max(x-width/2,left-30),right+30-width)
            # 近い時間の得点は段をずらす（重ならないところまで外へ）
            lane=0
            while any(abs(px-lx)<width+10 and pl==lane for px,pl in placed):lane+=1
            placed.append((lx,lane))
            y=(mid-150-lane*96) if side=='home' else (mid+70+lane*96)
            color=r3.GOLD if g['japanese_goal'] or g['japanese_assists'] else r3.INK
            d.line((x,mid,x,y+82 if side=='home' else y-6),fill=color,width=2)
            d.ellipse((x-7,mid-7,x+7,mid+7),fill=color)
            label=g['minute']+'分'+('　OG' if g['own_goal'] else '')
            cards.plain(im,lx,y,label,32,color,width=width,number=False)
            if facts.named_scorer(g):
                cards.plain(im,lx,y+40,facts.scorer_name(g),26,color,width=width)
            elif facts.assist_names(g):
                cards.plain(im,lx,y+40,'・'.join(facts.assist_names(g))+' A',26,color,width=width)
            else:
                cards.club_name(im,lx,y+40,clubs[game[side]['name_jp']],26,color,width=width)
    if not goals:
        cards.plain(im,left,650,'得点なし' if game['goals_complete'] else '得点経過は未取得',36,width=right-left)
    cards.plain(im,cards.L+28,1090,'OG＝オウンゴール　A＝アシスト' if any(g['own_goal'] or g['japanese_assists'] for g in goals) else '金色＝日本人選手の得点・アシスト',22,width=cards.R-cards.L-56)
    im.info['soccer_goals']=goals
    return cards.finish(im,t,spec)


def roster_screen(t,data,meta,clubs,spec):
    im=cards.canvas(t,clubs,spec['label'])
    rows=[p for p in data['players'] if p['status']!='none' and str(p['event_id']) not in meta.get('exclude_events',[])][:meta['count']]
    foot=bool(meta.get('absent') or meta.get('more'))
    v4.panel(im,(cards.L,258,cards.R,258+108+len(rows)*100+(52 if foot else 0)))
    cards.plain(im,cards.L+22,276,'日本人選手の結果',44,width=cards.R-cards.L-44)
    cards.plain(im,cards.L+22,330,'A＝アシスト',22,width=cards.R-cards.L-44)
    for i,p in enumerate(rows):
        y=362+i*100
        v4.panel(im,(cards.L+14,y,cards.R-14,y+90))
        cards.plain(im,cards.L+36,y+12,p['name'],36,width=310)
        cards.club_name(im,cards.L+36,y+54,clubs[p['club']],24,r3.colors(None)[1],width=310)
        # Reserve right-hand portrait space on the low rows as well as source/caption.
        cards.plain(im,cards.L+336,y+56,results.STATUS[p['status']],26,(255,170,160) if p['status']=='none' else r3.INK,width=200)
        if p['status']=='none':continue
        x=cards.L+336
        for key,unit in (('goals','得点'),('assists','A')):
            if not p.get(key):continue
            v4.text(im,x,y+5,p[key],50,r3.GOLD,width=70,number=True)
            cards.plain(im,x+66,y+21,unit,24,width=74)
            x+=154
    if foot:
        y=362+len(rows)*100+8;parts=[]
        if meta.get('more'):parts.append(f"ほか{meta['more']}人が出場")
        if meta.get('absent'):parts.append('出場なし：'+'・'.join(meta['absent'][:4])+('ほか' if len(meta['absent'])>4 else ''))
        cards.plain(im,cards.L+22,y,'　'.join(parts),24,(196,206,212),width=cards.R-cards.L-44)
    im.info['soccer_roster']=rows
    return cards.finish(im,t,spec)


def frame(t,seg,data,clubs=None):
    import short_renewal
    if seg.get('meta',{}).get('opening_hook'):
        return short_renewal.hook_frame(t,seg['meta']['opening_hook'],clubs or resolve_clubs(data),program_spec(data))
    if seg['kind']=='impact-context':
        return short_renewal.fact_frame(t,seg,clubs or resolve_clubs(data),program_spec(data))
    import soccer_title_v2
    if soccer_title_v2.enabled() and seg['meta'].get('title_focus_v2') and seg['kind'] in ('intro','followup'):
        focus = soccer_title_v2.result_focus(data)
        return soccer_title_v2.headline_frame(t, focus, clubs or resolve_clubs(data), program_spec(data))
    if seg['kind'] in ('flash-results','other-results'):
        import soccer_readable
        return soccer_readable.results_frame(t,seg,data,clubs or resolve_clubs(data),program_spec(data))
    if soccer_look.readable():
        import soccer_readable
        im=soccer_readable.results_frame(t,seg,data,clubs or resolve_clubs(data),program_spec(data))
        if im is not None:return im
    if seg['kind'].startswith('followup'):
        import soccer_result_story
        return soccer_result_story.frame(t,seg,data,clubs or resolve_clubs(data))
    if soccer_look.v5():
        import soccer_v5_program as v5
        return v5.results_frame(t,seg,data,clubs or resolve_clubs(data),program_spec(data),__import__('host_split').credit(CREDIT))
    if r3.LOOK!='v4':raise ValueError('サッカー結果の新設枠はv4専用')
    clubs=clubs or resolve_clubs(data);spec=program_spec(data);kind=seg['kind'];meta=seg['meta']
    if kind=='outro':return r3.outro(t,{},'soccer_results',CREDIT,tagline='欧州の日本人選手とMLBを、毎日数字で')
    if kind=='roster':return roster_screen(t,data,meta,clubs,spec)
    game=next(g for g in data['games'] if g['id']==meta['event_id'])
    if kind=='intro':return cover(t,data,game,clubs,spec)
    # Each page has at most four goals per side. No information is piled beyond the safe region.
    goals=meta.get('goals',game['goals'])
    return timeline(t,game,clubs,spec,goals)


def numeric_material(data):
    values=set()
    for g in data['games']:
        values.update(str(v) for v in g['score'].values())
        if g.get('matchday'):values.add(str(g['matchday']))
        for event in g['goals']:values.update(re.findall(r'\d+',event['minute']))
    for p in data['players']:
        for key in ('goals','assists','yellow_cards','red_cards','minutes'):
            if p.get(key) is not None:values.add(str(p[key]))
    # 一覧の「ほかN人」「N人が出場」は材料の名簿を数えた数
    for meta in roster_pages(data):values.update({str(meta['more']),str(meta['count']+meta['more'])})
    # Date is explicitly supplied material, not a guessed match day.
    values.update(re.findall(r'\d+',data['date_jst']))
    import soccer_stats
    for g in data['games']:
        for side in ('home','away'):
            for value in (g.get('match_stats') or {}).get(side,{}).values():
                values.add(f'{value:g}')
                values.update(re.findall(r'\d+',f'{value:g}'))
    for p in data['players']:
        for key in ('shots','on_target','saves','conceded'):
            if p.get(key) is not None:values.add(str(p[key]))
        attack=soccer_stats.attack(p)
        if attack:values.add(str(attack['level']))
    return values


def validate_frame(im,data,clubs):
    from visual_capture import layout_issues, renderer_layout
    body_problems = layout_issues(renderer_layout({'v3_outro': im.info.get('v3_outro'),
        'duo_portraits': im.info.get('duo_portraits', []), 'duo_caption': im.info.get('duo_caption'),
        'short_cast': im.info.get('short_cast')}))
    if soccer_look.v5() or im.info.get('soccer_readable'):
        import soccer_v5_cards as v5
        problems=v5.check_frame(im,clubs)
        if not im.info.get('v3_outro'):
            import soccer_result_story
            extra=set(cards.drawn_numbers(im))-(numeric_material(data)|soccer_result_story.numeric_material(data))
            if extra:problems.append({'numbers_missing_from_material':sorted(extra)})
        return problems + body_problems
    problems=rules.check_layout(im)+cards.check_club_badges(im,clubs)+rules.check_spacing(im)
    if not im.info.get('v3_outro'):
        import soccer_result_story
        extra=set(cards.drawn_numbers(im))-(numeric_material(data)|soccer_result_story.numeric_material(data))
        if extra:problems.append({'numbers_missing_from_material':sorted(extra)})
    return problems + body_problems


def durations(segments,audio):
    if len(segments)!=len(audio):raise ValueError('音声の区間数が原稿と違う')
    times=[]
    import synthesize_narration as sn
    for seg,voice in zip(segments,audio):
        if (seg['text'],seg['speaker'],seg['kind'],seg['meta'])!=(voice.get('text'),voice.get('speaker'),voice.get('kind'),voice.get('meta')):raise ValueError('音声の文/話者/画面が原稿と違う')
        path=Path(voice.get('file') or '')
        if not path.is_file():raise ValueError('実音声がありません')
        actual=sn.audio_duration(path)
        if actual<=0 or abs(actual-float(voice.get('duration') or 0))>.05:raise ValueError('音声の尺が実測と違う')
        times.append(short_common.duration(voice, max(actual,3.0 if seg['kind']=='roster' else 2.6 if seg['kind']=='outro' else 2.0)))
    if sum(times)>results.LIMIT:raise ValueError(f'60秒を超えます: {sum(times):.3f}。声の設定は変えず原稿を短くしてください')
    return times


def ensure_ffmpeg(out):
    installed=shutil.which('ffmpeg')
    if installed:return installed
    import imageio_ffmpeg
    import stat
    directory=(Path(out)/'bin').resolve();directory.mkdir(parents=True,exist_ok=True)
    executable=directory/('ffmpeg.exe' if os.name=='nt' else 'ffmpeg')
    # Linuxでcopyfileすると実行権限が消える。共通の音声結合もPATHから使う。
    shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(),executable)
    if os.name!='nt':executable.chmod(executable.stat().st_mode|stat.S_IXUSR|stat.S_IXGRP|stat.S_IXOTH)
    os.environ['PATH']=str(directory)+os.pathsep+os.environ.get('PATH','')
    return str(executable)


def render_video(data,narr,audio,out):
    __import__('slant_by_episode').set_episode('soccer_results')
    results.validate_data(data)
    __import__('solo_host').validate_audio(audio)
    times=durations(narr['segments'],audio);out.mkdir(parents=True,exist_ok=True);ensure_ffmpeg(out)
    if soccer_look.readable():
        from soccer_readable import minimum_seconds
        times=[max(length,minimum_seconds(seg,data)) for seg,length in zip(narr['segments'],times)]
    if soccer_look.v5():
        times=[max(length,1.45+.25*(len(seg['meta'].get('goals',[]))-1)) if seg['kind']=='result' else length
               for seg,length in zip(narr['segments'],times)]
    # Ceil to complete frames; the resulting actual movie remains inside the strict budget.
    times=[math.ceil(t*FPS)/FPS for t in times]
    if sum(times)>results.LIMIT:raise ValueError('フレームの丸め後に60秒を超える')
    import short_content
    short_content.require(narr, times, out, data, maximum=results.LIMIT, video_name='collespo_soccer_results.mp4')
    track=vc.build_narration_track(audio,times,out)
    if not track:raise ValueError('声つきの動画だけを作る枠です')
    track=short_common.add_audio(track,audio,times,out)
    video=out/'collespo_soccer_results.mp4';clubs=__import__('soccer_result_story').clubs_for(data) if data.get('preview_followup') else resolve_clubs(data);images=[];layouts=[];previous=None;clock=0
    command=['ffmpeg','-y','-f','rawvideo','-vcodec','rawvideo','-pix_fmt','rgb24','-s','1080x1920','-r',str(FPS),'-i','-',
             '-i',str(track),'-c:v','libx264','-preset','veryfast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',
             '-t',str(sum(times)),'-movflags','+faststart',str(video)]
    # 共通締めの比較は完成動画の実記録で判定する（無いと投稿で止まる。11/5 朝）。
    import render_timeline
    timeline=render_timeline.Recorder(FPS,audio,narr)
    with (out/'ffmpeg-render.log').open('w',encoding='utf-8') as log:
        proc=subprocess.Popen(command,stdin=subprocess.PIPE,stderr=log)
        try:
            for i,(seg,duration) in enumerate(zip(narr['segments'],times)):
                timeline.select(audio[i],i)
                r3.set_program_clock(clock);r3.set_caption(seg['text'],duration,sum(times),speaker=seg['speaker'],duo=False,hide_caption=seg['kind']=='outro',caption_units=seg.get('caption_units'),
                               short_expression=timeline.short_expression(i))
                snap=min(3,duration*.6) if seg['kind']=='outro' else min(1.4,duration*.6)
                r3.set_program_clock(clock+snap);im=frame(snap,seg,data,clubs)
                errors=validate_frame(im,data,clubs)
                if errors:raise ValueError(f'画面{i}: {errors}')
                im.save(out/f'{i+1:02d}.png');images.append(im);layouts.append(im.info)
                for k in range(round(duration*FPS)):
                    r3.set_program_clock(clock+k/FPS);im=frame(k/FPS,seg,data,clubs)
                    raw=soccer_look.transition(previous,im,k,FPS);timeline.write(proc.stdin,raw,im)
                previous=im.tobytes();clock+=duration
        finally:
            proc.stdin.close();code=proc.wait();r3.set_program_clock(None)
    if code:raise ValueError('ffmpegの動画生成が失敗。ffmpeg-render.logを確認')
    __import__('sound_mix').verify_short_video(video)
    timeline.save(video,next((Path(s['file']).parent for s in audio if s.get('file')),out))
    from preview_unified_v3 import sheet
    sheet(images,[s['kind'] for s in narr['segments']],out/'all-screens.png',columns=4)
    probe=subprocess.run(['ffmpeg','-hide_banner','-i',str(video)],capture_output=True,text=True,encoding='utf-8',errors='replace')
    match=re.search(r'Duration: (\d+):(\d+):([\d.]+)',probe.stderr)
    if not match:raise ValueError('実動画の尺が読めません')
    seconds=int(match[1])*3600+int(match[2])*60+float(match[3])
    if seconds>results.LIMIT:raise ValueError('実動画が60秒を超える')
    verification={'date_jst':data['date_jst'],'title':results.title(data),'video_seconds':seconds,
                  'voice_seconds':sum(float(s['duration']) for s in audio),'video':str(video),
                  'layout_club_badges_numbers':'PASS','frames':layouts,'voice_settings':'既存設定不変',
                  'publication':'not performed'}
    (out/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in verification.items() if k!='frames'},ensure_ascii=False))
    return verification


def goal_short_narration(data):
    """得点回も速報と同じ試合経過・本人の出場/詳細成績を使う。"""
    # 得点の事実・最終結果・得点時刻・本人の出場/シュートを別の札にする。
    # 既存のv5/v6札を再利用し、材料がない日はgate側で止める。
    base = narration(data)
    detail = __import__('soccer_result_story').narration(data)
    # 元の得点・アシストの冒頭を保ち、後段だけを既存の詳しい結果と共有。
    if base.get('segments'):
        base['segments'] = [base['segments'][0]] + [s for s in detail['segments']
            if s['kind'] not in ('followup','roster','outro','flash-results','other-results')] + [base['segments'][-1]]
    return __import__('short_context').soccer(base, data, readable=soccer_look.readable())



@short_common.narration
def production_narration(data, *, goal_short=False):
    """速報は既存の得点導入、朝の結果は既存の注目試合導入を使う。"""
    if not goal_short and (data.get('short_content_version') == '1108'
                           or data.get('selection_policy') == 'japanese_goal_or_assist'):
        import short_renewal
        return __import__('host_split').adapt(short_renewal.result_program(data), 'soccer_results')
    import soccer_title_v2
    if soccer_title_v2.enabled() and not goal_short:
        return __import__('host_split').adapt(soccer_title_v2.result_narration(data), 'soccer_results')
    narr = goal_short_narration(data) if goal_short else __import__('soccer_result_story').narration(data)
    narr = __import__('short_context').soccer(narr, data, readable=soccer_look.readable())
    if not goal_short and soccer_look.v5() and not any(s['kind'] in ('followup','flash-results','other-results') for s in narr['segments']):
        from soccer_v5_program import add_player_scene
        narr = add_player_scene(narr, data)
    import host_split
    return host_split.adapt(narr, 'soccer_results')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data',type=Path,default=ROOT/'data/soccer_results.json')
    ap.add_argument('--narration-out',type=Path)
    ap.add_argument('--audio-dir',type=Path)
    ap.add_argument('--out',type=Path,default=ROOT/'build/soccer_results')
    ap.add_argument('--goal-short',action='store_true',help='既存の日本人選手の得点・アシスト導入を使う')
    args=ap.parse_args();data=json.loads(args.data.read_text(encoding='utf-8'));narr=production_narration(data,goal_short=args.goal_short)
    import host_split
    if args.audio_dir:
        # 立ち絵欠落で全音声が代役になった場合も、確定後の原稿を読む。
        host_split.render_audio(args.audio_dir, args.out)
        narr = host_split.use_audio(narr, args.audio_dir)
    results.validate_data(data)
    if args.narration_out:
        args.narration_out.parent.mkdir(parents=True,exist_ok=True)
        args.narration_out.write_text(json.dumps(narr,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if not narr['segments']:print('出場した日本人選手がいないため作りません');return
    if args.audio_dir:
        saved=args.out/'narration.json'
        if saved.exists():narr=json.loads(saved.read_text(encoding='utf8'))
        audio=json.loads((args.audio_dir/'manifest.json').read_text(encoding='utf-8'))['segments']
        render_video(data,narr,audio,args.out)
        host_split.bind_video(args.out/'collespo_soccer_results.mp4', args.audio_dir)


if __name__=='__main__':main()
