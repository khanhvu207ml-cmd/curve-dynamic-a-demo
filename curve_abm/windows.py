"""Evaluation window lock (case E12).

H and the endpoint rule are frozen in a hashed lock before any evaluation run. Both branches
of a pair use the same [t*, t*+H] window; there is deliberately no way to pass a per-branch
endpoint (e.g. each branch's own trough). Changing the window means a new lock, hence a new
run/config, never a silent edit.
"""
from .scenario import digest

ENDPOINT_RULE = "t_star_plus_H"
WINDOW_METRICS = ("window_g_min", "window_g_end", "window_usdt_end")


def window_spec(config):
    h = config["fork_window_minutes"]
    if not isinstance(h, int) or h <= 0:
        raise ValueError("fork_window_minutes must be a positive integer")
    if config["tick_seconds"] != 60:
        raise ValueError("window is declared in minutes; tick_seconds must be 60")
    return {"fork_window_minutes": h, "tick_seconds": config["tick_seconds"],
            "endpoint_rule": ENDPOINT_RULE, "metrics": list(WINDOW_METRICS)}


def lock_window(config):
    spec = window_spec(config)
    return {**spec, "window_hash": digest(spec)}


def verify_lock(config, lock):
    spec = window_spec(config)
    stored = {k: v for k, v in lock.items() if k != "window_hash"}
    if digest(stored) != lock.get("window_hash"):
        raise ValueError("window lock was edited after locking")
    if spec != stored:
        raise ValueError("evaluation window differs from the locked window; create a new lock/run")
    return lock["window_hash"]


def paired_window(restore, hold, lock):
    """Common window for a restore/hold pair, from the lock only."""
    if restore["fork_tick"] is None or hold["fork_tick"] is None:
        raise ValueError("no_eligible_fork")
    if restore["fork_tick"] != hold["fork_tick"] or restore["fork_hash"] != hold["fork_hash"]:
        raise ValueError("branches do not share t* and the pre-intervention state")
    for s in (restore, hold):
        if s.get("window_hash") != lock["window_hash"]:
            raise ValueError("summary was not produced under this window lock")
    start = restore["fork_tick"]
    end = start + lock["fork_window_minutes"]
    for s in (restore, hold):
        if (s["window_start"], s["window_end"]) != (start, end):
            raise ValueError("branch window does not match the locked rule")
    return start, end
