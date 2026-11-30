"""長編の表紙（11/30 本人「長編のサムネどれも腕が無い」「サムネ周り、タイトルとかも改善して」）。"""
import json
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
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    for text in ('坂元達裕が1得点', '大谷翔平への現地の声', 'ブルージェイズ対ガーディアンズ',
                 '鈴木誠也・今永昇太のいるカブス'):
        size, rows = cover.head_lines(d, text)
        assert ''.join(rows) == text and len(rows) <= 3
        cuts, at = set(), 0
        for phrase in caption_breaks.phrases(text):
            at += len(phrase)
            cuts.add(at)
        at = 0
        for row in rows[:-1]:
            at += len(row)
            assert at in cuts, (text, rows)
        assert all(d.textlength(r, font=vc.font(size)) <= cover.TEXT_W for r in rows)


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
    test_table_renders_and_fixes_titles(tmp)
    test_scheduled_long_title_names_the_player()
    test_weekly_cover_uses_the_headline()
    test_workflows_use_the_cover()
    print('6件すべて通過')
