#!/usr/bin/env python3
"""
出す前に、常識で読み直す。

事実の照合(APIの値と一致するか)とは別の目が要る。
照合は「取ってきた値と同じか」しか見ないので、取ってきた値自体が
おかしい日、組み立ての途中で壊れた日は、そのまま通る。

ここでは二段見る。

  一段目　ありえない数字            (機械。API不要)
      打数2で3安打、打率1.5。防御率は15超でも規則上ありえます。
      野球の規則の上で起こりえない値と、起こりうるが桁が違う値。
      いちばん静かに壊れるのは内部矛盾のほう。
      「安打 > 打数」は範囲をいくら見ても分からない。

  二段目　競技を知っている人の目    (Claude)
      規則には反しないが、読むと引っかかるところ。
      「今季初登板の投手が今季15勝」のような、個々の値は正しくても
      並べると噛み合わない文。ここは機械では書ききれない。

  二段目のhighは材料と照合し、一度だけ指摘行を再点検する。
  説明不足・文脈の指摘はseverityに関わらず警告として残す。
  引用の主張全体を公式材料で裏付けた誤検出だけは警告として通す。
  材料でも原稿内でも確定できないhighは警告として残す。
  材料との機械照合で確定した矛盾も止める。軽微な指摘は参考として残す。

使い方:
  python3 scripts/sanity.py                     # 一段目だけ
  python3 scripts/sanity.py --general           # 二段目も(要 ANTHROPIC_API_KEY)
  python3 scripts/sanity.py --strict            # ありえない数字があれば異常終了
"""

import argparse
import json
import math
import os
import pathlib
import re
import sys

import token_log  # noqa: E402

import llm_models
MODEL = llm_models.model("review")

# 数字の前に別の数字やカンマが無いこと。
#
# 「正確には257,422回よ」の「422回」を「422イニング」と読んで、
# ありえない値として**その日の長編を丸ごと止めた**。
# 桁区切りのカンマで数字が割れると、後ろの断片が単位に
# くっついて見える。前を見れば分かる。
#
# 検算が正しい動画を止めたのはこれで3度目。
#   8/21 通算成績の幅が狭すぎて「今日の1人」が出なかった
#   8/29 打率1.000（1打数1安打）で6本全部が止まった
#   9/2  桁区切りのカンマ
# **止める側が間違っていると、正しい日に何も出ない。**
# 「6万7000回」の7000も数字の断片。和文の位取りでも切らない。
NOT_AFTER_NUM = "(?<![0-9,，．.十百千万億兆])"
NUM = NOT_AFTER_NUM + "([0-9]+(?:[.][0-9]+)?)"

# 裸の「67000回」も、再生/視聴と明示されていれば投球回ではない。
# 文全体を除外すると、同じ文にある異常な投球回まで見逃すので、
# 回数の表現だけを除く。数値の大きさで投球回かどうかを決めない。
VIEW_NUMBER = r"[0-9]+(?:[,，.．][0-9]+)*(?:[十百千万億兆](?:[0-9]+(?:[,，.．][0-9]+)*)?)*"
VIEW_COUNT = re.compile(
    r"(?:再生(?:回数)?|視聴(?:回数)?)[はが:：\s]*"
    r"(?:(?:およそ|約|累計|合計)\s*)*" + VIEW_NUMBER + r"\s*回"
    r"|" + NOT_AFTER_NUM + VIEW_NUMBER + r"\s*回(?:再生|視聴)"
)

# 一試合で起こりうる幅。上限は実際の記録より少し広く取る。
# 狭すぎると、珍しいが本当にあった日を誤って止めてしまう。
GAME_BOUNDS = {
    "打数": (0, 12),
    "安打": (0, 9),
    "本塁打": (0, 4),      # 一試合4本が最多記録
    "打点": (0, 12),       # 一試合12打点が最多記録
    "盗塁": (0, 6),
    "四球": (0, 6),
    "三振": (0, 6),
    "回": (0, 15),         # 延長を含む
    "奪三振": (0, 21),     # 9回20が最多。延長で21
    "失点": (0, 20),
    "防御率": (0, float("inf")),  # 短い登板でも15を超えうる
}

