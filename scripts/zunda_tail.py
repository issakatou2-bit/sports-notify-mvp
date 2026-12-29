"""ずんだもんの文が「のだ」で終わっているかを1文ごとに見る（2026-12-28 の指摘）。"""
import re

TAIL = re.compile(r'のだ(?:よ|ね|よね|な|ぞ|っけ|けど|ろうか|って)?[…！？!?。」 　]*$')
SHORT = 8          # 「えっ」「あれ？」のような合いの手


def missing(text):
    """「のだ」で終わらない文。小数点は文の区切りにしない。"""
    parts = [p.strip(' 　') for p in re.findall(r'[^。！？!?]+[。！？!?…」]*', text)]
    return [p for p in parts if len(re.sub(r'[、。！？!?…」 　]', '', p)) > SHORT and not TAIL.search(p)]


def scan(segments, speaker=3):
    """掛け合いの行だけを見る。番組名の呼びかけは対象外。"""
    return [(s['text'], bad) for s in segments if s.get('speaker') == speaker and s.get('kind') not in ('intro', 'outro')
            for bad in missing(s['text'])]


def require(segments, label=''):
    bad = [b for _, b in scan(segments)]
    if bad:
        raise ValueError(f'ずんだもんの「のだ」が抜けている {label} {len(bad)}文：' + ' / '.join(bad[:6]))
