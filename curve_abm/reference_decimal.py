"""Independent high-precision D bisection and analytic positive quadratic root."""
from decimal import Decimal, localcontext


def stable_gross(x, y, amount, a):
    with localcontext() as ctx:
        ctx.prec = 90
        x, y, amount, a = map(Decimal, map(str, (x, y, amount, a)))
        lo, hi = Decimal(0), x+y
        for _ in range(310):
            d = (lo+hi)/2
            f = d**3/(4*x*y)+(4*a-1)*d-4*a*(x+y)
            if f > 0:
                hi = d
            else:
                lo = d
        d = (lo+hi)/2
        new_x = x+amount
        b = new_x+d/(4*a)-d
        c = d**3/(16*a*new_x)
        root = (b*b+4*c).sqrt()
        new_y = 2*c/(root+b) if b >= 0 else (root-b)/2
        return +(y-new_y)
