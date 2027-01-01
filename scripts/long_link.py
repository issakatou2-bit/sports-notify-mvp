"""公開済みの長編とショートを登録名で結ぶ。"""
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import re

import video_visibility
from soccer_national import JST

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
PUBLIC = ROOT / 'build/public_longs.json'
PLAYER = ('soccer_player_long', 'soccer_year_long')
SUBJECTS = {'keeper': 'セーブ率', 'shots': '決定率', 'year': '年間ゴール'}


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def published(row, now, days):
    if not video_visibility.is_public(row, now) or row.get('privacy') == 'private':
        return None
    when = video_visibility.publish_time(row) or video_visibility.publish_time({'publish_at': row.get('published_at')})
    if when and now - timedelta(days=days) <= when <= now:
        return when.astimezone(JST)


def parents(ledger, now):
    import soccer_player_long as player
    materials = read(player.DATA)['players']
    for kind in PLAYER:
        for key, row in ledger.get(kind, {}).items():
            when = published(row, now, 60)
            if not when:
                continue
            # 同じ材料日でも年まとめとGKがある。題も長編の生成元と照合する。
            records = (read(p)['history'][-1] for p in (DATA/'publications/soccer').glob(f'{kind}_{key}-*.json'))
            if not any(r.get('video_id') == row['video_id'] and r.get('state') in ('scheduled', 'published', 'public')
                       for r in records):
                continue
            for slug, m in reversed(materials.items()):
                if m['day'] == key and player.title(m) == row['title']:
                    data = dict(kind=kind, key=key, slug=slug, player=m, can_make=True)
                    if m.get('view', 'shots') == 'shots':
                        # 年まとめの得点直前のスコアは同じ試合の得点数まで一致した場合だけ使う。
                        year = materials.get('japan-goals-' + key[:4], {})
                        flow = [g for g in year.get('goals', []) if g['name'] == m['name'] and g['club'] == m['club']
                                and any((g['day'], g['rival'], g['final']) == (x['day'], x['rival'], [x['scored'], x['against']])
                                        for x in m['matches'])]
                        if len(flow) == m['goals'] and all(sum(g['day'] == x['day'] for g in flow) == x['goals'] for x in m['matches']):
                            data['flow'] = flow
                    yield dict(row, when=when, data=data)
                    break


def candidates(ledger, now):
    """個人編のほか、週間・カップ戦は得点やアシストが記録された選手を引く。"""
    import scheduled_longs as longs
    yield from parents(ledger, now)
    cups = longs.load(longs.RECEIPTS).get(longs.CUP, {})
    for kind, subject in [('soccer_weekly', '週間成績'), (longs.CUP, 'カップ戦')]:
        for key, row in ledger.get(kind, {}).items():
            when = published(row, now, 60)
            if not when:
                continue
            games = row.get('soccer_scorer_snapshot', [])
            if kind == longs.CUP and cups.get(key, {}).get('video_id') == row['video_id']:
                games = cups[key]['material']['rows']
            for game in games:
                for person in game.get('players', []):
                    if person.get('name') and (person.get('goals') or person.get('assists')):
                        m = dict(person, view=kind, club=person.get('club', ''), subject=subject)
                        yield dict(row, when=when, data=dict(kind=kind, key=key, player=m))


def subjects(m):
    rows = m['goals'] if m.get('view') == 'year' else [m]
    return ({r['name'] for r in rows}, {r['club'] for r in rows if r.get('club')})


