#!/usr/bin/env python3
"""
公開した動画が、実際どう見られたかを取ってくる。

なぜ要るのか:
  維持率も再生数も、これまで人が Studio の画面から書き写していた。
  毎回の作業になるうえ、変化に気づくのが見に行った時だけになる。

  数字が自動で残れば、「1枚目を変えた翌日に維持率が動いたか」を
  こちらが機械的に比べられる。改善したつもりのものが効いていないことに、
  その日のうちに気づける。

  Studioの画面と同じ値を、YouTube Analytics API から引く。

必要な権限:
  https://www.googleapis.com/auth/yt-analytics.readonly

  いまの認証(youtube.upload と youtube)には入っていない。
  追加したトークンを取り直す必要がある。手順は README にある。
  権限が無い場合は静かに飛ばす(他の処理を止めない)。

何を取るか:
  動画ごとに、再生数・平均視聴率・平均視聴秒数・高評価・登録者の増減。
  チャンネル全体の流入元（7日・28日）と視聴者の内訳（28日）。
  日付ごとに data/analytics.json へ積む。上書きせず足す。

出力: data/analytics.json

使い方:
  python3 scripts/fetch_analytics.py --days 28
"""

import argparse
import json
import os
import pathlib
import re
import sys
from datetime import date, datetime, timedelta, timezone

try:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    print("[warn] Google APIライブラリが無いためスキップします")
    sys.exit(0)

TOKEN_URI = "https://oauth2.googleapis.com/token"
JST = timezone(timedelta(hours=9))

# 取る指標。Studioの画面に出ているものと同じ。
METRICS = ("views,estimatedMinutesWatched,averageViewDuration,"
           "averageViewPercentage,likes,subscribersGained")

DAILY_METRICS = "views,estimatedMinutesWatched,subscribersGained,subscribersLost"


def channel_daily(yta, start, end, fetched_at):
    """1照会で期間を取り直す。計上遅れの欠測を翌日以降に埋める。

    day は YouTube Analytics の Pacific Time。空の応答はゼロにしない。
    """
    try:
        res = yta.reports().query(
            ids="channel==MINE", startDate=start.isoformat(),
            endDate=end.isoformat(), dimensions="day", metrics=DAILY_METRICS,
            sort="day", maxResults=500).execute()
    except Exception as exc:  # noqa: BLE001
        print(f"[info] 日別集計を取れません({type(exc).__name__})")
        _report("日別集計は未収録（既存の値は保持）。次回に期間を取り直します")
        return {}
    cols = [c["name"] for c in res.get("columnHeaders", [])]
    out = {}
    for row in res.get("rows", []):
        rec = dict(zip(cols, row))
        day = rec.pop("day", None)
        if day and start.isoformat() <= day <= end.isoformat():
            out[day] = {**rec, "fetched_at": fetched_at}
    return out


CONTENT_TYPES = ("shorts", "videoOnDemand", "liveStream", "unspecified")
CONTENT_TYPE_KEYS = {"SHORTS": "shorts", "VIDEO_ON_DEMAND": "videoOnDemand",
                     "LIVE_STREAM": "liveStream", "UNSPECIFIED": "unspecified"}


def registration_daily(yta, start, end, fetched_at):
    """日単位の照会。未収録・取得失敗はゼロにせず以前の値を保持する。"""
    out = {}
    day = start
    while day <= end:
        try:
            res = yta.reports().query(
                ids="channel==MINE", startDate=day.isoformat(),
                endDate=day.isoformat(), dimensions="creatorContentType",
                metrics="subscribersGained", maxResults=10).execute()
            cols = [c["name"] for c in res.get("columnHeaders", [])]
            values = {}
            for row in res.get("rows", []):
                rec = dict(zip(cols, row))
                raw_kind = rec.get("creatorContentType")
                kind = CONTENT_TYPE_KEYS.get(raw_kind, raw_kind)
                if kind not in CONTENT_TYPES:
                    raise ValueError("unknown creatorContentType")
                values[kind] = rec["subscribersGained"]
            if values:
                out[day.isoformat()] = {
                    "subscribersGainedByContentType": {k: values.get(k, 0) for k in CONTENT_TYPES},
                    "registration_fetched_at": fetched_at}
        except Exception as exc:  # noqa: BLE001
            print(f"[info] {day} の登録内訳は未収録({type(exc).__name__})")
        day += timedelta(days=1)
    return out


