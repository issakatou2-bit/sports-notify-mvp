"""勝ち点の減点を足す部品の試験。"""
from datetime import date
import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soccer_points

CUT = [dict(espn_id='1', points=2, **{'from': '2026-12-01', 'until': '2027-06-30'})]


def club(ident, rank, wins, ties, diff, goals=20):
    return dict(team=dict(id=ident), stats=[dict(name=n, value=float(v), displayValue=str(v)) for n, v in (
        ('rank', rank), ('points', wins*3+ties), ('wins', wins), ('ties', ties), ('pointDifferential', diff), ('pointsFor', goals))])


def read(payload):
    out = {}
    for e in payload['children'][0]['standings']['entries']:
        s = {x['name']: x for x in e['stats']}
        out[e['team']['id']] = (s['rank']['displayValue'], s['points']['displayValue'])
    return out


class Points(unittest.TestCase):
    def setUp(self):
        rows = [club('1', 1, 5, 1, 9), club('2', 2, 5, 0, 7), club('3', 3, 5, 0, 8), club('4', 4, 1, 0, -3)]
        self.payload = dict(children=[dict(standings=dict(entries=rows))])

    def test_cut_and_rank(self):
        got = read(soccer_points.fix(self.payload, date(2026, 12, 26), CUT))
        # 2と3は同じ勝ち点。減点の無いクラブどうしの順は、元の表のまま。
        self.assertEqual(got, {'2': ('1', '15'), '3': ('2', '15'), '1': ('3', '14'), '4': ('4', '3')})

    def test_not_twice(self):
        once = soccer_points.fix(self.payload, date(2026, 12, 26), CUT)
        self.assertEqual(read(soccer_points.fix(copy.deepcopy(once), date(2026, 12, 26), CUT)), read(once))

    def test_outside_period(self):
        before = read(copy.deepcopy(self.payload))
        self.assertEqual(read(soccer_points.fix(self.payload, date(2026, 11, 1), CUT)), before)
        self.assertEqual(read(soccer_points.fix(self.payload, date(2027, 8, 1), CUT)), before)

    def test_table_has_sources(self):
        for row in soccer_points.table():
            self.assertTrue(row['points'] > 0 and row['espn_id'].isdigit() and row['from'] < row['until'])
            self.assertGreaterEqual(len(row['sources']), 2)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
