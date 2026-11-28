"""Historical price loader (Bitstamp USDC/USD and USDT/USD, March 2023).

Reads the cleaned model-input CSVs row by row: no resampling, no interpolation. Each row is a
close that is already *available* at its timestamp (bar close + 60 s, see the data package
README). The five real warm-up rows before the window feed the lagged observations of ticks
-5..-1. Files are verified against the package's SHA-256 manifest before use.

Profiles (declared before any evaluation run, see config/historical_bitstamp.json):
  raw              every Bitstamp close exactly as provided (primary).
  causal_median3   per token, the median of the last three *available* closes (t-2, t-1, t;
                   warm-up rows supply the first ticks). Uses no future price. Sensitivity only:
                   removes isolated one-minute prints such as USDT 1.04755 at 2023-03-13 17:08.
q is always recomputed as pc * 1e18 // pt from the two USD prices of the profile.
"""
import csv
import hashlib
import json
from pathlib import Path
from .math_int import WAD

PROFILES = ("raw", "causal_median3")


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _rows(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def verify_files(package_dir, rel_paths):
    """Check each file against provenance_manifest.json; return {path: sha256}."""
    package_dir = Path(package_dir)
    manifest = json.loads((package_dir / "provenance_manifest.json").read_text(encoding="utf-8"))
    expected = {f["path"]: f["sha256"] for f in manifest["files"]}
    out = {}
    for rel in rel_paths:
        actual = _sha256(package_dir / rel)
        if expected.get(rel) != actual:
            raise ValueError(f"{rel}: SHA-256 differs from provenance manifest")
        out[rel] = actual
    return out


def _check(rows, expect_step=60):
    prev = None
    for r in rows:
        ts = int(r["scenario_timestamp"])
        if prev is not None and ts - prev != expect_step:
            raise ValueError(f"non-consecutive scenario_timestamp at {r['timestamp_utc']}")
        prev = ts
        pc, pt, q = int(r["price_usdc_wad"]), int(r["price_usdt_wad"]), int(r["q_wad"])
        if r.get("both_prices_present") != "True" or r.get("locally_filled") != "False":
            raise ValueError(f"row {r['timestamp_utc']} is not an observed pair")
        if not (pc > 0 and pt > 0 and q == pc * WAD // pt and 10**16 <= q <= 2 * WAD):
            raise ValueError(f"invalid prices at {r['timestamp_utc']}")


def _median3(series):
    out = []
    for k in range(len(series)):
        window = sorted(series[max(0, k - 2):k + 1])
        out.append(window[len(window) // 2] if len(window) == 3 else series[k])
    return out


def load_event(package_dir, event_file, warmup_file, profile="raw"):
    """Return (prices, warmup, meta); prices/warmup are lists of (pc_wad, pt_wad, q_wad)."""
    if profile not in PROFILES:
        raise ValueError(f"unknown price profile {profile!r}")
    package_dir = Path(package_dir)
    hashes = verify_files(package_dir, [event_file, warmup_file])
    warm_rows, rows = _rows(package_dir / warmup_file), _rows(package_dir / event_file)
    _check(warm_rows)
    _check(rows)
    if int(warm_rows[-1]["scenario_timestamp"]) != -60 or int(rows[0]["scenario_timestamp"]) != 0:
        raise ValueError("warm-up must end at -60 s and the window must start at 0 s")
    allrows = warm_rows + rows
    pc = [int(r["price_usdc_wad"]) for r in allrows]
    pt = [int(r["price_usdt_wad"]) for r in allrows]
    if profile == "causal_median3":
        pc, pt = _median3(pc), _median3(pt)
    series = [(c, t, c * WAD // t) for c, t in zip(pc, pt)]
    n = len(warm_rows)
    meta = {"profile": profile, "file_sha256": hashes, "rows": len(rows), "warmup_rows": n,
            "start_utc": rows[0]["timestamp_utc"], "end_utc": rows[-1]["timestamp_utc"],
            "timestamps_utc": [r["timestamp_utc"] for r in rows]}
    return series[n:], series[:n], meta