def choose(doc, candidates):
    """構造化された主役を優先。題は助詞や区切りを含む語境界で照合する。"""
    summary = doc.get('topic_summary') or {}
    if not isinstance(summary, dict):
        summary = {}
    names = {s for x in (doc, summary) for s in [x.get('name'), *(x.get('names') or [])] if isinstance(s, str)}
    for p in summary.get('players') or []:
        if isinstance(p, dict) and p.get('athlete_id') and str(p['athlete_id']) == str(doc.get('player_id')):
            names.add(p.get('name'))
    clubs = {x for x in (doc.get('club'), summary.get('club'), *(doc.get('clubs') or {})) if isinstance(x, str)}
    title = doc.get('title', '')
    def hit(values, pool):
        return bool(values & pool) or any(re.search(
            r'(?:^|[\s｜・【】、：対]|の|と|は|た)' + re.escape(word) + r'(?=$|[\s｜・【】、：対0-9]|[はのともがにでを]|戦)', title)
            for word in pool if word)

    ids = {str(x[k]) for x in (doc, summary) for k in ('player_id', 'athlete_id') if x.get(k)}
    ranked = []
    for parent in candidates:
        m = parent['data']['player']
        people, teams = subjects(m)
        same = hit(names, people) or any(str(m[k]) in ids for k in ('player_id', 'athlete_id') if m.get(k))
        if same or hit(clubs, teams) or (m.get('club_id') and str(m['club_id']) == str(summary.get('club_id') or doc.get('club_id'))):
            ranked.append((same, parent))
    return max(ranked, key=lambda pair: (pair[0], pair[1]['when']))[1] if ranked else None


def confirmed():
    try:
        snapshot = read(PUBLIC)
        age = datetime.now(JST) - datetime.fromisoformat(snapshot['checked_at'])
        if (timedelta(0) <= age <= timedelta(hours=2) and snapshot['run'] == os.getenv('GITHUB_RUN_ID')
                and snapshot['attempt'] == os.getenv('GITHUB_RUN_ATTEMPT')):
            return set(snapshot['ids'])
    except (OSError, ValueError, KeyError):
        pass
    return set()


def verify():
    import pilot_upload
    import scheduled_longs
    ids = []
    try:
        service = pilot_upload.youtube_client()
        checked = set()
        for parent in candidates(read(scheduled_longs.LEDGER), datetime.now(JST)):
            if parent['video_id'] in checked:
                continue
            checked.add(parent['video_id'])
            try:
                scheduled_longs.confirm_public(service, parent['video_id'])
                ids.append(parent['video_id'])
            except Exception as err:
                print('長編の案内を見送り', type(err).__name__)
    except Exception as err:
        print('公開照合を見送り', type(err).__name__)
    PUBLIC.parent.mkdir(parents=True, exist_ok=True)
    PUBLIC.write_text(json.dumps(dict(ids=ids, checked_at=datetime.now(JST).isoformat(), run=os.getenv('GITHUB_RUN_ID'),
                                      attempt=os.getenv('GITHUB_RUN_ATTEMPT'))), encoding='utf8')


def link(m, video_id):
    subject = m.get('subject') or SUBJECTS[m.get('view', 'shots')]
    return dict(video_id=video_id, day=m.get('day'), name=m['name'], label=f"{m['name']}の{subject}")


def prepare(doc, audio, times, fps):
    """原稿照合後に元の音声を残したまま案内の実測尺を試す。"""
    if os.getenv('COLLESPO_OUTRO_LONG') != 'on' or doc['segments'][-1]['kind'] != 'outro':
        return
    ids = confirmed()
    if not ids:
        return
    parent = choose(doc, [p for p in candidates(read(DATA/'published_videos.json'), datetime.now(JST)) if p['video_id'] in ids])
    if not parent:
        return
    info = doc['long_link'] = link(parent['data']['player'], parent['video_id'])
    if not audio or audio[-1].get('speaker') != 2 or sum(times[:-1]) >= 43:
        return
    import synthesize_narration as sn
    import name_reading_guard
    path = Path(audio[-1]['file']).with_name('outro_long.wav')
    line = f"続きは長編で。{info['label']}よ。"
    try:
        with name_reading_guard.dialogue_scope(doc):
            if not sn.synth_one(line, 2, path):
                return
        duration = sn.audio_duration(path)
    except (OSError, ValueError, RuntimeError):
        return
    if not duration or not math.isfinite(duration) or duration <= 0:
        return
    seconds = math.ceil(max(2, duration + .12)*fps)/fps
    if sum(math.ceil(t*fps) for t in times[:-1]) + math.ceil(seconds*fps) > 45*fps:
        return
    doc['segments'][-1].update(text=line)
    audio[-1].update(text=line, file=str(path), duration=duration, long_link=True)
    times[-1] = seconds


