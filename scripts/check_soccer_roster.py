#!/usr/bin/env python3
"""サッカーの日本人選手の名簿（JP_PLAYERS_SOCCER）が、いまの所属と合っているか。

名簿は手で書いた物で、自動では増えない。抜けた選手は、得点しても速報にも結果にも出ない
（中村敬斗は 2026年9月2日にリヨンへ移ったが、12月25日まで名簿に無く、11月29日の得点を拾えなかった）。

ESPN の選手登録から5大リーグの日本国籍の選手を全部拾い、今季のリーグ戦に出た選手が
名簿に無いか、クラブが違う時は終了コード1で知らせる。名簿は直さない（人が公式発表を見てから直す）。
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import notability_engine as ne
import soccer_player_identity as identity

API = 'https://site.api.espn.com/apis/site/v2/sports/soccer/'
LEAGUES = ('eng.1', 'ger.1', 'esp.1', 'ita.1', 'fra.1')
# ESPN が国籍を日本と誤って登録している選手（ベルギー生まれ。2027-01-01 に確認）
NOT_JAPANESE = {'Malick Fofana'}


def get(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'collespo/1.0'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def appearances(athlete):
    categories = ((athlete.get('statistics') or {}).get('splits') or {}).get('categories') or []
    return max([int(s.get('value') or 0) for c in categories for s in c.get('stats', []) if s.get('name') == 'appearances'], default=0)


def japanese(league, fetch=get):
    """そのリーグの日本国籍の選手。"""
    teams = [t['team'] for t in fetch(f'{API}{league}/teams')['sports'][0]['leagues'][0]['teams']]
    with ThreadPoolExecutor(4) as pool:
        squads = list(pool.map(lambda t: fetch(f"{API}{league}/teams/{t['id']}/roster").get('athletes') or [], teams))
        empty = [t['displayName'] for t, squad in zip(teams, squads) if not squad]
        if empty or not teams:       # 一部だけ取り損ねた時に「抜けなし」と言わない
            raise ValueError(f"{league} の選手登録が取れていません: {'・'.join(empty) or 'クラブ0件'}")
        return [dict(name=a['displayName'], club=t['displayName'], games=appearances(a))
                for t, squad in zip(teams, squads) for a in squad if a.get('citizenship') == 'Japan' and a['displayName'] not in NOT_JAPANESE]


def compare(found, roster):
    """(直しが要る行, 知らせるだけの行)"""
    wrong, notes = [], []
    for one in found:
        first, last = one['name'].split()[0], ne.normalize_club(one['name'].split()[-1])
        same = [p for p in roster if ne.normalize_club(p['name_en'].split()[-1]) == last and identity.fold(ne.normalize_club(p['name_en'].split()[0])) == identity.fold(ne.normalize_club(first))]
        if not same:
            (wrong if one['games'] else notes).append(f"名簿に無い: {one['name']}（{one['club']}、今季{one['games']}試合）")
        elif same[0]['match'] not in ne.normalize_club(one['club']):
            wrong.append(f"所属が違う: {same[0]['name_jp']} 名簿は{same[0]['team_jp']}、いまは{one['club']}")
    return wrong, notes


def main():
    found = [row for league in LEAGUES for row in japanese(league)]
    print(f'5大リーグの日本国籍の選手 {len(found)}人（ESPN の選手登録）')
    if len(found) < 15:      # 普段は30人を超える。取り損ねた時に「問題なし」と言わない
        print('選手登録を取れていません')
        return 1
    wrong, notes = compare(found, ne.JP_PLAYERS_SOCCER)
    for line in wrong:
        print('★'+line)
    for line in notes:
        print('（出場なし）'+line)
    if not wrong:
        print('名簿は今の所属と合っています')
    return int(bool(wrong))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
