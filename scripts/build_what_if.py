"""計算結果を、描画に依存しない材料と下書きへ。"""
import json
import re
from copy import deepcopy
from math import ceil

from season_projection import ROOT, H, P, Projection
from what_if_game import calibrate, match

GAME = "all-murakami-vs-all-okamoto"
SHO = "ohtani-2027"
BAT = "jp-hitters-2027"
ARM = "jp-pitchers-2027"
FOOT = "MLB公式の2026年までの成績を使用。けが・移籍・守備・日本での成績は計算に含めず。"
PLAYERS = {H: [660271, 673548, 808959, 672960, 807799],
           P: [660271, 808967, 808963, 837227, 684007, 608372, 673540, 673513, 579328]}
LABELS = dict(PA="打席", HR="本塁打", AVG="打率", OBP="出塁率", SLG="長打率", OPS="OPS",
              IP="投球回（十進数）", ERA="防御率", K9="9回あたり奪三振", K="奪三振", BB="四球")
MARKERS = ("計算した予想", "この条件で回すと")
BAD = re.compile(r"必ず|確定|断言|絶対|間違いない|公式予想|(?:球団|機関|MLB|公式|専門家).{0,8}(?:発表|予測|予想)"
                 r"|けが|ケガ|怪我|故障|離脱|「|」|“|”|語っ|と話|と言|(?<!日)本人|悔し|喜ん|嬉し|思って"
                 r"|弱い|ダメ|ひどい|雑魚|無能|劣る|格下|惨敗|役立たず|ヘボ|負け犬|球団の予想|公式の予想", re.I)


def validate(screen, lines, footer):
    if footer != FOOT:
        raise ValueError("出典と除外条件を確認")
    for part in (screen, "".join(lines)):
        if not any(s in part for s in MARKERS) or BAD.search(re.sub(r"\s+", "", part)):
            raise ValueError(f"予想の明示または表現を確認 {part}")


def topic(key, screen, spoken, assumptions):
    validate(screen, [spoken], FOOT)
    return dict(key=key, sport="mlb", screen=screen, spoken=spoken, footer=FOOT,
                assumptions=assumptions, facts={})


def fact(t, key, label, value, source, **extra):
    t["facts"][key] = dict(label=label, value=str(value), source=source, **extra)


def forecast_topic(model, names):
    hitter = model.group == H
    key = BAT if hitter else ARM
    group = "打者" if hitter else "投手"
    t = topic(key, f"日本人{group}の2027年成績｜計算した予想",
              "過去の成績から計算した予想よ。" + ("打席数が変わると本数も変わるわ。" if hitter else
              "投球回は登板機会で変わるから、投げた場合の防御率と奪三振のペースを見ましょう。"),
              ["直近3年を新しい順に" + ("5、4、3" if hitter else "3、2、1") + "で重み付けし、リーグ平均と年齢で補正。",
               "pointは計算式の予想値。medianは過去の誤差を加えた中央値。low〜highは中央8割の目安。",
               "2025・2026年の出場量と予想値が近い延べ60例を指標ごとに選択。出場なしは合計ゼロ、率は分母がある場合のみ。"])
    t["players"] = {}
    for pid in PLAYERS[model.group]:
        x = model.data[2026][pid]
        name = names[str(pid)]["jp"]
        slug = x["name"].split()[-1].lower()
        result, years, share = model.forecast(pid, {"HR": [40, 50]} if hitter and slug == "ohtani" else {})
        note = "MLBの成績は1年分だけ。日本での成績は入れず、リーグ平均に強く寄せた予想。" if years == 1 else ""
        t["players"][slug] = dict(name=name, id=pid, years=years, league_weight_pct=share, note=note)
        source = f"MLB公式 build/{model.group}_2024〜2026.json id={pid} / season_projection.py 2027年予想、幅と確率は2022〜2026年資料で検証した誤差から"
        for metric, values in result.items():
            label = "被本塁打" if metric == "HR" and not hitter else LABELS[metric]
            fact(t, slug+"_"+metric.lower(), name+" "+label, values["point"], source, **values)
            for k, v in values.items():
                if k.startswith("ge"):
                    fact(t, slug+"_hr_"+k, name+" 本塁打"+k[2:]+"本以上（%）", v, source,
                         spoken=f"10回に約{round(v/10)}回")
    return t


