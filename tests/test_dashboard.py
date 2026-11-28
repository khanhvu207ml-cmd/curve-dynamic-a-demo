"""S09: the dashboard shows each run's source; a Python run is never labelled as on-chain."""
import importlib.util
from pathlib import Path
import unittest
from app import data

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
HAS_STREAMLIT = importlib.util.find_spec("streamlit") is not None
ONCHAIN_WORDS = ("Anvil", "Sepolia", "on-chain", "EVM")


class ProvenanceTests(unittest.TestCase):
    def test_python_run_is_not_onchain(self):
        p = data.provenance({"backend": "python", "run_id": "r1"})
        self.assertFalse(p["onchain"])
        self.assertIn("Python", p["label"])
        for word in ONCHAIN_WORDS:
            self.assertNotIn(word, p["label"])

    def test_evm_backends_are_labelled_with_their_chain(self):
        self.assertTrue(data.provenance({"backend": "anvil", "run_id": "r"})["onchain"])
        self.assertIn("31337", data.provenance({"backend": "anvil", "run_id": "r"})["label"])
        self.assertIn("11155111", data.provenance({"backend": "sepolia", "run_id": "r"})["label"])

    def test_unknown_backend_is_rejected_not_guessed(self):
        with self.assertRaises(ValueError):
            data.provenance({"backend": "onchain", "run_id": "r"})

    def test_saved_pilot_run_loads_as_python(self):
        runs = {r["kind"]: r for r in data.available_runs()}
        self.assertEqual(runs["pilot"]["backend"], "python")
        self.assertFalse(data.provenance(runs["pilot"])["onchain"])
        if "two_wave_evm" in runs:
            self.assertEqual(runs["two_wave_evm"]["backend"], "anvil")

    def test_historical_evaluation_loads_with_both_profiles(self):
        if "historical" not in data.available_evaluations():
            self.skipTest("no historical evaluation artifact")
        ev = data.evaluation("historical")
        self.assertEqual(ev["run"]["backend"], "python")
        self.assertEqual(set(ev["windows"]), {"raw", "causal_median3"})
        self.assertNotEqual(ev["windows"]["raw"]["t_star_utc"], ev["windows"]["causal_median3"]["t_star_utc"])

    def test_hex_hash_columns_stay_strings(self):
        pairs = data.read_csv(data.EVIDENCE / "pilot" / "paired_differences.csv")
        self.assertTrue(all(isinstance(p["prefix_hash"], str) and len(p["prefix_hash"]) == 64 for p in pairs))


@unittest.skipUnless(HAS_STREAMLIT, "streamlit not installed (pip install -r requirements-dashboard.txt)")
class DashboardAppTests(unittest.TestCase):
    """Runs the real Streamlit script headless and inspects what a viewer would see."""

    def app(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(APP), default_timeout=120)
        at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        return at

    def badges(self, at):
        sidebar = at.sidebar
        return [e.value for e in sidebar.info], [e.value for e in sidebar.success]

    def test_python_run_shows_python_and_no_onchain_badge(self):
        at = self.app()
        pilot = next(r["run_id"] for r in data.available_runs() if r["backend"] == "python")
        at.sidebar.selectbox(key="run").set_value(pilot).run()
        self.assertFalse(at.exception)
        info, success = self.badges(at)
        self.assertTrue(any("Python" in v and pilot in v for v in info), info)
        self.assertEqual(success, [], "a Python run must not get the on-chain (success) badge")
        for word in ("Anvil", "Sepolia"):
            self.assertFalse(any(word in v for v in info))

    def test_anvil_run_shows_chain_and_clock(self):
        runs = [r for r in data.available_runs() if r["backend"] == "anvil"]
        if not runs:
            self.skipTest("no Anvil run artifact")
        at = self.app()
        at.sidebar.selectbox(key="run").set_value(runs[0]["run_id"]).run()
        self.assertFalse(at.exception)
        info, success = self.badges(at)
        self.assertTrue(any("Anvil" in v and "scenario_clock" in v for v in success), success)
        self.assertEqual(info, [])

    def test_evaluation_tab_shows_historical_results_not_blocked(self):
        at = self.app()
        texts = lambda: " ".join(str(e.value) for kind in ("caption", "info", "warning", "markdown") for e in getattr(at, kind))
        self.assertNotIn("chưa có dữ liệu", texts())
        if "historical" not in data.available_evaluations():
            self.skipTest("no historical evaluation artifact")
        at.radio(key="ev_source").set_value("historical").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertIn("cửa sổ RQ2 khác nhau", texts())
        shown = " ".join(str(df.value.to_dict()) for df in at.dataframe)
        self.assertIn("causal_median3", shown)
        self.assertIn("raw", shown)

    def test_verification_tab_does_not_invent_pass(self):
        at = self.app()
        statuses = {r["case_id"]: r["status"] for r in data.t1_coverage()}
        metrics = {m.label: m.value for m in at.metric}
        self.assertEqual(int(metrics["T1 PASS"]), sum(s == "PASS" for s in statuses.values()))
        self.assertEqual(int(metrics["T1 NOT_RUN"]) + int(metrics["T1 BLOCKED"]) + int(metrics["T1 FAIL"]),
                         sum(s != "PASS" for s in statuses.values()))


if __name__ == "__main__":
    unittest.main()
