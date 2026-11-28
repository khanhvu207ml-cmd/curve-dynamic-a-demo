"""Deployment + functional smoke case (B16), shared by the Sepolia run and the local rehearsal.

The same code path deploys tokens, pool, clock, oracle and controller, initialises liquidity,
publishes rounds, updates A and swaps in both directions, then reads receipts and state back.
Secrets: the private key is only held in memory by eth_account; it is never logged or written.
"""
import hashlib
import json
from pathlib import Path
from web3 import Web3
from web3.exceptions import TimeExhausted
from .journal import TxJournal, PendingTransaction, CONFIRMED
from .math_int import Pool, WAD, FEE
from .policy import Policy, PolicyConfig
from .scenario import digest

ROOT = Path(__file__).resolve().parents[1]
SEPOLIA_CHAIN_ID = 11155111
EXPLORER = {SEPOLIA_CHAIN_ID: "https://sepolia.etherscan.io"}
# Public Anvil/Hardhat development keys must never be used on a public network.
_DEV_MNEMONIC = "test test test test test test test test test test test junk"

# Smoke-case sizes (raw units, 6 decimals). Small on purpose: functional proof, not research.
SUPPLY = 10_000_000 * 10**6
LIQUIDITY = 1_000_000 * 10**6
SWAP_IN = 10_000 * 10**6
GAS_HEADROOM_NUM, GAS_HEADROOM_DEN = 12, 10


def is_dev_key(address):
    acct = Web3().eth.account
    acct.enable_unaudited_hdwallet_features()
    dev = {acct.from_mnemonic(_DEV_MNEMONIC, account_path=f"m/44'/60'/0'/0/{i}").address for i in range(32)}
    return address in dev


def artifact(name):
    return json.loads((ROOT / "build" / f"{name}.json").read_text(encoding="utf-8"))


CODE_HASH_METHOD = ("sha256 of the canonical JSON list [{path, sha256}] over contracts/**/*.sol; path is the POSIX "
                    "path relative to the repo root and the list is sorted by that path string (same on every OS)")