def card(im, info):
    if not info:
        return im
    from PIL import Image, ImageDraw, ImageOps
    import review_render_v3 as r3
    d = ImageDraw.Draw(im)
    x = r3.LEFT
    text = '長編：' + info['label']
    font = r3.font(40)
    cover = None
    paths = [folder / f"{info['video_id']}.{ext}" for folder in
             (ROOT/'build/thumbnails', DATA/'thumbnails', ROOT/'assets/thumbnails') for ext in ('jpg', 'png', 'webp')]
    local = ROOT/'build/soccer_player_long'
    if (local/'material.json').is_file() and info.get('day'):
        try:
            saved = read(local/'material.json')
            if saved.get('day') == info['day'] and saved.get('name') == info['name']:
                paths.append(local/'thumb.png')
        except (OSError, ValueError):
            pass
    for path in paths:
        if path.is_file():
            try:
                with Image.open(path) as src:
                    cover = ImageOps.fit(src.convert('RGB'), (160, 90))
                break
            except OSError:
                continue
    offset = 188 if cover else 30
    while x + d.textlength(text, font=font) + offset + 28 > 930:
        text = text.rstrip('…')[:-1] + '…'
    right = x + max(620, int(d.textlength(text, font=font)) + offset + 28)
    top = 866 + r3.OUTRO_DROP
    d.rounded_rectangle((x, top, right, top+112), radius=14, fill=(16, 28, 56), outline=(52, 66, 100), width=2)
    if cover:
        mask = Image.new('L', cover.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 159, 89), 10, fill=255)
        im.paste(cover, (x+12, top+11), mask)
    r3._text(d, (x+offset, top+56), text, font=font, fill=(241, 245, 249), anchor='lm')
    im.info['short_visible_texts'].append(text)
    return im

