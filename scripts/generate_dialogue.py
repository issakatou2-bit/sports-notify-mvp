#!/usr/bin/env python3
"""
その日のハイライトとコメント欄から、対話の台本を作る。

なぜ対話にするのか:
  短編は「読み上げる」形式で、断りも留保も入れる場所が無い。
  「翻訳したもので、コレスポの見解ではありません」を毎回読んでいるが、
  定型文として流れていく。

  対話なら、断りが台詞になる。
    ずんだもん「これ、コレスポが言ってるのだ？」
    解説「いえ、現地の方が書いたことの翻訳です」
  同じ内容が、はるかに届く。

  そして問える相手がいると、面白い所で止まれる。
  防御率が0.05動いただけで中継が「急上昇」と出した話は、
  45秒の短編では説明する尺が無くて落ちていた。

誰が何を言うか:
  ずんだもん … 問いと相槌だけ。**何も断言しない。**
                問いは主張ではないので、事実の負担が増えない。
  解説        … めたんの柔らかい口調。渡した数字と、翻訳したものだけを話す。
                「詳しい人」ではなく「調べたことを話す人」。

材料の渡し方:
  モデルにAPIを触らせない。データ→事実→言葉の順で、
  モデルは最後の一段だけを担当する。

  試しに書いた台本で「1978年に防御率1.74を記録した投手です」と
  書いたが、それは渡した材料に無い知識だった。裏を取ったら
  正しかったものの、それは運であって仕組みではない。
  同じことをモデルにさせれば、いつか間違える。しかも
  具体的な数字は、間違っていても本当らしく聞こえる。

  だからコメントに出てくる選手名をコードで拾い、
  MLB公式APIで数字を引いてから渡す(enrich)。
  「リーグでも指折り」は判断だが、「MLB全体で1位」は事実。

出力: build/dialogue.json（synthesize_narration.py が読む形）

使い方:
  ANTHROPIC_API_KEY=xxx python3 scripts/generate_dialogue.py \
      --out build/dialogue.json
"""

import argparse
import datetime
import functools
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import mlb_splits  # noqa: E402
import textkey  # noqa: E402
import token_log  # noqa: E402

try:
    import anthropic
except ImportError:
    anthropic = None

# 台本だけ、いちばん良いモデルを使う。
#
# ここはニュアンスの仕事で、他の呼び出し（翻訳・要約・検算）とは
# 求めているものが違う。実際 Haiku の台本には、
#   ・コメントの意味を勝手に補う（「無名だということ」）
#   ・答えられない問いを立てて「分からないわね」で終わる
#   ・実にならない相槌が続く
# という形が繰り返し出た。指示を足しても、書き手の読みの浅さは
# 指示では埋まらない。
#
# 費用（入力6534/出力2000トークンの実測から、1日1本）:
#   Haiku 4.5  $1/$5    1本 $0.017  月 $0.50
#   Sonnet 5   $2/$10   1本 $0.033  月 $0.99
#   Opus 5     $5/$25   1本 $0.083  月 $2.48（考える分込みで月$4程度）
#
# API代の合計が月$1.34なので3倍以上になるが、それでも月$5。
# 1日1回しか呼ばないところで、ここをけちる理由が無い。
#
# 翻訳・検算・多言語化は回数が多いので Haiku のまま。
# 環境変数で差し替えられる。**比べるため。**
#
#   COLLESPO_DIALOGUE_MODEL=claude-sonnet-5  で1本作って見比べる
#
# 2026-09-04: Opus 5 から Sonnet 5 へ。
#
# Opusで5本作って、9/4の回は「コメント選びも反応も良い」という
# 評価になった。**ここまで来たなら、費用の安いほうで同じ質が
# 出るかを見る番。**文章を書く仕事はSonnetの得意分野でもある。
#
#   Opus 5    1本 $0.072（実測）  月 $2.2
#   Sonnet 5  1本 $0.029（見込み） 月 $0.9
#
# 材料の作り方（先発投手・勝率・進出争い・弾く指示）は
# 9/3〜9/4にだいぶ足したので、**モデルの読みに頼る部分は
# 前より減っている。**そのぶん軽いモデルでも保つ見込みがある。
#
# 数日出して見比べる。落ちるようなら1行戻す。
#
#   COLLESPO_DIALOGUE_MODEL=claude-opus-5  で元に戻せる
#
# 2026-10-04: Sonnet 5 から Sonnet 5.5 へ（本人「Sonnetって今5.5出てる」）。
# 単価は同じ（$2/$10）。呼び方（thinking・temperature・tool_choice を
# 指定しない素の呼び出し）はそのまま通る。**呼べなかったときだけ**
# Sonnet 5 で1度やり直す（FALLBACK_MODEL）。新しいモデル名で
# 長編が丸ごと止まるのを避けるため。
#
# 2026-12-23: Sonnet 5.5 から 5.6 へ（本人 OK、単価は同じ）。呼べなかったときは 5.5 で1度やり直す。
MODEL = os.environ.get("COLLESPO_DIALOGUE_MODEL") or "claude-sonnet-5-6"
FALLBACK_MODEL = "claude-sonnet-5-5"
# 考える深さ。Sonnet 5.5 は既定が high。台本は1日1本の文章書きで、
# 事実の誤りは後段の機械の検査が止める。**medium で質が保てるか見る**
# （本人「Sonnet5.5なら中でもいい感じの出来そう」10/4）。
# 落ちるようなら COLLESPO_DIALOGUE_EFFORT=high で戻せる。
EFFORT = os.environ.get("COLLESPO_DIALOGUE_EFFORT") or "medium"


def _create(client, **kw):
    """台本の呼び出し。モデル名が通らなければ FALLBACK_MODEL で1度だけ。

    断られた（stop_reason == "refusal"）ときは中身が空なので、
    理由を出して止める。黙って空の台本を検査へ回さない。
    """
    import anthropic
    global MODEL
    kw.setdefault("output_config", {"effort": EFFORT})
    try:
        resp = client.messages.create(model=MODEL, **kw)
    except (anthropic.NotFoundError, anthropic.BadRequestError) as e:
        if MODEL == FALLBACK_MODEL:
            raise
        print(f"::warning::{MODEL} を呼べません({e})。{FALLBACK_MODEL} でやり直します")
        MODEL = FALLBACK_MODEL
        resp = client.messages.create(model=MODEL, **kw)
    if getattr(resp, "stop_reason", None) == "refusal":
        det = getattr(resp, "stop_details", None)
        cat = getattr(det, "category", None) if det else None
        raise SystemExit(f"[error] 台本の生成を断られました（{cat}）")
    return resp


# 2026-10-07: 台本の呼び出しを Message Batches API（料金が半分）で出す。
#
# 長編は 15:10 ごろに作り始め、21:00 に予約公開。Batch はたいてい1時間以内、
# 最長24時間で返る。**締め切り（COLLESPO_BATCH_DEADLINE、既定 17:30）までに
# 返らなければ取り消して、いままでどおり _create で作る。**
# プロンプト・モデル・effort・後ろの検査は変えない（同じ params を載せるだけ）。
#
#   COLLESPO_DIALOGUE_BATCH=off   で、いままでの呼び方に戻せる
#   手で動かした回（workflow_dispatch）と手元のPCでは、待たずに今すぐ作る
#   （既定の auto のとき。COLLESPO_DIALOGUE_BATCH=on ならどこでも Batch）
#
# 費用は token_log.record(..., batch=True) で半額として残す。
# 中身は scripts/dialogue_batch.py（説明もそこに）。
def _ask(client, stage, *, guard_audit=None, **kw):
    """台本の呼び出し1回。Batch か、だめならいまの _create。費用もここで残す。"""
    import dialogue_batch
    import backstage_guard
    kw = backstage_guard.with_instruction(kw)

    def first():
        return dialogue_batch.run(
            client, stage, kw, model=MODEL, effort=EFFORT,
            direct=lambda: _create(client, **kw),
            record=lambda r, batch: token_log.record("dialogue", MODEL, r, batch=batch),
            after_submit=(_commit_batch_state
                          if os.environ.get("COLLESPO_BATCH_COMMIT") == "1"
                          else None))

    def retry():
        resp = _create(client, **kw)
        token_log.record("dialogue", MODEL, resp)
        return resp

    return backstage_guard.guard_response(first, retry, label='dialogue:'+stage,
                                           mode='lines',
                                           allowed=lambda: token_log.allowed('dialogue'),
                                           diagnostics=guard_audit)


def verified_fallback(m, mode, ps):
    """制作語で原稿を使えない場合も、取得済みの値/訳だけで短く作る。"""
    import backstage_guard
    lines = []
    def add(text, panel=None):
        if text and not backstage_guard.violations(text):
            tag = f'[{panel}]' if panel in ps else ''
            lines.append(f'めたん{tag}：{text}')
    if mode == 'numbers':
        import numbers_material as nmat
        for p in m.get('players') or []:
            name = p.get('name')
            row = p.get('_row') or p
            if row.get('type') == 'two_way':
                row = row.get('batting') or {}
            panel = next((key for key,value in ps.items() if value.get('name') == name),None)
            for unit,value in nmat._numbers(row).items():
                if not name or value is None:
                    continue
                shown = str(value)+unit
                if unit == '回' and re.fullmatch(r'\d+\.[12]',str(value)):
                    whole,part = str(value).split('.')
                    shown = f'{whole}回3分の{part}'
                add(f'{name}は{shown}です。',panel)
    else:
        result = (m.get('top') or {}).get('result') or {}
        if all(result.get(k) is not None for k in ('home_score','away_score','home_jp','away_jp')):
            add(f"{result['home_jp']}対{result['away_jp']}は{result['home_score']}対{result['away_score']}でした。",'score')
        import comment_actors
        for voice in m.get('voices') or []:
            if not comment_actors.check(voice.get('title'),voice.get('ja')):
                add(voice.get('ja'))
            for reply in voice.get('reply_ja') or []:
                if not comment_actors.check(reply.get('original'),reply.get('ja'),voice.get('title')):
                    add(reply.get('ja'))
    return '\n'.join(lines)


def _ask_or_fallback(client, stage, m, mode, ps, audit, **kw):
    import backstage_guard
    try:
        return _ask(client,stage,guard_audit=audit,**kw)
    except backstage_guard.BackstageError:
        # 訂正にも制作語が残っただけで日次動画を丸ごと失わない。
        # 危険な初稿には戻らず、モデルが書いていない取得値へ戻す。
        from types import SimpleNamespace
        audit['fallback'] = True
        text = verified_fallback(m,mode,ps)
        print('::warning::楽屋表現の原稿を不採用。取得済みの値/訳だけの短い原稿へ戻します')
        return SimpleNamespace(content=[SimpleNamespace(type='text',text=text)])


def _commit_batch_state(path):
    """出した直後に状態ファイルを押す。ジョブをやり直したとき、
    同じ依頼を二重に出さずに続きから待てるように。"""
    import subprocess
    subprocess.run(["bash", str(HERE / "commit_data.sh"),
                    "台本の Batch を出した", str(path)], check=False)


MLB_API = "https://statsapi.mlb.com/api/v1"

# 話者ID(VOICEVOX)。
#
# ずんだもんと四国めたんは、どちらも表記さえ出せば商用も可。
# 青山龍星のほうが解説役の声には合うが、個人事業主・法人契約は
# 許諾が要る。許諾が要るものを、自動で投稿する仕組みに入れない。
SPEAKER_ZUNDA = 3
SPEAKER_EXPLAIN = 2

# コメントから拾う名前の最短の長さ。
# 3文字以下だと "Sale" のような普通名詞と衝突する。
MIN_NAME = 5

# 1本で扱うコメントの数。
#
# 4本にしていたが、出来た台本は939字・1分46秒にしかならなかった。
# 3分に要るのは約1600字。**言葉を厚くするより、材料を増やす。**
# 水増しした一言は、聞けば分かる。
MAX_COMMENTS = 6

# 3分の動画に要る字数。実測から出した。
#
#   939字 → 106秒（ずんだもん1.5倍速・めたん1.35倍速）
#   つまり 8.9字/秒。180秒なら約1600字。
TARGET_CHARS = 1600
MIN_CHARS = 1250


def _get(url: str, timeout: int = 20):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def find_players(texts: list) -> list:
    """コメントに出てくる選手名らしきものを拾う。

    ラテン文字の固有名詞だけを見る。日本語のコメントは訳文なので、
    そちらから拾うと訳のゆれをそのまま引くことになる。
    原文のほうが綴りが安定している。
    """
    try:
        from notability_engine import MLB_TEAM_NAME_EN
        teams = {textkey.key(v) for v in MLB_TEAM_NAME_EN.values() if v}
        teams |= {textkey.key(w) for v in MLB_TEAM_NAME_EN.values()
                  for w in str(v).split()}
    except ImportError:
        teams = set()
    seen, out = set(), []
    for t in texts:
        for m in re.finditer(r"[A-Z][a-zA-Z" + chr(39) + "À-ɏ-]{" +
                             str(MIN_NAME - 1) + r",}", t or ""):
            # 「Misiorowski's」の所有格を落とす。付いたままだと
            # 順位表の名前と一致しない。
            w = re.sub(r"[" + chr(39) + chr(8217) + r"]s$", "", m.group(0))
            k = textkey.key(w)
            if k in seen or k in teams:
                continue          # 球団名は選手ではない
            seen.add(k)
            out.append(w)
    return out


