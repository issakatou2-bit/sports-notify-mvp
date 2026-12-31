"""同じ打者9人の打線。半イニングの得点分布を先に求め、試合ごとに抽選。"""
from collections import defaultdict
from bisect import bisect
from functools import lru_cache
from itertools import accumulate
from random import Random
from statistics import mean
from time import perf_counter

from season_projection import H, P, load

SEED = 1226
GAMES = 162


def league():
    rows = load(H, 2026).values()
    totals = {k: sum(x[k] for x in rows) for k in
              "plateAppearances hits doubles triples homeRuns baseOnBalls hitByPitch strikeOuts runs stolenBases caughtStealing".split()}
    games = sum(x["gamesStarted"] for x in load(P, 2026).values())
    return totals, games


def rates(x):
    single = x["hits"] - x["doubles"] - x["triples"] - x["homeRuns"]
    parts = [x["baseOnBalls"]+x["hitByPitch"], single, x["doubles"], x["triples"],
             x["homeRuns"], x["strikeOuts"]]
    parts.append(x["plateAppearances"]-sum(parts))
    if min(parts) < 0 or not sum(parts[-2:]):
        raise ValueError("打席内訳を確認してください")
    return [v/x["plateAppearances"] for v in parts]


def transitions(probs, steal, success, reach, outs, bases):
    # 塁を1、2、4で表す。盗塁は一塁が埋まり二塁が空のときだけ。
    a, b, c = bases & 1, (bases >> 1) & 1, bases >> 2
    if a and not b:
        yield steal*success, outs, bases+1, 0
        yield steal*(1-success), outs+1, bases-1, 0
        probs = [p*(1-steal) for p in probs]
    walk, single, double, triple, homer, strike, other = probs
    yield walk, outs, bases | (bases+1) if bases < 7 else 7, int(bases == 7)
    # 試作の進塁率を基に、二死なら打った瞬間に走れる分を増やす。
    score2 = b*(.80 if outs == 2 else .60)
    if b:
        yield single*(1-score2), outs, 5+2*a, c
        single *= score2
    extra = a*(.38 if outs == 2 else .28)
    yield single*extra, outs, 5, b+c
    yield single*(1-extra), outs, 1+2*a, b+c
    score1 = a*(.65 if outs == 2 else .42)
    yield double*score1, outs, 2, b+c+1
    yield double*(1-score1), outs, 2+4*a, b+c
    yield triple, outs, 4, a+b+c
    yield homer, outs, 0, a+b+c+1
    yield strike, outs+1, bases, 0
    # 安打以外の打球での出塁と余分な進塁を、全員一つずつ進む形で近似。
    yield other*reach, outs, (bases*2+1) % 8, c
    other *= 1-reach
    if outs < 2:
        if a:
            yield other*.13, outs+2, bases-1, 0
            other *= .87
        if c:
            yield other*.28, outs+1, bases-4, 1
            other *= .72
        elif b:
            yield other*.25, outs+1, bases+2, 0
            other *= .75
    yield other, outs+1, bases, 0


def inning(x, params, start=0):
    probs = rates(x)
    @lru_cache(None)
    def steps(o, bases):
        return [(p, no, nb, run) for p,no,nb,run in transitions(probs, *params, o, bases) if p]
    live = {(0, start, 0): 1.}
    final = defaultdict(float)
    while sum(live.values()) > 1e-11:
        nxt = defaultdict(float)
        for (o, bases, runs), mass in live.items():
            for p, no, nb, r in steps(o, bases):
                if no >= 3:
                    final[runs+r] += mass*p
                elif mass*p > 1e-16:
                    nxt[no, nb, runs+r] += mass*p
        live = nxt
    if abs(sum(final.values())-1) > 1e-8:
        raise ValueError("確率の合計が1になりません")
    return [final[i] for i in range(max(final)+1)]


def expected(dist):
    return 9*sum(i*p for i,p in enumerate(dist))


def calibrate():
    x, games = league()
    target = x["runs"]/games
    tries = x["stolenBases"] + x["caughtStealing"]
    # 二盗可能な機会を打席の約2割と仮定。成功割合はリーグの実数。
    steal = tries/(.2*x["plateAppearances"]+tries)
    success = x["stolenBases"]/tries
    lo, hi = 0., .10
    for _ in range(12):
        reach = (lo+hi)/2
        model = expected(inning(x, (steal, success, reach)))
        if model < target:
            lo = reach
        else:
            hi = reach
    if abs(model/target-1) > .03:
        raise ValueError("平均得点が実績の3%以内に収まりません")
    return (steal, success, reach), target, model


def match(a, b, params, seasons=1000, seed=SEED):
    if seasons < 1:
        raise ValueError("反復数は正の整数")
    rng = Random(seed)
    def draw(x, start):
        cumulative = list(accumulate(inning(x, params, start)))
        if start and cumulative[0] == cumulative[-1]:
            raise ValueError("延長で得点できない打線です")
        return sample(cumulative)

    def sample(cumulative):
        while True:
            yield bisect(cumulative, rng.random()*cumulative[-1])
    left, right = draw(a, 0), draw(b, 0)
    extra_a, extra_b = draw(a, 2), draw(b, 2)
    wins, ra, rb = [], 0, 0
    for _ in range(seasons):
        w = 0
        for _ in range(GAMES):
            x = sum(next(left) for _ in range(9))
            y = sum(next(right) for _ in range(9))
            ra += x
            rb += y
            # 得点水準は両者とも9回分。勝敗のみ無死二塁の延長で決める。
            while x == y:
                x += next(extra_a)
                y += next(extra_b)
            w += x > y
        wins.append(w)
    wins.sort()
    n = seasons*GAMES
    return dict(seasons=seasons, seed=seed, games=GAMES, wins=round(mean(wins), 2),
                losses=round(GAMES-mean(wins), 2), low=wins[seasons//10], high=wins[-(seasons//10)-1],
                runs_a=round(ra/n, 3), runs_b=round(rb/n, 3))


if __name__ == "__main__":
    start = perf_counter()
    params, target, model = calibrate()
    print(params, target, model)
    batters = load(H, 2026)
    print(match(batters[808959], batters[672960], params))
    print(f"{perf_counter()-start:.2f}秒")
