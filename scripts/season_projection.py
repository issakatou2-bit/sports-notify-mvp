"""保存したMLB通常季の選手別集計から翌年を計算する。IPは十進数。"""
import json
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
H, P = "hitting", "pitching"
KEYS = {H: "hits doubles triples homeRuns baseOnBalls hitByPitch atBats sacFlies".split(),
        P: "earnedRuns strikeOuts homeRuns baseOnBalls".split()}
VOLUME = {H: "plateAppearances", P: "outs"}
DIGITS = dict(PA=0, HR=1, AVG=3, OBP=3, SLG=3, OPS=3, IP=1, ERA=2, K=0, BB=0, K9=2)


def load(group, year, folder=ROOT / "build"):
    rows = json.loads((folder / f"{group}_{year}.json").read_text(encoding="utf8"))
    result = {x["id"]: x for x in rows}
    if len(result) != len(rows):
        raise ValueError("選手IDが重複。通年集計を指定してください")
    return result


def hitting_rates(x):
    ab = x["atBats"]
    denom = ab + x["baseOnBalls"] + x["hitByPitch"] + x["sacFlies"]
    rates = {}
    if denom:
        rates["OBP"] = (x["hits"] + x["baseOnBalls"] + x["hitByPitch"]) / denom
    if ab:
        rates["AVG"] = x["hits"] / ab
        rates["SLG"] = (x["hits"] + x["doubles"] + 2*x["triples"] + 3*x["homeRuns"]) / ab
        rates["OPS"] = rates["OBP"] + rates["SLG"]
    return rates


def actual(group, x):
    if group == H:
        return dict(PA=x["plateAppearances"], HR=x["homeRuns"], **hitting_rates(x)) if x else dict(PA=0, HR=0)
    if not x:
        return dict(IP=0, K=0, HR=0, BB=0)
    outs = x["outs"]
    result = dict(IP=outs/3, K=x["strikeOuts"], HR=x["homeRuns"], BB=x["baseOnBalls"])
    if outs:
        result.update(ERA=27*x["earnedRuns"]/outs, K9=27*x["strikeOuts"]/outs)
    return result


def shrink(total, weight, league, prior):
    return (total + prior*league) / (weight + prior)


