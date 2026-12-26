"""サイト刷新の段階0（12/17）：中身の無いページを検索に出さない・終わった注目カードを出さない。"""
import pathlib
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import generate_archive_pages as archive  # noqa: E402
import generate_soccer_page as soccer_page  # noqa: E402

GAME = {"is_notable": True, "matchup": "ドジャース vs パドレス", "start_time_jst": "09/12 11:10"}


def test_empty_day_is_noindex_and_left_out_of_sitemap():
    empty = archive.render_day_page("2026-12-17", {"games": []}, "2026-12-16", None, videos={})
    full = archive.render_day_page("2026-09-11", {"games": [GAME]}, None, "2026-09-12", videos={})
    assert '<meta name="robots" content="noindex,follow" />' in empty
    assert 'noindex' not in full
    assert archive.is_thin_day({"games": []}) and not archive.is_thin_day({"games": [GAME]})
    # 動画へのリンクだけの日も出さない（12/26、本文141字のページが検索に出ていた）。
    assert archive.is_thin_day({"games": []}, [{"video_id": "x"}])

    sitemap = archive.render_sitemap([("2026-12-17", None), ("2026-09-11", None)], thin={"2026-12-17"})
    assert "archive/2026-09-11.html" in sitemap
    assert "archive/2026-12-17.html" not in sitemap
    assert "https://collespo.com/terms.html" in sitemap


def test_soccer_page_drops_highlights_that_already_kicked_off(monkeypatch):
    preview = {"competitions": [{"code": "PL", "name_jp": "プレミアリーグ", "highlights": [
        {"home": "Arsenal FC", "away": "Chelsea FC", "utc": "2026-08-22T11:30:00Z", "score": 9, "reasons": ["昨季上位同士"]},
        {"home": "Liverpool FC", "away": "Everton FC", "utc": "2026-12-20T15:00:00Z", "score": 5, "reasons": ["ダービー"]},
        {"home": "Leeds United FC", "away": "Fulham FC", "utc": "", "score": 4},
    ]}]}

    monkeypatch.setattr(soccer_page.soccer_preview, "is_stale", lambda c: False)
    now = datetime(2026, 12, 17, 14, 0, tzinfo=timezone.utc)
    out = soccer_page.highlights_section(preview, now=now)
    assert "ダービー" in out
    assert "昨季上位同士" not in out
    assert soccer_page.highlights_section(preview, now=datetime(2027, 1, 1, tzinfo=timezone.utc)) == ""


if __name__ == '__main__':
    import pytest
    raise SystemExit(pytest.main([__file__, '-q', '-p', 'no:cacheprovider']))
