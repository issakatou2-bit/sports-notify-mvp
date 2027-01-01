"""公開している計算式だけで点数を出し直し、実際の計算と同じになるかを見る。通信なし。

倍率を 1.2 から 1.8 に変えたとき、説明のページだけが 1.2 のまま残っていた。
ここではページの文面から数字を読み取って計算するので、片方だけ変えると止まる。
"""
import html
import re
import unittest

import clutch
import generate_score_page as page
import morning_recap as mr

HTML = page.render()
TEXT = html.unescape(re.sub(r'<[^>]+>', '', HTML))
# 加点の表を1行ずつ読む（呼び名 → 点）。
POINTS = {html.unescape(name): int(points) for name, points in
          re.findall(r'<tr><td>([^<]+)</td>(?:<td class="note">[^<]*</td>)?<td class="num">\+(\d+)</td>', HTML)}


def number(pattern):
    return float(re.search(pattern, TEXT).group(1))


def by_page(row):
    """ページに書いてある式と表だけを使う。"""
    got = lambda key: row.get(key) or 0
    bonus = got('clutch_points') + sum(POINTS[b['label']] for b in mr.badges(row))
    if row['type'] == 'pitcher':
        outs = mr.outs_from_ip(row['ip'])
        raw = (outs + number(r'\+ (\d+) × max\(0, アウト数') * max(0, outs - number(r'アウト数 - (\d+)\)'))
               + got('so') - number(r'- (\d+) × 被安打') * got('hits') - number(r'- (\d+) × 自責点') * got('er') - got('bb'))
        if got('er') == 0 and outs >= 3:
            raw += number(r'\+ (\d+)\s+← 1回以上を投げて自責0')
        role = mr.pitcher_role(row)
        if role == 'starter':
            m = re.search(r'基準点（先発）= (\d+) \+ (\d+) × min\(1, アウト数 ÷ (\d+)\)', TEXT)
            base = float(m[1]) + float(m[2]) * min(1, outs / float(m[3]))
        else:
            base = number({'closer': r'基準点（抑え）= (\d+)', 'setup': r'基準点（中継ぎ・リード維持）= (\d+)',
                           'reliever': r'基準点（その他の救援）= (\d+)'}[role])
            if got('blown'):
                base -= number(r'基準点から(\d+)を引きます')
        score = base + raw * number(r'基準点 \+ 素点 × ([\d.]+)')
    else:
        bases = row['tb'] if row.get('tb') is not None else got('hits') + 3 * got('hr')
        raw = (number(r'素点 = (\d+) × 塁打') * bases + number(r'\+ (\d+) × 本塁打 \+ 2') * got('hr')
               + number(r'\+ (\d+) × 打点') * got('rbi') + number(r'\+ ([\d.]+) × 四球') * got('bb')
               + number(r'\+ ([\d.]+) × 死球') * got('hbp') + got('sb') - (got('ab') - got('hits')) - got('so'))
        m = re.search(r'スコア = (\d+) \+ 素点 × ([\d.]+)', TEXT)
        score = float(m[1]) + raw * float(m[2])
    return max(0, round(score + bonus))


class ScorePage(unittest.TestCase):
    def test_published_formula_gives_actual_score(self):
        extra = [
            ('先発6回', dict(type='pitcher', ip='6.1', so=7, hits=5, er=2, bb=3, gs=1)),
            ('先発5回自責0', dict(type='pitcher', ip='5.0', so=4, hits=3, er=0, bb=1, gs=1)),
            ('1回未満の自責0', dict(type='pitcher', ip='0.2', so=1, hits=1, er=0, bb=0)),
            ('四球と死球と盗塁', dict(type='batter', ab=3, hits=1, tb=2, hr=0, rbi=1, bb=2, hbp=1, sb=1, so=1)),
        ]
        for label, row in page.EXAMPLES + extra:
            with self.subTest(label):
                self.assertEqual(by_page(row), mr.contribution(row))

    def test_constants_come_from_code(self):
        self.assertEqual(number(r'基準点 \+ 素点 × ([\d.]+)'), mr.PITCHER_SCALE)
        self.assertEqual(number(r'\+ ([\d.]+) × 四球'), mr.WALK_VALUE)
        for name, points in clutch.CLUTCH_POINTS.items():
            self.assertEqual(POINTS[name], points)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
