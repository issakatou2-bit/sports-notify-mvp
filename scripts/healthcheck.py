#!/usr/bin/env python3
"""
昨日、出るべきものが出たかを確認する。

なぜ要るのか:
  1日で8件の不具合が見つかった日がある。全部ワークフローは成功で
  終わっていた。動画が作られては投稿直前に捨てられ、記録は4日間
  止まり、採点ルールは1つも発火していなかった。どれも「動いている
  ように見えて動いていない」ので、実行ログを見ても気づけない。

  出力が緑かどうかではなく、**結果が残っているか**を見る。
  出るはずのものが出ていなければ、そう言う。

見るもの:
  ・昨日、種類ごとに動画が投稿されたか
  ・材料のデータが更新されているか(古いまま使い回していないか)
  ・記録がコミットされているか(記録が止まると全部が止まる)
  ・週間ランキングの材料が溜まっているか

使い方:
  python3 scripts/healthcheck.py
  python3 scripts/healthcheck.py --date 2026-08-16
"""

import argparse
import json
import os
import pathlib
import sys
from datetime import datetime, timedelta, timezone
from analytics_snapshots import video_snapshots
from publication_clock import DAY_ROLLOVER_HOUR, publication_due, target_day

JST = timezone(timedelta(hours=9))

# 毎日出るはずのもの。名前は data/published_videos.json の区分に合わせる。
#
# 4つ目の要素は「いつから出しているか」。
# 新しい枠を足した日、それ以前の日を診断すると必ず「出ていない」になる。
# 実際、コメント欄編を足した直後の診断が、前日の分を欠けとして赤くした。
# 存在しなかった日に出ていないのは当たり前で、報せる価値が無い。
SINCE_ALWAYS = "0000-00-00"

# 公開時刻は post_common.DAILY_LINEUP が持っている。
#
# ここに書き写していたので、時刻を動かすたびに直し忘れる場所が増えた。
# 実際 16:30/17:30/21:00 が3つのファイルに散らばっていた。
# 一次情報は1つにして、こちらは引くだけにする。
def _record_key(kind: str) -> str:
    """一覧の名前を、記録ファイルの名前に直す。**引くときだけ。**

    一覧の名前は、再生リスト・その日ページ・読み上げも見ている。
    そちらを改名すると全部がずれるので、名前は変えずにここで直す。

    一覧(post_common.DAILY_LINEUP)は "postseason"、記録
    (data/published_videos.json)は "morning_postseason"。
    **健康診断は毎日この1件を「出ていない」と数えていた。**
    それが本数の突き合わせで毎回打ち消されていたので、
    9/7に成績の回が本当に欠けたときも、一緒に飲み込まれた。

    ずれているのはこの1件だけ。upload_youtube.record_kind が正本で、
    そちらと食い違っていないかは test_consistency が毎回見る。
    """
    return RECORD_KEY.get(kind, kind)


# 一覧の名前 -> 記録ファイルの名前。
RECORD_KEY = {"postseason": "morning_postseason"}





def _lineup():
    import post_common
    since = {"morning_voices": "2026-08-17",
             "postseason": "2026-09-02",
             # 長編を日次の枠にした日。それ以前を「出ていない」に
             # しないため。
             "longform": "2026-09-01"}
    return [(k, name, at, since.get(k, SINCE_ALWAYS))
            for k, name, _, at in post_common.DAILY_LINEUP
            if k != "daily_soccer"]


EXPECTED_DAILY = _lineup()

# 2026-08-24 に畳んだ枠。
#
# 「現地での注目度」は、再生回数の順位と話題のチームを出していた。
# コメント欄の回が同じ試合を扱っていて、初動も下から1位と2位だった
# (99回と115回、最強の枠は427回)。1試合に絞って、順位・試合経過・
# コメントを1本にまとめたほうが主題が1つになる。
# 過去の日を診断したときに欠けと言わないよう、名前だけ残す。
RETIRED = {"morning_local": "2026-08-24",
           # 156回/本・継続23.5%・登録0。進出争いへ入れ替えた。
           "morning_player": "2026-09-02"}

# サッカーは試合の無い日があるので、欠けていても異常としない。
OPTIONAL_DAILY = [("daily_soccer", "今夜の注目試合(サッカー)",
                   next((at for k, _, _, at in __import__("post_common")
                         .DAILY_LINEUP if k == "daily_soccer"), "19:00"),
                   SINCE_ALWAYS)]

