"""Evaluation matrix (guide §4.3–4.10), Python backend.

  --lock     Freeze the design before any evaluation run: config hash, scenario anchors, seeds,
             full job list and the window lock of every variant -> evidence/evaluation/design_lock.json.
             Refuses to overwrite a different existing lock (a new design needs a new evaluation_id).
  --run      Verifies the lock, runs every job in parallel, writes runs.csv, then analyses.
  --analyze  Recomputes paired differences and CIs from runs.csv only.

Pairing unit: agent seed within one scenario/variant (same price path, same tape, same config except
the mechanism). CIs are percentile bootstrap over paired seeds and describe agent randomness
conditional on the scenario only; scenarios are never pooled into one CI.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import platform
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from curve_abm.scenario import prices_from_config, generate_tape, digest
from curve_abm.engine import run
from curve_abm.windows import lock_window
from curve_abm.statistics import bootstrap_mean

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "evaluation.json"
OUT = ROOT / "evidence" / "evaluation"
LOCK = OUT / "design_lock.json"
SUMMARY_FIELDS = ["fork_tick", "fork_hash", "fork_eligible", "window_start", "window_end", "window_hash",
    "g_min", "g_final", "window_g_min", "window_g_end", "window_usdt_end", "min_usdt", "usdt_start", "usdt_end",
    "usdc_end", "a_end", "admin_fees_raw", "retail_requested", "retail_filled", "retail_fill_rate",
    "retail_fill_notional_rate", "retail_execution_cost", "lp_fee_revenue_usd", "arb_cycles",
    "token_conservation", "config_hash", "tape_hash", "elapsed_seconds"]


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def variant_config(cfg, scenario_id, overrides):
    c = dict(cfg["base"])
    c.update(overrides)
    anchors = cfg["scenarios"][scenario_id]["anchors"]
    c.update(anchors=anchors, horizon_minutes=anchors[-1][0],
             dataset_id=f"synthetic_{cfg['evaluation_id']}_{scenario_id}")
    return c


def variants(cfg):
    out = [{"variant_id": f"main:{sid}:base", "group": "main", "scenario_id": sid, "level": "base",
            "overrides": {}, "mechanisms": cfg["mechanisms"]} for sid in cfg["scenarios"]]
    for g in cfg["sensitivity"]:
        for level, ov in g["levels"].items():
            out.append({"variant_id": f"{g['group']}:{g['scenario']}:{level}", "group": g["group"],
                        "scenario_id": g["scenario"], "level": level, "overrides": ov, "mechanisms": g["mechanisms"]})
    ids = [v["variant_id"] for v in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate variant ids")
    return out


def expand_jobs(cfg):
    return [{"variant_id": v["variant_id"], "group": v["group"], "scenario_id": v["scenario_id"],
             "level": v["level"], "overrides": v["overrides"], "mechanism": m, "seed": s}
            for v in variants(cfg) for m in v["mechanisms"] for s in cfg["agent_seeds"]]


def build_lock(cfg):
    vs = variants(cfg)
    jobs = expand_jobs(cfg)
    windows = {}
    for v in vs:
        c = variant_config(cfg, v["scenario_id"], v["overrides"])
        prices_from_config(c)  # validates anchors/domain before locking
        windows[v["variant_id"]] = lock_window(c)
    return {"evaluation_id": cfg["evaluation_id"], "config_file": "config/evaluation.json",
            "config_hash": digest(cfg), "scenario_anchor_hashes": {k: digest(v["anchors"]) for k, v in cfg["scenarios"].items()},
            "agent_seeds": cfg["agent_seeds"], "variants": [v["variant_id"] for v in vs],
            "job_count": len(jobs), "jobs_hash": digest(jobs), "window_locks": windows,
            "comparisons": cfg["comparisons"], "statistics": cfg["statistics"],
            "blocked_scenarios": cfg["blocked_scenarios"]}


def verify_lock(cfg):
    if not LOCK.exists():
        raise SystemExit("No design lock. Run `--lock` first (before looking at any evaluation result).")
    stored = json.loads(LOCK.read_text(encoding="utf-8"))
    current = build_lock(cfg)
    stored_core = {k: v for k, v in stored.items() if k != "locked_at_utc"}
    if stored_core != current:
        changed = [k for k in current if stored_core.get(k) != current[k]]
        raise SystemExit(f"Config differs from the locked design ({', '.join(changed)}). "
                         "Do not edit a locked evaluation; create a new evaluation_id instead.")
    return stored


def safe(name):
    return name.replace(":", "__")


def run_job(job, cfg_base_path, save_seeds):
    cfg = json.loads(Path(cfg_base_path).read_text(encoding="utf-8"))
    c = variant_config(cfg, job["scenario_id"], job["overrides"])
    prices = prices_from_config(c)
    tape = generate_tape(c, job["seed"], prices)
    mech, branch = ("DA", "hold") if job["mechanism"] == "DA_hold" else (job["mechanism"], "restore")
    result = run(c, prices, tape, mech, job["seed"], branch=branch, window_lock=lock_window(c))
    s = result["summary"]
    row = {k: job[k] for k in ("variant_id", "group", "scenario_id", "level", "mechanism", "seed")}
    row.update({k: s.get(k) for k in SUMMARY_FIELDS})
    a_series = [h["a"] for h in result["history"]] if mech == "DA" else None
    if job["seed"] in save_seeds:
        folder = OUT / "trajectories" / safe(job["variant_id"])
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(folder / f"{job['mechanism']}_{job['seed']}_trajectory.csv.gz", "wt", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(result["history"][0]))
            w.writeheader()
            w.writerows(result["history"])
        with gzip.open(folder / f"{job['mechanism']}_{job['seed']}_actions.jsonl.gz", "wt", encoding="utf-8") as f:
            for a in result["actions"]:
                f.write(json.dumps(a, separators=(",", ":")) + "\n")
    return row, a_series


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def read_runs():
    with (OUT / "runs.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k, v in r.items():
            if k in ("variant_id", "group", "scenario_id", "level", "mechanism") or "hash" in k:
                continue
            if v in ("True", "False"):
                r[k] = v == "True"
            elif v == "":
                r[k] = None
            else:
                try:
                    r[k] = float(v) if any(ch in v for ch in ".eE") else int(v)
                except ValueError:
                    pass
    return rows


def pair_rows(by, variant, treatment, control, metrics, comparison, sign="treatment_minus_control", seeds_filter=None):
    t, c = by.get((variant, treatment)), by.get((variant, control))
    if not t or not c:
        return [], {}
    if set(t) != set(c):
        raise ValueError(f"missing paired runs in {variant}: {treatment} vs {control}")
    seeds = sorted(t)
    excluded = []
    if seeds_filter:
        keep = [s for s in seeds if seeds_filter(t[s], c[s])]
        excluded = sorted(set(seeds) - set(keep))
        seeds = keep
    out = []
    for s in seeds:
        if t[s]["tape_hash"] != c[s]["tape_hash"] or t[s]["config_hash"] != c[s]["config_hash"]:
            raise ValueError(f"pair {variant} seed {s} does not share tape/config")
    for metric in metrics:
        for s in seeds:
            tv, cv = t[s][metric], c[s][metric]
            if tv is None or cv is None:
                continue
            out.append({"comparison": comparison, "variant_id": variant, "treatment": treatment, "control": control,
                        "metric": metric, "agent_seed": s, "treatment_value": tv, "control_value": cv,
                        "difference_sign": sign,
                        "signed_difference": (tv - cv) if sign == "treatment_minus_control" else (cv - tv)})
    return out, {"excluded_seeds": excluded}


def load_a_series():
    path = OUT / "a_series_DA.json.gz"
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        raw = json.load(f)
    return {(k.split("|")[0], k.split("|")[1], int(k.split("|")[2])): v for k, v in raw.items()}


def analyze(cfg, a_series=None):
    rows = read_runs()
    errors = [r for r in rows if r.get("token_conservation") is not True]
    if errors:
        raise SystemExit(f"{len(errors)} runs without token conservation; analysis refused")
    by = {}
    for r in rows:
        by.setdefault((r["variant_id"], r["mechanism"]), {})[r["seed"]] = r
    comp = cfg["comparisons"]
    paired, notes = [], {}
    for v in variants(cfg):
        vid, mechs = v["variant_id"], set(v["mechanisms"])
        pairs = [(t, c) for t in comp["RQ1"]["treatments"] for c in comp["RQ1"]["controls"] if t != c]
        pairs += [tuple(p) for p in comp["RQ1"]["extra_pairs"]]
        for t, c in pairs:
            if {t, c} <= mechs:
                paired += pair_rows(by, vid, t, c, comp["RQ1"]["metrics"], "RQ1")[0]
        r3 = comp["RQ3"]
        if {r3["treatment"], r3["control"]} <= mechs:
            paired += pair_rows(by, vid, r3["treatment"], r3["control"], r3["metrics"], "RQ3")[0]
        r2 = comp["RQ2"]
        if {r2["treatment"], r2["control"]} <= mechs:
            def eligible(t, c):
                if t["fork_eligible"] and c["fork_eligible"]:
                    if t["fork_tick"] != c["fork_tick"] or t["fork_hash"] != c["fork_hash"]:
                        raise ValueError(f"{vid}: restore/hold do not share t* and prefix hash")
                    return True
                return False
            rows2, info = pair_rows(by, vid, r2["treatment"], r2["control"], r2["metrics"], "RQ2", seeds_filter=eligible)
            rows3, _ = pair_rows(by, vid, r2["treatment"], r2["control"], ["window_usdt_end"], "RQ2",
                                 sign="control_minus_treatment", seeds_filter=eligible)
            for r in rows3:
                r["metric"] = "delta_y_hold_minus_restore"
            paired += rows2 + rows3
            ts = [by[(vid, "DA")][s]["fork_tick"] for s in by[(vid, "DA")] if by[(vid, "DA")][s]["fork_eligible"]]
            notes[vid] = {"rq2_eligible_pairs": len(ts), "rq2_no_eligible_fork_seeds": info["excluded_seeds"],
                          "t_star_min": min(ts) if ts else None, "t_star_max": max(ts) if ts else None}
    # A convergence between branches (guide §6.5): first tick in the window from which A stays equal.
    if a_series:
        for vid in notes:
            ticks = []
            for s in cfg["agent_seeds"]:
                ra, ha = a_series.get((vid, "DA", s)), a_series.get((vid, "DA_hold", s))
                r = by[(vid, "DA")][s]
                if not (ra and ha and r["fork_eligible"]):
                    continue
                start, end = r["window_start"], r["window_end"]
                conv = None
                for t in range(start, end + 1):
                    if all(ra[k] == ha[k] for k in range(t, end + 1)):
                        conv = t
                        break
                ticks.append(conv)
            notes[vid]["a_converged_in_window_seeds"] = sum(x is not None for x in ticks)
            found = [x for x in ticks if x is not None]
            notes[vid]["a_converged_tick_median"] = sorted(found)[len(found) // 2] if found else None
    write_csv(OUT / "paired_differences.csv", paired)
    st = cfg["statistics"]
    groups = {}
    for p in paired:
        groups.setdefault((p["comparison"], p["variant_id"], p["treatment"], p["control"], p["metric"]), []).append(p)
    ci_rows = []
    for (comparison, vid, t, c, metric), ps in sorted(groups.items()):
        diffs = [p["signed_difference"] for p in sorted(ps, key=lambda x: x["agent_seed"])]
        base = {"comparison": comparison, "variant_id": vid, "scenario_id": vid.split(":")[1],
                "group": vid.split(":")[0], "level": vid.split(":")[2], "treatment": t, "control": c,
                "metric": metric, "difference_sign": ps[0]["difference_sign"], "n_pairs": len(diffs)}
        if len(diffs) < 2:
            ci_rows.append({**base, "mean": None, "median": None, "ci95_low": None, "ci95_high": None,
                            "ci_excludes_zero": None, "uncertainty_scope": st["uncertainty_scope"]})
            continue
        b = bootstrap_mean(diffs, seed=st["bootstrap_seed"], repetitions=st["bootstrap_repetitions"],
                           scope=st["uncertainty_scope"])
        lo, hi = b["ci95_percentile"]
        ci_rows.append({**base, "mean": b["mean"], "median": b["median"], "ci95_low": lo, "ci95_high": hi,
                        "ci_excludes_zero": (lo > 0 or hi < 0), "uncertainty_scope": st["uncertainty_scope"]})
    write_csv(OUT / "ci_summary.csv", ci_rows)
    # Per-variant, per-mechanism means for the RQ1 tables (descriptive only).
    metrics = ["g_min", "g_final", "min_usdt", "usdt_end", "lp_fee_revenue_usd", "retail_execution_cost",
               "retail_fill_rate", "retail_fill_notional_rate", "arb_cycles", "a_end"]
    summary = []
    for (vid, mech), seeds in sorted(by.items()):
        row = {"variant_id": vid, "scenario_id": vid.split(":")[1], "group": vid.split(":")[0],
               "level": vid.split(":")[2], "mechanism": mech, "n_agent_seeds": len(seeds)}
        for m in metrics:
            vals = [r[m] for r in seeds.values() if r[m] is not None]
            row[f"{m}_mean"] = sum(vals) / len(vals) if vals else None
        summary.append(row)
    write_csv(OUT / "scenario_summary.csv", summary)
    (OUT / "rq2_notes.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    print(f"analysis: {len(paired)} paired rows, {len(ci_rows)} CI rows, {len(summary)} summary rows")
    return ci_rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--lock", action="store_true")
    g.add_argument("--run", action="store_true")
    g.add_argument("--analyze", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    cfg = load_config()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.lock:
        lock = build_lock(cfg)
        if LOCK.exists():
            old = {k: v for k, v in json.loads(LOCK.read_text(encoding="utf-8")).items() if k != "locked_at_utc"}
            if old != lock:
                raise SystemExit("A different design is already locked. Use a new evaluation_id; never relock silently.")
            print("design already locked (identical)")
            return
        lock["locked_at_utc"] = datetime.now(timezone.utc).isoformat()
        LOCK.write_text(json.dumps(lock, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"locked {lock['job_count']} jobs, {len(lock['variants'])} variants, config {lock['config_hash'][:12]}")
        return
    if args.analyze:
        verify_lock(cfg)
        analyze(cfg, load_a_series())
        return
    lock = verify_lock(cfg)
    jobs = expand_jobs(cfg)
    started = time.perf_counter()
    results, a_series, failures = [], {}, []
    save = set(cfg["save_trajectories_for_seeds"])
    print(f"running {len(jobs)} jobs on {args.workers} workers", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_job, j, str(CONFIG), save): j for j in jobs}
        for k, fut in enumerate(as_completed(futures), 1):
            j = futures[fut]
            try:
                row, series = fut.result()
                results.append(row)
                if series is not None:
                    a_series[(j["variant_id"], j["mechanism"], j["seed"])] = series
            except Exception as exc:  # recorded and reported; analysis refuses incomplete pairs
                failures.append({**{k2: j[k2] for k2 in ("variant_id", "mechanism", "seed")},
                                 "error": f"{type(exc).__name__}: {exc}"})
            if k % 200 == 0 or k == len(jobs):
                print(f"  {k}/{len(jobs)} done, {time.perf_counter() - started:.0f}s", flush=True)
    results.sort(key=lambda r: (r["variant_id"], r["mechanism"], r["seed"]))
    write_csv(OUT / "runs.csv", results, ["variant_id", "group", "scenario_id", "level", "mechanism", "seed"] + SUMMARY_FIELDS)
    with gzip.open(OUT / "a_series_DA.json.gz", "wt", encoding="utf-8") as f:
        json.dump({f"{v}|{m}|{s}": a for (v, m, s), a in a_series.items()}, f)
    import numpy
    manifest = {"evaluation_id": cfg["evaluation_id"], "backend": "python", "clock_mode": "scenario_clock",
                "design_lock": {k: lock[k] for k in ("config_hash", "jobs_hash", "job_count", "locked_at_utc")},
                "runs_completed": len(results), "failures": failures,
                "elapsed_seconds": time.perf_counter() - started, "workers": args.workers,
                "python": platform.python_version(), "numpy": numpy.__version__,
                "trajectories_saved_for_seeds": sorted(save),
                "trajectory_note": "summary metrics are stored for every run; full trajectories/actions for the listed seeds. Every run is reproducible from config, seed and tape hash.",
                "created_at_utc": datetime.now(timezone.utc).isoformat()}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if failures:
        raise SystemExit(f"{len(failures)} jobs failed; see evidence/evaluation/manifest.json")
    analyze(cfg, a_series)
    print(f"evaluation done in {manifest['elapsed_seconds']:.0f}s")


if __name__ == "__main__":
    main()
