"""日本人選手の決定率を、リーグ全員のシュートと比べて見せる分析の掛け合い（12/22 本人「よりデータやアナリスト的な長編やショートも」）。

1本で1つの問いに答える。数字は ESPN の試合ごとの記録を全試合ぶん足した物だけで、
選手のシュート数が位置つきの記録の本数と合わない時は作らない。
"""
import cast_looks
import short_common
import soccer_national_topics as shared

PROGRAM = 'soccer_shots_story'
TOPIC = 'shots-story'
OUTRO_CTA = '日本人選手の数字を登録で受け取る'
LEAST = 20          # この本数以上打った選手の中で比べる
SOURCE = 'ESPN'


def percent(goals, shots):
    return round(100*goals/shots, 1)


def label(club):
    """クラブの短い日本語名（旗を引く名前）。"""
    import club_display_names
    row = club_display_names.lookup(club)
    return row['short'] if row else club


def material(league, players, shots, name, club, day, japanese):
    """リーグ全員の合計と、主役のシュート1本ずつ。japanese は画面に出す選手の {英語名: 日本語名}。"""
    rows = [dict(name=p['name'], club=label(p['club']), shots=int(p['shots']), on_target=int(p['on_target']), goals=int(p['goals'])) for p in players]
    if any(not p['goals'] <= p['on_target'] <= p['shots'] for p in rows):
        raise shared.Unavailable('得点・枠内・シュートの本数の大小が合いません')
    mine = next(p for p in rows if japanese.get(p['name']) == name)
    if mine['shots'] != len(shots) or mine['goals'] != sum(s['goal'] for s in shots):
        raise shared.Unavailable('選手の合計とシュート1本ずつの記録が合いません')
    import soccer_shots_motion
    if any(s['inside'] != (s['x'] >= soccer_shots_motion.BOX and 21.1 <= s['y'] <= 78.9) for s in shots):
        raise shared.Unavailable('エリアの中か外かの記録と、図の位置が合いません')
    many = sorted((p for p in rows if p['shots'] >= LEAST), key=lambda p: -p['goals']/p['shots'])
    rate = mine['goals']/mine['shots']
    scorer = max(rows, key=lambda p: (p['goals'], -p['shots']))
    top = [dict(name=japanese.get(p['name']), club=p['club'], rate=percent(p['goals'], p['shots'])) for p in many[:3]]
    if not all(p['name'] for p in top) or not japanese.get(scorer['name']):
        raise shared.Unavailable('比べる選手の日本語名が未確認です')
    total = percent(sum(p['goals'] for p in rows), sum(p['shots'] for p in rows))
    return dict(league=league, club=club, name=name, day=day, source=SOURCE, least=LEAST, among=len(many),
                rank=1+sum(p['goals']/p['shots'] > rate for p in many), shots=mine['shots'], on_target=mine['on_target'], goals=mine['goals'],
                rate=percent(mine['goals'], mine['shots']), average=total, times=round(percent(mine['goals'], mine['shots'])/total, 1),
                shots_rank=1+sum(p['shots'] > mine['shots'] for p in rows), top=top,
                scorer=dict(name=japanese[scorer['name']], club=scorer['club'], shots=scorer['shots'], on_target=scorer['on_target'], goals=scorer['goals']),
                points=shots, inside=sum(s['inside'] for s in shots), inside_goals=sum(s['inside'] and s['goal'] for s in shots))


def panel(question, answer, kind, m, **scene):
    return question, answer, kind, [], dict(scene=dict(kind=kind, teams=dict(home=m['club'], away=''), hero='home', **scene))


