import csv
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import platform
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from curve_abm.scenario import prices_from_config,generate_tape,digest
from curve_abm.engine import run
from curve_abm.statistics import bootstrap_mean,delta_y
from curve_abm.windows import lock_window,paired_window

ROOT=Path(__file__).resolve().parents[1]


def csv_write(path,rows):
    if not rows:
        return
    with path.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def code_manifest():
    files=[]
    for folder in ('curve_abm','contracts','scripts','tests','config','interfaces','app'):
        for p in sorted((ROOT/folder).rglob('*')):
            if p.is_file() and '__pycache__' not in str(p):
                files.append({'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    for name in ('package-lock.json','requirements.txt','requirements.lock','requirements-dashboard.txt'):
        p=ROOT/name
        if p.exists():
            files.append({'path':name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    return {'files':files,'code_hash':digest(files)}


def main():
    started=time.perf_counter()
    config=json.loads((ROOT/'config/pilot.json').read_text(encoding='utf-8'))
    prices=prices_from_config(config)
    out=ROOT/'evidence/pilot'
    out.mkdir(parents=True,exist_ok=True)
    # E12: freeze H/endpoint before any run; every run and pair is checked against it.
    lock=lock_window(config)
    (out/'window_lock.json').write_text(json.dumps(lock,indent=2),encoding='utf-8')
    csv_write(out/'prices.csv',[{'minute':i,'pc_wad':pc,'pt_wad':pt,'q_wad':q} for i,(pc,pt,q) in enumerate(prices)])
    summary=[]
    pairs=[]
    selected={}
    for seed in config['agent_seeds']:
        tape=generate_tape(config,seed,prices)
        (out/f'tape_{seed}.json').write_text(json.dumps(tape,separators=(',',':')),encoding='utf-8')
        for mech in config['mechanisms']:
            result=run(config,prices,tape,mech,seed,window_lock=lock)
            s=result['summary']
            summary.append(s)
            name=f'{mech}_{seed}_restore'
            csv_write(out/f'{name}_trajectory.csv',result['history'])
            if result['policy_events']:
                csv_write(out/f'{name}_policy.csv',result['policy_events'])
            with (out/f'{name}_actions.jsonl').open('w',encoding='utf-8') as f:
                for row in result['actions']:
                    f.write(json.dumps(row,separators=(',',':'))+'\n')
            if seed==config['agent_seeds'][0]:
                selected[mech]=result
            if mech=='DA':
                hold=run(config,prices,tape,mech,seed,branch='hold',window_lock=lock)
                h=hold['summary']
                start,end=paired_window(s,h,lock)
                assert s['fork_hash']==h['fork_hash']
                assert s['fork_tick']==h['fork_tick']
                assert result['history'][:s['fork_tick']]==hold['history'][:h['fork_tick']]
                summary.append(h)
                csv_write(out/f'DA_{seed}_hold_trajectory.csv',hold['history'])
                with (out/f'DA_{seed}_hold_actions.jsonl').open('w',encoding='utf-8') as f:
                    for row in hold['actions']:
                        f.write(json.dumps(row,separators=(',',':'))+'\n')
                pairs.append({'seed':seed,'t_star':start,'endpoint':end,'window_hash':lock['window_hash'],
                    'prefix_hash_equal':True,'prefix_hash':s['fork_hash'],
                    'delta_y_usdt_hold_minus_restore':delta_y(h['window_usdt_end'],s['window_usdt_end']),
                    'delta_Gmin_restore_minus_hold':s['window_g_min']-h['window_g_min'],
                    'delta_GT_restore_minus_hold':s['window_g_end']-h['window_g_end']})
                if seed==config['agent_seeds'][0]:
                    selected['hold']=hold
            print(f"{name}: G_final={s['g_final']:.6f}, seconds={s['elapsed_seconds']:.2f}",flush=True)
    csv_write(out/'summary.csv',summary)
    csv_write(out/'paired_differences.csv',pairs)
    ci={}
    for key in ('delta_y_usdt_hold_minus_restore','delta_Gmin_restore_minus_hold','delta_GT_restore_minus_hold'):
        vals=np.array([p[key] for p in pairs])
        ci[key]=bootstrap_mean(vals)
    (out/'paired_ci.json').write_text(json.dumps(ci,indent=2),encoding='utf-8')
    # Acceptance concerns structural validity, never which policy wins.
    da=selected['DA']; dw=selected['DW']
    da_increases=[x['tick'] for x in da['policy_events'] if x['a_after']>x['a_before']]
    dw_increases=[x['tick'] for x in dw['policy_events'] if x['a_after']>x['a_before']]
    checks={'all_runs_conserve_tokens':all(s['token_conservation'] for s in summary),
        'all_fork_prefixes_equal':all(p['prefix_hash_equal'] for p in pairs),
        'stress_occurs':any(x['stress'] for x in da['policy_events']),
        'DA_recovers_in_rebound':any(250<=t<=275 for t in da_increases),
        'DW_waits_through_rebound':not any(250<=t<=275 for t in dw_increases),
        'DW_eventually_recovers':bool(dw_increases),
        'required_fields_present':all('retail_execution_cost' in s and 'lp_fee_revenue_usd' in s for s in summary)}
    if not all(checks.values()):
        raise AssertionError(checks)
    manifest={**code_manifest(),'phase':'pilot_only','backend':'python','dataset_id':config['dataset_id'],
        'config_hash':digest(config),'window_lock':lock,'run_count':len(summary),'seeds':config['agent_seeds'],
        'python':platform.python_version(),'numpy':np.__version__,
        'created_at_utc':datetime.now(timezone.utc).isoformat(),'elapsed_seconds':time.perf_counter()-started,
        'acceptance_checks':checks,'DA_first_increase_tick':min(da_increases),
        'DW_first_increase_tick':min(dw_increases),
        'held_out':'report_v4_table_4_2 and historical March 2023 prices not evaluated'}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    plots(out,selected)
    print(json.dumps({'runs':len(summary),'pairs':len(pairs),'checks':checks,'elapsed_seconds':manifest['elapsed_seconds']},indent=2))


def plots(out,selected):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(3,1,figsize=(10,10),sharex=True)
    h=selected['DA']['history']
    axes[0].plot([r['tick'] for r in h],[r['q'] for r in h],color='black',label='Outside USDC/USDT')
    for name in ['CH','CL','CF','DA','DW','hold']:
        rows=selected[name]['history']
        x=[r['tick'] for r in rows]
        axes[1].plot(x,[r['a'] for r in rows],label=name)
        axes[2].plot(x,[r['lp_usdt'] for r in rows],label=name)
    for ax in axes:
        ax.legend(ncol=3,fontsize=8)
        ax.grid(alpha=.2)
        ax.axvline(selected['DA']['summary']['fork_tick'],ls=':',color='gray')
    axes[0].set_ylabel('USDT per USDC')
    axes[1].set_ylabel('Model A')
    axes[2].set_ylabel('LP USDT tokens')
    axes[2].set_xlabel('Scenario minute')
    fig.suptitle('Synthetic pilot only - seed 101 - Python backend')
    fig.tight_layout()
    fig.savefig(out/'pilot_overview.png',dpi=160)
    plt.close(fig)


if __name__=='__main__':
    main()