# 通算で起こりうる幅。
#
# これが抜けていて、8/21の「今日の1人」が出なかった。
# Zach Netoの通算は443安打・79本塁打・234打点。これを今季の幅
# (270安打・75本塁打・200打点)で見ると3か所で引っかかる。
# この枠は通算成績そのものが主題なので、毎回引っかかっていた。
#
# 上限は歴代記録の少し上に置く。安打4256、本塁打762、打点2297、
# 盗塁1406、勝511、奪三振5714。記録を追い抜く選手が現れる日は、
# その日に上げればよい。
CAREER_BOUNDS = {
    "打数": (0, 15000),    # 14,053打数が最多
    "四球": (0, 2600),     # 2,558四球が最多
    "三振": (0, 3000),     # 2,597三振が最多
    "回": (0, 8000),       # 7,356回が最多
    "失点": (0, 3000),
    "勝": (0, 600),
    "敗": (0, 400),
    "セーブ": (0, 750),
    "ホールド": (0, 400),
    "防御率": (0, float("inf")),  # 自責点×9÷投球回。15超にも上限はない
    "奪三振": (0, 6500),
    "本塁打": (0, 900),
    "打点": (0, 2600),
    "安打": (0, 5000),
    "盗塁": (0, 1600),
    # 打率は定義上0〜1。ここを狭めない。
    #
    # 「今季 打率1.000　0本塁打　0打点」で全6本が止まった(8/29)。
    # 1打数1安打の控え選手で、数字は正しい。上限を0.5にしていたのは
    # 「規定打席に達した打者は5割を超えない」という話で、
    # 打席数の分からない行にそれを当てると、実在の選手を弾く。
    #
    # この検査の目的は読み違いを捕まえること
    # (「2割9分1厘」を打率2.0と読むような)で、選手の出来を
    # 判定することではない。1を超えたら読み違い、それだけ見る。
    "打率": (0, 1.0),
}

# 監督の通算。選手の通算（勝511）とは桁が違う。
# 12/8 の殿堂入りの回（ボウチー2252勝2266敗・ベイカー2183勝1862敗）が「勝0〜600」で止まった。
# 原稿に「監督」がある時だけ広げる。最多はコニー・マックの3731勝・3948敗。
MANAGER_BOUNDS = {
    "勝": (0, 3800),
    "敗": (0, 4000),
}

# 一シーズンで起こりうる幅。
#
# **ここに無い単位は、原稿では見られない。**
# check_narration は3つの表の広いほうを当てるので、
# 一試合の表にしか無い単位は、一試合の幅のまま原稿に当たる。
# 9/7はそれで「ここ7日で24打数」が止まり、成績の回が丸ごと
# 出なかった。打数・四球・三振・回・失点が抜けていた。
SEASON_BOUNDS = {
    "打数": (0, 750),      # 716打数が最多
    "四球": (0, 240),      # 232四球が最多
    "三振": (0, 260),      # 223三振が最多
    "回": (0, 700),        # 近代は300以下。19世紀の680を通す
    "失点": (0, 300),
    "勝": (0, 30),
    "敗": (0, 30),
    "セーブ": (0, 60),
    "ホールド": (0, 50),
    "防御率": (0, float("inf")),  # 自責点×9÷投球回。15超にも上限はない
    "奪三振": (0, 400),
    "本塁打": (0, 75),     # 73本が最多記録
    "打点": (0, 200),
    "安打": (0, 270),
    "盗塁": (0, 140),
    "打率": (0, 1.0),      # 上の通算と同じ理由
}


