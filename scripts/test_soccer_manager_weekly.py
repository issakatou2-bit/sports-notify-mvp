"""週1回の欧州監督交代まとめの材料と記録の検査。"""
from datetime import date
import json

import metan_tone
import soccer_manager_weekly as weekly
import soccer_national_topics as topics
import topic_dialogue


DAY = date(2026, 12, 6)


def change(key, published, league, team_en, team_jp, kind='監督退任'):
    return dict(key=key, published=published, league=league, team_en=team_en, team_jp=team_jp,
                kind=kind, headline=f'{team_jp} {kind}',
                url=f'https://www.espn.com/soccer/story/_/id/{key}/news')


CHANGES = [
    change('101', '2026-12-03T10:00:00+00:00', 'PL', 'Manchester United', 'マンチェスター・ユナイテッド'),
    change('102', '2026-12-05T10:00:00+00:00', 'PD', 'Valencia', 'バレンシア', kind='監督就任'),
    change('103', '2026-12-06T10:00:00+00:00', 'SA', 'Torino', 'トリノ'),
]


def test_weekly_material_matches_the_followup_and_tone_rules():
    data = weekly.weekly_material(CHANGES, DAY)
    assert data is not None
    title, panels, hook = topics.followup_panels(data, mlb=True)
    assert title == data['title']
    assert hook['big'] == '3'
    assert '3件' in data['items'][0]['text']
    segments = topics.dialogue_segments('weekly-manager', panels, hook, ending=data['ending'])
    topic_dialogue.require(segments)
    assert list(metan_tone.check(segments)) == []
    assert data['opening'].endswith('！')
    assert not topic_dialogue.NUMBER.search(data['opening'])
    assert not topic_dialogue.NUMBER.search(data['ending'][0])


def test_a_week_with_one_change_makes_nothing():
    assert weekly.weekly_material(CHANGES[:1], DAY) is None


def test_week_without_a_notable_club_talks_about_the_busiest_league():
    small = [change('201', '2026-12-04T00:00:00+00:00', 'PD', 'Getafe', 'ヘタフェ'),
             change('202', '2026-12-05T00:00:00+00:00', 'PD', 'Sevilla', 'セビージャ')]
    data = weekly.weekly_material(small, DAY)
    assert data is not None
    topics.followup_panels(data, mlb=True)
    assert 'ラ・リーガ' in data['items'][2]['text']


def test_confirmed_changes_only_keeps_confirmed_manager_news():
    def candidate(key, confirmed, kind='監督退任'):
        report = dict(key=f'news-espn-{key}', published='2026-12-05T00:00:00+00:00',
                      league='eng.1', team_en='Wolverhampton Wanderers', kind=kind,
                      confirmed=confirmed, headline='Wolves sack manager',
                      url=f'https://www.espn.com/soccer/story/_/id/{key}/news')
        return dict(key=f'news-espn-{key}', detail=dict(article=report))
    rows = weekly.confirmed_changes([candidate('1', True), candidate('2', False),
                                     candidate('3', True, kind='けが')])
    assert [row['key'] for row in rows] == ['news-espn-1']
    assert rows[0]['league'] == 'PL'


def test_recording_the_same_key_twice_keeps_one_row(tmp_path):
    path = tmp_path / 'soccer_manager_changes.json'
    weekly.record_changes(path, CHANGES[:2])
    weekly.record_changes(path, CHANGES)
    rows = json.loads(path.read_text(encoding='utf-8'))
    assert [row['key'] for row in rows] == ['101', '102', '103']
