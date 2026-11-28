"""Representative two-wave case on Anvil: restore and hold, each on a fresh, independent chain.

Each branch starts a clean Anvil node, deploys its own tokens/pool/oracle/clock/controller/market
and funds role wallets from scratch; no state is shared between the branches. Every economic
action is a signed transaction (pool swap, external leg, modelled-gas transfer, oracle round,
clock tick, policy update). Agent decisions are computed off-chain by the ABM against the Python
integer mirror, and the mirror is asserted equal to the on-chain state after *every* transaction,
so each decision is the one the agent would take on the on-chain state. Metrics are read from the
chain (getPoolState, balanceOf, oracle rounds), not copied from Python. Fills are recorded only
from CONFIRMED journal entries (B12).

Evidence: evidence/evm_two_wave/. Cases: E03 (ledger on EVM), E07 (canonical prefix hash),
E08 (clean double initialisation), E10 (hold only freezes A) on the EVM backend.
"""
import csv
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from web3.logs import DISCARD
from curve_abm.evm import LocalChain,ROOT
from curve_abm.engine import run,RAW
from curve_abm.math_int import WAD,FEE
from curve_abm.scenario import prices_from_config,generate_tape,digest,units
from curve_abm.windows import lock_window,paired_window
from curve_abm.statistics import delta_y
from curve_abm.journal import CONFIRMED

DEPLOYER,RUNNER,PUBLISHER,COSTS=0,1,2,29
FIRST_AGENT=3