def parse_line(line):
    """日本語の成績行から数字を拾う。「2打数2安打　2本塁打」-> {打数:2, 安打:2, 本塁打:2}"""
    line = VIEW_COUNT.sub(" ", line)
    out = {}
    # 「N単位」の形。長い単位から先に見る(本塁打を打より先に、奪三振を三振より先に)
    units = sorted(set(GAME_BOUNDS) | set(SEASON_BOUNDS), key=len, reverse=True)
    for unit in units:
        for m in re.finditer(NUM + re.escape(unit), line):
            out.setdefault(unit, float(m.group(1)))
    # 読み上げ原稿では打率を「2割9分1厘」と書く。数字だけ拾うと
    # 打率2.0になり、ありえない値として正常な原稿を止めてしまう。
    # 実際それで大谷の行が引っかかった。先に読み解く。
    m = re.search("打率[ 　]*([0-9]+)割(?:([0-9]+)分)?(?:([0-9]+)厘)?", line)
    if m:
        wari, bu, rin = (int(x or 0) for x in m.groups())
        out["打率"] = wari / 10 + bu / 100 + rin / 1000
        line = line[:m.start()] + line[m.end():]

    # 「防御率2.15」「打率.312」は数字が後ろに来る
    for unit in ("防御率", "打率"):
        if unit in out:
            continue
        m = re.search(re.escape(unit) + "[ 　]*([+-]?(?:[0-9]*[.][0-9]+|[0-9]+))", line)
        if m:
            out[unit] = float(m.group(1))
    return out


def check_line(name, line):
    """一行ぶんの成績を常識で見る。"""
    bad = []
    if "通算" in line:
        bounds, where = CAREER_BOUNDS, "通算"
    elif "今季" in line or "昨季" in line:
        bounds, where = SEASON_BOUNDS, "今季"
    else:
        bounds, where = GAME_BOUNDS, "一試合"
    season = where != "一試合"
    got = parse_line(line)

    for unit, val in got.items():
        lo, hi = bounds.get(unit, (None, None))
        if lo is None:
            continue
        if not math.isfinite(val) or not (lo <= val <= hi):
            bad.append("%s: 「%s」の%s%g は%sとしてありえない(%g〜%g)"
                       % (name, line, unit, val, where, lo, hi))

    # 範囲では捕まらない、内部の矛盾。ここが本命。
    if not season:
        ab, h, hr = got.get("打数"), got.get("安打"), got.get("本塁打")
        if ab is not None and h is not None and h > ab:
            bad.append("%s: 「%s」打数%gより安打%gが多い" % (name, line, ab, h))
        if h is not None and hr is not None and hr > h:
            bad.append("%s: 「%s」安打%gより本塁打%gが多い" % (name, line, h, hr))
        ip, k = got.get("回"), got.get("奪三振")
        if ip is not None and k is not None and k > ip * 3 + 2:
            bad.append("%s: 「%s」%g回で%g奪三振は多すぎる" % (name, line, ip, k))

    return bad


def check_stat_files():
    """手元の成績データを一通り見る。**出すのは止めない。**

    ここが見るのは名簿の全行で、その日の動画で口にする行とは違う。
    実際8/29は、どの台本にも出てこない Matthew Lugo の1行
    (「今季 打率1.000」)で、その日の6本すべてが止まった。
    彼の名前は1本の原稿にも出てこない。

    使わない行の疑わしさは、出す動画を止める理由にならない。
    直す手がかりにはなるので、警告としては残す。

    止めてよいのは check_narration —— これから実際に喋る文だけ。
    """
    bad = []
    for path, groups, field in (
        ("data/best_of_day.json", ("players", "pitchers", "everyone"), "headline"),
        ("data/roster_stats.json", ("players",), "line"),
    ):
        try:
            d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        seen = set()
        for grp in groups:
            for r in (d.get(grp) or []):
                line = r.get(field) or ""
                sig = (r.get("name"), line)
                if not line or sig in seen:
                    continue
                seen.add(sig)
                bad += check_line(r.get("name", "?"), line)
    return bad


