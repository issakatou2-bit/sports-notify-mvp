"""トップページの試合と動画。取れない時に空のページを出さない。"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import tempfile
import unittest

import generate_home as home
import notability_engine as ne

NOW = datetime(2026, 12, 26, 3, tzinfo=timezone.utc)
PAGE = (Path(__file__).parents[1]/'web/index.html').read_text(encoding='utf-8')


def event(ident, hours, first, second, state='STATUS_SCHEDULED', fixed=True):
    sides = [dict(homeAway='away', team=dict(displayName=second)), dict(homeAway='home', team=dict(displayName=first))]
    return dict(id=ident, date=(NOW+timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%MZ'), status=dict(type=dict(name=state)), competitions=[dict(competitors=sides, timeValid=fixed)])


class Fixtures(unittest.TestCase):
    def rows(self, events, fail=()):
        def get(url, tries=3):
            if any(name in url for name in fail):
                raise OSError('403')
            return json.dumps(dict(events=events if '/eng.1/' in url else []))
        return home.fixtures(NOW, get, {'遠藤航'})

    def test_home_side_first_in_japan_time(self):
        rows = self.rows([event('2', 14.5, 'Hull City', 'Liverpool'), event('1', 9.5, 'Aston Villa', 'Leeds United', fixed=False), event('3', 9, 'Arsenal', 'Chelsea'),
                          event('4', -30, 'Aston Villa', 'Liverpool'), event('5', 10, 'Aston Villa', 'Chelsea', 'STATUS_POSTPONED'), event('6', 24*20, 'Aston Villa', 'Chelsea')])
        self.assertEqual([[name for name, _ in r[2]] for r in rows], [['アストンヴィラ', 'リーズ'], ['ハル・シティ', 'リバプール']])
        page = home.fixtures_html(rows)
        self.assertIn('12/26（土）', page)
        self.assertIn('>未定<', page)
        self.assertIn('>2:30<', page)
        self.assertIn('遠藤航（離脱中）', page)

    def test_similar_names_are_other_clubs(self):
        self.assertEqual(home.club('Charlton Athletic'), ('チャールトン', []))
        self.assertEqual(home.club('Hauts Lyonnais'), ('Hauts Lyonnais', []))
        self.assertEqual(home.club('Lyon'), ('リヨン', ['中村敬斗']))

    def test_every_club_in_the_roster_is_known(self):
        espn = {'Le Havre': 'Le Havre AC'}      # ESPN での名前
        self.assertEqual([p['name_jp'] for p in ne.JP_PLAYERS_SOCCER if p['name_jp'] not in home.club(espn.get(p['team_en'], p['team_en']))[1]], [])

    def test_missing_data_keeps_the_page(self):
        with self.assertRaises(ValueError):
            self.rows([], fail=['/eng.1/'])
        with self.assertRaises(ValueError):
            home.fixtures_html([])

        def broken():
            raise OSError('403')
        self.assertEqual(home.fill(PAGE, 'fixtures', broken), PAGE)

    def test_suspension_is_not_an_injury(self):
        data = dict(players=dict(A=dict(out=True, reason='Suspended until 3 Jan'), B=dict(out=True, reason='Knee injury'), C=dict(out=False, reason='')))
        self.assertEqual(home.injured(data), {'B'})


class Videos(unittest.TestCase):
    def test_only_public_shorts(self):
        row = lambda ident, at, title='題 #Shorts': dict(video_id=ident, publish_at=at, title=title)
        ledger = dict(soccer_results=dict(a=row('new', '2026-12-26T02:00:00Z'), b=row('later', '2026-12-26T09:00:00Z'), c=row('hidden', '2026-12-26T01:00:00Z')),
                      mlb_market_topic=dict(d=row('old', '2026-12-25T02:00:00Z'), e=row('long', '2026-12-26T02:30:00Z', '長編')))

        def get(url, tries=3):
            if 'hidden' in url:
                raise OSError('403')
            return b'jpg' if 'ytimg' in url else json.dumps(dict(title='<b>今の題 #Shorts'))
        rows = home.videos(NOW, ledger, get)
        self.assertEqual([r[0] for r in rows], ['new', 'old'])
        with tempfile.TemporaryDirectory() as folder:
            home.small, keep = lambda data: data, home.small
            try:
                body = home.videos_html(rows, folder)
            finally:
                home.small = keep
            self.assertTrue((Path(folder)/'home/new.jpg').exists())
        self.assertIn('&lt;b&gt;今の題<', body)


class Page(unittest.TestCase):
    def test_marks_and_controls_exist(self):
        for name in ('fixtures', 'videos'):
            self.assertIn('中身', home.fill(PAGE, name, lambda: '中身'))
        ids = re.findall(r'\bid="([^"]+)"', PAGE)
        self.assertEqual(len(ids), len(set(ids)))
        used = set(re.findall(r"getElementById\('([^']+)'\)", PAGE))
        self.assertEqual(used-set(ids), {'moreMatches'})   # 日程と一緒に入る


if __name__ == '__main__':
    unittest.main(argv=[__file__])
