"""Executed EVM evidence: mixed-decimal quotes, 50-swap trajectories, policy and reverts."""
import json
import random
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from curve_abm.evm import LocalChain,ROOT
from curve_abm.math_int import Pool,WAD,FEE,exp_neg_wad,get_d
from curve_abm.policy import Policy,PolicyConfig
from curve_abm.engine import outside_cost
from curve_abm.journal import PendingTransaction,PENDING,FAILED,CONFIRMED
from web3 import Web3
from web3.exceptions import ContractLogicError


def main():
    checks=[]
    details=[]
    with LocalChain() as chain:
        tokens=chain.tokens()
        for label,kind,mult,admin in [("stable","stable",FEE,0),("dynamic_fee","stable",5*FEE,FEE//2),
                                      ("v2","v2",FEE,0)]:
            pool=chain.deploy_pool(tokens,mult=mult,admin=admin,v2=kind=="v2")
            chain.init_pool(pool,tokens)
            py=Pool(multiplier=mult,admin_share=admin,kind=kind)
            rng=random.Random(616)
            for k in range(50):
                i=rng.randrange(2)
                amount=rng.randint(10,20000)*10**6
                quote=py.quote(i,amount)
                before=[t.functions.balanceOf(chain.accounts[3].address).call() for t in tokens]
                native_before=chain.w3.eth.get_balance(chain.accounts[3].address)
                got=pool.functions.quoteExactIn(i,amount).call()
                assert tuple(got)==tuple(vars(quote).values()),(label,k,got,quote)
                receipt=chain.send(pool.functions.swapExactIn(i,amount,quote.amount_out,chain.deadline(),chain.accounts[3].address),3)
                assert native_before-chain.w3.eth.get_balance(chain.accounts[3].address)==receipt.gasUsed*receipt.effectiveGasPrice
                event=pool.events.Swap().process_receipt(receipt,errors=__import__('web3').logs.DISCARD)[0]["args"]
                assert event["trader"]==chain.accounts[3].address and event["amountOutRaw"]==quote.amount_out
                py.swap(i,amount)
                state=pool.functions.getPoolState().call()
                assert state==[py.reserves,py.admin,[0,0],py.a]
                for j,token in enumerate(tokens):
                    balance=token.functions.balanceOf(pool.address).call()
                    assert balance==py.reserves[j]+py.admin[j]
                    expected=before[j]-amount if j==i else before[j]+quote.amount_out
                    assert token.functions.balanceOf(chain.accounts[3].address).call()==expected
                details.append({"pool":label,"swap":k,"token_in":i,"amount_in_raw":amount,
                    "quote_python":vars(quote),"quote_evm":got,"reserves":py.reserves.copy(),
                    "transaction_hash":receipt.transactionHash.to_0x_hex()})
            checks.append({"id":f"parity_50_{label}","status":"PASS","swaps":50})
            # Reverts are mined receipts; pool and agent token balances must remain unchanged.
            before=pool.functions.getPoolState().call()
            trader_before=[t.functions.balanceOf(chain.accounts[3].address).call() for t in tokens]
            chain.send(pool.functions.swapExactIn(0,10**9,10**30,chain.deadline(),chain.accounts[3].address),3,True)
            chain.send(pool.functions.swapExactIn(0,10**9,0,1,chain.accounts[3].address),3,True)
            chain.send(pool.functions.setAFromController(5*WAD),3,True)
            chain.send(pool.functions.initializeLiquidity(10**12,10**12),0,True)
            chain.send(pool.functions.initializeLiquidity(10**12,10**12),3,True)
            chain.send(pool.functions.setController(chain.accounts[4].address),3,True)
            chain.send(pool.functions.swapExactIn(0,10**9,0,chain.deadline(),chain.accounts[4].address),4,True)
            chain.send(tokens[0].functions.transfer(chain.accounts[4].address,10**9))
            chain.send(pool.functions.swapExactIn(0,10**9,0,chain.deadline(),chain.accounts[4].address),4,True)
            chain.send(tokens[0].functions.approve(pool.address,2**256-1),5)
            chain.send(pool.functions.swapExactIn(0,10**9,0,chain.deadline(),chain.accounts[5].address),5,True)
            chain.send(pool.functions.swapExactIn(2,10**9,0,chain.deadline(),chain.accounts[3].address),3,True)
            chain.send(pool.functions.swapExactIn(0,0,0,chain.deadline(),chain.accounts[3].address),3,True)
            assert pool.functions.getPoolState().call()==before
            assert [t.functions.balanceOf(chain.accounts[3].address).call() for t in tokens]==trader_before
            checks.append({"id":f"protection_{label}","status":"PASS","cases":["minOut","deadline","setA_role","init_once",
                "init_role","set_controller_role","allowance_or_funds","token_index","zero_input"]})
            quote_before=pool.functions.quoteExactIn(0,10**9).call()
            chain.send(tokens[0].functions.transfer(pool.address,12345))
            assert pool.functions.quoteExactIn(0,10**9).call()==quote_before
            assert pool.functions.getPoolState().call()[2]==[12345,0]
            q=py.swap(0,10**9)
            chain.send(pool.functions.swapExactIn(0,10**9,q.amount_out,chain.deadline(),chain.accounts[3].address),3)
            assert pool.functions.getPoolState().call()==[py.reserves,py.admin,[12345,0],py.a]
            checks.append({"id":f"donation_{label}","status":"PASS"})
        # An independent decimal convention test, 6-decimal input and 18-decimal output.
        mixed=chain.tokens((6,18))
        pool=chain.deploy_pool(mixed)
        chain.init_pool(pool,mixed,(10**12,10**24))
        py=Pool((10**12,10**24),decimals=(6,18))
        for i,amount in [(0,10000*10**6),(1,7000*10**18)]:
            got=pool.functions.quoteExactIn(i,amount).call()
            assert got[0]==py.quote(i,amount).amount_out
        checks.append({"id":"mixed_decimals_quotes","status":"PASS"})
        harness=chain.deploy("MathHarness")
        for z in [0,1,10**15,WAD//8,WAD,5*WAD,40*WAD,42*WAD,80*WAD]:
            assert harness.functions.expNegWad(z).call()==exp_neg_wad(z)
        checks.append({"id":"exp_integer_parity","status":"PASS","vectors":9})
        # One actual two-leg arbitrage using finite external inventory, with a token fee account.
        market_pool=chain.deploy_pool(tokens)
        chain.init_pool(market_pool,tokens)
        market_clock=chain.deploy("ScenarioClock",chain.accounts[1].address,60)
        market_oracle=chain.deploy("ScenarioOracle",chain.accounts[2].address,market_clock.address)
        chain.send(market_oracle.functions.publishRound(9*WAD//10,WAD),2)
        market=chain.deploy("ExternalMarketMock",[t.address for t in tokens],market_oracle.address,
            market_clock.address,chain.accounts[29].address,1_000_000)
        for token in tokens:
            chain.send(token.functions.transfer(market.address,10**12))
            chain.send(token.functions.approve(market.address,2**256-1),3)
        amount=1000*10**6
        before=[t.functions.balanceOf(chain.accounts[3].address).call() for t in tokens]
        quote=market_pool.functions.quoteExactIn(0,amount).call()
        chain.send(market_pool.functions.swapExactIn(0,amount,quote[0],chain.deadline(),chain.accounts[3].address),3)
        base,fee=outside_cost(0,amount,9*WAD//10,1_000_000)
        assert market.functions.quoteExactOut(0,amount).call()==[base,fee]
        fee_before=tokens[1].functions.balanceOf(chain.accounts[29].address).call()
        chain.send(market.functions.exchangeExactOut(0,amount,base+fee,chain.accounts[3].address),3)
        chain.send(tokens[1].functions.transfer(chain.accounts[29].address,500_000),3)
        after=[t.functions.balanceOf(chain.accounts[3].address).call() for t in tokens]
        assert after[0]==before[0] and after[1]-before[1]==quote[0]-base-fee-500_000
        assert tokens[1].functions.balanceOf(chain.accounts[29].address).call()-fee_before==fee+500_000
        checks.append({"id":"finite_external_market_two_leg_cycle","status":"PASS",
            "profit_usdt_raw":after[1]-before[1],"native_gas_separate":True})
        for kconf in (1,31):
            pool=chain.deploy_pool(tokens)
            clock=chain.deploy("ScenarioClock",chain.accounts[1].address,60)
            oracle=chain.deploy("ScenarioOracle",chain.accounts[2].address,clock.address)
            cfg=PolicyConfig(confirmations=kconf)
            controller=chain.deploy("DynamicAController",pool.address,oracle.address,clock.address,
                chain.accounts[1].address,(cfg.a0,cfg.amin,cfg.on,cfg.off,cfg.lam,cfg.up_per_hour,
                    cfg.down_per_hour,cfg.delay,kconf,1,False,0))
            chain.send(pool.functions.setController(controller.address))
            chain.init_pool(pool,tokens)
            py=Policy(cfg)
            py.last_tick=0
            swap_amount=100000*10**6
            chain.send(pool.functions.swapExactIn(0,swap_amount,0,chain.deadline(),chain.accounts[3].address),3)
            py_pool=Pool()
            py_pool.swap(0,swap_amount)
            chain.send(oracle.functions.publishRound(WAD,WAD),2)
            prices=[WAD]*3+[9*WAD//10]*65+[WAD]*35+[98*WAD//100]*3+[97*WAD//100]*3
            changed_quotes=0
            for tick in range(1,len(prices)):
                chain.send(clock.functions.advance(),1)
                chain.send(oracle.functions.publishRound(prices[tick],WAD),2)
                event=py.update(tick,prices[tick-1],tick-1)
                balance_before=[t.functions.balanceOf(pool.address).call() for t in tokens]
                quote_before=pool.functions.quoteExactIn(0,10**9).call()[0]
                receipt=chain.send(controller.functions.updatePolicy(tick),1)
                args=controller.events.PolicyUpdated().process_receipt(receipt,errors=__import__('web3').logs.DISCARD)[0]["args"]
                assert [args["qObservedWad"],args["aTarget"],args["aAfter"],args["stress"],args["count"]]==[
                    event["q_observed"],event["a_target"],event["a_after"],event["stress"],event["count"]]
                assert args['observedRound']==tick-1
                assert pool.functions.aWad().call()==py.a
                py_pool.a=py.a
                quote_after=pool.functions.quoteExactIn(0,10**9).call()[0]
                assert quote_after==py_pool.quote(0,10**9).amount_out
                changed_quotes+=int(quote_before!=quote_after)
                assert balance_before==[t.functions.balanceOf(pool.address).call() for t in tokens]
            # Very small A updates can leave a raw quote unchanged after flooring.
            # The stressed, imbalanced fixture must nevertheless show material quote changes.
            assert changed_quotes>5
            chain.send(controller.functions.updatePolicy(len(prices)-1),1,True)
            chain.send(controller.functions.updatePolicy(len(prices)),3,True)
            chain.send(oracle.functions.publishRound(WAD,WAD),3,True)
            chain.send(oracle.functions.publishRound(WAD,WAD),2,True)
            chain.send(clock.functions.advance(),3,True)
            checks.append({"id":f"controller_parity_K{kconf}","status":"PASS","ticks":len(prices)-1,
                "negative_cases":["duplicate_update","keeper_role","oracle_role","duplicate_round","clock_role"]})
            chain.send(controller.functions.beginHold(),1,True)  # holdTicks=0: no hold possible
        checks.append(reentrancy_check(chain,tokens[1]))
        checks.append(receipt_status_check(chain,tokens))
        checks.append(math_domain_check(harness))
        checks.append(hold_controls_check(chain,tokens))
        output={"execution_backend":"anvil","chain_id":31337,"checks":checks,"quote_state_vectors":details,
            "receipts":chain.receipts,"transaction_journal":chain.journal.entries,
            "executed_fills_from_journal":chain.journal.fills,"compiler":json.loads((ROOT/"build/compiler.json").read_text(encoding='utf-8')),
            "scope":"local signed transactions; no public testnet; the full two-branch ABM replay is "
                "scripts/run_evm_two_wave.py (evidence/evm_two_wave/)"}
    dest=ROOT/"evidence/evm_smoke.json"
    dest.write_text(json.dumps(output,indent=2),encoding='utf-8')
    print(json.dumps({"checks_passed":len(checks),"transactions":len(output["receipts"]),
        "matched_swap_vectors":len(details),"evidence":str(dest)},indent=2))


def pool_snapshot(chain,pool,tokens,trader=3):
    return (pool.functions.getPoolState().call(),
        [t.functions.balanceOf(pool.address).call() for t in tokens],
        [t.functions.balanceOf(chain.accounts[trader].address).call() for t in tokens])


def reentrancy_check(chain,usdt):
    """B09: a hostile token re-enters swapExactIn during the input and the output transfer."""
    hostile=chain.deploy("ReentrantToken",500_000_000*10**6,chain.accounts[0].address)
    pair=[hostile,usdt]
    pool=chain.deploy_pool(pair)
    chain.init_pool(pool,pair)
    py=Pool()
    guard=bytes(Web3.keccak(text="ReentrancyGuardReentrantCall()")[:4])
    trader=chain.accounts[3].address
    # Mode 1: the hook swallows the reentrant revert; the outer swap must still be exact.
    chain.send(hostile.functions.arm(pool.address,True))
    for i in (0,1):  # i=0: hook on transferFrom into pool; i=1: hook on transfer out of pool
        amount=5000*10**6
        attempts=hostile.functions.attempts().call()
        quote=py.quote(i,amount)
        chain.send(pool.functions.swapExactIn(i,amount,quote.amount_out,chain.deadline(),trader),3)
        py.swap(i,amount)
        assert hostile.functions.attempts().call()==attempts+1,"hook did not fire"
        assert hostile.functions.reentrySucceeded().call()==0,"reentrant swap succeeded"
        assert bytes(hostile.functions.lastRevertSelector().call())==guard
        state,physical,_=pool_snapshot(chain,pool,pair)
        assert state==[py.reserves,py.admin,[0,0],py.a]
        assert physical==[py.reserves[k]+py.admin[k] for k in (0,1)]
    # Mode 2: the reentrant revert bubbles up; the outer swap reverts with nothing moved.
    chain.send(hostile.functions.arm(pool.address,False))
    before=pool_snapshot(chain,pool,pair)
    for i in (0,1):
        chain.send(pool.functions.swapExactIn(i,5000*10**6,0,chain.deadline(),trader),3,True)
        assert pool_snapshot(chain,pool,pair)==before
    # Control: disarmed token swaps normally.
    chain.send(hostile.functions.disarm())
    quote=py.swap(0,5000*10**6)
    chain.send(pool.functions.swapExactIn(0,5000*10**6,quote.amount_out,chain.deadline(),trader),3)
    assert pool.functions.getPoolState().call()==[py.reserves,py.admin,[0,0],py.a]
    return {"id":"B09_reentrancy_hostile_token","status":"PASS",
        "cases":["reenter_on_input_transfer_blocked","reenter_on_output_transfer_blocked",
            "bubbled_reentry_reverts_atomically","disarmed_control_swap"],
        "revert_selector":"0x"+guard.hex()}


def receipt_status_check(chain,tokens):
    """B12: PENDING and FAILED transactions never become executed fills; no automatic resend."""
    pool=chain.deploy_pool(tokens)
    chain.init_pool(pool,tokens)
    py=Pool()
    trader=chain.accounts[3].address
    amount=2000*10**6
    # FAILED: mined receipt with status 0 (minOut above quote).
    chain.send(pool.functions.swapExactIn(0,amount,10**30,chain.deadline(),trader),3,True,label="B12_failed")
    failed=chain.journal.entries[-1]
    assert failed["status"]==FAILED
    try:
        chain.journal.record_fill(failed,{"pool":"B12"})
        raise AssertionError("FAILED tx produced a fill")
    except ValueError:
        pass
    # PENDING: disable automine so the swap has no receipt within the timeout.
    before=pool_snapshot(chain,pool,tokens)
    chain.w3.provider.make_request("evm_setAutomine",[False])
    try:
        quote=py.quote(0,amount)
        try:
            chain.send(pool.functions.swapExactIn(0,amount,quote.amount_out,chain.deadline(),trader),3,
                wait_timeout=1,label="B12_pending")
            raise AssertionError("expected a pending transaction")
        except PendingTransaction as exc:
            pending=exc.entry
        assert pending["status"]==PENDING and chain.journal.pending()==[pending]
        try:
            chain.journal.record_fill(pending,{"pool":"B12"})
            raise AssertionError("PENDING tx produced a fill")
        except ValueError:
            pass
        try:
            chain.journal.assert_no_pending()
            raise AssertionError("runner would continue past a pending tx")
        except PendingTransaction:
            pass
        assert pool_snapshot(chain,pool,tokens)==before,"state changed before mining"
        journal_size=len(chain.journal.entries)
        # Operator mines explicitly; the runner reconciles the same hash instead of resending.
        chain.w3.provider.make_request("evm_mine",[])
    finally:
        chain.w3.provider.make_request("evm_setAutomine",[True])
    chain.settle_pending(pending)
    assert len(chain.journal.entries)==journal_size,"transaction was resent"
    assert pending["status"]==CONFIRMED
    chain.journal.record_fill(pending,{"pool":"B12","token_in":0,"amount_in_raw":amount,
        "amount_out_raw":quote.amount_out})
    py.swap(0,amount)
    assert pool.functions.getPoolState().call()==[py.reserves,py.admin,[0,0],py.a]
    assert [f["transaction_hash"] for f in chain.journal.fills]==[pending["transaction_hash"]]
    return {"id":"B12_receipt_status_journal","status":"PASS",
        "cases":["status0_recorded_FAILED_no_fill","no_receipt_recorded_PENDING_no_fill",
            "pending_halts_run","reconcile_same_hash_no_resend","confirmed_becomes_fill"],
        "scope":"T1 basic handling; retry/backoff/RPC recovery is B21 (T2)"}


def hold_controls_check(chain,tokens):
    """Hold intervention (E10 support): keeper only, once, predeclared length; A frozen, state machine runs."""
    hold_ticks=3
    pool=chain.deploy_pool(tokens)
    clock=chain.deploy("ScenarioClock",chain.accounts[1].address,60)
    oracle=chain.deploy("ScenarioOracle",chain.accounts[2].address,clock.address)
    cfg=PolicyConfig()
    controller=chain.deploy("DynamicAController",pool.address,oracle.address,clock.address,
        chain.accounts[1].address,(cfg.a0,cfg.amin,cfg.on,cfg.off,cfg.lam,cfg.up_per_hour,
            cfg.down_per_hour,cfg.delay,1,1,False,hold_ticks))
    chain.send(pool.functions.setController(controller.address))
    chain.init_pool(pool,tokens)
    chain.send(oracle.functions.publishRound(WAD,WAD),2)
    chain.send(controller.functions.beginHold(),3,True)       # not keeper
    chain.send(controller.functions.beginHold(),1)            # holds ticks 1..1+hold_ticks
    chain.send(controller.functions.beginHold(),1,True)       # only once
    a_values=[]
    stress_seen=False
    for tick in range(1,hold_ticks+3):
        chain.send(clock.functions.advance(),1)
        chain.send(oracle.functions.publishRound(9*WAD//10,WAD),2)
        receipt=chain.send(controller.functions.updatePolicy(tick),1)
        args=controller.events.PolicyUpdated().process_receipt(receipt,errors=__import__('web3').logs.DISCARD)[0]["args"]
        stress_seen|=args["stress"]
        a_values.append(args["aAfter"])
    assert a_values[:hold_ticks+1]==[cfg.a0]*(hold_ticks+1),a_values   # frozen through holdUntil
    assert a_values[-1]<cfg.a0                                      # policy resumes after the hold
    assert stress_seen                                              # state machine kept running
    return {"id":"hold_intervention_controls","status":"PASS","hold_ticks":hold_ticks,
        "cases":["keeper_only","once_only","disabled_when_holdTicks_0","A_frozen_inclusive_window",
            "stress_tracked_during_hold","policy_resumes_after_hold"]}


def math_domain_check(harness):
    """M10 (EVM side): invalid solver/exp inputs revert instead of dividing by zero or looping."""
    bad=[(0,10**24,100*WAD),(10**24,0,100*WAD),(10**24,10**24,WAD-1),(10**24,10**24,10001*WAD),
         (10**27+1,10**24,100*WAD)]
    for args in bad:
        try:
            harness.functions.getD(*args).call()
            raise AssertionError(f"getD accepted {args}")
        except ContractLogicError:
            pass
    try:
        harness.functions.expNegWad(80*WAD+1).call()
        raise AssertionError("expNegWad accepted z>80")
    except ContractLogicError:
        pass
    return {"id":"M10_evm_math_domain","status":"PASS","vectors":len(bad)+1}


if __name__=="__main__":
    main()
