"""掛け合いの二人の顔とポーズを、台詞ごとに話し手・聞き手の両方で決める（長編・動くショート共通）。

12/22 本人「口パクあるのはいいんですが、表情とポーズ差分を全く使えていない」。今までは台詞の語（？・！など）に
当たった時だけ話し手の顔が変わり、聞き手はいつも真顔だった。気持ちと差分の対応は共有の
Tools/shared-portraits/差分の一覧.md、決め方の考えは APSC の rule_expr・expr_hold1214 にならう。
- 顔は台詞の終わりまで保つ。聞き手は穏やかな顔だけ。同じ顔を続けない。
- 見開いた目は1本に2回まで。ジト目（10/8 本人）・苦笑いに見える汗（10/14 本人）・両手を挙げる形（12/11 本人）は使わない。
"""
import re

import video_common as vc

Z, M = 'zundamon', 'metan'
_H, _A, _L = '差分_頭_正面向き_', '差分_右腕_', '差分_左腕_'
_R, _F = '差分_白ロリ服_右腕_', '差分_白ロリ服_左腕_'
# 名前: (眉, 目, 閉じた口, 右腕, 左腕, 重ね)。目が「開」の顔だけ、まばたきする。
LOOKS = {
    'z_gutsu': ('上げ', '開', _H+'口_むふ', '基本', _L+'ぐっ', ()),
    'z_cheer': ('基本', _H+'目_にっこり', '笑', '基本', _L+'ぐっ', (_H+'顔色_ほっぺ赤め',)),
    'z_point': ('上げ', '開', _H+'口_ほあ', _A+'指さし横', '基本', ()),
    'z_open': ('上げ', '開', _H+'口_ほあ', '基本', '基本', ()),
    'z_think': ('上げ', '開', _H+'口_んー', _A+'口元', _L+'あごに指', ()),
    'z_arms': ('困り', '開', _H+'口_むくー', _A+'(非表示)', _L+'腕組み(右腕は非表示に)', ()),
    'z_sure': (_H+'眉_上がり眉', '開', _H+'口_にやり', _A+'ポケット(直立用)', _L+'ポケット', ()),
    'z_worry': ('困り', '開', _H+'口_うへえ', _A+'下', _L+'下', ()),
    'z_shock': ('上げ', '見開', '大', _A+'口元', _L+'口元', ()),
    'z_nod': ('基本', _H+'目_にっこり', _H+'口_ん', '基本', '基本', ()),
    'z_hear': ('上げ', '開', _H+'口_ほう', '基本', _L+'あごに指', ()),
    'z_oh': ('上げ', '見開', _H+'口_お', '基本', _L+'口元', ()),
    'z_down': ('困り', '開', _H+'口_んー', _A+'下', _L+'下', ()),
    'm_point': ('差分_眉_ごきげん', '開', '差分_口_ほほえみ', _R+'指差す', '基本', ()),
    'm_present': ('差分_眉_ごきげん', '開', '差分_口_ほほえみ', _R+'手をかざす', '基本', ()),
    'm_think': ('上げ', '差分_目_見上げ2', '差分_口_ほほえみ', '基本', _F+'口元に指', ()),
    'm_secret': ('差分_眉_ごきげん', '開', '差分_口_にやり', '基本', _F+'ひそひそ', ()),
    'm_hold': ('差分_眉_こまり', '開', '差分_口_△', '基本', _F+'抱える', ()),
    'm_calm': ('差分_眉_ごきげん', '差分_目_目閉じ', '差分_口_ほほえみ', '基本', _F+'抱える', ()),
    'm_grin': ('差分_眉_ごきげん', '開', '差分_口_にやり', _R+'指差す', '基本', ()),
    'm_happy': ('差分_眉_ごきげん', '笑', '差分_口_ほほえみ', _R+'手をかざす', '基本', ()),
    'm_hear': ('差分_眉_ごきげん', '開', '差分_口_ほほえみ', '基本', '基本', ()),
    'm_fun': ('差分_眉_ごきげん', '差分_目_目閉じ', '差分_口_ほほえみ', '基本', '基本', ()),
    'm_tilt': ('上げ', '開', '差分_口_ゆ', '基本', _F+'口元に指', ()),
    'm_care': ('差分_眉_こまり', '開', '差分_口_△', '基本', '基本', ()),
    # ショートで、ずんだもんに隠れる側の手を出さない形（顔は m_present・m_grin・m_happy と同じ）
    'm_fold': ('差分_眉_ごきげん', '開', '差分_口_ほほえみ', '基本', _F+'抱える', ()),
    'm_smirk': ('差分_眉_ごきげん', '開', '差分_口_にやり', '基本', '基本', ()),
    'm_glad': ('差分_眉_ごきげん', '笑', '差分_口_ほほえみ', '基本', '基本', ()),
}
BLINKS = {name for name, spec in LOOKS.items() if spec[1] == '開'}
for _name, (_brow, _eye, _closed, _right, _left, _over) in LOOKS.items():
    for _level, _mouth in enumerate((_closed, '開', '大')):
        vc.FACES[f'v4_{_name}:mouth{_level}'] = (_brow, _eye, _mouth, _right, _left, _over)
        if _name in BLINKS:
            vc.FACES[f'v4_{_name}:mouth{_level}:blink'] = (_brow, '閉', _mouth, _right, _left, _over)


