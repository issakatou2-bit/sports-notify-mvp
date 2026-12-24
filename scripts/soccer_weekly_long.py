"""欧州日本人の週まとめ。既存の日次取得と確定文だけを使う（生成APIなし）。"""
import cast_looks
import argparse
import copy
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import soccer_results as results

ROOT = Path(__file__).resolve().parents[1]
JST = results.JST
SWITCH = 'COLLESPO_SOCCER_WEEKLY_LONG'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


def week_window(monday):
    monday = date.fromisoformat(str(monday))
    if monday.weekday() != 0:
        raise ValueError('週キーは月曜日です')
    end = datetime.combine(monday, time(9), JST)
    return end-timedelta(days=7), end


def current_week(now=None):
    now = (now or datetime.now(JST)).astimezone(JST)
    monday = now.date()-timedelta(days=now.weekday())
    if now < datetime.combine(monday, time(9), JST):
        monday -= timedelta(days=7)
    return monday.isoformat()


def nightly_days(monday):
    start, end = week_window(monday)
    # 日次は7:15締め。開始日の夜から、終了日の7:15〜9:00を含む夜まで。
    return [(start.date()+timedelta(days=i)).isoformat() for i in range(8)]


def collect(monday, directory, runner=None):
    """取得は既存CLI（内部でsoccer_results.build）へ一任。失敗は空週と扱わない。"""
    runner = runner or subprocess.run
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    nights = []
    for day in nightly_days(monday):
        path = directory/f'results_{day}.json'
        runner([sys.executable, str(ROOT/'scripts/soccer_results.py'), '--date', day,
                '--out', str(path)], check=True)
        nightly = load(path)
        results.validate_data(nightly)
        nights.append(nightly)
    return nights


def identity(club):
    import club_display_names as clubs
    return (clubs.lookup(club) or {}).get('id')


def club_label(value):
    import club_display_names as clubs
    label = clubs.display(value) if clubs.lookup(value) else results.ne.club_name_jp(value)
    if (re.search(r'[A-Za-z]', label) and not re.search(r'[一-龯ぁ-んァ-ヶ]', label)
            and label not in latin_display_names()):
        raise ValueError('英字のクラブ名が残っています: '+label)
    return label


UNKNOWN_OPPONENT = 'カップ戦の対戦相手'


def label_or(value, fallback):
    try:
        return club_label(value)
    except ValueError:
        print(f'::warning::クラブ名の辞書に無いため「{fallback or "省略"}」にします: {value}')
        return fallback


def name_cup_opponents(game):
    """国内カップで当たる下部のクラブが辞書に無くても、1週間分を止めない（12/7・12/21 に番組ごと落ちた）。
    日本人選手の所属クラブとリーグ戦の相手は、これまでどおり英字のまま出さずに止める。"""
    if game['league'] in results.LEAGUES:
        return
    own = {p['side'] for p in game['players']}
    for side in ('home', 'away'):
        if side not in own:
            game[side]['name_jp'] = label_or(game[side]['name_jp'], UNKNOWN_OPPONENT)


def display_names():
    import club_display_names as clubs
    names = set(results.ne.SOCCER_CLUB_NAME_JP.values())
    for row in clubs.rows():
        names.update(row.get(key) or '' for key in ('display', 'short', 'legacy', 'current'))
    return {n for n in names if n}


def latin_display_names():
    # 表示名の表に英字だけで載せた名前（PSV・AZ・NEC・PSG・QPR）は、日本の報道でもこの形。
    # 表に無い英字だけを止める（11/9 15時の週の長編が「PSV」で止まった）。
    return {n for n in display_names()
            if re.search(r'[A-Za-z]', n) and not re.search(r'[一-龯ぁ-んァ-ヶ]', n)}


def known_japanese_names():
    # 表示名の表にある日本語の名前（マンチェスターU、ボルシアMG、ハンブルガーSV等）は、
    # 英字を含んでも正しい。略号を1つずつ許すと、表に足した名前のたびに止まる（11/3「U」で停止）。
    names = display_names()
    return sorted((n for n in names if re.search(r'[ァ-ヶ]', n) and re.search(r'[A-Za-z]', n)), key=len, reverse=True)


def check_public_names(text):
    for name in known_japanese_names():
        text = text.replace(name, '')
    for name in sorted(latin_display_names(), key=len, reverse=True):
        text = re.sub(r'(?<![A-Za-z])'+re.escape(name)+r'(?![A-Za-z])', '', text)
    # リーグ名・大会の略号（セリエA、CL等）は保つ。
    allowed = {'A', 'B', 'C', 'CL', 'EL', 'PK'}
    unknown = sorted({m[0] for m in re.finditer(r'[A-Za-z]+', text) if m[0] not in allowed})
    if unknown:
        raise ValueError('英字のクラブ名が残っています: '+'、'.join(unknown))


