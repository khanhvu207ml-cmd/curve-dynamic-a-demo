"""Historical hold-out evaluation on the Bitstamp March 2023 path (evaluation historical_bitstamp_march2023_v1).

  --lock     Freeze the design before any LP simulation: config hash (base identical to eval_v1),
             data SHA-256, price profiles, seeds, job list, window lock and the policy-only t*
             of each profile -> evidence/historical/design_lock.json.
  --smoke    Seed 0, raw profile, all mechanisms: prints structural checks only (conservation,
             t*, window, rejection reasons, runtime). Writes nothing to evidence.
  --run      Verify the lock, run every job in parallel, write runs.csv and analyse.
  --analyze  Recompute paired differences / CIs from runs.csv.

Paired analysis is the same code as the synthetic evaluation (scripts/run_evaluation.py).
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import copy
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
import scripts.run_evaluation as ev
from curve_abm.engine import run
from curve_abm.historical import load_event
from curve_abm.policy import Policy, PolicyConfig
from curve_abm.scenario import generate_tape, digest, units, observed_price
from curve_abm.windows import lock_window

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "historical_bitstamp.json"
OUT = ROOT / "evidence" / "historical"
LOCK = OUT / "design_lock.json"
SCENARIO = "bitstamp_mar2023"


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def variants(cfg):
    out = []
    for name, prof in cfg["price_profiles"].items():
        group = "main" if prof["role"] == "primary" else "quality"
        out.append({"variant_id": f"{group}:{SCENARIO}:{name}", "group": group, "scenario_id": SCENARIO,
                    "level": name, "profile": name, "overrides": {}, "mechanisms": cfg["mechanisms"]})
    return out


def prices_for(cfg, profile):
    d = cfg["data"]
    return load_event(ROOT / d["package_dir"], d["event_file"], d["warmup_file"], profile)


def variant_config(cfg, profile, prices, warmup):
    c = copy.deepcopy(cfg["base"])
    c.pop("warmup_price_usd", None)
    c.update(warmup_ticks=len(warmup), warmup_rounds=[list(w) for w in warmup],
             horizon_minutes=len(prices) - 1, price_profile=profile,
             dataset_id=f"{cfg['data']['dataset_id']}:{profile}")
    return c


def policy_only(c, prices):
    """DA/DW controllers on the price path alone (no pool, no agents): t* and stress episodes."""
    out = {}
    for name, k in (("DA", 1), ("DW", c["dw_confirmations"])):
        p = Policy(PolicyConfig(a0=units(c["a0"]), amin=units(c["amin"]), on=units(c["on"]), off=units(c["off"]),
                                lam=units(c["lambda"]), up_per_hour=units(c["up_per_hour"]),
                                down_per_hour=units(c["down_per_hour"]), delay=c["controller_delay_ticks"],
                                confirmations=k))
        saw, tstar, entries, exits, prev = False, None, [], [], False
        for t in range(len(prices)):
            q = observed_price(prices, t, p.config.delay, c)[2]
            if tstar is None and saw and copy.deepcopy(p).update(t, q, t - p.config.delay)["a_after"] > p.a:
                tstar = t
            e = p.update(t, q, t - p.config.delay)
            saw |= e["stress"]
            if e["stress"] and not prev:
                entries.append(t)
            if prev and not e["stress"]:
                exits.append(t)
            prev = e["stress"]
        out[name] = {"first_increase_after_stress_tick": tstar, "stress_entries": entries, "stress_exits": exits}
    return out


def build_lock(cfg):
    base_cfg = json.loads((ROOT / cfg["base_from"]["config"]).read_text(encoding="utf-8"))
    if base_cfg["base"] != cfg["base"]:
        raise SystemExit("historical base parameters differ from the locked synthetic evaluation")
    vs, jobs, per = variants(cfg), [], {}
    for v in vs:
        prices, warmup, meta = prices_for(cfg, v["profile"])
        c = variant_config(cfg, v["profile"], prices, warmup)
        pol = policy_only(c, prices)
        ts = pol["DA"]["first_increase_after_stress_tick"]
        H = c["fork_window_minutes"]
        per[v["variant_id"]] = {
            "profile": v["profile"], "window_lock": lock_window(c), "horizon_ticks": len(prices) - 1,
            "price_series_hash": digest([list(p) for p in prices]), "warmup_hash": digest(c["warmup_rounds"]),
            "policy_only": pol,
            "t_star_policy_only": ts, "t_star_utc": meta["timestamps_utc"][ts] if ts is not None else None,
            "window_end_utc": meta["timestamps_utc"][ts + H] if ts is not None and ts + H < len(prices) else None,
            "fork_status": "eligible" if ts is not None and ts + H < len(prices) else
                           ("no_eligible_fork" if ts is None else "insufficient_window")}
        jobs += [{"variant_id": v["variant_id"], "group": v["group"], "scenario_id": SCENARIO, "level": v["level"],
                  "profile": v["profile"], "overrides": {}, "mechanism": m, "seed": s}
                 for m in v["mechanisms"] for s in cfg["agent_seeds"]]
    _, _, meta = prices_for(cfg, "raw")
    return {"evaluation_id": cfg["evaluation_id"], "config_file": "config/historical_bitstamp.json",
            "config_hash": digest(cfg), "base_identical_to": cfg["base_from"], "data_file_sha256": meta["file_sha256"],
            "variants": per, "job_count": len(jobs), "jobs_hash": digest(jobs), "agent_seeds": cfg["agent_seeds"],
            "comparisons": cfg["comparisons"], "statistics": cfg["statistics"], "fork_rule": cfg["fork_rule"]}, jobs


def verify_lock(cfg):
    if not LOCK.exists():
        raise SystemExit("No design lock. Run --lock first.")
    stored = {k: v for k, v in json.loads(LOCK.read_text(encoding="utf-8")).items() if k != "locked_at_utc"}
    current, jobs = build_lock(cfg)
    if stored != current:
        changed = [k for k in current if stored.get(k) != current[k]]
        raise SystemExit(f"Design differs from the lock ({', '.join(changed)}); use a new evaluation_id.")
    return stored, jobs


def run_job(job, save_seeds, cfg_path):
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    prices, warmup, meta = prices_for(cfg, job["profile"])
    c = variant_config(cfg, job["profile"], prices, warmup)
    tape = generate_tape(c, job["seed"], prices)
    mech, branch = ("DA", "hold") if job["mechanism"] == "DA_hold" else (job["mechanism"], "restore")
    result = run(c, prices, tape, mech, job["seed"], branch=branch, window_lock=lock_window(c))
    s = result["summary"]
    row = {k: job[k] for k in ("variant_id", "group", "scenario_id", "level", "mechanism", "seed")}
    row.update({k: s.get(k) for k in ev.SUMMARY_FIELDS})
    reasons = {}
    for a in result["actions"]:
        if a.get("status") == "rejected":
            reasons[a["reason"]] = reasons.get(a["reason"], 0) + 1
    row["rejections"] = json.dumps(reasons, sort_keys=True)
    series = [h["a"] for h in result["history"]] if mech == "DA" else None
    if job["seed"] in save_seeds:
        folder = OUT / "trajectories" / ev.safe(job["variant_id"])
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(folder / f"{job['mechanism']}_{job['seed']}_trajectory.csv.gz", "wt", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["timestamp_utc"] + list(result["history"][0]))
            w.writeheader()
            for h in result["history"]:
                w.writerow({"timestamp_utc": meta["timestamps_utc"][h["tick"]], **h})
        with gzip.open(folder / f"{job['mechanism']}_{job['seed']}_actions.jsonl.gz", "wt", encoding="utf-8") as f:
            for a in result["actions"]:
                f.write(json.dumps(a, separators=(",", ":")) + "\n")
    return row, series


def use_historical_paths():
    """Point the shared analysis code at the historical config and output folder."""
    ev.OUT, ev.LOCK, ev.CONFIG, ev.variants = OUT, LOCK, CONFIG, variants


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    for flag in ("--lock", "--smoke", "--run", "--analyze"):
        g.add_argument(flag, action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    cfg = load_config()
    if args.lock:
        OUT.mkdir(parents=True, exist_ok=True)
        lock, _ = build_lock(cfg)
        if LOCK.exists():
            old = {k: v for k, v in json.loads(LOCK.read_text(encoding="utf-8")).items() if k != "locked_at_utc"}
            if old != lock:
                raise SystemExit("A different historical design is already locked; use a new evaluation_id.")
            print("design already locked (identical)")
            return
        lock["locked_at_utc"] = datetime.now(timezone.utc).isoformat()
        LOCK.write_text(json.dumps(lock, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"jobs": lock["job_count"], "config": lock["config_hash"][:12],
                          **{k: {x: v[x] for x in ("t_star_policy_only", "t_star_utc", "window_end_utc", "fork_status")}
                             for k, v in lock["variants"].items()}}, indent=1))
        return
    if args.smoke:
        # Smoke writes nothing: save=set() below, so no trajectory is written anywhere.
        jobs = [j for j in build_lock(cfg)[1] if j["seed"] == 0 and j["profile"] == "raw"]
        with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
            futs = {pool.submit(run_job, j, set(), str(CONFIG)): j for j in jobs}
            for f in as_completed(futs):
                row, _ = f.result()
                print(f"{row['mechanism']:8s} conserve={row['token_conservation']} fork_tick={row['fork_tick']} "
                      f"eligible={row['fork_eligible']} window=[{row['window_start']},{row['window_end']}] "
                      f"retail={row['retail_filled']}/{row['retail_requested']} rejections={row['rejections']} "
                      f"seconds={row['elapsed_seconds']:.0f}", flush=True)
        return
    use_historical_paths()
    if args.analyze:
        verify_lock(cfg)
        ev.analyze(cfg, ev.load_a_series())
        return
    lock, jobs = verify_lock(cfg)
    started = time.perf_counter()
    results, a_series, failures = [], {}, []
    save = set(cfg["save_trajectories_for_seeds"])
    print(f"running {len(jobs)} jobs on {args.workers} workers", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(run_job, j, save, str(CONFIG)): j for j in jobs}
        for k, f in enumerate(as_completed(futs), 1):
            j = futs[f]
            try:
                row, series = f.result()
                results.append(row)
                if series is not None:
                    a_series[(j["variant_id"], j["mechanism"], j["seed"])] = series
            except Exception as exc:
                failures.append({**{x: j[x] for x in ("variant_id", "mechanism", "seed")}, "error": f"{type(exc).__name__}: {exc}"})
            if k % 30 == 0 or k == len(jobs):
                print(f"  {k}/{len(jobs)} done, {time.perf_counter() - started:.0f}s", flush=True)
    results.sort(key=lambda r: (r["variant_id"], r["mechanism"], r["seed"]))
    fields = ["variant_id", "group", "scenario_id", "level", "mechanism", "seed"] + ev.SUMMARY_FIELDS + ["rejections"]
    ev.write_csv(OUT / "runs.csv", results, fields)
    with gzip.open(OUT / "a_series_DA.json.gz", "wt", encoding="utf-8") as f:
        json.dump({f"{v}|{m}|{s}": a for (v, m, s), a in a_series.items()}, f)
    import numpy
    manifest = {"evaluation_id": cfg["evaluation_id"], "backend": "python", "clock_mode": "scenario_clock",
                "source_type": cfg["source_type"], "dataset_id": cfg["data"]["dataset_id"],
                "design_lock": {k: lock[k] for k in ("config_hash", "jobs_hash", "job_count")} | {"locked_at_utc": json.loads(LOCK.read_text(encoding="utf-8"))["locked_at_utc"]},
                "runs_completed": len(results), "failures": failures, "elapsed_seconds": time.perf_counter() - started,
                "workers": args.workers, "python": platform.python_version(), "numpy": numpy.__version__,
                "trajectories_saved_for_seeds": sorted(save), "created_at_utc": datetime.now(timezone.utc).isoformat()}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if failures:
        raise SystemExit(f"{len(failures)} jobs failed; see evidence/historical/manifest.json")
    ev.analyze(cfg, a_series)
    print(f"historical evaluation done in {manifest['elapsed_seconds']:.0f}s")


if __name__ == "__main__":
    main()
