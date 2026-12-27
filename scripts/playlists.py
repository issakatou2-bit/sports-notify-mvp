#!/usr/bin/env python3
"""
投稿した動画を、種類ごとの再生リストへ入れる。

目的:
  同じ番組の動画をまとめ、視聴者が次の一本を探せるようにする。
  公開記録の動画IDを優先し、題名だけで分からない種類は保留する。

必要な権限:
  再生リストの操作には youtube スコープが要る。投稿だけの
  youtube.upload では足りないので、取り直しが必要になる。
  取り直していない場合はこのスクリプトは何もせずに終わる。

使い方:
  python3 scripts/playlists.py --sync
  python3 scripts/playlists.py --add VIDEO_ID --kind morning
"""

import argparse
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import post_common  # noqa: E402
from playlist_classification import kind_for_video, recorded_kinds, sync_entries  # noqa: E402

try:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    print("[warn] Google APIライブラリが無いためスキップします")
    sys.exit(0)

TOKEN_URI = "https://oauth2.googleapis.com/token"
# 再生リストの作成・追加には youtube スコープが要る。
# ここでは記録のために置いてあるだけで、更新要求には渡さない
# (渡すと invalid_scope になる。理由は client() のコメント)。
NEEDED = "https://www.googleapis.com/auth/youtube"
SCOPES = [NEEDED]

VIDEOS_PATH = "data/published_videos.json"
ASSETS_PATH = "data/published_assets.json"
STORE = "data/playlists.json"

def _at(kind: str) -> str:
    """その枠の公開時刻の言い回し。一覧から作る。

    ここに時刻を直に書いていたら、3つとも実際と違っていた。
    現地の報道が「毎日21時」(実際は18:00)、今日の1人が「毎日17時」、
    ファンのコメント欄が「毎日17時30分」(実際は18:00)。
    どれもYouTubeの再生リストに出ている、読み手向けの文章。

    枠を動かすたびにここを直しに来るのは無理がある。
    post_common.DAILY_LINEUP から引く。
    """
    for k, _, _, at in post_common.DAILY_LINEUP:
        if k == kind:
            h, m = at.split(":")
            return (f"毎日{int(h)}時に" if m == "00"
                    else f"毎日{int(h)}時{int(m)}分に")
    return "毎日"


# 種類ごとの再生リスト。説明は「毎日ここに増える」ことが伝わる書き方にする。
PLAYLISTS = {
    "morning": (
        "日本人選手の成績｜毎日更新",
        "MLBの日本人選手が、その日どれだけ効いたかを勝利貢献スコア順に。"
        + _at("morning") + "追加しています。"
        "計算方法は https://collespo.com/score.html"),
    "morning_local": (
        "現地での注目度｜毎日更新",
        "現地でどの試合が見られ、どのチームが語られたかを数字で。"
        "毎日追加しています。"),
    "morning_press": (
        "現地メディアの声｜毎日更新",
        "現地の番記者の投稿と見出しを翻訳して紹介します。" + _at("morning_press") + "追加しています。"),
    "morning_player": (
        "今日の1人｜日本人選手まとめ",
        "MLBの日本人選手を1日1人、通算成績・今季・昨季・直近の試合・"
        "受賞歴・現地での報じられ方までまとめます。" + _at("morning_player") + "追加しています。"),
    "morning_voices": (
        "現地のファンは何と言ったか｜毎日更新",
        "その日いちばん見られたMLB公式ハイライトのコメント欄を翻訳して紹介します。"
        "賛否と高評価の数つき。" + _at("morning_voices") + "追加しています。"),
    "daily": (
        "明日の注目試合（MLB）｜毎日更新",
        "翌日のMLBから3試合を、なぜ注目なのかの理由つきで。" + _at("daily") + "追加しています。"),
    "postseason": (
        "MLBポストシーズン争い｜日付で追う",
        "MLBの地区優勝・ワイルドカード争いを、各動画の日付時点で確認する再生リストです。"
        "圏内と進出確定を分け、順位やマジックの変化をたどります。"
        "現在の順位表：https://collespo.com/standings.html"),
    "longform": (
        "MLB公式動画のコメントを読む｜ずんだもん・めたん",
        "MLB公式ハイライトのコメントを翻訳し、試合の数字と照らし合わせて読む解説です。"
        "ファンの声とコレスポの所見を分けて紹介します。"
        "取り上げるコメントは一部で、ファン全体の総意ではありません。"
        "試合情報：https://collespo.com/"),
    "daily_soccer": (
        "今夜の注目試合（欧州サッカー）｜毎日更新",
        "その夜の欧州5大リーグとCLから、注目カードを理由つきで。" + _at("daily_soccer") + "追加しています。"),
    "weekly": (
        "週間まとめと答え合わせ",
        "1週間の振り返りと、注目試合に選んだカードが実際どうなったかの確認。毎週日曜。"),
    "story_long": ("選手の数字を深掘り｜野球とサッカー", "選手の成績を試合ごとの記録と比べ、気になる問いに答えます。"),
    "soccer_player_long": (
        "欧州サッカー｜選手1人をデータで深掘り",
        "1本で1つの問いに、今季の全試合の記録で答える長めの回です。"),
    "soccer_weekly": (
        "欧州サッカー｜日本人選手の1週間",
        "5大リーグと登録済みの大会で、日本人選手の出場と成績を週ごとに確認します。"),
    # 11/25 点検：いちばん伸びる日本代表・順位争い・試合結果に再生リストが無かった。
    "soccer_national": (
        "サッカー日本代表｜試合とその後",
        "日本代表の試合結果と、試合の前後の話題を公式の数字で。試合のたびに追加しています。"),
    "soccer_race": (
        "欧州サッカー 順位争い｜日本人選手のクラブ",
        "日本人選手のクラブが、優勝・欧州カップ戦・残留のどこにいるかを勝点で。"
        "試合のあとに追加しています。"),
    "soccer_results": (
        "欧州サッカー｜日本人選手の試合結果とゴール",
        "5大リーグと欧州カップ戦で、日本人選手が得点・出場した試合の結果。試合のあとに追加しています。"),
    "asset": (
        "はじめての人へ｜用語と仕組み",
        "日付に関係なく使える解説。順位表の読み方、指標の意味、球場の特徴など。"),
}