class EvmBranch:
    """Mirrors one ABM run on a fresh Anvil chain and checks it step by step."""

    def __init__(self,chain,config,prices,branch):
        self.chain,self.config,self.prices,self.branch=chain,config,prices,branch
        self.W=config["warmup_ticks"]
        self.delay=config["controller_delay_ticks"]
        c=chain
        acct=lambda k:c.accounts[k].address
        self.retail_acc=list(range(FIRST_AGENT,FIRST_AGENT+config["retail_count"]))
        self.arb_acc=list(range(FIRST_AGENT+config["retail_count"],
            FIRST_AGENT+config["retail_count"]+config["arbitrage_count"]))
        if self.arb_acc and self.arb_acc[-1]>=COSTS:
            raise ValueError("not enough Anvil accounts for the configured agents")
        self.tokens=c.tokens()
        self.pool=c.deploy_pool(self.tokens,a=units(config["a0"]),fee=units(config["base_fee_fraction"],FEE),
            admin=units(config["admin_share_fraction"],FEE),mult=FEE)
        self.clock=c.deploy("ScenarioClock",acct(RUNNER),config["tick_seconds"])
        self.oracle=c.deploy("ScenarioOracle",acct(PUBLISHER),self.clock.address)
        cfg=(units(config["a0"]),units(config["amin"]),units(config["on"]),units(config["off"]),
            units(config["lambda"]),units(config["up_per_hour"]),units(config["down_per_hour"]),
            self.delay,1,self.W,False,config["fork_window_minutes"])
        self.controller=c.deploy("DynamicAController",self.pool.address,self.oracle.address,
            self.clock.address,acct(RUNNER),cfg)
        c.send(self.pool.functions.setController(self.controller.address))
        self.market=c.deploy("ExternalMarketMock",[t.address for t in self.tokens],self.oracle.address,
            self.clock.address,acct(COSTS),units(config["outside_fee_fraction"],FEE))
        # Funding: LP liquidity, finite agent wallets and market inventory, all moved once here.
        reserves=[units(x,RAW) for x in config["initial_pool_tokens"]]
        for t in self.tokens:
            c.send(t.functions.approve(self.pool.address,2**256-1))
            c.send(t.functions.transfer(self.market.address,units(config["market_start_tokens_each"],RAW)))
        c.send(self.pool.functions.initializeLiquidity(*reserves))
        for k,amount in [(a,config["retail_start_tokens_each"]) for a in self.retail_acc]+\
                [(a,config["arbitrage_start_tokens_each"]) for a in self.arb_acc]:
            for t in self.tokens:
                c.send(t.functions.transfer(acct(k),units(amount,RAW)))
                c.send(t.functions.approve(self.pool.address,2**256-1),k)
                if k in self.arb_acc:
                    c.send(t.functions.approve(self.market.address,2**256-1),k)
        # Warm-up rounds 0..W-1; economic tick t is EVM tick W+t (INTERFACE.md).
        warm=[units(x) for x in config["warmup_price_usd"]]
        for w in range(self.W):
            if w:
                c.send(self.clock.functions.advance(),RUNNER)
            c.send(self.oracle.functions.publishRound(*warm),PUBLISHER)
        self.setup_tx=len(c.journal.entries)
        self.deployer_balance=self.balances(DEPLOYER)
        self.supply=[t.functions.totalSupply().call() for t in self.tokens]
        self.trajectory=[]
        self.policy_rows=[]
        self.fork=None
        self.max_abs_diff=0
        self.checks={"pool_state_after_every_tx":0,"wallets_each_tick":0,"policy_events":0}

    # -- helpers ---------------------------------------------------------------------------
    def balances(self,k):
        addr=self.chain.accounts[k].address
        return [t.functions.balanceOf(addr).call() for t in self.tokens]

    def balances_of(self,address):
        return [t.functions.balanceOf(address).call() for t in self.tokens]

    def send(self,fn,account,label):
        receipt=self.chain.send(fn,account,label=f"{self.branch}:{label}",event_id=label)
        return receipt,self.chain.journal.entries[-1]

    def assert_pool(self,pool):
        state=self.pool.functions.getPoolState().call()
        expected=[pool.reserves,pool.admin,[0,0],pool.a]
        assert state==expected,(self.branch,state,expected)
        self.checks["pool_state_after_every_tx"]+=1

    def canonical_state(self,t):
        """Economic state before the policy update of tick t, mapped to roles (no addresses)."""
        reserves,admin,surplus,a=self.pool.functions.getPoolState().call()
        last=self.controller.functions.nextTick().call()-1-self.W
        rounds=[self.oracle.functions.readRound(self.W+k).call()[:3] for k in range(t+1)]
        return {"pool":reserves,"admin":admin,"surplus":surplus,"a":a,
            "policy":{"a":a,"stress":self.controller.functions.stress().call(),
                "count":self.controller.functions.count().call(),"last_tick":last,
                "observed_round":last-self.delay},
            "retail":[self.balances(k) for k in self.retail_acc],
            "arbs":[self.balances(k) for k in self.arb_acc],
            "market":self.balances_of(self.market.address),"costs":self.balances(COSTS),
            "clock":self.clock.functions.tick().call()-self.W,
            "current_round":self.oracle.functions.nextRound().call()-1-self.W,
            "tape_position":t,"per_tick_cap":units(self.config["arbitrage_limit_usdt_each_tick"],RAW),
            "published_prices":[list(r) for r in rounds]}

    # -- engine hooks ----------------------------------------------------------------------
    def on_tick(self,t,phase,info):
        c=self.chain
        if phase=="pre_policy":
            self.deadline=c.deadline()
            c.send(self.clock.functions.advance(),RUNNER,label=f"{self.branch}:t{t}:advance")
            pc,pt,_=self.prices[t]
            c.send(self.oracle.functions.publishRound(pc,pt),PUBLISHER,label=f"{self.branch}:t{t}:round")
            if info["fork"]:
                state=self.canonical_state(t)
                self.fork={"t_star":t,"evm_tick":self.W+t,"evm_hash":digest(state),
                    "python_hash":info["fork_hash"],"state":state}
                if self.branch=="hold":
                    c.send(self.controller.functions.beginHold(),RUNNER,label=f"{self.branch}:t{t}:beginHold")
        elif phase=="post_policy":
            ev=info["event"]
            receipt,_=self.send(self.controller.functions.updatePolicy(self.W+t),RUNNER,f"t{t}:policy")
            args=self.controller.events.PolicyUpdated().process_receipt(receipt,errors=DISCARD)[0]["args"]
            got=[args["observedRound"]-self.W,args["qObservedWad"],args["aTarget"],args["aAfter"],args["stress"],args["count"]]
            want=[ev["observed_round"],ev["q_observed"],ev["a_target"],ev["a_after"],ev["stress"],ev["count"]]
            assert got==want,(self.branch,t,got,want)
            self.policy_rows.append({"tick":t,"evm_tick":self.W+t,"observed_round":got[0],"q_observed_wad":got[1],
                "e_wad":args["eWad"],"stress":got[4],"count":got[5],"a_before_wad":args["aBefore"],
                "a_target_wad":got[2],"a_after_wad":got[3],"gas_used":receipt["gasUsed"],
                "transaction_hash":receipt["transactionHash"].to_0x_hex()})
            self.checks["policy_events"]+=1
            self.assert_pool(info["pool"])
        elif phase=="end":
            self.end_tick(t,info)

    def on_action(self,t,event,row,pool):
        if row.get("status")!="filled":
            return
        k=(self.retail_acc if row["kind"]=="retail" else self.arb_acc)[row["agent"]]
        me=self.chain.accounts[k].address
        i,amount=row["token_in"],row["amount_in"]
        label=f"t{t}:a{row['index']}:{row['kind']}{row['agent']}"
        receipt,entry=self.send(self.pool.functions.swapExactIn(i,amount,row["amount_out"],self.deadline,me),k,label+":swap")
        swap=self.pool.events.Swap().process_receipt(receipt,errors=DISCARD)[0]["args"]
        assert swap["amountOutRaw"]==row["amount_out"] and swap["trader"]==me
        legs=[entry]
        if row["kind"]=="arb":
            receipt,e2=self.send(self.market.functions.exchangeExactOut(i,amount,
                row["outside_base"]+row["outside_fee"],me),k,label+":outside")
            leg=self.market.events.ExternalLeg().process_receipt(receipt,errors=DISCARD)[0]["args"]
            assert [leg["baseInRaw"],leg["feeInRaw"],leg["round"]]==[row["outside_base"],row["outside_fee"],self.W+t]
            _,e3=self.send(self.tokens[1].functions.transfer(self.chain.accounts[COSTS].address,row["cycle_cost"]),
                k,label+":gas_cost")
            legs+=[e2,e3]
        # Only a cycle whose every leg is CONFIRMED becomes an executed fill (B12).
        assert all(e["status"]==CONFIRMED for e in legs)
        self.chain.journal.record_fill(legs[-1],{"branch":self.branch,"tick":t,"kind":row["kind"],
            "agent":row["agent"],"token_in":i,"amount_in_raw":amount,"amount_out_raw":swap["amountOutRaw"],
            "legs":[e["transaction_hash"] for e in legs]})
        self.assert_pool(pool)

    def end_tick(self,t,info):
        pool=info["pool"]
        self.assert_pool(pool)
        evm_retail=[self.balances(k) for k in self.retail_acc]
        evm_arbs=[self.balances(k) for k in self.arb_acc]
        evm_market=self.balances_of(self.market.address)
        evm_costs=self.balances(COSTS)
        assert evm_retail==info["retail"] and evm_arbs==info["arbs"],(self.branch,t)
        assert evm_market==info["market"] and evm_costs==info["costs"],(self.branch,t)
        assert self.balances(DEPLOYER)==self.deployer_balance,"deployer funds moved during run"
        # Token conservation on chain, per token: pool + agents + market + cost account fixed.
        reserves,admin,surplus,a=self.pool.functions.getPoolState().call()
        physical_pool=self.balances_of(self.pool.address)
        for j in (0,1):
            total=physical_pool[j]+sum(w[j] for w in evm_retail+evm_arbs)+evm_market[j]+evm_costs[j]
            assert total+self.deployer_balance[j]==self.supply[j]
            assert physical_pool[j]==reserves[j]+admin[j]+surplus[j]
        self.checks["wallets_each_tick"]+=1
        # Metrics from chain values only: reserves, A and the published oracle round of tick t.
        pc,pt,q,_=self.oracle.functions.readRound(self.W+t).call()
        r0,r1=[units(x,RAW) for x in self.config["initial_pool_tokens"]]
        v=(reserves[0]*pc+reserves[1]*pt)/(RAW*WAD)
        b=(r0*pc+r1*pt)/(RAW*WAD)
        row={"tick":t,"evm_tick":self.W+t,"block_number":self.chain.w3.eth.block_number,
            "price_c":pc/WAD,"price_t":pt/WAD,"q":q/WAD,"a":a/WAD,"lp_usdc":reserves[0]/RAW,
            "lp_usdt":reserves[1]/RAW,"v_usd":v,"hold_usd":b,"g":v/b-1,
            "stress":self.controller.functions.stress().call()}
        py=info["history"]
        for key in ("price_c","price_t","q","a","lp_usdc","lp_usdt","v_usd","hold_usd","g","stress"):
            assert row[key]==py[key],(self.branch,t,key,row[key],py[key])
        self.trajectory.append(row)