def check_narration(paths):
    """原稿そのものを見る。

    成績データが正しくても、組み立てで壊れることはある。
    ただし原稿は地の文なので、一試合の話か今季の話かが
    行からは決まらない。「45本塁打」は今季なら普通、
    一試合ならありえない。

    なので原稿には広いほうの幅だけを当てる。
    矛盾の検査(安打>打数)も原稿では見ない——1つの文に
    2人の成績が並ぶことがあり、別人の数字を突き合わせて
    しまう。狭く見て誤って止めるより、確実な分だけ止める。
    """
    loose = {}
    for unit in set(GAME_BOUNDS) | set(SEASON_BOUNDS) | set(CAREER_BOUNDS):
        # **一試合の幅しか知らない単位は、原稿では見ない。**
        #
        # 原稿は地の文で、一試合の話か期間の話かが行から決まらない。
        # そこに一試合の幅を当てると、正しい期間の数字を止める。
        # 9/7の「ここ7日では、スズキ・セイヤは24打数5安打」がこれで、
        # 24 > 12（一試合の上限）として、成績の回が出なかった。
        #
        # 上の表に単位を足せば、また見られるようになる。
        # 足し忘れたときに**黙って厳しくなる**のを防ぐのがここ。
        if unit not in SEASON_BOUNDS and unit not in CAREER_BOUNDS:
            continue
        lo, hi = 0, 0
        for table in (GAME_BOUNDS, SEASON_BOUNDS, CAREER_BOUNDS):
            b = table.get(unit)
            if b:
                lo, hi = min(lo, b[0]), max(hi, b[1])
        loose[unit] = (lo, hi)

    bad = []
    import metan_tone
    for p in paths:
        try:
            d = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        segments = d.get("segments") or []
        manager = any("監督" in (seg.get("text") or "") for seg in segments)
        if metan_tone.metan_enabled(segments):
            for i, ending in metan_tone.check(segments):
                bad.append(f"{pathlib.Path(p).name} の{i}番目: めたんの語尾「{ending}」")
        for i, s in enumerate(d.get("segments") or []):
            text = (s.get("text") or "").strip()
            if not text:
                continue
            for unit, val in parse_line(text).items():
                lo, hi = loose.get(unit, (None, None))
                if manager and unit in MANAGER_BOUNDS:
                    lo, hi = min(lo, MANAGER_BOUNDS[unit][0]), max(hi, MANAGER_BOUNDS[unit][1])
                if lo is None or (math.isfinite(val) and lo <= val <= hi):
                    continue
                bad.append("%s の%d番目: 「%s」の%s%g はありえない(%g〜%g)"
                           % (pathlib.Path(p).name, i + 1,
                              text[:40], unit, val, lo, hi))
    return bad


def check_scores():
    """スコアの桁。20点差の試合はあるにはあるが、まず組み立てを疑う。"""
    bad = []
    recent = sorted(str(p) for p in pathlib.Path("archive").glob("*.json"))[-3:]
    for path in ("notable_games.json",) + tuple(recent):
        try:
            games = json.loads(
                pathlib.Path(path).read_text(encoding="utf-8")).get("games") or []
        except (OSError, json.JSONDecodeError):
            continue
        for g in games:
            s = str(g.get("final_score") or g.get("score") or "")
            m = re.search("([0-9]+)[^0-9]{1,3}([0-9]+)", s)
            if not m:
                continue
            a, b = int(m.group(1)), int(m.group(2))
            soccer = g.get("league") != "MLB"
            hi = 10 if soccer else 30
            if max(a, b) > hi:
                bad.append("%s: %s は%sの得点として大きすぎる"
                           % (g.get("matchup", "?"), s,
                              "サッカー" if soccer else "野球"))
    return bad