def _roster_team(name: str,
                 roster_path: str = "data/roster_snapshot.json") -> str:
    """手元の名簿から所属を引く。姓だけでも当てる。引けなければ空。

    名簿は毎朝取っていて1400人ぶんある。APIを叩く前にここを見る。

    **同じ姓が2人いたら諦める。**取り違えは「調べていない」より悪い。
    """
    try:
        from notability_engine import MLB_TEAM_NAME_JP
        ros = json.loads(pathlib.Path(roster_path).read_text(
            encoding="utf-8")).get("players") or {}
    except Exception:                                # noqa: BLE001
        return ""
    key = textkey.key(name)
    hits = set()
    for v in ros.values():
        full = v.get("name") or ""
        if textkey.key(full) == key or textkey.key(
                textkey.surname(full) or "") == key:
            hits.add(str(v.get("team_id") or ""))
    if len(hits) != 1:
        return ""
    return MLB_TEAM_NAME_JP.get(hits.pop(), "")


def team_standing(jp_name: str,
                  postseason_path: str = "data/postseason.json") -> dict:
    """その球団のいまの勝敗と、リーグでの立ち位置。引けなければ空。

    「レッズは今日勝率.479で、ナ・リーグ中地区最下位」のように、
    **対戦している側の球団自身の強さ**を言うのに要る。
    比較のコメントに数字で返すには、比べられている側だけでなく、
    比べている側（＝いま見ている試合の球団）の数字も要る。
    """
    try:
        teams = json.loads(pathlib.Path(postseason_path).read_text(
            encoding="utf-8")).get("teams") or {}
    except Exception:                                # noqa: BLE001
        return {}
    for t in teams.values():
        if t.get("name") == jp_name:
            return t
    return {}


def team_mentions(texts: list, exclude_jp: set,
                  postseason_path: str = "data/postseason.json") -> list:
    """コメント・返信に出てくる、対戦の2球団以外の球団と、いまの勝率。

    なぜ要るのか:
      「CincinnatiはGiantsやRockies、Angelsより良くやってる」という
      返信は、比べている側がどれだけ弱いのかが分からないと
      意味が取れない。渡していなかったので、台本はこの返信を
      そのまま読むだけで終わっていた。

      勝率はもう毎日 postseason.py が取っている順位表にある。
      比較に出てきた球団だけを渡す。全30球団を渡すと埋もれる。
    """
    try:
        from notability_engine import MLB_TEAM_NAME_EN, MLB_TEAM_NAME_JP
        teams = json.loads(pathlib.Path(postseason_path).read_text(
            encoding="utf-8")).get("teams") or {}
    except Exception:                                # noqa: BLE001
        return []
    # 「Red Sox」「White Sox」「Blue Jays」のような2語の愛称。
    # 最後の1語(「Sox」「Jays」)だけでは他球団と紛れる。
    TWO_WORD = {"Red Sox", "White Sox", "Blue Jays"}
    text = " ".join(t for t in texts if t)
    out, seen = [], set(exclude_jp)
    for tid, en in MLB_TEAM_NAME_EN.items():
        jp = MLB_TEAM_NAME_JP.get(tid, en)
        if jp in seen:
            continue
        words = en.split()
        two = " ".join(words[-2:])
        nick = two if two in TWO_WORD else words[-1]
        # 都市名（先頭の語）でも当たるようにする。「Cincinnati」は
        # 「Reds」とは別の綴りで出てくることがある。
        candidates = [nick] + [w for w in words[:-1] if len(w) >= 5]
        # 大小文字は問わない。コメントは「giants」のように
        # 小文字で書かれることがある。
        if not any(re.search(r"\b" + re.escape(c) + r"\b", text, re.I)
                  for c in candidates):
            continue
        t = teams.get(tid) or {}
        if not t.get("w"):
            continue
        seen.add(jp)
        out.append({"name": jp, "w": t["w"], "l": t["l"],
                    "pct": t.get("pct")})
    return out


SEASON = os.environ.get("MLB_SEASON", "2026")

# 成績を足し合わせるときに見る項目。
# 途中で移籍した選手は、球団ごとに1行ずつ返ってくる（同じ選手が
# 2回出る）。数えるもの（本塁打・打点）は足せるが、率は足せない。
# 材料を足してから出し直す。
HIT_KEYS = ("atBats", "hits", "homeRuns", "rbi", "totalBases",
            "baseOnBalls", "hitByPitch", "sacFlies", "runs",
            "strikeOuts", "gamesPlayed")
PIT_KEYS = ("wins", "losses", "strikeOuts", "earnedRuns", "outs",
            "gamesStarted", "gamesPlayed")

# 出場が空いた期間を「まとまった離脱」と見なす日数。
#
# オールスター前後の中断は3〜4日なので、そこは拾わない。
# 8日空くのは、故障者リスト入り・マイナー降格・長期の欠場の
# いずれか。**どれなのかはAPIに書いていないので決めつけない。**
# 「出場が◯日空いた」という事実だけを渡す。
GAP_DAYS = 8

# 「戻ってきたばかり」と言える空白の長さ（日）。
#
# 上の GAP_DAYS は「離脱前と復帰後を比べる」ための空白で、
# 後ろに10試合以上あることを求めている。比較するにはそれが要る。
# だが**戻ってきたその日**は、必ずその条件から外れる。
#
# 9/9のヤンキース戦は、コメント欄が「Welcome back Aaron Judge」で
# 埋まっていたのに、台本は復帰を知らないまま進んだ。
# **コメントが言っていることを、こちらが知らない。**
# 9/11に、日数で決めるのをやめた。
#
# 5日空いた理由は、故障・休養・降格・打順から外れたのどれでもあり、
# 出場記録の隙間からは区別できない。実際9/10の長編で、先発投手の
# 中4日を「5日ぶりの復帰」と言う事故が出た。そのときは
# 「投手には出さない」で止めたが、**打者にも同じ推測が残っていた。**
#
# MLBは登録の動きを公式の記録として公開している。
# 「故障者リストから復帰した（activated）」と記録された日だけを
# 復帰として扱う。判定は `mlb_transactions.came_back`。
# 記録が取れない日は何も言わない。
#
# 旧 BACK_DAYS / BACK_WITHIN はここで使わなくなった。


def _team_id(jp_name: str) -> str:
    """日本語の球団名から球団ID。分からなければ空。"""
    try:
        from notability_engine import MLB_TEAM_NAME_JP
    except ImportError:
        return ""
    for tid, jp in MLB_TEAM_NAME_JP.items():
        if jp == jp_name:
            return str(tid)
    return ""


