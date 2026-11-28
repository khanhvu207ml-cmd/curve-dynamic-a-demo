"""Read-only data layer of the dashboard. It only loads saved artifacts; it contains no swap or
policy formula, so the dashboard cannot become a third implementation of the model.

Provenance rule (S09): every run carries `backend` and `clock_mode`, and `provenance()` is the only
place that decides how a run is labelled. A Python run is never labelled as an on-chain result.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"

BACKENDS = {
    "python": {"label": "Python (mô phỏng off-chain)", "onchain": False,
               "detail": "Kết quả do backend Python tính. Không có giao dịch blockchain nào sau các số liệu này."},
    "anvil": {"label": "Anvil — EVM cục bộ (chain 31337)", "onchain": True,
              "detail": "Giao dịch ký thật trên node Anvil cục bộ đã tắt sau khi chạy; hash không tra được trên Etherscan."},
    "sepolia": {"label": "Sepolia testnet (chain 11155111)", "onchain": True,
                "detail": "Giao dịch trên testnet công khai; kiểm tra bằng link explorer."},
}


def provenance(run):
    """Label for a run, decided only from its backend; unknown backends are rejected."""
    backend = run["backend"]
    if backend not in BACKENDS:
        raise ValueError(f"unknown backend {backend!r}")
    info = BACKENDS[backend]
    return {"backend": backend, "label": info["label"], "onchain": info["onchain"], "detail": info["detail"],
            "clock_mode": run.get("clock_mode", "scenario_clock"), "run_id": run["run_id"]}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_csv(path, numeric=True):
    with Path(path).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if numeric:
        # Hex hashes such as "1e134a..." must stay strings, never be parsed as numbers.
        rows = [{k: (v if "hash" in k else _num(v)) for k, v in r.items()} for r in rows]
    return rows


def _num(v):
    if v in ("True", "False"):
        return v == "True"
    if v == "":
        return None
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else f


def available_runs():
    """Runs that have a manifest on disk. Missing artifacts simply mean the run is not offered."""
    runs = []
    pilot = EVIDENCE / "pilot" / "manifest.json"
    if pilot.exists():
        m = read_json(pilot)
        runs.append({"run_id": f"pilot_{m['dataset_id']}", "kind": "pilot", "backend": m["backend"],
                     "clock_mode": "scenario_clock", "dataset_id": m["dataset_id"],
                     "config_hash": m["config_hash"], "window_lock": m.get("window_lock"),
                     "seeds": m["seeds"], "created_at_utc": m.get("created_at_utc"),
                     "config_file": "config/pilot.json", "path": str(pilot.parent)})
    two = EVIDENCE / "evm_two_wave" / "manifest.json"
    if two.exists():
        m = read_json(two)
        runs.append({"run_id": m["run_id"], "kind": "two_wave_evm", "backend": m["backend"],
                     "clock_mode": m["clock_mode"], "dataset_id": m["dataset_id"],
                     "config_hash": m["config_hash"], "window_lock": m["window_lock"],
                     "seeds": [m["agent_seed"]], "config_file": "config/evm_two_wave.json",
                     "path": str(two.parent)})
    return runs


def pilot_summary():
    rows = read_csv(EVIDENCE / "pilot" / "summary.csv")
    return [r for r in rows if r["backend"] == "python"]


def mechanism_table(rows, mechanisms=("V2", "CH", "CL", "CF", "DA", "DW")):
    """Mean per mechanism over seeds, restore branch only (RQ1). Means only; no CI is implied."""
    out = []
    for mech in mechanisms:
        sel = [r for r in rows if r["mechanism"] == mech and r["branch"] == "restore"]
        if not sel:
            continue
        mean = lambda k: sum(r[k] for r in sel) / len(sel)
        out.append({"mechanism": mech, "n_agent_seeds": len(sel),
                    "G_min_mean_pct": 100 * mean("g_min"), "G_T_mean_pct": 100 * mean("g_final"),
                    "min_usdt_mean": mean("min_usdt"), "lp_fee_usd_mean": mean("lp_fee_revenue_usd"),
                    "retail_cost_bps_mean": 1e4 * mean("retail_execution_cost"),
                    "retail_fill_count_mean_pct": 100 * mean("retail_fill_rate"),
                    "arb_cycles_mean": mean("arb_cycles")})
    return out


def branch_trajectories(run, seed=None):
    """restore/hold trajectories with the window, for RQ2. Values come from the artifact files."""
    base = Path(run["path"])
    if run["kind"] == "pilot":
        seed = seed or run["seeds"][0]
        traj = {b: read_csv(base / f"DA_{seed}_{b}_trajectory.csv") for b in ("restore", "hold")}
        pairs = [p for p in read_csv(base / "paired_differences.csv") if p["seed"] == seed]
        pair = pairs[0]
        t_star, end = pair["t_star"], pair["endpoint"]
    else:
        traj = {b: read_csv(base / f"{b}_trajectory_evm.csv") for b in ("restore", "hold")}
        pair = read_csv(base / "paired_differences_evm.csv")[0]
        t_star, end = pair["t_star"], pair["endpoint"]
    return {"trajectories": traj, "t_star": t_star, "end": end, "pair": pair,
            "second_wave_start": second_wave_start(traj["restore"], t_star)}


def second_wave_start(rows, t_star):
    """First tick after t* at which the external q starts falling again (read from the path)."""
    for prev, cur in zip(rows, rows[1:]):
        if cur["tick"] > t_star and cur["q"] < prev["q"]:
            return cur["tick"]
    return None


def pilot_ci():
    return read_json(EVIDENCE / "pilot" / "paired_ci.json")


def blockchain_status():
    two = EVIDENCE / "evm_two_wave" / "manifest.json"
    smoke = EVIDENCE / "evm_smoke.json"
    dep = ROOT / "deployments"
    out = {"two_wave": read_json(two) if two.exists() else None,
           "smoke": None, "rehearsal": None, "sepolia_preflight": None, "sepolia": None}
    if smoke.exists():
        s = read_json(smoke)
        out["smoke"] = {"checks": s["checks"], "receipts": len(s["receipts"]),
                        "failed_as_expected": sum(r["status"] == 0 for r in s["receipts"]),
                        "chain_id": s["chain_id"]}
    for key, path in (("rehearsal", dep / "31337" / "deployment.json"),
                      ("sepolia_preflight", dep / "11155111" / "preflight.json"),
                      ("sepolia", dep / "11155111" / "deployment.json")):
        if path.exists():
            out[key] = read_json(path)
    return out


def t1_coverage():
    """Parse docs/TEST_COVERAGE.md (generated by summarize_evidence.py) without re-judging it."""
    rows = []
    for line in (ROOT / "docs" / "TEST_COVERAGE.md").read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.strip().strip("|").split("|")]
        if len(parts) == 3 and parts[0][:1] in "MPBES" and parts[0][1:].isdigit():
            rows.append({"case_id": parts[0], "status": parts[1], "evidence": parts[2]})
    return rows


def unit_tests():
    return read_json(EVIDENCE / "unit_tests.json")


EVALUATION_SOURCES = {
    "synthetic": {"folder": "evaluation", "label": "Tổng hợp — eval_v1 (12 kịch bản, 4.140 lượt)"},
    "historical": {"folder": "historical", "label": "Lịch sử — Bitstamp 09–15/03/2023 (420 lượt)"},
}
PRICE_PROFILES = {"raw": "raw — giá gốc Bitstamp (hồ sơ chính)",
                  "causal_median3": "causal_median3 — trung vị 3 phút, không nhìn trước (độ nhạy)"}


def available_evaluations():
    return [k for k, v in EVALUATION_SOURCES.items() if (EVIDENCE / v["folder"] / "ci_summary.csv").exists()]


def evaluation(source="synthetic"):
    """Evaluation artifacts (Python backend) of one source, or None if it has not been run."""
    base = EVIDENCE / EVALUATION_SOURCES[source]["folder"]
    if not (base / "ci_summary.csv").exists():
        return None
    m = read_json(base / "manifest.json")
    lock = read_json(base / "design_lock.json")
    out = {"source": source, "run": {"run_id": m["evaluation_id"], "backend": m["backend"], "clock_mode": m["clock_mode"]},
           "manifest": m, "lock": lock, "ci": read_csv(base / "ci_summary.csv"),
           "summary": read_csv(base / "scenario_summary.csv"), "notes": read_json(base / "rq2_notes.json"),
           "figure": base / "historical_path.png" if (base / "historical_path.png").exists() else None}
    if source == "historical":
        out["windows"] = {v["profile"]: {"t_star_utc": v["t_star_utc"], "window_end_utc": v["window_end_utc"],
                                         "fork_status": v["fork_status"]} for v in lock["variants"].values()}
    return out
