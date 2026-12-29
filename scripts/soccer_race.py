#!/usr/bin/env python3
"""サッカーの順位争いを、動画1本ぶんの材料にする。

なぜこの枠を作るのか:
  実測（8/11〜9/8、194本）でいちばん強いのは数字が主役の枠。

    成績ランキング   平均411再生 / 登録0.72（千再生あたり）
    現地の報道       272 / 0.15
    明日の注目試合   241 / 0.58
    コメント欄       112 / 0.00
    長編（コメント欄）  2 / 0.00

  MLBには進出争いの枠（postseason）があるが、サッカーには無い。
  10月にMLBのポストシーズンが終わると3月まではサッカーが主になるのに、
  サッカーは「明日の注目試合」1本だけだった。

  そして**順位争いは期間がいちばん長い。**MLBの進出争いは9〜10月の
  2か月だが、サッカーの順位争いは9月から5月まで材料があり続ける。

何を出すか:
  順位表を丸ごと読み上げても、20クラブの羅列は誰も追えない。
  見るのは**線の前後だけ**にする。

    ・CL圏内（4位）の内と外
    ・EL圏内（5位、リーグによって6位）
    ・残留（17位、18クラブなら15位）
    ・昇格（2部）

  線の前後・線をまたぐ差・昨日またいだかは cutline.py が持つ。
  ここは「どの大会のどの線を見るか」と「日本人選手がどこにいるか」。

いつから出すか:
  開幕直後は順位に意味が無い。全クラブが数試合しかしておらず、
  1勝の差が5位ぶん動く。notability_engine が AIに順位を渡す境目と
  同じ SOCCER_TABLE_MIN_MATCHES（5節）で切る。

  **足りない大会は ready を False にして返す。**黙って省くと、
  呼ぶ側は「データが無い」のか「まだ早い」のか区別できない。
"""

import argparse
import json
import pathlib
import sys
from datetime import date, datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import cutline  # noqa: E402

try:
    from notability_engine import (JP_PLAYERS_SOCCER, SOCCER_LEAGUE_NAME_JP,
                                   SOCCER_TABLE_MIN_MATCHES, club_name_jp)
except ImportError:                                     # pragma: no cover
    JP_PLAYERS_SOCCER, SOCCER_LEAGUE_NAME_JP = [], {}
    SOCCER_TABLE_MIN_MATCHES = 5

    def club_name_jp(name):
        return name


# 動画1本に入れる大会の数。
#
# **1本1大会にした（9/13）。**5大リーグとCLで6つあり、まとめると
# どのリーグの話か分からなくなる。節ごとに区切るなら、
# 「プレミアリーグ第5節が終わった」の1本にするのが自然。
MAX_COMPETITIONS = 1

# 大会の全節数。順位に意味が出る節を、ここから割合で決める。
#
# 20クラブの総当たり2回で38節、18クラブなら34節。
# **CLのリーグフェーズは36クラブだが8節しかない**（総当たりではなく、
# 各クラブが8試合だけ戦う形）。クラブ数からは出せないので持っておく。
TOTAL_ROUNDS = {"PL": 38, "PD": 38, "SA": 38, "BL1": 34, "FL1": 34,
                "CL": 8, "ELC": 46, "BL2": 34}

# 全体のどれだけ進めば、順位を扱ってよいか。
#
# **割合と、絶対の下限の両方で見る。**
#
#   割合 … 大会の長さが違うものに同じ節数を当てない。
#          一律5節だとCL（全8節）は12月まで出せない。
#   下限 … 節数が少なくても、試合数が少なすぎると順位表が
#          そもそも成り立たない。
#
# 下限を入れた理由は実物を見て分かった。**CL第1節の順位表は
# 勝点0・1・3の3種類しかなく、大半が同順位**だった。
# 「プレーオフ圏内（24位まで）: 22位 ／ 25位 → 差0」という、
# 読む側に意味が伝わらない形になる。
#
#   38節のリーグ … max(38÷8, 3) = 5節から
#   34節のリーグ … max(34÷8, 3) = 5節から
#   CL（8節）    … max(8÷8,  3) = 3節から
#
# CLの3節は10月下旬。国内リーグは9月末。**枠が動き出すのは9月末。**
ROUND_FRACTION = 8

