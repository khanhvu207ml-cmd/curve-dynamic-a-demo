import copy
from decimal import Decimal,localcontext
import random
import unittest
from curve_abm.math_int import Pool,WAD,FEE,get_d,dynamic_fee,exp_neg_wad
from curve_abm.reference_decimal import stable_gross
from curve_abm.policy import Policy,PolicyConfig


class MathTests(unittest.TestCase):
    def test_v2_published_fixtures(self):
        self.assertEqual(Pool((1000*10**6,1000*10**6),kind="v2",fee=0).quote(0,100*10**6).amount_out,90_909_090)
        self.assertEqual(Pool(kind="v2",fee=30_000_000).quote(0,10000*10**6).amount_out,9_871_580_343)

    def test_stable_quote_independent_analytic_reference(self):
        rng=random.Random(662)
        for _ in range(100):
            x,y=[rng.randint(10_000,4_000_000) for _ in range(2)]
            amount=rng.randint(10,50000)
            a=rng.choice((1,5,50,100,500,10000))
            for decimals in ((6,6),(6,18),(18,6)):
                p=Pool((x*10**decimals[0],y*10**decimals[1]),a=a*WAD,fee=0,decimals=decimals)
                q=p.quote(0,amount*10**decimals[0])
                expected=stable_gross(x,y,amount,a)
                actual=Decimal(q.amount_out)/Decimal(10**decimals[1])
                # 2 raw output units plus tiny normalized solver error.
                tolerance=Decimal(2)/Decimal(10**decimals[1])+Decimal('0.0000000000001')
                self.assertLessEqual(abs(actual-expected),tolerance)

    def test_balanced_D_and_imbalanced_residual(self):
        for a in (1,5,100,200,500,10000):
            self.assertEqual(get_d(10**24,10**24,a*WAD),2*10**24)
        x,y,a=10**24,3*10**23,100
        d=get_d(x,y,a*WAD)
        with localcontext() as c:
            c.prec=80
            residual=Decimal(d)**3/(4*Decimal(x)*y)+(4*a-1)*Decimal(d)-4*a*(x+y)
            self.assertLess(abs(residual),Decimal(1000))

    def test_round_trip_never_creates_free_tokens(self):
        for fee in (0,4_000_000):
            p=Pool(fee=fee)
            original=10000*10**6
            out=p.swap(0,original).amount_out
            back=p.swap(1,out).amount_out
            self.assertLessEqual(back,original)

    def test_admin_ledger_and_both_directions(self):
        p=Pool(admin_share=FEE//2,multiplier=5*FEE)
        p0=Pool(admin_share=0,multiplier=5*FEE)
        self.assertEqual(p.quote(0,300000*10**6).amount_out,p0.quote(0,300000*10**6).amount_out)
        physical=list(p.reserves)
        for i,u in [(0,300000*10**6),(1,150000*10**6),(0,990*10**6)]:
            quote=p.swap(i,u)
            physical[i]+=u
            physical[1-i]-=quote.amount_out
            self.assertEqual(physical,[p.reserves[k]+p.admin[k] for k in (0,1)])
            self.assertGreaterEqual(quote.fee_out,quote.admin_out)
        self.assertGreater(sum(p.admin),0)

    def test_dynamic_fee_balanced_and_offpeg(self):
        fee=4_000_000
        self.assertEqual(dynamic_fee(100,100,fee,5*FEE),fee)
        self.assertEqual(dynamic_fee(100,1,fee,FEE//2),fee)
        values=[dynamic_fee(x,100,fee,5*FEE) for x in (100,200,1000,10000)]
        self.assertEqual(values,sorted(values))
        self.assertLessEqual(max(values),5*fee)

    def test_exp_against_decimal_domain(self):
        max_error=Decimal(0)
        with localcontext() as c:
            c.prec=80
            for k in range(801):
                z=k*WAD//10
                exact=(-Decimal(z)/WAD).exp()*WAD
                error=abs(Decimal(exp_neg_wad(z))-exact)
                max_error=max(max_error,error)
                self.assertLessEqual(error,Decimal(256))

    def test_domain_and_zero_output_rejection(self):
        self.assertEqual(1_000_000*10**12,WAD)
        self.assertEqual(WAD//10**12,1_000_000)
        with self.assertRaises(ValueError):
            get_d(0,10**24,100*WAD)
        for amount in (0,-1):
            with self.assertRaises(ValueError):
                Pool().quote(0,amount)
        with self.assertRaises(ValueError):
            Pool().quote(2,10**6)
        with self.assertRaises(ValueError):
            Pool().quote(0,10**18)
        with self.assertRaises(ValueError):
            Pool(decimals=(19,6))


class PolicyTests(unittest.TestCase):
    def test_rate_caps_and_A_bounds_independently(self):
        p=Policy()
        before=p.a
        p.update(0,9*WAD//10)
        self.assertEqual(before-p.a,100*WAD*60//3600)
        for t in range(1,100):
            p.update(t,9*WAD//10)
        self.assertEqual(p.a,5*WAD)
        p.update(100,WAD)
        self.assertEqual(p.a,5*WAD+50*WAD*60//3600)
        for t in range(101,240):
            p.update(t,WAD)
        self.assertEqual(p.a,100*WAD)

    def test_on_boundary_is_strict(self):
        p=Policy()
        p.update(0,WAD-p.config.on)
        self.assertFalse(p.stress)
        p.update(1,WAD-p.config.on-1)
        self.assertTrue(p.stress)

    def test_off_boundary_counts_and_K31_means_30_intervals(self):
        p=Policy(PolicyConfig(confirmations=31))
        p.update(0,9*WAD//10)
        for tick in range(1,31):
            p.update(tick,WAD-p.config.off)
            self.assertTrue(p.stress)
        p.update(31,WAD-p.config.off)
        self.assertFalse(p.stress)

    def test_counter_reset_and_no_increase_during_stress(self):
        p=Policy(PolicyConfig(confirmations=3))
        for t in range(60):
            p.update(t,9*WAD//10)
        a=p.a
        p.update(60,WAD)
        self.assertEqual(p.count,1)
        self.assertEqual(p.a,a)
        p.update(61,WAD-p.config.off-1)
        self.assertEqual(p.count,0)

    def test_unique_sequential_ticks(self):
        p=Policy()
        p.update(0,WAD)
        for tick in (0,2):
            with self.assertRaises(ValueError):
                p.update(tick,WAD)

    def test_hysteresis_guard_changes_only_increase_condition(self):
        base=Policy()
        for t in range(60):
            base.update(t,9*WAD//10)
        guarded=copy.deepcopy(base)
        guarded.config.guard=True
        base.update(60,WAD)
        guarded.update(60,WAD)
        a=base.a
        base.update(61,99*WAD//100)
        guarded.update(61,99*WAD//100)
        self.assertGreater(base.a,a)
        self.assertEqual(guarded.a,a)


if __name__=="__main__":
    unittest.main()
