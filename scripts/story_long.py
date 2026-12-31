"""選手の長編。材料中の {名前} だけが数字の入口。"""
import argparse
import csv
import json
import hashlib
from datetime import datetime, timedelta
from itertools import groupby
import os
from pathlib import Path
import re

import cast_looks
import name_reading_guard
import source_card
import story_scenes
import zunda_tail
from soccer_player_long import Script, JST, ROOT, estimate, load, save, weekly

DATA = ROOT/'data/story_longs.json'
PLAN = ROOT/'data/long_plan.json'
CARD_COUNTS = {'big':1, 'pair':2, 'triple':3}
KINDS = set(CARD_COUNTS) | {'bars', 'dots', 'months', 'games', 'table', 'ask'} | set(story_scenes.KINDS)
# 「のだ」の書き直しを待つ回。公開の検査では外さない。
TAIL_PENDING = set()
TOKEN = re.compile(r'\{([a-zA-Z_]\w*)\}')


def check_rankings(facts):
    # 同値は同順位。その次は同値の人数だけ順位を進める。
    for key, fact in facts.items():
        rank = fact.get('ranking')
        if not rank:
            continue
        values = rank['values']
        x = float(facts[rank['target']]['value'])
        if rank['order'] not in ('asc', 'desc') or x not in values:
            raise ValueError('順位の対象・並び順 '+key)
        better = sum((v < x if rank['order']=='asc' else v > x) for v in values)
        for name, expected in [(key, better+1), (rank['tie'], values.count(x)),
                               (rank['count'], len(values))]:
            if int(facts[name]['value']) != expected:
                raise ValueError('順位と一覧の不一致 '+name)


def expand(m, audit):
    check_rankings(m['facts'])
    def walk(value, path):
        if isinstance(value, list):
            return [walk(x, f'{path}[{i}]') for i, x in enumerate(value)]
        if isinstance(value, dict):
            return {k: walk(x, path+'.'+k) for k, x in value.items()}
        if not isinstance(value, str) or re.search(
                r'[\d{}]|[〇一二三四五六七八九十百千万]+(?:年|月|日|本|点|位|試合|個|人|回|勝|敗|打席|安打|打数|打点|割|％|%)',
                TOKEN.sub(' ', value)):
            raise ValueError('facts を経由していない数字・書式 '+path)
        def replace(match):
            key = match[1]
            fact = m['facts'].get(key, {})
            number = str(fact.get('value'))
            if not re.fullmatch(r'-?\d*\.?\d+', number) or not fact.get('source', '').strip():
                raise ValueError('数字か出典なし '+key)
            audit.append([path, value, number, key, fact['source']])
            return number
        return TOKEN.sub(replace, value)
    return walk(m['script'], 'script')