def injury_notes(payload, end):
    if not payload:
        return {}
    try:
        updated = results.utc(payload['updated_at'])
    except (ValueError, KeyError, TypeError):
        return {}
    if not end-timedelta(days=2) <= updated <= end+timedelta(days=2):
        return {}
    if payload.get('source') != 'https://fantasy.premierleague.com/api/bootstrap-static/':
        return {}
    months = dict(zip('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), range(1, 13)))
    notes = {}
    for name, row in payload.get('players', {}).items():
        news = row.get('news') or ''
        if row.get('out') is not True or not re.search(r'\binjury\b', news, re.I):
            continue
        note = 'けがで離脱中'
        match = re.search(r'\bExpected back (\d{1,2}) ('+'|'.join(months)+r')\s*$', news)
        if match:
            day, month = int(match[1]), months[match[2]]
            try:
                date(end.year+(month < end.month), month, day)
            except ValueError:
                pass
            else:
                note += f'、{month}月{day}日に復帰見込み'
        notes[name] = dict(name=name, name_en=row.get('name_en'), club=club_label(row['club_jp']), note=note)
    return notes


def fetch_context(games):
    """順位と次戦も既存の取得部品で。取得できた項目だけ返す。"""
    import soccer_result_context as context
    previews = [dict(home=g['home']['name_en'], away=g['away']['name_en'],
                     competition_code=g['league']) for g in games]
    # カップだけ出たクラブのリーグ順位・次戦も取得する。
    for code in results.LEAGUES:
        if previews:
            previews.append(dict(previews[0], competition_code=code))
    today = (datetime.now(JST).date()-timedelta(days=1)).isoformat()
    tables, upcoming = {}, []
    # CL等と国内リーグに同じクラブがいても、カップの順位で上書きしない。
    for code in sorted({g['competition_code'] for g in previews}):
        preview = dict(games=[g for g in previews if g['competition_code'] == code])
        _, table, matches = context.after_context(dict(date_jst=today), preview)
        tables.update({k: row for k, row in table.items() if row.get('competition') in results.LEAGUES})
        upcoming.extend(matches)
    return dict(tables=tables, upcoming=upcoming,
                as_of=datetime.now(timezone.utc).isoformat())


def aggregate(nights, monday, context=None, availability=None):
    start, end = week_window(monday)
    seen = {}
    for night in nights:
        for game in night['games']:
            if not start <= results.utc(game['finished_utc']).astimezone(JST) < end:
                continue
            key = str(game['id'])
            if key in seen:
                # 同じ試合の内容が変わった場合は黙って片方を採らない。
                fields = ('score', 'players', 'home', 'away', 'finished_utc')
                game = copy.deepcopy(game)
                name_cup_opponents(game)
                if any(seen[key].get(k) != game.get(k) for k in fields):
                    raise ValueError('重複試合の材料が不一致: '+key)
                continue
            seen[key] = copy.deepcopy(game)
            name_cup_opponents(seen[key])
    games = sorted(seen.values(), key=lambda g: (g['start_utc'], str(g['id'])))
    people = {}
    for g in games:
        for p in g['players']:
            if p['event_id'] != g['id'] or p['status'] not in results.STATUS:
                raise ValueError('選手の試合・出場区分が不正')
            who = p.get('name_en') or p['name']
            person = people.setdefault(who, dict(name=p['name'], name_en=p.get('name_en'), matches=[]))
            side = p['side']
            other = 'away' if side == 'home' else 'home'
            gf, ga = g['score'][side], g['score'][other]
            person['matches'].append(dict(
                event_id=g['id'], date=results.utc(g['finished_utc']).astimezone(JST).date().isoformat(),
                finished_utc=g['finished_utc'], competition=g['league_jp'], competition_code=g['league'],
                club=club_label(p['club']), opponent=club_label(g[other]['name_jp']), home=side == 'home',
                gf=gf, ga=ga, result='勝ち' if gf > ga else '負け' if gf < ga else '引き分け',
                status=p['status'], minutes=p.get('minutes'), minutes_approx=bool(p.get('minutes_approx')),
                **{k: p.get(k) for k in ('goals', 'assists', 'yellow_cards', 'red_cards', 'shots', 'on_target', 'saves')}))
    context = copy.deepcopy(context or {})
    availability = copy.deepcopy(availability or {})
    injuries = injury_notes(availability, end)
    for row in injuries.values():
        if not any(p['name'] == row['name'] for p in people.values()):
            people[row.get('name_en') or row['name']] = dict(name=row['name'], name_en=row.get('name_en'),
                                                           club=row['club'], matches=[], availability_only=True)
    for p in people.values():
        if p['matches']:
            p['club'] = p['matches'][-1]['club']
        p['appeared'] = any(m['status'] != 'none' for m in p['matches'])
        p['goals'] = sum(m['goals'] or 0 for m in p['matches'])
        p['assists'] = sum(m['assists'] or 0 for m in p['matches'])
        injury = injuries.get(p['name'])
        if not p['appeared'] and injury and identity(injury['club']) == identity(p['club']):
            p['injury_note'] = injury['note']
        club_id = identity(p['club'])
        rank = context.get('tables', {}).get(club_id)
        if rank and rank.get('competition') in results.LEAGUES:
            p['standing'] = rank
        choices = []
        for nxt in context.get('upcoming', []):
            threshold = max(end, results.utc(context['as_of'])) if context.get('as_of') else end
            if results.utc(nxt['start_utc']) < threshold:
                continue
            if club_id and club_id in (identity(nxt['home']), identity(nxt['away'])):
                choices.append(nxt)
        if choices:
            nxt = min(choices, key=lambda n: results.utc(n['start_utc']))
            opponent = nxt['away'] if identity(nxt['home']) == club_id else nxt['home']
            opponent = label_or(opponent, None)
            if opponent:
                p['next'] = dict(date=results.utc(nxt['start_utc']).astimezone(JST).date().isoformat(),
                                 opponent=opponent, source=nxt['source'])
    def order(p):
        tier = 0 if p['goals'] or p['assists'] else 1 if any(m['status'] == 'starter' for m in p['matches']) else 2 if p['appeared'] else 3
        return tier, -p['goals'], -p['assists'], p['name']
    players = sorted(people.values(), key=order)
    count = sum(p['appeared'] for p in players)
    return dict(schema_version=1, kind='soccer_weekly', key=str(monday),
                start=start.isoformat(), end=end.isoformat(), games=games, context=context, availability=availability,
                players=players, can_make=count >= 3,
                reason='' if count >= 3 else f'出場を確認できた日本人選手が{count}人で、3人未満のため作りません。',
                supplied_nights=sorted(n['date_jst'] for n in nights))


def period(data):
    days = sorted({results.utc(g['finished_utc']).astimezone(JST).date() for g in data['games'] if g['players']})
    if not days:
        return ''
    return f'{days[0].month}/{days[0].day}〜{days[-1].month}/{days[-1].day}'


def scorers(data):
    """その週に1点ずつ決めた日本人選手を、番組で紹介する順に。"""
    names = []
    for game in sections(data)[0][2] if sections(data) else []:
        names += [p['name'] for p in game_players(data, game) if p.get('goals') and p['name'] not in names]
    return names


def headline(data):
    # 1点ずつの週は、1人だけを題にせず得点者を並べる（12/22 後藤の決勝点が題から外れていた）。
    names = scorers(data)
    if len(names) >= 2 and max(p['goals'] for p in data['players']) == 1:
        return '・'.join(names[:3])+(f'など{len(names)}人' if len(names) > 3 else '')+'がゴール'
    for p in data['players']:
        if p['goals'] or p['assists']:
            bits = [f"{p[k]}{unit}" for k, unit in (('goals', '得点'), ('assists', 'アシスト')) if p[k]]
            return p['name']+'が'+'・'.join(bits)
    # 得点・アシストが無い週も、題に名前を置く（11/30 本人「タイトルとかも改善して」）。
    starters = [p['name'] for p in data['players'] if any(m['status'] == 'starter' for m in p['matches'])][:2]
    return '・'.join(starters)+'が先発' if starters else ''


def cover(data):
    """longform_cover.render に渡す中身。見出しは題と同じ言葉。"""
    lead = headline(data)
    names = scorers(data)
    if lead.endswith('がゴール'):
        # 名前を並べると人物に重なる。大きな字は人数、名前は下の行。
        return dict(sport='soccer', tag='欧州サッカー', period=period(data), head=[f'日本人{len(names)}人が', 'ゴール'],
                    sub='・'.join(names[:3]), mood='指さし')
    head = lead.split('が', 1) if 'が' in lead else [lead or '日本人選手']
    if len(head) == 2:
        head = [head[0]+'が', head[1]]
    return dict(sport='soccer', tag='欧州サッカー', period=period(data), head=head,
                sub='日本人選手の1週間', mood='驚き' if 'が先発' not in lead else '指さし')


def title(data):
    lead = headline(data)
    text = '【欧州サッカー】'+(lead+'｜' if lead else '')+f'日本人選手の1週間（{period(data)}）'
    check_public_names(text)
    return text


def appearance(m):
    text = results.STATUS[m['status']]
    if m['status'] == 'substitute' and m.get('minutes') and m['minutes'] <= 5:
        # 時間は90分までの計算。追加時間に決めた選手を「約3分出場」と言うと合わない（12/21 後藤）。
        text = '終盤に'+text
    elif m['status'] != 'none' and m.get('minutes') is not None:
        text += '、'+('約' if m.get('minutes_approx') else '')+str(m['minutes'])+'分出場'
    if m['status'] == 'none':
        return text
    for key, unit in (('goals', '得点'), ('assists', 'アシスト')):
        if m.get(key):
            text += f'、{m[key]}{unit}'
    for key, label in (('yellow_cards', '警告'), ('red_cards', '退場')):
        if m.get(key):
            text += f'、{label}{m[key]}回'
    # 追加の統計は材料の正の値から1つだけ。GKはセーブ、攻撃は枠内を優先。
    for key, label in (('saves', 'セーブ'), ('on_target', '枠内シュート'), ('shots', 'シュート')):
        if m.get(key):
            # 「セーブ4本」とは言わない。GKは「4セーブ」。
            text += f'、{m[key]}セーブ' if key == 'saves' else f'、{label}{m[key]}本'
            break
    return text


def day_label(day):
    d = date.fromisoformat(day)
    return f'{d.month}月{d.day}日'


SPOKEN, FEW = 2, 9      # リーグ別の1枚で声で話す試合の数。全部でこの数までの週は全部話す
LEAGUE_ORDER = ('PL', 'PD', 'BL1', 'SA', 'FL1', 'cups')
LEAGUE_HEAD = dict(results.LEAGUE_NAMES, cups='カップ戦')


def game_players(data, game):
    people = []
    for person in data['players']:
        for match in person['matches']:
            if match['event_id'] == game['id']:
                people.append(dict(name=person['name'], side='home' if match['home'] else 'away', **match,
                                   **{k: person[k] for k in ('standing', 'next') if person.get(k)}))
    return sorted(people, key=lambda p: (0 if p.get('goals') or p.get('assists') else
                  1 if p['status'] == 'starter' else 2 if p['status'] == 'substitute' else 3, p['name']))


def game_line(game):
    ended = results.utc(game['finished_utc']).astimezone(JST).date().isoformat()
    return (f"{day_label(ended)} {game['league_jp']} / {club_label(game['home']['name_jp'])} "
            f"{game['score']['home']}-{game['score']['away']} {club_label(game['away']['name_jp'])}")


def sections(data):
    games = [g for g in data['games'] if any(p['status'] != 'none' for p in g['players'])]
    featured = [g for g in games if any(p.get('goals') or p.get('assists') for p in g['players'])]
    featured.sort(key=lambda g: (-sum(p.get('goals') or 0 for p in g['players']),
                                -sum(p.get('assists') or 0 for p in g['players']), g['finished_utc']))
    shown = {g['id'] for g in featured}
    output = [('results', '今週のゴール・アシスト', featured)] if featured else []
    for league in LEAGUE_ORDER:
        rows = [g for g in games if g['id'] not in shown and
                (g['league'] == league if league != 'cups' else g['league'] not in results.LEAGUES)]
        rows.sort(key=lambda g: (0 if any(p['status'] == 'starter' for p in g['players']) else 1,
                                 g['finished_utc'], str(g['id'])))
        # 得点試合だけのリーグも、所属リーグと先頭への移動を明示する札を置く。
        featured_here = any(g['league'] == league if league != 'cups' else g['league'] not in results.LEAGUES for g in featured)
        if rows or featured_here:
            output.append((league, LEAGUE_HEAD[league], rows))
    return output


def absent_players(data):
    return [p for p in data['players'] if not p['appeared']]


def absent_line(p):
    info = p.get('injury_note') or '出場なし'
    days = '、'.join(dict.fromkeys(day_label(m['date']) for m in p['matches']))
    if p.get('injury_note'):
        detail = info.removeprefix('けがで離脱中').lstrip('、')
        if p.get('availability_only'):
            detail += '（今週の出場記録なし）'
        return p['name']+' / '+p['club']+' / けがで離脱中'+ ('\n'+detail if detail else '')
    if p.get('availability_only'):
        info += '（今週の出場記録なし）'
    return p['name']+' / '+p['club']+' / '+(days+' / ' if days else '')+info


def description(data, youtube_chapters=None):
    lines = [title(data), '対象：日本時間の月曜9時で区切っています。',
             '欧州5大リーグと登録済みの大会の日本人選手が対象です。', '']
    if youtube_chapters:
        lines += youtube_chapters+['']
    for _, heading, games in sections(data):
        if not games:
            continue
        lines.append(heading)
        for game in games:
            lines.append('・'+game_line(game))
            for p in game_players(data, game):
                lines.append('  '+p['name']+'（'+p['club']+'）：'+appearance(p))
    absent = absent_players(data)
    if absent:
        lines += ['', '出場なし・離脱中']+[absent_line(p) for p in absent]
    lines += ['', '出典：ESPN（終了実時刻・出場区分・個人成績）、football-data.org（取得できたスコアの照合・現在のリーグ順位・次戦）。',
              'https://www.espn.com/soccer/ / https://www.football-data.org/',
              '未取得の順位・予定・出場分は表示しません。「約」の付く出場分は交代記録による概算です。',
              'クラブの勝敗と選手本人の成績は区別しています。順位・予定は取得時点の情報です。']
    if any(p.get('injury_note') for p in absent):
        lines += ['離脱情報：プレミアリーグ公式FPL（保存情報の更新日時：'+data['availability']['updated_at']+'）。',
                  'https://fantasy.premierleague.com/api/bootstrap-static/']
    lines += ['音声：VOICEVOX ずんだもん / 四国めたん', '#欧州サッカー #日本人選手']
    return '\n'.join(lines)


def appeared_people(people):
    return [p for p in people if p['status'] != 'none']


def names_line(names):
    return 'と'.join(names) if len(names) < 3 else '、'.join(names)


def people_line(people):
    """「堂安律が先発、小杉啓太は途中から出たわ。」出場分は画面で見せ、声では言わない。"""
    starters = [p['name'] for p in people if p['status'] == 'starter']
    subs = [p['name'] for p in people if p['status'] == 'substitute']
    if starters and subs:
        return f'{names_line(starters)}が先発、{names_line(subs)}は途中から出たわ。'
    return f'{names_line(starters)}が先発したわ。' if starters else f'{names_line(subs)}が途中から出たわ。'


def result_line(game, people):
    """日本人選手のクラブから見た結果と、出場の区分。"""
    sides = {p['side'] for p in people}
    home, away = club_label(game['home']['name_jp']), club_label(game['away']['name_jp'])
    h, a = game['score']['home'], game['score']['away']
    if len(sides) == 2:
        if h == a:
            return f'{home}対{away}は{h}対{a}の引き分け。'+people_line(people)
        return f"{home}対{away}は{h}対{a}で、{home if h > a else away}の勝ち。"+people_line(people)
    own, other, gf, ga = (home, away, h, a) if 'home' in sides else (away, home, a, h)
    cup = '' if game['league'] in results.LEAGUES else game['league_jp']+'で、'
    word = '勝ち' if gf > ga else '負け' if gf < ga else '引き分け'
    if other == UNKNOWN_OPPONENT:
        return f'{cup}{own}は{gf}対{ga}の{word}。'+people_line(people)
    return f"{cup}{own}は{other}{'と' if gf == ga else 'に'}{gf}対{ga}で{word}。"+people_line(people)


def margin(game, person):
    side = person['side']
    return game['score'][side]-game['score']['away' if side == 'home' else 'home']


REACTIONS = dict(
    rout=('が快勝なのだ！', 'が大勝したのだ！'), win=('が勝ったのだ！', 'もうれしい勝ちなのだ！'),
    draw=('が引き分けなのだ。', 'は勝ち切れなかったのだ。'), loss=('は悔しい負けなのだ…', 'は勝てなかったのだ…'),
    heavy=('には苦しい試合だったのだ…', 'は大差で負けたのだ…'))


def reaction(heading, game, people, used):
    """リーグの話の始まり。いちばん動いた試合への、数字の無い感想。同じ感想は続けない。"""
    if len({p['side'] for p in people}) == 2:
        return f'{heading}では、日本人選手のいるクラブ同士が当たったのだ！'
    diff = margin(game, people[0])
    kind = 'rout' if diff >= 3 else 'win' if diff > 0 else 'heavy' if diff <= -3 else 'loss' if diff < 0 else 'draw'
    used.append(kind)
    ending = REACTIONS[kind][(used.count(kind)-1) % len(REACTIONS[kind])]
    return f"{heading}では、{people[0]['name']}のいる{club_label(people[0]['club'])}{ending}"


def notable(game, people):
    """リーグの中で話す順。直接対決、大差、勝ち、の順。"""
    diff = margin(game, people[0])
    return (0 if len({p['side'] for p in people}) == 2 else 1, -abs(diff) if abs(diff) >= 3 else 0, -diff,
            0 if people[0]['status'] == 'starter' else 1, game['finished_utc'], str(game['id']))


def goal_events(game, people):
    """得点の経過と意味（決勝点・同点弾など）。スコアと合わない試合は使わない。"""
    import soccer_goal_story as story
    if not game.get('goals_complete'):
        return []
    names = {p['name'] for p in people}
    return [dict(minute=goal['minute'], side=goal['side'], scorer=goal['scorer'] if goal['japanese_goal'] and goal['scorer'] in names else None,
                 helpers=list(goal.get('japanese_assists') or []), label=story.meaning(game, index, goal['side']),
                 club=club_label(game[goal['side']]['name_jp']))
            for index, goal in enumerate(game['goals'])]


def goal_story(game, people):
    """得点の試合の話。ずんだもんの感想と、めたんの経過（数字は材料どおり）。"""
    from soccer_national import minute_words
    events = [e for e in goal_events(game, people) if e['scorer'] or e['helpers']]
    scored = [p for p in people if p.get('goals')]
    helped = [p for p in people if p.get('assists')]
    labels = {e['label'] for e in events if e['scorer']}
    home, away = club_label(game['home']['name_jp']), club_label(game['away']['name_jp'])
    h, a = game['score']['home'], game['score']['away']
    if len(scored) >= 2:
        cheer = f"{names_line([p['name'] for p in scored])}が、同じ試合で決めたのだ！"
    elif scored:
        name = scored[0]['name']
        cheer = (f'{name}の決勝点、しびれたのだ！' if '決勝点' in labels else
                 f'{name}がチームを救ったのだ！' if '同点弾' in labels and h == a else f'{name}がゴールを決めたのだ！')
    else:
        cheer = f"{names_line([p['name'] for p in helped])}のアシストも光ったのだ！"
    ended = results.utc(game['finished_utc']).astimezone(JST).date().isoformat()
    lines = [f"{day_label(ended)}の{game['league_jp']}、{home}対{away}よ。"]
    parts = [f"{minute_words(e['minute'])}に{e['scorer']}が{e['label']}" if e['scorer']
             else f"{minute_words(e['minute'])}の{e['label']}を{names_line(e['helpers'])}がアシスト" for e in events]
    if not parts:
        # 経過を確かめられない試合は、数だけを言う。
        parts = [p['name']+'が'+'・'.join(f'{p[k]}{unit}' for k, unit in (('goals', '得点'), ('assists', 'アシスト')) if p.get(k))
                 for p in people if p.get('goals') or p.get('assists')]
    lines.append('、'.join(parts)+'。'+(f'{h}対{a}の引き分けだったわ。' if h == a else
                                     f'{home if h > a else away}が{max(h, a)}対{min(h, a)}で勝ったわ。'))
    late = [p['name'] for p in scored if p['status'] == 'substitute' and p.get('minutes') and p['minutes'] <= 15]
    rest = [p for p in appeared_people(people) if not p.get('goals') and not p.get('assists')]
    if late:
        lines.append(f'{names_line(late)}は、終盤に途中から出たばかりだったの。')
    elif rest:
        lines.append(people_line(rest))
    return cheer, lines


def hero_line(p):
    """1試合のシュートと枠内、出場時間。無い数字は書かない。"""
    bits = ['途中出場'] if p.get('status') == 'substitute' else [f"{p['minutes']}分出場"] if p.get('minutes') and not p.get('minutes_approx') else []
    if p.get('shots') and p.get('on_target') is not None:
        bits.append(f"シュート{p['shots']}本（枠内{p['on_target']}本）")
    return '\n'.join(bits)


def standing_line(people):
    """話している試合の日本人選手のクラブの、リーグでの順位。"""
    clubs = {p['club']: p['standing'] for p in people if p.get('standing')}
    return '\n'.join(f"{club}は{results.LEAGUE_NAMES[s['competition']]}{s['rank']}位" for club, s in clubs.items())


def shot_rows(data):
    """1週間のシュート数。出場したのに本数の無い選手が1人でもいれば、比べない。"""
    rows = []
    for p in data['players']:
        played = [m for m in p['matches'] if m['status'] != 'none']
        if any(m.get('shots') is None or m.get('on_target') is None for m in played):
            return []
        rows.append(dict(name=p['name'], club=p['club'], value=sum(m['shots'] for m in played),
                         target=sum(m['on_target'] for m in played), goals=sum(m['goals'] or 0 for m in played), games=len(played)))
    if any(not r['goals'] <= r['target'] <= r['value'] for r in rows):       # 3つの数の大小が合わない記録は使わない
        return []
    rows = sorted((r for r in rows if r['value']), key=lambda r: (-r['value'], -r['target'], r['name']))
    return rows if len(rows) >= 3 and rows[0]['value'] >= 2 else []


# いま終わると入れ替え戦なしで降格する順位（プレミア・ラ・リーガ・セリエAは下位3、独・仏は下位2）。
DOWN = dict(PL=18, PD=18, SA=18, BL1=17, FL1=17)


def club_ranks(data):
    clubs = {}
    for p in data['players']:
        rank = p.get('standing')
        if rank and not p.get('injury_note'):
            row = clubs.setdefault(p['club'], dict(club=p['club'], rank=rank['rank'], code=rank['competition'], players=[]))
            row['players'].append(p['name'])
    return sorted(clubs.values(), key=lambda r: (r['rank'], LEAGUE_ORDER.index(r['code']), r['club']))


def next_games(data):
    """締めから8日以内の次の試合。同じ試合は1つにまとめ、けがで離脱中の選手は数えない。"""
    end = datetime.fromisoformat(data['end']).astimezone(JST).date()
    games = {}
    for p in data['players']:
        n = p.get('next')
        if not n or p.get('injury_note') or not 0 <= (date.fromisoformat(n['date'])-end).days <= 8:
            continue
        row = games.setdefault((n['date'], frozenset((p['club'], n['opponent']))),
                               dict(date=n['date'], clubs=[p['club'], n['opponent']], people=[], sides=set(), hot=False))
        row['people'].append(p['name'])
        row['sides'].add(p['club'])
        row['hot'] |= bool(p['goals'] or p['assists'])
    # 相手のクラブの日本人選手も並べる。この週に試合が無かった選手は一覧に入っていないため。
    listed = {p['name'] for p in data['players']}
    for row in games.values():
        for club in row['clubs']:
            extra = [q['name_jp'] for q in results.ne.jp_players_for_club(club) if q['name_jp'] not in listed]
            row['people'] += extra
            row['sides'] |= {club} if extra else set()
    return sorted(games.values(), key=lambda g: (g['date'], g['clubs'][0]))


def highlight(data):
    """冒頭に置く、今週いちばんの得点。決勝点、引き分けに持ち込んだ同点弾、の順。負けた試合は選ばない。"""
    found = []
    for game in data['games']:
        people = game_players(data, game)
        for event in goal_events(game, people):
            who = next((p for p in people if p['name'] == event['scorer']), None)
            if not who or margin(game, who) < 0:
                continue
            minute = sum(map(int, event['minute'].split('+')))
            level = 0 if event['label'] == '決勝点' else 1 if event['label'] == '同点弾' and margin(game, who) == 0 else 2
            found.append(((level, -minute, who['name']), game, who, event, minute))
    return min(found, key=lambda r: r[0])[1:] if found else None


def opening_facts(data):
    """冒頭の大きな数字と、右に並べる名前。"""
    lead = headline(data)
    scored = sorted((p for p in data['players'] if p['goals']),
                    key=lambda p: lead.index(p['name']) if p['name'] in lead else len(lead))
    played = [p for p in data['players'] if p['appeared']]
    found = {}
    for game in data['games']:
        for event in goal_events(game, game['players']):
            if event['scorer']:
                found.setdefault(event['scorer'], []).append(event)
    if scored:
        def note(p):
            events = found.get(p['name'], [])
            if len(events) != p['goals'] or len(events) > 2:
                return p['club']+f"　{p['goals']}得点"
            return p['club']+'　'+'・'.join(f"{e['minute']}分 {e['label']}" for e in events)
        late = sum(sum(map(int, e['minute'].split('+'))) >= 85 for events in found.values() for e in events)
        return dict(big=len(scored), label='ゴールを決めた日本人選手', rows=[[p['name'], note(p), p['club']] for p in scored[:4]],
                    late=late, goals=sum(p['goals'] for p in scored), played=len(played))
    starters = [p for p in played if any(m['status'] == 'starter' for m in p['matches'])]
    chosen = [p for p in played if p['assists']] or starters or played
    return dict(big=len(played), label='試合に出た日本人選手',
                rows=[[p['name'], p['club']+'　'+(f"{p['assists']}アシスト" if p['assists'] else '先発' if p in starters else '途中出場'), p['club']]
                      for p in chosen[:4]], late=0, goals=0, played=len(played), starters=len(starters))


def ground_clubs(v2):
    """札に出てくるクラブを、主役から順に2つまで。"""
    import longform_v2_week as week
    found = [v2.get('club')]+[(v2.get(side) or {}).get('name') for side in ('home', 'away')]
    for row in v2.get('rows') or []:
        if isinstance(row, dict):
            found += [row.get('club')]+[(row.get(side) or {}).get('name') for side in ('home', 'away')]+list(row.get('clubs') or [])
        else:
            found += [x for x in row if isinstance(x, str)]
    return [n for n in dict.fromkeys(found) if n and week.flag_club(n)][:2]


def set_grounds(panels, segments):
    """章ごとに、試合の地の服の色と場面を決める。クラブの出ない章は前の章のまま。

    クイズの問いも前の章のまま（答えのクラブの色が背景に出るとヒントになる）。"""
    chapters, last = [], []
    for s in segments:
        if s['chapter'] not in chapters:
            chapters.append(s['chapter'])
    for i, name in enumerate(chapters):
        refs = list(dict.fromkeys(s['panel'] for s in segments if s['chapter'] == name))
        clubs = next((c for c in (ground_clubs(panels[r]['v2']) for r in refs) if c), last)
        for r in refs:
            shown = last if panels[r]['v2'].get('layout') == 'week_quiz' else clubs
            if shown:
                panels[r].setdefault('ground', dict(clubs=shown, shot=i))
        last = clubs


def dialogue(data):
    if not data['can_make']:
        return dict(segments=[], panels={}, soccer_weekly_material=data)
    import review_render_v3
    panels, segments = {}, []
    groups = sections(data)
    lead = headline(data)
    chapters = [dict(id='opening', title='今週')]

    def note(kind, text):
        """右上のひと言（補足・ヒント・制作メモ・ひとこと）。数字は材料から作る。"""
        return dict(kind=kind, text=text) if text else None

    def card(key, chapter, heading, rows, atomic=(), /, **v2):
        # rows は同じ中身の文字版。新しい画面を使えない時の札と、台本の照合に使う。
        panels[key] = dict(type='soccer_weekly', heading=heading, rows=rows,
                           atomic=list(dict.fromkeys(a for a in atomic if a)), v2=v2)
        return key, chapter

    def say(who, text, ref, **extra):
        from metan_tone import fix
        if who == 2:
            text = fix(text)
        segments.append(dict(kind='talk', speaker=who, text=text, panel=ref[0], chapter=ref[1],
                             meta=dict(who='ずんだもん' if who == 3 else 'めたん'), **extra))

    def call(kind, panel):
        # generate_dialogue.pyの冒頭/締めと同じ、二人同時の番組名。
        return [dict(kind=kind, text='コレスポ', speaker=who, panel=panel, meta=dict(who=name))
                for who, name in ((3, 'ずんだもん'), (2, 'めたん'))]

    def chapter(ident, name):
        chapters.append(dict(id=ident, title=name))

    # 冒頭：今週いちばんの場面から始める（12/22 本人「見たくなるような、面白いもの」）。
    facts = opening_facts(data)
    best_goal = highlight(data)
    if best_goal:
        from soccer_national import minute_words
        game, hero, event, minute = best_goal
        own, other = (hero['side'], 'away' if hero['side'] == 'home' else 'home')
        names = {s: club_label(game[s]['name_jp']) for s in ('home', 'away')}
        gf, ga = game['score'][own], game['score'][other]
        day = day_label(results.utc(game['finished_utc']).astimezone(JST).date().isoformat())
        score = f"{names['home']} {game['score']['home']}-{game['score']['away']} {names['away']}"
        ref = card('lead', 'opening', f"{hero['name']}の{event['label']}", [f"{event['minute']}分 {hero['name']} {event['label']}", score],
                   [hero['name'], *names.values()], layout='week_lead', meta=f"{day}　{game['league_jp']}", big=event['minute'],
                   unit='分', label=event['label'], name=hero['name'], club=names[own], score=score,
                   aside=note('この試合の'+hero['name'], hero_line(hero)))
        say(3, ('試合終了まぎわに、' if minute >= 88 else '')+f"{hero['name']}が{event['label']}なのだ！", ref)
        say(2, f"{minute_words(event['minute'])}に決めて、{names[own]}が{names[other]}"
            + (f'に{gf}対{ga}で勝ったわ。' if gf > ga else f'と{gf}対{ga}で引き分けたの。'), ref)
    ref = card('opening', 'opening', '欧州サッカー 日本人選手の1週間',
               [f"{facts['label']} {facts['big']}人"]+[f'{n} / {note}' for n, note, _ in facts['rows']],
               [n for n, *_ in facts['rows']], layout='week_hook', rows=facts['rows'],
               tiles=[dict(label='試合に出た選手', value=facts['played'], unit='人'),
                      dict(label='ゴール', value=facts['goals'], unit='点') if facts['goals'] else
                      dict(label='先発した選手', value=facts['starters'], unit='人')],
               aside=note('集計の範囲', f'{period(data)}に終わった試合。カップ戦も含みます。'))
    if lead.endswith('がゴール'):
        say(3, '今週は、'+lead+'を決めたのだ！', ref)
    elif facts['goals']:
        say(3, f"今週は、{facts['rows'][0][0]}がゴールを決めたのだ！", ref)
    else:
        say(3, '欧州の日本人選手の今週を振り返るのだ！', ref)
    if facts['goals']:
        say(2, f"{facts['played']}人が試合に出て、{facts['goals']}ゴール。"
            + (f"そのうち{facts['late']}つは、85分から後に決まったの。" if facts['late'] >= 2 else 'まずはその場面からよ。'), ref)
    else:
        say(2, f"{facts['played']}人が試合に出て、{facts['starters']}人が先発したわ。", ref)

    # このあと分かることを、材料のある物だけ先に見せる。
    shots, ranks, coming = shot_rows(data), club_ranks(data), next_games(data)
    ahead = [row for row, ready in (
        (('いちばんシュートを打った選手', 'シュートがいちばん多かった選手'), shots),
        (('いま終わると降格するクラブ', 'いま終わると降格するクラブ'), len(ranks) >= 5 and any(r['rank'] >= DOWN[r['code']] for r in ranks)),
        (('次に見たい日本人選手の試合', '次に見たい試合'), coming)) if ready]
    if len(ahead) >= 2:
        ref = card('ahead', 'opening', 'このあと分かること', [shown for shown, _ in ahead], [], layout='week_teaser',
                   title='このあと分かること', rows=[shown for shown, _ in ahead],
                   aside=note('ずんだもんのひとこと', '途中で問題もあるのだ。先に予想しておくのだ！' if shots else ''))
        say(2, '、'.join(spoken for _, spoken in ahead)+'も、このあと紹介するわ。', ref)

    def match(game):
        """どの画面でも使う、試合の名前・日付・文字版の行。"""
        people = game_players(data, game)
        home, away = club_label(game['home']['name_jp']), club_label(game['away']['name_jp'])
        day = day_label(results.utc(game['finished_utc']).astimezone(JST).date().isoformat())
        rows = [f"{day} {game['league_jp']} / {game['score']['home']}-{game['score']['away']}（ホーム-アウェー）"]
        rows += [p['name']+' / '+p['club']+' / '+appearance(p) for p in people]
        return people, home+' 対 '+away, day, rows, [home, away]+[v for p in people for v in (p['name'], p['club'])]

    def side_rows(game, on=()):
        return {s: dict(name=club_label(game[s]['name_jp']), score=game['score'][s], on=s in on) for s in ('home', 'away')}

    # ゴール・アシストの試合：経過の中での意味。
    for section, _, games in groups:
        if section != 'results':
            continue
        chapter('results', 'ゴール')
        for game in games:
            people, versus, day, rows, atomic = match(game)
            events = goal_events(game, people)
            if len(events) > 7:
                events = [e for e in events if e['scorer'] or e['helpers']]
            shown = [dict(minute=e['minute'], side=e['side'], on=bool(e['scorer'] or e['helpers']),
                          who=e['scorer'] or (names_line(e['helpers'])+' アシスト' if e['helpers'] else e['club']+'の得点'),
                          label=e['label'] if e['scorer'] or e['helpers'] else '') for e in events]
            winners = {p['side'] for p in people if (p.get('goals') or p.get('assists')) and margin(game, p) >= 0}
            ref = card('game_'+str(game['id']), 'results', versus, rows, atomic, layout='week_goal',
                       title=f"{day}　{game['league_jp']}", events=shown,
                       aside=note('この試合の成績', '\n'.join(p['name']+'　'+hero_line(p).replace('途中出場\n', '') for p in people if (p.get('goals') or p.get('assists')) and hero_line(p))),
                       **side_rows(game, winners))
            cheer, lines = goal_story(game, people)
            say(3, cheer, ref, event_id=game['id'])
            for line in lines:
                say(2, line, ref, event_id=game['id'])

    # 比べ：1週間のシュート数。
    if shots:
        chapter('shots', 'シュート')
        top = [r for r in shots if r['value'] == shots[0]['value']]
        # 答えの前に候補を見せ、ずんだもんが外す。外す相手は、得点したのに1位でない選手から。
        scored = {p['name'] for p in data['players'] if p['goals']}
        rest = [r for r in shots[:5] if r not in top]
        guess = min(rest, key=lambda r: (r['name'] not in scored, r['value'])) if rest and len(top) <= 3 else None
        if guess:
            options = sorted(shots[:5], key=lambda r: r['name'])
            ref = card('quiz', 'shots', 'いちばんシュートを打ったのは誰？', [f"{r['name']} / {r['club']}" for r in options],
                       [v for r in options for v in (r['name'], r['club'])], layout='week_quiz',
                       title='いちばんシュートを打ったのは誰？', rows=[[r['name'], r['club']] for r in options],
                       aside=note('ヒント', '数えるのはシュートの本数。ゴールを決めた選手がいちばん多いとは限りません。'))
            say(2, 'ここで問題よ。今週いちばんシュートを打ったのは、誰だと思う？', ref)
            say(3, ('ゴールを決めた' if guess['name'] in scored else '')+f"{guess['name']}だと思うのだ！", ref)
        ref = card('shots', 'shots', '1週間のシュート数',
                   [f"{r['name']} / {r['club']} / {r['value']}本（枠内{r['target']}本"+(f"、{r['goals']}得点" if r['goals'] else '')+'）' for r in shots[:5]],
                   [v for r in shots[:5] for v in (r['name'], r['club'])], layout='week_bars', title='1週間のシュート数', unit='本',
                   note='カップ戦を含む。対象は今週試合に出た日本人選手。',
                   rows=[dict(name=r['name'], club=r['club'], value=r['value'], target=r['target'], goals=r['goals'],
                              note=f"{r['club']}　{r['games']}試合") for r in shots[:5]],
                   aside=note('補足', '枠内は、ゴールの枠に飛んだシュートの数。キーパーが止めたシュートも入ります。'))
        lead_in = '残念、' if guess else ''
        if not guess:
            say(3, 'ゴール以外の数字も見てみたいのだ。いちばんシュートを打ったのは誰なのだ？', ref)
        if len(top) == 1:
            say(2, f"{lead_in}{top[0]['name']}の{top[0]['value']}本よ。"
                + (f"そのうち枠内は{top[0]['target']}本ね。" if top[0]['target'] else '枠内は無かったわ。'), ref)
        elif len(top) <= 3:
            say(2, f"{lead_in}{'いちばんは' if guess else ''}{names_line([r['name'] for r in top])}"
                + (f"よ。{top[0]['value']}本ずつ打ったわ。" if guess else f"が、{top[0]['value']}本ずつ打ったわ。")+'枠内は'
                + '、'.join(f"{r['name']}が{r['target']}本" for r in top)+'ね。', ref)
        else:
            say(2, f"{top[0]['value']}本で、{len(top)}人が並んでいるわ。", ref)
        if guess and guess['name'] in scored:
            say(2, f"{guess['name']}は{guess['value']}本だったの。", ref)
            say(3, 'それでも決めたのだから、すごいのだ！', ref)

    # リーグ別：1枚の一覧に、いま話している試合だけ明るく。
    leagues = [(s, head, games) for s, head, games in groups if s != 'results' and games]
    if leagues:
        chapter('leagues', 'リーグ別')

    def table_row(game, people, day):
        def one(p):
            text = p['name']+' '+('先発' if p['status'] == 'starter' else '途中出場')
            if p.get('minutes') is not None and not (p['status'] == 'substitute' and p['minutes'] <= 5):
                text += f" {'約' if p.get('minutes_approx') else ''}{p['minutes']}分"
            return text
        return dict(id=str(game['id']), note=day+('' if game['league'] in results.LEAGUES else '　'+game['league_jp']),
                    people='　'.join(one(p) for p in people), **side_rows(game))

    # 1試合だけのリーグは、続けて1枚にまとめる（行の右にリーグ名を出す）。
    pages, singles, used = [], [], []
    for section, heading, games in leagues:
        found = sorted(((game, appeared_people(game_players(data, game))) for game in games), key=lambda r: notable(*r))
        if len(found) == 1 and section != 'cups':
            if not singles:
                pages.append(singles)
            singles.append((heading, 0, *found[0]))
        else:
            pages += [[(heading, start+i, *row) for i, row in enumerate(found[start:start+4])] for start in range(0, len(found), 4)]
    for page in pages:
        mixed = len({head for head, *_ in page}) > 1
        title_text = '・'.join(dict.fromkeys(head for head, *_ in page))
        table = [table_row(game, people, match(game)[2]) for _, _, game, people in page]
        if mixed:
            for row, (heading, *_) in zip(table, page):
                row['note'] += '　'+heading
        # 試合の多い週に声で話すのは1枚につき2試合まで。残りは同じ画面の一覧で読める（全部読み上げると動画の4割になった）。
        for i, (heading, order, game, people) in enumerate(page[:SPOKEN] if sum(map(len, pages)) > FEW else page):
            _, versus, _, rows, atomic = match(game)
            ref = card('game_'+str(game['id']), 'leagues', versus, rows, atomic, layout='week_games', title=title_text,
                       games=table, focus=str(game['id']), before=str(page[i-1][2]['id']) if i else '',
                       aside=note('いまの順位', standing_line(people)))
            if order == 0:
                say(3, reaction(heading, game, people, used), ref, event_id=game['id'])
            say(2, result_line(game, people), ref, event_id=game['id'])

    # 順位：上と下を並べ、いま終わると降格する順位も。
    if len(ranks) >= 5:
        chapter('ranks', '順位')
        size = min(4, len(ranks)//2)
        best = [r for r in ranks if r['rank'] == ranks[0]['rank']][:2]
        down = [r for r in reversed(ranks) if r['rank'] >= DOWN[r['code']]]

        def place(r):
            return f"{results.LEAGUE_NAMES[r['code']]}{r['rank']}位の{r['club']}"

        def cell(r, on):
            return dict(rank=r['rank'], club=r['club'], league=results.LEAGUE_NAMES[r['code']], people='・'.join(r['players']), on=on)
        shown = ranks[:size]+ranks[-size:]
        ref = card('ranks', 'ranks', '日本人選手がいるクラブの順位',
                   [f"{results.LEAGUE_NAMES[r['code']]}{r['rank']}位 / {r['club']} / {'・'.join(r['players'])}" for r in shown],
                   [v for r in shown for v in [r['club'], *r['players']]], layout='week_ranks', title='日本人選手がいるクラブの順位',
                   columns=[['上位', [cell(r, r in best) for r in ranks[:size]]],
                            ['下位', [cell(r, r in down) for r in reversed(ranks[-size:])]]],
                   aside=note('降格する順位', '\n'.join(f"{short} {DOWN[code]}位〜" for code, short in (
                       ('PL', 'プレミア'), ('PD', 'ラ・リーガ'), ('SA', 'セリエA'), ('BL1', 'ブンデス'), ('FL1', 'リーグ・アン')))))
        say(3, 'クラブの順位も気になるのだ。', ref)
        say(2, 'いちばん上は、'+'と'.join(place(r) for r in best)+'よ。', ref)
        if down:
            say(3, f"{down[0]['players'][0]}のいる{down[0]['club']}は、苦しい位置なのだ…", ref)
            say(2, '、'.join(place(r) for r in down[:3])+('は' if len(down) <= 3 else f'など、{len(down)}クラブは')
                + '、いま終わると降格する順位なの。', ref)

    # 次の試合：日本人選手のいるクラブ同士の対戦と、今週得点した選手の試合。
    if coming:
        chapter('next', '次の試合')
        derby = [g for g in coming if len(g['sides']) == 2]
        hot = [g for g in coming if g['hot'] and g not in derby]
        other = [g for g in coming if g not in derby and g not in hot]
        picked = (derby[:1]+hot[:1]+derby[1:]+hot[1:]+other)[:2]
        shown = sorted((derby+hot+other)[:6], key=lambda g: (g['date'], g['clubs'][0]))
        ref = card('next', 'next', '次の試合',
                   [f"{day_label(g['date'])} {g['clubs'][0]} と {g['clubs'][1]} / {'・'.join(g['people'])}" for g in shown],
                   [v for g in shown for v in [*g['clubs'], *g['people']]], layout='week_fixtures', title='次の試合（日本時間）',
                   note='日本人選手のいるクラブを先に書いています。予定は変わることがあります。',
                   rows=[dict(date=f"{date.fromisoformat(g['date']).month}/{date.fromisoformat(g['date']).day}",
                              match=g['clubs'][0]+' と '+g['clubs'][1], clubs=g['clubs'], people='・'.join(g['people']),
                              tag='日本人対決' if g in derby else '今週活躍' if g['hot'] else '', on=g in picked) for g in shown],
                   aside=note('めたんのひとこと', '時差があるから、日付は日本時間で書いているの。夜中の試合も多いわよ。'))
        say(3, '次はどの試合を見ればいいのだ？', ref)
        for g in picked:
            when = day_label(g['date'])
            if g in derby:
                say(2, f"{when}に、{g['clubs'][0]}と{g['clubs'][1]}が当たるわ。{names_line(g['people'])}のクラブ同士なの。", ref)
            elif g['hot']:
                hero = next(p['name'] for p in data['players'] if p['name'] in g['people'] and (p['goals'] or p['assists']))
                say(2, f"今週活躍した{hero}は、{when}に{g['clubs'][1]}と対戦するわ。", ref)
            else:
                say(2, f"{names_line(g['people'][:2])}のいる{g['clubs'][0]}は、{when}に{g['clubs'][1]}と対戦するわ。", ref)

    absent = absent_players(data)
    last = chapters[-1]['id']
    if absent:
        ref = card('absent', last, '出場の無かった選手', [absent_line(p) for p in absent],
                   [p['name'] for p in absent]+[p['club'] for p in absent]+['けがで離脱中', '復帰見込み'],
                   layout='week_people', title='今週出場の無かった選手',
                   rows=[dict(name=p['name'], club=p['club'], on=bool(p.get('injury_note')), note=p.get('injury_note') or '出場なし')
                         for p in absent],
                   aside=note('補足', '復帰の見込みは報道の時点の物で、変わることがあります。' if any('復帰見込み' in (p.get('injury_note') or '') for p in absent) else ''))
        hurt = [p for p in absent if p.get('injury_note')]
        back = [p for p in hurt if '復帰見込み' in p['injury_note']][:2]
        others = [p['name'] for p in hurt if p not in back]
        if hurt:
            say(3, '出ていない選手も心配なのだ…', ref)
        for p in back:
            say(2, f"{p['name']}は、{p['injury_note'].removeprefix('けがで離脱中').lstrip('、')}よ。", ref)
        if others:
            say(2, f'{names_line(others)}は、けがで離脱中ね。', ref)
        if not hurt:
            say(2, '今週出場の無かった選手は、この画面のとおりよ。', ref)

    closing = card('closing', last, '日本人選手の1週間', ['対象 '+period(data), '毎週月曜の夜に公開'], layout='week_hook',
                   tiles=[dict(label='今週試合に出た選手', value=facts['played'], unit='人')]
                   + ([dict(label='今週のゴール', value=facts['goals'], unit='点')] if facts['goals'] else []),
                   rows=[['日本人選手の1週間', '毎週月曜の夜に公開', ''], ['ゴール速報', '日本人選手が決めたらショートで公開', ''],
                         ['試合の見どころ', '毎日のショートで公開', '']],
                   aside=note('制作メモ', '1試合ずつの記録を足して作っています。数が合わない時は、その話を出しません。'))
    say(3, '来週は誰が決めてくれるのか、楽しみなのだ！今週いちばんの場面は、コメントで教えてほしいのだ！', closing)
    say(2, review_render_v3.INSEASON_OUTRO_TEXT, closing)
    set_grounds(panels, segments)
    public = title(data)+' '.join(s['text'] for s in segments)+' '.join(p['heading']+' '+' '.join(p['rows']) for p in panels.values())
    check_public_names(public)
    segments = cast_looks.dress(call('intro', segments[0]['panel'])+segments+call('outro', 'closing'), short=False)
    return dict(kind='soccer_weekly', label=data['key'], top='日本人選手の1週間 '+period(data),
                title=title(data), cover=cover(data), chapters=chapters, panels=panels,
                sanity_materials=[dict(source='soccer_weekly_material', sport='soccer', date_jst=data['key'],
                                       games=data['games'], players=data['players'], source_url=results.SOURCE)],
                segments=segments, soccer_weekly_material=data)


def validate_document(doc):
    """材料から全文と全札を再構成し、書換え・材料外の数字を止める。"""
    material = doc['soccer_weekly_material']
    rebuilt = aggregate([dict(date_jst=material['key'], games=material['games'])], material['key'],
                        material['context'], material.get('availability'))
    for key in ('players', 'games', 'can_make', 'start', 'end'):
        if rebuilt[key] != material[key]:
            raise ValueError('週まとめの材料が不一致: '+key)
    expected = dialogue(material)
    for key in ('title', 'panels', 'segments', 'top', 'chapters', 'label', 'sanity_materials'):
        if doc.get(key) != expected.get(key):
            raise ValueError('週まとめの確定台本と不一致: '+key)


def rendered_chapters(doc, timeline_path=None):
    """完成動画と対応が確かめられる実タイムラインだけを秒に変換する。"""
    if not timeline_path or not Path(timeline_path).is_file():
        return []
    timeline_path = Path(timeline_path)
    video = timeline_path.parent/'collespo_longform.mp4'
    if not video.is_file():
        return []
    from voice_manifest import sha256
    timeline = load(timeline_path)
    if timeline.get('video_sha256') != sha256(video):
        raise ValueError('チャプターの完成動画と時刻記録が一致しません')
    sources = {r['line_id']: r for r in timeline['source_lines']}
    for i, seg in enumerate(doc['segments'], 1):
        if sources.get(i, {}).get('text') != seg['text'] or sources[i].get('speaker') != seg['speaker']:
            raise ValueError('チャプターの音声原稿が一致しません')
    entries = ['0:00 冒頭']
    for chapter in doc['chapters']:
        if chapter['id'] == 'opening':
            continue
        ids = {i for i, seg in enumerate(doc['segments'], 1) if seg.get('chapter') == chapter['id']}
        times = [line['start'] for line in timeline['lines'] if ids.intersection(line['source_line_ids'])]
        if not times:
            continue
        second = int(min(times))
        entries.append(f"{second//60}:{second%60:02d} {chapter['title']}")
    return entries


def metadata(doc, timeline_path=None):
    validate_document(doc)
    data = doc['soccer_weekly_material']
    if not data['can_make']:
        raise ValueError(data['reason'])
    return dict(snippet=dict(title=title(data), description=description(data, rendered_chapters(doc, timeline_path)), categoryId='17',
                             tags=['欧州サッカー', '日本人選手', '週間まとめ'], defaultLanguage='ja', defaultAudioLanguage='ja'))


def validate_upload(args, now=None):
    now = (now or datetime.now(JST)).astimezone(JST)
    if os.environ.get(SWITCH) != 'on':
        raise ValueError('週まとめ長尺の公開変数が無効です')
    doc = load(args.narration)
    validate_document(doc)
    data = load(args.games)
    if data != doc['soccer_weekly_material'] or not data['can_make']:
        raise ValueError('投稿用の材料と台本が一致しません')
    if args.force:
        raise ValueError('週まとめ長尺は週キーでの二重投稿を許可しません')
    if args.video_date != data['key']:
        raise ValueError('投稿日の鍵が材料の週と一致しません')
    closed = week_window(data['key'])[1]
    if now < closed:
        raise ValueError('月曜9時の締め前は投稿しません')
    # GitHub の起動は9:15の予定が14〜23時にずれる（12/14 は22:56に始まり、出来た動画を捨てた）。
    # 水曜9時までは受け付け、20:30を過ぎていたら upload_youtube がその場で公開する。
    if now >= closed+timedelta(days=2):
        raise ValueError('週の締めから2日を過ぎたため投稿しません')
    if args.publish_at != '20:30':
        raise ValueError('公開時刻は20:30の指定に限ります')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--monday')
    ap.add_argument('--results-dir', type=Path, help='保存済みの日次材料だけを使用（検証用）')
    ap.add_argument('--context', type=Path, help='保存済みの順位・予定（検証用）')
    ap.add_argument('--availability', type=Path, default=ROOT/'data/soccer_availability.json')
    ap.add_argument('--out-dir', type=Path, default=ROOT/'build/soccer_weekly')
    args = ap.parse_args()
    monday = args.monday or current_week()
    if args.results_dir:
        nights = [load(p) for p in sorted(args.results_dir.glob('results_*.json'))]
        if not nights:
            raise ValueError('保存済み材料がありません')
    else:
        nights = collect(monday, args.out_dir/'nights')
    availability = load(args.availability) if args.availability.exists() else {}
    data = aggregate(nights, monday, availability=availability)
    context = load(args.context) if args.context else {} if args.results_dir else fetch_context(data['games'])
    data = aggregate(nights, monday, context, availability)
    save(args.out_dir/'material.json', data)
    save(args.out_dir/'dialogue.json', dialogue(data))
    if data['can_make']:
        doc = dialogue(data)
        validate_document(doc)
        save(args.out_dir/'metadata.json', metadata(doc))
    print(data['reason'] or title(data))
    output = os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output, 'a', encoding='utf8') as stream:
            stream.write(f"can_make={'true' if data['can_make'] else 'false'}\nkey={monday}\n")


if __name__ == '__main__':
    main()
