import copy
import json
from pathlib import Path
import unittest
from curve_abm.scenario import prices_from_config,generate_tape,digest,observed_price
from curve_abm.engine import run


def small_config():
    c=json.loads((Path(__file__).resolve().parents[1]/"config/pilot.json").read_text(encoding='utf-8'))
    c.update(horizon_minutes=90,anchors=[[0,"1","1"],[5,"1","1"],[15,"0.91","1.01"],
        [65,"0.91","1.01"],[70,"1","1"],[75,"1","1"],[80,"0.94","1.005"],[90,"1","1"]],
        fork_window_minutes=15,retail_count=3,arbitrage_count=1)
    return c


class EngineTests(unittest.TestCase):
    def test_missing_warmup_is_an_error_not_current_price_fallback(self):
        c=small_config()
        p=prices_from_config(c)
        self.assertEqual(observed_price(p,0,1,c),(10**18,10**18,10**18))
        c['warmup_ticks']=0
        with self.assertRaisesRegex(ValueError,'missing explicit warm-up'):
            observed_price(p,0,1,c)

    def test_lagged_profitable_decision_can_lose_at_execution(self):
        c=small_config()
        c['retail_total_intensity_per_minute']='0'
        c['arbitrage_count']=1
        p=[(9*10**17,10**18,9*10**17),(10**18,10**18,10**18)]
        tape=[[{'kind':'arb','agent':0}],[{'kind':'arb','agent':0}]]
        result=run(c,p,tape,'CH',1)
        self.assertTrue(any(r.get('expected_profit',0)>0 and r.get('realized_profit',0)<0
            and r['q_observed']!=r['q_execution'] for r in result['actions']))

    def test_scenario_q_is_ratio_of_two_usd_series(self):
        c=small_config()
        p=prices_from_config(c)
        for pc,pt,q in p:
            self.assertEqual(q,pc*10**18//pt)

    def test_tape_deterministic_and_no_future_price_dependency(self):
        c=small_config()
        p=prices_from_config(c)
        changed=p[:]
        changed[60:]=[(10**18,10**18,10**18)]*(len(p)-60)
        tape=generate_tape(c,17,p)
        self.assertEqual(tape,generate_tape(c,17,p))
        self.assertEqual(tape[:60],generate_tape(c,17,changed)[:60])
        left=run(c,p,tape,"DA",17)
        right=run(c,changed,tape,"DA",17)
        # Exact economic prefix, rather than merely identical exogenous tapes.
        self.assertEqual(left["history"][:60],right["history"][:60])
        self.assertEqual([x for x in left["actions"] if x["tick"]<60],
                         [x for x in right["actions"] if x["tick"]<60])

    def test_pair_equal_prefix_hash_and_token_conservation(self):
        c=small_config()
        p=prices_from_config(c)
        tape=generate_tape(c,29,p)
        restore=run(c,p,tape,"DA",29)
        hold=run(c,p,tape,"DA",29,branch="hold")
        rs,hs=restore["summary"],hold["summary"]
        self.assertTrue(rs["fork_eligible"])
        self.assertEqual(rs["fork_hash"],hs["fork_hash"])
        t=rs["fork_tick"]
        self.assertEqual(restore["history"][:t],hold["history"][:t])
        self.assertTrue(rs["token_conservation"] and hs["token_conservation"])
        self.assertTrue(all(h["a"]==hold["history"][t]["a"] for h in hold["history"][t:t+16]))

    def test_zero_retail_zero_arbitrage_HOLD_and_both_tokens_devalue(self):
        c=small_config()
        c["retail_total_intensity_per_minute"]="0"
        c["arbitrage_count"]=0
        c["anchors"]=[[0,"1","1"],[90,"0.8","0.8"]]
        p=prices_from_config(c)
        tape=generate_tape(c,3,p)
        r=run(c,p,tape,"DA",3)
        self.assertTrue(all(x["g"]==0 for x in r["history"]))
        self.assertLess(r["history"][-1]["v_usd"],r["history"][0]["v_usd"])
        self.assertFalse(r["summary"]["fork_eligible"])


if __name__=="__main__":
    unittest.main()