# 「当日」を見るとき、何時より前なら前の日として扱うか。
#
# 夕方の枠は17:00から20:00に出る。JST 正午より前に走っているなら、
# その日の枠はまだ1本も始まっていない。21時の見張りが深夜にずれた
# 日（9/13→9/14の00:36）に「動画の欠け7件」と報告したのを直したもの。
# 正午前までの遅延は publication_clock と復旧処理で同じ対象日を見る。

# 材料。何時間以内に更新されていれば良しとするか。
FRESH_HOURS = 30
DATA_FILES = [
    ("data/morning_recap.json", "日本人選手の成績"),
    ("data/mlb_buzz.json", "現地の再生回数"),
    ("data/local_buzz.json", "現地の話題"),
    ("data/local_reporters.json", "現地の番記者"),
    ("data/local_voices.json", "現地のファンの声"),
]

# ファイルが新しいことと、中身が揃っていることは別。
#
# 「現地で話題のチーム」は毎朝きちんと更新されていた。中身は
# 球団名と回数だけで、何を言われているか(gist)が全部空だった。
# 鍵を渡し忘れていて、鍵が無いときの分岐に落ちていたため。
# 新しさだけを見ていたので、診断は毎日「問題なし」と言っていた。
#
# 形は (ファイル, 一覧のキー, 揃っているべきキー, 表示名, 最低件数)。
# 一覧の先頭いくつかを見て、そのキーが埋まっているかを数える。
#
# 最低件数も見る理由:
#   8/21の「現地で最も注目された試合ランキング」は、1試合しか
#   材料が無いまま作られていた。1位だけのランキングは順位ではない。
#   埋まり具合だけを見ていたので「1件中1件」で100%、診断は通していた。
#   足りないのは中身の質ではなく数なので、そこも数える。
CONTENT_CHECKS = [
    ("data/local_buzz.json", "teams", "gist", "現地の話題(何を言われたか)", 3),
    ("data/mlb_buzz.json", "videos", "result", "現地の再生回数(試合結果)", 3),
    ("data/local_reporters.json", "headlines", "jp", "現地の番記者(訳)", 3),
    ("data/local_voices.json", "voices", "ja", "現地のファンの声(訳)", 3),
    ("data/roster_stats.json", "players", "line", "在籍選手(成績)", 10),
    ("data/best_of_day.json", "players", "headline", "その日の採点(成績行)", 3),
]

# 何割埋まっていれば良しとするか。
# 訳や要約は一部落ちることがあるので、全部を求めない。
CONTENT_MIN = 0.5


def load(path: str):
    p = pathlib.Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def hours_since(iso: str):
    """ISO文字列から、いま何時間前かを返す。読めなければ None。"""
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600


CHANNEL_ID = "UCpZ_j8X8uOex5VvKwwTJj3Q"
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"


def published_on(day: str) -> int:
    """その日にチャンネルへ実際に公開された本数。取れなければ -1。"""
    ids = published_ids(day)
    return -1 if ids is None else len(ids)


def published_ids(day: str):
    """
    その日にチャンネルへ実際に公開された動画のID。取れなければ None。

    なぜ記録だけを信じないのか:
      8/17は7本すべて公開されているのに、健康診断は5本欠けと言った。
      投稿の記録を data/published_videos.json から読んでいるが、
      その日は5つのワークフローが同じブランチへ押し合って、記録の側が
      失われていた。動画はある。記録が無いだけ。

      記録が消えるのは直したが、それでも「記録が真実の唯一の写し」で
      ある限り、同じ形の誤報はまた起きる。誤報を出す見張りは、
      見張りが無いより悪い。実物を見に行く。

      鍵があるときはData API、なければRSS。取れなければNoneを返して、
      記録だけの判断に戻る(取得できないことを公開0本とは言わない)。
    """
    # RSSの404が続いているため、鍵があるときはData APIを一次経路にする。
    # 取得失敗を空一覧（公開0本）へ変換しない。
    key = os.environ.get('YOUTUBE_API_KEY')
    if key:
        import channel_feeds
        try:
            age = (datetime.now(JST).date() - datetime.fromisoformat(day).date()).days
            rows = channel_feeds.fetch_uploads(key, CHANNEL_ID, hours=24 * max(2, age + 2), strict=True)
            return {row['video_id'] for row in rows
                    if datetime.fromisoformat(row['published_at'].replace('Z', '+00:00'))
                    .astimezone(JST).date().isoformat() == day}
        except Exception:
            print('[info] Data APIの公開一覧を確認できません。台帳で判断します')
            return None
    import re
    import time
    import urllib.request
    # YouTubeのRSSは、たまに500を返す。実際に診断が落ちた日がある。
    # 一時的なものなので、間を空けて数回試す。
    xml = None
    for wait in (0, 3, 8):
        if wait:
            time.sleep(wait)
        try:
            req = urllib.request.Request(
                FEED, headers={"User-Agent": "collespo/1.0"})
            xml = urllib.request.urlopen(req, timeout=20).read().decode(
                "utf-8", "replace")
            break
        except Exception:  # noqa: BLE001
            continue
    if xml is None:
        print("[info] チャンネルの一覧を取れませんでした。記録の方で判断します")
        return None
    out = set()
    for e in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        m = re.search(r"<published>(.*?)</published>", e)
        if not m:
            continue
        try:
            when = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.astimezone(JST).strftime("%Y-%m-%d") != day:
            continue
        v = re.search(r"<yt:videoId>(.*?)</yt:videoId>", e)
        if v:
            out.add(v.group(1))
    return out


