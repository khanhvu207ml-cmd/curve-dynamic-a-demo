"""Sepolia deployment and smoke case (B16).

  --check      Preflight only: env present, RPC reachable, chain ID 11155111, wallet is not a public
               dev key, balance covers an estimated cost. Writes deployments/11155111/preflight.json
               with status READY or BLOCKED (and the reason). Sends nothing.
  --rehearsal  Runs the exact same deployment + smoke code on a throwaway local Anvil (chain 31337)
               and writes deployments/31337/deployment.json. Needs no key and no testnet ETH.
  --deploy     Real Sepolia run. Re-runs the preflight, then deploys and executes the smoke case;
               writes deployments/11155111/deployment.json. A transaction without receipt stops the
               run with status PENDING (never resent automatically).

Secrets come from environment variables or a local `.env` (git-ignored): SEPOLIA_RPC_URL and
SEPOLIA_PRIVATE_KEY. The key and the full RPC URL are never printed or written to any file.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlparse
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web3 import Web3
from curve_abm.deploy import (Deployer, run_smoke, estimate_cost, is_dev_key, SEPOLIA_CHAIN_ID, ROOT)
from curve_abm.journal import PendingTransaction

OUT = ROOT / "deployments"


def load_env():
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("SEPOLIA_RPC_URL", "SEPOLIA_PRIVATE_KEY", "SEPOLIA_RECEIPT_TIMEOUT"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


def preflight(env):
    """Returns (report, w3, account). Never raises for missing conditions: they are BLOCKED."""
    now = datetime.now(timezone.utc).isoformat()
    report = {"network": "sepolia", "expected_chain_id": SEPOLIA_CHAIN_ID, "checked_at_utc": now,
              "status": "BLOCKED", "checks": {}}
    rpc, key = env.get("SEPOLIA_RPC_URL"), env.get("SEPOLIA_PRIVATE_KEY")
    report["checks"]["env_rpc_url"] = bool(rpc)
    report["checks"]["env_private_key"] = bool(key)
    if not rpc or not key:
        report["reason"] = "SEPOLIA_RPC_URL and/or SEPOLIA_PRIVATE_KEY not set (see .env.example)"
        return report, None, None
    report["rpc_host"] = urlparse(rpc).hostname  # host only; the path may contain an API key
    w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 30}))
    try:
        chain_id = w3.eth.chain_id
    except Exception as exc:  # network errors are environment conditions, not code failures
        report["reason"] = f"RPC not reachable: {type(exc).__name__}"
        return report, None, None
    report["checks"]["chain_id"] = chain_id
    if chain_id != SEPOLIA_CHAIN_ID:
        report["reason"] = f"RPC is chain {chain_id}, not Sepolia {SEPOLIA_CHAIN_ID}"
        return report, None, None
    try:
        account = w3.eth.account.from_key(key)
    except Exception:
        report["reason"] = "SEPOLIA_PRIVATE_KEY is not a valid private key"
        return report, None, None
    report["deployer_address"] = account.address
    if is_dev_key(account.address):
        report["reason"] = "refusing a public Anvil/Hardhat development key on a public network"
        return report, None, None
    balance = w3.eth.get_balance(account.address)
    gas, cost = estimate_cost(w3)
    report["checks"].update(balance_wei=balance, estimated_gas=gas, estimated_cost_wei=cost,
                            balance_covers_estimate=balance >= cost)
    report["balance_eth"] = str(Web3.from_wei(balance, "ether"))
    report["estimated_cost_eth"] = str(Web3.from_wei(cost, "ether"))
    if balance < cost:
        report["reason"] = "insufficient Sepolia ETH for the estimated cost; use a faucet or the course-provided source"
        return report, None, None
    report["status"] = "READY"
    return report, w3, account


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--rehearsal", action="store_true")
    mode.add_argument("--deploy", action="store_true")
    args = ap.parse_args()

    if args.rehearsal:
        from curve_abm.evm import LocalChain
        with LocalChain() as chain:
            dep = Deployer(chain.w3, chain.accounts[0], receipt_timeout=30)
            manifest = run_smoke(dep, "anvil-rehearsal")
        manifest["note"] = "local rehearsal of the Sepolia script; addresses and hashes exist only on a throwaway Anvil node"
        write(OUT / "31337" / "deployment.json", manifest)
        print(f"rehearsal PASS: {len(manifest['deployment_transactions'])} deployments, "
              f"{len(manifest['smoke_transactions'])} smoke tx, gas {manifest['total_gas_used']:,}")
        return 0

    env = load_env()
    report, w3, account = preflight(env)
    write(OUT / str(SEPOLIA_CHAIN_ID) / "preflight.json", report)
    print(f"preflight {report['status']}" + (f": {report['reason']}" if report.get("reason") else ""))
    if args.check or report["status"] != "READY":
        return 0 if report["status"] == "READY" else 2

    timeout = int(env.get("SEPOLIA_RECEIPT_TIMEOUT", "300"))
    dep = Deployer(w3, account, receipt_timeout=timeout)
    try:
        manifest = run_smoke(dep, "sepolia")
    except PendingTransaction as exc:
        write(OUT / str(SEPOLIA_CHAIN_ID) / "deployment_incomplete.json",
              {"status": "PENDING", "pending_transaction": exc.entry["transaction_hash"],
               "journal": dep.journal.entries,
               "next_step": "check the hash on the explorer; do not resend blindly. Re-run --deploy for a fresh, complete deployment"})
        print(f"STOPPED: {exc}")
        return 3
    except Exception as exc:
        write(OUT / str(SEPOLIA_CHAIN_ID) / "deployment_incomplete.json",
              {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}", "journal": dep.journal.entries})
        raise
    manifest["deployed_at_utc"] = datetime.now(timezone.utc).isoformat()
    write(OUT / str(SEPOLIA_CHAIN_ID) / "deployment.json", manifest)
    print("Sepolia smoke PASS. Explorer links are in deployment.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
