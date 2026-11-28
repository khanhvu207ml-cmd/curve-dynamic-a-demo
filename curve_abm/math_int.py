"""Integer arithmetic mirrored operation-for-operation in ResearchMath.sol."""
from dataclasses import dataclass

WAD = 10**18
FEE = 10**10
MAX_NORM = 10**9 * WAD


def exp_neg_wad(z: int) -> int:
    if not 0 <= z <= 80 * WAD:
        raise ValueError("exponent domain")
    if z >= 42 * WAD:
        return 0
    halves = 0
    while z > WAD // 8:
        z //= 2
        halves += 1
    term = total = WAD
    for k in range(1, 25):
        term = term * z // (WAD * k)
        total += term
    result = WAD * WAD // total
    for _ in range(halves):
        result = result * result // WAD
    return result


def get_d(x: int, y: int, a: int) -> int:
    if not (0 < x <= MAX_NORM and 0 < y <= MAX_NORM and WAD <= a <= 10000 * WAD):
        raise ValueError("math domain")
    s = x + y
    d = s
    ann = 4 * a
    for _ in range(255):
        dp = d * d // (2 * x)
        dp = dp * d // (2 * y)
        prev = d
        d = ((ann * s // WAD + 2 * dp) * d) // ((ann - WAD) * d // WAD + 3 * dp)
        if abs(d - prev) <= 1:
            return d
    raise ArithmeticError("D non-convergence")


def get_y(x_new: int, d: int, a: int) -> int:
    ann = 4 * a
    c = d * d // (2 * x_new)
    c = c * d * WAD // (2 * ann)
    b = x_new + d * WAD // ann
    y = d
    for _ in range(255):
        prev = y
        y = (y * y + c) // (2 * y + b - d)
        if abs(y - prev) <= 1:
            return y
    raise ArithmeticError("y non-convergence")


def dynamic_fee(x: int, y: int, base: int, multiplier: int) -> int:
    if multiplier <= FEE:
        return base
    balance_ratio = 4 * x * y * FEE // ((x + y) ** 2)
    denominator = (multiplier - FEE) * balance_ratio // FEE + FEE
    return multiplier * base // denominator


@dataclass(frozen=True)
class Quote:
    amount_out: int
    fee_out: int
    admin_out: int
    effective_fee: int


class Pool:
    def __init__(self, reserves=(10**12, 10**12), a=100*WAD, fee=4_000_000,
                 admin_share=0, multiplier=FEE, kind="stable", decimals=(6, 6)):
        if kind not in ("stable", "v2") or not 0 <= fee < FEE or not 0 <= admin_share <= FEE:
            raise ValueError("pool config")
        if not FEE <= multiplier <= 10*FEE or fee*multiplier//FEE >= FEE:
            raise ValueError("fee config")
        if kind == "v2" and (admin_share or multiplier != FEE):
            raise ValueError("v2 has no output/admin fee")
        if any(not 0 <= d <= 18 for d in decimals):
            raise ValueError("decimals")
        self.scales = [10**(18-d) for d in decimals]
        self.reserves = list(reserves)
        self.admin = [0, 0]
        self.surplus = [0, 0]
        self.a, self.fee, self.admin_share = a, fee, admin_share
        self.multiplier, self.kind = multiplier, kind
        get_d(*(self.reserves[i]*self.scales[i] for i in (0, 1)), a)

    def quote(self, i: int, amount: int) -> Quote:
        if i not in (0, 1) or amount <= 0:
            raise ValueError("input")
        j = 1-i
        if (self.reserves[i]+amount)*self.scales[i] > MAX_NORM:
            raise ValueError("reserve limit")
        if self.kind == "v2":
            weighted = amount * (FEE-self.fee)
            out = weighted*self.reserves[j] // (self.reserves[i]*FEE+weighted)
            if out <= 0:
                raise ValueError("zero output")
            return Quote(out, 0, 0, self.fee)
        x = self.reserves[i]*self.scales[i]
        y = self.reserves[j]*self.scales[j]
        key = (self.reserves[0], self.reserves[1], self.a)
        if getattr(self, "_d_key", None) != key:
            self._d_key = key
            self._d_cache = get_d(self.reserves[0]*self.scales[0], self.reserves[1]*self.scales[1], self.a)
        d = self._d_cache
        x_new = x + amount*self.scales[i]
        y_new = get_y(x_new, d, self.a)
        if y <= y_new+1:
            raise ValueError("zero gross")
        gross = y-y_new-1
        effective = dynamic_fee((x+x_new)//2, (y+y_new)//2, self.fee, self.multiplier)
        fee = gross*effective//FEE
        admin = fee*self.admin_share//FEE
        out = (gross-fee)//self.scales[j]
        if out <= 0 or out+admin//self.scales[j] >= self.reserves[j]:
            raise ValueError("zero output or depleted reserve")
        return Quote(out, fee//self.scales[j], admin//self.scales[j], effective)

    def swap(self, i: int, amount: int) -> Quote:
        q = self.quote(i, amount)
        self.reserves[i] += amount
        self.reserves[1-i] -= q.amount_out+q.admin_out
        self.admin[1-i] += q.admin_out
        return q
