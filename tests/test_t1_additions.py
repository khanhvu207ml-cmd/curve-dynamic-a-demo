"""T1 cases E04, E12, M10 (Python side) and the B12 journal rules."""
import copy
import unittest
from curve_abm.math_int import Pool, WAD, FEE, get_d, exp_neg_wad
from curve_abm.policy import Policy
from curve_abm.engine import choose_arb, run
from curve_abm.scenario import prices_from_config, generate_tape
from curve_abm.windows import lock_window, verify_lock, paired_window
from curve_abm.journal import TxJournal, classify, PendingTransaction, PENDING, FAILED, CONFIRMED
from test_engine import small_config

RAW = 10**6
GAS = 500_000             # 0.5 USDT
OUTSIDE_FEE = 1_000_000   # 1 bp of 1e10
CAP = 10_000 * RAW


class E04NoTradeTests(unittest.TestCase):
    def wallet(self):
        return [25_000 * RAW, 25_000 * RAW]

    def test_balanced_pool_at_peg_chooses_no_trade(self):
        for kind, mult in (("stable", FEE), ("stable", 5 * FEE), ("v2", FEE)):
            self.assertIsNone(choose_arb(Pool(kind=kind, multiplier=mult), self.wallet(), WAD, CAP, OUTSIDE_FEE, GAS))

    def test_gross_edge_smaller_than_gas_is_no_trade(self):
        q = 999 * WAD // 1000  # 0.1% off-peg: a trade exists without costs ...
        self.assertIsNotNone(choose_arb(Pool(), self.wallet(), q, CAP, 0, 0))
        # ... but not after a modelled gas of 1,000 USDT per cycle.
        self.assertIsNone(choose_arb(Pool(), self.wallet(), q, CAP, OUTSIDE_FEE, 1000 * RAW))

    def test_no_inventory_means_no_trade(self):
        self.assertIsNone(choose_arb(Pool(), [0, 0], 9 * WAD // 10, CAP, OUTSIDE_FEE, GAS))

    def test_engine_no_trade_leaves_every_balance_untouched(self):
        c = small_config()
        c.update(retail_total_intensity_per_minute="0", arbitrage_count=1,
                 anchors=[[0, "1", "1"], [90, "1", "1"]])
        p = prices_from_config(c)
        tape = generate_tape(c, 5, p)
        r = run(c, p, tape, "CH", 5)
        self.assertTrue(all(a["status"] == "no_trade" for a in r["actions"]))
        f = r["final_balances"]
        start = 25_000 * RAW
        self.assertEqual(f["arbs"], [[start, start]])          # no capital reset or loss
        self.assertEqual(f["costs"], [0, 0])                  # no fee/gas for an unexecuted trade
        self.assertEqual(f["market"], [100_000_000 * RAW] * 2)
        self.assertEqual(f["pool_reserves"], [10**12, 10**12])
        self.assertEqual(r["summary"]["arb_cycles"], 0)


class E12WindowLockTests(unittest.TestCase):
    def pair(self, c):
        p = prices_from_config(c)
        tape = generate_tape(c, 29, p)
        lock = lock_window(c)
        restore = run(c, p, tape, "DA", 29, window_lock=lock)["summary"]
        hold = run(c, p, tape, "DA", 29, branch="hold", window_lock=lock)["summary"]
        return lock, restore, hold

    def test_both_branches_use_the_locked_window(self):
        c = small_config()
        lock, restore, hold = self.pair(c)
        start, end = paired_window(restore, hold, lock)
        self.assertEqual(end - start, c["fork_window_minutes"])
        self.assertEqual((restore["window_start"], restore["window_end"]), (start, end))
        self.assertEqual((hold["window_start"], hold["window_end"]), (start, end))

    def test_changed_window_after_lock_is_rejected(self):
        c = small_config()
        lock = lock_window(c)
        changed = copy.deepcopy(c)
        changed["fork_window_minutes"] += 5
        with self.assertRaisesRegex(ValueError, "differs from the locked window"):
            verify_lock(changed, lock)
        p = prices_from_config(changed)
        with self.assertRaises(ValueError):
            run(changed, p, generate_tape(changed, 29, p), "DA", 29, window_lock=lock)

    def test_edited_lock_file_is_rejected(self):
        c = small_config()
        lock = lock_window(c)
        lock["fork_window_minutes"] += 1  # tampered without recomputing the hash
        with self.assertRaisesRegex(ValueError, "edited after locking"):
            verify_lock(c, lock)

    def test_branch_specific_endpoint_is_rejected(self):
        c = small_config()
        lock, restore, hold = self.pair(c)
        # Simulate choosing the hold branch's own endpoint (e.g. its trough).
        tampered = {**hold, "window_end": hold["window_end"] - 3}
        with self.assertRaisesRegex(ValueError, "does not match the locked rule"):
            paired_window(restore, tampered, lock)
        other_lock = lock_window({**c, "fork_window_minutes": 20})
        with self.assertRaisesRegex(ValueError, "not produced under this window lock"):
            paired_window(restore, hold, other_lock)


class M10DomainTests(unittest.TestCase):
    def test_solver_and_exp_domain_errors(self):
        for args in ((0, 10**24, 100 * WAD), (10**24, 0, 100 * WAD), (10**24, 10**24, WAD - 1),
                     (10**24, 10**24, 10001 * WAD), (10**27 + 1, 10**24, 100 * WAD)):
            with self.assertRaises(ValueError):
                get_d(*args)
        for z in (-1, 80 * WAD + 1):
            with self.assertRaises(ValueError):
                exp_neg_wad(z)

    def test_pool_and_policy_config_errors(self):
        bad_pools = [dict(kind="curve"), dict(fee=FEE), dict(admin_share=FEE + 1), dict(multiplier=FEE - 1),
                     dict(multiplier=11 * FEE), dict(kind="v2", admin_share=1), dict(decimals=(6, 19)),
                     dict(reserves=(0, 10**12)), dict(a=WAD - 1)]
        for kwargs in bad_pools:
            with self.assertRaises(ValueError, msg=str(kwargs)):
                Pool(**kwargs)
        p = Policy()
        for q in (10**16 - 1, 2 * WAD + 1):
            with self.assertRaises(ValueError):
                p.update(0, q)
        self.assertEqual(p.last_tick, -1)  # rejected data does not advance the policy


class B12JournalTests(unittest.TestCase):
    receipt_ok = {"status": 1, "blockNumber": 7, "gasUsed": 100, "effectiveGasPrice": 1}
    receipt_bad = {"status": 0, "blockNumber": 8, "gasUsed": 90, "effectiveGasPrice": 1}

    def test_classification(self):
        self.assertEqual(classify(None), PENDING)
        self.assertEqual(classify(self.receipt_ok), CONFIRMED)
        self.assertEqual(classify(self.receipt_bad), FAILED)
        with self.assertRaises(ValueError):
            classify({"status": 2})

    def test_only_confirmed_becomes_fill_and_pending_halts(self):
        j = TxJournal()
        ok, bad, pending = j.submit("0x01", "a"), j.submit("0x02", "a"), j.submit("0x03", "a")
        j.settle(ok, self.receipt_ok)
        j.settle(bad, self.receipt_bad)
        j.record_fill(ok, {"amount_out_raw": 5})
        for entry in (bad, pending):
            with self.assertRaises(ValueError):
                j.record_fill(entry, {"amount_out_raw": 5})
        self.assertEqual([f["transaction_hash"] for f in j.fills], ["0x01"])
        with self.assertRaises(PendingTransaction):
            j.assert_no_pending()
        with self.assertRaises(ValueError):
            j.settle(ok, self.receipt_ok)  # settling twice would double count


if __name__ == "__main__":
    unittest.main()