def highlights(data):
    """問いごとに縦の画面と長編で次に扱う問いをまとめる。"""
    import soccer_player_long as player
    import soccer_shots_story as story
    m = data['player']
    f = (player.keeper(m) or player).facts(m)
    name = m['name']
    def panel(ask, answer, heading, rows, kind='numbers', **scene):
        a, b, _, _, meta = story.panel(ask, answer, kind, m, **scene)
        if kind == 'scored':
            meta['scene']['rows'] = meta['scene'].pop('games')
        if kind == 'yearworth':
            meta['scene'].update(rows=y['worth'][:5], ask='その選手の得点を引いて比較')
        if kind == 'yearrace':
            meta['scene']['rows'] = y['rows']
        if kind == 'numbers':
            meta['scene'].update(heading=heading, rows=rows)
        return a, b, heading, rows, meta

    def episode(key, title, question, panels, memo):
        return dict(key=key, title=title, next_question=question, panels=panels, memo=memo)

    if m.get('view') == 'year':
        y = story.year_material(m)
        first, second = y['rows'][:2]
        top = y['worth'][0]
        return [episode('worth', f"{m['year']}年の日本人ゴールで勝ち点を最も増やした選手", 'どの試合で勝ち点が動いたかも長編で見たわ。', [
            panel('ゴールの重みが気になるのだ！ 勝ち点で見ると誰が上なのだ？',
                  f"{m['year']}年のヨーロッパの5大リーグで、日本人{f['people']}人が{f['count']}得点。まずは得点の順よ。",
                  '日本人選手の得点', [('得点', f['count']), ('選手', f['people'])], 'yearrace',
                  year=y['year'], start=0, stop=f['count']),
            panel('勝ち点に直すと見え方も変わりそうなのだ。',
                  'その選手のゴールだけを引いて、勝ちなら3、引き分けなら1、負けなら0として、実際の勝ち点と比べるの。',
                  '勝ち点の計算', [('勝ち', 3), ('引き分け', 1), ('負け', 0)]),
            panel('接戦のゴールが効くのだ。',
                  f"いちばん多いのは{top['name']}で、増えた勝ち点は{top['worth']}。{first['name']}が{len(first['days'])}得点、{second['name']}が{len(second['days'])}得点の年よ。",
                  '増やした勝ち点', [(p['name'], p['worth']) for p in y['worth'][:5]], 'yearworth')],
            ['5大リーグの試合', 'だけの計算です'])]
    if m.get('view') == 'keeper':
        gap = round(f['rate']-f['average'], 1)
        middle = (f['among']+1)/2
        place = ('いちばん上よ' if f['rank'] == 1 else '上から3番目までに入っているの' if f['rank'] <= 3 else
                 '真ん中より上ね' if f['rank'] < middle else '真ん中より下ね' if f['rank'] > middle else 'ちょうど真ん中ね')
        compare = f'平均を{gap}ポイント上回ったわ' if gap > 0 else f'平均を{-gap}ポイント下回ったわ' if gap < 0 else '平均と同じよ'
        rank = episode('save-rank', f"{name}のセーブ率{f['rate']}%は{m['league']}で何位か",
                       '失点が多い試合でどれだけ率が動くかは、長編で調べたわ。', [
            panel(f'{name}のセーブが光るのだ！ リーグで何番目なのだ？',
                  f"{m['league']}で、{name}は{f['faced']}本のうち{m['saves']}本を止めたわ。セーブ率は{f['rate']}パーセントよ。",
                  f'{name}のセーブ率', [('止めた', m['saves']), ('決められた', m['conceded']), ('セーブ率', f"{f['rate']}%")], opening=True),
            panel('みんなの数字と並べて見たいのだ。',
                  f"オウンゴールを除いて、リーグ全体は{f['average']}パーセント。{name}は{compare}。",
                  'リーグと比較', [('平均', f['average']), (name, f['rate'])], 'average',
                  name=name, rate=f['rate'], average=f['average'], gap=gap),
            panel('ほかのキーパーの中では、どのあたりなのだ？' if gap <= 0 or f['rank'] == 1 else '平均より上でも、上にはまだいるのだ。',
                  f"{m['least']}試合以上に出たキーパー{f['among']}人のうち、{name}は{f['rank']}位。{place}。",
                  'セーブ率の順位', [('出場条件', f"{m['least']}試合以上"), ('対象', f"{f['among']}人"), (name, f"{f['rank']}位")])],
            ['オウンゴールは', '数えていません'])
        worst = f['worst']
        if not worst:
            return [rank]
        return [rank, episode('swing', f"{name}のセーブ率は3失点以上の試合でどれだけ変わるか",
                              '昨季の守護神とどう違うかも長編で見たわ。', [
            panel(f'{name}のセーブ率って、失点の多い日でどれほど変わるのだ？',
                  f"{m['league']}の{len(m['matches'])}試合で、セーブは{m['saves']}本。オウンゴールを除く失点は{m['conceded']}で、セーブ率は{f['rate']}パーセントよ。",
                  f'{name}のセーブ率', [('止めた', m['saves']), ('決められた', m['conceded']), ('セーブ率', f"{f['rate']}%")], opening=True),
            panel('失点が重なった日に注目なのだ。',
                  f"3失点以上が{len(worst)}試合。その中で合わせて{sum(g['conceded'] for g in worst)}失点だったの。",
                  '3失点以上の試合', [(g['rival'], str(g['conceded'])+'失点') for g in worst[:3]]),
            panel('失点の多い試合を外すと、どれくらい率が動くのだ？',
                  f"残りの{len(m['matches'])-len(worst)}試合に限ると、セーブ率は{f['kept']}パーセント。全試合との差は{abs(round(f['kept']-f['rate'],1))}ポイントよ。",
                  'セーブ率の比較', [('全試合', f"{f['rate']}%"), ('3失点未満', f"{f['kept']}%")])],
            ['オウンゴールは', '数えていません'])]
    goals, shots = m['goals'], m['shots']
    best = f['best']
    rows = [dict(rival=g['rival'], goals=g['goals'], score=f"{g['scored']}-{g['against']}",
                 mark='W' if g['scored'] > g['against'] else 'D' if g['scored'] == g['against'] else 'L')
            for g in f['scored']]
    flow = data.get('flow')
    result = f"{name}が決めた{len(rows)}試合で、{m['club']}は{f['win']}勝{f['draw']}引き分け{f['loss']}敗よ。"
    if flow:
        first = sum(g['before'] == [0, 0] for g in flow)
        equal = sum(g['before'][0]+1 == g['before'][1] for g in flow)
        ahead = sum(g['before'][0] > g['before'][1] for g in flow)
        if first+equal+ahead == goals:
            result = f"先制が{first}点、同点に追いついたのが{equal}点、リードを広げたのが{ahead}点。得点した試合は{f['win']}勝{f['draw']}引き分け{f['loss']}敗よ。"
    return [episode('locations', f'{name}の{goals}得点はどこから決めた シュート{shots}本の位置',
                    '少ないシュートで決めた理由は、長編で調べたわ。', [
        panel(f'{name}のゴール、見事なのだ！ どこから決めているのだ？',
              f"{m['league']}で打ったシュートは{shots}本。黄緑がゴールよ。{f['inside_goals']}点がペナルティエリアの中からね。",
              'シュートの位置', [('シュート', shots), ('得点', goals), ('エリア内得点', f['inside_goals'])],
              'pitch', points=m['points'], shots=shots, goals=goals, inside=f['inside'], opening=name),
        panel('ゴールの近くに集まっているのだ。',
              f"エリアの中から{f['inside']}本、外からは{f['outside']}本。{best['rival']}戦では、{best['shots']}本打って{best['goals']}点を決めたわ。",
              'エリアの内と外', [('中', f['inside']), ('外', f['outside'])],
              'pitch', points=m['points'], away=f['outside'], inside=f['inside'], plain=True),
        panel('試合のどんな場面で決めたかも気になるのだ。', result,
              '得点した試合', [('勝ち', f['win']), ('引き分け', f['draw']), ('負け', f['loss'])],
              'scored', name=name, goals=goals, games=rows[:5])], ['シュートの位置は', 'ESPNの記録です']),
        episode('accuracy', f'{name}のシュートは何本が枠に飛んだか', '枠に飛んだ後の決定率も長編で比べたわ。', [
            panel(f'{name}はよく決めるのだ！ どれくらい枠に飛ばしているのだ？',
                  f"{m['league']}で、{name}は{m['games']}試合に出てシュート{shots}本。枠に飛んだのは{m['on_target']}本よ。",
                  '枠内シュート', [('シュート', shots), ('枠内', m['on_target'])], 'pitch',
                  points=m['points'], shots=shots, goals=goals, on_target=m['on_target'], opening=name),
            panel('枠の中に飛ぶ割合に注目なのだ。',
                  f"シュートのうち枠に飛んだ割合は{f['on_share']}パーセント。リーグ全体は{f['league_on_share']}パーセントね。",
                  '枠内の割合', [(name, f"{f['on_share']}%"), ('リーグ全体', f"{f['league_on_share']}%")]),
            panel('リーグの平均と同じ割合なら、枠に飛ぶのは何本くらいなのだ？',
                  f"リーグ平均なら{shots}本のうちおよそ{round(shots*f['league_on_share']/100)}本が枠内。実際は{m['on_target']}本で、そこから{goals}点を決めたわ。",
                  '枠に飛んだ本数', [('平均なら', round(shots*f['league_on_share']/100)), (name, m['on_target'])])], ['枠に飛んだ割合は', '枠内÷全シュート'])]


