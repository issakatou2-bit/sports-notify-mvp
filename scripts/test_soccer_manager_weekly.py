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
    assert data['items'][2]['text'] == '今週はリーグ別ではラ・リーガが2件で最も多いわ。'


def test_ties_and_the_count_start_are_said_honestly():
    data = weekly.weekly_material(CHANGES, DAY)
    # 記録は12月6日から。8月からの「今季の累計」とは言わない。今週の分だけなら累計も言わない。
    assert '今季' not in json.dumps(data, ensure_ascii=False)
    assert data['items'][1]['text'] == '内訳は退任が2件、就任が1件よ。'
    later = CHANGES + [change('301', '2026-12-08T00:00:00+00:00', 'PL', 'Everton', 'エバートン'),
                       change('302', '2026-12-12T00:00:00+00:00', 'SA', 'Genoa', 'ジェノア')]
    tie = weekly.weekly_material(later, date(2026, 12, 13))
    assert tie['items'][1]['text'] == '内訳は退任が2件、就任が0件よ。12月3日から数えると累計5件になるわ。'
    assert tie['items'][2]['text'] == '今週はリーグ別ではプレミアリーグ・セリエAが1件ずつで並んでいるわ。'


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


def test_weekly_material_builds_the_news_short_and_may_publish():
    import news_fast_topic
    import news_fast_watch
    data = weekly.weekly_material(CHANGES, DAY)
    assert weekly.topic_key(DAY) == 'news-espn-week-20261206'
    doc = news_fast_topic.narration('soccer', weekly.topic_key(DAY), data)
    assert doc['title'] == data['title'] + ' #Shorts'
    assert news_fast_watch.may_publish('soccer', data, 'true')
    assert not news_fast_watch.may_publish('soccer', data, '')
    assert topics.check(doc) == []


def test_main_writes_topic_only_when_two_changes(tmp_path):
    log, out = tmp_path / 'log.json', tmp_path / 'out.txt'
    log.write_text(json.dumps(CHANGES[:1]), encoding='utf-8')
    weekly.main(['--log', str(log), '--day', '2026-12-06', '--github-output', str(out)])
    assert not out.exists()
    log.write_text(json.dumps(CHANGES), encoding='utf-8')
    weekly.main(['--log', str(log), '--day', '2026-12-06', '--github-output', str(out)])
    text = out.read_text(encoding='utf-8')
    assert 'topic=news-espn-week-20261206' in text and 'material={' in text


if __name__ == '__main__':
    import pytest
    raise SystemExit(pytest.main([__file__, '-q', '-p', 'no:cacheprovider']))
