#!/usr/bin/env python3
"""サッカーの順位争いの材料が、嘘にならないか。

なぜ検査が要るのか:
  順位の話は**ずれたらすぐ嘘になる。**「CL圏内」と言いながら
  圏外のクラブを映す、「残留圏外」と言いながら17位のクラブを出す、
  といった間違いは、順位表を見れば誰でも分かってしまう。

  実際 cutline を添字で切っていたとき、17位が2クラブいる日に
  「17位のトッテナムは残留圏外」と出ていた。9/11の実データでは
  6大会のうち5つで同順位が起きていた。
"""

import pathlib
import sys
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import soccer_race as sr  # noqa: E402
from checks_report import check, section, done  # noqa: E402


def table(code, pts, played=6, teams=None):
    """順位表。勝点を上から渡す。同順位は position を明示する。"""
    names = teams or ["Club %d" % (i + 1) for i in range(len(pts))]
    return [{"position": i + 1, "team": names[i], "points": p,
             "played": played, "won": 0, "draw": 0, "lost": 0,
             "gf": 0, "ga": 0}
            for i, p in enumerate(pts)]


PL_TEAMS = ["Manchester City FC", "Arsenal FC", "Chelsea FC",
            "Newcastle United FC", "Aston Villa FC", "Liverpool FC",
            "Everton FC", "Brentford FC", "Leeds United FC",
            "Brighton & Hove Albion FC"]


def preview(code, pts, played=6, teams=None, name="プレミアリーグ"):
    return {"generated_at": "2026-09-11T00:00:00Z",
            "competitions": [{"code": code, "name_jp": name,
                              "table": table(code, pts, played, teams)}]}


section("節が足りない大会は出さない")
# 開幕直後は順位に意味が無い。**黙って省くと「データが無い」のか
# 「まだ早い」のか区別できない**ので、ready を False にして返す。
d = sr.build(preview("PL", [9, 7, 6, 5, 4, 3], played=3))
check("3節では出さない", d["competitions"][0]["ready"], False)
check("使う大会に入らない", d["picked"], [])
check("節の数は返す", d["competitions"][0]["played"], 3)

d = sr.build(preview("PL", [14, 12, 11, 10, 8, 7], played=6))
check("6節なら出す", d["competitions"][0]["ready"], True)
check("使う大会に入る", d["picked"], ["PL"])

section("線の前後")
c = d["competitions"][0]
lines = {ln["label"]: ln for ln in c["lines"]}
check("CL圏内の線がある", "CL圏内" in lines, True)
check("圏内の最後は4位", lines["CL圏内"]["inside"][-1]["position"], 4)
check("圏外の最初は5位", lines["CL圏内"]["outside"][0]["position"], 5)
check("線をまたぐ差", lines["CL圏内"]["diff"], 2)
# 9月に「残留争い」と言っても、38節のうち6節しか終わっていない。
check("残留は折り返し前には出さない", "残留" in lines, False)

d19 = sr.build(preview("PL", list(range(40, 20, -1)), played=20))
check("折り返しを過ぎたら残留も出す",
      "残留" in {ln["label"] for ln in d19["competitions"][0]["lines"]},
      True)

section("クラブ名は日本語表記")
d = sr.build(preview("PL", [14, 12, 11, 10, 8, 7, 6, 5, 4, 3],
                     played=6, teams=PL_TEAMS))
c = d["competitions"][0]
names = [r["team"] for ln in c["lines"] for r in ln["inside"] + ln["outside"]]
check("英語名が残っていない",
      [n for n in names if any(ch.isascii() and ch.isalpha() for ch in n)],
      [])

section("日本人選手と、その線までの差")
# リバプール6位、ブライトン10位、リーズ9位。
jp = {x["name"]: x for x in c["jp"]}
check("リバプールの遠藤航が入る", "遠藤航" in jp, True)
check("順位も返す", jp["遠藤航"]["position"], 6)
check("クラブ名は日本語", jp["遠藤航"]["club_jp"], "リバプール")
check("線までの差が付く", bool(jp["遠藤航"].get("lines")), True)
# **言い方は1か所で作る。**画面と読み上げで別々に組み立てると
# 食い違う（成績の回で一度起きている）。
check("そのまま読める形の文が付く",
      bool(jp["遠藤航"]["lines"][0].get("text")), True)