def comparable(rows):
    """同じ単位の数だけの2行なら、棒の長さで比べられる値を返す。順位や日付は長さにしない。"""
    found = [re.fullmatch(r'(\d+(?:\.\d+)?)(%|本|点|得点|失点|試合|回|人|分)?', str(value).strip()) for _, value in rows]
    if len(rows) != 2 or not all(found) or len({m[2] for m in found}) != 1:
        return None
    values = [float(m[1]) for m in found]
    return values if max(values) > 0 else None


def numbers(ask, tell, scene):
    from soccer_shots_motion import L, R, put, s2, FAINT, DIM
    put(ask, ask.layer(0, 'fade', .2), (L, 315), scene['heading'], 76, R-L)
    first = scene.get('opening')      # 動画の最初の画面は、値も問いの間から出す（空の札だけで始めない）
    bars = comparable(scene['rows'])
    for i, (label, value) in enumerate(scene['rows']):
        y = 470 + i*(270 if bars else 226)
        put(ask, ask.layer(.1, 'fade', .2), (L, y), label, 58, 420)
        side = ask if first else tell
        put(side, side.layer(.1 if first else .2+i*.5, 'fade', .3), (R, y), str(value), 94, 410, s2.ACCENT, anchor='rm')
        if bars:
            share = bars[i]/max(bars)
            ask.layer(.1, 'fade', .2).rounded_rectangle((L, y+76, R, y+116), 14, fill=FAINT)

            def bar(d, u, y=y, share=share, best=share == 1):
                if share:
                    d.rounded_rectangle((L, y+76, L+max(28, (R-L)*share*s2.ease_out(u)), y+116), 14, fill=s2.ACCENT if best else DIM)
            side.live(.1 if first else .2+i*.5, .7, bar)


