"""B16 metadata: OS-independent code_hash, legacy manifest hashes, and a preflight gas estimate that covers Sepolia."""
import hashlib
import json
import unittest
from curve_abm.deploy import (ROOT, source_code_hash, CODE_HASH_METHOD, estimate_gas, DEPLOYED_CONTRACTS, DEPLOY_BASE_GAS,
                              DEPLOY_GAS_PER_RUNTIME_BYTE, SMOKE_TX_COUNT, SMOKE_TX_GAS, ESTIMATE_MARGIN, artifact)
from curve_abm.scenario import digest

SEPOLIA = ROOT / "deployments" / "11155111" / "deployment.json"
REHEARSAL = ROOT / "deployments" / "31337" / "deployment.json"


def sources():
    return [(p.relative_to(ROOT).as_posix(), p) for p in (ROOT / "contracts").rglob("*.sol")]


def entries(items, sep="/"):
    return [{"path": rel.replace("/", sep), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for rel, p in items]


def windows_order(items):
    # pathlib.WindowsPath ordering: case-insensitive comparison of the path parts
    return sorted(items, key=lambda item: [part.casefold() for part in item[0].split("/")])


def expected_code_hash(manifest, legacy_hash):
    """Manifests that record code_hash_method use source_code_hash(); older ones (no field) used legacy_hash."""
    return source_code_hash() if "code_hash_method" in manifest else legacy_hash


class CodeHashTests(unittest.TestCase):
    def test_hash_is_independent_of_listing_order(self):
        items = sources()
        expected = digest(entries(sorted(items, key=lambda item: item[0])))
        self.assertEqual(source_code_hash(), expected)
        self.assertEqual(digest(entries(sorted(reversed(items), key=lambda item: item[0]))), expected)
        self.assertTrue(any(rel != rel.casefold() for rel, _ in items), "fixture needs mixed-case paths")

    def test_manifest_hashes_are_reproduced_from_current_sources(self):
        """A manifest with code_hash_method uses source_code_hash(); one without it predates that field
        and is checked against the convention it was written with (see source_code_hash docstring)."""
        items = windows_order(sources())
        legacy = {SEPOLIA: digest(entries(items)),                 # POSIX paths, Windows order
                  REHEARSAL: digest(entries(items, sep="\\"))}     # Windows paths, Windows order
        for path, legacy_hash in legacy.items():
            if not path.exists():
                continue
            m = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(manifest=path.parent.name):
                self.assertEqual(m["code_hash"], expected_code_hash(m, legacy_hash))
        # A fresh deployment (e.g. another member's wallet) writes code_hash_method: the current hash passes,
        # the legacy-convention hash does not.
        with self.subTest(manifest="new deployment"):
            new = {"code_hash": source_code_hash(), "code_hash_method": CODE_HASH_METHOD}
            self.assertEqual(new["code_hash"], expected_code_hash(new, legacy[SEPOLIA]))
            wrong = {"code_hash": legacy[SEPOLIA], "code_hash_method": CODE_HASH_METHOD}
            self.assertNotEqual(wrong["code_hash"], expected_code_hash(wrong, legacy[SEPOLIA]))


class PreflightGasTests(unittest.TestCase):
    @unittest.skipUnless(SEPOLIA.exists(), "no Sepolia manifest")
    def test_estimate_covers_the_measured_sepolia_run(self):
        m = json.loads(SEPOLIA.read_text(encoding="utf-8"))
        self.assertGreaterEqual(estimate_gas(), ESTIMATE_MARGIN * m["total_gas_used"])
        for name, tx in zip(DEPLOYED_CONTRACTS, m["deployment_transactions"]):
            size = len(artifact(name)["deployedBytecode"].removeprefix("0x")) // 2
            self.assertGreaterEqual(DEPLOY_BASE_GAS + DEPLOY_GAS_PER_RUNTIME_BYTE * size, tx["gas_used"], name)
        self.assertEqual(len(m["smoke_transactions"]), SMOKE_TX_COUNT)
        for tx in m["smoke_transactions"]:
            self.assertGreaterEqual(SMOKE_TX_GAS, tx["gas_used"], tx["label"])


if __name__ == "__main__":
    unittest.main()
