import numpy as np


def paired_differences(treatment,control):
    if set(treatment)!=set(control) or not treatment:
        raise ValueError("missing paired run or empty sample")
    return [treatment[s]-control[s] for s in sorted(treatment)]


def bootstrap_mean(differences,seed=20261126,repetitions=10000,
        scope='pilot diagnostic; conditional on one synthetic price path and selected model; not final inference'):
    values=np.asarray(differences,dtype=float)
    if values.ndim!=1 or len(values)<2 or not np.isfinite(values).all():
        raise ValueError("at least two finite paired differences required")
    rng=np.random.default_rng(seed)
    samples=rng.choice(values,size=(repetitions,len(values)),replace=True).mean(axis=1)
    return {'n_pairs':len(values),'mean':float(values.mean()),'median':float(np.median(values)),
        'ci95_percentile':[float(np.quantile(samples,.025)),float(np.quantile(samples,.975))],
        'bootstrap_seed':seed,'bootstrap_repetitions':repetitions,
        'scope':scope}


def g_metrics(values):
    if not values:
        raise ValueError("empty G window")
    return min(values),values[-1]


def delta_y(hold,restore):
    return hold-restore


def fill_rate(requested,filled):
    if not 0<=filled<=requested or requested==0:
        raise ValueError("fill denominator")
    return filled/requested