def engagement_daily(yta, start, end):
    out = {}
    for field, metrics, filters in (
            (None, "likes", None),
            ("subscribedViews", "views", "subscribedStatus==SUBSCRIBED")):
        try:
            kwargs = dict(ids="channel==MINE", startDate=start.isoformat(),
                          endDate=end.isoformat(), dimensions="day", metrics=metrics,
                          sort="day", maxResults=500)
            if filters:
                kwargs["filters"] = filters
            res = yta.reports().query(**kwargs).execute()
            cols = [c["name"] for c in res.get("columnHeaders", [])]
            for row in res.get("rows", []):
                rec = dict(zip(cols, row))
                day = rec.get("day")
                if day and start.isoformat() <= day <= end.isoformat():
                    out.setdefault(day, {})[field or metrics] = rec[metrics]
        except Exception as exc:  # noqa: BLE001
            print(f"[info] {field or metrics} は未収録({type(exc).__name__})")
    return out


def merge_daily(store, rows):
    """再取得した実値だけ更新。欠測で以前の観測値を消さない。"""
    daily = store.setdefault("daily", {})
    for day, rec in rows.items():
        daily[day] = {**daily.get(day, {}),
                      **{k: v for k, v in rec.items() if v is not None}}
    store["daily"] = {d: daily[d] for d in sorted(daily)[-120:]}
    store["daily_timezone"] = "America/Los_Angeles"


