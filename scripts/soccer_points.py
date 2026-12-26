"""勝ち点の減点。ESPN の順位表に入らない減点を足して、勝ち点と順位を並べ直す。

data/soccer_point_deductions.json に、リーグの監督機関などの発表で確かめた物だけを書く。
ESPN が後から自分で直した時に二重に引かないよう、勝ち点が「勝ち×3＋引き分け」のままの時だけ引く。
"""
from datetime import date
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]/'data/soccer_point_deductions.json'


def table():
    return json.loads(DATA.read_text(encoding='utf-8'))['deductions']


def _stat(entry, name):
    return next((s for s in entry.get('stats') or [] if s.get('name') == name), {})


def _groups(node):
    if isinstance(node, dict):
        rows = (node.get('standings') or {}).get('entries') if isinstance(node.get('standings'), dict) else None
        if isinstance(rows, list):
            yield rows
        for child in node.get('children') or []:
            yield from _groups(child)


def fix(payload, today=None, deductions=None):
    """ESPN の順位表（payload）をその場で直して返す。直す物が無ければそのまま。"""
    day = (today or date.today()).isoformat()
    minus = {d['espn_id']: d['points'] for d in (table() if deductions is None else deductions) if d['from'] <= day <= d['until']}
    for rows in _groups(payload):
        changed = False
        for entry in rows:
            cut = minus.get(str((entry.get('team') or {}).get('id')))
            points = _stat(entry, 'points')
            wins, ties = (_stat(entry, k).get('value') for k in ('wins', 'ties'))
            if not cut or None in (points.get('value'), wins, ties) or points['value'] != wins*3+ties:
                continue
            points['value'] -= cut
            points['displayValue'] = str(int(points['value']))
            changed = True
        if changed:
            old = lambda e: _stat(e, 'rank').get('value') or 99
            key = lambda e: (-(_stat(e, 'points').get('value') or 0), -(_stat(e, 'pointDifferential').get('value') or 0),
                             -(_stat(e, 'pointsFor').get('value') or 0), old(e))
            # 勝ち点が同じクラブの順は、減点の無い所では元の並びを守る。
            ordered = sorted(rows, key=old)
            for entry in [e for e in ordered if str((e.get('team') or {}).get('id')) in minus]:
                ordered.remove(entry)
                at = next((i for i, other in enumerate(ordered) if key(other) > key(entry)), len(ordered))
                ordered.insert(at, entry)
            for rank, entry in enumerate(ordered, 1):
                stat = _stat(entry, 'rank')
                if stat:
                    stat.update(value=float(rank), displayValue=str(rank))
    return payload