# 公開時刻を過ぎてから、何分待って判定するか。
#
# 見張りは日次の完走(19:01頃)で起動する。そのとき19:00の枠を
# 「1分過ぎたから出ているはず」と判定していた。ところが19:00には
# 2本あり、サッカーは別のワークフローで、まだ動画を作っている。
# 8/27はそれで「サッカーが出ていない」と赤で終わったが、
# 実際にはその後ちゃんと出て6/6になっている。
#
# 出ていないものを見逃すより、出ているものを「無い」と言うほうが悪い。
# 赤が誤報だと分かると、次からは本当の赤も見なくなる。
# 21:00の回では全部の枠が猶予を過ぎているので、取りこぼしはしない。
PUBLISH_GRACE_MIN = 45


# MLBの試合があって初めて作る枠。**試合の無い日は出ないのが正しい。**
#
# これらを毎日必ず出るものとして数えていたので、オールスター休み・
# ポストシーズンの回戦の合間・11月からのオフシーズンに、毎日
# 「出ていない」と報告することになる（PSは試合の無い日が多い）。
# 値は「どの日の試合を見るか」: 前の晩の試合（米国の日付＝日本の前日）
# なら -1、翌日の試合（日本の日付＝米国の日付）なら 0。
MLB_GAME_KINDS = {"morning": -1, "morning_voices": -1, "morning_press": -1,
                  "postseason": -1, "longform": -1, "daily": 0}


def _mlb_games(us_date: str):
    """その米国の日付のMLBの試合数。取れなければ None（判断しない）。"""
    if us_date in _MLB_CACHE:
        return _MLB_CACHE[us_date]
    import urllib.request
    try:
        with urllib.request.urlopen(
                "https://statsapi.mlb.com/api/v1/schedule?sportId=1"
                f"&date={us_date}", timeout=20) as r:
            n = int(json.load(r).get("totalGames") or 0)
    except Exception:                                   # noqa: BLE001
        n = None
    _MLB_CACHE[us_date] = n
    return n


_MLB_CACHE = {}


def _no_japanese(us_date: str) -> bool:
    """その日の成績の記録が「集計は成功し、出場0名」と言っているか。

    集計に失敗した日（collection_state が no_appearances 以外）は
    False（欠けとして数える）。黙って見逃さない。
    """
    d = load(f"data/recap_history/{us_date}.json") or {}
    return (d.get("date") == us_date
            and d.get("collection_state") == "no_appearances"
            and not d.get("players") and not d.get("collection_errors"))