def breakdown_report(yta, start, end, dimensions, metrics, **options):
    """内訳1件の失敗や空欄を、別の内訳とは独立して記録する。"""
    try:
        response = yta.reports().query(
            ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
            dimensions=dimensions, metrics=metrics, **options,
        ).execute()
        values = response.get("rows") or []
        if not values:
            return {"status": "empty", "rows": []}

        columns = [header["name"] for header in response["columnHeaders"]]
        expected = f"{dimensions},{metrics}".split(",")
        if sorted(columns) != sorted(expected) or any(len(row) != len(columns) for row in values):
            raise ValueError("unexpected breakdown columns")
        return {"status": "ok", "rows": [dict(zip(columns, row)) for row in values]}
    except HttpError as exc:
        return {"status": "error", "reason": f"YouTube Analytics API HTTP {exc.resp.status}"}
    except (KeyError, TypeError, ValueError):
        return {"status": "error", "reason": "YouTube Analytics API の応答形式を確認できません"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": type(exc).__name__}


def audience_breakdowns(yta, end, fetched_at):
    """期間は米国太平洋時間の両端を含む。range は照会した期間。"""
    watch_metrics = "views,estimatedMinutesWatched"
    result = {
        "fetched_at": fetched_at,
        "timezone": "America/Los_Angeles",
        # https://developers.google.com/youtube/analytics/channel_reports#traffic-source
        "registration_source": {"status": "unavailable", "reason":
            "YouTube Analytics API は流入元と subscribersGained の組み合わせに未対応。"
            "YT_CHANNEL はチャンネルページでの動画再生。"},
        "impressions": {"status": "unavailable", "reason":
            "サムネイル表示回数・クリック率は既存の YouTube Analytics API のチャンネル照会では取得できません。"},
    }
    for length in (7, 28):
        start = end - timedelta(days=length - 1)
        result[f"last_{length}_days"] = {
            "range": [start.isoformat(), end.isoformat()],
            "traffic_source": breakdown_report(yta, start, end, "insightTrafficSourceType",
                                               watch_metrics),
        }

    start = end - timedelta(days=27)
    result["last_28_days"].update(
        subscribed_status=breakdown_report(yta, start, end, "subscribedStatus",
                                           "views,averageViewPercentage"),
        country=breakdown_report(yta, start, end, "country", watch_metrics,
                                 sort="-views", maxResults=10),
        device=breakdown_report(yta, start, end, "deviceType", watch_metrics),
        demographics=breakdown_report(yta, start, end, "ageGroup,gender", "viewerPercentage"),
    )
    return result


def save_snapshot(store, path):
    # 積み上げるが、際限なく増やさない。90件の保存日を残す。
    days = store["days"]
    store["days"] = {day: days[day] for day in sorted(days)[-90:]}
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")


def client(service: str, version: str):
    cid = os.environ.get("YOUTUBE_CLIENT_ID")
    secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    token = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    if not (cid and secret and token):
        print("[info] YouTube認証情報が未設定のためスキップします")
        return None
    # scopes は渡さない(渡すと invalid_scope になる。他と同じ)
    creds = Credentials(None, refresh_token=token, token_uri=TOKEN_URI,
                        client_id=cid, client_secret=secret)
    return build(service, version, credentials=creds, cache_discovery=False)


def load(path: str) -> dict:
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


# 崖と呼ぶ落ち込み。この幅より急に減った区間を「切られた場所」とする。
#
# 隣り合う2点の差で見ると見つからない。曲線は100点あるので、
# 1点は動画の1%(1秒未満)しかなく、6秒で6割落ちていても
# 1点あたりでは15%ずつにしか見えない。人はそんな刻みで
# 動画を切らない。区間で見る。
CLIFF_DROP = 0.30
CLIFF_WINDOW = 5   # 何点ぶんを1つの区間として見るか(動画の5%)

# 曲線を取る本数の上限。1本1リクエスト。
CURVE_TOP = 12


def by_slot(rows, titles, videos_path="data/published_videos.json",
            floor: int = 50):
    """枠ごとの、視聴継続と長さ。

    なぜ要るのか:
      1本ずつの表は102行あって、どの枠が良くて悪いのかが読めない。
      判断に使うのは枠の水準のほうで、そこが動いたかどうかが
      「変えたことが効いたか」の答えになる。

      長さも並べる。8/26の実測で、視聴継続の悪い順が長い順と
      ほぼ一致していた(最良の日本人選手が37秒50.6%、
      最悪の現地の報道が69秒16.4%)。上限55秒を入れたので、
      次からはここで下がっていくのが見えるはず。

    再生数の少ないものは混ぜない。1桁の動画は割合が跳ねる。
    """
    try:
        store = json.loads(
            pathlib.Path(videos_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    kind_of = {}
    for kind, by_day in store.items():
        if isinstance(by_day, dict):
            for rec in by_day.values():
                if isinstance(rec, dict) and rec.get("video_id"):
                    kind_of[rec["video_id"]] = kind

    buckets = {}
    for r in rows:
        k = kind_of.get(r.get("video"))
        pct = r.get("averageViewPercentage") or 0
        if not k or not pct or (r.get("views") or 0) < floor:
            continue
        # 動画そのものの長さ。平均秒 ÷ 割合 で出る。
        buckets.setdefault(k, []).append(
            (pct, (r.get("averageViewDuration") or 0) / (pct / 100),
             r.get("views") or 0))

    def med(xs):
        xs = sorted(xs)
        n = len(xs)
        return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

    out = [(k, len(v), med([x[0] for x in v]), med([x[1] for x in v]),
            med([x[2] for x in v])) for k, v in buckets.items()]
    out.sort(key=lambda x: -x[2])
    return out


def pick_for_curves(rows, videos_path="data/published_videos.json"):
    """どの動画の曲線を取るか。**枠ごとに1本ずつ**。

    以前は再生数の上位5本だけだった。それだと毎回、日本人選手と
    明日の注目試合しか当たらない。曲線がいちばん要るのは、
    その2つではなく、視聴継続が20%台で止まっている枠のほう。
    今日の1人(40回)やファンのコメント欄(115回)は、
    再生数で並べるかぎり永久に選ばれない。

    枠は published_videos.json から引く。題名から見分けると、
    書式を変えた日に静かに外れる(実際「【MLB】明日の注目試合」へ
    変えたとき、題の先頭だけを見ていた突き合わせが外れた)。

    枠ごとの最多再生を1本ずつ取り、余った枠で全体の上位を足す。
    """
    kind_of = {}
    try:
        store = json.loads(
            pathlib.Path(videos_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        store = {}
    for kind, by_day in store.items():
        if not isinstance(by_day, dict):
            continue
        for rec in by_day.values():
            if isinstance(rec, dict) and rec.get("video_id"):
                kind_of[rec["video_id"]] = kind

    picked, seen_kinds = [], set()
    for r in rows:                      # rows は再生数の多い順
        k = kind_of.get(r.get("video"))
        if k and k not in seen_kinds:
            seen_kinds.add(k)
            picked.append(r)
    for r in rows:                      # 枠が分からないものは後から
        if len(picked) >= CURVE_TOP:
            break
        if r not in picked:
            picked.append(r)
    return picked[:CURVE_TOP]


def traffic_by_day(yta, start, end) -> dict:
    """日ごとの流入元。**どこから配られているかの推移。**

    なぜ要るのか:
      9/15に、公開翌日の再生数（初動）が全枠そろって落ちているのが
      分かった。8/26-9/1は中央値177、9/2-8は52、9/9-14は20。
      本数は変えていない。視聴率と視聴秒はむしろ上がっている。

      **「配られていない」のか「配られているが見られていない」のか**で
      打つ手が正反対になるが、Shortsには表示回数の指標がStudioの画面に
      無い（通常動画にはある）。流入元別の視聴回数なら取れるので、
      Shortsフィードからの数が落ちているかを見る。

      ここが落ちていればフィードの問題。落ちていないのに再生が減って
      いれば、フィードには出ているが見られていないということになる。

    取れなければ空。ここで落ちても他の集計は続ける。
    """
    try:
        res = yta.reports().query(
            ids="channel==MINE",
            startDate=start.isoformat(), endDate=end.isoformat(),
            metrics="views,estimatedMinutesWatched",
            dimensions="day,insightTrafficSourceType",
            sort="day", maxResults=500,
        ).execute()
    except Exception as e:  # noqa: BLE001
        print("[info] 流入元を取れません(%s)" % type(e).__name__)
        return {}
    cols = [c.get("name") for c in res.get("columnHeaders") or []]
    out = {}
    for row in res.get("rows") or []:
        rec = dict(zip(cols, row))
        day = str(rec.get("day") or "")
        src = str(rec.get("insightTrafficSourceType") or "?")
        if day:
            out.setdefault(day, {})[src] = int(rec.get("views") or 0)
    return out


def retention_curve(yta, video_id: str, start, end) -> list:
    """
    その動画の、どこまで見られたか。[(位置0-1, 残っている割合), ...]

    平均維持率だけでは、なだらかに減ったのか1か所で切られたのかが
    分からない。実測では同じ枠の2本が、片方は6秒地点で6割落ち、
    もう片方は最後まで3割を保っていた。平均が19%と50%という差より、
    直すべき場所が違うことの方が大事になる。
    """
    try:
        r = yta.reports().query(
            ids="channel==MINE", startDate=start.isoformat(),
            endDate=end.isoformat(), metrics="audienceWatchRatio",
            dimensions="elapsedVideoTimeRatio",
            filters=f"video=={video_id}").execute()
    except HttpError:
        return []
    return [(row[0], row[1]) for row in (r.get("rows") or [])]


HOLD_DAYS, HOLD_VIEWS, HOLD_TOP = 21, 100, 90


def recent_ids(today, videos_path="data/published_videos.json", days=HOLD_DAYS) -> dict:
    """最近公開した動画の {番号: 枠}。最初の10秒の比べは、枠ごとの1本では足りない。"""
    try:
        store = json.loads(pathlib.Path(videos_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    since, out = (today - timedelta(days=days)).isoformat(), {}
    for kind, by_day in store.items():
        for rec in (by_day.values() if isinstance(by_day, dict) else ()):
            if isinstance(rec, dict) and rec.get("video_id") and str(rec.get("publish_at") or rec.get("published_at") or "")[:10] >= since:
                out[rec["video_id"]] = kind
    return out


def hold_at(curve: list, seconds: float):
    """3・10・20秒と、8割・終わりで残っていた割合(%)。曲線は100点あって重いので、残すのはこれだけ。"""
    if not curve or not seconds or seconds <= 0:
        return None
    near = lambda x: round(min(curve, key=lambda q: abs(q[0] - x))[1] * 100)
    out = {f"s{t}": near(t / seconds) for t in (3, 10, 20) if t < seconds}
    return {**out, "p80": near(.8), "end": near(.99), "seconds": round(seconds)}


def find_cliff(curve: list) -> tuple:
    """いちばん急に落ちた区間の終わりと、その落ち幅。無ければ (None, 最大幅)。"""
    worst, drop_at = 0.0, None
    for i in range(CLIFF_WINDOW, len(curve)):
        drop = curve[i - CLIFF_WINDOW][1] - curve[i][1]
        if drop > worst:
            worst, drop_at = drop, curve[i][0]
    return (drop_at, worst) if worst >= CLIFF_DROP else (None, worst)


def half_at(curve: list):
    """
    見ていた人が半分になる位置。0〜1。最後まで半分を保てば None。

    崖より先にこれを見る。崖が無くても、5%の時点で半分になっていれば
    そこが問題で、60%まで半分が残っていれば形としては良い。
    ループ再生で最初が1.0を超えるので、開始点を基準に測る。
    """
    if not curve:
        return None
    base = max(v for _, v in curve[:3]) or 1.0
    for pos, v in curve:
        if v <= base * 0.5:
            return pos
    return None


def _report(why: str) -> None:
    """取れなかった理由を実行ページに出す。

    このステップは continue-on-error なので、落ちても回は緑で終わる。
    理由はログの奥にしか残らず、実際 data/analytics.json は8/19で
    止まったまま2日気づかれなかった。何をすれば直るのかまで書く。
    """
    s = os.environ.get("GITHUB_STEP_SUMMARY")
    if not s:
        return
    with open(s, "a", encoding="utf-8") as f:
        f.write("\n## アナリティクスが取れませんでした\n\n")
        f.write("- %s\n" % why)


def known_video_ids():
    """Include daily and evergreen ledgers; deduplicate IDs across slots."""
    ids = set()
    for path in ("data/published_videos.json", "data/published_assets.json"):
        for group in load(path).values():
            if not isinstance(group, dict):
                continue
            for row in group.values():
                video = row.get("video_id") if isinstance(row, dict) else None
                if isinstance(video, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
                    ids.add(video)
    return sorted(ids)


def video_rows(yta, start, end, video_ids=()):
    """Supplement the top-200 report with explicitly requested ledger videos.

    Top-video reports are limited to 200 results. Filtered batches of 100
    known IDs also cover the low-view tail, without assuming that pagination
    extends that report's ranking limit. Missing activity is not a zero.
    """
    rows, seen = [], set()
    metrics = METRICS + ",engagedViews"

    def fetch(wanted=None):
        nonlocal metrics
        filters = {"filters": "video==" + ",".join(wanted)} if wanted else {}
        options = dict(ids="channel==MINE", startDate=start.isoformat(),
                       endDate=end.isoformat(), dimensions="video",
                       sort="-views", maxResults=200, **filters)
        try:
            res = yta.reports().query(metrics=metrics, **options).execute()
        except HttpError:
            if metrics == METRICS:
                raise
            metrics = METRICS
            print("[info] engagedViews は欠測。従来の指標で再取得します")
            res = yta.reports().query(metrics=metrics, **options).execute()
        batch = res.get("rows") or []
        if not batch:
            return
        cols = [h["name"] for h in res.get("columnHeaders", [])]
        if "video" not in cols:
            raise ValueError("Analytics response has no video column")
        for values in batch:
            if len(values) != len(cols):
                raise ValueError("Analytics row has incomplete columns")
            row = dict(zip(cols, values))
            if metrics == METRICS:
                row["engagedViews"] = None
            video = row["video"]
            if not video or video in seen:
                raise ValueError("Analytics pages contain missing or repeated video IDs")
            if wanted and video not in wanted:
                raise ValueError("Analytics returned a video outside the requested batch")
            seen.add(video)
            rows.append(row)
    fetch()
    missing = sorted(set(video_ids) - seen)
    for at in range(0, len(missing), 100):
        fetch(missing[at:at + 100])
    return sorted(rows, key=lambda row: (-(row.get("views") or 0), row["video"]))


def main() -> int:
    """外側で必ず受け止める。

    前は例外の種類ごとに受け口を足していたが、そのたびに隣が残った。
    HttpError だけ見ていたら RefreshError が抜け、それを足したら
    今度は client() の中の build() が try の外にいて抜けた。
    2回とも「回は緑、理由はどこにも出ない」で終わっている。

    受け口を1つにして、ここから先で何が起きても必ず書き出す。
    """
    try:
        return _run()
    except Exception as e:  # noqa: BLE001
        name, why = type(e).__name__, str(e)[:220]
        print(f"[warn] {name}: {why}", file=sys.stderr)
        _report(_diagnose(name, why))
        return 0


# エラーの言葉と、直し方の対応。
#
# 「RefreshError なら失効」とまとめて書いていたら、invalid_client
# (鍵そのものが違う)まで「トークンを取り直してください」と案内していた。
# 取り直しても直らないので、間違った案内は無いより悪い。
_CAUSES = (
    ("invalid_grant",
     "リフレッシュトークンが失効しています(invalid_grant)。"
     "手元で `python scripts/youtube_auth.py` を実行し、"
     "YOUTUBE_REFRESH_TOKEN を入れ替えてください"),
    ("invalid_client",
     "OAuthクライアントが見つかりません(invalid_client)。"
     "YOUTUBE_CLIENT_ID と YOUTUBE_CLIENT_SECRET が、いま Google Cloud に"
     "あるものと一致しているか確認してください"
     "(クライアントを作り直すと、古い値では通りません)"),
    ("invalid_scope",
     "スコープの指定が拒否されました(invalid_scope)。"
     "更新時に scopes を渡していないか確認してください"),
    ("accessNotConfigured",
     "Google Cloud で YouTube Analytics API が有効になっていません。"
     "console.cloud.google.com/apis/library/"
     "youtubeanalytics.googleapis.com で有効にしてください"),
    ("insufficientPermissions",
     "トークンに yt-analytics.readonly が入っていません。"
     "`python scripts/youtube_auth.py` で取り直してください"),
)


def _diagnose(name: str, why: str) -> str:
    """エラーの言葉から、何をすれば直るかを返す。分からなければそのまま。"""
    for key, fix in _CAUSES:
        if key in why:
            return fix
    return f"{name}: {why}"


def _run() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=28)
    ap.add_argument("--out", default="data/analytics.json")
    ap.add_argument("--curves", action="store_true", default=True,
                    help="再生数上位の離脱曲線も取る")
    ap.add_argument("--no-curves", dest="curves", action="store_false")
    args = ap.parse_args()

    yta = client("youtubeAnalytics", "v2")
    if yta is None:
        _report("YouTubeの認証情報(YOUTUBE_CLIENT_ID / CLIENT_SECRET / "
                "REFRESH_TOKEN)がこのジョブに渡っていません")
        return 0

    end = datetime.now(JST).date()
    start = end - timedelta(days=args.days)
    fetched_at = datetime.now(timezone.utc).isoformat()
    store = load(args.out)
    # 既存の曲線12回等は増やさず、日別は1回だけ。短期指定でも28日を補完。
    daily = channel_daily(yta, min(start, end - timedelta(days=28)), end, fetched_at)
    merge_daily(store, daily)
    extra = registration_daily(yta, min(start, end - timedelta(days=28)), end, fetched_at)
    merge_daily(store, extra)
    engagement = engagement_daily(yta, min(start, end - timedelta(days=28)), end)
    merge_daily(store, engagement)
    today = end.isoformat()
    # 計上遅れを避けるため、今回の日別集計が返した最新日を期間の末日にする。
    breakdown_end = date.fromisoformat(max(daily)) if daily else end
    snapshot = store.setdefault("days", {}).setdefault(today, {})
    snapshot["breakdowns"] = audience_breakdowns(yta, breakdown_end, fetched_at)
    # 動画別APIが失敗しても、日別集計と内訳は保存する。
    save_snapshot(store, args.out)
    try:
        known = known_video_ids()
        rows = video_rows(yta, start, end, known)
    except HttpError as e:
        if e.resp.status in (401, 403):
            # 403は2つの理由で返る。取り違えると、直っているトークンを
            # 何度も取り直すことになる(実際そうなった)ので、書き分ける。
            body = (getattr(e, "content", b"") or b"").decode("utf-8", "replace")
            if "accessNotConfigured" in body or "has not been used in project" in body:
                print("[info] Google Cloud で YouTube Analytics API が"
                      "有効になっていません。トークンは正しいので、"
                      "コンソールで有効にすれば通ります:")
                print("       https://console.cloud.google.com/apis/library/"
                      "youtubeanalytics.googleapis.com")
                _report("Google Cloud で YouTube Analytics API が"
                        "有効になっていません。"
                        "console.cloud.google.com/apis/library/"
                        "youtubeanalytics.googleapis.com で有効にしてください")
            else:
                print("[info] 分析の権限がありません。"
                      "yt-analytics.readonly を足したトークンが要ります "
                      "(README の手順を参照)")
                _report("トークンに yt-analytics.readonly が入っていません。"
                        "`python scripts/youtube_auth.py` で取り直して、"
                        "YOUTUBE_REFRESH_TOKEN を入れ替えてください")
            return 0
        print(f"[warn] 取得に失敗しました: {e}", file=sys.stderr)
        _report("取得に失敗しました: %s" % str(e)[:200])
        return 0

    if not rows:
        print("[info] 対象の動画がありません")
        return 0

    # 題名を添える。IDだけでは、どの枠の数字か読めない。
    titles = {}
    yt = client("youtube", "v3")
    if yt:
        # videos.list は1回50件まで。分析の全ページを取得するので、
        # 50で切ると51本目から題名が空になる——そして空になるのは
        # 再生数の少ない側、つまり調べたい側から先に消える。
        ids = [r["video"] for r in rows]
        for i in range(0, len(ids), 50):
            try:
                v = yt.videos().list(part="snippet,contentDetails",
                                     id=",".join(ids[i:i + 50])).execute()
                for it in v.get("items", []):
                    titles[it["id"]] = it["snippet"]["title"]
            except HttpError:
                pass

    # 曲線は枠ごとに1本ずつ。1本1リクエストなので全部は取らない。
    curves = {}
    if args.curves:
        for r in pick_for_curves(rows):
            c = retention_curve(yta, r["video"], start, end)
            if c:
                curves[r["video"]] = c

    holds, kinds = {}, recent_ids(end)
    if args.curves:
        for r in [r for r in rows if r.get("video") in kinds and r.get("views", 0) >= HOLD_VIEWS][:HOLD_TOP]:
            pct = r.get("averageViewPercentage") or 0
            h = hold_at(curves.get(r["video"]) or retention_curve(yta, r["video"], start, end),
                        r.get("averageViewDuration", 0) / pct * 100 if pct else 0)
            if h:
                holds[r["video"]] = {**h, "kind": kinds[r["video"]]}

    snapshot.update({
        "fetched_at": fetched_at,
        "timezone": "America/Los_Angeles",
        "range": [start.isoformat(), end.isoformat()],
        "coverage": {"known_video_count": len(known),
                     "returned_video_count": len(rows),
                     "missing_known_ids": sorted(set(known) - {r["video"] for r in rows}),
                     "note": "Missing rows are unavailable activity, not confirmed zero views."},
        "videos": [{**r, "title": titles.get(r.get("video"), ""),
                    **({"curve": curves[r["video"]]}
                       if r.get("video") in curves else {}),
                    **({"hold": holds[r["video"]]} if r.get("video") in holds else {})}
                   for r in rows],
        "sources": traffic_by_day(yta, start, end),
    })
    save_snapshot(store, args.out)

    print(f"[info] {len(rows)}本ぶんを取りました ({start} 〜 {end})")

    # 取れたことを実行ページに書く。
    #
    # このステップは continue-on-error なので、落ちても回は緑になる。
    # そのぶん、取れていないことに誰も気づけない。実際 data/analytics.json
    # は8/19の1回きりで、2日ぶん静かに欠けていた。数字を見ようとした
    # ときに初めて分かるのでは遅い。
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n## アナリティクス\n\n")
            f.write(f"- {end} の分を {len(rows)}本ぶん取りました\n")
            f.write(f"- 残っている日: {', '.join(sorted(store['days'])[-5:])}\n")
    print(f"\n{'維持率':>7s} {'再生':>6s} {'秒':>4s}  題名")
    for r in rows[:12]:
        print(f"{r.get('averageViewPercentage', 0):6.1f}% "
              f"{int(r.get('views', 0)):6d} "
              f"{int(r.get('averageViewDuration', 0)):4d}  "
              f"{titles.get(r.get('video'), r.get('video'))[:46]}")

    if curves:
        print("\n--- どこで切られたか ---")
        for r in rows[:CURVE_TOP]:
            c = curves.get(r.get("video"))
            if not c:
                continue
            at, drop = find_cliff(c)
            h = half_at(c)
            name = titles.get(r.get("video"), "")[:38]
            hs = f"半減 {h * 100:3.0f}%地点" if h is not None else "半減せず   "
            cs = (f"/ 崖 {at * 100:3.0f}%地点で{drop * 100:.0f}%減"
                  if at is not None else f"/ 崖なし(最大{drop * 100:.0f}%)")
            print(f"  {hs} {cs}  {name}")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        lines = ["## 動画ごとの数字", "",
                 "| 維持率 | 再生 | 平均秒 | 題名 |", "|---|---|---|---|"]
        for r in rows[:15]:
            lines.append(
                f"| {r.get('averageViewPercentage', 0):.1f}% "
                f"| {int(r.get('views', 0))} "
                f"| {int(r.get('averageViewDuration', 0))} "
                f"| {titles.get(r.get('video'), '')[:44]} |")
        slots = by_slot(rows, titles)
        if slots:
            lines += ["", "### 枠ごと", "",
                      "判断に使うのはこちら。1本ずつの割合は跳ねるので、"
                      "50回以上のものだけを枠でまとめています。"
                      "長さも並べるのは、8/26の実測で"
                      "**悪い順がほぼ長い順だった**ため。",
                      "",
                      "| 枠 | 本数 | 維持率 | 長さ | 再生 |",
                      "|---|---:|---:|---:|---:|"]
            for k, n, pct, ln, vw in slots:
                lines.append(f"| {k} | {n} | {pct:.1f}% "
                             f"| {ln:.0f}秒 | {vw:.0f} |")

        if curves:
            lines += ["", "### どこで切られたか", "",
                      "平均だけでは、なだらかに減ったのか1か所で切られたのか"
                      "が分かりません。半分が離れる位置が遅いほど良い形です。",
                      "",
                      "| 半分が離れる位置 | 崖 | 題名 |", "|---|---|---|"]
            for r in rows:
                c = curves.get(r.get("video"))
                if not c:
                    continue
                at, drop = find_cliff(c)
                h = half_at(c)
                name = titles.get(r.get("video"), "")[:40]
                hs = f"{h * 100:.0f}%地点" if h is not None else "最後まで半分以上"
                cs = (f"{at * 100:.0f}%地点で{drop * 100:.0f}%減"
                      if at is not None else "なし")
                lines.append(f"| {hs} | {cs} | {name} |")
        if holds:
            lines += ["", f"### 最初の10秒で残った割合（公開から{HOLD_DAYS}日・{HOLD_VIEWS}回以上）", "",
                      "くり返し再生を含むので100%を超えることがあります。", "",
                      "| 3秒 | 10秒 | 終わり | 再生 | 枠 | 題名 |", "|---:|---:|---:|---:|---|---|"]
            for r in sorted((r for r in rows if r.get("video") in holds and "s10" in holds[r["video"]]),
                            key=lambda r: -holds[r["video"]]["s10"]):
                h = holds[r["video"]]
                lines.append(f"| {h.get('s3', '')}% | {h['s10']}% | {h['end']}% | {int(r.get('views', 0))} "
                             f"| {h['kind']} | {titles.get(r['video'], '')[:44]} |")
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
