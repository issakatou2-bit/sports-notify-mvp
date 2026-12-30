"""上田が決めた試合をリールの得失点から見る。"""
from datetime import date

MIN_GAMES = 6


def record(games):
    wins = sum(g['scored'] > g['against'] for g in games)
    draws = sum(g['scored'] == g['against'] for g in games)
    return f'{wins}勝{draws}分{len(games)-wins-draws}敗'


def total(games):
    return sum(g['scored'] for g in games)


def score(g):
    return f"{g['scored']}-{g['against']}"


def facts(m):
    games = m['matches']
    players = [p for p in m['comparison']['players'] if p['games'] >= MIN_GAMES]

    def rank(key):
        return 1 + sum(p[key]*m['games'] > m[key]*p['games'] for p in players)

    starts = [g for g in m['champions'] if g['start']]
    return dict(scored=[g for g in games if g['goals']], recent=games[-4:],
                played=[g for g in games if g['played']], absent=[g for g in games if not g['played']],
                inside=sum(p['inside'] for p in m['points']), among=len(players),
                shots=rank('shots'), on=rank('on_target'), starts=starts,
                goals=sum(p['goal'] for g in starts for p in g['shots']))


def validate_material(m):
    """共通の検査に加え、この回の前提を試合、全員の表、CLの各シュートと照合。"""
    def need(ok, what):
        if not ok:
            raise ValueError('上田の材料と不一致: '+what)

    f = facts(m)
    table = m['comparison']
    need(table['day'] == m['day'] == '2026-12-14' and table['games'] == m['season_games'] == 126, '集計期間')
    need((m['name'], m['club'], m['league']) == ('上田綺世', 'リール', 'リーグ・アン'), '対象')
    own = [p for p in table['players'] if p.get('name') == 'Ayase Ueda']
    need(len(own) == 1 and all(own[0][k] == m[k] for k in ('games', 'shots', 'goals', 'on_target')), '本人の集計')
    for key in ('shots', 'goals'):
        need(sum(p[key] for p in table['players']) == m['league_totals'][key], key)
    need((m['games'], m['shots'], m['goals'], f['inside'], f['among'], f['on'], f['shots']) ==
         (8, 22, 4, 19, 333, 5, 9), '出場・本数・順位')
    for g in m['matches']:
        points = [p for p in m['points'] if p['day'] == g['day']]
        need(all(p['rival'] == g['rival'] and (not p['goal'] or p['inside']) for p in points)
             and sum(p['inside'] for p in points) == g['inside'], g['day'])
    need([(g['rival'], score(g), g['goals']) for g in f['scored']] ==
         [('トゥールーズ', '1-0', 1), ('ニース', '1-2', 1), ('ルマン', '1-2', 1), ('オセール', '1-1', 1)], '得点した試合')
    recent = f['recent']
    need(recent[0]['day'] == '2026-11-22' and total(recent) == sum(g['goals'] for g in recent) == 2
         and [g['rival'] for g in recent] == ['リヨン', 'ルマン', 'オセール', 'ロリアン'], '直近')
    need(len(set(g['rival'] for g in m['matches'])) == len(m['matches']) and
         any(g['rival'] == 'トロワ' and g['start'] and g['played'] and not g['goals']
             and score(g) == '2-0' for g in m['matches']), '対戦相手とトロワ戦')
    need(m['on_target']*2 == m['shots'], '枠内の割合')
    for group, expected in [('played', (8, '3勝1分4敗', 7)), ('absent', (6, '3勝3分0敗', 9))]:
        games = f[group]
        need((len(games), record(games), total(games)) == expected, group)
    need((len(m['champions']), len(f['starts']), f['goals']) == (6, 4, 3), 'CL')
    for g in m['champions']:
        for stat, count in [('totalGoals', sum(p['goal'] for p in g['shots'])), ('totalShots', len(g['shots']))]:
            need(g['stats'].get(stat, 0) == count, 'CL '+stat)
    need([g['score'] for g in f['starts'][-2:]] == [[['Lille', '2'], ['Bayern Munich', '1']],
         [['VfB Stuttgart', '0'], ['Lille', '1']]] and
         all(g['stats']['totalGoals'] == 1 for g in f['starts'][-2:]), 'CLの勝利')
    nxt = m['next']
    need((nxt['day'], nxt['time'], nxt['home'], nxt['rival']) ==
         ('2027-01-04', '01:15', True, 'ストラスブール'), '次の試合')