def build(m):
    if m['rank'] != 1 or m['inside_goals'] != m['goals'] or 2*m['shots'] >= m['scorer']['shots']:
        raise shared.Unavailable('この台本は、決定率1位・得点は全部エリアの中・本数が得点1位の半分未満の時だけです')
    who = m['name']
    s = m['scorer']
    small = s['name'].split('・')[-1]
    panels = [
        panel(f'{who}、打てば入るのだ！',
              f"今季のリーグ戦で{m['shots']}本打って{m['goals']}得点。決定率{m['rate']}%は、{m['least']}本以上打った{m['among']}人の中で1位よ。",
              'rate', m, name=who, rate=m['rate'], shots=m['shots'], goals=m['goals'], top=m['top'], least=m['least'], among=m['among']),
        panel('それは、どれくらいすごいのだ？',
              f"リーグ全体の平均は{m['average']}%。{who}は、およそ{m['times']}倍ね。",
              'average', m, name=who, rate=m['rate'], average=m['average'], times=m['times']),
        panel('どこから打っているのだ？',
              f"{m['shots']}本中{m['inside']}本が、ペナルティエリアの中。得点は{m['goals']}本とも、エリアの中からよ。",
              'pitch', m, points=m['points'], shots=m['shots'], goals=m['goals'], inside=m['inside']),
        panel('たくさん打っているからなのだ？',
              f"それがね、本数はリーグで{m['shots_rank']}番目なの。得点1位の{small}は{s['shots']}本で{s['goals']}得点。{who}は、その半分以下の本数よ。",
              'dots', m, rows=[dict(name=small, **{k: s[k] for k in ('club', 'shots', 'on_target', 'goals')}),
                               dict(name=who, **{k: m[k] for k in ('club', 'shots', 'on_target', 'goals')})],
              shots_rank=m['shots_rank'])]
    ends = panel('もっと打ったら、もっと入るのだ？',
                 f"{m['shots']}本はまだ少ないから、率は変わりやすいの。今季は何点取るか、コメントで教えてね。",
                 'more', m, name=who, goals=m['goals'])
    return f"{who}の決定率は{m['league']}1位 シュート{m['shots']}本で{m['goals']}得点", panels, ends


def narration(m, topic=TOPIC, data=None):
    """topic と data は、分析の回（analysis-<名前>）として投稿する時に渡す。"""
    title, panels, ends = build(m)
    names = {m['club']: dict(team_en=m['club'], name_jp=m['club'], abbr='', primary=None, secondary=None, league=m['league'])}
    segments = cast_looks.dress(shared.dialogue_segments(topic, [*panels, ends], None, reactions=()))
    doc = short_common.prepare(dict(
        program=PROGRAM, date_jst=m['day'], topic=topic, topic_key=topic, **(dict(analysis_material=data) if data else {}), event_id=f"shots-{m['name']}-{m['day']}", title=f'{title} #Shorts',
        segments=segments, topic_summary=m, clubs=names, screen_title=m['league'], outro_cta=OUTRO_CTA,
        credit=f"音声: VOICEVOX:ずんだもん・四国めたん　出典: {m['source']}",
        duration_budget=dict(limit=shared.LIMIT, grace=0),
        sanity_materials=[dict(source=m['source'], sport='soccer', facts=m,
                               note='リーグ戦の全試合の記録を選手ごとに足した値。決定率は得点÷シュート。順位は同じ条件の選手だけで数えた。')]))
    if shared.estimate(doc) > shared.LIMIT:
        raise shared.Unavailable(f'原稿が制限時間を超えます: {shared.estimate(doc):.1f}秒')
    return shared.tone_gate(doc)


def check(doc):
    try:
        if shared.doc_as_json(narration(doc['topic_summary'], doc['topic'], doc.get('analysis_material'))) == shared.doc_as_json(doc):
            return []
    except (ValueError, KeyError, TypeError, StopIteration):
        pass
    return ['分析の原稿と材料が不一致です']


def information(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    return [dict(subject=s['meta']['head'], fact='シュートの集計', value=s['meta']['scene'], source=doc['topic_summary']['source'], segments=[i])
            for i, s in enumerate(doc['segments']) if s['speaker'] == shared.METAN and s['kind'] != 'outro']


def metadata(doc):
    if check(doc):
        raise ValueError('原稿と材料が不一致です')
    m = doc['topic_summary']
    said = '\n'.join(s['text'] for s in doc['segments'] if s['speaker'] == shared.METAN and s['kind'] != 'outro')
    year, month, date = map(int, m['day'].split('-'))
    note = f"{m['league']}の{year}年{month}月{date}日までの全試合の記録を集計。決定率は、得点をシュート数で割った割合です。順位は{m['least']}本以上打った{m['among']}人の中で比べました。"
    body = '\n\n'.join([said, note, f"出典: {m['source']}", '音声: VOICEVOX:ずんだもん・四国めたん',
                        ' '.join('#'+tag for tag in (m['name'], m['league'], 'サッカー', 'Shorts'))])
    return dict(snippet=dict(title=doc['title'], description=body, tags=[m['name'], m['club'], m['league'], '決定率', '欧州サッカー', 'サッカー', 'コレスポ', 'Shorts'],
                             categoryId='17', defaultLanguage='ja', defaultAudioLanguage='ja'))