# 順位表が成り立つ最低の試合数。
#
# 3試合あれば勝点は0〜9の範囲に散り、同順位の塊が解ける。
# 1〜2試合では「勝った組・引き分けた組・負けた組」でしかない。
MIN_ROUNDS_FLOOR = 3

# 節が終わったことの判定に、どれだけの猶予を持つか。
#
# 順延があると1クラブだけ遅れる。全クラブが揃うのを待つのが本筋だが、
# 長期の順延だとその節が永遠に終わらない。**いまは待つ。**
# 遅れているクラブが消化した時点で節が閉じる（min が増える）。
# 待ちすぎる日が出たら、ここに猶予を入れる。


def round_state(rows: list) -> dict:
    """その大会が、いま何節まで全クラブ終えているか。

    返すのは {"round": 4, "complete": True}。

    **min(played) がその大会の「終わった節」。**順延で1クラブだけ
    遅れていれば、そのクラブが消化するまで節は閉じない。
    complete は全クラブが同じ試合数かどうか。
    """
    played = [r.get("played") or 0 for r in rows if r.get("played") is not None]
    if not played:
        return {"round": 0, "complete": False}
    return {"round": min(played), "complete": min(played) == max(played)}


def min_round(code: str) -> int:
    """その大会で、何節から出してよいか。

    総節数を ROUND_FRACTION で割った数（切り上げ）。
    知らない大会は SOCCER_TABLE_MIN_MATCHES に倒す。
    """
    total = TOTAL_ROUNDS.get(code)
    if not total:
        return SOCCER_TABLE_MIN_MATCHES
    return max(-(-total // ROUND_FRACTION), MIN_ROUNDS_FLOOR)  # 切り上げ


def load_state(path: str = "data/soccer_race_state.json") -> dict:
    """大会ごとに、最後に出した節。"""
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def state_key(comp: dict) -> str:
    """出した節を覚えるときの鍵。**季を含める。**

    大会コードだけで覚えると、来季の第1節が「もう出した」ことになる。
    38節まで出したあとの `state["PL"] = 38` に対して、新しい季の
    第1節は 1 <= 38 なので、シーズンが丸ごと飛ぶ。
    """
    year = ((comp.get("season") or {}).get("year")
            if isinstance(comp.get("season"), dict) else None)
    code = comp.get("code") or ""
    return "%s:%s" % (code, year) if year else code


def season_over(comp: dict, today: date = None) -> bool:
    """その大会の季が終わっているか。

    **終わったあとも順位表は残る。**最終節が「全クラブ終えている」
    ままなので、節の条件だけ見ていると、6月も7月も
    「第38節が終わりました」と言い続けられる状態になる
    （出した節を覚えているので実際には止まるが、覚えを失えば出る）。

    終わりの日が分からない大会は、終わっていないものとして扱う。
    """
    season = comp.get("season")
    if not isinstance(season, dict):
        return False
    try:
        end = date.fromisoformat(str(season.get("end"))[:10])
    except (ValueError, TypeError):
        return False
    return (today or date.today()) > end


# 同じ大会の順位争いを、次に出すまで空ける日数。
#
# 延期分の消化で節が続けて閉じ、12/21と12/22に同じ題（ラ・リーガ・久保建英の
# EL圏内まで勝点4）が2日続けて出た。週に1回の節では必ず空く長さにする。
MIN_DAYS = 6


def day_key(key: str) -> str:
    """出した日を覚えるときの鍵。節の記録（key）と同じファイルに置く。"""
    return key + ":day"


def too_soon(state: dict, key: str, today: date = None) -> bool:
    """同じ大会を最近出したか。日付が無い・読めない時は止めない。"""
    try:
        last = date.fromisoformat(str(state.get(day_key(key)))[:10])
    except (ValueError, TypeError):
        return False
    now = today or datetime.now(timezone(timedelta(hours=9))).date()
    return 0 <= (now - last).days < MIN_DAYS


def remember(path: str, key: str, round_: int, today: date = None) -> dict:
    """投稿した節と日を記録する。"""
    state = load_state(path)
    state[key] = int(round_)
    state[day_key(key)] = (today or datetime.now(
        timezone(timedelta(hours=9))).date()).isoformat()
    pathlib.Path(path).write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def due(preview: dict, state: dict = None, today: date = None) -> list:
    """いま出すべき大会。**節が終わった大会だけ。**

    条件は3つ。
      ・その節を全クラブが終えている（順延中は待つ）
      ::最低節数を満たしている（国内リーグ5節、CL3節）
      ・前に出した節より進んでいる
      ・同じ大会を最近（MIN_DAYS 日以内に）出していない

    返すのは [{"code": "CL", "round": 1, "name_jp": ...}, ...]。
    日本人選手がいる大会を先に並べる。

    なぜ節で区切るか:
      「昨日から動いたか」で出すと、5大リーグとCLで6つあるので
      **ほぼ毎日どこかが動く。**しかも同じリーグの話を何度もする。
      節の終わりなら区切りに意味があり、題も
      「プレミアリーグ 第5節終了」と決まる。
    """
    state = state or {}
    jp_map = _jp_by_league()
    out = []
    for c in preview.get("competitions") or []:
        code = c.get("code") or ""
        rows = c.get("table") or []
        if not rows:
            continue
        if season_over(c, today):
            continue
        st = round_state(rows)
        # **「全クラブが同じ試合数」は求めない。**
        #
        # min(played) が「終わった節」なので、遅れているクラブがいれば
        # そこで節は進まない。順延を待つ役目は min が果たしている。
        #
        # そのうえで complete（min == max）も求めると、**次の節が
        # 始まった瞬間に出せなくなる。**9/20のラ・リーガは min=5 /
        # max=6 で、第5節は全クラブ終えているのに出なかった。
        # 5大リーグは週末に節が割れるので、min==max になる時間帯は
        # ほとんど無い。
        if st["round"] <= 0:
            continue
        if st["round"] < min_round(code):
            continue
        if st["round"] <= int(state.get(state_key(c)) or 0):
            continue
        if too_soon(state, state_key(c), today):
            continue
        out.append({"code": code, "round": st["round"],
                    "key": state_key(c),
                    "name_jp": (c.get("name_jp")
                                or SOCCER_LEAGUE_NAME_JP.get(code) or code),
                    "jp": bool(jp_map.get(code))})
    out.sort(key=lambda x: (-(1 if x["jp"] else 0), -x["round"]))
    return out

# 線の上下に何クラブずつ見せるか。
SPAN = 2

# その線まで、勝ち点で何点離れるまでを話として扱うか。
#
# **順位の差で切っていたのを、9/13に勝ち点の差へ変えた。**
#
# 本番で初めて分かった。ラ・リーガが6試合まで進んだ日、
# 久保建英のレアル・ソシエダは11位。線（CL圏内は4位、EL圏内は5位）
# からは6〜7つ離れているので「遠すぎる」として落としていた。
#
# ところが勝ち点で見ると、
#
#     4位 セビージャ        勝点10
#     5位 レアル・ベティス   勝点 9
#    11位 レアル・ソシエダ   勝点 7   ← 久保建英
#
# **EL圏内まで勝点2、CL圏内まで勝点3。1勝で届く距離だった。**
# 9月は全体が詰まっていて、順位が6つ違っても勝ち点は2しか
# 違わない。順位の差で切ると、いちばん話になる時期に何も
# 出せなくなる。
#
# 6点は2勝ぶん。シーズンが進めば順位差と勝ち点差は一緒に
# 広がるので、終盤は自然に落ちる。
MAX_POINT_GAP = 6

# 残留争いを出し始める節。
#
# 9月に「残留争い」と言っても、まだ38節のうち4節しか終わっていない。
# 数字としては最下位でも、それは順位争いではない。
# 折り返し（19節）を過ぎてから出す。
RELEGATION_FROM = 19


def _unavailable() -> set:
    """いま出られないと公表されている選手。

    **順位表に名前があるのは事実でも、題に出すと釣りになる。**
    9/13の実行で「9位 ブライトン 三笘薫（EL圏内まで勝点1）」が
    材料に入った。三笘薫は今季まだ1分も出ていない（ハムストリングの
    怪我、プレミアリーグ公式が復帰見込みを10月10日と公表）。

    順位表からは消さない（そのクラブに所属しているのは本当）。
    題と1枚目に選ばないだけにする。

    取れない日は空。誰も止めない。
    """
    try:
        import soccer_availability
        return set(soccer_availability.unavailable(
            soccer_availability.load()))
    except Exception:                                   # noqa: BLE001
        return set()


def _out_note(name: str) -> str:
    """出られない理由。公式の発表をそのまま。"""
    try:
        import soccer_availability
        x = (soccer_availability.load().get("players") or {}).get(name) or {}
        return x.get("reason") or ""
    except Exception:                                   # noqa: BLE001
        return ""


def _jp_by_league() -> dict:
    """リーグごとの、日本人選手と所属クラブ。"""
    out = {}
    for p in JP_PLAYERS_SOCCER:
        code = p.get("league")
        if not code:
            continue
        out.setdefault(code, []).append(
            {"name": p.get("name_jp") or p.get("name_en"),
             "club_jp": p.get("team_jp") or "",
             "match": (p.get("match") or "").lower()})
    # チャンピオンズリーグは国内リーグをまたぐので、全員をクラブ名で当てる。
    # 名簿の league は国内リーグだけで、CLの回に日本人選手が1人も出なかった（12/29）。
    out["CL"] = [p for players in list(out.values()) for p in players]
    return out


def line_words(race: dict) -> str:
    """選んだ大会で実際に見せる境目の言葉。CLに「CL圏内・EL圏内」と書かないため。"""
    picked = race.get("picked") or []
    words = [ln["label"] for c in (race.get("competitions") or [])
             if c.get("code") in picked for ln in (c.get("lines") or [])]
    return "・".join(dict.fromkeys(words))


def _norm(name: str) -> str:
    """クラブ名の突き合わせ用。記号と空白を落として小文字に。

    名簿の match は "crystalpalace" のような詰めた形。
    APIは "Crystal Palace FC" を返す。
    """
    low = (name or "").lower()
    for word in (" fc", "fc ", " afc", "afc ", " cf", " ac ", " as ",
                 " ss ", " us ", " sc ", " club", " calcio"):
        low = low.replace(word, " ")
    return "".join(ch for ch in low if ch.isalnum())


def phrase(near: dict) -> str:
    """線までの差を、そのまま読める言い方にする。

    **画面と読み上げで別々に組み立てない。**呼び名と数字が
    食い違うと、どちらが本当なのか見ている側には確かめようがない。
    成績の回で同じことを一度やっている（順位を別々に並べ替えて
    「1位 34点、3位 44点」と表示した事故）。

    差0は「まで勝点0」と書くと意味が通らない。勝ち点では並んでいて
    得失点差で下、という状態なので、そう言う。
    """
    if not near or not near.get("label"):
        return ""
    label, diff = near["label"], near.get("diff")
    if diff is None:
        return ""
    if near.get("side") == "inside":
        if diff == 0:
            return f"{label}だが、すぐ下と勝点で並んでいる"
        return f"{label}。落ちるまで勝点{diff}"
    if diff == 0:
        return f"{label}と勝点で並んでいる"
    return f"{label}まで勝点{diff}"


def jp_in_table(rows: list, players: list, code: str = "",
                played: int = 99) -> list:
    """順位表のどこに日本人選手がいるか。

    **順位も一緒に返す。**「リバプールに遠藤航が所属」だけでは
    順位争いの話にならない。「6位のリバプールに遠藤航」と言えて
    はじめて、その日の順位表の話になる。

    さらに、そのクラブから各線までの勝ち点差も付ける。
    線の前後に日本人選手がいない日でも、「9位のレアル・ソシエダは
    CL圏内まで勝ち点5」と言えば順位争いの話のまま名前を出せる。
    """
    out = []
    for row in rows:
        key = _norm(row.get("team", ""))
        if not key:
            continue
        for p in players:
            m = p.get("match") or ""
            if not m or (m not in key and key not in m):
                continue
            near = []
            for at, label in cutline.lines_for(code):
                # 残留は折り返しを過ぎてから。build_lines と同じ境目。
                # 3節で「残留から落ちるまで勝点1」と言っても、
                # それはまだ順位争いではない。
                if label == "残留" and played < RELEGATION_FROM:
                    continue
                d = cutline.distance_to(rows, at, row.get("team", ""))
                if not d:
                    continue
                # 線から遠すぎるものは話にしない。**勝ち点で見る。**
                # 順位の差で見ると、全体が詰まっている時期に
                # 1勝で届く相手まで落としてしまう。
                if (d.get("diff") or 0) > MAX_POINT_GAP:
                    continue
                near.append({**d, "label": label})
            out.append({"name": p["name"],
                        "club_jp": p.get("club_jp") or club_name_jp(
                            row.get("team", "")),
                        "position": row.get("position"),
                        "points": row.get("points"),
                        # いま出られない選手。順位表には残すが、
                        # 題と1枚目には選ばない（lead が見る）。
                        "out": p["name"] in _unavailable(),
                        "out_note": _out_note(p["name"]),
                        # 近い線から順に。いちばん近い線がその選手の話になる。
                        "lines": [{**x, "text": phrase(x)}
                                  for x in sorted(near,
                                                  key=lambda y: y["diff"])]})
    return out


def _jp_names(rows: list, players: list) -> set:
    """その並びに含まれるクラブの、日本人選手の名前。"""
    names = set()
    for row in rows:
        key = _norm(row.get("team", ""))
        for p in players:
            m = p.get("match") or ""
            if m and (m in key or key in m):
                names.add(p["name"])
    return names


def _row_out(row: dict, players: list) -> dict:
    """画面に出す1クラブぶん。クラブ名は日本語表記にする。"""
    jp = sorted(_jp_names([row], players))
    return {"position": row.get("position"),
            "team": club_name_jp(row.get("team", "")),
            "team_en": row.get("team", ""),
            "played": row.get("played"),
            "points": row.get("points"),
            "gf": row.get("gf"),
            "ga": row.get("ga"),
            "jp": jp}


def build_lines(rows: list, code: str, played: int, players: list,
                before: list = None) -> list:
    """その大会の、見る価値がある線だけを返す。"""
    out = []
    for at, label in cutline.lines_for(code):
        if at >= len(rows):
            continue
        # 残留争いは折り返しを過ぎてから。
        if label == "残留" and played < RELEGATION_FROM:
            continue
        around = cutline.around(rows, at, span=SPAN)
        gap = cutline.gap(rows, at)
        if not gap:
            continue
        moved = cutline.moved(rows, before or [], at) if before else {}
        out.append({
            "at": at,
            "label": label,
            "inside": [_row_out(r, players) for r in around["inside"]],
            "outside": [_row_out(r, players) for r in around["outside"]],
            "diff": gap.get("diff"),
            "moved": moved,
            # その線のまわりに日本人選手がいるか。
            # **いる線を先に出す。**題にも名前を出したい。
            "jp": sorted(_jp_names(around["inside"] + around["outside"],
                                   players)),
        })
    return out


def build(preview: dict, before: dict = None, only: str = "") -> dict:
    """順位争いの材料。preview は data/soccer_preview.json の中身。

    before は前日の同じファイル。渡せば「昨日から線をまたいだクラブ」
    が入る。無い日は moved が空になる（「変化なし」ではなく
    「分からない」なので、cutline 側で空を返す）。

    only に大会コードを渡すと、その大会だけを picked に入れる。
    **1本1大会**にするため（節ごとに区切るなら、「プレミアリーグ
    第5節が終わった」の1本にするのが自然）。
    """
    jp_map = _jp_by_league()
    prev_tables = {}
    for c in (before or {}).get("competitions") or []:
        if c.get("code"):
            prev_tables[c["code"]] = c.get("table") or []

    comps = []
    for c in preview.get("competitions") or []:
        code = c.get("code") or ""
        rows = c.get("table") or []
        players = jp_map.get(code, [])
        played = max((r.get("played") or 0) for r in rows) if rows else 0
        ready = bool(rows) and played >= min_round(code)
        st = round_state(rows)
        entry = {
            "code": code,
            # 何節まで全クラブが終えているか。題に使う。
            "round": st["round"],
            "round_complete": st["complete"],
            "name_jp": (c.get("name_jp")
                        or SOCCER_LEAGUE_NAME_JP.get(code) or code),
            "played": played,
            "clubs": len(rows),
            "ready": ready,
            "jp": (jp_in_table(rows, players, code, played)
                   if rows else []),
            "lines": [],
        }
        if ready:
            entry["lines"] = build_lines(rows, code, played, players,
                                         prev_tables.get(code))
        comps.append(entry)

    # 出す順。日本人選手がいる大会を先に、次に節が進んでいる大会。
    #
    # 実測では題に日本人選手の名前がある動画が平均395再生、
    # 無い動画が192再生。**先頭に来た大会が題になる**ので、
    # そこに名前があるかで倍ちがう。
    ready = [c for c in comps if c["ready"] and c["lines"]]
    if only:
        ready = [c for c in ready if c["code"] == only]
    ready.sort(key=lambda c: (-(1 if c["jp"] else 0), -c["played"]))

    # 昨日から動いた大会の数。
    #
    # **順位は毎日は変わらない。**試合があった日にだけ変わる。
    # 欧州5大リーグは週2回（週末と、水曜か木曜）が基本で、
    # 間の日は順位表がそのまま残る。「昨日と同じ表」を出しても
    # 見る理由が無い。
    #
    # ここで数えておけば、呼ぶ側が「動いた日だけ出す」を選べる。
    # 0 は「動いていない」で、**「分からない」とは違う**
    # （前日の記録が無い日は moved が空になり、ここも0になるので、
    #  呼ぶ側は have_before も一緒に見ること）。
    moved_count = sum(
        1 for c in ready
        for ln in (c.get("lines") or [])
        if (ln.get("moved") or {}).get("in")
        or (ln.get("moved") or {}).get("out"))

    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        # 画面と読み上げに出す日付。
        #
        # **これは日本時間の「今日」。**成績の回は米国日付を1日ずらして
        # JSTに直すが（recap_day）、順位表は「いまの順位」なので
        # ずらす相手がいない。date_jst を入れておかないと、
        # 読む側が米国日付とみなして1日進める。
        "date_jst": datetime.now(timezone(timedelta(hours=9)))
                            .date().isoformat(),
        "source_at": preview.get("generated_at"),
        "competitions": comps,
        # 動画に使うぶんだけを、使う順に。
        "picked": [c["code"] for c in ready[:MAX_COMPETITIONS]],
        # 昨日から線をまたいだクラブがいた線の数。
        "moved_count": moved_count,
        # 前日の順位表を持っていたか。**moved_count が0のとき、
        # 「動かなかった」のか「比べられなかった」のかを区別する。**
        "have_before": bool(prev_tables),
    }


def lead(race: dict):
    """その回の1枚目と題に置く選手。**線にいちばん近い日本人選手。**

    「久保建英、CL圏内まで勝点2」なら、順位争いの話のまま名前を
    出せる。実測では題に日本人選手の名前がある動画が平均290再生、
    無い動画が171再生。

    返すのは (選手, いちばん近い線, 大会名)。いなければ None。

    **画面と題で同じ選手を出す。**別々に選ぶと、題の名前と
    1枚目の名前が違う日ができる（成績の回で一度やっている）。
    """
    best = None
    by_code = {c["code"]: c for c in (race.get("competitions") or [])}
    for code in (race.get("picked") or []):
        for x in (by_code.get(code, {}).get("jp") or []):
            near = (x.get("lines") or [{}])[0]
            if not near.get("text"):
                continue
            # **いま出られない選手を題と1枚目に出さない。**
            # 所属は事実だが、1か月出られないと公表されている選手を
            # 立てるのは釣りになる。9/13に三笘薫でそうなりかけた。
            if x.get("out"):
                continue
            if best is None or near["diff"] < best[1]["diff"]:
                best = (x, near, by_code[code].get("name_jp", ""))
    return best


def title_of(race: dict) -> str:
    """YouTubeの題。**中身と違う題で出さない。**

    線に近い日本人選手がいる日はその人から、いない日は大会名から。
    どちらも作れない日は空を返す（呼ぶ側が既定の題に落とす）。
    """
    got = lead(race)
    if got:
        who, near, comp_jp = got
        # リーグ名を先に置く（11/10 Argon：伸びた「セリエA 順位争い｜…」の形。
        # 10/25〜11/7 で順位争いの最上位 546再生はリーグ名が先頭）。
        return "%s 順位争い｜%sの%sは%s" % (
            comp_jp, who["name"], who["club_jp"], near["text"])
    names = [c.get("name_jp", "") for c in (race.get("competitions") or [])
             if c.get("code") in (race.get("picked") or [])]
    if names:
        return "%s 順位争い｜%sの境目" % (
            "・".join(names[:2]), line_words(race) or "順位")
    return ""


def summary(data: dict) -> str:
    """実行ページに出す1本ぶんの中身。"""
    lines = []
    picked = data.get("picked") or []
    lines.append("## サッカーの順位争い")
    lines.append("")
    if not picked:
        lines.append("出せる大会がありません。"
                     f"（{SOCCER_TABLE_MIN_MATCHES}節未満の大会は出しません）")
    for c in data.get("competitions") or []:
        mark = "◯" if c["code"] in picked else "－"
        note = "" if c["ready"] else f"（{c['played']}節なのでまだ出しません）"
        lines.append(f"{mark} **{c['name_jp']}** {c['played']}節"
                     f" {c['clubs']}クラブ{note}")
        for ln in c.get("lines") or []:
            inside = c and ln["inside"][-1] if ln["inside"] else None
            outside = ln["outside"][0] if ln["outside"] else None
            if inside and outside:
                lines.append(
                    f"   - {ln['label']}（{ln['at']}位まで）: "
                    f"{inside['position']}位 {inside['team']} 勝点"
                    f"{inside['points']} ／ {outside['position']}位 "
                    f"{outside['team']} 勝点{outside['points']}"
                    f" → 差{ln['diff']}")
            mv = ln.get("moved") or {}
            if mv.get("in") or mv.get("out"):
                lines.append(f"     昨日から: 入 {'・'.join(mv.get('in') or [])}"
                             f" / 出 {'・'.join(mv.get('out') or [])}")
        for x in (c.get("jp") or [])[:6]:
            near = (x.get("lines") or [{}])[0]
            note = near.get("text") or ""
            mark = "　※出場不可" if x.get("out") else ""
            lines.append(f"   - {x['position']}位 {x['club_jp']}"
                         f" {x['name']} 勝点{x['points']}"
                         + (f"（{note}）" if note else "") + mark)
    return "\n".join(lines)


def v4_program(data):
    import soccer_slots_v4
    return soccer_slots_v4.race_program(data) if soccer_slots_v4.enabled() else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="data/soccer_preview.json")
    ap.add_argument("--before", default="",
                    help="前日の soccer_preview.json（昨日の動きを出す）")
    ap.add_argument("--out", default="data/soccer_race.json")
    ap.add_argument("--only", default="",
                    help="この大会だけを使う（PL / CL など）")
    ap.add_argument("--due", action="store_true",
                    help="いま節が終わった大会を1行ずつ出して終わる")
    ap.add_argument("--remember", nargs=2, metavar=("KEY", "ROUND"),
                    help="投稿した節と日を記録して終わる")
    ap.add_argument("--state", default="data/soccer_race_state.json",
                    help="大会ごとに最後に出した節の記録")
    args = ap.parse_args()

    if args.remember:
        print("記録しました:", remember(args.state, *args.remember))
        return 0

    src = pathlib.Path(args.preview)
    preview = json.loads(src.read_text(encoding="utf-8"))

    # 前日の順位表。**「昨日またいだか」がこの枠の主題。**
    #
    # MLBの進出争い（postseason.py）と同じ形で退避する。
    # 同じ日に2回走らせても上書きしないよう、日付で見る。
    # 前日ぶんが無い日は moved が空になる（cutline 側で
    # 「変化なし」と「分からない」を分けてある）。
    before = {}
    if args.before:
        p = pathlib.Path(args.before)
        if p.exists():
            try:
                before = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                before = {}
    else:
        prev_path = src.with_name(src.stem + "_prev.json")
        today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
        from sports_dates import jst_day
        stamp = jst_day(preview.get("generated_at"))
        if prev_path.exists():
            try:
                before = json.loads(prev_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                before = {}
        # 今日ぶんを次回のために取っておく。取り込み元が今日のもの
        # であるときだけ（古い記録で上書きしない）。
        if stamp == today:
            try:
                prev_path.write_text(
                    json.dumps(preview, ensure_ascii=False, indent=2),
                    encoding="utf-8")
            except OSError as e:                        # noqa: BLE001
                print(f"[warn] 前日ぶんを残せません: {e}", file=sys.stderr)

    # 節が終わった大会を調べるだけのとき。ワークフローが
    # 「今日は出すか、どの大会か」を決めるのに使う。
    if args.due:
        # 4列目は、出した節を覚えるときの鍵（季を含む）。
        # ワークフローはこれをそのまま記録する。
        for x in due(preview, load_state(args.state)):
            print("%s	%d	%s	%s"
                  % (x["code"], x["round"], x["name_jp"], x["key"]))
        return 0

    data = build(preview, before, only=args.only)
    data['short_content_version'] = '1108'
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(summary(data))
    print(f"\n[done] {out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