PROMPT = """今日は {today}、{season}年シーズンの最中です。
あなたの学習データより後の日付ですが、**これが現在です。**
「{season}年はまだ未来です」という指摘はしないでください。

以下は、今日公開する野球/サッカーのショート動画の読み上げ原稿です。
あなたはその競技をよく知っている視聴者です。読んでみて、事実として間違っていそうなところ、噛み合っていないところ、競技を知っている人が聞いて引っかかるところがあれば挙げてください。

・数字が規則の上でありえない
・前後の文が矛盾している(今季初登板なのに今季15勝、など)
・選手と所属球団の対応がおかしい
・言い回しがその競技の言い方と違う

見なくてよいもの:
・**カギカッコの中は現地のファンのコメントの翻訳です。**
  こちらの主張ではないので、内容が偏っていても言い過ぎでも
  それは指摘の対象外。訳として意味が通らない場合だけ挙げてください
・先攻(ビジター)が表、後攻(ホーム)が裏に攻めます。
  後攻が最終回に勝ち越せばその時点で試合は終わります。
  この形は普通のことなので、矛盾として挙げないでください
・**後攻(ホーム)が勝っている状態で9回表が終われば、9回裏は行われません。**
  「9回裏は無し」「9回裏の攻撃はなかった」は正しい書き方です。
  10対1でホームが勝っている試合なら、必ずそうなります。
  これを「9イニング行われるはずだ」と指摘しないでください
  （実際にその指摘が出て、正しい原稿が要確認になりました）
・投球回と奪三振の数に上下関係はありません。
  7回で8奪三振は普通に起こります。1イニングで3個までとは限りません
  （振り逃げがあるため、理屈のうえでは4個以上も起こります）
・**NPBなど他リーグのプロ経験と、MLBでの新人資格を混同しないでください。**
  NPBで複数年プレーしていても、MLBではルーキーシーズンになり得ます。
  「プロ経験が長い」「NPBで新人賞を取った」という理由だけで、
  MLBの「ルーキー」を誤りとしないでください。前年以前のMLB出場歴など、
  資格を否定する根拠が原稿にない場合、記憶や推測で断定しないでください。
・**選手の所属球団は、あなたが知っている実際のロースターと
  違うことがあります。** これは{season}年シーズンの実際の試合結果
  から作った原稿で、トレードや移籍があなたの学習データより後に
  起きています。原稿に書かれた所属は公式APIから取得したもので、
  あなたの記憶より新しい。「実際は別の球団のはずだ」という指摘は
  しないでください（JJ Bledayがレッズの選手として書かれた原稿を
  「実際はパドレスのはず」と指摘したことがありますが、この
  シーズンでは移籍済みで、原稿のほうが正しいものでした）

各指摘にはkindを必ず付け、次の2種類を区別してください。
・「事実の誤り」: 材料や一般的な事実と食い違う主張（スコア・所属など）。
・「説明不足・文脈」: 補足があるとよい、得点経過が省略されている、つながりが唐突など。
説明不足・文脈はseverityに関わらず警告であり、公開を止めません。
主張が「成立する」「事実としては正しい」と認める指摘は事実の誤りにしないでください。
初優勝と初出場は別です。過去の所属リーグの補足不足は事実の誤りではありません。
当日のWS第1戦の結果を、記憶や推測でNLCS第1戦だと読み替えないでください。
文体の好みだけの提案は要りません。
添付のPS・サッカーの順位表と試合材料は公式APIから取得・照合した材料です。出典と取得日時も参照してください。
「首位チームと12位の対戦」のようにどちらの順位か明示していない表現は説明不足です。
順位・勝点・スコア・所属など、指摘の対象が材料と一致するなら事実の誤りにしないでください。
学習済みの過去年の組み合わせより、この材料を優先してください。
材料が今の事実です。学習した知識の所属・順位・結果で材料に反論しないでください。
名簿・順位表・試合結果・PSの材料は長編と短編で同じ扱いです。
「根拠が読み上げ本文に書かれていない」だけでは事実矛盾ではありません。
材料が足りず確認できない指摘はlowにし、推測でhighにしないでください。
記事の原文・翻訳・対象試合のURLも照合してください。1試合の逆転勝ちと、
勝利後のシリーズ2勝0敗は両立します。シリーズ連勝を根拠に試合中の逆転を否定しないでください。
地区シリーズの2勝3敗での敗退は正しい結果です。
「A対B」と「B対A」は同じ対戦です。表記順だけを重大な誤りにしないでください。
相対日付は上記の日本時間の今日を基準に読み、絶対日付と同じなら矛盾ではありません。
問題がなければ空の配列を返してください。
JSONだけを返してください。形式:
[{"kind":"事実の誤り|説明不足・文脈","severity":"high|low","where":"該当箇所の引用","why":"何がおかしいか"}]

--- 原稿 ---
"""