def dialogue(m, audit=None):
    a = expand(m, [] if audit is None else audit)
    if m['sport'] not in ('mlb', 'soccer') or not a['source'].strip():
        raise ValueError('競技・出典')
    names = m['readings']
    if not names or any(not re.fullmatch('[ァ-ヶー・]+', v) for v in names.values()):
        raise ValueError('固有名詞の読み')
    for name, kana in names.items():
        known = name_reading_guard.player_readings().get(name)
        if known and kana != known:
            raise ValueError('読みが辞書と不一致 '+name)
    kit = Script()
    numbers = [str(f['value']) for f in m['facts'].values()]
    atomic = list(names) + numbers
    previous = chapter = None
    answer = question = False
    for i, scene in enumerate(a['scenes']):
        kind, rows, head = scene['kind'], scene['rows'], scene['heading']
        if kind not in KINDS or kind == previous or not rows or not scene['lines']:
            raise ValueError('場面の型・連続・空欄 '+head)
        if kind in CARD_COUNTS and (len(rows) != CARD_COUNTS[kind]
                                       or any(len(row)!=3 for row in rows)):
            raise ValueError('数字札の行数・項目数')
        if (kind == 'ask') != (i == len(a['scenes'])-1) or (kind == 'ask' and (len(rows) != 1 or len(rows[0]) != 2)):
            raise ValueError('締めは ask（問いと添え書きの1行）')
        if kind in ('bars','dots','games') and any(len(row)!=2 for row in rows):
            raise ValueError('名前と値が必要')
        if kind in story_scenes.KINDS:
            story_scenes.check(kind, rows)
        if kind=='bars' and rows != sorted(rows, key=lambda r: -float(r[1])):
            raise ValueError('棒の並びは大きい順')
        if kind=='months' and (len(rows) not in (2,3) or len(rows[0])<2
                              or any(len(r)!=len(rows[0])+1 for r in rows[1:])):
            raise ValueError('折れ線の月数が不一致')
        previous = kind
        last = i == len(a['scenes'])-1
        panel = 'closing' if last else f'scene_{i:02}' if i else 'opening'
        if i == 0:
            chapter = 'opening'
        elif scene.get('chapter'):
            chapter = kit.chapter(panel, scene['chapter'])
        memo = kit.note('投稿者メモ', scene.get('memo'))
        # 締めは選手の長編と同じ「次に見る」の枠つき。終了画面の要素を、札の数字に重ねない。
        look = (dict(layout='week_ask', chart=kind, question=rows[0][0], sub=rows[0][1]) if last
                else dict(layout='week_story', chart=kind, data=rows, aside=memo, **({'spot': scene['spot']} if scene.get('spot') else {})))
        ref = kit.card(panel, chapter, head, ['　'.join(row) for row in rows], atomic, title=head, **look)
        if m['sport'] == 'mlb':
            # 次の札の先頭を候補から外すと、台詞の長さによらず同じ映像が続かない。
            first = scene['shot']
            following = None if last else a['scenes'][i+1]['shot']
            choices = ('homer', 'onway', 'bullpen', 'dugout')
            if first not in choices or first == following:
                raise ValueError('背景の指定・連続 '+head)
            order = ('dugout', 'bullpen', 'homer', 'onway') if first == 'bullpen' else choices
            shots = [first] + [k for k in order if k not in (first, following)]
            kit.panels[panel]['ground'] = dict(sport='mlb', team=scene['team'], shots=shots)
        else:
            kit.panels[panel]['ground'] = dict(clubs=scene.get('clubs') or m.get('clubs') or [None], shot=i)
        for role, line in scene['lines']:
            if role == 'question':
                if question or '?' not in line.replace('？','?') or estimate(dict(segments=kit.segments)) + 4 > 40:
                    raise ValueError('冒頭の問い')
                question = True
            if role == 'answer':
                if not question or last or len(line)<10 or '？' in line:
                    raise ValueError('締め前の答え')
                answer = True
            if role not in ('question','answer','z','t') or not line.strip():
                raise ValueError('台詞')
            (kit.z if role in ('question','z') else kit.t)(line, ref)
    if not question or not answer:
        raise ValueError('問いと答えが必要')
    kit.outro(ref)
    talks = source_card.attach(kit.segments, m.get('articles') or [])
    ratio = sum(len(s['text']) for s in talks if s['speaker']==3)/sum(len(s['text']) for s in talks)
    if not .33 <= ratio <= .42:
        raise ValueError(f'聞き手 {ratio:.2%}')
    if any(len(list(g))>3 for _,g in groupby(talks, key=lambda s:s['speaker'])):
        raise ValueError('連続は三行まで')

    def call(kind, panel):
        return [dict(kind=kind, text='コレスポ', speaker=n, panel=panel, meta=dict(who=w))
                for n,w in ((3,'ずんだもん'),(2,'めたん'))]
    doc = dict(kind='story_long', baseball_average_voice=m['sport']=='mlb', label=m['day'], top=a['top'], title=a['title'],
               cover=dict(sport=m['sport'], period='', **{'mood':'指さし', **a['cover']}),
               chapters=kit.chapters, panels=kit.panels,
               segments=cast_looks.dress(call('intro','opening')+talks+call('outro','closing'), short=False),
               story_material=m, sanity_materials=[dict(source='story_material', sport=m['sport'],
                                                        date_jst=m['day'], facts=m['facts'])])
    name_reading_guard.validate_dialogue(doc)
    if m['key'] not in TAIL_PENDING:
        zunda_tail.require(talks, m['key'])
    if not 240 <= estimate(doc) <= 360:
        raise ValueError(f'尺 {estimate(doc):.1f}秒')
    return doc


def validate_document(doc):
    if dialogue(doc['story_material']) != doc:
        raise ValueError('長編の材料と台本が不一致')


def metadata(doc, timeline_path=None):
    validate_document(doc)
    a = expand(doc['story_material'], [])
    chapters = weekly.rendered_chapters(doc, timeline_path)
    description = '\n'.join([a['title'], '', a['description'], '', *chapters, '出典：'+a['source'], *source_card.credits(doc['story_material'].get('articles') or []),
                             '音声：VOICEVOX ずんだもん / 四国めたん', '立ち絵: 坂本アヒル'])
    return dict(snippet=dict(title=a['title'], description=description, categoryId='17',
                             tags=[a['cover']['tag'],a['top'],'データ分析'], defaultLanguage='ja', defaultAudioLanguage='ja'))


