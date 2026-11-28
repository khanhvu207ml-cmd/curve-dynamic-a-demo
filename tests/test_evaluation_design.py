"""Evaluation design checks: scenarios match guide §4.2/§4.3, the design lock refuses edits,
and pairing refuses missing or mismatched pairs."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from curve_abm.math_int import WAD
from curve_abm.scenario import prices_from_config
import scripts.run_evaluation as ev


class ScenarioTests(unittest.TestCase):
    cfg = ev.load_config()

    def prices(self, sid):
        return prices_from_config(ev.variant_config(self.cfg, sid, {}))

    def test_base_path_is_table_4_2(self):
        a = self.cfg["scenarios"]["two_wave_shallow_p15"]["anchors"]
        self.assertEqual(a, [[0, "1", "1"], [60, "1", "1"], [180, "0.9", "1.01"], [240, "0.9", "1.01"],
            [270, "0.999", "1"], [285, "0.999", "1"], [315, "0.94", "1.005"], [360, "0.94", "1.005"],
            [480, "0.94", "1.005"], [660, "1", "1"], [720, "1", "1"]])

    def test_plateau_shifts_later_anchors_and_horizon(self):
        for p in (10, 15, 30, 60):
            for depth in ("shallow", "equal_depth"):
                a = self.cfg["scenarios"][f"two_wave_{depth}_p{p}"]["anchors"]
                self.assertEqual(a[5][0] - a[4][0], p)          # plateau length
                self.assertEqual(a[-1][0], 720 + p - 15)       # horizon follows the shift
                self.assertEqual(len(self.prices(f"two_wave_{depth}_p{p}")), a[-1][0] + 1)

    def test_equal_depth_second_trough_equals_first_in_q(self):
        prices = self.prices("two_wave_equal_depth_p15")
        self.assertEqual(prices[240][2], prices[400][2])    # first trough q == second trough q
        shallow = self.prices("two_wave_shallow_p15")
        self.assertGreater(shallow[400][2], shallow[240][2])  # shallow second wave is less deep

    def test_both_devalue_keeps_q_at_one(self):
        self.assertTrue(all(q == WAD for _, _, q in self.prices("both_devalue")))

    def test_every_variant_has_room_for_t_star_plus_H(self):
        for v in ev.variants(self.cfg):
            c = ev.variant_config(self.cfg, v["scenario_id"], v["overrides"])
            # earliest possible t* is the first rebound (minute 270) in every depeg scenario
            if v["scenario_id"] not in ("normal", "both_devalue"):
                self.assertLessEqual(270 + c["fork_window_minutes"], c["horizon_minutes"], v["variant_id"])

    def test_thirty_paired_seeds_and_job_count(self):
        self.assertEqual(self.cfg["agent_seeds"], list(range(30)))
        jobs = ev.expand_jobs(self.cfg)
        expected = sum(len(v["mechanisms"]) for v in ev.variants(self.cfg)) * 30
        self.assertEqual(len(jobs), expected)


class LockTests(unittest.TestCase):
    def test_lock_refuses_changed_config(self):
        cfg = ev.load_config()
        with tempfile.TemporaryDirectory() as d:
            old = ev.LOCK
            ev.LOCK = Path(d) / "design_lock.json"
            try:
                ev.LOCK.write_text(json.dumps(ev.build_lock(cfg)), encoding="utf-8")
                ev.verify_lock(cfg)  # identical design passes
                for change in (lambda c: c["base"].update(off="0.006"),
                               lambda c: c["agent_seeds"].pop(),
                               lambda c: c["base"].update(fork_window_minutes=200),
                               lambda c: c["scenarios"]["normal"]["anchors"].append([721, "1", "1"])):
                    changed = copy.deepcopy(cfg)
                    change(changed)
                    with self.assertRaises(SystemExit):
                        ev.verify_lock(changed)
            finally:
                ev.LOCK = old


class PairingTests(unittest.TestCase):
    def row(self, seed, v, tape="t", conf="c"):
        return {"agent_seed": seed, "x": v, "tape_hash": tape, "config_hash": conf}

    def test_missing_pair_is_an_error(self):
        by = {("v", "DA"): {0: self.row(0, 1), 1: self.row(1, 2)}, ("v", "CH"): {0: self.row(0, 1)}}
        with self.assertRaisesRegex(ValueError, "missing paired runs"):
            ev.pair_rows(by, "v", "DA", "CH", ["x"], "RQ1")

    def test_pair_must_share_tape_and_config(self):
        by = {("v", "DA"): {0: self.row(0, 1)}, ("v", "CH"): {0: self.row(0, 1, tape="other")}}
        with self.assertRaisesRegex(ValueError, "does not share"):
            ev.pair_rows(by, "v", "DA", "CH", ["x"], "RQ1")

    def test_signs(self):
        by = {("v", "DA"): {0: self.row(0, 850)}, ("v", "DA_hold"): {0: self.row(0, 900)}}
        rows, _ = ev.pair_rows(by, "v", "DA", "DA_hold", ["x"], "RQ2")
        self.assertEqual(rows[0]["signed_difference"], -50)       # restore - hold
        rows, _ = ev.pair_rows(by, "v", "DA", "DA_hold", ["x"], "RQ2", sign="control_minus_treatment")
        self.assertEqual(rows[0]["signed_difference"], 50)        # delta y = hold - restore (S04)


if __name__ == "__main__":
    unittest.main()