def build():
    names = json.loads((ROOT/"data/jp_player_logs_2026.json").read_text(encoding="utf8"))["players"]
    h = Projection(H)
    bat = forecast_topic(h, names)
    arm = forecast_topic(Projection(P), names)
    sho = deepcopy(bat)
    sho.update(key=SHO, screen="大谷翔平の2027年本塁打｜計算した予想",
               spoken="大谷選手の本塁打を、過去の成績から計算した予想よ。",
               players={"ohtani": bat["players"]["ohtani"]},
               facts={k:v for k,v in bat["facts"].items() if k.startswith("ohtani_")})
    params, actual, predicted = calibrate()
    a, b = (h.data[2026][i] for i in (808959, 672960))
    sim = match(a, b, params)
    game = topic(GAME, "全員村上と全員岡本｜この条件で回すと？",
                 "打線だけを入れ替えて、この条件で回すと、どうなるでしょう？",
                 ["2026年の打席結果の割合を各打順に固定。投手力・球場・守備の差なし。",
                  "得点は両軍とも9回分。勝敗は同点なら無死二塁から延長。サヨナラによる打ち切りなし。",
                  "盗塁成功率はリーグ実績。進塁・併殺は仮定。安打以外の打球で出塁する確率は平均得点に合わせた仮の値。"])
    source = "MLB公式 build/hitting_2026.json・pitching_2026.json / what_if_game.py"
    for k, label in dict(seasons="反復数", seed="乱数の種", games="試合数", wins="村上の平均勝数＝岡本の平均敗数",
                         losses="岡本の平均勝数＝村上の平均敗数", low="村上勝数の中央8割下端", high="村上勝数の中央8割上端",
                         runs_a="村上の1試合平均得点", runs_b="岡本の1試合平均得点").items():
        fact(game, k, label, sim[k], source)
    for prefix, x, name in (("murakami", a, "村上"), ("okamoto", b, "岡本")):
        for k, label in (("baseOnBalls","四球"), ("homeRuns","本塁打")):
            fact(game, prefix+"_"+k, name+"の打席あたり"+label+"（%）",
                 round(100*x[k]/x["plateAppearances"], 2), f"MLB公式 build/hitting_2026.json id={x['id']} {k}/plateAppearances ×100")
    for k, label, value in [("actual","リーグ実得点",actual), ("model","調整後得点",predicted),
                            ("reach","安打以外の凡打相当の打球で出塁する仮の確率",params[2])]:
        fact(game, k, label, round(value, 6), source)
    return {GAME: game, SHO: sho, BAT: bat, ARM: arm}


def drafts(topics):
    g, s = topics[GAME], topics[SHO]
    f = g["facts"]
    def number(k, digits=0):
        return f"{float(f[k]['value']):.{digits}f}"
    result = f"この条件で回すと、村上打線は平均でおよそ{number('wins')}勝{number('losses')}敗よ。"
    setup = f"2026年の打席ごとの割合で、{number('games')}試合を{number('seasons')}回試したわ。"
    hr = s["facts"]["ohtani_hr"]
    p40, p50 = [s["facts"][f"ohtani_hr_ge{k}"]["spoken"] for k in (40, 50)]
    scripts = {
        GAME: (g, ["全員村上と全員岡本、どっちが何勝する？", "どこで打順を切っても怖いのだ！",
                   setup, result, "そんなに差がつくの？",
                   f"四球の割合は村上選手が{number('murakami_baseOnBalls',1)}パーセント、岡本選手が{number('okamoto_baseOnBalls',1)}パーセント。",
                   "村上打線はホームランの割合も高いわ。", "歩いた次も、また村上選手なのだ！"]),
        SHO: (s, ["大谷選手、2027年はホームランを何本打つ？", "大きな一発が楽しみなのだ！",
                  f"過去の成績から計算した予想では、真ん中は{hr['median']:.0f}本よ。",
                  f"似た予想の選手の外れ方を重ねると、中央の8割は{hr['low']:.0f}本から{hr['high']:.0f}本。",
                  "ずいぶん幅があるのだ！", f"40本以上は{p40}、50本以上は{p50}よ。",
                  "打席にどれだけ立てるかにも注目なのだ。"]),
        "murakami-okamoto-2026": (g, ["打線が全員村上選手なら、全員岡本選手に何勝できる？", "息をつく暇もない打線なのだ！",
                                     setup, result, "どこで差がついたの？",
                                     "村上選手は四球も本塁打も打席に占める割合が高いの。歩いた走者を次の一発で返せるわ。"])}
    for key, (t, lines) in scripts.items():
        validate(t["screen"], lines, t["footer"])
        seconds = ceil(sum(map(len, lines))/5 + .4*len(lines))
        reactions = {1, 4}
        if key in (GAME, SHO):
            reactions.add(len(lines)-1)
        speakers = ["ずんだもん" if i in reactions else "めたん" for i in range(len(lines))]
        yield key, "\n".join([f"# {key}（概算{seconds}秒）", "画面　"+t["screen"], "下段　"+t["footer"], ""] +
                              [f"- {who}　{line}" for who,line in zip(speakers, lines)])+"\n"


if __name__ == "__main__":
    topics = build()
    for t in topics.values():
        validate(t["screen"], [t["spoken"]], t["footer"])
    out = ROOT/"build/try"
    out.mkdir(parents=True, exist_ok=True)
    for key, content in drafts(topics):
        (out/f"{key}.md").write_text(content, encoding="utf8")
    (ROOT/"data/what_if_topics.json").write_text(json.dumps(topics, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
