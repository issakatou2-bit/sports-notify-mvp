"""Publish the successful daily MLB Short to the three owned Buffer channels.

The source artifact is kept in a GitHub release. A separate Git branch stores a
durable reservation BEFORE each Buffer mutation. An uncertain response must be
reconciled, never blindly retried. No LLM calls or paid storage are required.
"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from buffer_api import graphql
import content_hashtags as ht

REPO = 'issakatou2-bit/sports-notify-mvp'
API = 'https://api.github.com/repos/' + REPO
STATE_BRANCH = 'codex/buffer-state'
STATE_PATH = 'data/buffer_delivery.json'
JST = timezone(timedelta(hours=9))
CHANNELS = {'twitter': '6aa114c5cd8b9c702c36144a',
            'instagram': '6aa1debacd8b9c702c3cc4db',
            'tiktok': '6aa11393cd8b9c702c360d01'}
ORG = '6aa11108acee3b0c72033754'
MAX_BYTES = 80 * 1024 * 1024

# GitHub が一時的に不調なだけの応答。404・401・403・422 などは
# やり直しても変わらないので、すぐ呼び出し元へ返す。
RETRY_STATUSES = (500, 502, 503, 504)
RETRY_DELAYS = (2, 5, 10)

# A post Buffer is still processing is not a post that failed.
#
# TikTok's video ingest routinely outruns the six minutes this runner waits,
# so 'sending' was painting one red run every single day while the Reel and
# the tweet were already live. A watchdog that cries wolf daily stops being
# read. Only a refused post, or one still unsettled long after both scheduled
# reconciles have had their turn, is an actual problem.
FAILED_STATES = ('error', 'rejected', 'failed')
STUCK_AFTER_HOURS = 12


def instant(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('Timestamp has no timezone')
    return stamp


def handed_over_at(entry):
    """When Buffer took this post. None when the ledger cannot say."""
    for field in ('reserved_at', 'checked_at'):
        value = entry.get(field)
        if not value:
            continue
        try:
            return instant(value)
        except (ValueError, AttributeError, TypeError):
            continue
    return None


def still_settling(entry, now=None):
    """True while Buffer may yet deliver this post without our help."""
    state = entry.get('state')
    if state == 'sent' or state in FAILED_STATES:
        return False
    started = handed_over_at(entry)
    if started is None:
        return False  # Cannot tell how long it has been waiting; do not excuse it.
    now = now or datetime.now(timezone.utc)
    return now - started < timedelta(hours=STUCK_AFTER_HOURS)


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        follow = super().redirect_request(req, fp, code, msg, headers, newurl)
        if urllib.parse.urlparse(newurl).hostname != urllib.parse.urlparse(req.full_url).hostname:
            follow.remove_header('Authorization')
        return follow


def github(path, method='GET', body=None, raw=False):
    url = API + path
    req = urllib.request.Request(url, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json',
                 'User-Agent': 'Collespo/1.0'})
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            with urllib.request.build_opener(SafeRedirect).open(req, timeout=60) as response:
                content = response.read(MAX_BYTES + 1)
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt >= len(RETRY_DELAYS):
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt >= len(RETRY_DELAYS):
                raise
        time.sleep(RETRY_DELAYS[attempt])
    if len(content) > MAX_BYTES:
        raise ValueError('GitHub response exceeds allowed size')
    return content if raw else json.loads(content) if content else {}


class Ledger:
    def __init__(self):
        try:
            github('/git/ref/heads/' + STATE_BRANCH)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            sha = github('/git/ref/heads/main')['object']['sha']
            github('/git/refs', 'POST', {'ref': 'refs/heads/' + STATE_BRANCH, 'sha': sha})
        try:
            result = github('/contents/' + STATE_PATH + '?ref=' + STATE_BRANCH)
            self.sha = result['sha']
            self.data = json.loads(base64.b64decode(result['content']))
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            self.sha, self.data = None, {'version': 1, 'deliveries': {}}

    def save(self):
        body = {'message': 'Record Buffer delivery state', 'branch': STATE_BRANCH,
                'content': base64.b64encode(json.dumps(self.data, ensure_ascii=False, indent=2).encode()).decode()}
        if self.sha:
            body['sha'] = self.sha
        self.sha = github('/contents/' + STATE_PATH, 'PUT', body)['content']['sha']

    def set(self, key, value):
        self.data['deliveries'][key] = value
        self.save()
        from publication_writer import mirror_buffer
        mirror_buffer(key, value, github, STATE_BRANCH)


# 既定の枠。これまでどおり「明日の注目試合」。
DEFAULT_KIND = 'daily'

# 枠ごとの、どこから取るか。
#
# (記録の鍵, 成果物の名前, その中のファイル名, 元のワークフロー)
#
# 夕方の4本は既に `collespo-social-shorts` へまとめて保存されていて
# （morning_recap.yml が build/social_shorts/${mode}.mp4 にコピーする）、
# published_videos.json も同梱されている。**繋ぐだけで投げられる。**
SOURCES = {
    'soccer_national': ('soccer_national', 'collespo-national-social', 'collespo_national.mp4',
                        'soccer_national.yml'),
    # サッカー3枠（12/17 本人了承）。どれも専用の成果物に mp4 と記録だけを入れて保存する。
    # 得点速報は1実行で複数の試合を作るので、成果物名に実行ID、ファイル名に試合IDが入る。
    'daily_soccer': ('daily_soccer', 'collespo-soccer-social', 'collespo_short.mp4',
                     'soccer_daily.yml'),
    'soccer_results': ('soccer_results', 'collespo-soccer-results-social',
                       'collespo_soccer_results.mp4', 'soccer_results.yml'),
    'soccer_goal_short': ('soccer_goal_short', 'collespo-goal-social-{run}',
                          '{match}/collespo_soccer_results.mp4', 'soccer_goal_short.yml'),
    'daily': ('daily', 'collespo-video', 'collespo_short.mp4',
              'daily_notify.yml'),
    'morning': ('morning', 'collespo-social-shorts', 'players.mp4',
                'morning_recap.yml'),
    'morning_voices': ('morning_voices', 'collespo-social-shorts',
                       'voices.mp4', 'morning_recap.yml'),
    'morning_press': ('morning_press', 'collespo-social-shorts',
                      'press.mp4', 'morning_recap.yml'),
    'morning_postseason': ('morning_postseason', 'collespo-social-shorts',
                           'postseason.mp4', 'morning_recap.yml'),
}


# 試合ごとに1本できる枠。記録の鍵が「日付:試合ID」で、この全体を版（edition）として扱う。
# 台帳の鍵は「日付:試合ID:枠:媒体」になり、同じ日の別の試合と重ならない。
PER_MATCH = ('soccer_goal_short',)
# 得点速報を1日（記録の日付）に送る上限。
# 日本人の得点は週末に1日2〜4試合重なる。毎回送ると、同じ日の
# 今夜の注目カード・昨日の結果と合わせて1日に5本以上になり、
# 見る人の画面が速報で埋まる。YouTube には全部出ているので、SNS は
# 新しい順に2本だけにする（古い速報ほど、夕方に出す意味が薄い）。
GOAL_SHORT_DAILY_CAP = 2
# 日付をまたいで補完しない枠。「明日」「今夜」の予告は、その日が始まったら出さない。
NO_CARRYOVER = ('daily', 'daily_soccer')
# 記録の日付が、動画を作った日より何日前か。結果は前日の試合なので記録は前日の日付になる。
RECORD_DAY_SHIFT = {'soccer_results': 1}
MATCH_EDITION = re.compile(r'\d{4}-\d{2}-\d{2}:\d+')


def record_day(kind: str, day: str) -> str:
    """実行した日（台帳・文面の日付）から、published_videos.json の鍵を出す。"""
    shift = RECORD_DAY_SHIFT.get(kind, 0)
    if not shift:
        return day
    return (datetime.fromisoformat(day) - timedelta(days=shift)).date().isoformat()


def source_of(kind: str):
    if kind not in SOURCES:
        raise ValueError('Unknown kind: ' + str(kind))
    return SOURCES[kind]


class MissingVideoRecord(ValueError):
    pass


class FuturePublication(ValueError):
    """YouTube の公開予約がまだ先。at に予約の時刻（UTC）。"""

    def __init__(self, at):
        super().__init__('YouTube publication is still in the future')
        self.at = at


# 予約の時刻ちょうどは YouTube 側の切り替えが間に合わないことがあるので、少し後に見る。
PUBLICATION_MARGIN = 90


def wait_for_publication(at, minutes, now):
    """予約の時刻まで待つ秒数。待ってよい長さ（分）を超える・待つ必要が無いなら None。

    今夜の欧州サッカーは 19:10 ごろ作り終わり、公開は 19:30 の予約。
    作り終わった合図で配信を起こすと、まだ公開前で投げられない。
    19:47 の定時は数時間遅れて日付をまたぎ、12/17・12/18 は送られなかった。
    """
    if not minutes:
        return None
    wait = (at - now).total_seconds() + PUBLICATION_MARGIN
    if wait <= 0 or wait > minutes * 60:
        return None
    return wait


def verified_ps_skip(run, kind):
    """A missing record alone is an error; require this run's explicit PS skip."""
    if kind != 'daily':return None
    artifacts=github('/actions/runs/'+str(run['id'])+'/artifacts')['artifacts']
    matches=[a for a in artifacts if a['name']=='collespo-video' and not a['expired']]
    if len(matches)!=1 or matches[0]['size_in_bytes']>2*1024*1024:return None
    raw=github('/actions/artifacts/'+str(matches[0]['id'])+'/zip',raw=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if any(n.endswith('.mp4') for n in names):return None
        markers=[n for n in names if n.rsplit('/',1)[-1]=='ps_forecast_status.json']
        if len(markers)!=1 or z.getinfo(markers[0]).file_size>4096:return None
        marker=json.loads(z.read(markers[0]))
    if marker.get('state')!='skipped' or not marker.get('reason'):return None
    return marker['reason']


def eligible_editions(now, kind, late_edition=False):
    """Only delayed evening backfill may cross midnight, before 12:00 JST.

    Tomorrow's forecast is never carried over after its target day begins.
    Ordinary/manual publication retains the current-edition-only safeguard.
    """
    local = now.astimezone(JST)
    days = [local.date().isoformat()]
    if late_edition and kind not in NO_CARRYOVER and local.hour < 12:
        days.append((local.date() - timedelta(days=1)).isoformat())
    return days


def select_record(run, records, now, kind=DEFAULT_KIND, late_edition=False, edition=None):
    key, _, _, wf = source_of(kind)
    if run.get('head_branch') != 'main' or run.get('path') != '.github/workflows/' + wf:
        raise ValueError('Source must be ' + wf)
    # 夕方の4本は1回の実行で4枠を作る。1枠（10/8 は 20:00 の PS がアップロードで失敗）が
    # 落ちると実行全体が failure になり、出来ていた 17:00〜18:00 の3本まで SNS に出なかった。
    # 夕方の枠は、その枠の動画が「この実行で作られた」ことを下で確かめたうえで、failure の実行も使う。
    # 19:00 の日次（daily）は1本だけの実行なので、従来どおり成功した実行だけ。
    allowed = ('success',) if kind == 'daily' else ('success', 'failure')
    if run.get('conclusion') not in allowed or run.get('event') not in ('workflow_dispatch', 'schedule', 'workflow_run'):
        raise ValueError('Source workflow did not finish successfully')
    if run.get('repository', {}).get('full_name') != REPO:
        raise ValueError('Unexpected source repository')
    created = instant(run['created_at'])
    if kind in PER_MATCH:
        # 1回の実行が複数の試合を作る。どの試合かは版（日付:試合ID）で指す。
        if not edition or not MATCH_EDITION.fullmatch(edition):
            raise ValueError('A match edition (date:id) is required for ' + kind)
        day = edition
        stale = edition.split(':', 1)[0] not in eligible_editions(now, kind, late_edition)
        lookup = edition
    else:
        day = created.astimezone(JST).date().isoformat()
        stale = day not in eligible_editions(now, kind, late_edition)
        lookup = record_day(kind, day)
    if stale:
        raise ValueError('Stale source: only the current JST edition may be posted')
    record = records.get(key, {}).get(lookup)
    if not record:
        raise MissingVideoRecord('No matching YouTube record for ' + key)
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', record.get('video_id', '')):
        raise ValueError('Malformed YouTube record for ' + key)
    if not created <= instant(record['published_at']) <= instant(run['updated_at']):
        raise ValueError('Video record was not produced during this workflow run')
    at = instant(record.get('publish_at') or record['published_at'])
    if at > now:
        raise FuturePublication(at)
    return day, record


def run_for_record(runs, day, record, kind=DEFAULT_KIND):
    """その日の実行のうち、この枠の動画を作った実行（記録の時刻が実行の間にあるもの）。

    最後に成功した実行だけを見ると、後から別の枠だけを作り直した実行を拾い、
    先の実行で作った枠を「この実行の動画ではない」として出せなくなる（10/8）。
    """
    allowed = ('success',) if kind == 'daily' else ('success', 'failure')
    try:
        at = instant(record['published_at'])
    except Exception:                                    # noqa: BLE001
        return None
    for run in runs:
        try:
            # 試合ごとの枠は版が「日付:試合ID」なので日付では絞らない（時刻の範囲で足りる）。
            if kind not in PER_MATCH and \
                    instant(run['created_at']).astimezone(JST).date().isoformat() != day:
                continue
            if run.get('conclusion') in allowed and instant(run['created_at']) <= at <= instant(run['updated_at']):
                return run
        except Exception:                                # noqa: BLE001
            continue
    return None


def day_runs(workflow: str, tries: int = 3):
    """終わった実行の一覧（成功・失敗とも）。取れなければ None。"""
    for attempt in range(tries):
        try:
            return github('/actions/workflows/' + workflow
                          + '/runs?branch=main&status=completed&per_page=20')['workflow_runs']
        except Exception as e:                           # noqa: BLE001
            print('[warn] %s の実行一覧を取れません（%d回目）: %s'
                  % (workflow, attempt + 1, e), file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    return None


def latest_run(workflow: str, day: str, tries: int = 3):
    """その日に成功した、その枠の実行。無ければ None。

    **取れなかったことを黙らない。**10/5の19:00、17:00〜18:00の3枠が公開済みで
    未送信だったのに「いま投げられる枠はありません」で終わった（同じ材料で
    あとから計算すると4枠が出る）。一覧の取得の失敗を None と区別できず、
    そのまま見送っていたと見ている。少し待って取り直し、だめなら理由を出す。
    """
    runs = None
    for attempt in range(tries):
        try:
            runs = github('/actions/workflows/' + workflow
                          + '/runs?branch=main&status=success&per_page=10'
                          )['workflow_runs']
            break
        except Exception as e:                           # noqa: BLE001
            print('[warn] %s の実行一覧を取れません（%d回目）: %s'
                  % (workflow, attempt + 1, e), file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    if runs is None:
        return None
    for run in runs:
        try:
            when = instant(run['created_at']).astimezone(JST).date()
        except Exception:                                # noqa: BLE001
            continue
        if when.isoformat() == day:
            return run
    return None


def match_candidates(kind, recs, deliveries, services, now, late_edition):
    """試合ごとの枠のうち、いま送ってよい版。[(版, 記録)]

    1日あたり GOAL_SHORT_DAILY_CAP 本まで。台帳に1媒体でも入った版は「その日の枠を
    使った」と数える（途中まで送った版は、残りの媒体を続けて送る）。
    まだ何も送っていない版は、公開が新しい順に、残りの枠の数だけ。
    """
    days = eligible_editions(now, kind, late_edition)
    started, fresh = {}, {}
    for edition, rec in recs.items():
        if not MATCH_EDITION.fullmatch(edition) or not isinstance(rec, dict):
            continue
        day = edition.split(':', 1)[0]
        if day not in days:
            continue
        try:
            published = instant(rec['published_at'])
        except Exception:                                # noqa: BLE001
            continue
        sent = [deliveries.get(edition + ':' + kind + ':' + s) for s in services]
        if any(sent):
            started.setdefault(day, []).append((edition, rec, all(sent)))
        else:
            fresh.setdefault(day, []).append((published, edition, rec))
    out = []
    for day in days:
        used = started.get(day, [])
        out += [(edition, rec) for edition, rec, complete in sorted(used) if not complete]
        room = max(0, GOAL_SHORT_DAILY_CAP - len(used))
        newest = sorted(fresh.get(day, []), key=lambda row: row[0], reverse=True)[:room]
        out += [(edition, rec) for _, edition, rec in newest]
    return out


def due(services, late_edition=False) -> list:
    """いま投げられる枠。**公開済みで、まだ投げていないものだけ。**

    なぜ要るのか:
      夕方の4本は15時台に作られ、公開は17:00〜20:00の予約になる。
      作った時点では「公開は未来」なので投げられない。
      19:47のcron（いまは照合だけをしている枠）で追いつく。

    返すのは [(枠, 実行ID)]。実行IDは成果物を取るために要る。
    """
    try:
        records = json.loads(Path('data/published_videos.json')
                             .read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return []
    ledger = Ledger()
    now = datetime.now(timezone.utc)
    out = []
    runs = {}
    for kind, (key, _artifact, _name, wf) in sorted(SOURCES.items()):
        if kind == 'soccer_national' and os.environ.get('COLLESPO_SOCCER_NATIONAL', 'off') != 'on':
            continue
        if kind in PER_MATCH:
            found = match_candidates(kind, records.get(key) or {},
                                     ledger.data['deliveries'], services, now, late_edition)
        else:
            found = [(day, (records.get(key) or {}).get(record_day(kind, day)))
                     for day in eligible_editions(now, kind, late_edition)]
        for day, rec in found:
            if not rec or not rec.get('video_id'):
                continue
            try:
                when = instant(rec.get('publish_at') or rec['published_at'])
            except Exception:                            # noqa: BLE001
                continue
            if when > now:
                continue             # まだ公開されていない
            if kind not in PER_MATCH and all(
                    ledger.data['deliveries'].get(day + ':' + kind + ':' + s)
                    for s in services):
                continue             # sent/処理中とも二重投入しない
            if wf not in runs:
                runs[wf] = day_runs(wf)
            run = run_for_record(runs[wf] or [], day, rec, kind)
            if run:
                out.append((kind, run['id'], day) if kind in PER_MATCH else (kind, run['id']))
            else:
                print('[warn] %s %s は公開済み・未送信だが、元の実行が見つかりません'
                      % (day, kind), file=sys.stderr)
    return out


class VideoNotPublic(ValueError):
    """公開を確認できない動画。SNS配信は見送る。"""

    def __init__(self, reason):
        # asset_sns等の既存の呼び手にも従来の例外を渡す。
        super().__init__('YouTube video is not public')
        self.reason = reason


def verify_youtube(record):
    query = urllib.parse.urlencode({'part': 'status,snippet', 'id': record['video_id'],
                                   'key': os.environ['YOUTUBE_API_KEY']})
    try:
        with urllib.request.urlopen('https://www.googleapis.com/youtube/v3/videos?' + query, timeout=20) as response:
            items = json.load(response).get('items', [])
    except Exception:
        raise RuntimeError('Unable to verify YouTube publication') from None
    if not items:
        raise VideoNotPublic('公開情報で見えません（非公開・予約中・削除）')
    if items[0]['snippet']['channelId'] != 'UCpZ_j8X8uOex5VvKwwTJj3Q':
        raise ValueError('YouTube video belongs to a different channel')
    status = items[0]['status']
    privacy = status.get('privacyStatus')
    if privacy in ('private', 'unlisted'):
        raise VideoNotPublic('予約中' if status.get('publishAt') else '非公開（' + privacy + '）')
    if privacy != 'public':
        raise ValueError('Unknown YouTube privacy status')
    return items[0]['snippet']


def extract_video(archive, destination, wanted='collespo_short.mp4'):
    """成果物から1本だけ取り出す。**動画だけを見て、名前で選ぶ。**

    夕方の4本は `collespo-social-shorts` に4本まとめて入っていて
    （players.mp4 / voices.mp4 / press.mp4 / postseason.mp4）、
    サムネイル（short.png）や記録（published_videos.json）も同梱される。

    **「知らない名前があれば止める」にしていたら、short.png で
    9/19と9/20の2日続けて落ちた。**成果物の中身は枠を足すたびに
    変わるので、許す名前を並べる形は脆い。取り出すのは .mp4 だけで、
    それ以外は見ない。ここは自分のワークフローが作った成果物なので、
    外から知らないファイルが入ってくる経路は無い。

    `wanted` に合う .mp4 がちょうど1つでなければ止める（同名が2つ
    あればどちらか分からず、0なら枠を間違えている）。
    """
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        hits = [e for e in source.infolist()
                if e.filename.lower().endswith('.mp4')
                and (e.filename == wanted or e.filename.endswith('/' + wanted))]
        if len(hits) != 1:
            raise ValueError('Expected exactly one %s in the artifact'
                             % wanted)
        entry = hits[0]
        if entry.file_size > MAX_BYTES or entry.file_size < 1000:
            raise ValueError('Invalid video size')
        # No archive path is used for extraction.
        with source.open(entry) as video:
            data = video.read(MAX_BYTES + 1)
        if len(data) != entry.file_size:
            raise ValueError('Incomplete video')
        destination.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def verify_media(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams',
                             '-of', 'json', str(path)], capture_output=True, text=True, check=True)
    media = json.loads(result.stdout)
    duration = float(media['format']['duration'])
    videos = [s for s in media['streams'] if s['codec_type'] == 'video']
    audios = [s for s in media['streams'] if s['codec_type'] == 'audio']
    if not 5 <= duration <= 140 or not videos or not audios:
        raise ValueError('Require a 5–140 second video with audio for all three platforms')
    video = videos[0]
    if video['codec_name'] != 'h264' or audios[0]['codec_name'] != 'aac':
        raise ValueError('Require H.264 and AAC')
    if abs(video['width'] / video['height'] - 9 / 16) > 0.02:
        raise ValueError('Require a vertical 9:16 video')
    return round(duration, 2)


def host_video(run, day, path, digest, kind=DEFAULT_KIND):
    source_of(kind)
    slug = day.replace(':', '-')          # 「日付:試合ID」の版は、タグ・ファイル名にコロンを使えない
    tag = 'social-' + kind + '-' + slug
    try:
        release = github('/releases/tags/' + tag)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        try:
            release = github('/releases', 'POST', {
                # This release hosts media, not source code. Older source commits
                # can require workflows:write to tag when workflows changed since.
                # Use the maintained branch, keeping media provenance below and in
                # the delivery ledger; never broaden the publishing token's scope.
                'tag_name': tag, 'target_commitish': 'main',
                'name': day + ' ' + words(kind)['long'] + '・配信用動画',
                'body': 'コレスポの自動生成動画。YouTubeでの公開を確認後、SNS配信に利用します。\n元の実行: ' + run['html_url'] + '\n動画生成元SHA: ' + run['head_sha'] + '\n動画SHA256: ' + digest,
                'make_latest': 'false'})
        except urllib.error.HTTPError as exc:
            # A 500 may have hidden a release that GitHub did create. The
            # retry then reports 422 already_exists; use the existing one.
            if exc.code != 422:
                raise
            release = github('/releases/tags/' + tag)
    name = 'collespo-' + kind + '-' + slug + '.mp4'
    asset = next((a for a in release['assets'] if a['name'] == name), None)
    if asset:
        if asset.get('digest') != 'sha256:' + digest:
            raise ValueError('Existing release video differs; refusing to replace it')
        return asset['browser_download_url']
    req = urllib.request.Request('https://uploads.github.com/repos/' + REPO + '/releases/' +
        str(release['id']) + '/assets?name=' + name, data=path.read_bytes(),
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                 'Content-Type': 'video/mp4', 'User-Agent': 'Collespo/1.0'})
    with urllib.request.urlopen(req, timeout=120) as response:
        asset = json.load(response)
    if asset.get('digest') != 'sha256:' + digest:
        raise ValueError('Uploaded media digest mismatch')
    return asset['browser_download_url']


# 枠ごとの言い方。**1行目でその回が何なのかを言い切る。**
#
# 明日の注目試合の文面だけが埋め込まれていて、他の枠を投げられなかった。
# 同じ文で全部を出すと「明日の注目試合」が7本並ぶことになり、
# どれが何の回か分からなくなる。
#
# short … Xの1行目（文字数が厳しいので短く）
# long  … Instagram / TikTokの1行目
# lead  … 何を見られるかの一言
# cut   … 題からここより後ろを落とす（枠の名前が二重に出るため）
# sport … ハッシュタグを選ぶときの競技
#
# 一言は**ふつうの文**で終える。「キックオフ前に、見どころを。」のような
# 体言止めを並べると、読点のあとに句点が来る形が続いて読みにくい。
KIND_WORDS = {
    'soccer_national': {'short': '日本代表', 'long': '日本代表の親善試合',
                        'lead': '対戦予定と結果を保存した資料で紹介します',
                        'cut': '\x00', 'sport': 'soccer'},
    'daily': {'short': '明日のMLB', 'long': '明日の注目試合',
              'lead': '先発と見どころを、試合の前に確かめられます',
              'cut': '｜明日の注目試合', 'sport': 'mlb'},
    'morning': {'short': '今日の日本人選手', 'long': '日本人選手の成績',
                'lead': '誰がどれだけ動いたかが、成績の順に並びます',
                'cut': '｜', 'sport': 'mlb'},
    'morning_press': {'short': '現地の報道', 'long': '現地の報道',
                      'lead': '現地の記者と見出しが伝えていることを訳しました',
                      'cut': '｜', 'sport': 'mlb'},
    'morning_voices': {'short': '現地の反応', 'long': 'ファンのコメント欄',
                       'lead': '現地のファンの声をそのまま訳しました',
                       'cut': '｜', 'sport': 'mlb'},
    'morning_postseason': {'short': '進出争い', 'long': 'ポストシーズン進出争い',
                           'lead': 'マジックと、いまの並びを追いました',
                           'cut': '｜', 'sport': 'mlb'},
    'daily_soccer': {'short': '今夜の欧州サッカー', 'long': '今夜の注目カード',
                     'lead': 'キックオフ前に見どころを確かめられます',
                     'cut': '｜', 'sport': 'soccer'},
    'soccer_results': {'short': '欧州サッカーの結果', 'long': '欧州サッカーの結果',
                       'lead': '試合の結果と、日本人選手の出場や得点をまとめました',
                       'cut': '\x00', 'sport': 'soccer'},
    'soccer_goal_short': {'short': '日本人選手の得点・アシスト', 'long': '日本人選手の得点・アシスト速報',
                          'lead': '終わった試合の得点とアシストを、結果とあわせて確かめられます',
                          'cut': '\x00', 'sport': 'soccer'},
    'soccer_race': {'short': '欧州サッカー 順位争い',
                    'long': '欧州サッカー 順位争い',
                    'lead': '圏内と圏外の境目がどうなっているかを見ます',
                    'cut': '｜', 'sport': 'soccer'},
}


def words(kind: str, record=None) -> dict:
    result = dict(KIND_WORDS.get(kind) or KIND_WORDS[DEFAULT_KIND])
    if kind == 'morning_postseason':
        from race_words import ps_label
        # Use the verified video's edition, not today's possibly newer JSON.
        # The generator includes ps_label in the published title.
        title = (record or {}).get('title', '')
        if '組み合わせ確定' in title or '出場12球団決定' in title:
            result.update(short='PS対戦表・日程', long='ポストシーズンの組み合わせと開幕日程',
                          lead='どの球団と戦うか、初戦は日本時間の何時かをまとめました')
            if '確認中' in title:
                result['lead'] = '出場球団が決まりました。組み合わせと時刻は公式日程で確認中です'
            return result
        if '進出' in title and '確定状況' in title:
            result.update(short='PS進出状況', long='地区優勝・PS進出の確定状況',
                          lead='現在の順位と確定状況を確認します')
            return result
        if ps_label({}) in title:
            return result
        result.update(short=ps_label({'phase': 'postseason'}),
                      long=ps_label({'phase': 'postseason'}),
                      lead='各シリーズの勝敗と、勝ち上がりの状況を確認します')
        if 'ポストシーズン' not in title:
            result['lead'] = '公開動画で最新の状況を確認できます'
    return result


def first_game_reason(description):
    """Reuse one published reason from game 1, never a promotional footer.

    This is selection, not new reporting. A title alone cannot establish that
    a team is in a must-win game or a player will return from an injury.
    """
    in_game = False
    for line in (description or '').splitlines():
        line = line.strip()
        if re.match(r'^1\.\s+\d{2}/\d{2}\s+\d{2}:\d{2}\s+', line):
            in_game = True
            continue
        if in_game:
            if not line or not line.startswith('・'):
                break
            fact = line[1:].strip()
            if fact and len(fact) <= 72 and not re.search(r'https?://|#|[<>]', fact):
                return fact if fact.endswith(('。', '！', '？', '!', '?')) else fact + '。'
    return ''


def headline_game_reason(title, description):
    """Only reuse a reason from a game that explicitly matches the headline.

    The highlighted game is not necessarily game 1. Match registered subjects
    in the published text, without inferring rosters or inventing context.
    """
    subjects = [aliases for _, aliases in ht.entities()
                if any(ht.present(alias, title) for alias in aliases)]
    if not subjects:
        return ''
    blocks = re.split(r'(?m)^(?=\d+\.\s+\d{2}/\d{2}\s+\d{2}:\d{2}\s+)', description or '')
    matches = []
    for block in blocks:
        lines = block.splitlines()
        if not lines or not re.match(r'^\d+\.\s+\d{2}/\d{2}\s+\d{2}:\d{2}\s+', lines[0]):
            continue
        game = [lines[0]]
        for line in lines[1:]:
            if not line.strip().startswith('・'):
                break
            game.append(line.strip())
        text = '\n'.join(game)
        score = sum(any(ht.present(alias, text) for alias in aliases) for aliases in subjects)
        if score:
            reason = first_game_reason(re.sub(r'^\d+\.', '1.', text))
            if reason:
                matches.append((score, reason))
    if not matches:
        return ''
    best = max(score for score, _ in matches)
    reasons = {reason for score, reason in matches if score == best}
    return next(iter(reasons)) if len(reasons) == 1 else ''


def friendly_lead(title):
    # Only add grammar around facts already stated, preserving uncertainty.
    match = re.fullmatch(r'(.+?)\s+先発予定', title)
    if match:
        return match[1] + 'が先発予定です。'
    match = re.fullmatch(r'(.+?)\s+(\d+連勝中)', title)
    if match:
        return match[1] + 'は' + match[2] + 'です。'
    return title if title.endswith(('。', '！', '？', '!', '?')) else title + '。'


def caption(service, day, record, kind=DEFAULT_KIND):
    w = words(kind, record)
    import video_titles
    source_title = record['title'] if w['sport'] == 'soccer' else video_titles.team_city_text(record['title'])
    title = ht.strip_tags(source_title.split(w['cut'])[0].replace('【MLB】', '').replace('【欧州サッカー】', '').strip())
    if kind == DEFAULT_KIND:
        title = re.split(r'｜\d{1,2}/\d{1,2}の注目試合', title)[0].strip()
    lead = friendly_lead(title) if kind == DEFAULT_KIND else title
    reason = headline_game_reason(title, record.get('description', '')) if kind == DEFAULT_KIND else ''
    if record.get('program_version'):
        lead = record['social_summary']
        reason = ''
        w = dict(w, short='PS試合予告' if kind == DEFAULT_KIND else 'PSカード・情勢',
                 long='PS試合予告' if kind == DEFAULT_KIND else 'PSカード・情勢',
                 lead='日本時間の日程とシリーズの状況を動画で紹介します')
    details = [lead] + ([reason] if reason and reason != lead else [])
    youtube = 'https://www.youtube.com/watch?v=' + record['video_id']
    stamp = day[5:10].replace('-', '/')
    if service == 'twitter':
        # Retain the topic and links. Drop optional whole sentences, never half a fact.
        for summary in dict.fromkeys(('\n'.join(details), lead)):
            for note in (w['lead'] + '。\n', ''):
                tags = ht.select(summary, service, sport=w['sport'])
                body = f'{stamp}更新｜{w["short"]}\n{summary}\n\n{note}{youtube}\nhttps://collespo.com/'
                text = body + '\n' + ht.display(tags)
                while x_weight(text) > 280 and tags:
                    tags.pop()
                    text = body + ('\n' + ht.display(tags) if tags else '')
                if x_weight(text) <= 280:
                    return text
        raise ValueError('X caption exceeds 280 weighted characters')
    summary = '\n'.join(details)
    tags = ht.select(summary, service, sport=w['sport'])
    import ui_voice_queue
    voice = 'VOICEVOX:ずんだもん / VOICEVOX:四国めたん'
    if any(line.strip().removeprefix('音声: ') == ui_voice_queue.UI_CREDIT
           for line in record.get('description', '').splitlines()):
        voice = ui_voice_queue.UI_CREDIT
    import offseason_public
    if offseason_public.social_kind(kind):
        voice = offseason_public.description_voice(record.get('description', ''))
    return (f'{stamp}更新｜{w["long"]}\n{summary}\n\n' + w['lead'] + '。\n'
            '動画・記事はこちら：collespo.com\nYouTube：' + youtube +
            '\n\n音声：' + voice + '\n' + ht.display(tags))


def x_weight(text):
    return sum(1 if ord(c) <= 0x10ff or 0x2000 <= ord(c) <= 0x200d or
               0x2010 <= ord(c) <= 0x201f or 0x2032 <= ord(c) <= 0x2037 else 2
               for c in re.sub(r'https?://[^\s]+', 'x' * 23, text))


def selected_services(value):
    services = tuple(dict.fromkeys(s.strip() for s in (value or ','.join(CHANNELS)).split(',')))
    if not services or any(s not in CHANNELS for s in services):
        raise ValueError('BUFFER_CHANNELS must name only twitter, instagram or tiktok')
    return services


class RecentPostsUnavailable(RuntimeError):
    """照合を取得できない。投稿失敗や空の一覧とは区別する。"""


def recent_posts(channel):
    posts, cursor = [], None
    for _ in range(5):
        after = ', after: ' + json.dumps(cursor) if cursor else ''
        query = ('{ posts(first: 100' + after + ', input: { organizationId: ' +
            json.dumps(ORG) + ', filter: {channelIds:[' + json.dumps(channel) +
            ']}, sort:[{field:createdAt,direction:desc}]}) { edges {node {id text status externalLink}} pageInfo {hasNextPage endCursor} } }')
        for attempt in range(2):
            try:
                result = graphql(query)['posts']
                # 欠けた応答も、空の一覧として扱わず再照合する。
                nodes = [edge['node'] for edge in result['edges']]
                for node in nodes:
                    for field in ('id', 'text', 'status'):
                        node[field]
                page = result['pageInfo']
                page['hasNextPage']; page['endCursor']
                break
            except Exception:
                # 例外本文・応答・URLには秘密が含まれうるので出さない。
                if attempt:
                    print('::warning::Bufferの投稿照合を2回取得できませんでした。記録を保持し、次回照合へ引き継ぎます')
                    raise RecentPostsUnavailable('Buffer recent_posts unavailable') from None
                print('::warning::Bufferの投稿照合を再試行します（1回）')
                time.sleep(1)
        posts.extend(e['node'] for e in result['edges'])
        if not result['pageInfo']['hasNextPage']:
            return posts
        cursor = result['pageInfo']['endCursor']
    print('::warning::Bufferの投稿一覧が照合上限を超えました。記録を保持します')
    raise RecentPostsUnavailable('Buffer recent_posts pagination limit')


def create_payload(service, text, media_url):
    payload = {'channelId': CHANNELS[service], 'text': text, 'schedulingType': 'automatic',
               'mode': 'shareNow', 'assets': [{'video': {'url': media_url,
                           'metadata': {'thumbnailOffset': 2000}}}],
               'needsApproval': False, 'aiAssisted': True}
    if service == 'instagram':
        payload['metadata'] = {'instagram': {'type': 'reel', 'shouldShareToFeed': True, 'isAiGenerated': True}}
    elif service == 'tiktok':
        payload['metadata'] = {'tiktok': {'isAiGenerated': True}}
    return payload


def matched_post(posts, entry):
    """失敗IDより一意の実投稿を優先する。本文・媒体は変えず再投稿もしない。"""
    import unicodedata
    def normalized(text):
        return ' '.join(unicodedata.normalize('NFKC', text or '').split())
    text = normalized(entry.get('text'))
    same = [p for p in posts if text and normalized(p.get('text')) == text]
    sent = {p['id']: p for p in same if p.get('status') == 'sent' and p.get('externalLink')}
    if not sent:
        # Xが受けた投稿をBufferが写し直すと、リンクはt.coに変わり画像分が増える（10/29の実例）。
        def linkless(value):
            return re.sub(r'\s+', '', re.sub(r'https?://\S+', '', unicodedata.normalize('NFKC', value or '')))
        wanted = linkless(entry.get('text'))
        sent = {p['id']: p for p in posts
                if wanted and p.get('status') == 'sent' and p.get('externalLink')
                and 'https://t.co/' in (p.get('text') or '') and linkless(p.get('text')) == wanted}
    if len(sent) > 1:
        raise RuntimeError('Buffer本文が一致する実投稿が複数あります。再送せず確認してください')
    if sent:
        return next(iter(sent.values()))
    exact = [p for p in posts if p['id'] == entry.get('post_id')]
    if exact:
        return exact[0]
    same = {p['id']: p for p in same}
    if len(same) > 1:
        raise RuntimeError('Buffer本文が一致する候補が複数あります。再送せず確認してください')
    return next(iter(same.values()), None)


def delivery_update(entry, post):
    result = dict(entry, state=post['status'], post_id=post['id'],
                  external_link=post.get('externalLink'), checked_at=datetime.now(timezone.utc).isoformat())
    if entry.get('post_id') and entry['post_id'] != post['id']:
        result['previous_post_ids'] = sorted(set(entry.get('previous_post_ids', [])) | {entry['post_id']})
        result['confirmation'] = 'unique_sent_post_with_same_text'
    return result


def reconcile():
    """Refresh saved deliveries without creating media or posts, even after midnight."""
    ledger = Ledger()
    pending_services = {key.rsplit(':', 1)[-1] for key, entry in ledger.data['deliveries'].items()
                        if entry.get('state') != 'sent'}
    posts_by_channel = {}
    for service, channel in CHANNELS.items():
        if service not in pending_services:
            continue
        try:
            posts_by_channel[service] = recent_posts(channel)
        except RecentPostsUnavailable:
            continue
    if not posts_by_channel:
        if not pending_services:
            print('No pending deliveries; no Buffer request needed')
        return
    unresolved, settling = [], []
    for key, entry in list(ledger.data['deliveries'].items()):
        service = key.rsplit(':', 1)[-1]
        if entry.get('state') == 'sent' or service not in posts_by_channel:
            continue
        post = matched_post(posts_by_channel[service], entry)
        if post:
            ledger.set(key, delivery_update(entry, post))
        row = ledger.data['deliveries'][key]
        print(key, row.get('state'), row.get('external_link'))
        if row.get('state') in ('sent', 'gave_up'):
            continue
        # Buffer が error と返して2日たったものは、もう出ない。毎回の実行を赤くし続けると、
        # 新しい失敗が見えなくなる（10/7 の Instagram 1件で 10/8〜10/10 の実行がすべて赤だった）。
        # 12/4 rejected（11/8 の6件）は手動のやり直し（RETRY_REJECTED）用に7日まで残し、その後は打ち切る。
        days = {'error': 2, 'rejected': 7}.get(row.get('state'))
        if days and key[:10] < (datetime.now(JST) - timedelta(days=days)).date().isoformat():
            ledger.set(key, {**row, 'state': 'gave_up', 'checked_at': datetime.now(timezone.utc).isoformat()})
            print(f'::warning::Buffer が失敗のまま{days}日たったので打ち切ります: ' + key)
            continue
        (settling if still_settling(row) else unresolved).append(key)
    if settling:
        print('Buffer is still processing, which is not a failure: ' + ', '.join(settling))
    if unresolved:
        raise SystemExit('Still unconfirmed: ' + ', '.join(unresolved))


def submit_once(ledger, key, payload, metadata, retry_rejected=False):
    old = ledger.data['deliveries'].get(key)
    posts = recent_posts(payload['channelId'])
    post = matched_post(posts, dict(old or {}, text=payload['text']))
    if post:
        ledger.set(key, delivery_update({**(old or {}), **metadata, 'text': payload['text']}, post))
        return post
    if old and not (old['state'] == 'rejected' and retry_rejected):
        raise RuntimeError('Existing reservation requires inspection; will not resend: ' + key)
    entry = {**metadata, 'state': 'reserved', 'text': payload['text'],
             'reserved_at': datetime.now(timezone.utc).isoformat()}
    ledger.set(key, entry)  # Must be durable before any external post mutation.
    result = graphql('mutation($input: CreatePostInput!) { createPost(input:$input) { '
        '__typename ... on PostActionSuccess { post { id status text externalLink } } '
        '... on MutationError { message } } }', {'input': payload})['createPost']
    if result.get('__typename') != 'PostActionSuccess':
        ledger.set(key, {**entry, 'state': 'rejected', 'message': result.get('message', 'Rejected')})
        raise RuntimeError('Buffer rejected post: ' + result.get('message', 'unknown'))
    post = result['post']
    ledger.set(key, {**entry, 'state': post['status'], 'post_id': post['id'],
                     'external_link': post.get('externalLink')})
    return post


def refresh_deliveries(ledger, day, kind, services):
    """照合不能の媒体を保留し、他媒体の確認と保存は続ける。"""
    unavailable = set()
    for _ in range(12):
        pending = False
        for service in services:
            key = day + ':' + kind + ':' + service
            entry = ledger.data['deliveries'].get(key, {})
            if not entry.get('post_id') or entry.get('state') == 'sent' or service in unavailable:
                continue
            try:
                posts = recent_posts(CHANNELS[service])
            except RecentPostsUnavailable:
                unavailable.add(service)
                continue
            post = matched_post(posts, entry)
            if post:
                if entry.get('state') != post['status'] or entry.get('external_link') != post.get('externalLink'):
                    ledger.set(key, delivery_update(entry, post))
                print(service, post['status'], post.get('externalLink'))
                pending |= post['status'] not in ('sent', 'error')
        if not pending:
            break
        time.sleep(30)
    return unavailable


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-run', type=int)
    # どの枠を投げるか。既定はこれまでどおり「明日の注目試合」。
    parser.add_argument('--kind', default=DEFAULT_KIND,
                        choices=sorted(SOURCES),
                        help='投げる枠（既定 daily）')
    parser.add_argument('--edition', help='試合ごとの枠の版（日付:試合ID）。--list-due が出す')
    parser.add_argument('--reconcile', action='store_true')
    parser.add_argument('--list-due', action='store_true',
                        help='いま投げられる枠と実行IDを1行ずつ出す')
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--retry-rejected', action='store_true')
    parser.add_argument('--late-edition', action='store_true',
                        help='遅延した夕方枠だけ03:00 JSTまで前日版を補完（daily対象外）')
    parser.add_argument('--wait-public', type=int, default=0, metavar='MINUTES',
                        help='公開の予約がこの分数以内なら、その時刻まで待ってから投げる')
    parser.add_argument('--skip-if-unpublished', action='store_true',
                        help='元の実行が動画を公開していない日（見送り・保留）は何もせず終わる')
    args = parser.parse_args()
    if args.kind == 'soccer_national' and os.environ.get('COLLESPO_SOCCER_NATIONAL', 'off') != 'on':
        print('日本代表のSNS公開も既定offです')
        return
    if args.list_due:
        # 投げられる枠を1行ずつ。ワークフローがこれを読んで回す。
        rows = due(selected_services(os.environ.get('BUFFER_CHANNELS')), args.late_edition)
        for row in rows:
            print('\t'.join(str(x) for x in row))
        if not rows:
            print('[info] いま投げられる枠はありません', file=sys.stderr)
        return
    if args.reconcile:
        reconcile()
        return
    if not args.source_run:
        parser.error('--source-run is required for validation or publication')
    services = selected_services(os.environ.get('BUFFER_CHANNELS'))
    run = github('/actions/runs/' + str(args.source_run))
    records = json.loads(Path('data/published_videos.json').read_text(encoding='utf-8'))
    def pick():
        return select_record(run, records, datetime.now(timezone.utc), args.kind,
                             args.late_edition, args.edition)
    try:
        try:
            day, record = pick()
        except FuturePublication as exc:
            wait = wait_for_publication(exc.at, args.wait_public, datetime.now(timezone.utc))
            if wait is None:
                raise
            print('[info] 公開の予約まで %d 秒待ってから投げます（%s）' % (wait, args.kind))
            time.sleep(wait)
            day, record = pick()
    except MissingVideoRecord:
        if args.skip_if_unpublished:
            print('[info] 元の実行はこの枠の動画を公開していません（見送り・保留の日）。SNS には投げません')
            return
        reason=verified_ps_skip(run,args.kind)
        if not reason:raise
        print('[info] Source PS program explicitly skipped; no SNS post: '+reason)
        return
    _key, _artifact, _file, _wf = source_of(args.kind)
    # 予約の時刻を待った回は、YouTube 側の切り替えの遅れを少しだけ待つ（2回まで見直す）。
    tries = 3 if args.wait_public else 1
    try:
        for attempt in range(tries):
            try:
                snippet = verify_youtube(record)
                break
            except VideoNotPublic:
                if attempt + 1 >= tries:
                    raise
                time.sleep(60)
    except VideoNotPublic as exc:
        message = f'{day} / {args.kind} / {record["video_id"]}: 飛ばした（{exc.reason}）'
        print('[skip] ' + message)
        summary = os.environ.get('GITHUB_STEP_SUMMARY')
        if summary:
            with open(summary, 'a', encoding='utf-8') as report:
                report.write('\n- ' + message + '\n')
        return
    record = {**record, 'title': snippet['title'], 'description': snippet.get('description', '')}
    available = graphql('{channels(input:{organizationId:' + json.dumps(ORG) + '}){id name service}}')['channels']
    for service in services:
        channel = CHANNELS[service]
        if not any(c['id'] == channel and c['service'] == service and c['name'] == ('collespo' if service == 'tiktok' else 'collespo_jp') for c in available):
            raise ValueError('Owned channel is missing: ' + service)
    artifacts = github('/actions/runs/' + str(args.source_run) + '/artifacts')['artifacts']
    selected = [a for a in artifacts
                if a['name'] == _artifact.replace('{run}', str(args.source_run))
                and not a['expired']]
    if len(selected) != 1 or selected[0]['size_in_bytes'] > MAX_BYTES:
        raise ValueError('Expected one unexpired source video artifact')
    artifact = github('/actions/artifacts/' + str(selected[0]['id']) + '/zip', raw=True)
    output = Path('build/buffer'); output.mkdir(parents=True, exist_ok=True)
    video = output / 'collespo_short.mp4'
    wanted = _file.replace('{match}', day.split(':', 1)[-1]) if args.kind in PER_MATCH else _file
    digest = extract_video(artifact, video, wanted)
    duration = verify_media(video)
    texts = {service: caption(service, day, record, args.kind)
             for service in services}
    print(json.dumps({'edition': day, 'source_run': args.source_run, 'video_id': record['video_id'],
                      'duration': duration, 'sha256': digest, 'captions': texts}, ensure_ascii=False))
    if not args.publish:
        print('Validation only: no releases, reservations or posts created')
        return
    ledger = Ledger()
    url = host_video(run, day, video, digest, args.kind)
    failed = False
    unavailable = set()
    for service in services:
        key = day + ':' + args.kind + ':' + service
        try:
            post = submit_once(ledger, key, create_payload(service, texts[service], url),
                {'source_run': args.source_run, 'youtube_id': record['video_id'], 'sha256': digest,
                 'media_url': url, 'checked_at': datetime.now(timezone.utc).isoformat()}, args.retry_rejected)
            print(service, json.dumps(post, ensure_ascii=False))
        except RecentPostsUnavailable:
            unavailable.add(service)
            print('::warning::' + service + ': 照合不能のため新規送信を保留します（二重投稿防止）')
        except Exception as exc:
            print(service, 'Delivery did not complete:', type(exc).__name__, str(exc)[:300])
            failed = True
    # 夕方の枠は Bluesky にも出す（YouTube へのリンクの投稿。動画カードつき）。
    # 10/8 本人「各チャネル、出せる数は出せる限り出したい」。19:00 の日次は daily_notify が出しているので除く。
    # 同じ投稿を二度作らない仕組み（asset_sns.bsky_once）をそのまま使う。
    # 今夜の欧州サッカー（daily_soccer）は soccer_daily が自分で Bluesky に出している。
    if args.kind not in ('daily', 'daily_soccer') and os.environ.get('BLUESKY_APP_PASSWORD'):
        try:
            import asset_sns
            words = KIND_WORDS.get(args.kind, {})
            bpost = asset_sns.bsky_record(caption('twitter', day, record, args.kind), record['title'],
                                          record['video_id'], datetime.now(timezone.utc),
                                          description='コレスポの' + (words.get('long') or 'ショート') + 'です。')
            receipt = asset_sns.bsky_once(ledger, day + ':' + args.kind + ':bluesky', bpost,
                                          {'source_run': args.source_run, 'youtube_id': record['video_id']})
            print('bluesky', json.dumps(receipt, ensure_ascii=False))
        except Exception as exc:                         # noqa: BLE001
            # Bluesky が落ちても、ほかの媒体の結果は変えない
            print('bluesky', 'Delivery did not complete:', type(exc).__name__, str(exc)[:300])
    # Give platforms time to process the uploaded video. This is a runner, not an interactive wait.
    unavailable.update(refresh_deliveries(ledger, day, args.kind,
                                         [s for s in services if s not in unavailable]))
    rows = {s: ledger.data['deliveries'].get(
        day + ':' + args.kind + ':' + s, {}) for s in services}
    statuses = {s: row.get('state') for s, row in rows.items()}
    pending = [s for s, row in rows.items() if row.get('state') != 'sent']
    waiting = [s for s in pending if still_settling(rows[s])]
    stuck = [s for s in pending if s not in waiting and
             (s not in unavailable or rows[s].get('state') in FAILED_STATES)]
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as report:
            report.write('## Bufferへの動画配信\n\n' + day + ' / YouTube: https://youtu.be/' + record['video_id'] + '\n\n')
            for service in services:
                row = rows.get(service, {})
                report.write(f'- {service}: {row.get("state", "未投入")} {row.get("external_link") or ""}\n')
            if unavailable:
                report.write('\n' + '・'.join(sorted(unavailable)) + ' は照合の取得に失敗しました。保存済みの状態を保持し、次回へ引き継ぎます。\n')
            if waiting:
                report.write('\n' + '・'.join(waiting) + ' はBufferがまだ処理中です。'
                             '**失敗ではありません。**19:47と23:47の照合で確定します。\n')
            report.write('\n`sent`はBufferの配信結果です。公開範囲と画面・音声は各SNSでも確認してください。未確定の再実行では二重投稿しません。\n')
    if failed or stuck:
        raise SystemExit('Some deliveries did not go through: ' + json.dumps(statuses))
    if waiting:
        print('Handed over; Buffer is still processing: ' + json.dumps(statuses))


if __name__ == '__main__':
    main()