def check_videos(day: str, only_past: bool = False, now=None) -> tuple:
    """
    その日の動画が投稿されたか。(行, 欠けている数, 見ない数, 記録済みID) を返す。

    only_past を立てると、まだ公開時刻が来ていない枠は見ない。
    当日の途中で走らせるとき、これから出るものを「欠け」と言われても
    毎回赤くなるだけで意味が無い。
    """
    rec = load("data/published_videos.json") or {}
    # 公開時刻そのものではなく、そこから猶予を引いた時刻と比べる。
    # 動画を作って上げ終わるまでに時間がかかる。
    now = now or datetime.now(JST)
    # skipped は「出るはずが無かった枠」。サッカーの開催が無い日など。
    # これを本数に数えていたため、6本出た日を「7本中6本」と見なして
    # 材料の古さの補正が効かず、正常な日が毎回赤くなっていた。
    lines, missing, skipped, seen = [], 0, 0, set()
    for kind, label, at, since in EXPECTED_DAILY + OPTIONAL_DAILY:
        if day < since:
            continue  # その枠がまだ無かった日
        if only_past and not publication_due(day, at, now, PUBLISH_GRACE_MIN):
            continue  # まだ出そろう時刻になっていない
        entry = (rec.get(_record_key(kind)) or {}).get(day)
        optional = any(kind == k for k, _, _, _ in OPTIONAL_DAILY)
        if entry:
            lines.append(f"| {at} | {label} | 出た | {entry.get('video_id')} |")
            if entry.get("video_id"):
                seen.add(entry["video_id"])
        elif __import__('morning_topics').skip_reason(_record_key(kind), day):
            reason = __import__('morning_topics').skip_reason(_record_key(kind), day)
            lines.append(f"| {at} | {label} | 見送り | {reason} |")
            skipped += 1
        elif kind in MLB_GAME_KINDS and _mlb_games(
                (datetime.fromisoformat(day)
                 + timedelta(days=MLB_GAME_KINDS[kind])).strftime("%Y-%m-%d")
        ) == 0:
            # 試合が無かった。**分からないとき（取得失敗）は欠けとして数える**
            # （黙って見逃すと、サッカーのように何週間も気付かない）。
            lines.append(f"| {at} | {label} | 見送り | MLBの試合が無い日 |")
            skipped += 1
        elif kind == "morning" and _no_japanese(
                (datetime.fromisoformat(day) - timedelta(days=1))
                .strftime("%Y-%m-%d")):
            # 試合はあったが、日本人選手が誰も出ていない（10/1米国：PSは
            # フィリーズ対ブレーブスだけ）。成績の回は出るはずが無い。
            lines.append(f"| {at} | {label} | 見送り | 日本人選手の出場が無い日 |")
            skipped += 1
        elif optional:
            # 「試合の無い日は欠けてよい」と一律に見逃していたので、
            # サッカーが1本も出ていないことに何週間も気付かなかった。
            # 開催があったかどうかは手元のデータで分かる。
            # 制作の回が残したその日の結末を先に読む。材料のファイルは夜のうちに
            # 次の日の分へ取り直されるので、翌朝はそれだけでは見送りと停止を分けられない。
            import soccer_preview_outcome
            outcome = soccer_preview_outcome.lookup(load('data/soccer_preview_outcomes.json'), day)
            run = f"（実行 {outcome['run_id']}）" if outcome.get('run_id') else ''
            if outcome.get('state') == 'skip':
                lines.append(f"| {at} | {label} | 見送り | {outcome.get('reason') or '制作側が見送り'} |")
                skipped += 1
                continue
            if outcome.get('state') in ('held', 'failed'):
                missing += 1
                lines.append(f"| {at} | {label} | **出ていない** | 止まった：{outcome.get('reason')}{run} |")
                continue
            if outcome.get('state') == 'unknown':
                missing += 1
                lines.append(f"| {at} | {label} | **要確認** | {outcome.get('reason')}{run} |")
                continue
            soccer = load('data/soccer_games.json') or {}
            import soccer_preview_assessment
            state,count,reason=soccer_preview_assessment.assessment(soccer,day)
            if state=='unknown':
                missing += 1
                lines.append(f"| {at} | {label} | **要確認** | {reason} |")
            elif state=='required':
                missing += 1
                lines.append(f"| {at} | {label} | **出ていない** | 注目試合{count}件 |")
            else:
                lines.append(f"| {at} | {label} | 見送り | {reason} |")
                skipped += 1
        else:
            missing += 1
            lines.append(f"| {at} | {label} | **出ていない** | |")
    return lines, missing, skipped, seen


def _today_jst(iso: str) -> bool:
    """その時刻は今日(JST)か。読めなければ True(判断しない)。"""
    if not iso:
        return True
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return True
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(JST).date() == datetime.now(JST).date()


