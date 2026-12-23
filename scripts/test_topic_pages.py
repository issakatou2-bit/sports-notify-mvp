"""話題のページ（12/4〜）：公開済みの回だけ、材料の数字・出典・動画を載せる。"""
import json
from pathlib import Path

import generate_archive_pages as archive
import generate_topic_pages as topics

ROOT = Path(__file__).resolve().parents[1]


def material():
    return json.loads((ROOT / 'data/mlb_market_followups.json').read_text(encoding='utf-8'))


def test_only_public_topics_get_pages(tmp_path):
    ledger = {'mlb_market_topic': {
        'followup-lockout-posting': dict(video_id='gYqJRjcB1Q0', privacy='public',
                                         title='大リーグのロックアウト 前回は99日 #Shorts'),
        'followup-itoh-cubs': dict(video_id='Z3l3YXe4Rqw', privacy='private', title='伊藤'),
        'followup-unknown-key': dict(video_id='abcdefghijk', privacy='public', title='材料なし'),
    }}
    rows = topics.build(tmp_path / 'topics', material(), ledger)
    assert [r[0] for r in rows] == ['lockout-posting']
    page = (tmp_path / 'topics/lockout-posting.html').read_text(encoding='utf-8')
    assert '<h1>大リーグのロックアウト 前回は99日</h1>' in page
    assert 'https://collespo.com/topics/lockout-posting.html' in page
    assert 'youtube-nocookie.com/embed/gYqJRjcB1Q0' in page and 'VideoObject' in page
    assert '<th>日数</th><td>99日</td>' in page
    assert 'https://www.mlb.com/twins/news/mlb-mlbpa-agree-to-cba' in page
    assert '数字を確かめた日: 2026-12-03' in page
    # 読み物の言い切り。めたんの話し言葉を残さない。
    assert '99日続いた。' in page and 'わ。' not in page
    assert not (tmp_path / 'topics/itoh-cubs.html').exists()
    index = (tmp_path / 'topics/index.html').read_text(encoding='utf-8')
    assert 'lockout-posting.html' in index and 'itoh-cubs' not in index


def test_sitemap_lists_topic_pages(tmp_path):
    ledger = {'mlb_market_topic': {'followup-lockout-posting': dict(
        video_id='gYqJRjcB1Q0', privacy='public', title='ロックアウト')}}
    topics.build(tmp_path / 'topics', material(), ledger)
    sitemap = archive.render_sitemap([], tmp_path)
    assert '<loc>https://collespo.com/topics/</loc>' in sitemap
    assert '<loc>https://collespo.com/topics/lockout-posting.html</loc>' in sitemap
    assert 'topics/index.html' not in sitemap


def test_plain_keeps_numbers():
    assert topics.plain('防御率4.49、123奪三振だったわ。3倍以上を投げたの。') == '防御率4.49、123奪三振だった。3倍以上を投げた。'


if __name__ == '__main__':
    import pytest
    raise SystemExit(pytest.main([__file__, '-q', '-p', 'no:cacheprovider']))