def narration(data, h, video_id):
    import cast_looks
    import short_common
    import soccer_national_topics as topics
    m = data['player']
    key = f"{data['kind']}:{data['key']}:{h['key']}"
    source = 'https://www.espn.com/soccer/'
    segments = cast_looks.dress(topics.dialogue_segments(key, h['panels'], None, reactions=()))
    doc = short_common.prepare(dict(program='long_highlight', topic=key, topic_key=key, title=h['title']+' #Shorts',
        label=m['league'], screen_title=m['league'], date_jst=m['day'], source_url=source, source_urls=[source],
        credit='ESPN', segments=segments, duration_budget=dict(limit=45, grace=0), long_material=data,
        highlight_key=h['key'], memo=h['memo'], long_video_id=video_id, long_link=link(m, video_id),
        outro_cta='選手の深掘りはチャンネル登録で',
        sanity_materials=[dict(source=m['source'], sport='soccer', facts=m)]))
    doc['segments'][-1]['text'] = h['next_question']
    doc['segments'][-1]['meta']['long_question'] = True
    if data.get('flow'):
        doc['sanity_materials'].append(dict(source=m['source'], sport='soccer', facts=data['flow']))
    return topics.tone_gate(doc)


def repeated(ledger, data, h):
    key = f"{data['kind']}:{data['key']}:{h['key']}"
    if key in ledger.get('long_highlight', {}):
        return True
    terms = {'locations': r'どこから|シュート.*位置|得点位置', 'accuracy': r'枠内率|枠に飛|枠内シュート',
             'save-rank': r'セーブ率.*(位|番目|順位)', 'swing': r'3失点.*セーブ率|セーブ率.*3失点',
             'worth': r'増やした勝ち点|勝ち点を.*増やし'}
    who = data['player']['name'] if h['key'] != 'worth' else data['player']['year']
    for kind, rows in ledger.items():
        if kind in PLAYER or kind.endswith('_long') or kind == 'soccer_weekly':
            continue
        for row in rows.values():
            title = row.get('title', '')
            if str(who) in title and re.search(terms[h['key']], title):
                return True
    return False