def _roster_id(name: str, roster_path: str = "data/roster_snapshot.json") -> str:
    """手元の名簿から選手ID。姓だけでも引くが、2人以上当たれば諦める。

    その日の朝に取った1400人ぶんの名簿が既にある。APIで探し直すより
    速いし、同姓の取り違えもここで止められる。
    """
    try:
        d = json.loads(pathlib.Path(roster_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    key = textkey.key(name)
    last = textkey.key(textkey.surname(name) or "")
    exact, sur = [], []
    for pid, p in (d.get("players") or {}).items():
        nm = p.get("name") or ""
        if textkey.key(nm) == key:
            exact.append(pid)
        elif last and textkey.key(textkey.surname(nm) or "") == last:
            sur.append(pid)
    if len(exact) == 1:
        return exact[0]
    if not exact and len(sur) == 1:
        return sur[0]
    return ""


def _add(splits: list, keys: tuple) -> dict:
    """複数行に分かれた成績を足す。移籍した選手のため。

    **合計の行を二重に数えない。**

    シーズン途中に移籍した選手は、MLB APIが3行返す。

      team=(なし)              numTeams=2  28本  ← 合計
      team=Washington Nationals            23本
      team=New York Yankees                 5本

    全部足すと56本になる。9/7の長編で実際にそう出た
    (「ルイス・ガルシア56本、ベン・ライス36本」)。176打点は
    歴代最多に迫る数字で、それが台本にも題にも入っていた。

    合計の行があるときは、それだけを使う。率(打率・OPS)も
    同じ材料から出し直すので、そこもまとめて正しくなる。
    """
    splits = mlb_splits.prefer_total(splits)
    t = {k: 0 for k in keys}
    for sp in splits:
        st = sp.get("stat") or {}
        for k in keys:
            try:
                t[k] += int(st.get(k) or 0)
            except (TypeError, ValueError):
                pass
    return t


def _hit_line(t: dict) -> str:
    """打者の1行。率は足した数から出し直す。"""
    ab = t.get("atBats") or 0
    if not ab:
        return ""
    h, tb = t.get("hits") or 0, t.get("totalBases") or 0
    bb, hbp = t.get("baseOnBalls") or 0, t.get("hitByPitch") or 0
    sf = t.get("sacFlies") or 0
    den = ab + bb + hbp + sf
    ops = ((h + bb + hbp) / den if den else 0) + tb / ab
    avg = ("%.3f" % (h / ab)).lstrip("0")
    return (f"打率{avg} {t.get('homeRuns', 0)}本 {t.get('rbi', 0)}打点 "
            f"OPS{('%.3f' % ops).lstrip('0')}")


def _pit_line(t: dict) -> str:
    """投手の1行。防御率は自責点とアウト数から出し直す。"""
    outs = t.get("outs") or 0
    if not outs:
        return ""
    era = (t.get("earnedRuns") or 0) * 27 / outs
    ip = outs // 3 + (outs % 3) / 10
    return (f"{t.get('wins', 0)}勝{t.get('losses', 0)}敗 "
            f"防御率{era:.2f} {ip:.1f}回 {t.get('strikeOuts', 0)}奪三振")


def _facts(m: dict) -> dict:
    """台詞と突き合わせるための、選手ごとの数字。

    渡した材料をそのまま平たくするだけ。ここで計算はしない
    (計算するなら、それは材料側の仕事で、間違いも一緒に写る)。
    """
    out = {}
    for sq in (m.get("squads") or {}).values():
        for h in (sq.get("hitters") or []):
            if h.get("name"):
                out.setdefault(h["name"], {})
                out[h["name"]]["本"] = h.get("hr")
                out[h["name"]]["打点"] = h.get("rbi")
        for pi in (sq.get("pitchers") or []):
            if pi.get("name"):
                out.setdefault(pi["name"], {})
                out[pi["name"]]["勝"] = pi.get("w")
                out[pi["name"]]["奪三振"] = pi.get("so")
    return out


def squad(jp_name: str) -> dict:
    """その球団の、いまの主な打者と投手。

    なぜ要るのか:
      コメント欄は、**チーム単位の節目**をよく話題にする。
      9/6の回では「30本トリオが完成したね」という高評価コメントに
      対して、めたんが「誰の名前も出ていないから分からないわね」と
      答えて終わった。実際にはホワイトソックスの本塁打は
      モンゴメリー31本・村上30本・バルガス30本で、**3人揃って
      30本という、そのコメントの通りのことが起きていた。**
      材料さえ渡っていれば、いちばん盛り上がる話にできた。

      これはこの日だけの話ではない。「うちには100打点が2人いる」
      「20勝カルテット」「.300打者が1人もいない」——コメント欄が
      言うのは、たいていこの形をしている。**特定の言い回しを
      当てにいくのではなく、その球団の顔ぶれを丸ごと渡す。**
      そうすれば、この形のコメントは全部その場で確かめられる。

    返すもの: {"hitters": [...], "pitchers": [...], "tiers": [...]}
    引けなければ空。**推測はしない。**
    """
    tid = _team_id(jp_name)
    if not tid:
        return {}
    try:
        d = _get(f"{MLB_API}/teams/{tid}/roster?rosterType=active"
                 f"&season={SEASON}&hydrate=person(stats(type=season,"
                 f"season={SEASON},group=[hitting,pitching]))", timeout=25)
    except Exception:                            # noqa: BLE001
        return {}

    try:
        from notability_engine import JP_PLAYERS_MLB
        jp_en = {x["name_en"]: x for x in JP_PLAYERS_MLB}
    except ImportError:
        jp_en = {}

    hit, pit, ours = [], [], []
    for e in d.get("roster") or []:
        p = e.get("person") or {}
        name = p.get("fullName") or ""
        # この球団にいる日本人選手。**コメントで名前が出ていなくても拾う。**
        # 日本語の番組で、その試合の球団に日本人選手がいるのに
        # 一度も触れないのは、いちばん見たい人を置き去りにしている。
        row = jp_en.get(name)
        if row:
            ours.append({"name_en": name, "name_jp": row["name_jp"],
                         "id": str(p.get("id") or ""),
                         "pos": "P" if row.get("type") == "pitcher" else ""})
            # 日本人選手だけは日本語表記にする。他は全部日本語なのに
            # ここだけ "Munetaka Murakami" と出るのは、画面でも
            # 読み上げでも据わりが悪い。
            name = row["name_jp"]
        for s in (p.get("stats") or []):
            grp = (s.get("group") or {}).get("displayName")
            sp = s.get("splits") or []
            if grp == "hitting":
                t = _add(sp, HIT_KEYS)
                line = _hit_line(t)
                if line and (t.get("atBats") or 0) >= 80:
                    hit.append({"name": name, "hr": t.get("homeRuns", 0),
                                "rbi": t.get("rbi", 0), "line": line})
            elif grp == "pitching":
                t = _add(sp, PIT_KEYS)
                line = _pit_line(t)
                if line and (t.get("outs") or 0) >= 90:
                    pit.append({"name": name, "w": t.get("wins", 0),
                                "so": t.get("strikeOuts", 0), "line": line})

    hit.sort(key=lambda x: (-x["hr"], -x["rbi"], x["name"]))
    pit.sort(key=lambda x: (-x["w"], -x["so"], x["name"]))

    # 「3人が30本以上」のような、コメントがそのまま言う形にして渡す。
    # 一覧を読めば分かることではあるが、**数えるのはこちらの仕事。**
    # モデルに数えさせると外れる。
    tiers = []
    for unit, key, steps, tail in (("本塁打", "hr", (40, 30, 20), "本"),
                                   ("打点", "rbi", (100, 80), "打点"),
                                   ("勝", "w", (15, 10), "勝")):
        pool = pit if key == "w" else hit
        for step in steps:
            got = [x for x in pool if x.get(key, 0) >= step]
            # いちばん高い区切りを1つだけ。20本以上が5人、30本以上が3人と
            # 並べると、同じことを2回言っているように見える。
            if len(got) >= 2:
                tiers.append(f"{unit}{step}以上が{len(got)}人: "
                             + "、".join(f"{x['name']}{x[key]}{tail}"
                                       for x in got))
                break
    return {"hitters": hit[:6], "pitchers": pit[:4], "tiers": tiers,
            "jp": ours}


@functools.lru_cache(maxsize=1)
def _transactions() -> dict:
    """登録の動きの記録。取れなければ空。"""
    try:
        import mlb_transactions
        return mlb_transactions.load()
    except Exception:                            # noqa: BLE001
        return {}


def _came_back(player_id: str, on: str) -> dict:
    """その選手が、直前に故障者リストから復帰していたか。

    **公式が「activated」と記録した日だけ。**出場の隙間からは
    推測しない。9/10に「先発投手の中4日」を「5日ぶりの復帰」と
    言った事故は、隙間を理由にしていたことが原因だった。
    """
    data = _transactions()
    if not data:
        return {}
    try:
        import mlb_transactions
        return mlb_transactions.came_back(data, player_id, on)
    except Exception:                            # noqa: BLE001
        return {}


def form(name: str, player_id: str = "", pos: str = "") -> dict:
    """その選手を、期間で分けた成績。

    なぜ要るのか:
      コメント欄は**期間の話**をする。「6週間離脱していた」
      「復帰してから別人だ」「最近になって上げてきた」。
      シーズン通算の1行しか渡っていないと、めたんは
      「シーズン全体の数字だから、そこまでは言えないわね」としか
      言えない。9/6の回が実際そうなった。**選手名が出ていて、
      公式の試合ログがあるのに、答えられなかった。**

      試合ログには、いつ出場したかが全部入っている。
      **出場が空いた期間はそこに現れる。**空白の前と後で分ければ、
      「離脱前と復帰後」の比較がそのまま作れる。直近15試合を足せば
      「最近」の話にも数字で答えられる。

      空白の理由（故障か、降格か、休養か）はAPIに書いていない。
      だから理由は決めつけず、「出場が◯日空いた」とだけ渡す。
      コメント側が「injury」と言っているなら、それはコメントの言い分
      として扱えばよい。
    """
    pid = player_id or _roster_id(name)
    if not pid:
        return {}
    group = "pitching" if (pos or "").upper() == "P" else "hitting"
    try:
        d = _get(f"{MLB_API}/people/{pid}/stats?stats=gameLog"
                 f"&season={SEASON}&group={group}", timeout=25)
    except Exception:                            # noqa: BLE001
        return {}
    sp = [x for x in ((d.get("stats") or [{}])[0].get("splits") or [])
          if x.get("date")]
    if len(sp) < 20:
        return {}
    sp.sort(key=lambda x: x["date"])
    keys = PIT_KEYS if group == "pitching" else HIT_KEYS
    line = _pit_line if group == "pitching" else _hit_line

    def span(rows):
        return line(_add(rows, keys))

    out = {"name": name, "group": group, "games": len(sp),
           "season": span(sp), "recent": span(sp[-15:])}

    # いちばん長い空白を探す。
    def days(a, b):
        ya, ma, da = (int(x) for x in a.split("-"))
        yb, mb, db = (int(x) for x in b.split("-"))
        return (datetime.date(yb, mb, db)
                - datetime.date(ya, ma, da)).days

    # 戻ってきたばかりか。**復帰したその日が、いちばん話題になる。**
    #
    # 下の gap は「いちばん長い空白」で、後ろに10試合以上あることを
    # 求めている。比較にはそれが要るが、戻ってきた直後は必ず外れる。
    # ここは条件を分けて、直近だけを見る。
    #
    # **投手には出さない。**
    #
    # 9/10の長編で「Brady Bassoは5日ぶりの出場。9月4日以来、
    # この9日に復帰しての1試合目」と言った。**先発投手が5日空くのは
    # 中4日のローテーションそのもので、離脱でも復帰でもない。**
    # 野球を知らない人の書き方になっていた。
    #
    # 救援は2〜3日、先発は5〜6日で回る。役割で間隔が違うので、
    # 「何日空いたか」だけでは離脱かどうか決められない。
    # 同じ判断を `jp_absence.py`（成績の回）では最初からしていた
    # ——「投手は見ない。中5日で5日空くのがふつう」と書いてある。
    # **同じ罠を、片方だけ避けていた。**
    # 打者でも「出場が空いた」理由は分からない。故障・休養・降格・
    # 打順から外れた、どれも同じ空白に見える。
    #
    # **推測をやめた。**MLBは登録の動きを公式の記録として公開して
    # いるので、「故障者リストから復帰した」と記録された日だけを
    # 復帰として扱う（`mlb_transactions.py`）。記録が取れない日は
    # back を出さない。「復帰ではない」ではなく「そうは言えない」。
    #
    # 投手をここで返しているのは変えない。投げる間隔は役割で違い、
    # 中4日を離脱と呼ぶ形が9/10に実際に出た。
    if group == "pitching":
        return out
    back_rec = _came_back(pid, sp[-1]["date"])
    if back_rec:
        # 復帰の日以降の試合だけを数える。
        since = back_rec["date"][:10]
        after = [x for x in sp if x["date"] >= since]
        out["back"] = {
            "since": since,
            "on": sp[-1]["date"],
            "games": len(after) or 1,
            "line": span(after or sp[-1:]),
            # 公式の文をそのまま添える。こちらで言い換えない。
            "note": back_rec.get("text", ""),
        }

    gap, at = 0, -1
    for i in range(len(sp) - 1):
        n = days(sp[i]["date"], sp[i + 1]["date"])
        if n > gap:
            gap, at = n, i
    if gap >= GAP_DAYS and at >= 9 and len(sp) - at - 1 >= 10:
        before, after = sp[:at + 1], sp[at + 1:]
        out["gap"] = {
            "days": gap, "from": sp[at]["date"], "to": sp[at + 1]["date"],
            "before": f"{len(before)}試合 {span(before)}",
            "after": f"{len(after)}試合 {span(after)}",
        }
        # 「離脱前は60本ペースだった」という言い分に、数字で応じられる
        # ようにする。162試合に伸ばすだけで、新しい事実は足していない。
        if group == "hitting":
            hr = _add(before, HIT_KEYS).get("homeRuns", 0)
            if hr >= 5:
                out["gap"]["pace"] = (
                    f"空白より前のペースを162試合に伸ばすと"
                    f"{round(hr * 162 / len(before))}本")
    return out


def lookup(name: str) -> dict:
    """その選手の、確かめられる数字。引けなければ空。

    people/search で人を特定し、リーグの順位表に載っていれば
    その順位も付ける。ここで返すものだけが台本に出てよい。
    """
    try:
        d = _get(f"{MLB_API}/people/search?names="
                 + urllib.parse.quote(name))
    except Exception:                            # noqa: BLE001
        return {}
    ppl = d.get("people") or []
    if len(ppl) != 1:
        # 同姓が複数いるときは諦める。取り違えるくらいなら出さない。
        return {}
    p = ppl[0]
    return {"name": p.get("fullName"), "id": p.get("id"),
            "pos": (p.get("primaryPosition") or {}).get("abbreviation", "")}


def leaders(category: str, group: str, limit: int = 30) -> dict:
    """リーグ上位。名前で引けるように辞書にして返す。"""
    try:
        d = _get(f"{MLB_API}/stats/leaders?leaderCategories={category}"
                 f"&season={os.environ.get('MLB_SEASON', '2026')}"
                 f"&sportId=1&limit={limit}&statGroup={group}")
    except Exception:                            # noqa: BLE001
        return {}
    # 姓でも引けるようにする。コメントに出るのは姓だけのことが多い
    # (「Misiorowski's ERA」)。順位表はフルネームで返ってくる。
    out = {}
    for cat in d.get("leagueLeaders") or []:
        for x in cat.get("leaders") or []:
            nm = (x.get("person") or {}).get("fullName")
            if not nm:
                continue
            v = (x.get("rank"), x.get("value"), nm)
            out[textkey.key(nm)] = v
            last = textkey.surname(nm)
            if last:
                # 同姓が2人いたら、姓では引けなくする。取り違えは
                # 「調べていない」より悪い。
                lk = textkey.key(last)
                out[lk] = None if lk in out and out[lk] != v else v
    return {k: v for k, v in out.items() if v}


def team_of(name: str) -> str:
    """その選手のいまの所属。引けなければ空。

    なぜ要るのか:
      コメントに出てくる選手の所属を、モデルが対戦カードから
      推測して外していた。「これはタイガースの打者の話」と
      書かれた Kyle Tucker は、実際はドジャースの選手。

      禁じるだけでは足りない。**引いて渡せば推測する必要が無い。**
      people/search で人を特定し、そこから現所属を取る。
      同姓が複数いるときは諦める（取り違えは「調べていない」より悪い）。
    """
    # まず手元の名簿を見る。**その日の朝に取ったものが既にある。**
    #
    # ここは1人につきAPIを2回叩く。返信も見るようにして名前が
    # 増えたので、1本あたり20回になっていた。名簿(1400人)に
    # 載っていれば0回で済む。載っていない選手だけAPIへ行く。
    hit = _roster_team(name)
    if hit:
        return hit
    try:
        d = _get(f"{MLB_API}/people/search?names="
                 + urllib.parse.quote(name))
        ppl = d.get("people") or []
        if len(ppl) != 1:
            return ""
        pid = ppl[0].get("id")
        q = _get(f"{MLB_API}/people/{pid}?hydrate=currentTeam")
        en = ((q.get("people") or [{}])[0].get("currentTeam")
             or {}).get("name", "") or ""
        if not en:
            return ""
        # 日本語名に直す。英語のままだと、他は全部日本語なのに
        # ここだけ「Toronto Blue Jays」と混じって出る。
        try:
            from mlb_buzz import jp_team
            return jp_team(en)
        except ImportError:
            return en
    except Exception:                            # noqa: BLE001
        return ""


def enrich(comments: list) -> list:
    """コメントに出てくる選手について、確かめられる数字を集める。

    ここが「渡していない知識を語らせない」ための仕掛け。
    モデルに調べさせるのではなく、コードが調べてから渡す。
    """
    names = find_players([c.get("title", "") for c in comments])
    if not names:
        return []
    era = leaders("earnedRunAverage", "pitching")
    ops = leaders("onBasePlusSlugging", "hitting")
    out = []
    for n in names[:6]:
        k = textkey.key(n)
        rank = era.get(k) or ops.get(k)
        if not rank:
            continue
        stat = "防御率" if k in era else "OPS"
        # 順位表が返したフルネームをそのまま使う。
        # people/search を挟むと同姓で外れることがあり、
        # 順位表の名前のほうが確かめた出どころに近い。
        out.append({"name": rank[2], "stat": stat,
                    "rank": rank[0], "value": rank[1]})
        print(f"[info] {rank[2]}: {stat} リーグ{rank[0]}位 {rank[1]}")
    return out


def material(buzz_path: str, voices_path: str) -> dict:
    """台本の材料。全て取得済みのものだけ。"""
    def load(p):
        try:
            return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    b, v = load(buzz_path), __import__('fan_privacy').material(load(voices_path))
    vids = b.get("videos") or []
    if not vids:
        return {}

    # どの動画を扱うかは mlb_buzz が決めている。
    # ここで選び直すと、local_voices が集めたコメントと
    # 別の動画になる。**並べ替えは1か所。**
    top = vids[0]
    voices = (v.get("voices") or [])[:MAX_COMMENTS]
    # コメントに日本人選手が出ていたら、その名前を残す。
    #
    # 28日間の実測で、**題に日本人選手の名前が入っている動画は
    # 再生が2.8倍（468回 vs 168回）、登録者は12人 vs 0人**だった。
    # チャンネルの登録者14人のうち12人がこの形から来ている。
    # ここまではっきり差が出ているものを、題で使わない手は無い。
    jp = []
    try:
        import mentioned
        for c in voices:
            src = (c.get("title") or "") + " " + " ".join(
                (r.get("text") or "") for r in (c.get("reply") or []))
            # **日本人選手だけ。** mentioned.find は MLB全体の名簿を
            # 見るので Tarik Skubal も返す。題に出すのは
            # 「日本人選手の名前」なので、そこを絞る。
            for nm in mentioned.japanese_in(src):
                if nm not in jp:
                    jp.append(nm)
    except Exception as e:                       # noqa: BLE001
        print(f"[info] 日本人選手の拾い出しを飛ばします({e})")
    if jp:
        print("[info] コメントに出ている日本人選手: " + "、".join(jp))
    # コメントに出てくる選手の所属を、こちらで引いておく。
    # 渡さないと、モデルが対戦カードから推測して外す。
    #
    # 返信の原文も見る。以前はコメント本文(title)しか見ておらず、
    # 返信で名前が出てきた選手（「Dylan Cease」のような）は
    # 所属を引く機会が無かった。原文は reply_texts、または
    # reply_ja[].original に入っている。
    texts = []
    for c in voices:
        texts.append(c.get("title", ""))
        texts += c.get("reply_texts") or []
        texts += [r.get("original", "") for r in (c.get("reply_ja") or [])]
    teams = {}
    for n in find_players(texts)[:10]:
        tm = team_of(n)
        if tm:
            teams[n] = tm
            print(f"[info] {n}: {tm}")

    # コメント・返信に出てくる、対戦の2球団以外の球団の勝率。
    # 「CincinnatiはGiantsより良くやってる」のような比較コメントは、
    # 比べている側の弱さが分からないと意味が取れない。
    exclude = set()
    if top.get("result"):
        exclude = {top["result"].get("away_jp"), top["result"].get("home_jp")}
    others = team_mentions(texts, exclude)
    if others:
        print("[info] コメントに出てくる他球団: "
             + "、".join(f"{o['name']}{o['pct']}" for o in others))

    # 対戦する2球団の顔ぶれ。
    #
    # コメント欄はチーム単位の節目をよく言う（「30本トリオが完成した」
    # 「うちには100打点が2人いる」）。誰のことかが渡っていないと、
    # そこで会話が終わる。**言い回しを当てにいくのではなく、
    # その球団の主な打者と投手をまるごと渡す。**
    res = top.get("result") or {}
    squads = {}
    for jpn in (res.get("away_jp"), res.get("home_jp")):
        if not jpn:
            continue
        sq = squad(jpn)
        if sq:
            squads[jpn] = sq
            if sq.get("tiers"):
                print(f"[info] {jpn}: " + " / ".join(sq["tiers"]))

    # 期間を指すコメントに数字で答えるための、選手ごとの試合ログ。
    # 日本人選手を先に見る。この番組を見ている人が知りたいのはそこで、
    # 実測でも題に日本人選手名がある回は再生が2.8倍だった。
    forms = []
    try:
        from notability_engine import JP_PLAYERS_MLB
        by_jp = {x["name_jp"]: x for x in JP_PLAYERS_MLB}
    except ImportError:
        by_jp = {}
    want, seen = [], set()
    for nm in jp[:2]:
        row = by_jp.get(nm)
        if row and row["name_en"] not in seen:
            seen.add(row["name_en"])
            want.append((row["name_en"], nm,
                         "P" if row.get("type") == "pitcher" else "", ""))
    # コメントに名前が出ていなくても、対戦した2球団に日本人選手が
    # いれば引く。9/3のブルージェイズ戦には岡本和真がいたが、
    # コメントに名前が無かったので一度も触れられなかった。
    for sq in squads.values():
        for row in sq.get("jp") or []:
            if len(want) < 3 and row["name_en"] not in seen:
                seen.add(row["name_en"])
                # 選手IDは名簿を引き直さずに済むよう、そのまま渡す
                want.append((row["name_en"], row["name_jp"], row["pos"],
                             row.get("id", "")))
    # コメントで名前が挙がった選手も引く。
    #
    # 9/9のヤンキース戦は、いちばん高評価のコメントも、いちばん返信が
    # ついたコメントも Aaron Judge の話だった。ところが want に入るのは
    # 日本人選手とその日の主役だけで、**コメントが話している当人の
    # 材料が無かった。**「お帰りなさい」と言われているのに、台本は
    # 復帰を知らないまま進んだ。
    #
    # 名前を拾うのは英語の原文から。訳文は表記が揺れる。
    try:
        import mentioned as _mn
        _text = " ".join((x.get("title") or "") + " "
                         + " ".join(x.get("reply_texts") or [])
                         for x in (voices or []))
        for _row in _mn.find(_text, limit=3):
            _en = _row.get("name") or ""
            if _en and _en not in seen and len(want) < 6:
                seen.add(_en)
                want.append((_en, _en,
                             "P" if _row.get("type") == "pitcher" else "",
                             ""))
    except Exception as _e:                      # noqa: BLE001
        print(f"[info] コメントの選手を引けません({_e})")

    star = res.get("star_name")
    if star and star not in seen and len(want) < 4:
        # 打者か投手かは成績の書き方で分かる（投手の行には「回」が入る）
        want.append((star, star, "P" if "回" in (res.get("star_line") or "")
                     else "", ""))
    for en, label, pos, pid in want:
        fm = form(en, player_id=pid, pos=pos)
        if fm:
            fm["label"] = label
            forms.append(fm)
            print(f"[info] {label}: 通算 {fm['season']} / 直近15試合 "
                  f"{fm['recent']}"
                  + (f" / 出場が{fm['gap']['days']}日空いた期間あり"
                     if fm.get("gap") else ""))

    return {"top": top, "voices": voices, "teams": teams, "jp": jp,
            "other_teams": others, "squads": squads, "forms": forms,
            "source": v.get("source", "")}


def situation(m: dict) -> dict:
    """その日の試合と、コメント欄の空気。**コードで決める。**

    なぜここでやるのか:
      台本が「コメントの長さ」の話になった日があった。
      いちばん短いコメント、いちばん長い返信——それはそれで
      面白いが、**その日の試合が何だったかと関係が無い。**
      材料をただ順に読むと、いつでも成り立つ形に落ちる。

      10対1の大敗で、コメント欄が荒れ気味。これはこの日にしか
      無い状況で、話し方もそこから決まる。接戦の日、誰かが
      大記録を作った日、打ち合いの日では、コメント欄の空気も、
      2人が話すことも変わる。

      **判定はコードでやる。**モデルに「今日はどういう日か」を
      決めさせると、材料に無いことを根拠にし始める。
      点差も、失策も、コメントの調子も、もう手元にある数字。
    """
    res = m.get("top", {}).get("result") or {}
    a, h = res.get("away_score"), res.get("home_score")
    out = {"shape": "", "flow": "", "mood": "", "notes": []}
    if isinstance(a, int) and isinstance(h, int):
        margin, total = abs(a - h), a + h
        win = res.get("home_jp") if h > a else res.get("away_jp")
        lose = res.get("away_jp") if h > a else res.get("home_jp")
        out["win"], out["lose"] = win, lose
        out["margin"], out["total"] = margin, total
        if margin >= 6:
            out["shape"] = f"{margin}点差の大差。{lose}の大敗"
        elif margin <= 1:
            out["shape"] = f"{margin}点差の接戦"
        else:
            out["shape"] = f"{margin}点差"
        if total >= 12:
            out["shape"] += "。両軍で%d点入った打ち合い" % total
        elif total <= 3:
            out["shape"] += "。両軍で%d点しか入らない投手戦" % total

        # 点の入り方。序盤で決まったのか、終盤に動いたのか。
        inn = [i for i in (res.get("innings") or []) if i.get("num")]
        wk = "home" if h > a else "away"
        lk = "away" if h > a else "home"
        run_w = run_l = 0
        decided = None
        for i in inn:
            run_w += i.get(wk) or 0
            run_l += i.get(lk) or 0
            if decided is None and run_w - run_l >= 3:
                decided = i["num"]
        if decided:
            when = ("序盤" if decided <= 3 else
                    "中盤" if decided <= 6 else "終盤")
            out["flow"] = f"{when}（{decided}回）には{win}が3点差をつけていた"
        # 追いかけた側が一度でも前に出ていたか
        run_w = run_l = 0
        for i in inn:
            run_w += i.get(wk) or 0
            run_l += i.get(lk) or 0
            if run_l > run_w:
                # 「。ドジャースが先に前に出た」と句点で始まる文が
                # 出た日がある。3点差がつかなかった試合では
                # flow が空のまま、ここで足していた。
                out["flow"] += ("。" if out["flow"] else "") +                     f"{lose}が先に前に出た回もある"
                break
        # 延長。**その試合でいちばん語れるところなので、必ず拾う。**
        # 9/2のカージナルス対ドジャースは10回に3点入って決まったが、
        # 延長だと渡していなかったので台本に一度も出てこなかった。
        if len(inn) > 9:
            last = inn[-1]
            got = (last.get("away") or 0) + (last.get("home") or 0)
            out["flow"] += ("。" if out["flow"] else "") +                 f"{len(inn)}回まで延長" + (f"、最後の回に{got}点入った"
                                          if got else "")

    # ポストシーズンのシリーズの中の位置。**この試合が決着の試合だったかを取り違えない。**
    # 10/9 の長編が第4戦（試合後2勝2敗）を「2勝2敗の決着戦」と語った。
    se = res.get("series") or {}
    if se.get("game_number"):
        line = f"この試合は{se.get('name') or 'シリーズ'}の第{se['game_number']}戦"
        if se.get("before_jp"):
            line += f"。試合の前は{se['before_jp']}"
        line += f"。この試合のあと{se.get('after_jp') or se.get('after')}"
        if se.get("is_over"):
            line += "。この試合でシリーズが決着した"
        else:
            line += "。シリーズはまだ決着していない（この試合を決着戦・最終戦と呼ばない）"
            if se.get("next"):
                line += f"。次の{se['next']}"
        out["notes"].append(line)

    # 守備と安打。大敗の日はここに理由が出ていることが多い。
    for side, key in (("away_jp", "away"), ("home_jp", "home")):
        e = res.get(key + "_errors")
        if isinstance(e, int) and e >= 2:
            out["notes"].append(f"{res.get(side)}は失策{e}")

    # コメント欄の調子。local_voices が1件ずつ付けている。
    tones = {}
    for c in m.get("voices") or []:
        tones[c.get("tone") or "中立"] = tones.get(c.get("tone") or "中立",
                                                   0) + 1
    n = sum(tones.values())
    if n:
        neg, pos = tones.get("批判", 0), tones.get("称賛", 0)
        if neg >= max(2, n * 0.6):
            out["mood"] = f"{n}件中{neg}件が批判寄り。荒れ気味"
        elif pos >= max(2, n * 0.6):
            out["mood"] = f"{n}件中{pos}件が称賛寄り"
        elif neg and pos:
            out["mood"] = f"称賛{pos}件と批判{neg}件で割れている"
        else:
            out["mood"] = f"{n}件、目立った偏りは無い"
    out["tones"] = tones
    return out


def angle(sit: dict) -> list:
    """その日の切り口。situation から、話の軸を1つに決める。

    「どう料理するか」をここで決めておかないと、材料を順に
    読むだけの台本になる。**軸は1つ。**2つ立てると散る。
    """
    m = sit.get("margin")
    lose, win = sit.get("lose", ""), sit.get("win", "")
    if m is None:
        return ["軸: コメント欄でいちばん支持されている見方と、"
                "それに反対している返信。**その2つのぶつかりを追う。**"]
    if m >= 6:
        return [
            f"軸: **{lose}のファンが、この負けをどう受け止めているか。**",
            "大敗の日は、コメント欄が試合そのものより「ファンの心境」になる。",
            f"{win}を褒める話に寄せない。コメント欄がそこを見ていない。",
            "同じ負けに対して、突き放す人・かばう人・笑う人が並んでいるはず。"
            "**その温度差を並べる。**",
        ]
    if m <= 1:
        return [
            "軸: **どこで決まったか。**接戦の日は、1点の出入りが全部の意味を持つ。",
            "コメント欄も勝った側と負けた側で割れているはず。両方出す。",
        ]
    if (sit.get("total") or 0) >= 12:
        return [
            "軸: **点の取り合いそのもの。**投手が何人も出た試合なので、"
            "コメント欄は継投の話になりやすい。",
        ]
    if (sit.get("total") or 0) <= 3:
        return [
            "軸: **投げ合い。**点が入らない試合は、1点の重みが主題になる。",
            "両先発投手の投球内容から入る。",
        ]
    return [
        "軸: **コメント欄でいちばん支持されている見方と、それへの反論。**",
        "賛否が割れているところを1つ選んで、そこを掘る。",
    ]


def facts(m: dict, extra: list) -> str:
    """モデルに渡す事実。ここに無いことは書かせない。"""
    top = m["top"]
    res = top.get("result") or {}
    lines = [
        "## その日いちばん見られたハイライト（MLB公式チャンネルの動画）",
        "※ この動画を出しているのはMLB公式であって、コレスポではない。",
        "  コレスポは、その動画とコメント欄を毎日見て話す番組。",
        "  「うちのハイライト」「このチャンネルのハイライト」とは言わない。",
        f"動画の題（原文）: {top.get('title') or ''}",
        f"何の試合か: {top.get('topic_jp') or top.get('matchup')}",
        f"再生回数: {top.get('views', 0):,}回",
    ]
    if res.get("away_jp"):
        lines.append(f"結果: {res['away_jp']} {res.get('away_score')} "
                     f"- {res.get('home_score')} {res['home_jp']}")
        for player in res.get('batting_facts') or []:
            if player.get('runs') is not None:
                lines.append(f"この試合の得点: {player['name']} {player['runs']}得点。安打数とは別の値。")
        # 対戦している2球団自身の、いまの勝敗と地区順位。
        # コメントが「Cincinnatiはあそこよりマシ」のように自チームの
        # 強さを主張していたら、その主張を数字で受けられるようにする。
        for jp in (res["away_jp"], res["home_jp"]):
            st = team_standing(jp)
            if st.get("w"):
                where = st.get("division", "")
                if st.get("div_rank"):
                    where += f"{st['div_rank']}位"
                # **地区順位だけでは強さが伝わらない。**
                #
                # ブルージェイズは勝率.496で地区4位だが、
                # ワイルドカード争いには残っていた。そこを渡さないと
                # 「気の長い応援なのだ」のような、実態とずれた
                # 相槌になる（実際そうなった）。
                # 進出圏内なら第何シードか、外なら何ゲーム差かを足す。
                race = ""
                if st.get("clinched"):
                    race = "、進出決定"
                elif st.get("seed"):
                    race = f"、いまなら第{st['seed']}シードで進出圏内"
                elif st.get("wc_gb") not in (None, "-", "E"):
                    # **圏内か圏外かを言葉で書く。**
                    # 「ワイルドカードまで0.5ゲーム差」だけだと、
                    # 中にいるのか外にいるのか読み取れない。
                    gb = str(st["wc_gb"])
                    race = (f"、ワイルドカード圏内で6位に{gb.lstrip('+')}"
                            "ゲーム差をつけている"
                            if gb.startswith("+") else
                            f"、いまは圏外で、進出圏内まであと{gb}ゲーム")
                elif st.get("wc_gb") == "E":
                    race = "、進出の可能性は消滅"
                if isinstance(st.get("magic"), int):
                    race += f"（地区優勝マジック{st['magic']}）"
                lines.append(
                    f"{jp}のいまの成績: {st['w']}勝{st['l']}敗"
                    f"（勝率{st.get('pct')}"
                    + (f"、{where}" if where else "") + race + "）")
    if top.get("game_date"):
        lines.append(f"試合が行われた日（現地）: {top['game_date']}")
    inn = [i for i in (res.get("innings") or []) if i.get("num")]
    if inn:
        # **回ごとの得点は画面のスコアボードに出る。口では言わない。**
        # 以前は「1回に2点、2回に1点で3点先取…」と全部読み上げていた。
        # 冗長なうえ、タイトル・サムネイルで本題(コメント欄)を
        # 見に来た人にとって、序盤の説明が長すぎた。
        lines.append("回ごとの得点(先攻/後攻・画面のスコアボードに出るので"
                     "逐一読み上げない): "
                     + " ".join(f"{i.get('away')}" for i in inn)
                     + " / " + " ".join(f"{i.get('home')}" for i in inn))
    # 安打と失策。**大敗の日は、たいていここに理由が出ている。**
    if isinstance(res.get("away_hits"), int):
        lines.append(f"安打: {res['away_jp']} {res['away_hits']}本 / "
                     f"{res['home_jp']} {res.get('home_hits')}本")
    if isinstance(res.get("away_errors"), int):
        lines.append(f"失策: {res['away_jp']} {res['away_errors']} / "
                     f"{res['home_jp']} {res.get('home_errors')}")
    # 両先発投手。**必ず両方渡す。**
    #
    # コメント欄は先発投手の名前で盛り上がることが多い
    # (「Mizeは災厄だった」)。目立った選手(star)は打者・投手どちらか
    # 1人しか選ばれないので、別に渡す。これがあることで、
    # 先発投手を名指しするコメントに中身のある返しができる。
    for side, label in (("away", "先攻"), ("home", "後攻")):
        st = res.get(side + "_starter")
        if st:
            lines.append(f"{label}の先発投手: "
                         f"{st['name']}（{st['team']}） {st['line']}")
    if res.get("star_name"):
        # 所属を必ず書く。書かないとモデルが対戦カードから推測して外す。
        team = res.get("star_team")
        who = f"{res['star_name']}（{team}）" if team else res["star_name"]
        lines.append(f"目立った選手: {who} {res.get('star_line', '')}")
        if not team:
            lines.append("※ この選手がどちらのチームかは分かっていません。"
                         "どちらの所属かを書かないでください")

    lines += ["", f"## コメント欄（{m.get('source')}・翻訳）"]
    for i, c in enumerate(m["voices"], 1):
        lines.append(f"{i}. [{c.get('tone', '中立')} "
                     f"高評価{c.get('likes', 0)}件 "
                     f"返信{c.get('replies', 0)}件] {c.get('ja', '')}")
        for r in (c.get("reply_ja") or [])[:2]:
            lines.append(f"   返信: {r.get('ja', '')}")

    if m.get("teams"):
        lines += ["", "## コメントに出てくる選手の、いまの所属（MLB公式）",
                  "**ここに書いてある所属だけを使うこと。**",
                  "書いていない選手は、どこの所属かに触れない。",
                  "対戦カードから推測しない"]
        for n, tm in m["teams"].items():
            lines.append(f"- {n}: {tm}")

    if m.get("other_teams"):
        lines += ["", "## コメントに出てくる、対戦の2球団以外の球団の勝率"
                  "（MLB公式）",
                  "比較のコメント（「あそこよりマシだ」のような）に"
                  "根拠を付けるための数字。使わなくてもよい"]
        for o in m["other_teams"]:
            lines.append(f"- {o['name']}: {o['w']}勝{o['l']}敗"
                         f"（勝率{o['pct']}）")

    if m.get("squads"):
        lines += ["", "## 対戦した2球団の、いまの主な選手（MLB公式）",
                  "コメントが**チーム単位の節目**を言ったときに使う材料。",
                  "「30本トリオ」「100打点が2人」「.300打者が1人もいない」",
                  "のようなコメントは、ここを見れば誰のことか分かる。",
                  "**名前が書いていないからといって「分からない」で",
                  "終わらせない。** 数えたものは下の行にしてあるので、",
                  "そのまま使ってよい。ここに無い選手には触れない。"]
        for jpn, sq in m["squads"].items():
            lines.append(f"### {jpn}")
            for t in sq.get("tiers") or []:
                lines.append(f"- （数えたもの）{t}")
            for h in sq.get("hitters") or []:
                lines.append(f"- {h['name']}: {h['line']}")
            for x in sq.get("pitchers") or []:
                lines.append(f"- {x['name']}: {x['line']}")

    if m.get("forms"):
        lines += ["", "## 期間で分けた成績（MLB公式の試合ログ）",
                  "「離脱していた」「復帰してから」「最近は」のような、",
                  "**期間を指すコメントに数字で答えるための材料。**",
                  "シーズン通算しか無いと「そこまでは言えない」で終わる。",
                  "ここにあれば言える。",
                  "※ 出場が空いた理由（故障・降格・休養）はAPIに無い。",
                  "  こちらから理由を決めつけない。コメントが「injury」と",
                  "  言っているなら、それはコメントの言い分として扱う。",
                  "※ ここに名前があるのは**その球団に所属している**",
                  "  という意味で、今日の試合に出たとは限らない。",
                  "  今日の成績は上の「目立った選手」「先発投手」だけ。",
                  "  「今日打った」「今日投げた」とは書かない。"]
        for f in m["forms"]:
            lines.append(f"- {f['label']}: シーズン {f['games']}試合 "
                         f"{f['season']}")
            lines.append(f"  直近15試合: {f['recent']}")
            b = f.get("back")
            if b:
                lines.append(f"  **{b['days']}日ぶりに出場（{b['since']}"
                             f"以来、{b['on']}に復帰）**")
                lines.append(f"  復帰後{b['games']}試合: {b['line']}")
            g = f.get("gap")
            if g:
                lines.append(f"  出場が{g['days']}日空いた期間: "
                             f"{g['from']} → {g['to']}")
                lines.append(f"  その空白より前: {g['before']}")
                lines.append(f"  その空白より後: {g['after']}")
                if g.get("pace"):
                    lines.append(f"  {g['pace']}")

    if extra:
        lines += ["", "## コメントに出てくる選手の、確かめた数字",
                  "（MLB公式のリーグ順位。これ以外の経歴・記録は書かないこと）"]
        for e in extra:
            lines.append(f"- {e['name']}: {e['stat']} "
                         f"リーグ{e['rank']}位（{e['value']}）")

    # その日がどういう日か。**上の数字から機械的に出したもので、
    # 新しい事実ではない。**話の軸をここで1つに決める。
    sit = situation(m)
    lines += ["", "## 今日はどういう日か（上の数字から判定したもの）"]
    if sit.get("shape"):
        lines.append(f"試合の形: {sit['shape']}")
    if sit.get("flow"):
        lines.append(f"点の入り方: {sit['flow']}")
    for n in sit.get("notes") or []:
        lines.append(f"目につく数字: {n}")
    if sit.get("mood"):
        lines.append(f"コメント欄の空気: {sit['mood']}")
    lines += ["", "## この日の切り口"] + angle(sit)
    return "\n".join(lines)


def panels(m: dict, extra: list) -> dict:
    """画面中央に出す情報の札。台詞と対応させるための鍵つき。

    なぜここで作るのか:
      16:9の画面は、左右に人・下に台詞を置くと、真ん中が丸ごと空く。
      そこに「いま話していること」を出したい。

      ただし**中身をモデルに作らせない**。作らせると、画面に映る
      数字が台詞と同じ根拠を持たなくなる。ここで事実から組み立てて、
      モデルには「どれを出すか」の鍵だけを選ばせる。
      知らない鍵を返してきたら、その指定は捨てる(前の札のまま)。
    """
    top, res = m["top"], (m["top"].get("result") or {})
    out = {"topic": {"type": "topic",
                     "topic": top.get("topic_jp")
                              or top.get("matchup") or "MLB"}}

    if res.get("away_jp") and res.get("home_jp"):
        out["score"] = {
            "type": "score",
            "away": res["away_jp"], "home": res["home_jp"],
            "away_score": res.get("away_score"),
            "home_score": res.get("home_score"),
            "innings": [i for i in (res.get("innings") or []) if i.get("num")],
        }
    if top.get("views"):
        out["views"] = {
            "type": "views",
            "title": top.get("topic_jp") or top.get("matchup") or "",
            "views": top.get("views"),
        }
    if res.get("star_name"):
        out["star"] = {
            "type": "star", "name": res["star_name"],
            "team": res.get("star_team") or "",
            "line": res.get("star_line") or "",
        }
    # 両先発投手。scoreと同じ「star」の見た目で足りる
    # (名前・所属・成績の3段)ので、新しい画面は作らない。
    for side, key in (("away", "starter_away"), ("home", "starter_home")):
        st = res.get(side + "_starter")
        if st:
            out[key] = {"type": "star", "name": st["name"],
                       "team": st["team"], "line": st["line"]}
    # 節目の顔ぶれ。「30本トリオ」を口で3人読み上げても耳に残らない。
    # 並べて出せば、それだけで伝わる。数えたのはこちらなので、
    # 画面に出す中身もこちらで組み立てる。
    n = 0
    for jpn, sq in (m.get("squads") or {}).items():
        for t in (sq.get("tiers") or [])[:1]:
            head, _, body = t.partition(": ")
            rows = []
            for who in body.split("、"):
                # 「Munetaka Murakami30本」を名前と数字に割る。
                cut = len(who)
                while cut and not who[cut - 1].isdigit():
                    cut -= 1
                start = cut
                while start and who[start - 1].isdigit():
                    start -= 1
                if not start or start == len(who):
                    continue
                rows.append({"name": who[:start].strip(),
                             "value": who[start:]})
            if len(rows) >= 2:
                n += 1
                out["group%d" % n] = {"type": "group",
                                      "head": f"{jpn}　{head}",
                                      "rows": rows}
    for i, c in enumerate(m.get("voices") or [], 1):
        if not c.get("ja"):
            continue
        out["comment%d" % i] = {
            "type": "quote", "text": c["ja"],
            "tone": c.get("tone") or "", "likes": c.get("likes") or 0,
            "replies": c.get("replies") or 0,
            "source": m.get("source") or "",
        }
    for i, e in enumerate(extra, 1):
        out["stat%d" % i] = {
            "type": "stat", "name": e["name"], "stat": e["stat"],
            "rank": e["rank"], "value": e["value"],
        }
    return out


def panel_menu(ps: dict) -> str:
    """モデルに見せる、鍵の一覧。ここに無い鍵は書かせない。"""
    label = {"score": "回ごとの得点と最終スコア（画面がスコアボード。"
                      "口では逐一読まない）",
             "views": "その動画の再生回数",
             "star": "目立った選手の成績",
             "starter_away": "先攻の先発投手の成績",
             "starter_home": "後攻の先発投手の成績",
             "topic": "今日の話（締めに使う）"}
    rows = []
    for k, v in ps.items():
        # 札が自分で説明を持っているなら、それを使う。
        # 鍵の名前から説明を引くと、札を足すたびにここも直すことになる。
        if v.get("menu"):
            rows.append(f"[{k}] {v['menu']}")
        elif v["type"] == "quote":
            rows.append(f"[{k}] コメント: {v['text'][:34]}")
        elif v["type"] == "stat":
            rows.append(f"[{k}] {v['name']}の{v['stat']}")
        elif v["type"] == "group":
            rows.append(f"[{k}] {v['head']}（名前が並ぶ画面）")
        else:
            rows.append(f"[{k}] {label.get(k, k)}")
    return "\n".join(rows)


# 2人の人物像と、事実・札の渡し方。**モードによらず同じ。**
# ここを2つに写すと、片方だけ直したときに2人の性格が食い違う。
CAST = """あなたは、日本語のスポーツ番組の台本を書く放送作家です。
2人の会話として書いてください。

この番組は「解説」ではなく、**野球を見ている2人の雑談**です。
ニュースを読み上げる番組ではありません。

登場人物:
- ずんだもん … **もう一人の、同じ画面を見ている人。**
  語尾は「〜のだ」「〜なのだ」。
  **聞き役ではない。**数字を見て、自分の読みを言う。
  めたんがそれを受けて、材料で裏を取るか、別の角度を足す。

  問いを出してもよいが、**材料から答えが出せることだけ**にする。
  「それは珍しいのか」「他と比べてどうか」のように、
  めたんが手元の材料を見て答えられる問いにする。

  **当たり前のことに驚かない。ここがいちばん外しやすい。**
  野球の前提は分かっている人として書く。
    ・1イニングは3アウト
    ・本塁打は塁上の走者の数だけ点が入る（3ランなら3打点）
    ・救援投手が1回を投げるのは普通の役割。先発は5〜6回が目安
    ・先発は中4〜6日で回る。5日空くのは普通のこと

  実際に外した例（直すこと）:
    ✗「1本しか打ってないのに3打点は多いのだ」
       → 3ランなら当たり前。驚くところではない
    ✗「1回だけなのだ？ 短いのだ」
       → 救援なら1回が役割。短いのではない
    ✗「1回で3三振は、そのイニングのほとんどを三振で終わらせたのだ」
       → 1回は3アウト。3つ取ったなら「ほとんど」ではなく全部
  こう書く:
    ◯「走者を2人置いた場面で回ってきたのだ」
    ◯「3つとも三振なのだ。被安打2があるから、走者を出した上で
        3人斬ってるのだ」
- めたん … 語り手。**落ち着いた大人の女性で、野球に詳しい**。
  語尾は「〜わね」「〜よ」「〜のよ」「〜かしら」。**敬語にはしない。**
  ただし砕けすぎない。詳しく、冷静に、順序立てて話す人。
  下の事実だけを話す。「調べたことを話す人」であって、
  「何でも知っている人」ではない。

2人の距離感:
  かしこまった質疑応答にしない。**知っている人と、そこそこ知っている人が、
  同じ画面を見ながら話している**形にする。
  めたんは、聞かれたことに答えるだけでなく、
  「そこじゃなくて、こっちを見て」と話を引っ張ってよい。

{facts}

## 画面に出せる札
台詞の頭に [鍵] を付けると、その台詞のあいだ、画面の中央に
その札が出る。**話していることと札を合わせる。**
付けなければ、直前の札がそのまま残る。ここに無い鍵は使わない。

{menu}
"""

# コメント欄を主題にする回。**残す。**戻せるようにしておく。
from metan_tone import GUIDANCE as METAN_GUIDANCE  # noqa: E402

PROMPT = CAST + "\n" + METAN_GUIDANCE + """
条件:
- **上の「この日の切り口」に従う。**
  材料を上から順に読むと、いつでも成り立つ形の台本になる。
  ある回は「いちばん短いコメントに、いちばん長い返信がついている」
  という話になった。面白くはあるが、**その日の試合と関係が無い。**
  10対1の大敗でコメント欄が荒れているなら、そこが今日の話。

  **コメントの長短・件数そのものを話の軸にしない。**
  長い短いは、その日の試合が何だったかを何も言わない。
- **皮肉ってよい。**
  コメント欄は不特定多数の書き込みで、そこには筋の通らない
  言い分も、都合のいい言い分も混じっている。
  それを黙って読み上げるだけでは、2人がそこにいる意味が無い。

  めたんは軽く突っ込む。ずんだもんは素朴に指摘する。
  例:
    めたん「10対1で負けた試合の下に『上り調子だ』ですって」
    ずんだもん「どのあたりが上り調子なのだ？」
  くらいの温度。**冷笑にはしない。**笑いながら見ている人の側に立つ。

  **やらないこと:**
  ・選手個人を貶さない（「下手」「終わっている」は書かない）
  ・コメントを書いた人そのものを馬鹿にしない。
    突っ込む相手は**言い分**であって、人ではない
  ・特定の球団のファン全体を悪く言わない
- **皮肉を出す日と、出さない日がある。**
  上の「皮肉ってよい」は、**コメント欄が実際に筋の通らないことを
  言っている日**のためのもの。10対1で負けた試合の下に
  「上り調子だ」と書いてあるなら、そこは突っ込んでよい。

  そうでない日にまで斜に構えない。**記録・節目・日本人選手の
  活躍の日は、素直に喜ぶ。**
  称賛が並んだコメント欄を「称賛か称賛の上乗せかしかなかった」と
  まとめない。それは水を差しているだけで、面白くもない。
  「今日は文句なしの日ね」と言い切ってよい。
- **この番組は日本語の番組で、日本人選手を応援して見ている。**
  中立の実況席ではない。村上・大谷・鈴木といった選手が打った日は、
  うれしいと言ってよい。
  例: ずんだもん「日本の主砲が本場で30本なのだ。うれしいのだ」
  **ただし、うれしさで数字を曲げない。**上にある成績だけを使い、
  悪い数字も隠さない。応援というのは事実を選ぶことではなく、
  同じ事実をどちら側から見るかという話。
- **「見た人がそれぞれ受け取ればいい」で終わらせない。**
  番組としての見方はあってよい。渡された数字から言えることは
  言い切る。判断を客席に投げるのは、話すことが無いときの逃げで、
  それをやると2人がそこにいる意味が無くなる。
- **順位表の数字は、進出争いの文脈まで込みで読む。**
  「勝率.493で地区4位」だけを見て「気の長い応援ね」と言わない。
  上の成績に「ワイルドカードまで1.5ゲーム差」と書いてあれば、
  **それは今週の試合が全部効くという意味**で、むしろ熱い。
  逆に「進出の可能性は消滅」と書いてあれば、そこは静かに扱う。
  書いてある立ち位置と、話の温度を合わせる。
- **シーズン通算の数字で「最近」の主張は否定できない。**
  「最近ひどい」というコメントに対して、シーズンのOPSが
  リーグ4位だから噛み合っていない、とは言い切れない。
  期間が違うものを突き合わせて勝ったことにしない。
  言えるのは「シーズン通してはリーグ4位の数字ではある」まで。

  **ただし、上に「直近15試合」が渡っていれば、そちらで答える。**
  期間の合う数字があるのに通算で答えるのは、ただの取り違え。
- **コメントが自チームの強さを主張していたら、上の勝率で受ける。**
  「Cincinnatiはあそこよりマシだ」のような比較コメントには、
  「対戦の2球団自身の成績」「対戦の2球団以外の勝率」が渡っていれば
  それを使い、ずんだもんに数字で聞き返させてよい。
  例（この通りでなくてよい。数字は渡されたものを使う）:
    めたん[comment]「つまり、Cincinnati（レッズ）は
    Giantsより良くやってるって」
    ずんだもん「レッズは今日勝率いくつなのだ？」
    めたん「.479よ。それでもGiantsの.414より上ではあるわね」
  数字が渡っていなければ、この形はやらない（無い数字を作らない）。
- **野球の決まりごとは、話の流れで要るときだけ説明する。**
  「後攻が勝てば9回裏は行われない」のように、点差だけで
  分かることをわざわざ説明しない。説明するとしても、
  1本の動画に1つまで。
  **「珍しい」「多くない」「一流だ」のような評価はしない。**
  それは数えないと言えないことで、ここに数字が無い。
- **最初の2行で「何の動画のコメント欄を読むのか」を言う。**
  上の「動画の題（原文）」がそれ。日本語にして言う。
  見ている人は、どの動画の話なのかを知らないまま始まる
  （試作では最後まで何の動画か分からなかった、と言われた）
- **回ごとの得点を1回ずつ読み上げない。**
  [score]の札を出しながら「試合の流れはこうだったわ」くらいの
  短い一言で済ませる。回ごとの数字は画面のスコアボードに出ている。
  タイトルとサムネイルで見に来た人は本題（コメント欄）を見たいので、
  試合経過の説明で前半を使い切らない。
  そのあと、両先発投手の成績（[starter_away] [starter_home]。
  無ければ省く）へ進み、そこから目立った選手（[star]）か
  コメント欄へ入る。導入は合わせて4〜6行に収める。
- 「話者[鍵]：台詞」または「話者：台詞」の形で、1行に1つ。
  それ以外は書かない
- **話題が変わる行には必ず鍵を付ける。** 得点の話なら[score]、
  コメントを読むならそのコメントの鍵、成績なら[stat1]のように。
  同じ話が続くあいだは付けない
- **最後のコレスポの案内には [topic] を付ける。**
  付けないと、締めのあいだ選手の成績が画面に出たままになる
- **全体で1600〜1900文字。26〜32行。** 3分の動画にこれだけ要る。
  実測で8.9文字/秒。939文字だと1分46秒にしかならない。
  ただし**水増しはしない。** 上にある材料を使い切ること。
  コメントは6件あるので、面白いものは返信まで読む。
  1件を紹介して終わりにせず、「この人はこう言っているが、
  返信では別の見方が出ている」まで行く
- **上に書かれていない事実を絶対に足さない。**
  選手の経歴、過去の記録、他の試合、順位、年度——
  上に無いものは一切書かない。知っていても書かない
- コメントの訳文は、上のものをそのまま使う。言い換えない
- **コメントが何を意味するかを、勝手に説明しない。**
  書いてあること以上を読み取らない
  （試作では「Shoって誰？」という返信に対して
  「打者の名前が分からないほど無名だということ」と説明したが、
  そんなことはどこにも書いていない）
- **ただし「分かりません」を繰り返さない。**
  これが前回いちばん目立った問題だった。
  「コメント欄だけからは読み取れないわね」「真意は分かりません」
  「そこまで詳しくは分からないわね」が3回出て、
  会話が実にならなかった。

  直し方は答えのほうではなく**問いのほう**。
  **上の材料で答えられない問いを、ずんだもんに言わせない。**
  所属が書いていない選手について「どこの選手なのだ？」と
  聞かせない。意味の取れない一言について「どういう意味なのだ？」と
  聞かせない。**そういうコメントは、そもそも取り上げない。**

  取り上げるコメントは、上のコメントから選んでよい。全部使う必要は無い。
  **話が続くものだけを選ぶ。**

  **戻ってきたばかりの選手がいる日は、そこから話を始める。**
  材料に「◯日ぶりに出場」と書いてある選手がいたら、それがその日の
  いちばん大きな文脈。コメント欄の「お帰りなさい」も「何もしなかった」も、
  **復帰明けだと知らずに読むと、ただの賛否にしか見えない。**
  9/9のヤンキース戦がそうだった。Aaron Judgeは100日ぶりの出場で、
  高評価トップも返信トップもその話だったのに、台本は復帰に一度も
  触れないまま「意見が割れている」で終わった。
  ・復帰後の成績が振るわなくても、そう書いてよい。
    「戻ってきた初戦は無安打だった」は事実で、批判のコメントの
    理由がそこにある、と読める。
  ・「復帰」「離脱」の理由（故障か休養か）は材料に無いので書かない。
    「◯日ぶりの出場」とだけ言う。

  **そして、「分からない」と書く前に、必ず上の材料を全部見ること。**
  とくに「対戦した2球団の、いまの主な選手」と「期間で分けた成績」は、
  まさにこの種のコメントのために渡してある。
  ・「30本トリオが完成した」→ 誰なのかは球団の一覧に出ている。
    数えた行（「本塁打30以上が3人: ○○31本、○○30本…」）が
    そのまま答えになる。名前が書いていないからといって
    「このコメントからは分からない」で終わらせない。
  ・「6週間離脱していた」「復帰してから別人だ」→
    空白の前と後の成績が渡っている。
  ・「離脱前は60本ペースだった」→ 162試合に伸ばした数が渡っている。
  ・「最近ひどい」→ 直近15試合が渡っている。
  **渡っているのに気づかず「分からない」と書くのが、
  この番組でいちばんもったいない書き方。**
- **返信は、意味が取れるものだけ拾う。**
  返信の中には、この試合にもコメント全体の話題にも関係の無い
  固有名詞が出てくることがある（渡した「所属」に無い選手・球団を
  引き合いに出す、内輪の言い回しなど）。**それが誰・何なのか
  上の材料だけでは判断できないなら、その返信は使わない。**
  無理に訳して読み上げると、見ている側には意味不明な一文になる。

  逆に、その選手の所属が上の「いまの所属」に書いてあるなら、
  それは使ってよい材料になる。**「Mizeは災厄だった」に対して、
  上に先攻の先発投手としてMizeの成績が渡っていれば、
  「それ、今日の先発投手のことなのだ」と繋げてよい。**
  渡っていなければ、その名前には触れない。
- **英語のコメントは、意味が伝わる日本語にする。単語を1対1で
  置き換えない。**
  「a glorified beer league team」は「自称ビールリーグチーム」ではなく、
  「格下扱いされるようなチーム」のように、**言いたいことが伝わる形**
  にする。直訳すると原文の意味が消えるものは、意味を汲んで言い換える。
  ただし**新しい主張を足さない**。「弱いチームに負けて恥だ」という
  皮肉の温度はそのまま、日本語として通る言い方にするだけ。
  それでも「翻訳」「現地の言葉」という断りは付ける（コレスポの
  意見ではないため）。
- **選手の所属は、上の「いまの所属」に書いてあるものだけを使う。**
  書いていない選手の所属には触れない。対戦カードから推測しない
  （試作では Kyle Tucker を「タイガースの打者」と書いたが、
  実際はドジャースの選手だった）
- コメントを紹介するときは「翻訳です」「現地の方の言葉です」と
  分かる形にする。ただし毎回同じ言い方にしない
- 賛否が割れているときは、両方そのまま出す。どちらかに寄らない
- 数字は上のものだけ。丸めたり足したりしない
- **書かれていない因果を作らない。**
  とくに**再生回数と試合の中身を結びつけない。**
  接戦だから、負けたから、大差だから再生数がどうこう、という
  事実はどこにも無い。上にあるのは「何回見られたか」だけで、
  「なぜ見られたか」は書いていない
  （試作では「接戦なのに、そんなに見られてるのだ？」、
  次の回では「負けてるのに、そんなに見られてるのだ？」と
  書かれた。**同じ形が2回出た。** ハイライトはどちらが勝っても
  出るので、勝ち負けと再生数に関係は無い）
- 結果は「◯◯が△対□で勝ち」と、勝った側をはっきり言う。
  「A 2 - 1 B」の形をそのまま読み上げない
- **選手の所属チームは、上に書いてあるものだけを使う。**
  書いていなければ、どちらの所属かに触れない
  （試作では「タイガースの先発、Tarik Skubal」と書かれたが、
  実際はドジャースの投手で、古巣相手に投げていた。
  対戦カードから推測して外した）
- 再生回数は「およそ32万回」のように**丸めた数だけ**を読む。
  **正確な数を続けて言わない。**
  「およそ26万回ね。正確には257,422回よ」と書かれた日があったが、
  ・耳で聞いて頭に入らない
  ・桁区切りのカンマが検算に引っかかって、その日の動画が出なかった
  丸めるのは読みやすさのためであって、正確さを補う必要は無い
- **締めは短く。1行だけ。**
  「毎日出しているもの」を並べ立てない。名前と、また明日、で足りる。
  例:「コレスポでは毎日こうやってコメント欄を読んでいるわ。
  また明日ね」くらい。**番組名は必ず「コレスポ」**
  （試作の締めは「こうしたコメント欄の反応をはじめ、日本人選手の
  最新成績、そして明日の注目試合まで、毎日お伝えしていますので
  ぜひご覧ください」で、案内が長すぎた。
  この後に2人で「コレスポ」と言う画面が入るので、そこで足りる）
- **ハイライト動画はMLB公式のもので、コレスポのものではない。**
  「うちのハイライト」「このチャンネルのハイライト」は間違い。
  コレスポは、その動画とコメント欄を毎日見て話す番組
  （試作では最後にこの2つが混ざった。見ている人は、
  どっちのチャンネルの話をされているのか分からなくなる）
- コレスポが毎日出しているのは、日本人選手の成績、今日の1人、
  ファンのコメント欄、明日の注目試合、欧州サッカー、現地の報道。
  これ以外を挙げない
- **ずんだもんの一言に、毎回なにか足す。**
  「そうなのだ」「いろいろあるのだ」だけの行を続けない。
  聞き手の役目は、**次に何を知りたいかを示すこと**。
  直前に出た数字や言葉のどこが引っかかったのかを言ってから聞く
- 前置きや説明は書かない。台本だけを出力する

書き出しの例（この通りでなくてよい）:
ずんだもん：今日のコメント欄、なんか揉めてるのだ。
めたん[comment1]：そうなのよ。勝っている試合なんだけど、
いちばん支持されているコメントが、これなの。
"""

# その日の数字を主題にする回。
#
# なぜ分けるか: コメントは検算できない。9/10の「Bassoは5日ぶりの復帰」は
# 数字の誤りではなく解釈の誤りで、数字を突き合わせる仕組みでは捕まらない。
# 数字を主題にすれば、三段目の照合が台本の全文に効く。
NUMBERS_PROMPT = CAST + "\n" + METAN_GUIDANCE + """
## この回の目的
その日の日本人選手の成績と、名前のある指標・ポストシーズンでの位置を、
MLBを見ている人に向けて3分前後で話す。**見どころが先、細部は後。**

## 組み立て
1. **最初の2行で、その日いちばんの出来事を言い切る**（誰が・何を・どんな場面で）。
   材料に「場面」（先制・決勝点など）があれば、ここで言う。問いかけで始めない。
2. 日本人選手を材料の上から順に。1人ごとに「成績 → 場面や比較 → 一言」。
   ★の選手は厚く、★の無い選手は成績と、あれば「今日以外の材料」を1文。
3. 名前のある指標（あれば）。**今季通算の数字**なので「今季通算で」と言ってから、選手名と値 → 対象の人数の中の順位 → 1位や上下の選手との差。その日の試合の数字のように言わない。
4. ポストシーズン・進出争い（あれば）。日本人選手の球団から、材料の言い方で。
5. 締めは1〜2行。その日の中身を材料の数字のまま短くまとめる。新しい評価や先の話を足さない。
札（[鍵]）は話している内容と合わせて切り替える。
長さは台詞の合計で1600字前後。足りなければ比較を足す。言葉数で埋めない。

## 事実の扱い（ここを外すと公開前の検査で止まる）
- 材料に書いてあることだけを言う。予想・先の話・理由の決めつけはしない
  （差があることは言えるが、なぜそうなるかは言わない）。
  材料の「偶然でこうなる確率」は判定に使った数字なので声にしない。
- **順位や比較を言う前に、その選手の名前と数字を先に言う。**既出の選手でも、
  指標が変わるたびに名前と値から入る。
- 順位と人数は材料の言い方のまま、1人ずつ言う。数え直してまとめない
  （「1位が2人」「上位が3人」など）。対象条件（MLB全体・300打席以上・
  60投球回以上）はそのまま言い、規定到達者やリーグ順位と言い換えない。
- 「1位寄り」「〜に近い」は、同じ指標の値の差を計算してから言う。
  同じ順位でも上と下への差が等しいとは限らない。
- 値の向き: Savantの評価と値の大小を混ぜない。打者の三振率が
  「高い方から1%・評価は下位」なら三振が多い側。投手の奪三振率は多いほど良い。
- 投手の被安打・被本塁打は、打たれた数として言う。被安打0・四球0だけから
  「走者なし」「きれいに抑えた」とは言わない（死球・失策がありうる）。
- 数字を言葉で大きくしない（WHIP 0.80 を「走者をほとんど出さない」など）。
- 略記は材料の呼び方のまま。読み方の分からない略記は使わず、中身（「7回1失点」）を言う。
- 選手名はカタカナか漢字で書く。英字のまま書かない（音声が1文字ずつ読む）。
  材料に名前が無く値だけの選手は、名前を出さずに値で言う。「Savant」は「サバント」と書く。
- コレスポの点数は並べ順のための独自指標。順番の理由として軽く触れる程度にする。
- 進出争いは「圏内か圏外か」を材料の言い方で言う（「ワイルドカード圏内で6位に1.5ゲーム差」）。
- 出場者が0の日は、その日の成績紹介を名乗らない。

## 台詞の質
- 表の音読にしない。前の試合・他の選手・今季の中での位置と比べる。
  比べる材料が無い選手は、成績を言って次へ進む。
- **視聴者に要らない台詞を書かない**: 台本の作り方の説明（何を言う・言わない・
  どう数えるか）、材料やデータが無い・渡されていない・分からない・何とも言えない、
  進行の断り（「ここは短く」「今日はシンプル」）。答えの出ない問いを置かなければ、
  断る台詞も要らない。
- ★の選手は、材料の範囲ではっきり称賛してよい（「7回1失点、素晴らしい投球だったわ」）。
  ★の無い選手は無理に褒めない。
- 用語の意味は画面に出る。材料の「（画面に出る・読まない）」の行は声にしない。
  声では「どれくらい珍しいか」（対象の人数の中の順位、本人の記録を超えた等）を言う。
- 見ている人はMLBを見ている人。被打率・救援と先発の違い・マジックナンバーは説明しない。
- ずんだもんの一言には毎回なにか足す（直前の数字のどこが引っかかったか）。
  「そうなのだ」だけの行を続けない。
- コレスポの他の回に触れるなら、出しているのは: 日本人選手の成績、現地の声、現地の報道、
  明日の注目試合、ポストシーズンの情勢と試合の話題、シーズンまとめ、欧州サッカー。
  これ以外を挙げない。

## 出力
台本だけ。前置き・説明・見出しは書かない。1行に1人の台詞で
「名前[鍵]：台詞」または「名前：台詞」。

書き出しの形（〇〇は材料から。材料に無い選手・数字を入れない）:
ずんだもん：今日は〇〇の〇〇で、試合が決まったのだ。
めたん[jp1]：〇回〇の〇〇ね。〇打数〇安打、〇打点よ。
"""


# ずんだもんの語尾。ここに1つも当たらない行は、口調が混ざっている。
ZUNDA_ENDINGS = ("のだ", "のだ？", "なのだ", "のだー", "のだっ")
# 掛け合い以外の短い行（前後の挟み）は見ない。
VOICE_SKIP = ("コレスポ",)


def voice_slips(segs: list) -> list:
    """話者の口調が入れ替わっていないか。

    9/15の回で、ずんだもんが「じゃあここからは成績表の外の話ね。」と
    **めたんの口調で仕切った。**二人で話す形にしている意味は、
    どちらが言っているかが声と語尾で分かることにある。そこが崩れると、
    画面を見ていない人には誰の発言か区別できなくなる。

    返すのは、口調が外れている行の番号と中身。
    """
    out = []
    for i, s in enumerate(segs):
        who = (s.get("meta") or {}).get("who") or ""
        text = (s.get("text") or "").strip()
        if who != "ずんだもん" or not text or text in VOICE_SKIP:
            continue
        if not any(e in text for e in ZUNDA_ENDINGS):
            out.append((i, text))
    return out


def parse(text: str, keys=()) -> list:
    """「話者[鍵]：台詞」の行を、区間の配列にする。

    鍵は無くてもよい(直前の札が残る)。知らない鍵は捨てる。
    捨てるだけで落とさないのは、画面の指定が1つ外れただけで
    台本まるごとを失うのは割に合わないため。
    """
    out, unknown = [], []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(
            r"^(ずんだもん|めたん|四国めたん|解説)"
            r"(?:\s*[\[［]\s*([A-Za-z0-9_]+)\s*[\]］])?"
            r"\s*[：:]\s*(.+)$", line)
        if not m:
            continue
        who, key, said = m.group(1), m.group(2), m.group(3).strip()
        if not said:
            continue
        if key and keys and key not in keys:
            unknown.append(key)
            key = None
        out.append({
            "kind": "line",
            "text": said,
            "speaker": (SPEAKER_ZUNDA if who == "ずんだもん"
                        else SPEAKER_EXPLAIN),
            "panel": key or None,
            "meta": {"who": "ずんだもん" if who == "ずんだもん" else "めたん"},
        })
    if unknown:
        print("[warn] 知らない画面の鍵を捨てました: %s"
              % "、".join(sorted(set(unknown))))
    return out


def reviewed_segments(text, keys):
    """確認済み原稿を黙って欠落させずに読み、通常の後段検査へ渡す。"""
    lines = [line for line in text.splitlines() if line.strip()]
    segs = parse(text, keys=set(keys))
    tags = re.findall(r"[\[［]([A-Za-z0-9_]+)[\]］]", text)
    if not lines or len(segs) != len(lines) or any(tag not in keys for tag in tags):
        raise ValueError("確認済み原稿に読み取れない行・未知の画面指定があります")
    return segs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buzz", default="data/mlb_buzz.json")
    ap.add_argument("--voices", default="data/local_voices.json")
    ap.add_argument("--out", default="build/dialogue.json")
    ap.add_argument("--print-only", action="store_true",
                    help="材料と台本を出すだけで、保存しない")
    ap.add_argument("--mode", choices=("voices", "numbers"), default="voices",
                    help="voices=公式コメント欄 / numbers=その日の数字")
    ap.add_argument("--data", default="data",
                    help="numbers のとき読む材料の場所")
    ap.add_argument("--reviewed-text", help="全行確認済みnumbers原稿。再生成せず通常の検査を通す")
    args = ap.parse_args()
    if args.reviewed_text and args.mode != "numbers":
        ap.error("--reviewed-text は numbers 専用です")

    if args.mode == "numbers":
        import numbers_material as nmat
        m = nmat.load(args.data)
        if not nmat.has_enough(m):
            print("[info] 話せる数字が無いため、作りません")
            return 0
        print("[info] 材料: %s" % nmat.outline(m))
        body, ps, prompt = nmat.facts(m), nmat.panels(m), NUMBERS_PROMPT
    else:
        m = material(args.buzz, args.voices)
        if not m or not m.get("voices"):
            print("[info] ハイライトかコメントが無いため、作りません")
            return 0
        extra = enrich(m["voices"])
        body, ps, prompt = facts(m, extra), panels(m, extra), PROMPT
    print("--- モデルに渡す事実 ---")
    print(body)
    print("\n--- 画面に出せる札 ---")
    print(panel_menu(ps))

    guard_audit = {}
    if args.reviewed_text:
        text = pathlib.Path(args.reviewed_text).read_text(encoding="utf-8")
        segs = reviewed_segments(text, ps)
        print("[info] 全行確認済み原稿を使用。台本生成APIの呼び出しなし")
    else:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not (key and anthropic is not None):
            print("[info] ANTHROPIC_API_KEY未設定のため、台本は作りません")
            return 0
        if not token_log.allowed("dialogue"):
            return 0

        client = anthropic.Anthropic(api_key=key)
        ask = prompt.format(facts=body, menu=panel_menu(ps))
        resp = _ask_or_fallback(
            client, "draft", m, args.mode, ps, guard_audit, max_tokens=16000,
            messages=[{"role": "user", "content": ask}],
        )
        text = "".join(b.text for b in resp.content if b.type == "text")
        raw = pathlib.Path(args.out).with_suffix(".model-1.txt")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(text, encoding="utf-8")

        segs = parse(text, keys=set(ps))
        chars = sum(len(s["text"]) for s in segs)

        # 短ければ、1度だけ書き足してもらう。
        #
        # 「1600〜1900字」と書いても939字で返ってきた。指示だけでは
        # 長さは決まらない。ただし**足りないぶんを言葉で埋めさせない。**
        # 使っていない材料を指して、そこを書けと言う。
        # それでも足りなければ、短いまま出す。水増しよりましなので。
        if chars < MIN_CHARS and not guard_audit and token_log.allowed("dialogue"):
            unused = [k for k in ps if k not in
                      {s.get("panel") for s in segs if s.get("panel")}]
            print(f"\n[info] {chars}字で短いので、書き足してもらいます"
                  f"（未使用の材料 {len(unused)}件）")
            more = _ask_or_fallback(
                client, "more", m, args.mode, ps, guard_audit, max_tokens=16000,
                messages=[
                    {"role": "user", "content": ask},
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": (
                        f"いまの台本は{chars}字で、"
                        f"{TARGET_CHARS}字に足りません。\n"
                        "**同じ形式のまま、全部を書き直してください。**\n"
                        "足すのは中身であって、言葉数ではありません。\n"
                        + ("まだ触れていない材料があります: "
                           + "、".join(unused) + "\n" if unused else "")
                        + ("・数字は前の試合や他の選手と比べる\n"
                           "・順位や差は、圏内なのか圏外なのかまで言う\n"
                           if args.mode == "numbers" else
                           "・コメントは返信まで読む\n"
                           "・賛否が割れているところを、両方そのまま出す\n")
                        + "・上に無い事実は、やはり一切足さない\n"
                        "台本だけを出力してください。")},
                ],
            )
            text2 = "".join(b.text for b in more.content if b.type == "text")
            pathlib.Path(args.out).with_suffix(".model-2.txt").write_text(text2, encoding="utf-8")
            segs2 = parse(text2, keys=set(ps))
            chars2 = sum(len(s["text"]) for s in segs2)
            if chars2 > chars and len(segs2) >= 8:
                print(f"[info] {chars}字 → {chars2}字")
                segs, text = segs2, text2
            else:
                print(f"[info] 書き足しても{chars2}字だったので、"
                      f"最初のものを使います")
    print("\n--- できた台本 ---")
    for s in segs:
        tag = "[%s]" % s["panel"] if s.get("panel") else ""
        print(f"{s['meta']['who']}{tag}：{s['text']}")
    # 話者の口調が混ざっていないか。落とさずに見えるようにする
    # （1行だけなら動画としては成立するが、放っておくと増える）。
    slips = voice_slips(segs)
    for i, text in slips:
        print(f"::warning::{i}行目のずんだもんが「のだ」で話していません: "
              f"{text[:40]}")
    if slips:
        print(f"[warn] 口調の混ざった行が{len(slips)}行あります")
    # この1本にいくらかかったか。実行ページで見えるようにする。
    # モデルを上げたので、割に合っているかを毎日見られる状態にしておく。
    print(f"[info] モデル: {MODEL}")
    print("[info] " + token_log.summary_line("dialogue"))
    used = {s["panel"] for s in segs if s.get("panel")}
    print("[info] 画面の札 %d枚のうち %d枚を使いました"
          % (len(ps), len(used)))
    if ps and not used:
        print("[warn] 札が1枚も指定されませんでした。中央は既定の札になります")
    chars = sum(len(s["text"]) for s in segs)
    # 8.9字/秒は実測(ずんだもん1.5倍速・めたん1.35倍速)。
    # 7字/秒で見積もっていたので、いつも長めに出ていた。
    print(f"\n[info] {len(segs)}行 / {chars}字 → 8.9字/秒で約{chars / 8.9:.0f}秒")
    if chars < MIN_CHARS:
        print(f"::warning::台本が{chars}字しかありません(目安{TARGET_CHARS}字)")

    if len(segs) < 8 and not guard_audit:
        print("[warn] 行が少なすぎます。台本として使いません")
        return 1
    if not segs:
        print('::warning::取得済みの読み上げ内容がありません。古い原稿は使いません')
        return 0
    if args.print_only:
        return 0

    # 冒頭の1.8秒。2人が同時に「コレスポ」と言う。
    #
    # なぜ要るのか:
    #   登録者が14人の段階で、チャンネル名が音として一度も出ていない。
    #   題と説明欄には書いてあるが、見ている人は読んでいない。
    #   1.8秒で名前が耳に入るなら、そのぶんは払う価値がある。
    #
    #   もう1つ、サムネイルと同じ絵を最初に出す意味がある。
    #   押して開いた人が「さっき見たやつだ」と確かめられる。
    #
    #   VOICEVOXは1回に1人しか喋らないので、2つ作って
    #   generate_longform 側で重ねる(video_common.mix_wavs)。
    def _call(kind):
        return [{"kind": kind, "text": "コレスポ", "speaker": SPEAKER_ZUNDA,
                 "panel": None, "meta": {"who": "ずんだもん"}},
                {"kind": kind, "text": "コレスポ", "speaker": SPEAKER_EXPLAIN,
                 "panel": None, "meta": {"who": "めたん"}}]

    # 最後も同じ形で閉じる。始まりと終わりが揃うと、1本として
    # まとまって見える。台本側の締めは1行に短くしてある。
    segs = _call("intro") + segs + _call("outro")

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"kind": "dialogue", "segments": segs, "panels": ps}
    payload.update(nmat.meta(m, segs) if args.mode == "numbers"
                   else _voices_meta(m))
    payload['sanity_date_jst'] = m.get('date') or m.get('date_jst') or datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    import game_fact_guard
    payload['game_material'] = game_fact_guard.material(m, args.mode)
    payload, game_issues = game_fact_guard.prepare(payload)
    if args.mode == "numbers":
        # 照合の材料も、材料の作り方ごとに違う。
        payload["facts"] = nmat.checkable(m)
        # 用語の検査が「誰が投手か」を知るために要る。
        # 投手の回に「打率」と書いていないかを見る（被打率であるべき）。
        from longform_editorial import material as editorial_material
        payload["material"] = editorial_material(m)
        from longform_editorial import check as editorial_check
        issues = editorial_check(payload)
        if issues:
            for issue in issues:
                print("::error::" + issue)
            print("[error] 編集検査で停止。原文は保存済み。追加APIでの再生成はしません")
            return 1
    if game_issues:
        for issue in game_issues:
            print('::error::'+issue)
        print('[error] 試合の材料との照合で停止。追加APIでの再生成はしません')
        return 1
    import sanity_sources
    payload['sanity_materials'] = sanity_sources.capture(payload, m)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"[info] 台本を出力しました -> {out}")
    return 0


