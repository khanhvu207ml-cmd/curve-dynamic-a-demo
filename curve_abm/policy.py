from dataclasses import dataclass, asdict
from .math_int import WAD, exp_neg_wad


@dataclass
class PolicyConfig:
    a0: int = 100*WAD
    amin: int = 5*WAD
    on: int = 20*10**15
    off: int = 5*10**15
    lam: int = 40*WAD
    up_per_hour: int = 50*WAD
    down_per_hour: int = 100*WAD
    tick_seconds: int = 60
    delay: int = 1
    confirmations: int = 1
    guard: bool = False


class Policy:
    def __init__(self, config=None):
        self.config = config or PolicyConfig()
        c = self.config
        if not (WAD <= c.amin <= c.a0 <= 10000*WAD and 0 < c.off < c.on < WAD
                and 0 <= c.lam <= 80*WAD and c.confirmations >= 1 and c.delay >= 0
                and c.tick_seconds > 0 and c.up_per_hour > 0 and c.down_per_hour > 0):
            raise ValueError("policy config")
        self.a = c.a0
        self.stress = False
        self.count = 0
        self.last_tick = -1
        self.observed_round = -1

    def update(self, tick, q, observed_round=None):
        c = self.config
        if tick != self.last_tick+1:
            raise ValueError("tick must be consecutive, unique")
        if not 10**16 <= q <= 2*WAD:
            raise ValueError("q domain")
        previous_a = self.a
        self.last_tick = tick
        self.observed_round = tick-c.delay if observed_round is None else observed_round
        e = abs(q-WAD)
        if not self.stress:
            self.count = 0
            if e > c.on:
                self.stress = True
        elif e <= c.off:
            self.count += 1
            if self.count >= c.confirmations:
                self.stress = False
                self.count = 0
        else:
            self.count = 0
        stress_a = max(c.amin, c.a0*exp_neg_wad(c.lam*max(e-c.off, 0)//WAD)//WAD)
        target = stress_a if self.stress else c.a0
        if target < self.a:
            self.a = max(target, self.a-c.down_per_hour*c.tick_seconds//3600)
        elif target > self.a and not self.stress and (not c.guard or e <= c.off):
            self.a = min(target, self.a+c.up_per_hour*c.tick_seconds//3600)
        return {"tick": tick, "observed_round": self.observed_round, "q_observed": q,
                "e": e, "stress": self.stress, "count": self.count,
                "a_before": previous_a, "a_target": target, "a_after": self.a}

    def state(self):
        return {"a": self.a, "stress": self.stress, "count": self.count,
                "last_tick": self.last_tick, "observed_round": self.observed_round}