def fingerprint(m):
    return hashlib.sha256(json.dumps(m, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def status(day, plan, stories):
    rows = [p for p in plan if p['day']==day]
    if len(rows)!=1:
        return '明日の分が無いか重複 '+day
    row = rows[0]
    if 'other' in row:
        return '' if str(row['other'] or '').strip() and 'key' not in row else '別枠の指定が不正 '+day
    m = stories.get(row.get('key'))
    if not m or m['day']!=day or dialogue(m)['title']!=row['title']:
        return '材料なし・不一致 '+day
    if row['status'] != 'reviewed' or row.get('review_hash') != fingerprint(m):
        return '見本を見ていない '+row['title']
    if zunda_tail.scan(dialogue(m)['segments']):
        return 'ずんだもんの「のだ」が抜けている '+row['title']
    return ''


def ready(day, plan, stories, published):
    """その日に出す回の鍵。別枠・準備不足・投稿済みなら空。"""
    if status(day, plan, stories) or day in (published.get('story_long') or {}):
        return ''
    return next(p for p in plan if p['day'] == day).get('key', '')


def check_timing(doc, timeline):
    seconds = timeline['frame_count']/timeline['fps']
    if not 240 <= seconds <= 360:
        raise ValueError(f'完成動画の尺 {seconds:.1f}秒')
    scenes = doc['story_material']['script']['scenes']
    # 最初の二行は共通のタイトルコール。元行番号は1始まり。
    line_id = next(i for i, (role, _) in enumerate(
        (line for scene in scenes for line in scene['lines']), 3) if role == 'question')
    starts = [row['start'] for row in timeline['lines'] if line_id in row['source_line_ids']]
    if not starts or min(starts)>40:
        raise ValueError('完成動画の問いが冒頭40秒にありません')


def validate_upload(args, now=None):
    doc, m = load(args.narration), load(args.games)
    validate_document(doc)
    zunda_tail.require(doc['segments'], m['key'])
    stories = load(DATA)
    plan = load(PLAN)
    when = datetime.fromisoformat(m['day']+'T20:30:00+09:00')
    if (os.getenv('COLLESPO_STORY_LONG')!='on' or args.force or args.video_date!=m['day']
            or args.sport!=m['sport'] or doc['story_material']!=m or stories.get(m['key'])!=m
            or not any(p.get('key')==m['key'] and p['day']==m['day'] for p in plan)
            or status(m['day'],plan,stories) or args.publish_at!=when.isoformat()
            or when <= (now or datetime.now(JST))):
        raise ValueError('公開設定・材料・見本・日付を確認してください')
    timeline = Path(args.narration).parent/'render_timeline.json'
    if Path(args.video).resolve() != (timeline.parent/'collespo_longform.mp4').resolve():
        raise ValueError('投稿対象の動画が違います')
    if len(weekly.rendered_chapters(doc,timeline)) != len(doc['chapters']):
        raise ValueError('完成動画の章がそろっていません')
    check_timing(doc, load(timeline))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--key')
    parser.add_argument('--out-dir',type=Path,default=ROOT/'build/story_long')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--date',help='確認する公開日。省略時は日本の明日')
    parser.add_argument('--sample',action='store_true')
    args = parser.parse_args()
    if args.sample:
        os.environ["COLLESPO_STYLE"] = "v2"
    stories = load(DATA)
    if args.check:
        day = datetime.now(JST).date()+timedelta(days=1)
        if args.date:
            day = datetime.fromisoformat(args.date).date()
        msg = status(str(day), load(PLAN), stories) if day.weekday() in (2,4,6) else ''
        print('::warning::'+msg if msg else '欠けなし（月曜は既存の週まとめ）')
        key = ready(str(day), load(PLAN), stories, load(ROOT/'data/published_videos.json')) if day.weekday() in (2,4,6) else ''
        if key:
            print('予約する回：'+key)
        if os.getenv('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf8') as out:
                out.write('key='+key+'\n')
        return
    m = stories[args.key]
    if m['key']!=args.key:
        raise ValueError('鍵の不一致')
    out = args.out_dir
    audit = []
    doc = dialogue(m,audit)
    save(out/'material.json',m)
    save(out/'dialogue.json',doc)
    save(out/'metadata.json',metadata(doc))
    length = f"見積もり {estimate(doc):.1f}秒"
    print(doc['title'],length,'review_hash',fingerprint(m))
    lines = []
    last = None
    for s in doc['segments']:
        if s['panel'] != last:
            last = s['panel']
            lines.append('\n【'+last+'　'+doc['panels'][last]['heading']+'】')
        lines.append(s['meta']['who']+'　'+s['text'])
    (out/'台本.txt').write_text('\n'.join([doc['title'],length,*lines]),encoding='utf8')
    with (out/'照合.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f).writerows([['場所','原文','数字','facts','出典・計算'],*audit])
    if args.sample:
        import render_soccer_weekly, longform_cover
        render_soccer_weekly.frames(doc,out/'frames')
        longform_cover.render(**doc['cover'],out=out/'thumb.png')
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf8') as f:
            f.write(f"video_date={m['day']}\nsport={m['sport']}\npublish_at={m['day']}T20:30:00+09:00\n")


if __name__=='__main__':
    main()