def source_code_hash(root=ROOT):
    """OS-independent hash of the Solidity sources (see CODE_HASH_METHOD).

    Manifests written before this function existed used other conventions: the Sepolia run of 2026-11-27
    (code_hash 671179f7...) hashed POSIX paths in Windows path order (case-insensitive, so
    contracts/interfaces/ sorts before contracts/MockStablecoin.sol); the Anvil rehearsal in
    deployments/31337 (9c7c26e4...) hashed Windows paths in Windows order. tests/test_deploy_metadata.py
    reproduces both from the current sources."""
    files = sorted(((p.relative_to(root).as_posix(), p) for p in (root / "contracts").rglob("*.sol")),
                   key=lambda item: item[0])
    return digest([{"path": rel, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for rel, p in files])


def smoke_config():
    cfg = PolicyConfig(confirmations=1, delay=1)
    return {"a0": cfg.a0, "amin": cfg.amin, "on": cfg.on, "off": cfg.off, "lambda": cfg.lam,
            "up_per_hour": cfg.up_per_hour, "down_per_hour": cfg.down_per_hour, "delay": cfg.delay,
            "confirmations": 1, "start_tick": 1, "guard": False, "hold_ticks": 0,
            "base_fee_raw": 4_000_000, "admin_share_raw": 0, "offpeg_multiplier_raw": FEE,
            "tick_seconds": 60, "supply_raw": SUPPLY, "liquidity_raw": LIQUIDITY, "swap_in_raw": SWAP_IN,
            "rounds": [["1", "1"], ["0.9", "1"]]}


class Deployer:
    def __init__(self, w3, account, receipt_timeout=300, log=print):
        self.w3, self.account, self.timeout, self.log = w3, account, receipt_timeout, log
        self.chain_id = w3.eth.chain_id
        self.journal = TxJournal()
        self.nonce = w3.eth.get_transaction_count(account.address, "pending")

    def _fees(self):
        block = self.w3.eth.get_block("latest")
        base = block.get("baseFeePerGas")
        if base is None:
            return {"gasPrice": self.w3.eth.gas_price}
        tip = self.w3.eth.max_priority_fee
        return {"maxFeePerGas": 2 * base + tip, "maxPriorityFeePerGas": tip}

    def send(self, fn, label):
        tx = {"from": self.account.address, "nonce": self.nonce, "chainId": self.chain_id, **self._fees()}
        tx = fn.build_transaction(tx)  # web3 estimates gas here; a revert surfaces before sending
        tx["gas"] = tx["gas"] * GAS_HEADROOM_NUM // GAS_HEADROOM_DEN
        signed = self.account.sign_transaction(tx)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        self.nonce += 1
        entry = self.journal.submit(tx_hash.to_0x_hex(), self.account.address, label=label)
        self.log(f"  sent {label}: {entry['transaction_hash']}")
        try:
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=self.timeout, poll_latency=1)
        except TimeExhausted:
            raise PendingTransaction(entry) from None  # B12: stop, never resend automatically
        self.journal.settle(entry, receipt)
        entry.update(gas_limit=tx["gas"], contract_address=receipt["contractAddress"])
        if entry["status"] != CONFIRMED:
            raise RuntimeError(f"{label} failed on chain (status 0): {entry['transaction_hash']}")
        return receipt, entry

    def deploy(self, name, *args):
        a = artifact(name)
        factory = self.w3.eth.contract(abi=a["abi"], bytecode=a["bytecode"])
        receipt, entry = self.send(factory.constructor(*args), f"deploy:{name}")
        address = receipt["contractAddress"]
        code = self.w3.eth.get_code(address)
        if not code:
            raise RuntimeError(f"eth_getCode empty for {name} at {address}")
        # Runtime code embeds immutables (admin, token addresses...), so compare length, not bytes.
        if len(code) != (len(a["deployedBytecode"].removeprefix("0x")) // 2):
            raise RuntimeError(f"runtime bytecode length of {name} differs from build artifact")
        entry["contract"] = name
        return self.w3.eth.contract(address=address, abi=a["abi"])


# Preflight gas model, calibrated on the Sepolia smoke run of 2026-11-27 (deployments/11155111/deployment.json).
# Sepolia runs Glamsterdam since 2026-10-06 13:53:36 UTC: EIP-8037 raises the code deposit from 200 to 1,530 gas
# per byte and a new storage slot to 97,920 state gas; EIP-8038 reprices state access. Measured there:
# deployments 1,431-1,812 gas per runtime byte (constructor writes included), smoke transactions up to 574,266 gas,
# 31,400,309 gas in total (5,610,845 on the Anvil 1.7.1 rehearsal). Each coefficient is above every measured
# transaction; ESTIMATE_MARGIN covers later schedule changes. The old model (220 gas/byte) gave 7.2M.
DEPLOYED_CONTRACTS = ("MockStablecoin", "MockStablecoin", "ResearchPool", "ScenarioClock", "ScenarioOracle",
                      "DynamicAController")
DEPLOY_BASE_GAS = 300_000
DEPLOY_GAS_PER_RUNTIME_BYTE = 2_000
SMOKE_TX_COUNT = 13
SMOKE_TX_GAS = 650_000
ESTIMATE_MARGIN = 1.25


def estimate_gas():
    """Upper bound of the gas for the whole deployment + smoke case on Sepolia (no network access)."""
    gas = sum(DEPLOY_BASE_GAS + DEPLOY_GAS_PER_RUNTIME_BYTE * (len(artifact(n)["deployedBytecode"].removeprefix("0x")) // 2)
              for n in DEPLOYED_CONTRACTS)
    gas += SMOKE_TX_COUNT * SMOKE_TX_GAS
    return int(gas * ESTIMATE_MARGIN)


def estimate_cost(w3):
    """(gas, wei) upper bound used only by the preflight check; price = 2 x base fee + priority fee."""
    gas = estimate_gas()
    block = w3.eth.get_block("latest")
    price = 2 * block.get("baseFeePerGas", w3.eth.gas_price) + w3.eth.max_priority_fee
    return gas, gas * price


def run_smoke(dep, network_label):
    """Deploy and exercise the system; returns the deployment manifest (no secrets)."""
    c = smoke_config()
    me = dep.account.address
    units = lambda s: int(__import__("decimal").Decimal(s) * WAD)
    dep.log("Deploying contracts")
    usdc = dep.deploy("MockStablecoin", "Mock USDC", "mUSDC", 6, SUPPLY, me)
    usdt = dep.deploy("MockStablecoin", "Mock USDT", "mUSDT", 6, SUPPLY, me)
    tokens = [usdc, usdt]
    pool = dep.deploy("ResearchPool", [usdc.address, usdt.address], c["a0"], c["base_fee_raw"],
                      c["admin_share_raw"], c["offpeg_multiplier_raw"], False)
    clock = dep.deploy("ScenarioClock", me, c["tick_seconds"])
    oracle = dep.deploy("ScenarioOracle", me, clock.address)
    controller = dep.deploy("DynamicAController", pool.address, oracle.address, clock.address, me,
        (c["a0"], c["amin"], c["on"], c["off"], c["lambda"], c["up_per_hour"], c["down_per_hour"],
         c["delay"], c["confirmations"], c["start_tick"], c["guard"], c["hold_ticks"]))
    deployment_tx = [e for e in dep.journal.entries]
    dep.log("Setup and smoke transactions")
    dep.send(pool.functions.setController(controller.address), "setController")
    for t, name in ((usdc, "USDC"), (usdt, "USDT")):
        dep.send(t.functions.approve(pool.address, 2**256 - 1), f"approve:{name}")
    dep.send(pool.functions.initializeLiquidity(LIQUIDITY, LIQUIDITY), "initializeLiquidity")
    py_pool = Pool((LIQUIDITY, LIQUIDITY), a=c["a0"], fee=c["base_fee_raw"])
    py_policy = Policy(PolicyConfig(confirmations=1, delay=1))
    py_policy.last_tick = 0  # tick 0 only carries round 0; first policy tick is 1 (startTick)
    # Round 0 at peg, then tick 1 publishes a 10% USDC depeg; controller reads round 0 (delay 1).
    r0 = [units(x) for x in c["rounds"][0]]
    r1 = [units(x) for x in c["rounds"][1]]
    dep.send(oracle.functions.publishRound(*r0), "publishRound:0")
    dep.send(clock.functions.advance(), "advance:1")
    dep.send(oracle.functions.publishRound(*r1), "publishRound:1")
    receipt, _ = dep.send(controller.functions.updatePolicy(1), "updatePolicy:1")
    ev = controller.events.PolicyUpdated().process_receipt(receipt, errors=__import__("web3").logs.DISCARD)[0]["args"]
    want = py_policy.update(1, r0[0] * WAD // r0[1], 0)
    assert [ev["observedRound"], ev["aTarget"], ev["aAfter"], ev["stress"], ev["count"]] == \
        [0, want["a_target"], want["a_after"], want["stress"], want["count"]], "policy differs from Python"
    # Second policy tick observes the depeg round: stress, A must fall by the rate cap.
    dep.send(clock.functions.advance(), "advance:2")
    dep.send(oracle.functions.publishRound(*r1), "publishRound:2")
    a_before = pool.functions.aWad().call()
    receipt, _ = dep.send(controller.functions.updatePolicy(2), "updatePolicy:2")
    ev2 = controller.events.PolicyUpdated().process_receipt(receipt, errors=__import__("web3").logs.DISCARD)[0]["args"]
    want2 = py_policy.update(2, r1[0] * WAD // r1[1], 1)
    assert ev2["stress"] and ev2["aAfter"] == want2["a_after"] < a_before, "A was not lowered on chain"
    py_pool.a = want2["a_after"]
    swaps = []
    for i in (0, 1):
        quote = pool.functions.quoteExactIn(i, SWAP_IN).call()
        assert quote[0] == py_pool.quote(i, SWAP_IN).amount_out, "quote differs from Python integer model"
        before = [t.functions.balanceOf(me).call() for t in tokens]
        deadline = dep.w3.eth.get_block("latest")["timestamp"] + 1800
        receipt, entry = dep.send(pool.functions.swapExactIn(i, SWAP_IN, quote[0], deadline, me), f"swap:{i}->{1-i}")
        sw = pool.events.Swap().process_receipt(receipt, errors=__import__("web3").logs.DISCARD)[0]["args"]
        after = [t.functions.balanceOf(me).call() for t in tokens]
        assert after[i] == before[i] - SWAP_IN and after[1 - i] == before[1 - i] + quote[0] == before[1 - i] + sw["amountOutRaw"]
        py_pool.swap(i, SWAP_IN)
        state = pool.functions.getPoolState().call()
        assert state == [py_pool.reserves, py_pool.admin, [0, 0], py_pool.a], "pool state differs from Python"
        dep.journal.record_fill(entry, {"token_in": i, "amount_in_raw": SWAP_IN, "amount_out_raw": sw["amountOutRaw"]})
        swaps.append({"token_in": i, "amount_in_raw": SWAP_IN, "amount_out_raw": sw["amountOutRaw"],
                      "a_wad": sw["aWad"], "transaction_hash": entry["transaction_hash"]})
    dep.journal.assert_no_pending()
    final = pool.functions.getPoolState().call()
    for j, t in enumerate(tokens):
        assert t.functions.balanceOf(pool.address).call() == final[0][j] + final[1][j]
    contracts = {"MockUSDC": usdc, "MockUSDT": usdt, "ResearchPool": pool, "ScenarioClock": clock,
                 "ScenarioOracle": oracle, "DynamicAController": controller}
    explorer = EXPLORER.get(dep.chain_id)
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    tx_view = lambda e: {k: e.get(k) for k in ("label", "transaction_hash", "status", "block_number", "gas_used",
        "gas_limit", "effective_gas_price", "contract_address")} | ({"explorer": f"{explorer}/tx/{e['transaction_hash']}"} if explorer else {})
    manifest = {
        "network": network_label, "chain_id": dep.chain_id,
        "git_commit": "not a git repository; see code_hash",
        "code_hash": source_code_hash(),
        "code_hash_method": CODE_HASH_METHOD,
        "compiler_version": json.loads((ROOT / "build/compiler.json").read_text(encoding="utf-8"))["version"],
        "compiler_settings": json.loads((ROOT / "build/compiler.json").read_text(encoding="utf-8"))["settings"],
        "dependency_versions": {n.removeprefix("node_modules/"): lock[n]["version"] for n in
            ("node_modules/@openzeppelin/contracts", "node_modules/solc", "node_modules/@foundry-rs/anvil")},
        "clock_mode": "scenario_clock",
        "clock_note": "ScenarioClock is a mock economic clock advanced by the runner; it is not block.timestamp and proves no real-time ramp",
        "deployer_address": me,
        "roles_note": "one test wallet holds all roles here (admin, runner, publisher, keeper, trader); role separation is tested on Anvil (B08)",
        "contracts": {n: {"address": x.address} | ({"explorer": f"{explorer}/address/{x.address}"} if explorer else {})
                      for n, x in contracts.items()},
        "runtime_bytecode_hashes": {n: "0x" + Web3.keccak(dep.w3.eth.get_code(x.address)).hex().removeprefix("0x")
                                    for n, x in contracts.items()},
        "config": {k: (str(v) if isinstance(v, int) and v > 2**53 else v) for k, v in c.items()},
        "config_hash": digest({k: str(v) for k, v in c.items()}),
        "deployment_transactions": [tx_view(e) for e in deployment_tx],
        "smoke_transactions": [tx_view(e) for e in dep.journal.entries[len(deployment_tx):]],
        "smoke_results": {"policy_tick_1": {"stress": ev["stress"], "a_after_wad": str(ev["aAfter"])},
            "policy_tick_2": {"stress": ev2["stress"], "a_before_wad": str(a_before), "a_after_wad": str(ev2["aAfter"])},
            "swaps": swaps, "final_pool_state": {"lp_reserves_raw": final[0], "admin_raw": final[1],
                "surplus_raw": final[2], "a_wad": str(final[3])},
            "python_parity": "policy events, quotes and pool state equal the Python integer model"},
        "total_gas_used": sum(e.get("gas_used") or 0 for e in dep.journal.entries),
        "source_verification": "not verified on an explorer; ABI, source, build settings and runtime bytecode hashes are provided for comparison",
    }
    return manifest
