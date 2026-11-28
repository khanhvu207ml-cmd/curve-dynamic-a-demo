"""Transaction journal (case B12): an executed fill exists only for a confirmed receipt.

Transaction status (PENDING/FAILED/CONFIRMED) is kept separate from test status
(PASS/FAIL/BLOCKED/NOT_RUN). A FAILED transaction can be the expected result of a passing
revert test. PENDING stops the run: T1 neither counts it as a fill nor resends it; automatic
retry/reconciliation is B21 (T2).
"""

PENDING, FAILED, CONFIRMED = "PENDING", "FAILED", "CONFIRMED"


class PendingTransaction(RuntimeError):
    """Raised when a submitted transaction has no receipt; the run must stop."""
    def __init__(self, entry):
        super().__init__(f"transaction {entry['transaction_hash']} has no receipt; run halted, not resent")
        self.entry = entry


def classify(receipt):
    if receipt is None:
        return PENDING
    status = receipt["status"]
    if status == 1:
        return CONFIRMED
    if status == 0:
        return FAILED
    raise ValueError(f"unknown receipt status {status!r}")


class TxJournal:
    def __init__(self):
        self.entries = []
        self.fills = []

    def submit(self, transaction_hash, sender, event_id=None, label=None):
        entry = {"seq": len(self.entries), "event_id": event_id, "label": label,
                 "transaction_hash": transaction_hash, "from": sender, "status": PENDING}
        self.entries.append(entry)
        return entry

    def settle(self, entry, receipt):
        if entry["status"] != PENDING:
            raise ValueError("entry already settled")
        entry["status"] = classify(receipt)
        if receipt is not None:
            entry.update(block_number=receipt["blockNumber"], gas_used=receipt["gasUsed"],
                         effective_gas_price=receipt.get("effectiveGasPrice"))
        return entry

    def record_fill(self, entry, fill):
        """Only CONFIRMED transactions may become executed fills."""
        if entry["status"] != CONFIRMED:
            raise ValueError(f"no executed fill from a {entry['status']} transaction")
        self.fills.append({**fill, "transaction_hash": entry["transaction_hash"], "seq": entry["seq"]})

    def pending(self):
        return [e for e in self.entries if e["status"] == PENDING]

    def assert_no_pending(self):
        open_entries = self.pending()
        if open_entries:
            raise PendingTransaction(open_entries[0])