def playlist_text(kind):
    title, desc = PLAYLISTS[kind]
    if __import__("post_common").mlb_offseason():
        if kind in {"morning", "daily", "morning_local"}:
            title = title.replace("｜毎日更新", "｜シーズンの記録")
            desc = desc.replace(_at(kind) + "追加しています。", "シーズン中の記録を掲載しています。")
            desc = desc.replace("毎日追加しています。", "シーズン中の記録を掲載しています。")
        elif kind == "longform":
            desc += "現在はシーズン中の解説を掲載しています。"
    return title, desc


def client():
    cid = os.environ.get("YOUTUBE_CLIENT_ID")
    secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    token = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    if not (cid and secret and token):
        print("[info] YouTube認証情報が未設定のためスキップします")
        return None
    # scopes は渡さない。更新要求に scope が乗ると、付与済みと一致しない
    # 場合に invalid_scope で弾かれる。実際、youtube だけを渡して
    # (トークンは youtube.upload と youtube の2つを持っている)落ちた。
    # 権限はトークン側にあるので、こちらから指定する必要は無い。
    creds = Credentials(None, refresh_token=token, token_uri=TOKEN_URI,
                        client_id=cid, client_secret=secret)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def creds_of(yt):
    """build() した後から資格情報を取り出す。"""
    return getattr(getattr(yt, '_http', None), 'credentials', None)


def granted_scopes(creds) -> list:
    """
    いま使っているトークンが実際に持っている権限を、Googleに聞く。

    権限が足りないときに「取り直してください」とだけ出しても、
    取り直したのに直らない場合に何も分からない。実際、取り直した後も
    Secretsが古いままで同じエラーが出た。何が入っているかを見せる。
    """
    import urllib.error
    import urllib.request

    if creds is None:
        return []
    try:
        from google.auth.transport.requests import Request
        if not creds.token:
            creds.refresh(Request())
        with urllib.request.urlopen(
                "https://oauth2.googleapis.com/tokeninfo"
                f"?access_token={creds.token}", timeout=20) as r:
            return (json.load(r).get("scope") or "").split()
    except Exception as e:  # noqa: BLE001
        # ここが分からなくても本題(権限不足)は伝わるので、握って続ける。
        print(f"[warn] 権限の確認に失敗しました: {type(e).__name__}")
        return []


def load_store() -> dict:
    p = pathlib.Path(STORE)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_store(data: dict) -> None:
    p = pathlib.Path(STORE)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_playlist(yt, store: dict, kind: str) -> str:
    """その種類の再生リストIDを返す。無ければ作る。"""
    if store.get(kind, {}).get("id"):
        return store[kind]["id"]
    title, desc = playlist_text(kind)
    res = yt.playlists().insert(
        part="snippet,status",
        body={"snippet": {"title": title, "description": desc,
                          "defaultLanguage": "ja"},
              "status": {"privacyStatus": "public"}}).execute()
    pid = res["id"]
    store[kind] = {"id": pid, "title": title, "videos": []}
    print(f"[info] 再生リストを作りました: {title} ({pid})")
    return pid


def add_video(yt, store: dict, kind: str, video_id: str) -> bool:
    if kind not in PLAYLISTS:
        print(f"[info] {kind} に対応する再生リストはありません")
        return False
    pid = ensure_playlist(yt, store, kind)
    if video_id in store[kind].get("videos", []):
        return False
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": pid,
                              "resourceId": {"kind": "youtube#video",
                                             "videoId": video_id}}}).execute()
    except HttpError as e:
        # 既に入っている、動画が非公開など。1本の失敗で全体を止めない。
        print(f"[warn] {video_id} を追加できませんでした: {e}")
        return False
    store[kind].setdefault("videos", []).append(video_id)
    return True


