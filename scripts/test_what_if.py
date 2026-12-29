"""python scripts/test_what_if.py。保存資料のない環境でも計算の基礎と材料を検査。"""
import json
import re
import unittest

from build_what_if import ARM, BAT, GAME, SHO, FOOT, build, drafts, validate
from season_projection import ROOT, H, P, Projection, actual, neighbors, shrink
from what_if_game import calibrate, league, match, rates, transitions

TOPICS = json.loads((ROOT/"data/what_if_topics.json").read_text(encoding="utf8"))
SAMPLE = dict(plateAppearances=600, hits=140, doubles=32, triples=3, homeRuns=25,
              baseOnBalls=50, hitByPitch=5, strikeOuts=120)
PARAMS = (.1, .77, .03)


class WhatIf(unittest.TestCase):
    def test_seed(self):
        a = match(SAMPLE, SAMPLE, PARAMS, 10, 2026)
        self.assertEqual(a, match(SAMPLE, SAMPLE, PARAMS, 10, 2026))
        self.assertEqual(a["wins"]+a["losses"], 162)
        self.assertLessEqual(a["low"], a["high"])

    def test_transitions(self):
        for o in range(3):
            for bases in range(8):
                paths = list(transitions(rates(SAMPLE), *PARAMS, o, bases))
                self.assertAlmostEqual(sum(x[0] for x in paths), 1)
                for p, no, nb, runs in paths:
                    if p:
                        self.assertTrue(o <= no <= 3 and 0 <= nb < 8 and runs >= 0)
                        self.assertIn(nb.bit_count()+no-o+runs-bases.bit_count(), (0, 1))

    def test_shrink(self):
        for rate in (.01, .08):
            short = shrink(rate*100, 100, .04, 1200)
            long = shrink(rate*3000, 3000, .04, 1200)
            self.assertLess(abs(short-.04), abs(long-.04))
            self.assertLess(abs(long-.04), abs(rate-.04))

    def test_outcomes(self):
        self.assertEqual(actual(H, None), dict(PA=0, HR=0))
        self.assertNotIn("ERA", actual(P, None))
        pool = [(dict(PA=580, HR=35), dict(HR=39), {}),
                (dict(PA=350, HR=8), dict(HR=2), {})]
        self.assertEqual(neighbors(pool, dict(PA=575, HR=32), "HR", 1), [36])
        self.assertEqual(neighbors(pool, dict(PA=350, HR=7), "HR", 1), [1])

    def test_guard(self):
        ok = "この条件で回すと"
        for bad in ("必ず", "確定", "AIが断言", "球団が発表", "本人は悔しい", "「勝つ」",
                    "けがをする", "岡本は弱い"):
            for screen, voice in ((ok+bad, ok), (ok, ok+bad)):
                with self.assertRaises(ValueError):
                    validate(screen, [voice], FOOT)
        for args in [("", [ok], FOOT), (ok, [""], FOOT), (ok, [ok], "MLB公式")]:
            with self.assertRaises(ValueError):
                validate(*args)

    def test_materials(self):
        self.assertEqual(set(TOPICS), {GAME, SHO, BAT, ARM})
        for t in TOPICS.values():
            validate(t["screen"], [t["spoken"]], t["footer"])
            for x in t["facts"].values():
                self.assertTrue(x["value"] and x["source"] and x["label"])
                if "point" in x:
                    self.assertLessEqual(x["low"], x["median"])
                    self.assertLessEqual(x["median"], x["high"])
        for key, name in ((BAT,"murakami"), (BAT,"okamoto"), (ARM,"imai")):
            self.assertIn("日本での成績", TOPICS[key]["players"][name]["note"])
        f = TOPICS[SHO]["facts"]
        self.assertGreaterEqual(f["ohtani_hr"]["ge40"], f["ohtani_hr"]["ge50"])
        self.assertNotEqual(f["ohtani_hr"]["low"], TOPICS[BAT]["facts"]["yoshida_hr"]["low"])

    def test_drafts(self):
        for key, text in drafts(TOPICS):
            lines = [x for x in text.splitlines() if x.startswith("- ")]
            self.assertTrue(lines[0].endswith("？"))
            self.assertTrue(lines[1].startswith("- ずんだもん"))
            for line in lines:
                if line.startswith("- ずんだもん"):
                    self.assertNotRegex(line, r"\d")
            if key in (GAME, SHO):
                self.assertLessEqual(int(re.search(r"概算(\d+)秒", text)[1]), 45)
            else:
                self.assertIn(len(lines), range(5, 8))


@unittest.skipUnless((ROOT/"build/hitting_2022.json").exists(), "MLB保存資料なし")
class LocalData(unittest.TestCase):
    def test_runs(self):
        params, actual_runs, predicted = calibrate()
        self.assertLess(abs(predicted/actual_runs-1), .03)
        x, _ = league()
        result = match(x, x, params, 100)
        for key in ("runs_a", "runs_b"):
            self.assertLess(abs(result[key]/actual_runs-1), .03)

    def test_trials(self):
        h = Projection(H)
        for year in (2025, 2026):
            full = list(h.trials(year, 300))
            cut = list(h.trials(year, 300, True))
            self.assertTrue(any(a["PA"] == 0 for p,a,b in full))
            self.assertEqual(cut, [r for r in full if r[1]["PA"] >= 300])

    def test_regenerate(self):
        self.assertEqual(build(), TOPICS)

    def test_coverage(self):
        counts = {k: (hits, n) for k, hits, n in Projection(H).coverage()}
        self.assertEqual(counts["HR"], (228, 277))


if __name__ == "__main__":
    unittest.main(argv=[__file__], verbosity=2)