def check_data(day=None) -> tuple:
    lines, stale = [], 0
    target = day or datetime.now(JST).date().isoformat()
    no_games = _mlb_games((datetime.fromisoformat(target) - timedelta(days=1)).date().isoformat()) == 0
    for path, label in DATA_FILES:
        if no_games:
            lines.append(f'| {label} | 見送り | 対象日のMLBの試合が無い日 |')
            continue
        d = load(path)
        if d is None:
            stale += 1
            lines.append(f"| {label} | **ファイルが無い** | |")
            continue
        stamp = d.get("updated_at") or d.get("generated_at")
        h = hours_since(stamp)
        if h is None:
            lines.append(f"| {label} | 時刻が読めない | |")
        elif h > FRESH_HOURS:
            stale += 1
            lines.append(f"| {label} | **{h:.0f}時間前** | 古い |")
        elif not _today_jst(stamp):
            # 30時間の幅は、前日の同じ時刻(27時間前)を通してしまう。
            # 実際 8/24 の 17:30 は 8/23 のコメントで作られ、題だけ
            # 日付が変わっていた。日をまたいだ材料は、時間で見ても
            # 引っかからない。
            stale += 1
            lines.append(f"| {label} | **前日のまま**({h:.0f}時間前) | "
                         f"今日の分が取れていません |")
        else:
            lines.append(f"| {label} | {h:.0f}時間前 | |")
    return lines, stale


def check_content() -> tuple:
    """材料の中身が埋まっているか。新しさとは別に見る。"""
    lines, empty = [], 0
    for path, group, key, label, need in CONTENT_CHECKS:
        d = load(path)
        if d is None:
            continue          # 新しさの検査が別に見ている
        total = len(d.get(group) or [])
        rows = (d.get(group) or [])[:8]
        if not rows:
            empty += 1
            lines.append(f"| {label} | **中身が無い** | {group} が空 |")
            continue
        if total < need:
            empty += 1
            lines.append(f"| {label} | **{total}件しかない** | "
                         f"{need}件は要る |")
            continue
        got = sum(1 for r in rows if r.get(key))
        share = got / len(rows)
        if share < CONTENT_MIN:
            empty += 1
            lines.append(f"| {label} | **{got}/{len(rows)}** | "
                         f"{key} が埋まっていない |")
        else:
            lines.append(f"| {label} | {got}/{len(rows)} | |")
    return lines, empty


def check_assets(max_gap_days: int = 2) -> tuple:
    """資産動画が止まっていないか。

    日次の7枠しか見ていなかったので、資産動画が8/12から8/18まで
    7日間1本も出ていないことに、誰も気づかなかった。
    玉は79本のうち53本が未投稿で、素材切れではない。
    起動が GitHub純正の schedule だけで、その週は動かなかった。

    出るはずのものが出ていないことは、結果の側からしか分からない。
    """
    a = (load("data/published_assets.json") or {}).get("assets") or {}
    # 停止した種類だけ残っていても制作不足としない。
    # 生成器は保持し、選択可能な未投稿候補の有無だけを見る。
    import asset_policy
    candidates = [k for k, spec in asset_policy.topic_catalog().items()
                  if k not in a and asset_policy.selectable(k, spec)
                  and not k.startswith('ws_')]
    if not candidates:
        return "| 資産動画 | 選択対象なし（制作見送り） | 球場・球団まとめは停止中・補充なし |", 0
    from sports_dates import jst_day
    days = sorted({jst_day(v.get("published_at"))
                   for v in a.values()
                   if isinstance(v, dict) and v.get("published_at")})
    if not days:
        return "| 資産動画 | **記録が無い** | |", 1
    newest = days[-1]
    try:
        gap = (datetime.now(JST).date()
               - datetime.strptime(newest, "%Y-%m-%d").date()).days
    except ValueError:
        return f"| 資産動画 | 日付が読めない({newest}) | |", 0
    if gap > max_gap_days:
        return (f"| 資産動画 | **{gap}日出ていない** | "
                f"最後は{newest} |"), 1
    return f"| 資産動画 | {gap}日前 | 計{len(a)}本 |", 0


def check_history() -> tuple:
    """週間ランキングの材料。7日分そろって初めて出せる。"""
    d = pathlib.Path("data/recap_history")
    n = len(list(d.glob("*.json"))) if d.exists() else 0
    if n >= 7:
        return f"| 週間ランキングの材料 | {n}日分 | 出せる |", 0
    return f"| 週間ランキングの材料 | {n}日分 | あと{7 - n}日 |", 0


# 何日前まで許すか。取得は毎朝走るので、2日空いたら止まっている。
ANALYTICS_MAX_AGE_DAYS = 2