def publication_kinds() -> dict:
    """日付ものと常設動画の記録を、動画IDから引ける形にする。"""
    records = []
    for path in (VIDEOS_PATH, ASSETS_PATH):
        try:
            data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
            records.append(data if isinstance(data, dict) else {})
        except (OSError, json.JSONDecodeError):
            print(f"[warn] {path} を読めません。記録不明の動画は題名の明示情報だけで分類します")
            records.append({})
    return recorded_kinds(records[0], records[1], PLAYLISTS)


def uploads_playlist_id(yt) -> str:
    res = yt.channels().list(part="contentDetails", mine=True).execute()
    items = res.get("items") or []
    if not items:
        raise RuntimeError("チャンネルが取得できませんでした")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def all_uploads(yt) -> list:
    """チャンネルの全動画を、古い順に返す。"""
    pid = uploads_playlist_id(yt)
    out, token = [], None
    while True:
        res = yt.playlistItems().list(
            part="snippet", playlistId=pid, maxResults=50,
            pageToken=token).execute()
        for item in res.get("items", []):
            sn = item.get("snippet") or {}
            vid = (sn.get("resourceId") or {}).get("videoId")
            if vid:
                out.append({"id": vid, "title": sn.get("title", ""),
                            "at": sn.get("publishedAt", "")})
        token = res.get("nextPageToken")
        if not token:
            break
    out.sort(key=lambda x: x["at"])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sync", action="store_true",
                    help="記録にある動画を、まとめて再生リストへ入れる")
    ap.add_argument("--backfill", action="store_true",
                    help="チャンネルの全動画をタイトルから分類して入れる")
    ap.add_argument("--dry-run", action="store_true",
                    help="追加せず、どう分類されるかだけ出す")
    ap.add_argument("--add", help="この動画IDを追加する")
    ap.add_argument("--kind", help="--add と一緒に使う種類")
    args = ap.parse_args()

    yt = client()
    if yt is None:
        return 0
    store = load_store()

    try:
        if args.add:
            if not args.kind:
                print("[error] --add には --kind が要ります")
                return 1
            if args.dry_run:
                print(f"[info] 追加予定: {args.kind} {args.add}")
            else:
                ok = add_video(yt, store, args.kind, args.add)
                print(f"[info] {'追加しました' if ok else '追加していません(既出か失敗)'}")
        elif args.backfill:
            videos = all_uploads(yt)
            print(f"[info] チャンネルの動画 {len(videos)}本\n")
            counts, added = {}, 0
            recorded = publication_kinds()
            for v in videos:
                kind = kind_for_video(v["id"], v["title"], recorded)
                if kind is None:
                    counts["unclassified"] = counts.get("unclassified", 0) + 1
                    if args.dry_run:
                        print(f"  保留 {v['id']} {v['title'][:56]}")
                    continue
                counts[kind] = counts.get(kind, 0) + 1
                if args.dry_run:
                    print(f"  {kind:<14} {v['title'][:56]}")
                    continue
                if add_video(yt, store, kind, v["id"]):
                    added += 1
                    print(f"  {kind:<14} {v['title'][:56]}")
            print()
            for k, n in sorted(counts.items(), key=lambda x: -x[1]):
                title = PLAYLISTS.get(k, (k,))[0]
                print(f"  {title:<34} {n}本")
            if not args.dry_run:
                print(f"\n[info] {added}本を追加しました")
        elif args.sync:
            try:
                videos = json.loads(
                    pathlib.Path(VIDEOS_PATH).read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as e:
                print(f"[error] {VIDEOS_PATH} を読めません: {e}")
                return 1
            added = 0
            # 古い順に入れる。再生リストは追加順に並ぶので、
            # 上から順に見ていくと時系列になる形にしておく。
            for entry in sync_entries(videos, PLAYLISTS):
                kind, day, vid = entry['kind'], entry['day'], entry['video_id']
                if args.dry_run:
                    print(f"  追加予定: {kind} {day} -> {vid}")
                elif add_video(yt, store, kind, vid):
                    added += 1
                    print(f"  {kind} {day} -> {vid}")
            print(f"[info] {added}本を追加しました")
        else:
            print("[info] --sync か --add を指定してください")
    except HttpError as e:
        # スコープが足りない場合はここに来る。何が要るのかを出す。
        if "insufficientPermissions" in str(e) or e.resp.status == 403:
            print()
            print("[error] 権限が足りません。")
            have = granted_scopes(creds_of(yt))
            if have:
                print("       いま使われているトークンが持っている権限:")
                for sc in have:
                    print(f"         {sc}")
                if NEEDED not in have:
                    print()
                    print(f"       {NEEDED} がありません。")
                    print("       取り直したのにこう出る場合は、GitHub Secrets の")
                    print("       YOUTUBE_REFRESH_TOKEN がまだ古い値のままです。")
            else:
                print("       トークンの権限を確認できませんでした。")
            print()
            print("       取り直しは次のコマンドです:")
            print("         py -3 scripts/youtube_auth.py \\")
            print("           --client-secret path/to/client_secret.json")
            return 1
        raise

    if not args.dry_run:
        save_store(store)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
