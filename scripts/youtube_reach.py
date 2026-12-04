"""
動画ごとの表示回数（インプレッション）とクリック率を、YouTube Reporting API で毎日残す。

なぜ:
  Analytics API に動画ごとのクリック率を聞くと断られる。表紙や題のどれが押されているかが
  分からないまま、登録者を増やす手が打てなかった。Reporting API の報告
  channel_reach_basic_a1 なら、読み取りの権限（yt-analytics.readonly）だけで取れる
  （12/4 散歩の会話が先に使い始め、知らせてくれた。API の有効化は本人が済み）。

仕組み:
  1. 報告ジョブが無ければ1度だけ作る（作った翌日から、約2日遅れで1日分ずつ届く）。
  2. まだ読んでいない報告を落とし、動画×日付で表示回数とクリック数を足し合わせる。
  3. data/reach.json に残す（90日分）。クリック率は クリック数÷表示回数 で出す。

使い方:
  python scripts/youtube_reach.py --out data/reach.json
"""
import argparse
import csv
import io
import json
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

REPORT_TYPE = "channel_reach_basic_a1"
JOB_NAME = "collespo reach"
KEEP_DAYS = 90
TOKEN_URI = "https://oauth2.googleapis.com/token"


def service():
    import os
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        print("[warn] Google APIライブラリが無いためスキップします")
        return None
    cid, secret, token = (os.environ.get(k) for k in
                          ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"))
    if not (cid and secret and token):
        print("[info] YouTube認証情報が未設定のためスキップします")
        return None
    creds = Credentials(None, refresh_token=token, token_uri=TOKEN_URI, client_id=cid, client_secret=secret)
    return build("youtubereporting", "v1", credentials=creds, cache_discovery=False)


def ensure_job(api) -> str:
    jobs = api.jobs().list().execute().get("jobs", [])
    for job in jobs:
        if job.get("reportTypeId") == REPORT_TYPE:
            return job["id"]
    job = api.jobs().create(body={"reportTypeId": REPORT_TYPE, "name": JOB_NAME}).execute()
    print(f"[info] 報告ジョブを作りました（{REPORT_TYPE}）。数字は翌日から約2日遅れで届きます")
    return job["id"]


def download(api, url: str) -> str:
    from googleapiclient.http import MediaIoBaseDownload
    request = api.media().download(resourceName=" ")
    request.uri = url
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue().decode("utf-8")


def _number(text):
    try:
        return float(text or 0)
    except ValueError:
        return 0.0


def aggregate(csv_text: str, videos: dict) -> int:
    """動画×日付で表示回数とクリック数（表示回数×率）を足す。足した行数を返す。"""
    rows = 0
    for row in csv.DictReader(io.StringIO(csv_text)):
        vid, day = row.get("video_id"), row.get("date")
        if not vid or not day:
            continue
        if len(day) == 8 and day.isdigit():
            day = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        shown = _number(row.get("video_thumbnail_impressions"))
        rate = _number(row.get("video_thumbnail_impressions_ctr"))
        slot = videos.setdefault(vid, {}).setdefault(day, {"impressions": 0, "clicks": 0.0})
        slot["impressions"] += int(shown)
        slot["clicks"] = round(slot["clicks"] + shown * rate, 3)
        rows += 1
    return rows


def prune(videos: dict, today: date) -> None:
    oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for vid in list(videos):
        videos[vid] = {d: v for d, v in videos[vid].items() if d >= oldest}
        if not videos[vid]:
            del videos[vid]


def ctr(slots: dict):
    shown = sum(v["impressions"] for v in slots.values())
    return (shown, round(100 * sum(v["clicks"] for v in slots.values()) / shown, 2)) if shown else (0, None)


def run(api, store: dict, today: date) -> dict:
    store.setdefault("videos", {})
    store.setdefault("reports_done", [])
    store["job_id"] = ensure_job(api)
    reports = api.jobs().reports().list(jobId=store["job_id"]).execute().get("reports", [])
    new = [r for r in reports if r["id"] not in store["reports_done"]]
    for report in sorted(new, key=lambda r: r.get("startTime", "")):
        added = aggregate(download(api, report["downloadUrl"]), store["videos"])
        store["reports_done"].append(report["id"])
        print(f"[info] 報告 {report.get('startTime', '')[:10]} を読みました（{added}行）")
    store["reports_done"] = store["reports_done"][-400:]
    prune(store["videos"], today)
    store["updated_at"] = datetime.now(timezone.utc).isoformat()
    return store


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/reach.json")
    args = ap.parse_args()
    api = service()
    if api is None:
        return 0
    path = pathlib.Path(args.out)
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    run(api, store, date.today())
    path.write_text(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"[info] {len(store['videos'])}本の表示回数とクリック率を残しました -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
