"""選手・クラブのページと、名前から張るリンク。"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import tempfile
import unittest

import generate_home as home
import generate_player_pages as mlb
import generate_soccer_profiles as p
import link_names

NOW = datetime(2026, 12, 25, 6, tzinfo=timezone.utc)


def side(ident, name, where, score, **more):
    return dict(team=dict(id=ident, displayName=name), homeAway=where, score=score, **more)


def event(ident, date, status, *sides):
    return dict(id=ident, date=date, status=dict(type=dict(name=status)), competitions=[dict(competitors=list(sides), timeValid=True)])


def man(ident, starter=False, came=False, spot='M', **stats):
    return dict(athlete=dict(id=ident), starter=starter, subbedIn=came, position=dict(abbreviation=spot), stats=[dict(name=k, value=v) for k, v in stats.items()])


BOARD = {'events': [
    event('1', '2026-12-20T14:00Z', 'STATUS_FULL_TIME', side('9', 'Sunderland', 'home', '2'), side('384', 'Crystal Palace', 'away', '2')),
    event('2', '2026-12-16T19:45Z', 'STATUS_FINAL_PEN', side('384', 'Crystal Palace', 'home', '1', shootoutScore=4), side('9', 'Sunderland', 'away', '1', shootoutScore=3)),
    event('3', '2026-12-27T19:00Z', 'STATUS_SCHEDULED', side('384', 'Crystal Palace', 'home', '0'), side('359', 'Arsenal', 'away', '0')),
    event('4', '2026-12-10T19:00Z', 'STATUS_POSTPONED', side('384', 'Crystal Palace', 'home', '0'), side('359', 'Arsenal', 'away', '0'))]}
STATS = [dict(name=k, value=v, displayValue=str(v)) for k, v in dict(rank=18, gamesPlayed=17, wins=3, ties=5, losses=9, points=14).items()]+[dict(name='pointDifferential', value=-11, displayValue='-11')]
SQUAD = {'athletes': [dict(id='7', displayName='Daichi Kamada', lastName='Kamada', citizenship='Japan'), dict(id='8', displayName='Takehiro Tomiyasu', lastName='Tomiyasu', citizenship='Japan')]}
LINEUP = {'1': [man('7', True, totalGoals=1), man('8')], '2': [man('7', came=True, goalAssists=1), man('1', True)]}


def answer(url):
    if 'scoreboard' in url:
        return json.dumps(BOARD if 'eng.1' in url and '202612' in url else {'events': []}).encode()
    if 'standings' in url:
        rows = [dict(team=dict(id='384', displayName='Crystal Palace'), stats=STATS)] if 'eng.1' in url else []
        return json.dumps({'children': [{'standings': {'entries': rows}}]}).encode()
    if 'roster' in url:
        return json.dumps(SQUAD).encode()
    return json.dumps({'rosters': [dict(team=dict(id='384'), roster=LINEUP[url.rsplit('=', 1)[1]])]}).encode()


class Pages(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.site = Path(self.folder.name)
        self.clubs = p.collect(NOW, answer)

    def test_each_match_says_how_the_player_took_part(self):
        club = self.clubs['384']
        self.assertEqual(club['did']['鎌田大地'], {'1': '先発 1得点', '2': '途中出場 1アシスト'})
        self.assertEqual(club['did']['冨安健洋'], {'1': 'ベンチ', '2': 'メンバー外'})
        self.assertEqual([r['id'] for r in club['past']], ['1', '2'])      # 延期の試合は結果に入れない
        self.assertEqual([r['id'] for r in club['next']], ['3'])

    def test_pages_carry_time_score_and_links(self):
        (self.site/'players').mkdir()
        (self.site/'players/index.html').write_text(mlb.render_index({}), encoding='utf-8')
        p.write(self.clubs, self.site, {}, NOW, {'冨安健洋'})
        player = (self.site/'players/daichi-kamada.html').read_text(encoding='utf-8')
        club = (self.site/'clubs/crystal-palace.html').read_text(encoding='utf-8')
        self.assertIn('12/28（月）<small>4:00</small>', player)              # 日本時間で日をまたぐ
        self.assertIn('href="/clubs/crystal-palace.html"', player)
        self.assertIn('PK 4-3', club)
        self.assertIn('<dd>3-5-9</dd>', club)
        self.assertIn('離脱中', (self.site/'players/takehiro-tomiyasu.html').read_text(encoding='utf-8'))
        index = (self.site/'players/index.html').read_text(encoding='utf-8')
        self.assertLess(index.index('id="soccer"'), index.index('id="mlb"'))
        self.assertIn('daichi-kamada.html', index)
        for text in (player, club):
            self.assertNotIn('相手', re.sub('<style>.*?</style>', '', text, flags=re.S))

    def test_a_player_missing_from_the_squad_gets_no_table(self):
        self.assertIsNone(p.person(dict(name_en='Kanya Fujimoto'), SQUAD['athletes']))
        self.assertEqual(p.person(dict(name_en='Ko Itakura'), [dict(id='5', displayName='Kou Itakura', lastName='Itakura', citizenship='Japan')]), '5')
        self.assertIsNone(p.appearance({'rosters': [dict(team=dict(id='384'), roster=[man('7')])]}, '384', '7'))     # 先発が出そろう前

    def test_too_many_failures_stop_the_pages(self):
        def broken(url):
            raise OSError('403')
        with self.assertRaises(ValueError):
            p.collect(NOW, broken)

    def test_extra_club_names_never_bring_in_a_player(self):
        for name in home.CLUBS:
            self.assertEqual(home.club(name)[1], [], name)


class Links(unittest.TestCase):
    URLS = {'鎌田大地': '/players/daichi-kamada.html', 'リーズ': '/clubs/leeds-united.html', 'リール': '/clubs/lille.html', 'OPS': '/glossary.html#ops'}

    def test_first_mention_only_and_never_inside_words_or_links(self):
        html = '<body><h1>鎌田大地</h1><p>鎌田大地と鎌田大地。ワールドシリーズ、リール・アン、リーズはOPSとOPSX。</p><a href="x">リーズ</a><script>"リーズ"</script></body>'
        new, done = link_names.link(html, self.URLS)
        self.assertEqual(done, {'鎌田大地', 'リーズ', 'OPS'})
        self.assertEqual(new.count('class="named"'), 3)
        self.assertIn('<h1>鎌田大地</h1>', new)
        self.assertIn('ワールドシリーズ、リール・アン、<a class="named" href="/clubs/leeds-united.html">リーズ</a>', new)
        self.assertIn('<a href="x">リーズ</a><script>"リーズ"</script>', new)

    def test_own_page_is_not_linked_and_home_links_every_time(self):
        self.assertEqual(link_names.link('<p>鎌田大地</p>', self.URLS, '/players/daichi-kamada.html')[1], set())
        self.assertEqual(link_names.link('<p>リーズ</p><p>リーズ</p>', self.URLS, every=True)[0].count('named'), 2)

    def test_only_pages_that_exist_are_linked_and_twice_is_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            (site/'players').mkdir()
            (site/'topics').mkdir()
            (site/'players/shota-imanaga.html').write_text('<body><h2>取り上げた試合(0件)</h2></body>', encoding='utf-8')
            topic = site/'topics/a.html'
            topic.write_text('<body><h1>今永昇太の35本</h1><p>今永昇太と鎌田大地</p></body>', encoding='utf-8')
            link_names.run(site)
            once = topic.read_text(encoding='utf-8')
            self.assertEqual(once.count('class="named"'), 1)
            self.assertIn('/topics/a.html', (site/'players/shota-imanaga.html').read_text(encoding='utf-8'))
            link_names.run(site)
            self.assertEqual(topic.read_text(encoding='utf-8'), once)

    def test_every_page_gets_one_way_to_the_policies(self):
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder); (site/'players').mkdir()
            (site/'players/a.html').write_text('<body><p>広告は<a href="/privacy.html">こちら</a></p></body>', encoding='utf-8')
            (site/'index.html').write_text('<body><footer><a href="privacy.html">方針</a></footer></body>', encoding='utf-8')
            self.assertEqual(link_names.add_footer(site), 1)
            self.assertEqual(link_names.add_footer(site), 0)
            page = (site/'players/a.html').read_text(encoding='utf-8')
            for name in ('about', 'privacy', 'terms', 'contact'):
                self.assertIn(f'href="/{name}.html"', page)
            self.assertTrue(page.endswith('</footer>\n</body>'))

    def test_glossary_has_every_anchor(self):
        text = (home.ROOT/'web/glossary.html').read_text(encoding='utf-8')
        for anchor in link_names.TERMS.values():
            self.assertIn(f'<dt id="{anchor}">', text)


class Team(unittest.TestCase):
    def test_team_comes_from_the_official_record(self):
        def entry(team, start, end, status, active):
            return dict(team=dict(id=team), startDate=start, endDate=end, status=dict(description=status), isActive=active)
        rows = {'Shota+Imanaga': [entry(140, '2026-11-30', None, 'Active', True), entry(112, '2025-11-18', '2026-10-29', 'Free Agent', False)],
                'Tomoyuki+Sugano': [entry(115, '2026-02-10', '2026-10-29', 'Free Agent', False)]}

        def get(url):
            found = next((v for k, v in rows.items() if k in url), None)
            if found is None:
                raise OSError('503')
            return json.dumps({'people': [{'rosterEntries': found}]}).encode()
        self.assertEqual(mlb.current_teams(['今永昇太', '菅野智之', '大谷翔平'], get), {'今永昇太': 'レンジャーズ', '菅野智之': 'フリーエージェント'})


if __name__ == '__main__':
    unittest.main(argv=[__file__])
