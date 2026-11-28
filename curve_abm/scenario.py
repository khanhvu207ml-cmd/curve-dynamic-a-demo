import hashlib
import json
from decimal import Decimal
from .math_int import WAD


def units(value, scale=WAD):
    return int(Decimal(str(value))*scale)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def observed_price(prices,tick,delay,config):
    index=tick-delay
    if index>=0:
        return prices[index]
    if 'warmup_rounds' in config:
        # Real observed rounds before tick 0 (historical data); oldest first, last one is tick -1.
        rounds=config['warmup_rounds']
        if -index>len(rounds):
            raise ValueError('missing explicit warm-up round')
        return tuple(rounds[len(rounds)+index])
    if -index>config.get('warmup_ticks',0) or 'warmup_price_usd' not in config:
        raise ValueError('missing explicit warm-up round')
    pc,pt=map(units,config['warmup_price_usd'])
    if not (pc>0 and pt>0):
        raise ValueError('invalid warm-up prices')
    q=pc*WAD//pt
    if not 10**16<=q<=2*WAD:
        raise ValueError('warm-up q domain')
    return pc,pt,q


def prices_from_config(config):
    anchors=[(int(t),units(pc),units(pt)) for t,pc,pt in config["anchors"]]
    if anchors[0][0]!=0 or any(anchors[k+1][0]<=anchors[k][0] for k in range(len(anchors)-1)):
        raise ValueError("anchor times")
    if anchors[-1][0]!=config["horizon_minutes"] or config["tick_seconds"]!=60:
        raise ValueError("pilot uses minute anchors")
    result=[]
    pos=0
    for t in range(config["horizon_minutes"]+1):
        while pos+1<len(anchors)-1 and t>anchors[pos+1][0]:
            pos+=1
        t0,c0,u0=anchors[pos]
        t1,c1,u1=anchors[pos+1]
        # Interpolation floors the full weighted sum, including falling segments.
        pc=(c0*(t1-t)+c1*(t-t0))//(t1-t0)
        pt=(u0*(t1-t)+u1*(t-t0))//(t1-t0)
        q=pc*WAD//pt
        if not 10**16<=q<=2*WAD:
            raise ValueError("price domain")
        result.append((pc,pt,q))
    return result


def retail_delay(config):
    """Retail observation lag; older configs without the key used the arbitrage lag."""
    return config.get("retail_delay_ticks",config["arbitrage_delay_ticks"])


def generate_tape(config, seed, prices):
    import numpy as np
    # Independent streams. Trading success cannot consume or shift any RNG.
    streams=[np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(5)]
    n_rng,size_rng,id_rng,side_rng,order_rng=streams
    tape=[]
    for t in range(len(prices)):
        obs=observed_price(prices,t,retail_delay(config),config)[2]/WAD
        prob=min(.95,max(.1,.5+float(config["retail_stress_sell_coefficient"])*max(1-obs,0)))
        n=int(n_rng.poisson(float(config["retail_total_intensity_per_minute"])))
        actions=[]
        for _ in range(n):
            size=min(float(config["retail_order_max_tokens"]),max(float(config["retail_order_min_tokens"]),
                float(size_rng.lognormal(__import__('math').log(float(config["retail_order_median_tokens"])),float(config["retail_order_sigma"])))))
            actions.append({"kind":"retail","agent":int(id_rng.integers(config["retail_count"])),
                "token_in":0 if side_rng.random()<prob else 1,"amount":units(str(size),10**6)})
        actions.extend({"kind":"arb","agent":i} for i in range(config["arbitrage_count"]))
        order_rng.shuffle(actions)
        tape.append(actions)
    return tape