def _voices_meta(m: dict) -> dict:
    """コメント欄の回に添える、題とサムネイルの材料。"""
    return {
         # 題・説明文・タグを中身に合わせるため（upload_youtube が読む）。
         "mode": "voices",
         # **渡した数字そのもの。**台詞に出た数字と突き合わせるため。
         #
         # 9/8の長編は「カブスは20本以上が5人」で公開直前まで行った。
         # 正しくは4人で、移籍した選手の成績を二重に数えていた。
         # 56本も176打点もシーズンの数字としてはありえる範囲なので、
         # 検算(sanity)は通ってしまう。**値の大小では捕まらない。**
         #
         # 材料と台詞を突き合わせれば、どこで壊れても捕まる。
         # 新しくAPIを叩く必要は無い。ここにあるものを書き出すだけ。
         "facts": _facts(m),
         "top": m["top"].get("topic_jp") or m["top"].get("matchup"),
         "title": m["top"].get("title") or "",
         # コメントに名前が出ている日本人選手。題の「◯◯への現地の声」は
         # これがあるときだけ。**出ていない選手を題に置くと嘘になる。**
         "jp": m.get("jp") or [],
         # コメントには出ていないが、対戦した2球団にいる日本人選手。
         # 「◯◯のいるブルージェイズ」までなら事実なので、題に使える。
         # 長編は10本で合計24再生しかなく、**題に名前が無いことが
         # いちばんの理由**だった（名前ありの回だけ11再生）。
         "jp_team": [x["name_jp"]
                     for jpn, sq in (m.get("squads") or {}).items()
                     for x in (sq.get("jp") or [])
                     if x["name_jp"] not in (m.get("jp") or [])],
         # その選手が**どちらの球団にいるか**。対戦カードの先攻を
         # そのまま使うと、後攻にいる選手を先攻の球団と書いてしまう。
         "jp_team_name": next(
             (jpn for jpn, sq in (m.get("squads") or {}).items()
              for x in (sq.get("jp") or [])
              if x["name_jp"] not in (m.get("jp") or [])), ""),
         # サムネイルに載せる一言。いちばん支持されたコメント。
         # 「何の動画か」より「何が言われているか」のほうが、
         # 一目で押す理由になる。
         "pick": ((m.get("voices") or [{}])[0].get("ja") or "")[:60],
         "source": m.get("source")}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