def due(ledger, now, sample=False):
    """翌日と3日後の昼。予約済みの同じ枠には重ねない。"""
    noon = now.astimezone(JST).replace(hour=12, minute=0, second=0, microsecond=0)
    if not sample:
        occupied = {video_visibility.publish_time(r) for rows in ledger.values() for r in rows.values()
                    if video_visibility.is_public(r, noon + timedelta(hours=2))}
        noon = next((noon + timedelta(minutes=offset) for offset in (0, 30, 60, 90)
                     if noon + timedelta(minutes=offset) not in occupied), None)
        if noon is None or now >= noon - timedelta(minutes=5):
            return
    ids = confirmed()
    for parent in parents(ledger, now):
        d = parent['data']
        age = (noon.date() - parent['when'].date()).days
        if parent['video_id'] not in ids:
            continue
        for day, h in zip((1, 3), highlights(d)):
            if (sample or age == day) and not repeated(ledger, d, h):
                yield parent, h, noon
                if not sample:
                    return
                break


def shortlist(out, ledger, now, count):
    import scheduled_longs as longs
    sample = os.getenv('COLLESPO_SAMPLE_ONLY') == 'true'
    for parent, h, noon in due(ledger, now, sample):
        count += 1
        folder = out / str(count)
        d = parent['data']
        doc = longs.highlight_narration(d, h['key'], parent['video_id'])
        longs.national.save(folder/'narration.json', doc)
        longs.national.save(folder/'material.json', d)
        target = noon.isoformat() if not sample and os.getenv('COLLESPO_PLAYER_HIGHLIGHT') == 'true' else 'sample'
        (folder/'player_slot.txt').write_text(target+'\n', encoding='utf8')
    return count


def validate_slot(doc, at, ledger, now):
    if (os.getenv('COLLESPO_PLAYER_HIGHLIGHT') != 'true' or os.getenv('COLLESPO_SAMPLE_ONLY') == 'true'
            or not any(p['video_id'] == doc['long_video_id'] and p['data'] == doc['long_material']
                       and h['key'] == doc['highlight_key'] and noon == at for p, h, noon in due(ledger, now))):
        raise ValueError('選手の長編・公開設定・昼の枠を確認してください')


def views():
    counts = {}
    for file, group, field in [('analytics', 'days', 'video'), ('early_views', 'runs', 'id')]:
        path = DATA/f'{file}.json'
        if path.is_file():
            for batch in read(path)[group].values():
                for row in batch.get('videos', []):
                    video = row.get(field)
                    counts[video] = max(counts.get(video, 0), int(row.get('views') or 0))
    return counts


def recent(ledger, now):
    from upload_youtube import LANDSCAPE_KINDS
    return {row['video_id']: (kind, key, row)
            for kind, rows in ledger.items() if kind not in LANDSCAPE_KINDS and kind not in PLAYER
            for key, row in rows.items() if published(row, now, 30)}


def related(ledger, now, existing, limit=10):
    available = list(candidates(ledger, now))
    counts = views()
    pairs = {}
    for vid, (kind, key, child) in recent(ledger, now).items():
        parent = None
        if kind == 'long_highlight':
            parent = next((p for p in available if key.startswith(
                f"{p['data']['kind']}:{p['data']['key']}:")), None)
        elif kind.startswith('soccer_') or kind == 'daily_soccer':
            parent = choose(child, available)
        if parent:
            pairs[vid, parent['video_id']] = child['title'], parent['title']
        else:
            for pair, titles in existing.items():
                if pair[0] == vid:
                    pairs[pair] = titles
                    break
    ranked = sorted(pairs, key=lambda p: (-counts.get(p[0], 0), p))
    return {pair: pairs[pair] for pair in ranked[:limit]}


if __name__ == '__main__':
    verify()
