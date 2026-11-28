"""Historical loader: integrity, no look-ahead, real warm-up, declared profiles, unchanged parameters."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from curve_abm.historical import load_event, verify_files, _median3
from curve_abm.math_int import WAD
from curve_abm.scenario import observed_price

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config/historical_bitstamp.json").read_text(encoding="utf-8"))
PKG = ROOT / CFG["data"]["package_dir"]
EVENT, WARM = CFG["data"]["event_file"], CFG["data"]["warmup_file"]


class LoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = load_event(PKG, EVENT, WARM, "raw")
        cls.med = load_event(PKG, EVENT, WARM, "causal_median3")

    def test_rows_warmup_and_q(self):
        prices, warmup, meta = self.raw
        self.assertEqual((len(prices), len(warmup)), (10080, 5))
        self.assertEqual(meta["start_utc"], "2023-03-09T00:00:00Z")
        self.assertTrue(all(q == pc * WAD // pt for pc, pt, q in prices + warmup))

    def test_raw_profile_is_the_file_unchanged(self):
        import csv
        with open(PKG / EVENT, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(self.raw[0], [(int(r["price_usdc_wad"]), int(r["price_usdt_wad"]), int(r["q_wad"])) for r in rows])

    def test_tampered_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for rel in ("provenance_manifest.json", EVENT, WARM):
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(PKG / rel, d / rel)
            verify_files(d, [EVENT, WARM])
            text = (d / EVENT).read_text(encoding="utf-8").replace("0.81029", "0.85000", 1)
            (d / EVENT).write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_event(d, EVENT, WARM, "raw")

    def test_median3_is_causal(self):
        series = [10, 11, 50, 12, 13, 14]
        base = _median3(series)
        for k in range(len(series)):
            changed = series[:k + 1] + [999] * (len(series) - k - 1)
            self.assertEqual(_median3(changed)[:k + 1], base[:k + 1])
        self.assertEqual(base, [10, 11, 11, 12, 13, 13])  # isolated spike (50) removed

    def test_median3_removes_the_declared_bitstamp_print_only_as_a_profile(self):
        t = self.raw[2]["timestamps_utc"].index("2023-03-13T17:08:00Z")
        self.assertEqual(self.raw[0][t][1], 1047550000000000000)       # raw keeps 1.04755
        self.assertEqual(self.med[0][t][1], 1006100000000000000)       # median of 1.00579, 1.00610, 1.04755
        self.assertEqual(self.med[2]["file_sha256"], self.raw[2]["file_sha256"])

    def test_real_warmup_feeds_lagged_observation(self):
        prices, warmup, _ = self.raw
        c = {"warmup_rounds": [list(w) for w in warmup]}
        self.assertEqual(observed_price(prices, 0, 1, c), warmup[-1])
        self.assertEqual(observed_price(prices, 0, 5, c), warmup[0])
        self.assertEqual(observed_price(prices, 3, 1, c), prices[2])
        with self.assertRaisesRegex(ValueError, "missing explicit warm-up"):
            observed_price(prices, 0, 6, c)


class ConfigTests(unittest.TestCase):
    def test_parameters_identical_to_locked_synthetic_evaluation(self):
        ev = json.loads((ROOT / "config/evaluation.json").read_text(encoding="utf-8"))
        self.assertEqual(CFG["base"], ev["base"])
        self.assertEqual(CFG["agent_seeds"], ev["agent_seeds"])
        self.assertEqual(CFG["mechanisms"], ev["mechanisms"])
        self.assertEqual(CFG["comparisons"], ev["comparisons"])

    def test_profiles_declared_with_one_primary(self):
        roles = [p["role"] for p in CFG["price_profiles"].values()]
        self.assertEqual(sorted(roles), ["primary", "sensitivity"])
        self.assertEqual(CFG["price_profiles"]["raw"]["role"], "primary")


if __name__ == "__main__":
    unittest.main()