def title(m):
    games = facts(m)['scored']
    return f"上田綺世が決めてもリールが勝てないのはなぜか 得点した{len(games)}試合で{record(games)}"


def cover(m):
    return dict(sport='soccer', tag=m['league'], period='', head=['決めても', 'なぜ勝てない？'],
                sub='上田綺世　得点した試合は'+record(facts(m)['scored']), mood='指さし',
                photo='シュート', kits=[[200, 30, 45], [238, 238, 238]])      # リールの赤


def description_lines(m):
    return ('上田が決めた日のリールの得点と失点を、試合ごとに追います。',
            [f"{m['day']}までの{m['league']}全{m['season_games']}試合を集計。順位は{MIN_GAMES}試合以上出場した選手の出場試合あたり。PKを含みます。",
             'チャンピオンズリーグはリーグ戦と分けて集計しています。'])


def dialogue(m, kit):
    f = facts(m)
    z, t = kit.z, kit.t
    club, name = m['club'], m['name']
    scored, recent = f['scored'], f['recent']
    a, b, c, d = scored
    kit.chapters[0]['title'] = 'なぜ勝てない？'
    part = 'opening'

    def board(key, heading, tiles, rows):
        return kit.card(key, part, heading, [x+'　'+y for x, y in rows], [name], layout='week_hook',
                        tiles=[dict(label=x, value=y, unit=u) for x, y, u in tiles],
                        rows=[[x, y, club] for x, y in rows], club=club)

    def results(key, heading, games, summary=''):
        rows = []
        for g in games:
            day = date.fromisoformat(g['day'])
            rows.append(dict(date=f'{day.month}/{day.day}', rival=g['rival'], score=score(g),
                             goals=g['goals'], played=g['played']))
        return kit.card(key, part, heading, [g['rival']+' '+score(g) for g in games], [name],
                        layout='week_matches', title=heading, rows=rows, name='上田', club=club, summary=summary)

    wins = sum(g['scored'] > g['against'] for g in scored)
    r = board('opening', '上田綺世が決めても、なぜ勝てない？',
              [('上田が得点', len(scored), '試合'), ('リールの勝利', wins, '勝')],
              [(name, 'リールのリーグ戦'), (record(scored), '上田が得点した日の成績'), ('なぜ勝てない？', 'ゴールを決めた日のスコアを見る')])
    z('上田綺世のゴール、うれしいのだ！　これでリールも勝てたはずなのだ。', r)
    t(f"ところが、今季のリーグ・アンで上田が決めた{len(scored)}試合、リールは{record(scored)}よ。", r)
    z('えっ、ゴールを見て大喜びしてたのだ。試合が終わると、負けた日のほうが多いのだ？', r)
    t('そうなの。上田が決めても、どうしてリールはなかなか勝てないのかしら。', r)
    z('ぼく、上田が何点取ったかばかり気にしてたのだ。相手は何点取ってたのだ？', r)

    part = kit.chapter('scores', '得点は上田だけ')
    r = results('scored', '上田が決めた日のスコア', scored,
                f"{len(scored)}試合とも、リールは上田の{a['goals']}点だけ")
    t(f"まず{a['rival']}戦。リールから見て{score(a)}。上田のゴールがそのまま決勝点よ。", r)
    z('そうそう、ぼくが思い浮かべてたのは、こういう勝ち方なのだ。', r)
    t(f"でも、{b['rival']}戦と{c['rival']}戦は、どちらも{score(b)}で負け。{d['rival']}戦は{score(d)}の引き分けね。", r)
    z('あれ？　相手の点は違うのに、リールのほうはずっと同じなのだ。', r)
    t(f"そう。{len(scored)}試合ともリールの得点は上田の{a['goals']}点だけ。勝てたのは相手を無得点に抑えた日だけよ。", r)
    z('相手も決めたら、こっちも追加点が要るのだ。', r)
    t(f"惜しいのは{d['rival']}戦ね。あと{d['against']+1-d['scored']}点あれば、引き分けが勝ちに変わるところだったわ。", r)

    r = results('recent', f"{kit.day(recent[0]['day'])}からのリーグ戦", recent,
                f"リールの{total(recent)}得点は、すべて上田")
    t(f"ここからは上田が決めたかどうかに関係なく、{kit.day(recent[0]['day'])}からの{len(recent)}試合を続けて見ましょう。", r)
    z('ルマンとオセールの前後も見るのだ。こっちでは誰が決めたのだ？', r)
    t(f"{recent[0]['rival']}戦は{score(recent[0])}。{recent[-1]['rival']}戦は{score(recent[-1])}。どちらもリールは無得点だったの。", r)
    z('上田が決めなかった日は、リールのゴールもなかったのだ。', r)
    t(f"この{len(recent)}試合でリールは合わせて{total(recent)}得点。その{total(recent)}点とも上田よ。", r)

    part = kit.chapter('shots', 'どこから打った？')
    heading = f"{name}のシュート{m['shots']}本"
    r = kit.card('map', part, heading, [f"エリア内{f['inside']}本"], [name], layout='week_shotmap',
                 title=heading, points=m['points'], club=club, reveal=True)
    z('それだけ上田が頼りなら、遠くからでも無理して打ってるのだ？', r)
    t(f"上田はリーグ戦で{m['games']}試合に出て、シュート{m['shots']}本で{m['goals']}得点。打った場所を見てみましょう。", r)
    t('右が相手のゴールよ。丸がシュートで、色がついているのが入ったシュートね。', r)
    z('ゴールの前にぎゅっと集まってるのだ。外から打った丸のほうが探しやすいくらいなのだ。', r)
    t(f"{m['shots']}本のうち{f['inside']}本がペナルティエリアの中。外からは{m['shots']-f['inside']}本ね。得点は{m['goals']}点とも、エリアの中からよ。", r)
    z('近くから打ってるのは分かったのだ。枠にもちゃんと飛んでいるのだ？', r)

    group = f"{MIN_GAMES}試合以上出場の{f['among']}人"
    r = board('ranks', '出場した試合あたりの順位',
              [('枠内シュート', f['on'], '位'), ('シュート', f['shots'], '位')],
              [('リーグ・アン', group), ('出場試合あたり', '途中出場も含む'), (f"枠内 {m['on_target']}本", f"上田のシュート{m['shots']}本のうち")])
    t(f"枠に飛んだのは{m['on_target']}本。シュートのちょうど半分よ。これを出場した試合数で割って、リーグで比べたの。", r)
    z('途中から出た日も、先発の日と同じように数えるのだ？', r)
    t(f"ええ。{MIN_GAMES}試合以上に出た{f['among']}人の中で、上田の試合あたりのシュートは{f['shots']}位。枠内に限ると{f['on']}位よ。", r)
    z('枠に飛んだシュートで比べると、もっと上に来るのだ！　上田が打てずに困ってる感じはしないのだ。', r)

    t(f"そうね。たとえば{d['rival']}戦だけで上田は{d['shots']}本打っているわ。そのうち{d['inside']}本がエリアの中から。それでもリールは引き分けだったの。", r)

    part = kit.chapter('team', '出場でどう違う？')
    yes, no = f['played'], f['absent']
    r = board('team', '上田の出場とリールの成績',
              [('出場時のリール', total(yes), '点'), ('不出場時のリール', total(no), '点')],
              [(record(yes), f'上田が出た{len(yes)}試合'), (record(no), f'出ていない{len(no)}試合'), ('リールのリーグ戦', '対戦相手も試合数も違う')])
    t(f"では、リールのリーグ戦を上田の出場で分けるわね。出た{len(yes)}試合は{record(yes)}で、チームは{total(yes)}得点。", r)
    t(f"出ていない{len(no)}試合は{record(no)}で、{total(no)}得点よ。", r)
    z('えっ、出てない日は負けてないのだ。じゃあ、上田がいないほうが強いのだ？', r)
    t('それは言えないわ。対戦相手も試合数も違うもの。', r)
    r = results('all_games', '同じ相手と比べたわけではない', m['matches'])
    z('あっ、同じ相手に、上田ありとなしで戦ったわけじゃないのだ。', r)
    t('そう。たとえばニースを相手に、上田が出た日と出なかった日を比べられるわけじゃないの。', r)
    other = next(g for g in yes if g['rival'] == 'トロワ')
    t(f"それに、上田が先発した{other['rival']}戦は{score(other)}。上田が無得点でも、リールは勝っているの。", r)
    z('上田がいても、ほかの選手が決めて勝った日はあるのだ。上田のゴールに重なってほしかったのだ。', r)

    part = kit.chapter('europe', '欧州では勝てた？')
    munich, stuttgart = f['starts'][-2:]

    def result(g):
        return '-'.join(value for team, value in sorted(g['score'], key=lambda x: x[0] != 'Lille'))

    r = board('europe', 'チャンピオンズリーグの上田',
              [('上田の先発', len(f['starts']), '試合'), ('上田の得点', f['goals'], '点')],
              [('チャンピオンズリーグ', 'リーグ・アンとは別集計'), ('バイエルン戦', 'リール '+result(munich)), ('シュツットガルト戦', 'リール '+result(stuttgart))])
    t(f"その組み合わせ、チャンピオンズリーグにはあるのよ。こちらはリーグ戦とは別で、上田は先発{len(f['starts'])}試合で{f['goals']}得点。", r)
    z('上田も決めて、ほかの選手も決めて、リールが勝ったのだ？', r)
    t(f"バイエルン戦よ。上田が{int(munich['stats']['totalGoals'])}点を取って、リールは{result(munich)}で勝ったの。", r)
    z('ニースやルマンのときと、リールと相手の点がちょうど反対なのだ！', r)
    t(f"シュツットガルト戦は上田のゴールで{result(stuttgart)}。こちらはトゥールーズ戦と同じ勝ち方ね。", r)

    part = kit.chapter('next', '次は誰が決める？')
    nxt = m['next']
    day = kit.day(nxt['day'])
    when = day+' '+nxt['time']
    r = board('next', 'リールの次のリーグ戦',
              [('直近のリール', total(recent), '点'), ('うち上田以外', total(recent)-sum(g['goals'] for g in recent), '点')],
              [(when, '日本時間'), (nxt['rival']+'戦', 'リールのホーム'), ('直近のリーグ戦', f"{kit.day(recent[0]['day'])}からの{len(recent)}試合")])
    z('ぼく、次は上田のゴールを見たあとも、リールの得点欄を追いかけるのだ。', r)
    t(f"リーグ戦で上田が決めた{len(scored)}試合は、どれもリールはその{a['goals']}点止まり。失点すると勝ち越せなかったのよ。", r)
    t(f"次は日本時間の{day}{kit.clock(nxt['time'])}、ホームで{nxt['rival']}戦よ。", r)
    z('上田のシュートがはね返ったとき、誰が詰めてるかも見たいのだ。', r)
    question = '上田以外に、誰が決める？'
    r = kit.card('closing', part, 'コメントで教えてほしい', [question], [name], layout='week_ask',
                 title='コメントで教えてほしい', question=question, sub=f"{when}（日本時間）　リール 対 {nxt['rival']}")
    z('上田のほかに誰が決めると思うか、コメントで教えてほしいのだ！', r)
    kit.outro(r)
    return '上田綺世とリール'
