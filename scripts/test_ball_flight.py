"""Reference outputs are cached B29/B27 values from Nathan, June 2026."""
import json
import math
from pathlib import Path
import tempfile
import unittest

if __package__:
    from .ball_flight import Air, Hit, fly, export_pair, FT, MPH, COORS_M
else:
    from ball_flight import Air, Hit, fly, export_pair, FT, MPH, COORS_M


class FlightTests(unittest.TestCase):
    def test_nathan(self):
        # Two published examples, including a left-curving ball. No fitted offsets.
        for side, feet, seconds, right in [(0, 407.250842, 5.712737, 0),
                                           (849, 402.327275, 5.623023, -39.852278)]:
            with self.subTest(side=side):
                hit = Hit(100 * MPH * 3.6, 30, 2837, side, 0, 6 * FT, 2 * FT)
                air = Air(temp_c=(75 - 32) / 1.8, sea_pressure_hpa=29.92 * 25.4 / 760 * 1013.25)
                r = fly(hit, air)
                self.assertAlmostEqual(air.density(), 1.182236, delta=0.00001)
                self.assertAlmostEqual(r["d"], feet * FT, delta=0.5)
                self.assertAlmostEqual(r["t"], seconds, delta=0.02)
                self.assertAlmostEqual(r["points"][-1][1], right * FT, delta=0.1)

    def test_weather(self):
        base = fly()["d"]
        for air in [Air(COORS_M), Air(temp_c=32), Air(wind_y=4),
                    Air(humidity_pct=90), Air(sea_pressure_hpa=990)]:
            with self.subTest(air=air):
                self.assertGreater(fly(air=air)["d"], base)
        self.assertLess(fly(air=Air(wind_y=-4))["d"], base)
        self.assertLess(fly(air=Air(temp_c=5))["d"], base)

    def test_lift(self):
        self.assertGreater(fly()["top"], fly(Hit(back_rpm=0))["top"])

    def test_lateral(self):
        left = fly(Hit(side_rpm=900))
        right = fly(Hit(side_rpm=-900))
        self.assertLess(left["points"][-1][1], 0)
        self.assertAlmostEqual(left["points"][-1][1], -right["points"][-1][1])
        self.assertGreater(fly(air=Air(wind_x=4))["points"][-1][1], 0)
        self.assertAlmostEqual(fly(Hit(spray_deg=34))["d"], fly()["d"])

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            export_pair(tmp)
            old, new = [json.loads((Path(tmp) / name).read_text(encoding="utf-8"))
                        for name in ("path.json", "trajectory.json")]
        self.assertEqual(set(old), {"sea", "coors"})
        for key, v in old.items():
            self.assertEqual(set(v), {"p", "d", "t", "top"})
            pts = new["tracks"][key]["points"]
            self.assertEqual(len(pts), len(v["p"]))
            self.assertEqual(pts[-1][3], 0)
            self.assertTrue(pts[-2][0] < v["t"] <= (len(pts)-1)/60)
            self.assertEqual(pts[-1][0], v["t"])
            self.assertAlmostEqual(v["p"][-1][0], v["d"], delta=0.00051)
            for i, (t, x, y, z) in enumerate(pts):
                if i < len(pts)-1:
                    self.assertEqual(t, i/60)
                    self.assertGreater(z, 0)
                self.assertEqual(v["p"][i], [round(math.hypot(x, y), 3), round(z, 3)])

    def test_validation(self):
        for air in [Air(humidity_pct=101), Air(temp_c=float("nan")), Air(sea_pressure_hpa=0)]:
            with self.assertRaises(ValueError):
                fly(air=air)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