# 台詞の中身 → 気持ち。上から順に、最初に当たった物。
SAD = re.compile('けが|離脱|降格|苦しい|心配|敗れ|負け|届かな|出場の無|下位|しかない')
WOW = re.compile('1位|倍|いちばん上|記録|初めて|決勝点|逆転|試合終了まぎわ|ハットトリック')
SPEAK = {
    Z: dict(call=('z_cheer',), ask=('z_think', 'z_arms', 'z_hear'), sad=('z_worry', 'z_down'), wow=('z_shock', 'z_gutsu', 'z_cheer'),
            guess=('z_sure', 'z_point'), joy=('z_gutsu', 'z_cheer', 'z_point'), plain=('z_point', 'z_sure', 'z_gutsu')),
    M: dict(call=('m_happy',), ask=('m_think', 'm_secret'), sad=('m_hold', 'm_care'), wow=('m_point', 'm_calm', 'm_grin'),
            wrong=('m_grin', 'm_secret'), secret=('m_secret', 'm_think'), next=('m_present', 'm_point'), joy=('m_happy', 'm_present'),
            plain=('m_point', 'm_present', 'm_calm', 'm_secret')),
}
HEAR = {
    Z: dict(sad=('z_down', 'z_worry'), wow=('z_oh', 'z_hear', 'z_nod'), ask=('z_think', 'z_hear'), wrong=('z_down',),
            plain=('z_nod', 'z_hear')),
    M: dict(sad=('m_care', 'm_hold'), ask=('m_hear', 'm_tilt'), guess=('m_tilt', 'm_secret'), wow=('m_fun', 'm_hear'),
            joy=('m_fun', 'm_hear'), plain=('m_hear', 'm_fun')),
}
WIDE = {'z_shock', 'z_oh'}                 # 見開いた目。1本に2回まで
# けが・負けの台詞の次の1行では出さない顔（APSC の mood_flow1217。「けがで離脱中」の直後に満面の笑みが出ていた）
BRIGHT = {'z_cheer', 'z_nod', 'z_sure', 'm_happy', 'm_fun', 'm_grin', 'm_glad', 'm_smirk'}


def losing(text):
    """「1勝4敗」のように負けの方が多い成績。笑顔で読まない。"""
    m = re.search(r'(\d+)勝(?:\d+分け?)?(\d+)敗', text)
    return bool(m) and int(m.group(2)) > int(m.group(1))


def feeling(speaker, text):
    if text == 'コレスポ':
        return 'call'
    if speaker == M and text.startswith('残念'):
        return 'wrong'
    if speaker == M and '紹介する' in text:
        return 'next'
    if SAD.search(text) or losing(text):
        return 'sad'
    if speaker == Z and 'だと思うのだ' in text:
        return 'guess'
    if '問題よ' in text or text.rstrip().endswith(('？', '?')):
        return 'ask'
    if WOW.search(text):
        return 'wow'
    if speaker == M and text.startswith(('それがね', 'じつは', '実は')):
        return 'secret'
    if speaker == M and re.search('対戦する|当たるわ|教えてね|コメント', text):
        return 'next'
    return 'joy' if '！' in text else 'plain'


def plan(rows):
    """[(話し手, 台詞)] → [{zundamon: 顔, metan: 顔}]。乱数は使わず、同じ台本なら同じ顔になる。"""
    out, last, turn, wide, before = [], {Z: '', M: ''}, {}, 0, ''

    def pick(table, who, mood):
        nonlocal wide
        names = table[who].get(mood) or table[who]['plain']
        if before == 'sad':
            names = tuple(n for n in names if n not in BRIGHT) or names
        start = turn.get((who, names), 0)
        for k in range(len(names)):
            name = names[(start+k) % len(names)]
            if name != last[who] and not (name in WIDE and wide >= 2):
                break
        else:                              # 候補が1つで、直前と同じ：そのまま保つ
            name = names[start % len(names)] if names[start % len(names)] not in WIDE else {Z: 'z_hear', M: 'm_hear'}[who]
        turn[who, names] = names.index(name)+1 if name in names else start
        wide += name in WIDE
        last[who] = name
        return name

    for speaker, text in rows:
        mood = feeling(speaker, str(text or '').strip())
        other = M if speaker == Z else Z
        out.append({speaker: pick(SPEAK, speaker, mood), other: pick(HEAR, other, mood) if mood != 'call' else pick(SPEAK, other, mood)})
        before = mood
    return out


OUTRO = {Z: 'z_nod', M: 'm_present'}         # 締め（登録のお願い）。何の回の後でも浮かない穏やかな顔


# 横に伸ばした手が、ショートの出典の字に14pxかかる。12/23 の順位争いはこの1つで投稿前検査に止まった。
# 12/30 本人「めたんにちょっと被るくらい寄せて」：寄せるとめたんの右手の先だけがずんだもんの肩からのぞくので、顔を変えずに手を替える。
SHORT = {'z_point': 'z_open', 'm_point': 'm_hear', 'm_present': 'm_fold', 'm_grin': 'm_smirk', 'm_happy': 'm_glad'}


def dress(segments, short=True):
    """台本の全台詞に、二人の顔を meta.looks で付ける。ショートでは出典の字にかかるポーズを同じ顔の別の形へ替える。"""
    segments = list(segments)
    names = {2: M, 3: Z, '2': M, '3': Z, M: M, Z: Z}
    for seg, looks in zip(segments, plan([(names.get(s.get('speaker', 2), M), s.get('text')) for s in segments])):
        seg.setdefault('meta', {})['looks'] = {who: SHORT.get(name, name) if short else name for who, name in looks.items()}
    return segments