def window_metrics(trajectory,start,end):
    w=[r for r in trajectory if start<=r["tick"]<=end]
    assert w[0]["tick"]==start and w[-1]["tick"]==end
    return {"window_g_min":min(r["g"] for r in w),"window_g_end":w[-1]["g"],"window_usdt_end":w[-1]["lp_usdt"]}


def write_csv(path,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    started=time.perf_counter()
    config=json.loads((ROOT/"config/evm_two_wave.json").read_text(encoding="utf-8"))
    prices=prices_from_config(config)
    seed=config["agent_seed"]
    tape=generate_tape(config,seed,prices)
    lock=lock_window(config)
    out=ROOT/"evidence/evm_two_wave"
    out.mkdir(parents=True,exist_ok=True)
    (out/"window_lock.json").write_text(json.dumps(lock,indent=2),encoding="utf-8")
    branches={}
    for branch in ("restore","hold"):
        t0=time.perf_counter()
        with LocalChain() as chain:  # fresh Anvil process per branch: independent initialisation
            mirror=EvmBranch(chain,config,prices,branch)
            result=run(config,prices,tape,config["mechanism"],seed,branch=branch,
                on_action=mirror.on_action,on_tick=mirror.on_tick,window_lock=lock)
            chain.journal.assert_no_pending()
            s=result["summary"]
            assert mirror.fork is not None and s["fork_tick"]==mirror.fork["t_star"]
            assert mirror.fork["evm_hash"]==mirror.fork["python_hash"],"EVM prefix state differs from Python"
            journal=chain.journal.entries
            fills=chain.journal.fills
            receipts=chain.receipts
            evm_info={"chain_id":chain.w3.eth.chain_id,"block_number":chain.w3.eth.block_number,
                "addresses":{"usdc":mirror.tokens[0].address,"usdt":mirror.tokens[1].address,
                    "pool":mirror.pool.address,"clock":mirror.clock.address,"oracle":mirror.oracle.address,
                    "controller":mirror.controller.address,"market":mirror.market.address},
                "runtime_bytecode_sha256":{name:digest(chain.w3.eth.get_code(c.address).hex()) for name,c in
                    [("ResearchPool",mirror.pool),("DynamicAController",mirror.controller),
                     ("ScenarioOracle",mirror.oracle),("ScenarioClock",mirror.clock),
                     ("ExternalMarketMock",mirror.market)]},
                "hold":{"used":False,"start_tick":None,"until_tick":None}}
            if mirror.controller.functions.holdUsed().call():
                evm_info["hold"]={"used":True,
                    "start_tick":mirror.controller.functions.holdStart().call()-mirror.W,
                    "until_tick":mirror.controller.functions.holdUntil().call()-mirror.W}
        # Window metrics recomputed from the EVM trajectory, then compared with the Python summary.
        start,end=s["window_start"],s["window_end"]
        metrics=window_metrics(mirror.trajectory,start,end)
        for key,value in metrics.items():
            assert value==s[key],(branch,key,value,s[key])
        filled_rows=[a for a in result["actions"] if a.get("status")=="filled"]
        assert len(fills)==len(filled_rows),"journal fills differ from ABM fills"
        branches[branch]={"summary":s,"mirror":mirror,"metrics":metrics,"journal":journal,"fills":fills,
            "receipts":receipts,"evm":evm_info,"seconds":time.perf_counter()-t0}
        write_csv(out/f"{branch}_trajectory_evm.csv",mirror.trajectory)
        write_csv(out/f"{branch}_policy_events_evm.csv",mirror.policy_rows)
        with (out/f"{branch}_transactions.jsonl").open("w",encoding="utf-8") as f:
            for e in journal:
                f.write(json.dumps(e,separators=(",",":"))+"\n")
        with (out/f"{branch}_fills.jsonl").open("w",encoding="utf-8") as f:
            for e in fills:
                f.write(json.dumps(e,separators=(",",":"))+"\n")
        print(f"{branch}: t*={s['fork_tick']} tx={len(journal)} fills={len(fills)} "
              f"seconds={branches[branch]['seconds']:.1f}",flush=True)

    R,H=branches["restore"],branches["hold"]
    start,end=paired_window(R["summary"],H["summary"],lock)
    # E07: two independent chains reach the same canonical economic state before t*.
    assert R["mirror"].fork["evm_hash"]==H["mirror"].fork["evm_hash"]
    strip=lambda rows:[{k:v for k,v in r.items() if k!="block_number"} for r in rows]
    assert strip(R["mirror"].trajectory[:start])==strip(H["mirror"].trajectory[:start]),"pre-t* trajectories differ"
    # E10: in the hold branch A is unchanged on chain for every tick in [t*, t*+H]; swaps continue.
    held=[r for r in H["mirror"].policy_rows if start<=r["tick"]<=end]
    assert len(held)==end-start+1 and all(r["a_after_wad"]==r["a_before_wad"] for r in held)
    assert H["evm"]["hold"]=={"used":True,"start_tick":start,"until_tick":end}
    assert not R["evm"]["hold"]["used"]
    hold_window_fills=sum(1 for f in H["fills"] if start<=f["tick"]<=end)
    assert hold_window_fills>0
    # Restore: first on-chain A increase after stress happens exactly at t*.
    rows=R["mirror"].policy_rows
    first_stress=min(r["tick"] for r in rows if r["stress"])
    first_up=min(r["tick"] for r in rows if r["tick"]>first_stress and r["a_after_wad"]>r["a_before_wad"])
    assert first_up==start
    pair={"scenario_id":config["scenario_id"],"agent_seed":seed,"backend":"anvil","t_star":start,"endpoint":end,
        "window_hash":lock["window_hash"],"prefix_hash_restore":R["mirror"].fork["evm_hash"],
        "prefix_hash_hold":H["mirror"].fork["evm_hash"],"prefix_hash_python":R["mirror"].fork["python_hash"],
        "prefix_hash_equal":True,
        "delta_y_usdt_hold_minus_restore":delta_y(H["metrics"]["window_usdt_end"],R["metrics"]["window_usdt_end"]),
        "delta_Gmin_restore_minus_hold":R["metrics"]["window_g_min"]-H["metrics"]["window_g_min"],
        "delta_GT_restore_minus_hold":R["metrics"]["window_g_end"]-H["metrics"]["window_g_end"]}
    write_csv(out/"paired_differences_evm.csv",[pair])
    def gas(rs,prefix):
        g=sorted(e["gas_used"] for e in rs if e.get("label","") and prefix in e["label"])
        return {"n":len(g),"min":g[0],"median":g[len(g)//2],"max":g[-1]} if g else None
    manifest={"run_id":f"{config['scenario_id']}_seed{seed}","backend":"anvil","clock_mode":"scenario_clock",
        "scenario_id":config["scenario_id"],"dataset_id":config["dataset_id"],"mechanism":config["mechanism"],
        "agent_seed":seed,"config_hash":digest(config),"tape_hash":digest(tape),"window_lock":lock,
        "increase_guard":"none","confirmations":1,"controller_delay_ticks":config["controller_delay_ticks"],
        "arbitrage_delay_ticks":config["arbitrage_delay_ticks"],"warmup_ticks":config["warmup_ticks"],
        "compiler":json.loads((ROOT/"build/compiler.json").read_text(encoding="utf-8")),
        "decision_model":"agent decisions computed off-chain by the ABM against the Python integer mirror; "
            "mirror asserted equal to on-chain pool state after every transaction and to every wallet each tick",
        "pair":pair,
        "branches":{b:{"evm":v["evm"],"transactions_total":len(v["journal"]),
            "transactions_setup":v["mirror"].setup_tx,
            "transactions_failed":sum(e["status"]!="CONFIRMED" for e in v["journal"]),
            "executed_fills":len(v["fills"]),"metrics_from_chain":v["metrics"],
            "fork":{k:x for k,x in v["mirror"].fork.items() if k!="state"},
            "checks":v["mirror"].checks,"seconds":v["seconds"],
            "gas_used":{"swap":gas(v["journal"],":swap"),"policy_update":gas(v["journal"],":policy"),
                "outside_leg":gas(v["journal"],":outside")}} for b,v in branches.items()},
        "scope":"one representative short two-wave case on local Anvil; not the 30-seed evaluation, "
            "not Sepolia; scenario_clock is a mock clock, not block.timestamp ramping",
        "elapsed_seconds":time.perf_counter()-started}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    (out/"prefix_state_t_star.json").write_text(json.dumps(R["mirror"].fork["state"],indent=1),encoding="utf-8")
    print(json.dumps({"t_star":start,"endpoint":end,"prefix_hash_equal_evm_evm_python":True,
        "delta_y":pair["delta_y_usdt_hold_minus_restore"],"delta_GT":pair["delta_GT_restore_minus_hold"],
        "elapsed_seconds":manifest["elapsed_seconds"]},indent=2))


if __name__=="__main__":
    main()
