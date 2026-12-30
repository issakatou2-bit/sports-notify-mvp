"""長編の表紙（11/30 本人「長編のサムネどれも腕が無い」「サムネ周り、タイトルとかも改善して」）。"""
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import caption_breaks
import longform_cover as cover
import scheduled_longs as long
import soccer_weekly_long as weekly
import video_common as vc

ROOT = Path(__file__).resolve().parents[1]


def test_every_mood_has_arms():
    for mood, cast in cover.MOODS.items():
        for who, tags in cast.items():
            parts = vc._parts(who, cover.PORTRAITS)
            for group, tag in zip(("右腕", "左腕"), tags[3:]):
                arm = parts[group][tag]
                assert arm.getbbox(), (who, group, tag)
            art = cover.figure(who, mood, 400)
            assert art.height == 400 and art.getbbox()
            # ジト目・三白眼・汗は使わない（本人NG）。めたんの「目_笑」は＞＜なので使わない。
            assert tags[1] not in ('ジト',), (who, mood)
            if who == '四国めたん':
                assert tags[1] != '笑', mood


def test_head_breaks_only_between_phrases():
    for text in ('坂元達裕が1得点', '大谷翔平への現地の声', 'ブルージェイズ対ガーディアンズ',
                 '鈴木誠也・今永昇太のいるカブス'):
        rows = cover.head_lines(text)
        assert ''.join(rows) == text and len(rows) <= 3
        cuts, at = set(), 0
        for phrase in caption_breaks.phrases(text):
            at += len(phrase)
            cuts.add(at)
        at = 0
        for row in rows[:-1]:
            at += len(row)
            assert at in cuts, (text, rows)
        assert all(cover._fit(r, 150, cover.WHITE).width <= cover.TEXT_W + 20 for r in rows)


def test_background_scene():
    # 投手だけの回はブルペン。打者の成績も出る回（大谷の投打）は打席の側。同じ言葉なら毎回同じ場面。
    assert cover.pick('mlb', '今永と菅野なぜ差が？防御率3.77と5.37') == 'ブルペン'
    assert cover.pick('mlb', '大谷翔平投打どっち？防御率とOPSはMLBで何位？') in cover.PICK['mlb']
    assert {n for names in cover.PICK.values() for n in names} | {'ブルペン'} == set(cover.PHOTOS)
    for name, (scene, *_) in cover.PHOTOS.items():
        assert (ROOT / 'assets/match_ground' / f'{scene}.mp4').exists(), name
    # 書体に無い字は四角で出るので、見つけて標準の書体に替える。
    assert cover._has('勝') and cover._has('？') and not cover._has('\u0e01')
    if shutil.which('ffmpeg'):
        for name, (scene, *_) in cover.PHOTOS.items():
            im = cover._photo('mlb' if scene.startswith('mlb/') else 'soccer', name).convert('L')
            assert im.size == (1280, 720) and im.getextrema()[1] - im.getextrema()[0] > 100, name


def test_long_with_cover_is_declared_synthetic():
    import match_ground
    assert match_ground.used(dict(cover=dict(head=['上田綺世が', '1得点'])))
    assert not match_ground.used(dict(cover=None))


def test_table_renders_and_fixes_titles(tmp):
    rows = json.loads((ROOT / 'data/longform_covers.json').read_text(encoding='utf-8'))['rows']
    assert len(rows) == len({r['video_id'] for r in rows})
    for row in rows:
        im = cover.render(**row['cover'])
        assert im.size == (1280, 720)
        if 'title' in row:
            assert not row['title'].endswith('｜') and row['title'].startswith('【')
    cover.render(out=tmp / 'sample.png', **rows[-1]['cover'])
    assert (tmp / 'sample.png').stat().st_size > 10000


def test_scheduled_long_title_names_the_player():
    cup = long.cup_material(date(2026, 11, 26),
                            long.load(Path(__file__).parent / 'fixtures/scheduled_longs_1126.json'))
    doc = long.dialogue(cup)
    assert doc['title'] == '【欧州カップ】上田綺世が1得点｜CL・ELの日本人選手（11月24日〜11月26日）'
    assert doc['cover']['head'] == ['上田綺世が', '1得点'] and doc['cover']['period'] == '11/24〜11/26'
    cover.render(**doc['cover'])


def test_weekly_cover_uses_the_headline():
    data = dict(games=[], players=[
        dict(name='坂元達裕', goals=1, assists=0, matches=[dict(status='starter')]),
        dict(name='三笘薫', goals=0, assists=0, matches=[dict(status='starter')])])
    assert weekly.cover(data)['head'] == ['坂元達裕が', '1得点']
    data['players'][0]['goals'] = 0
    # 得点の無い週も、題に名前を置く。
    assert weekly.headline(data) == '坂元達裕・三笘薫が先発'
    assert weekly.cover(data)['mood'] == '指さし'


def test_workflows_use_the_cover():
    for name in ('scheduled_longs.yml', 'soccer_weekly_long.yml'):
        text = (ROOT / '.github/workflows' / name).read_text(encoding='utf-8')
        assert 'longform_cover.py --doc' in text
        assert '--thumbnail build/soccer_weekly/frames/opening.png' not in text
        assert '--thumbnail "$p/frames/opening.png"' not in text


if __name__ == '__main__':
    tmp = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('build/test_longform_cover')
    tmp.mkdir(parents=True, exist_ok=True)
    test_every_mood_has_arms()
    test_head_breaks_only_between_phrases()
    test_background_scene()
    test_long_with_cover_is_declared_synthetic()
    test_table_renders_and_fixes_titles(tmp)
    test_scheduled_long_title_names_the_player()
    test_weekly_cover_uses_the_headline()
    test_workflows_use_the_cover()
    print('8件すべて通過')
