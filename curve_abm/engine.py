"""Finite-inventory ABM. Strategies see lagged quotes; settlement uses current prices."""
from dataclasses import asdict
from math import sqrt
import time
from .math_int import Pool, WAD, FEE
from .policy import Policy, PolicyConfig
from .scenario import units, digest, observed_price, retail_delay
from .statistics import g_metrics, fill_rate
from .windows import lock_window, verify_lock

RAW = 10**6


def ceil_div(n,d):
    return (n+d-1)//d


def outside_cost(i, amount, q, outside_fee):
    base = ceil_div(amount*q,WAD) if i == 0 else ceil_div(amount*WAD,q)
    fee = ceil_div(base*outside_fee,FEE)
    return base,fee


def choose_arb(pool, wallet, q, cap, outside_fee, gas):
    """Bounded integer ternary search; CF adds coarse brackets for nonconcavity.

    This is a numerical candidate heuristic, not a proof of global optimality for CF.
    The selected candidate is always re-evaluated using exact integer profit.
    """
    best = None
    for i in (0,1):
        bound = min(wallet[i], cap*WAD//q if i==0 else cap)
        if bound <= 1:
            continue
        cache = {}
        def profit(amount):
            amount = max(0,min(bound,int(amount)))
            if amount in cache:
                return cache[amount]
            if amount==0:
                return 0
            try:
                quote=pool.quote(i,amount)
                base,fee=outside_cost(i,amount,q,outside_fee)
                if wallet[1-i]+quote.amount_out < base+fee:
                    return -10**30
                p=quote.amount_out-base-fee
                if i==1:
                    p=p*q//WAD
                p-=gas
            except (ValueError,ArithmeticError):
                p=-10**30
            cache[amount]=p
            return p
        brackets=[(1,bound)]
        candidates={0,1,bound}
        if pool.multiplier>FEE:
            points=[1+(bound-1)*k//12 for k in range(13)]
            ranked=sorted(range(len(points)),key=lambda k:profit(points[k]),reverse=True)[:3]
            brackets=[(points[max(0,k-1)],points[min(12,k+1)]) for k in ranked]
            candidates.update(points)
        for lo,hi in brackets:
            # Integer ternary interval reduction, then neighboring raw units.
            for _ in range(56):
                if hi-lo<=6:
                    break
                l=lo+(hi-lo)//3
                r=hi-(hi-lo)//3
                if profit(l)<profit(r):
                    lo=l+1
                else:
                    hi=r-1
            candidates.update(range(lo,hi+1))
        amount=max(sorted(candidates),key=profit)
        expected=profit(amount)
        if amount and expected>0 and (best is None or expected>best[2]):
            best=(i,amount,expected)
    return best


def run(config, prices, tape, mechanism, seed, branch="restore", on_action=None, window_lock=None,
        on_tick=None):
    """on_tick(t, phase, info) with phase in pre_policy/post_policy/end lets a backend mirror
    every tick (used by the EVM replay). Hooks only observe; they never change the run."""
    started=time.perf_counter()
    # E12: the window comes only from a lock; a config whose window differs is rejected.
    if window_lock is None:
        window_lock=lock_window(config)
    window_hash=verify_lock(config,window_lock)
    reserve=[units(x,RAW) for x in config["initial_pool_tokens"]]
    a0,amin=units(config["a0"]),units(config["amin"])
    pool=Pool(reserve,a=amin if mechanism=="CL" else a0,
        fee=units(config["base_fee_fraction"],FEE),admin_share=units(config["admin_share_fraction"],FEE),
        multiplier=units(config["offpeg_multiplier"],FEE) if mechanism=="CF" else FEE,
        kind="v2" if mechanism=="V2" else "stable")
    confirmations=config["dw_confirmations"] if mechanism.startswith("DW") else 1
    policy=Policy(PolicyConfig(a0=a0,amin=amin,on=units(config["on"]),off=units(config["off"]),
        lam=units(config["lambda"]),up_per_hour=units(config["up_per_hour"]),
        down_per_hour=units(config["down_per_hour"]),tick_seconds=config["tick_seconds"],
        delay=config["controller_delay_ticks"],confirmations=confirmations,guard=mechanism.endswith("_G")))
    dynamic=mechanism.startswith(("DA","DW"))
    retail=[[units(config["retail_start_tokens_each"],RAW)]*2 for _ in range(config["retail_count"])]
    arbs=[[units(config["arbitrage_start_tokens_each"],RAW)]*2 for _ in range(config["arbitrage_count"])]
    market=[units(config["market_start_tokens_each"],RAW)]*2
    costs=[0,0]
    outside_fee=units(config["outside_fee_fraction"],FEE)
    gas=units(config["cycle_cost_usdt"],RAW)
    cap=units(config["arbitrage_limit_usdt_each_tick"],RAW)
    history, actions, policy_events=[],[],[]
    fork_tick=fork_hash=held_a=None
    saw_stress=False
    fee_usd=0.
    retail_requested=retail_filled=arb_cycles=0
    requested_notional=filled_notional=0.
    weighted_execution_cost=retail_notional=0.
    def totals():
        return [pool.reserves[i]+pool.admin[i]+pool.surplus[i]+market[i]+costs[i]
            +sum(w[i] for w in retail)+sum(w[i] for w in arbs) for i in (0,1)]
    initial_totals=totals()
    for t,(pc,pt,qexec) in enumerate(prices):
        event=None
        if dynamic:
            qobs=observed_price(prices,t,policy.config.delay,config)[2]
            # Fork just before the first actual increase after stress.
            import copy
            predicted=copy.deepcopy(policy)
            preview=predicted.update(t,qobs,t-policy.config.delay)
            if fork_tick is None and saw_stress and preview["a_after"]>policy.a:
                fork_tick=t
                held_a=pool.a
                fork_hash=digest({"pool":pool.reserves,"admin":pool.admin,"surplus":pool.surplus,
                    "a":pool.a,"policy":policy.state(),"retail":retail,"arbs":arbs,
                    "market":market,"costs":costs,"clock":t,"current_round":t,
                    "tape_position":t,"per_tick_cap":cap,"published_prices":prices[:t+1]})
        if on_tick is not None:
            # Round t is published, policy and agents of tick t have not run yet.
            on_tick(t,"pre_policy",{"fork":fork_tick==t,"fork_hash":fork_hash if fork_tick==t else None})
        if dynamic:
            event=policy.update(t,qobs,t-policy.config.delay)
            saw_stress |= event["stress"]
            if branch=="hold" and fork_tick is not None and t<=fork_tick+config["fork_window_minutes"]:
                policy.a=held_a
                event["a_after"]=held_a
                event["intervention"]="hold_a"
            pool.a=policy.a
            policy_events.append(event)
        if on_tick is not None:
            on_tick(t,"post_policy",{"event":event,"pool":pool})
        for index,action in enumerate(tape[t]):
            row={"tick":t,"index":index,"kind":action["kind"],"agent":action["agent"],"backend":"python"}
            if action["kind"]=="retail":
                retail_requested+=1
                wallet=retail[action["agent"]]
                i=action["token_in"]
                amount=action["amount"]
                # Demand notional at the external price when the demand arises (same in every branch).
                demand_notional=amount/RAW*(pc if i==0 else pt)/WAD
                requested_notional+=demand_notional
                qobs=observed_price(prices,t,retail_delay(config),config)[2]
                reference=amount*qobs//WAD if i==0 else amount*WAD//qobs
                try:
                    quote=pool.quote(i,amount) if wallet[i]>=amount else None
                except (ValueError,ArithmeticError):
                    quote=False
                if wallet[i]<amount:
                    row.update(status="rejected",reason="insufficient_funds")
                elif quote is False:
                    # Pool refuses the size (e.g. near-depleted side); counts as rejected demand.
                    row.update(status="rejected",reason="pool_quote_rejected")
                else:
                    adverse=(reference-quote.amount_out)/reference
                    if adverse>float(config["retail_max_adverse_cost_fraction"]):
                        row.update(status="rejected",reason="adverse_cost")
                    else:
                        quote=pool.swap(i,amount)
                        wallet[i]-=amount
                        wallet[1-i]+=quote.amount_out
                        retail_filled+=1
                        filled_notional+=demand_notional
                        notional=amount/RAW*(pc if i==0 else pt)/WAD
                        expected_out=amount*qexec//WAD if i==0 else amount*WAD//qexec
                        cost=(expected_out-quote.amount_out)/expected_out
                        weighted_execution_cost+=cost*notional
                        retail_notional+=notional
                        if pool.kind=="v2":
                            fee_usd+=(amount*pool.fee//FEE)/RAW*(pc if i==0 else pt)/WAD
                        else:
                            fee_usd+=(quote.fee_out-quote.admin_out)/RAW*(pt if i==0 else pc)/WAD
                        row.update(status="filled",token_in=i,amount_in=amount,amount_out=quote.amount_out,
                            q_observed=qobs,q_execution=qexec,effective_fee=quote.effective_fee,
                            cost_vs_execution=cost,fee_out=quote.fee_out,admin_out=quote.admin_out)
            else:
                wallet=arbs[action["agent"]]
                qobs=observed_price(prices,t,config["arbitrage_delay_ticks"],config)[2]
                chosen=choose_arb(pool,wallet,qobs,cap,outside_fee,gas)
                if chosen is None:
                    row.update(status="no_trade",reason="no_positive_candidate")
                else:
                    i,amount,expected=chosen
                    quote=pool.quote(i,amount)
                    base,fee=outside_cost(i,amount,qexec,outside_fee)
                    simulated=list(wallet)
                    simulated[i]-=amount
                    simulated[1-i]+=quote.amount_out
                    if simulated[1-i]<base+fee or market[i]<amount:
                        raise RuntimeError("actual settlement infeasible: abort run, no silent skip")
                    simulated[1-i]-=base+fee
                    simulated[i]+=amount
                    if simulated[1]<gas:
                        raise RuntimeError("actual cycle gas infeasible")
                    before=list(wallet)
                    quote=pool.swap(i,amount)
                    wallet[:]=simulated
                    wallet[1]-=gas
                    market[i]-=amount
                    market[1-i]+=base
                    costs[1-i]+=fee
                    costs[1]+=gas
                    realized=(wallet[0]-before[0])*qexec//WAD+(wallet[1]-before[1])
                    arb_cycles+=1
                    if pool.kind=="v2":
                        fee_usd+=(amount*pool.fee//FEE)/RAW*(pc if i==0 else pt)/WAD
                    else:
                        fee_usd+=(quote.fee_out-quote.admin_out)/RAW*(pt if i==0 else pc)/WAD
                    row.update(status="filled",token_in=i,amount_in=amount,amount_out=quote.amount_out,
                        outside_base=base,outside_fee=fee,cycle_cost=gas,expected_profit=expected,
                        realized_profit=realized,q_observed=qobs,q_execution=qexec,
                        effective_fee=quote.effective_fee,fee_out=quote.fee_out,admin_out=quote.admin_out)
            actions.append(row)
            if on_action is not None:
                on_action(t,event,row,pool)
        if totals()!=initial_totals:
            raise AssertionError("token conservation")
        if any(min(w)<0 for w in retail+arbs+[market,costs,pool.reserves,pool.admin]):
            raise AssertionError("negative inventory")
        v=(pool.reserves[0]*pc+pool.reserves[1]*pt)/(RAW*WAD)
        b=(reserve[0]*pc+reserve[1]*pt)/(RAW*WAD)
        history.append({"tick":t,"price_c":pc/WAD,"price_t":pt/WAD,"q":qexec/WAD,
            "a":pool.a/WAD,"lp_usdc":pool.reserves[0]/RAW,"lp_usdt":pool.reserves[1]/RAW,
            "v_usd":v,"hold_usd":b,"g":v/b-1,"lp_fee_revenue_usd":fee_usd,
            "retail_requested":retail_requested,"retail_filled":retail_filled,
            "arb_cycles":arb_cycles,"stress":policy.stress if dynamic else False})
        if on_tick is not None:
            on_tick(t,"end",{"pool":pool,"retail":retail,"arbs":arbs,"market":market,"costs":costs,
                "history":history[-1]})
    endpoint=fork_tick+config["fork_window_minutes"] if fork_tick is not None else len(history)-1
    eligible=endpoint<len(history)
    window=history[fork_tick:endpoint+1] if fork_tick is not None and eligible else history
    gmin,gfinal=g_metrics([r['g'] for r in history])
    wmin,wend=g_metrics([r['g'] for r in window])
    summary={"mechanism":mechanism,"seed":seed,"branch":branch,"backend":"python",
        "dataset_id":config["dataset_id"],"config_hash":digest(config),"tape_hash":digest(tape),
        "fork_tick":fork_tick,"fork_hash":fork_hash,"fork_eligible":fork_tick is not None and eligible,
        "window_start":fork_tick if fork_tick is not None and eligible else 0,
        "window_end":endpoint if fork_tick is not None and eligible else len(history)-1,
        "window_hash":window_hash,
        "g_min":gmin,"g_final":gfinal,
        "window_g_min":wmin,"window_g_end":wend,
        "window_usdt_end":window[-1]["lp_usdt"],"min_usdt":min(r["lp_usdt"] for r in history),
        "retail_fill_rate":fill_rate(retail_requested,retail_filled) if retail_requested else None,
        "retail_execution_cost":weighted_execution_cost/retail_notional if retail_notional else None,
        "retail_requested":retail_requested,"retail_filled":retail_filled,
        "retail_fill_notional_rate":filled_notional/requested_notional if requested_notional else None,
        "usdt_start":reserve[1]/RAW,"usdt_end":history[-1]["lp_usdt"],"usdc_end":history[-1]["lp_usdc"],
        "admin_fees_raw":pool.admin[0]+pool.admin[1],"a_end":history[-1]["a"],
        "lp_fee_revenue_usd":fee_usd,"arb_cycles":arb_cycles,"token_conservation":True,
        "elapsed_seconds":time.perf_counter()-started}
    final_balances={"retail":retail,"arbs":arbs,"market":market,"costs":costs,
        "pool_reserves":pool.reserves,"pool_admin":pool.admin}
    return {"summary":summary,"history":history,"actions":actions,"policy_events":policy_events,
        "final_balances":final_balances}
