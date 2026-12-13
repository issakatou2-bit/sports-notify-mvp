from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import Mock, patch

import soccer_scorer_recheck as recheck
from soccer_results import correct_scorer, validate_data


EVENT_ID = '401915490'
VIDEO_ID = 'SfLewEvDOIM'
NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
SLUGS = {'EL': 'uefa.europa'}
PLAYER = {
    'athlete_id': '123', 'name': '久保建英', 'name_en': 'Takefusa Kubo',
    'goals': 2, 'assists': 1,
}


def espn_summary(goals=1, assists=1):
    return {
        'header': {'id': EVENT_ID},
        'rosters': [{'roster': [{
            'athlete': {'id': PLAYER['athlete_id'], 'displayName': PLAYER['name_en']},
            'stats': [{'name': 'totalGoals', 'value': goals},
                      {'name': 'goalAssists', 'displayValue': str(assists)}],
        }]}],
        'keyEvents': [{
            'type': {'id': '97', 'text': 'Own Goal'},
            'clock': {'displayValue': "73'"},
            'scoringPlay': True,
            'participants': [{'athlete': {'displayName': 'Lucas Paes'}}],
        }],
    }


class ScorerRecheckTests(unittest.TestCase):
    def setUp(self):
        self.video = {
            'video_id': VIDEO_ID,
            'title': '久保建英が2ゴール',
            'published_at': (NOW - timedelta(hours=24)).isoformat(),
            'soccer_scorer_snapshot': [{
                'event_id': EVENT_ID, 'league': 'EL',
                'match': 'レアル・ソシエダ 3-2 トレンセ', 'players': [PLAYER],
            }],
        }
        self.videos = {'soccer_goal_short': {f'2026-12-11:{EVENT_ID}': self.video}}
        self.fetch = Mock(return_value=espn_summary())

    def compare(self, results=None):
        return recheck.recheck(self.videos, results or {}, SLUGS, NOW, self.fetch)

    def test_kubo_own_goal_correction(self):
        report = self.compare()
        self.fetch.assert_called_once_with(f'{recheck.ESPN}/uefa.europa/summary?event={EVENT_ID}')
        self.assertEqual(report['omissions'], [])
        row, = report['mismatches']
        self.assertEqual(row['before'], {'goals': 2, 'assists': 1})
        self.assertEqual(row['current'], {'goals': 1, 'assists': 1})
        rendered = recheck.format_mismatch(row)
        for part in (VIDEO_ID, EVENT_ID, self.video['title'], "73' Own Goal Lucas Paes"):
            self.assertIn(part, rendered)

    def test_matching_counts_do_not_alert(self):
        self.fetch.return_value = espn_summary(goals=2)
        self.assertEqual(self.compare(), {'mismatches': [], 'omissions': []})

    def test_assist_discrepancy(self):
        self.fetch.return_value = espn_summary(goals=2, assists=0)
        row, = self.compare()['mismatches']
        self.assertEqual(row['current'], {'goals': 2, 'assists': 0})

    def test_uses_scheduled_publication_and_includes_72_hour_boundary(self):
        self.video['published_at'] = (NOW - timedelta(days=4)).isoformat()
        self.video['publish_at'] = (NOW - timedelta(hours=72)).isoformat()
        self.assertTrue(self.compare()['mismatches'])
        self.fetch.reset_mock()
        for published in (NOW - timedelta(hours=72, seconds=1), NOW + timedelta(seconds=1)):
            self.video['publish_at'] = published.isoformat()
            self.assertEqual(self.compare(), {'mismatches': [], 'omissions': []})
        self.fetch.assert_not_called()

    def test_failed_fetch_and_unknown_league_are_omissions(self):
        self.fetch.side_effect = OSError('offline')
        report = self.compare()
        self.assertFalse(report['mismatches'])
        self.assertIn('[omit]', report['omissions'][0])
        self.assertIn('offline', report['omissions'][0])
        self.fetch.reset_mock()
        self.video['soccer_scorer_snapshot'][0]['league'] = 'unknown'
        self.assertIn('リーグ', self.compare()['omissions'][0])
        self.fetch.assert_not_called()

    def test_missing_stat_is_not_a_zero(self):
        self.fetch.return_value = espn_summary(goals=None)
        report = self.compare()
        self.assertFalse(report['mismatches'])
        self.assertIn('欠測', report['omissions'][0])

    def test_daily_material_fallback_and_reuses_request_per_match(self):
        self.video.pop('soccer_scorer_snapshot')
        self.videos['soccer_results'] = {'2026-12-11': dict(self.video, video_id='other-video')}
        material = {'date_jst': '2026-12-11', 'games': [{
            'id': EVENT_ID, 'league': 'EL', 'players': [PLAYER],
            'home': {'name_jp': 'レアル・ソシエダ'}, 'away': {'name_jp': 'トレンセ'},
            'score': {'home': 3, 'away': 2},
        }]}
        self.assertEqual(len(self.compare(material)['mismatches']), 2)
        self.fetch.assert_called_once()

    def test_cli_exit_codes_and_json(self):
        for mismatches, expected in (([], 0), ([{'video_id': VIDEO_ID}], 1)):
            report = {'mismatches': mismatches, 'omissions': ['[omit] offline']}
            with (patch.object(recheck, 'read', return_value={'competitions': []}),
                  patch.object(recheck, 'recheck', return_value=report),
                  patch('sys.argv', ['soccer_scorer_recheck.py', '--json']),
                  patch('builtins.print') as output):
                self.assertEqual(recheck.main(), expected)
                self.assertIn('[omit] offline', output.call_args.args[0])

    def test_corrected_result_preserves_team_score_and_passes_validation(self):
        player = dict(PLAYER, status='starter', event_id=EVENT_ID, side='home', club='ソシエダ',
                      yellow_cards=0, red_cards=0, plays=[
                          dict(minute='73', goal=True, assist=False),
                          dict(minute='75', goal=True, assist=False),
                          dict(minute='86', goal=False, assist=True),
                      ])
        game = dict(id=EVENT_ID, finished_utc='2026-12-10T21:55:00+00:00',
                    score={'home': 3, 'away': 2}, goals_complete=True,
                    home={'id': '89', 'name_jp': 'ソシエダ'},
                    away={'id': '21615', 'name_jp': 'トレンセ'}, players=[player], goals=[])
        for minute, side, scorer, athlete_id in (
            ('43', 'away', 'Jorge Aguirre', '1'), ('67', 'away', 'Malik Abubakari', '2'),
            ('73', 'home', player['name'], player['athlete_id']),
            ('75', 'home', player['name'], player['athlete_id']),
            ('86', 'home', 'Orri Óskarsson', '3'),
        ):
            game['goals'].append(dict(minute=minute, side=side, scorer=scorer,
                                      athlete_id=athlete_id, own_goal=False,
                                      japanese_goal=athlete_id == player['athlete_id'], japanese_assists=[]))
        correction = {
            'goals': [dict(minute='73', side='home', previous_scorer=player['name'],
                           scorer='Lucas Paes', own_goal=True)],
            'players': [dict(name_en=player['name_en'], goals=1)],
        }
        correct_scorer(game, correction)
        correct_scorer(game, correction)
        validate_data(dict(date_jst='2026-12-10', games=[game], players=[player], can_make=True))
        self.assertEqual(player['goals'], 1)
        self.assertEqual(player['assists'], 1)
        self.assertEqual([p['minute'] for p in player['plays']], ['75', '86'])
        self.assertTrue(game['goals'][2]['own_goal'])
        self.assertEqual(game['goals'][2]['scorer'], 'Lucas Paes')


if __name__ == '__main__':
    unittest.main(argv=[__file__])