section("言い方")
check("圏外で差あり",
      sr.phrase({"label": "CL圏内", "side": "outside", "diff": 3}),
      "CL圏内まで勝点3")
# 差0で「まで勝点0」は意味が通らない。勝点では並んでいて
# 得失点差で下、という状態。
check("圏外で差0",
      sr.phrase({"label": "EL圏内", "side": "outside", "diff": 0}),
      "EL圏内と勝点で並んでいる")
check("圏内で差あり",
      sr.phrase({"label": "CL圏内", "side": "inside", "diff": 2}),
      "CL圏内。落ちるまで勝点2")
check("圏内で差0",
      sr.phrase({"label": "残留", "side": "inside", "diff": 0}),
      "残留だが、すぐ下と勝点で並んでいる")
check("材料が無ければ空", sr.phrase({}), "")
check("差が欠けていれば空",
      sr.phrase({"label": "CL圏内", "side": "inside"}), "")

section("線から遠すぎる話はしない（勝ち点で見る）")
# **9/13に順位の差から勝ち点の差へ変えた。**本番で初めて分かった。
# ラ・リーガ6節の日、久保建英のレアル・ソシエダは11位で、線
# （CL圏内4位・EL圏内5位）から6〜7つ離れていた。だが勝ち点では
#
#     4位 セビージャ      勝点10
#     5位 レアル・ベティス 勝点 9
#    11位 レアル・ソシエダ 勝点 7
#
# EL圏内まで勝点2、CL圏内まで勝点3。**1勝で届く距離**だった。
# 順位で切ると、いちばん話になる時期に何も出せない。
_tight = {"generated_at": "2026-09-13T00:00:00Z", "competitions": [{
    "code": "PD", "name_jp": "ラ・リーガ",
    "table": [
        {"position": 1, "team": "FC Barcelona", "points": 12, "played": 6,
         "gf": 0, "ga": 0},
        {"position": 2, "team": "Real Madrid CF", "points": 12, "played": 6,
         "gf": 0, "ga": 0},
        {"position": 3, "team": "Deportivo Alaves", "points": 10,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 4, "team": "Sevilla FC", "points": 10, "played": 6,
         "gf": 0, "ga": 0},
        {"position": 5, "team": "Real Betis Balompie", "points": 9,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 6, "team": "RC Deportivo La Coruna", "points": 8,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 7, "team": "RCD Espanyol", "points": 7, "played": 6,
         "gf": 0, "ga": 0},
        {"position": 8, "team": "Athletic Club", "points": 7, "played": 6,
         "gf": 0, "ga": 0},
        {"position": 9, "team": "Atletico de Madrid", "points": 7,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 10, "team": "Real Racing Club", "points": 7,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 11, "team": "Real Sociedad de Futbol", "points": 7,
         "played": 6, "gf": 0, "ga": 0},
        {"position": 12, "team": "CA Osasuna", "points": 6, "played": 6,
         "gf": 0, "ga": 0},
    ]}]}
_d = sr.build(_tight)
_jp = {x["name"]: x for x in _d["competitions"][0]["jp"]}
check("11位でも勝点2差なら出す",
      bool(_jp.get("久保建英", {}).get("lines")), True)
check("いちばん近い線はEL圏内",
      _jp["久保建英"]["lines"][0]["label"], "EL圏内")
check("差は勝点2", _jp["久保建英"]["lines"][0]["diff"], 2)
check("言い方も正しい", _jp["久保建英"]["lines"][0]["text"],
      "EL圏内まで勝点2")