class Projection:
    def __init__(self, group, folder=ROOT / "build"):
        self.group = group
        self.volume = VOLUME[group]
        self.data, self.league = {}, {}
        for year in range(2022, 2027):
            rows = self.data[year] = load(group, year, folder)
            pool = [x for x in rows.values() if group == P or x[self.volume] >= 100]
            n = sum(x[self.volume] for x in pool)
            self.league[year] = {k: sum(x[k] for x in pool)/n for k in KEYS[group]}

    def project(self, pid, year):
        hit = self.group == H
        history = []
        for i, w in enumerate((5, 4, 3) if hit else (3, 2, 1), 1):
            y = year-i
            x = self.data[y].get(pid)
            if x and x[self.volume]:
                history.append((w, x, self.league[y]))
        if not history or pid not in self.data[year-1]:
            raise ValueError("前年の記録が必要です")
        last = self.data[year-1][pid]
        n = sum(w*x[self.volume] for w, x, _ in history)
        prior = 1200 if hit else 402
        age = last["age"] + 1
        f = 1 + (29-age)*(.006 if age < 29 else .003)
        r = {}
        for k in KEYS[self.group]:
            lg = sum(w*x[self.volume]*a[k] for w, x, a in history)/n
            rate = shrink(sum(w*x[k] for w, x, _ in history), n, lg, prior)
            if hit:
                r[k] = rate if k in ("atBats", "hitByPitch", "sacFlies") else rate*f
            else:
                r[k] = rate*f if k == "strikeOuts" else rate/f
        vol = .5*last[self.volume] + .1*self.data[year-2].get(pid, {}).get(self.volume, 0)
        if hit:
            vol += 200
            result = dict(PA=vol, HR=vol*r["homeRuns"], **hitting_rates(r))
        else:
            vol += 180 if last["gamesStarted"] > last["gamesPlayed"]/2 else 75
            result = dict(IP=vol/3, ERA=27*r["earnedRuns"], K9=27*r["strikeOuts"],
                          K=vol*r["strikeOuts"], HR=vol*r["homeRuns"], BB=vol*r["baseOnBalls"])
        return result, len(history), prior/(n+prior)

    def trials(self, year, minimum, require_next=False):
        # 抽出は前年基準。翌年の記録が消えた場合も合計にはゼロで残す。
        for pid, last in self.data[year-1].items():
            nxt = self.data[year].get(pid)
            if last[self.volume] < minimum or (require_next and (not nxt or nxt[self.volume] < minimum)):
                continue
            yield self.project(pid, year)[0], actual(self.group, nxt), actual(self.group, last)

    def errors(self):
        for year in (2025, 2026):
            for cut in (False, True):
                rows = list(self.trials(year, 300, cut))
                for key in rows[0][0]:
                    pairs = [(p[key], a[key], b[key]) for p, a, b in rows if key in a and key in b]
                    yield (year, cut, key, len(pairs), mean(abs(p-a) for p,a,b in pairs),
                           mean(abs(b-a) for p,a,b in pairs))

    def coverage(self):
        """2025年の誤差だけで作った幅を翌年で点検。"""
        pool = list(self.trials(2025, 100 if self.group == H else 60))
        test = list(self.trials(2026, 300))
        for key in test[0][0]:
            hits = []
            for point, obs, _ in test:
                if key not in obs:
                    continue
                samples = neighbors(pool, point, key)
                low, high = interval(samples)
                if key in ("PA", "K", "BB", "HR"):
                    low, high = round(low), round(high)
                hits.append(low <= obs[key] <= high)
            yield key, sum(hits), len(hits)

    def forecast(self, pid, thresholds=None):
        point, years, share = self.project(pid, 2027)
        pool = [row for y in (2025, 2026) for row in self.trials(y, 100 if self.group == H else 60)]
        result = {}
        for key, value in point.items():
            samples = neighbors(pool, point, key)
            digits = DIGITS[key]
            def display(x):
                return round(x, digits) if digits else round(x)
            low, high = interval(samples)
            result[key] = dict(point=display(value), median=display(median(samples)),
                               low=display(low), high=display(high),
                               n=len(samples))
            for target in (thresholds or {}).get(key, ()):
                prob = mean(round(x) >= target if key in ("HR", "PA", "K", "BB") else x >= target
                            for x in samples)
                result[key][f"ge{target}"] = round(100*prob, 1)
        return result, years, round(share*100, 1)


def interval(samples):
    trim = len(samples)//10
    return samples[trim], samples[-trim-1]


def neighbors(pool, point, key, count=60):
    """出場量と指標の近い過去の予想に絞り、実績−予想を移す。"""
    vol, scale = ("PA", 100) if "PA" in point else ("IP", 30)
    unit = dict(HR=6, PA=100, IP=30, ERA=.6, K9=1.5, K=30, BB=10,
                AVG=.02, OBP=.025, SLG=.05, OPS=.07)[key]
    def distance(row):
        p = row[0]
        return ((p[vol]-point[vol])/scale)**2 + ((p[key]-point[key])/unit)**2
    rows = sorted((r for r in pool if key in r[1]), key=distance)[:count]
    samples = []
    for pred, obs, _ in rows:
        value = max(0, point[key]+obs[key]-pred[key])
        if obs[key] == 0 and key in ("HR", "PA", "IP", "K", "BB"):
            value = 0
        if key in ("AVG", "OBP", "SLG", "OPS"):
            value = min(value, {"SLG": 4, "OPS": 5}.get(key, 1))
        samples.append(value)
    return sorted(samples)


if __name__ == "__main__":
    for group in (H, P):
        model = Projection(group)
        for y, cut, k, n, err, base in model.errors():
            print(y, group, "翌年も基準以上" if cut else "全員", k, n, f"{err:.3f}", f"{base:.3f}")
        for k, hits, n in model.coverage():
            print("2026 幅の点検", group, k, hits, n, f"{hits/n:.1%}")
