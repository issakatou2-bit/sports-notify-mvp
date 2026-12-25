"""YouTubeで公開された話題・分析・順位争いのショートを、X・Instagram・TikTok・Blueskyへ1回ずつ渡す（加藤さん 12/25）。

公開予約が多いので、作った時ではなく「公開された後」に動く。動画は作った実行の成果物をそのまま使う。
二重投稿は buffer_daily の台帳（送る前に予約を書く）で防ぐ。既に台帳にある媒体へは送り直さない。
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import urllib.parse

import asset_sns
import buffer_daily as bd

ROOT = Path(__file__).resolve().parents[1]
# 本人の了承の後に公開された物だけ。前の分はさかのぼって出さない。
START = datetime(2026, 12, 25, 8, tzinfo=timezone.utc)
FRESH = timedelta(hours=36)     # これより古い物は、止まっていた後でもまとめて出さない
PER_RUN = 2                     # 1回（1時間ごと）に渡す本数。続けて並ばないように
VIDEO = 'collespo_national_topic.mp4'
# 記録の枠: (元のワークフロー, 成果物, 動画の名前, 1行目の言い方, 競技)
KINDS = {
    'mlb_market_topic': ('mlb_market_topics.yml', 'mlb-market-topic-verification', VIDEO, 'MLBの話題', 'mlb'),
    'soccer_analysis_topic': ('soccer_national_topics.yml', 'national-topic-verification', VIDEO, '欧州サッカーを数字で', 'soccer'),
    'soccer_national_topic': ('soccer_national_topics.yml', 'national-topic-verification', VIDEO, 'サッカーの話題', 'soccer'),
    'soccer_club_topic': ('soccer_club_topics.yml', 'club-topic-verification', VIDEO, '日本人選手のいるクラブ', 'soccer'),
    'soccer_race': ('soccer_race.yml', 'soccer-race', 'collespo_morning_soccer_race.mp4', '欧州サッカー 順位争い', 'soccer'),
}


def due(records, deliveries, services, now):
    """公開から FRESH 以内で、まだどこかの媒体へ渡していない物。古い順。"""
    rows = []
    for kind in KINDS:
        for key, record in (records.get(kind) or {}).items():
            at = bd.instant(record.get('publish_at') or record['published_at'])
            if at < START or not timedelta(minutes=5) <= now - at <= FRESH or record.get('privacy', 'public') != 'public':
                continue
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}', record.get('video_id', '')):
                raise ValueError('Malformed YouTube ID for ' + key)
            day = at.astimezone(bd.JST).date().isoformat()
            name = 'topic_' + re.sub(r'[^A-Za-z0-9_-]', '-', kind + '-' + key)
            left = [s for s in (*services, 'bluesky') if day + ':' + name + ':' + s not in deliveries]
            if left:
                rows.append(dict(kind=kind, name=name, day=day, record=record, services=left, at=at))
    return sorted(rows, key=lambda r: r['at'])


def source_run(row):
    """動画を記録した時刻に動いていた、main の実行。"""
    stamp = bd.instant(row['record']['published_at'])
    span = '..'.join(t.strftime('%Y-%m-%dT%H:%M:%SZ') for t in (stamp - timedelta(hours=6), stamp))
    found = bd.github('/actions/workflows/' + KINDS[row['kind']][0] + '/runs?'
                      + urllib.parse.urlencode(dict(branch='main', status='completed', per_page=50, created=span)))['workflow_runs']
    runs = [r for r in found if r['head_branch'] == 'main'
            and bd.instant(r['created_at']) <= stamp <= bd.instant(r['updated_at'])]
    if len(runs) != 1:
        raise ValueError('動画を作った実行を1つに決められません（%d件）' % len(runs))
    return runs[0]


def fetch_video(run, row, out):
    _, artifact, filename, _, _ = KINDS[row['kind']]
    kept = [a for a in bd.github('/actions/runs/' + str(run['id']) + '/artifacts?per_page=100')['artifacts']
            if a['name'] == artifact and not a['expired']]
    if len(kept) != 1 or kept[0]['size_in_bytes'] > bd.MAX_BYTES:
        raise ValueError('動画の入った成果物がありません')
    digest = bd.extract_video(bd.github('/actions/artifacts/' + str(kept[0]['id']) + '/zip', raw=True), out, filename)
    seconds = bd.verify_media(out)
    expected = row['record'].get('duration_seconds')
    if expected and abs(expected - seconds) > 1.5:
        raise ValueError(f'記録の長さ{expected}秒と動画の長さ{seconds}秒が違います')
    return digest


def register(row):
    workflow, artifact, filename, word, sport = KINDS[row['kind']]
    bd.SOURCES[row['name']] = (row['kind'], artifact, filename, workflow)
    bd.KIND_WORDS[row['name']] = dict(short=word, long=word, lead='くわしい数字は動画で紹介しています', cut='\x00', sport=sport)


def texts_of(row, snippet):
    register(row)
    # 「順位争い#Shorts」のように空白なしで付いた題もあるので、ここで落とす。
    title = re.sub(r'\s*#Shorts\b', '', snippet['title'], flags=re.I).strip()
    record = dict(row['record'], title=title, description=snippet.get('description', ''))
    return {s: bd.caption('twitter' if s == 'bluesky' else s, row['day'], record, row['name']) for s in row['services']}


def deliver(row, ledger, publish):
    try:
        snippet = bd.verify_youtube(row['record'])
    except bd.VideoNotPublic as exc:
        print('[info] まだ公開されていません（次の回で見直します）: ' + row['name'] + ' ' + exc.reason)
        return []
    texts = texts_of(row, snippet)
    run = source_run(row)
    folder = Path('build/topic-sns')
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / (row['name'] + '.mp4')
    digest = fetch_video(run, row, video)
    print(json.dumps(dict(name=row['name'], run=run['id'], video_id=row['record']['video_id'], texts=texts), ensure_ascii=False, indent=1))
    if not publish:
        return []
    url = bd.host_video(run, row['day'], video, digest, row['name'])
    metadata = dict(source_run=run['id'], youtube_id=row['record']['video_id'], sha256=digest, media_url=url,
                    checked_at=datetime.now(timezone.utc).isoformat())
    failed = []
    for service in row['services']:
        key = row['day'] + ':' + row['name'] + ':' + service
        try:
            if service == 'bluesky':
                post = asset_sns.bsky_record(texts[service], snippet['title'], row['record']['video_id'],
                                             datetime.now(timezone.utc), 'コレスポの' + KINDS[row['kind']][3] + 'の動画です。')
                asset_sns.bsky_once(ledger, key, post, metadata)
                print('bluesky sent')
            else:
                post = bd.submit_once(ledger, key, bd.create_payload(service, texts[service], url), metadata)
                print(service, post['status'], post.get('externalLink'))
        except Exception as exc:
            print('[error] ' + key + ': ' + type(exc).__name__ + ' ' + str(exc)[:160])
            failed.append(key)
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--count', help='渡す物の数だけを、このファイル（GITHUB_OUTPUT）へ書く')
    args = parser.parse_args()
    ledger = bd.Ledger()
    records = json.loads((ROOT/'data/published_videos.json').read_text(encoding='utf-8'))
    rows = due(records, ledger.data['deliveries'], bd.selected_services(os.environ.get('BUFFER_CHANNELS')), datetime.now(timezone.utc))
    print('[info] SNSへ渡す話題のショート: %d本 %s' % (len(rows), '、'.join(r['record']['title'] for r in rows)))
    if args.count:
        with open(args.count, 'a', encoding='utf-8') as out:
            out.write('count=%d\n' % len(rows))
        return
    failed = []
    for row in rows[:PER_RUN]:
        try:
            failed += deliver(row, ledger, args.publish)
        except Exception as exc:
            print('[error] ' + row['name'] + ': ' + type(exc).__name__ + ' ' + str(exc)[:160])
            failed.append(row['name'])
    if failed:
        raise SystemExit('SNSへ渡せなかった物があります: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
