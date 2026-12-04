"""連載の対象名と成功番号。通信・描画の依存を持たない共通表。"""
import json
from pathlib import Path

TITLE = '日本人選手の来季'


def targets(root=Path('data')):
    kana = json.loads((root/'player_kana.json').read_text(encoding='utf-8'))['names']
    season = json.loads((root/'season_topics.json').read_text(encoding='utf-8'))['topics']
    candidates = json.loads((root/'offseason_players.json').read_text(encoding='utf-8'))['players']
    roster = json.loads((root/'roster_snapshot.json').read_text(encoding='utf-8'))['players']
    result = {roster[str(r['player_id'])]['name']: r['jp'] for r in season
              if r.get('jp') and str(r.get('player_id')) in roster}
    for row in candidates:
        if not kana.get(row['name_en']):
            raise ValueError('連載対象の名前がplayer_kanaにありません')
        result[row['name_en']] = kana[row['name_en']]
    # 12/4 今季の話題にいる日本人選手（菊池・吉田・今井・佐々木・千賀・西田）が辞書に無く、連載が落ちた。
    # 話題の表の日本語名で補う（辞書に名前があればそちらを優先）。
    return result, {**{en: name for en, name in result.items()}, **{k: v for k, v in kana.items() if v}}


def number(state):
    return 1 + max((r.get('series_number', 0) for r in state.get('topics', {}).values()), default=0)
