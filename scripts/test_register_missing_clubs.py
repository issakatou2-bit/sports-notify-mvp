"""ネットに出ずに、言語間リンクからの登録案と採用条件を固定材料で検査。"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import register_missing_clubs as reg

SPANISH_CLUBS = 'Category:Football clubs in Spain'


def fake_wikipedia(cases):
    def fetch(url):
        query = parse_qs(urlparse(url).query)
        assert query.get('action') == ['query'], query
        if query.get('list', [''])[0] == 'search':
            name = query['srsearch'][0].rsplit(' football club', 1)[0]
            entry = cases.get(name) or {}
            title = entry.get('en')
            return {'query': {'search': [{'title': title}] if title else []}}
        title = query['titles'][0]
        entry = next((c for c in cases.values() if c.get('en') == title), {})
        page = {'title': title}
        if entry.get('ja'):
            page['langlinks'] = [{'lang': 'ja', '*': entry['ja']}]
        page['categories'] = [{'title': c} for c in entry.get('cats', [])]
        return {'query': {'pages': {'7': page}}}
    return fetch


class RegisterMissingClubs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'club_display_names.json'
        data = json.loads((ROOT / 'data/club_display_names.json').read_text(encoding='utf-8'))
        # 試験で登録させるクラブは、本番の一覧に入った後も「未登録」から始める。
        data['extra_clubs'] = [row for row in data.get('extra_clubs', [])
                               if row.get('id') not in {'Real Jaén', 'Notts County', 'Guiseley'}]
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        self.original = self.path.read_bytes()
        lookup = reg.clubs.lookup
        fresh = patch.object(reg.clubs, 'lookup', side_effect=lambda name, *a, **k: None if reg.clubs.normalize(name) in {
            reg.clubs.normalize(n) for n in ('Real Jaén', 'Real Jaen', 'Real Jaén CF', 'Real Jaen CF',
                                             'Notts County', 'Notts County FC', 'Guiseley', 'Guiseley AFC')
        } else lookup(name, *a, **k))
        fresh.start()
        self.addCleanup(fresh.stop)
        patcher = patch.object(reg, 'DATA', self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_main(self, args, cases=None):
        fetch = fake_wikipedia(cases) if cases is not None else None
        out = io.StringIO()
        with patch.object(reg, 'fetch', side_effect=fetch or AssertionError('ネットに出ました')):
            with redirect_stdout(out):
                code = reg.main(args)
        self.assertEqual(code, 0)
        return out.getvalue()

    def rows(self):
        return json.loads(self.path.read_text(encoding='utf-8')).get('extra_clubs', [])

    def test_real_jaen_is_added_with_japanese_display_reading_and_lf(self):
        cases = {'Real Jaén': {'en': 'Real Jaén CF', 'ja': 'レアル・ハエンFC',
                               'cats': [SPANISH_CLUBS]}}
        printed = self.run_main(['Real Jaén'], cases)
        rows = [r for r in self.rows() if r['id'] == 'Real Jaén']
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row['current'], row['display'], row['short'], row['legacy']),
                         ('レアル・ハエン',) * 4)
        self.assertEqual(row['reading'], 'レアルハエン')
        self.assertEqual(row['league'], 'CUP')
        self.assertEqual(row['reason'], reg.REASON)
        self.assertIn('レアル・ハエンFC', row['source'])
        self.assertIn('追加: Real Jaén', printed)
        self.assertNotIn(b'\r', self.path.read_bytes())

    def test_no_japanese_link_and_non_football_article_are_not_added(self):
        cases = {'No Ja Club': {'en': 'No Ja Club FC', 'ja': None, 'cats': [SPANISH_CLUBS]},
                 'Ja Song': {'en': 'Ja Song Club', 'ja': 'ジャ・ソング・クラブ',
                             'cats': ['Category:Songs']}}
        printed = self.run_main(['No Ja Club', 'Ja Song'], cases)
        ids = {r['id'] for r in self.rows()}
        self.assertNotIn('No Ja Club', ids)
        self.assertNotIn('Ja Song', ids)
        self.assertIn('日本語版の言語間リンクがありません', printed)
        self.assertIn('サッカークラブの記事ではありません', printed)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_already_registered_getafe_is_not_added(self):
        printed = self.run_main(['Getafe CF'])
        self.assertIn('既に登録済み', printed)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_notts_county_suffix_is_removed_from_display(self):
        cases = {'Notts County': {'en': 'Notts County FC', 'ja': 'ノッツ・カウンティFC',
                                  'cats': ['Category:Football clubs in England']}}
        self.run_main(['--league', 'EFL', 'Notts County'], cases)
        row = next(r for r in self.rows() if r['id'] == 'Notts County')
        self.assertEqual(row['display'], 'ノッツ・カウンティ')
        self.assertEqual(row['reading'], 'ノッツカウンティ')
        self.assertEqual(row['league'], 'EFL')

    def test_from_selection_reads_missing_club_names(self):
        selection = self.path.parent / 'selection.json'
        selection.write_text(json.dumps({'club_registration_check': {'missing': [
            {'club': 'Real Jaén', 'game_ids': ['1'], 'candidates': []},
            {'club': 'Getafe CF', 'game_ids': ['2'], 'candidates': []},
        ]}}, ensure_ascii=False), encoding='utf-8')
        cases = {'Real Jaén': {'en': 'Real Jaén CF', 'ja': 'レアル・ハエンFC',
                               'cats': [SPANISH_CLUBS]}}
        printed = self.run_main(['--from-selection', str(selection)], cases)
        ids = [r['id'] for r in self.rows() if r['id'] in ('Real Jaén', 'Getafe CF')]
        self.assertEqual(ids, ['Real Jaén'])
        self.assertIn('既に登録済み', printed)


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0]])


def test_same_club_guard():
    import register_missing_clubs as reg
    assert reg.same_club('Real Jaen CF', 'Real Jaén')
    assert reg.same_club('Notts County', 'Notts County F.C.')
    assert not reg.same_club('Guiseley', 'Leeds United F.C.')