# 勝ち点で離れていれば落とす。
_far = {"generated_at": "2026-09-13T00:00:00Z", "competitions": [{
    "code": "PD", "name_jp": "ラ・リーガ",
    "table": [{"position": i, "team": "T%d" % i, "points": 40 - 3 * i,
               "played": 20, "gf": 0, "ga": 0} for i in range(1, 13)]
    + [{"position": 13, "team": "Real Sociedad de Futbol", "points": 1,
        "played": 20, "gf": 0, "ga": 0}]}]}
_far_jp = {x["name"]: x for x in sr.build(_far)["competitions"][0]["jp"]}
check("勝ち点で離れていれば落とす",
      _far_jp.get("久保建英", {}).get("lines"), [])
check("上限は定数", sr.MAX_POINT_GAP, 6)

section("順位が離れていても勝ち点が近ければ出す（旧・順位差の検査）")
# 16位のクラブに「CL圏内まで勝点6」と言っても、間に12クラブいる。
far = sr.build(preview(
    "PL", [20, 19, 18, 17, 16, 15, 14, 13, 12, 11,
           10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
    played=10,
    teams=["T%d" % i for i in range(1, 16)] + [
        "Brighton & Hove Albion FC", "Liverpool FC", "Leeds United FC",
        "T19", "T20"]))
_far_jp = {x["name"]: x for x in far["competitions"][0]["jp"]}
check("16位のクラブに上位の線を付けない",
      _far_jp.get("三笘薫", {}).get("lines"), [])
check("それでも順位表には出る", _far_jp.get("三笘薫", {}).get("position"), 16)

section("昨日からの動き")
now = preview("PL", [14, 12, 11, 10, 8, 7], played=6,
              teams=["A", "B", "C", "D", "E", "F"])
before = preview("PL", [14, 12, 11, 10, 8, 7], played=5,
                 teams=["A", "B", "C", "E", "D", "F"])
d = sr.build(now, before)
mv = {ln["label"]: ln["moved"] for ln in d["competitions"][0]["lines"]}
check("CL圏内に入ったクラブ", mv["CL圏内"]["in"], ["D"])
check("出たクラブ", mv["CL圏内"]["out"], ["E"])
# **「変化なし」と「昨日の記録が無い」を混ぜない。**
d0 = sr.build(now)
check("昨日の記録が無い日は空",
      [ln["moved"] for ln in d0["competitions"][0]["lines"]][0], {})


section("動いた日かどうかを数える")
# **順位は毎日は変わらない。**欧州5大リーグは週2回が基本で、間の日は
# 昨日と同じ表になる。同じ表をもう一度出しても見る理由が無いので、
# 呼ぶ側が「動いた日だけ出す」を選べるようにしておく。
_now = preview("PD", [14, 12, 11, 10, 8, 7], played=6,
               teams=["A", "B", "C", "D", "E", "F"], name="ラ・リーガ")
_before = preview("PD", [14, 12, 11, 10, 8, 7], played=5,
                  teams=["A", "B", "C", "E", "D", "F"], name="ラ・リーガ")
_moved = sr.build(_now, _before)
check("線をまたいだ日は数が立つ", _moved["moved_count"] >= 1, True)
check("前日の記録を持っていた", _moved["have_before"], True)

_same = sr.build(_now, _now)
check("動かなかった日は0", _same["moved_count"], 0)
check("それでも前日の記録は持っている", _same["have_before"], True)

# **「動かなかった」と「分からない」を混ぜない。**
# 前日の記録が無い日は、動いたかどうかが分からないだけ。
_no_before = sr.build(_now)
check("前日の記録が無い日は0", _no_before["moved_count"], 0)
check("だが持っていないことが分かる", _no_before["have_before"], False)

section("出す順")
# 題に日本人選手の名前があると平均395再生、無いと192再生。
# **先頭に来た大会が題になる**ので、名前がある大会を先に。
two = {"generated_at": "x", "competitions": [
    {"code": "PD", "name_jp": "ラ・リーガ",
     "table": table("PD", [14, 12, 11, 10, 8, 7], 6,
                    ["Real Madrid CF", "FC Barcelona", "Sevilla FC",
                     "Real Betis Balompié", "Villarreal CF",
                     "Athletic Club"])},
    {"code": "PL", "name_jp": "プレミアリーグ",
     "table": table("PL", [14, 12, 11, 10, 8, 7], 6, PL_TEAMS[:6])},
]}
d = sr.build(two)
check("日本人選手がいる大会を先に", d["picked"][0], "PL")


section("画面と読み上げで、差の言い方が同じか")
# **別々に組み立てない。**画面が「勝点で並んでいる」で読み上げが
# 「0点差」になると、どちらが本当か見ている側には確かめようがない。
import generate_morning_short as gms  # noqa: E402

check("差0", gms.race_gap_text(0), "勝点で並んでいる")
check("差あり", gms.race_gap_text(2), "勝点2差")
check("負の差も絶対値で", gms.race_gap_text(-2), "勝点2差")
check("材料が無ければ空", gms.race_gap_text(None), "")

section("順位争いの読み上げ")
_race = sr.build(preview("PD", [14, 12, 11, 10, 8, 7], played=6,
                         teams=["Real Madrid CF", "FC Barcelona",
                                "Sevilla FC", "Real Sociedad de Futbol",
                                "Villarreal CF", "Athletic Club"],
                         name="ラ・リーガ"))
_n = gms.build_narration({"race": _race, "date_jst": "2026-09-13",
                          "players": [], "voices": {}, "buzz": [],
                          "talk": {}, "reporters": {}},
                         mode="soccer_race")
_kinds = [x["kind"] for x in _n["segments"]]
check("順位争いの画面が入る", "race_line" in _kinds, True)
check("日本人選手の画面が入る", "race_japanese" in _kinds, True)
_line = next(x for x in _n["segments"] if x["kind"] == "race_line")
check("線の名前を言う", "CL圏内" in _line["text"], True)
# 差の言い方が画面と同じ関数から来ているか。
check("差の言い方が揃っている",
      any(gms.race_gap_text(l["diff"]) in _line["text"]
          for c in _race["competitions"] for l in (c.get("lines") or [])),
      True)

# **日付をずらさない。**成績の回は米国日付を1日進めてJSTにするが、
# 順位表は「いまの順位」なので、ずらす相手がいない。
check("date_jst を持っている", "date_jst" in _race, True)
_intro = _n["segments"][0]["text"]
check("渡した日付がそのまま出る", "9月13日" in _intro, True)


section("いま出られない選手を題と1枚目に出さない")
# 9/13の実行で「9位 ブライトン 三笘薫（EL圏内まで勝点1）」が材料に
# 入った。**三笘薫は今季まだ1分も出ていない**（ハムストリングの
# 怪我、プレミアリーグ公式が復帰見込みを10月10日と公表）。
# 所属は事実なので順位表からは消さないが、題と1枚目に立てるのは釣り。
_pl = {"generated_at": "2026-09-13T00:00:00Z", "competitions": [{
    "code": "PL", "name_jp": "プレミアリーグ",
    "table": [{"position": i, "team": t, "points": 20 - i, "played": 6,
               "gf": 0, "ga": 0}
              for i, t in enumerate(
                  ["Manchester City FC", "Arsenal FC", "Chelsea FC",
                   "Newcastle United FC", "Aston Villa FC",
                   "Brighton & Hove Albion FC", "Liverpool FC"], 1)]}]}
_built = sr.build(_pl)
_jp = {x["name"]: x for x in _built["competitions"][0]["jp"]}
if "三笘薫" in _jp:
    check("順位表には残す", _jp["三笘薫"]["position"], 6)
    check("出られない印が付く", _jp["三笘薫"].get("out"), True)
    check("理由も残す",
          "Hamstring" in (_jp["三笘薫"].get("out_note") or ""), True)
    _lead = sr.lead(_built)
    check("題と1枚目には選ばない",
          _lead is None or _lead[0]["name"] != "三笘薫", True)
else:
    print("ok  三笘薫が名簿から引けないため、この検査は飛ばします")
# ふつうに出ている選手には印が付かない。
# 実際の出場可否の資料に頼らない（12/17、遠藤航が本当に負傷し1/30まで離脱と
# 出て、この検査が main で赤になった）。誰も離脱していない日を作って確かめる。
_orig_unavailable = sr._unavailable
sr._unavailable = lambda: {"三笘薫"}
try:
    _jp_fit = {x["name"]: x for x in sr.build(_pl)["competitions"][0]["jp"]}
finally:
    sr._unavailable = _orig_unavailable
if "遠藤航" in _jp_fit:
    check("出ている選手に印は付かない", _jp_fit["遠藤航"].get("out"), False)
else:
    print("ok  遠藤航が名簿から引けないため、この検査は飛ばします")
# **材料が取れない日は誰にも印を付けない**（名前が丸ごと消えるのを避ける）。
check("材料が無い日は空", isinstance(sr._unavailable(), set), True)


section("節の終わりで出す")
# **「昨日から動いたか」では6大会あるのでほぼ毎日出る。**しかも
# 同じリーグの話を何度もする。節の終わりなら区切りに意味があり、
# 題も「プレミアリーグ 第5節終了」と決まる。
def table_mixed(code, played_list, name="リーグ"):
    return {"generated_at": "2026-09-13T00:00:00Z", "competitions": [{
        "code": code, "name_jp": name,
        "table": [{"position": i + 1, "team": "T%d" % (i + 1),
                   "points": 30 - i, "played": p, "gf": 0, "ga": 0}
                  for i, p in enumerate(played_list)]}]}

_done = sr.round_state([{"played": 5}, {"played": 5}, {"played": 5}])
check("全クラブ同じなら節は完了", (_done["round"], _done["complete"]),
      (5, True))
_mid = sr.round_state([{"played": 4}, {"played": 5}, {"played": 5}])
check("1クラブ遅れていれば進行中", (_mid["round"], _mid["complete"]),
      (4, False))
check("空の順位表", sr.round_state([]), {"round": 0, "complete": False})

section("何節から出してよいか")
# **割合と絶対の下限の両方で見る。**一律5節だとCL（全8節）は
# 12月まで出せない。かといって割合だけだとCLは1節からになり、
# **1節の順位表は勝点0・1・3の3種類しかなく大半が同順位**になる。
check("38節のリーグは5節から", sr.min_round("PL"), 5)
check("34節のリーグも5節から", sr.min_round("BL1"), 5)
check("CL（全8節）は3節から", sr.min_round("CL"), 3)
check("知らない大会は既定", sr.min_round("XX"),
      sr.SOCCER_TABLE_MIN_MATCHES)
check("下限は定数", sr.MIN_ROUNDS_FLOOR, 3)

section("いま出すべき大会")
check("節が終わっていなければ出さない",
      sr.due(table_mixed("PL", [4, 5, 5])), [])
check("最低節数に満たなければ出さない",
      sr.due(table_mixed("PL", [4, 4, 4])), [])
_due = sr.due(table_mixed("PL", [5, 5, 5], "プレミアリーグ"))
check("節が終わって最低を満たせば出す",
      [(x["code"], x["round"]) for x in _due], [("PL", 5)])
# **同じ節を2回出さない。**
check("前に出した節は出さない",
      sr.due(table_mixed("PL", [5, 5, 5]), {"PL": 5}), [])
check("次の節が終われば出す",
      len(sr.due(table_mixed("PL", [6, 6, 6]), {"PL": 5})), 1)
# CLは3節から。
check("CLの2節はまだ出さない",
      sr.due(table_mixed("CL", [2, 2, 2])), [])
check("CLの3節は出す",
      len(sr.due(table_mixed("CL", [3, 3, 3]))), 1)

section("1本1大会")
_two = {"generated_at": "2026-09-13T00:00:00Z", "competitions": [
    {"code": "PD", "name_jp": "ラ・リーガ",
     "table": [{"position": i + 1, "team": "S%d" % (i + 1),
                "points": 20 - i, "played": 6, "gf": 0, "ga": 0}
               for i in range(8)]},
    {"code": "PL", "name_jp": "プレミアリーグ",
     "table": [{"position": i + 1, "team": t, "points": 20 - i,
                "played": 6, "gf": 0, "ga": 0}
               for i, t in enumerate(PL_TEAMS[:8])]},
]}
check("大会を指定すればそれだけ", sr.build(_two, only="PD")["picked"],
      ["PD"])
check("指定しなければ1つだけ選ぶ", len(sr.build(_two)["picked"]), 1)
check("1本に入る大会は1つ", sr.MAX_COMPETITIONS, 1)
# 節の情報が材料に残る（題に使う）。
_b = sr.build(_two, only="PL")
_c = [c for c in _b["competitions"] if c["code"] == "PL"][0]
check("何節まで終わったかを持つ", _c["round"], 6)
check("節が完了しているか", _c["round_complete"], True)

section("CLの線は国内リーグと違う")
# 36クラブが8試合だけ戦い、上位8が直行、9〜24がプレーオフ、
# 25位以下が敗退。**「CL圏内」という言葉を当てると嘘になる。**
import cutline as _ctl  # noqa: E402
check("CLの線は2本", len(_ctl.lines_for("CL")), 2)
check("上位8が直行", _ctl.lines_for("CL")[0], (8, "決勝トーナメント直行"))
check("24位までがプレーオフ", _ctl.lines_for("CL")[1],
      (24, "プレーオフ圏内"))
check("CLに「CL圏内」という線は無い",
      any("CL圏内" == lab for _, lab in _ctl.lines_for("CL")), False)

section("欠けても落ちない")
check("空の材料", sr.build({})["picked"], [])
check("順位表が空の大会",
      sr.build({"competitions": [{"code": "PL", "table": []}]})
      ["competitions"][0]["ready"], False)
check("知らない大会は線が無い",
      sr.build({"competitions": [
          {"code": "XX", "table": table("XX", [9, 7, 5, 3], 9)}]})
      ["competitions"][0]["lines"], [])
check("played が欠けている行",
      sr.build({"competitions": [{"code": "PL", "table": [
          {"position": 1, "team": "A", "points": 3}]}]})
      ["competitions"][0]["played"], 0)
check("要約が落ちない", isinstance(sr.summary(sr.build({})), str), True)

section("次の節が始まっていても、終わった節は出せる")
# **9/20に初回が出なかった原因。**
#
# ラ・リーガは min(played)=5 / max=6 で、第5節は全クラブ終えているのに
# 「全クラブが同じ試合数ではない」として打ち切られていた。
# 5大リーグは週末に節が割れるので、min==max になる時間帯はほとんど無い。
# 順延を待つ役目は min(played) が果たしている。


def _table(played_list, code="PD", name="ラ・リーガ"):
    return {"competitions": [{
        "code": code, "name_jp": name,
        "season": {"year": 2026, "end": "2027-05-30"},
        "table": [{"position": i + 1, "team": "T%d" % (i + 1),
                   "points": 30 - i, "played": p, "gf": 0, "ga": 0}
                  for i, p in enumerate(played_list)]}]}


# 全クラブ5試合＝第5節が終わった。
check("全部そろっていれば出せる",
      [d["round"] for d in sr.due(_table([5] * 20), {})], [5])
# 一部が6試合＝第6節が始まっている。**それでも第5節は出せる。**
check("次の節が始まっていても出せる",
      [d["round"] for d in sr.due(_table([5] * 10 + [6] * 10), {})], [5])
# 1クラブが4試合＝第5節はまだ終わっていない。
check("遅れているクラブがいれば待つ",
      sr.due(_table([4] + [5] * 19), {}), [])
# 最低節数に届かない。
check("4節では出さない", sr.due(_table([4] * 20), {}), [])
# 同じ節は二度出さない。
check("出した節は繰り返さない",
      sr.due(_table([5] * 20), {"PD:2026": 5}), [])
check("次の節になれば出す",
      [d["round"] for d in sr.due(_table([6] * 20), {"PD:2026": 5})], [6])
section("題はリーグ名から")
# 11/10 Argon：10/25〜11/7 の順位争いで最上位（546再生）は
# 「セリエA 順位争い｜…」とリーグ名が先頭。選手の名前は後ろに置く。
_t = sr.title_of(_race)
check("リーグ名が先頭", _t.startswith("ラ・リーガ 順位争い｜"), True)
check("日本人選手の名前が入る", "久保建英" in _t, True)
section("チャンピオンズリーグの回")
# 12/29：CLの回に日本人選手が1人も付かず、題は「CL圏内・EL圏内の境目」、
# 正しい順位は国内の表と比べられて投稿が止まった。数字は12/29の順位表。
_cl_rows = [{"position": p, "team": t, "points": n, "played": 6} for p, t, n in (
    [(i, f"Club {i}", 13) for i in range(1, 7)]
    + [(7, "Liverpool FC", 12), (8, "Sporting Clube de Portugal", 11), (9, "Arsenal FC", 11),
       (10, "Aston Villa FC", 10)]
    + [(i, f"Club {i}", 8) for i in range(11, 24)]
    + [(24, "Viking FK", 7), (25, "SSC Napoli", 7), (26, "RB Leipzig", 7), (27, "Lille OSC", 7)]
    + [(i, f"Club {i}", 4) for i in range(28, 37)])]
_players = {"PL": [{"name": "鈴木彩艶", "club_jp": "アストンヴィラ", "match": "astonvilla"}],
            "FL1": [{"name": "上田綺世", "club_jp": "リール", "match": "lille"}]}
_roster = [{"name_jp": p["name"], "team_jp": p["club_jp"], "match": p["match"], "league": code}
           for code, players in _players.items() for p in players]
with mock.patch.object(sr, "JP_PLAYERS_SOCCER", _roster), mock.patch.object(sr, "_unavailable", lambda: set()):
    _cl = sr.build({"competitions": [{"code": "CL", "name_jp": "チャンピオンズリーグ", "table": _cl_rows}]})
    _cl_none = sr.build({"competitions": [{"code": "CL", "name_jp": "チャンピオンズリーグ", "table": _cl_rows}]})
_cl_none["competitions"][0]["jp"] = []
check("国内リーグをまたいで選手が付く", [(x["name"], x["position"]) for x in _cl["competitions"][0]["jp"]],
      [("鈴木彩艶", 10), ("上田綺世", 27)])
check("線にいちばん近い選手が題になる", "上田綺世のリール" in sr.title_of(_cl), True)
check("選手がいない日も実際の境目を題に書く", sr.title_of(_cl_none),
      "チャンピオンズリーグ 順位争い｜決勝トーナメント直行・プレーオフ圏内の境目")
import sanity_claims  # noqa: E402
_mats = [{"competitions": [
    {"code": "PL", "jp": [{"name": "鈴木彩艶", "club_jp": "アストンヴィラ", "position": 5, "points": 28}]},
    {"code": "CL", "jp": [{"name": "鈴木彩艶", "club_jp": "アストンヴィラ", "position": 10, "points": 10}]}]}]
_head = "チャンピオンズリーグの決勝トーナメント直行の境目は、8位と9位です。"
check("CLの順位はCLの表で合格", sanity_claims.review(_head+"アストンヴィラは10位で勝点10。", _mats), True)
check("CLの回に国内の順位を書いたら止める", sanity_claims.review(_head+"アストンヴィラは5位で勝点28。", _mats), False)
check("国内の回は国内の表で合格", sanity_claims.review("プレミアリーグでアストンヴィラは5位で勝点28。", _mats), True)
check("国内の回にCLの順位を書いたら止める", sanity_claims.review("アストンヴィラは10位で勝点10。", _mats), False)
sys.exit(done())