def _prompt() -> str:
    """今日が何年何月かを入れて返す。

    渡していなかったので、モデルが「2026年はまだ未来です」と
    指摘してきた。学習データの切れ目より後の日付だと、そう読む。
    こちらは毎日その日の試合を扱うので、必ずそうなる。
    """
    from datetime import datetime, timezone, timedelta
    n = datetime.now(timezone(timedelta(hours=9)))
    season = os.environ.get("MLB_SEASON") or str(n.year)
    # format() は使わない。この指示にはJSONの見本が入っていて、
    # {"severity":...} を置き換え先と読んで KeyError になる。
    return (PROMPT.replace("{today}", n.strftime("%Y年%m月%d日"))
                  .replace("{season}", season))


def prompt_materials(materials):
    """AI へ渡す材料から、見どころ計算用の API の生データを外す。

    欧州サッカーの予告は各試合に終了試合・順位表・ESPN の生の応答を持つ。
    147試合分で約73万字になり、1回の点検が約1.6ドルになった（11/7、普段は数セント）。
    計算した見どころ（preview_angles：本文・出典・取得日時・値）は残す。
    機械の照合は元の材料をそのまま使う。
    """
    result = []
    for source in materials or []:
        games = source.get('games') if isinstance(source, dict) else None
        if games and any(isinstance(g, dict) and 'preview_angle_context' in g for g in games):
            source = dict(source, games=[{k: v for k, v in g.items() if k != 'preview_angle_context'}
                                         if isinstance(g, dict) else g for g in games])
        result.append(source)
    return result


def general(paths, api_key, materials=None):
    """競技を知っている人が読んで引っかかるところを挙げてもらう。"""
    chunks, documents = [], []
    for p in paths:
        try:
            d = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        documents.append(d)
        for s in (d.get("segments") or []):
            t = (s.get("text") or "").strip()
            if t:
                chunks.append(t)
    if not chunks:
        return []

    import sanity_material
    if materials is None:
        materials = sanity_material.grounding(documents)
    evidence = '\n--- 原稿が使ったPS・順位表・名簿・試合結果（出典・取得日時付き）---\n' + json.dumps(
        prompt_materials(materials), ensure_ascii=False)
    evidence += '\n--- 読み上げ見出しの原文・訳・対象記事（試合中の経過とシリーズ勝敗は別）---\n' + json.dumps(
        sanity_material.headline_grounding(documents), ensure_ascii=False)
    voice_quotes = [dict(source='segment.meta.source_voices',
                         quotes=(s.get('meta') or {})['source_voices'])
                    for d in documents for s in d.get('segments') or []
                    if (s.get('meta') or {}).get('source_voices')]
    evidence += '\n--- 読み上げコメントの原文・訳・元動画題 ---\n' + json.dumps(
        voice_quotes, ensure_ascii=False) + '\n--- 原稿本文 ---\n'


    try:
        import anthropic
        import backstage_guard
        import sanity_budget
        bounded = sanity_budget.path() is not None
        client = anthropic.Anthropic(api_key=api_key, max_retries=0) if bounded else anthropic.Anthropic(api_key=api_key)
        if bounded:
            from types import SimpleNamespace
            actual_create = client.messages.create
            def request(**kwargs):
                # 楽屋語の訂正要求も同じ実行枠に数える。通常の受信検査は保つ。
                sanity_budget.reserve('sanity')
                return actual_create(**kwargs)
            client = SimpleNamespace(messages=SimpleNamespace(create=request))
        resp = backstage_guard.create(client, label='sanity', category='sanity',
            **llm_models.params("review", 900),
            messages=[{"role": "user",
                       "content": _prompt() + evidence + "\n".join(chunks)[:6000]}])
        token_log.record("sanity", MODEL, resp)
        txt = "".join(b.text for b in resp.content if b.type == "text").strip()
        m = re.search(r"\[.*\]", txt, re.S)
        issues = json.loads(m.group(0)) if m else []
        if not isinstance(issues, list) or any(
                not isinstance(o, dict) or o.get('kind') not in (sanity_material.FACT, sanity_material.CONTEXT)
                for o in issues):
            raise ValueError('常識点検の応答に必須のkind（事実の誤り/説明不足・文脈）がありません')
        return issues
    except Exception as e:      # 見えなかっただけ。出すのは止めない
        import sanity_budget
        if isinstance(e, sanity_budget.Exhausted):
            raise
        return [{"kind": sanity_material.CONTEXT, "severity": "low", "where": "(確認できず)", "why": str(e)[:200]}]