def check_analytics() -> tuple:
    """
    直近に取れている数字。fetch_analytics.py が残したものを読むだけ。

    ここで API を叩かない。診断は毎朝走るので、取得はそちらに任せて、
    こちらは「残っているか」と「いま何％か」だけを見る。
    """
    d = load("data/analytics.json")
    days = video_snapshots(d or {})
    if not days:
        return ("| 動画ごとの数字 | まだ取れていない | "
                "yt-analytics の権限が要ります |", 0)
    latest = sorted(days)[-1]
    vids = days[latest].get("videos") or []
    if not vids:
        return f"| 動画ごとの数字 | {latest} 時点 | 0本 |", 0
    pcts = [v.get("averageViewPercentage") or 0 for v in vids]
    avg = sum(pcts) / len(pcts)

    # 何日前のものかを見る。
    #
    # これを見ていなかったため、6日間止まったまま毎朝
    # 「2026-08-19 時点 / 50本 / 平均維持率 39.2%」と通過し続けていた。
    # 数字が出ているので、止まっていることに気づけない。
    # しかも失敗した日も「analytics: 12345」という名前でコミットされる
    # (中身は別のファイルだけ)ので、履歴を見ても動いているように見える。
    #
    # 維持率は、動画の中身を変えたときに効いたかどうかを見る唯一の材料で、
    # 再生数では代わりにならない。止まっていることは知らせる必要がある。
    today = datetime.now(JST).date()
    stale = (today - datetime.strptime(latest, "%Y-%m-%d").date()).days
    if stale > ANALYTICS_MAX_AGE_DAYS:
        return (f"| 動画ごとの数字 | **{stale}日前で止まっている** | "
                f"{latest}以降が取れていません。"
                f"healthcheck の実行ページで fetch_analytics の"
                f"行を見てください |", 1)
    return (f"| 動画ごとの数字 | {latest} 時点 / {len(vids)}本 | "
            f"平均維持率 {avg:.1f}% |", 0)


def check_credit() -> tuple:
    """Anthropicの残高が、このペースであと何日持つか。

    残高そのものはAPIで取れない(GET /v1/organizations/balance は404)。
    だから消費のほうを数える。messages.create の応答には usage が
    必ず入っているので、呼ぶたびに足していけば1日いくらかは出る。
    残高は data/credit.json に人が一度書く。

    月$1.36の出費を削ることに意味は薄い。切れたことに気づかないまま
    数日止まるほうが、はるかに高くつく。
    """
    try:
        import token_log
        s = token_log.summary()
    except Exception:                            # noqa: BLE001
        return "", 0
    if not s:
        return "| APIの使用量 | まだ記録が無い | 次の回から溜まります |", 0
    line = (f"| APIの使用量 | ${s['avg_usd']:.3f}/日 "
            f"(月あたり ${s['month_usd']:.2f}) |")
    if "cycle_spent" in s:
        # 自分の使用が枠の半分を超えたら知らせる（他の案件も同じ枠を使う）。
        share = s["cycle_spent"] / s["monthly_usd"] if s["monthly_usd"] else 0
        text = (f" {s['cycle_start']}からの使用 ${s['cycle_spent']:.2f}"
                f"（月の枠 ${s['monthly_usd']:.0f}。残高は請求の画面で）")
        if share >= 0.5:
            return line + " **" + text.strip() + "**  使い方を見直す |", 1
        return line + text + " |", 0
    if "days_left" not in s or s.get("days_left") is None:
        return line + " data/credit.json に残高を入れると日数が出ます |", 0
    d = s["days_left"]
    if d < 14:
        return (line + f" **残り${s['balance']:.2f}、あと{d}日** "
                f"console.anthropic.com で足すか、自動リロードを |", 1)
    return line + f" 残り${s['balance']:.2f}、あと{d}日 |", 0


