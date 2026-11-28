"""Decompose the LP result relative to HOLD into trade terms and inventory revaluation.

For each phase [lo, hi) of a run:
  d(V - B)      change of (LP value - HOLD value), at external USD prices
  retail, arb   sum over filled trades of (value received - value paid) by the pool, valued at
                the external prices of the tick the trade executed (fees are inside these terms)
  revaluation   d(V - B) - retail - arb: gain/loss from holding a portfolio different from HOLD
                while prices move. This is NOT LVR and not arbitrage profit.

Uses the saved trajectories/actions of seeds 0-2 (evidence/evaluation/trajectories) and writes
evidence/evaluation/lp_decomposition.csv. Descriptive mechanism evidence for chapter 7; not part
of the locked evaluation metrics.
"""
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence" / "evaluation"
CASES = [
    ("main__two_wave_shallow_p15__base", [(0, 270), (270, 511), (511, 721)], ["CH", "CL", "CF", "DA", "DA_hold", "DW"]),
    ("main__two_wave_equal_depth_p15__base", [(0, 270), (270, 511), (511, 721)], ["CH", "DA", "DA_hold", "DW"]),
    ("main__durable_recovery__base", [(0, 270), (270, 721)], ["CH", "CL", "DA", "DA_hold", "DW"]),
    ("main__prolonged_depeg__base", [(0, 270), (270, 721)], ["CH", "CL", "DA", "DW"]),
    ("a0_high__two_wave_shallow_p15__A0_500", [(0, 270), (270, 511), (511, 721)], ["CH", "DA", "DA_hold", "DW"]),
]
SEEDS = (0, 1, 2)


def load(variant, mech, seed):
    folder = EV / "trajectories" / variant
    with gzip.open(folder / f"{mech}_{seed}_trajectory.csv.gz", "rt", encoding="utf-8") as f:
        traj = list(csv.DictReader(f))
    with gzip.open(folder / f"{mech}_{seed}_actions.jsonl.gz", "rt", encoding="utf-8") as f:
        acts = [json.loads(line) for line in f]
    return traj, acts


def gap(traj, t, x0, y0):
    r = traj[t]
    pc, pt = float(r["price_c"]), float(r["price_t"])
    return float(r["lp_usdc"]) * pc + float(r["lp_usdt"]) * pt - (x0 * pc + y0 * pt)


def decompose(variant, mech, seed, phases):
    traj, acts = load(variant, mech, seed)
    # Initial reserves (before tick-0 trades) from the HOLD value at t=0; every evaluation
    # config starts with equal reserves of both tokens.
    first = traj[0]
    x0 = y0 = (float(first["hold_usd"])) / (float(first["price_c"]) + float(first["price_t"]))
    pc = [float(r["price_c"]) for r in traj]
    pt = [float(r["price_t"]) for r in traj]
    out = []
    for lo, hi in phases:
        hi = min(hi, len(traj))
        terms = {"retail": 0.0, "arb": 0.0}
        sold_usdc = sold_usdt = 0.0
        for a in acts:
            if a.get("status") != "filled" or not lo <= a["tick"] < hi:
                continue
            t, i = a["tick"], a["token_in"]
            p_in, p_out = (pc[t], pt[t]) if i == 0 else (pt[t], pc[t])
            terms[a["kind"]] += a["amount_in"] / 1e6 * p_in - a["amount_out"] / 1e6 * p_out
            if a["kind"] == "arb":
                if i == 0:
                    sold_usdc += a["amount_in"] / 1e6
                else:
                    sold_usdt += a["amount_in"] / 1e6
        start = gap(traj, lo - 1, x0, y0) if lo > 0 else 0.0
        d = gap(traj, hi - 1, x0, y0) - start
        out.append({"retail": terms["retail"], "arb": terms["arb"], "revaluation": d - terms["retail"] - terms["arb"],
                    "d_V_minus_B": d, "arb_usdc_sold_into_pool": sold_usdc, "arb_usdt_sold_into_pool": sold_usdt})
    return out


def main():
    rows = []
    for variant, phases, mechs in CASES:
        for mech in mechs:
            per_seed = [decompose(variant, mech, s, phases) for s in SEEDS]
            for k, (lo, hi) in enumerate(phases):
                row = {"variant": variant.replace("__", ":"), "mechanism": mech, "phase_start": lo, "phase_end": hi - 1,
                       "seeds": "0-2"}
                for key in per_seed[0][k]:
                    row[key + "_usd" if key in ("retail", "arb", "revaluation", "d_V_minus_B") else key] = \
                        round(sum(p[k][key] for p in per_seed) / len(SEEDS), 2)
                rows.append(row)
    path = EV / "lp_decomposition.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path.relative_to(ROOT)} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