def command(kind, narration, out, hold_record):
    """Pythonで投稿を駆動する経路も、workflowと同じCLIを使う。"""
    return [sys.executable, str(pathlib.Path(__file__).resolve()), '--general', '--strict',
            '--narration', str(narration), '--out', str(out),
            '--hold-record', str(hold_record), '--kind', kind]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--general", action="store_true",
                    help="原稿を通しで読んでもらう(要 ANTHROPIC_API_KEY)")
    ap.add_argument("--narration", nargs="*",
                    default=["public/narration.json",
                             "public/soccer_narration.json"])
    ap.add_argument("--strict", action="store_true",
                    help="一度再点検し、原稿内の確定した誤り・材料との矛盾で異常終了する")
    ap.add_argument("--out", default="data/sanity.json")
    ap.add_argument('--hold-record', help='見送り印と区別する、この実行のアップロード保留記録')
    ap.add_argument('--kind', default='daily')
    ap.add_argument('--omit-ambiguous-replies', action='store_true',
                    help='音声生成前のみ。lowで指示対象不明の返信を独立した場面から除外する')
    args = ap.parse_args()

    # 出すのを止めるのは、これから喋る文に問題があるときだけ。
    #
    # 以前は名簿全体の検査も同じ列に足していた。名簿に1行おかしな
    # ものがあるだけで、その選手に触れてもいない動画まで止まる。
    # 8/29はそれで6本が消えた。
    impossible = check_narration(args.narration)
    # 手元のデータの疑わしさ。直す手がかりにはなるが、出すのは止めない。
    warnings = check_stat_files() + check_scores()

    print("--- 原稿のありえない数字（これがあると出しません）---")
    for b in impossible:
        print("  NG", b)
    if not impossible:
        print("  なし")
    if warnings:
        print("--- 手元のデータで気になるもの（出すのは止めません）---")
        for b in warnings:
            print("  ?", b)

    import sanity_material
    documents, document_paths = [], []
    for path in args.narration:
        try:
            documents.append(json.loads(pathlib.Path(path).read_text(encoding='utf-8')))
            document_paths.append(pathlib.Path(path))
        except (OSError, json.JSONDecodeError):
            if not (args.kind == 'daily' and pathlib.Path('build/narration_skipped.txt').is_file()
                    and not pathlib.Path(path).exists()):
                impossible.append('点検対象の原稿を読めません: ' + str(path))
    import sanity_internal
    impossible += sanity_internal.check(documents)
    materials = sanity_material.grounding(documents)
    import sanity_sources
    material_status = sanity_sources.availability(documents, materials)
    for status in material_status:
        if status['status'] == '材料が空':
            print('::warning::材料が空：この原稿のhighは材料不足として記録します')
    odd, contradictions = sanity_material.assess([], documents, materials)
    for error in contradictions:
        print('  NG 材料照合:', error)
    fixed_only = bool(documents) and all(
        doc.get('program') in ('mlb_season_insight', 'long_highlight')
        or 'scheduled_long_material' in doc for doc in documents)
    key = os.environ.get("ANTHROPIC_API_KEY", "") if args.general and not fixed_only else ""
    if args.general:
        if key:
            odd, contradictions = sanity_material.assess(
                general(args.narration, key, materials=materials), documents, materials)
            print("\n--- 読んで引っかかるところ ---")
            for o in odd:
                print("  [%s][%s] %s — %s" % (o.get("severity", "?"), o['kind'],
                                          o.get("where", "")[:60],
                                          o.get("why", "")[:120]))
            if not odd:
                print("  なし")
        else:
            print("\n(ANTHROPIC_API_KEY がないので二段目は飛ばした)")

    import voices_context
    reply_omissions = []
    if args.omit_ambiguous_replies and args.kind == 'morning_voices':
        for index, (document, path) in enumerate(zip(documents, document_paths)):
            repaired, omitted = voices_context.omit_low_replies(document, odd)
            if omitted:
                path.write_text(json.dumps(repaired, ensure_ascii=False, indent=2), encoding='utf-8')
                documents[index] = repaired
                reply_omissions.extend(omitted)
        if reply_omissions:
            # 新しい台詞は作らない。残った全原稿を機械で再照合してから音声へ渡す。
            impossible = check_narration(args.narration) + sanity_internal.check(documents)
            materials = sanity_material.grounding(documents)
            remaining = [i for i in odd if not any(
                voices_context.unclear(dict(ja=r['ja'], reply=True), i) for r in reply_omissions)]
            odd, contradictions = sanity_material.assess(remaining, documents, materials)
            print('返信の文脈が不明な独立場面を除外・機械再点検:', len(reply_omissions))

    import sanity_recheck
    odd, contradictions, materials, attempts = sanity_recheck.run(
        documents, odd, materials, impossible, contradictions,
        key)
    impossible += voices_context.checks(documents, odd)
    impossible = list(dict.fromkeys(impossible))
    material_status = sanity_sources.availability(documents, materials)
    high = [o for o in odd if sanity_material.blocking(o)]
    unconfirmed = [o for o in odd if not o.get('confirmed') and not o.get('supported')]
    if high:
        print('::error::再点検でも材料との矛盾が確定したため予約停止・アップロード未実行です')
    for issue in odd:
        if issue not in high:
            warnings.append(issue)
            print('::warning::常識点検（%s）: %s' % (issue['verification'], issue.get('why', '')))
    blocked = bool((impossible or contradictions or high) and args.strict)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"impossible": impossible, "odd": odd, "contradictions": contradictions,
                               "reply_omissions": reply_omissions,
                               "date_jst": next((sanity_material.document_day(d) for d in documents
                                                 if sanity_material.document_day(d)), None),
                               "blocking_issues": high, "warnings": warnings,
                               "unconfirmed_issues": unconfirmed, "materials": materials,
                               "material_status": material_status,
                               "attempts": attempts,
                               "upload_held": blocked},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    if args.hold_record:
        from datetime import datetime, timezone
        hold = pathlib.Path(args.hold_record)
        hold.parent.mkdir(parents=True, exist_ok=True)
        hold.write_text(json.dumps(dict(
            status='held' if blocked else 'passed', kind=args.kind,
            checked_at=datetime.now(timezone.utc).isoformat(),
            run_id=os.environ.get('GITHUB_RUN_ID', ''),
            run_attempt=os.environ.get('GITHUB_RUN_ATTEMPT', ''),
            reason='常識点検による保留・アップロード未実行' if blocked else '',
            reasons=impossible + contradictions + [o.get('why', '') for o in high],
            report=str(out), attempts=attempts), ensure_ascii=False, indent=2), encoding='utf-8')

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and (impossible or contradictions or odd):
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n## 常識の確認\n\n")
            for b in impossible:
                f.write("- **ありえない数字** %s\n" % b)
            for b in contradictions:
                f.write('- **材料と矛盾** %s\n' % b)
            for o in odd:
                f.write("- %s [%s] 「%s」 — %s\n"
                        % ("**重大な指摘・予約停止**" if o in high else
                           "**材料と矛盾**" if o.get("confirmed") else
                           o['verification'] if o.get('supported') or o.get('material_missing') or o['kind'] == sanity_material.CONTEXT else "参考（未確定）",
                           o['kind'], o.get("where", ""), o.get("why", "")))

    return 1 if blocked else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