def check_playlists() -> tuple:
    d = load("data/playlists.json")
    if not d:
        return "| 再生リスト | **記録が無い** | 権限を確認 |", 1
    total = sum(len(v.get("videos") or []) for v in d.values())
    return f"| 再生リスト | {len(d)}個 / {total}本 | |", 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="確認する日 (既定は昨日のJST)")
    ap.add_argument("--today", action="store_true",
                    help="今日を、公開時刻が過ぎた枠だけ見る(日中の見張り用)")
    args = ap.parse_args()

    now = datetime.now(JST)
    if args.today:
        # **深夜に走ったときは、前の日を見る。**
        #
        # 21時の見張りが、GitHubのscheduleの遅れでJST 00:36に走った
        # （9/13→9/14）。日付が変わっているので「今日」は9/14になり、
        # まだ1本も出ていないのは当たり前なのに「動画の欠け7件」と
        # 報告した。**その日は9本すべて出ていた。**
        #
        # 正午前までの遅延を前日分として、復旧と同じ日付を使う。
        day = args.date or target_day(now)
        if now.hour < DAY_ROLLOVER_HOUR and day != now.date().isoformat():
            print(f"[info] {now.strftime('%H:%M')} に走っているので、"
                  f"前日({day})を見ます", file=sys.stderr)
    else:
        day = args.date or (now - timedelta(days=1)).strftime("%Y-%m-%d")

    video_lines, missing, skipped, seen = check_videos(
        day, only_past=args.today)

    # 公開IDだけでは欠けた枠との対応は分からない。
    # 10/16はコメント回が制作失敗なのに、別の資産動画3本で欠けが
    # 0件になった。未登録の公開物は別に知らせ、種類を照合するまで
    # 欠けた枠を解消しない（再投稿はこの診断から行わない）。
    ids = published_ids(day)
    actual = -1 if ids is None else len(ids)
    # 出るはずの無かった枠は引く。サッカーが無い日に7本を期待すると、
    # 6本出ていても足りないことになる。
    expect = len(video_lines) - skipped
    extra = (ids - seen) if ids is not None else set()
    if extra:
        video_lines.append(f"| — | 実際の公開 | 記録に無い動画が"
                           f"{len(extra)}本ありました | "
                           "種類は未照合です。欠けた枠との対応を確認してください |")
        if missing:
            video_lines = [line.replace("**出ていない**", "**記録なし・公開未確認**")
                           for line in video_lines]
    # 当日の途中では、材料が古いのは当たり前(夕方の回がまだ走っていない)。
    # 動画が出たかどうかだけを見る。
    data_lines, stale = check_data(day)
    if args.today:
        # 当日の途中では、材料が古いのは当たり前(夕方の回がまだ走っていない)
        stale = 0
    elif not missing and expect > 0 and (actual >= expect or actual < 0):
        # 動画が出ているなら、材料は揃っていたということ。
        # 古く見えるのは記録が押し合いで残らなかったからで、
        # 取れていなかったわけではない。結果の方を信じる。
        #
        # 一覧が取れなかった日(actual < 0)は、記録の側で判断する。
        # 取れないことを理由に赤くすると、YouTube側が500を返しただけの日に
        # 「材料が古い」と嘘の警告が出る。実際にそれで落ちた。
        stale = 0
    content_lines, empty = check_content()
    asset_line, asset_bad = check_assets()
    hist_line, _ = check_history()
    pl_line, pl_bad = check_playlists()
    an_line, _ = check_analytics()
    cr_line, cr_bad = check_credit()

    out = [f"# コレスポの健康診断  ({day} 分 / {now:%m-%d %H:%M} JST 時点)", ""]
    if missing or stale or pl_bad or empty or asset_bad:
        out.append(f"**要確認: 動画の欠け {missing}件 / データの古さ {stale}件"
                   f" / 中身の欠け {empty}件"
                   + ("  / 資産動画が止まっています" if asset_bad else "") + "**")
    else:
        out.append("**問題なし**")
    out += ["", "## 動画", "",
            "| 時刻 | 種類 | 状態 | 動画ID |", "|---|---|---|---|"]
    out += video_lines
    out += ["", "## 材料と記録", "",
            "| 対象 | 状態 | |", "|---|---|---|"]
    out += data_lines + [asset_line, hist_line, pl_line, an_line]
    if cr_line:
        out.append(cr_line)
    out += ["", "## 材料の中身", "",
            "先頭8件のうち、いくつ埋まっているか。"
            "ファイルが新しくても中身が空のことがある。", "",
            "| 対象 | 埋まり | |", "|---|---|---|"]
    out += content_lines

    from ledger_compare import health_table
    ledger_root = pathlib.Path(__file__).resolve().parents[1]
    out += health_table(ledger_root, ledger_root / 'build/ledger-buffer')
    text = "\n".join(out)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n")

    # 欠けていたら赤で終わる。緑のまま欠けているのが、いちばん困る。
    return 1 if (missing or stale or pl_bad) else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
