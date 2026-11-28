"""Validate raw responses and align independently quoted USD closes without interpolation.

No dependencies beyond the Python standard library. All price arithmetic uses Decimal/integers.
"""
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
WAD=10**18


def ts(s):
    return int(datetime.fromisoformat(s.replace('Z','+00:00')).timestamp())


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat().replace('+00:00','Z')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path,rows):
    if not rows:
        raise ValueError(f'no rows for {path}')
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)


def max_consecutive(values):
    best=current=0
    for v in values:
        current=current+1 if v else 0
        best=max(best,current)
    return best


def load_pair(pair,manifest):
    result={};duplicates=[];invalid=[]
    for req in manifest['requests']:
        if req['pair']!=pair:
            continue
        p=ROOT/req['path']
        if sha(p)!=req['sha256']:
            raise ValueError(f'raw SHA mismatch {p}')
        raw=json.loads(p.read_text(encoding='utf-8'))['data']['ohlc']
        for row in raw:
            t=int(row['timestamp'])
            if t in result:
                duplicates.append(t)
                if result[t]!=row:
                    raise ValueError(f'conflicting duplicate {pair} {utc(t)}')
            values={k:Decimal(row[k]) for k in ['open','high','low','close','volume']}
            good=all(v.is_finite() for v in values.values()) and t%60==0
            good=good and all(values[k]>0 for k in ['open','high','low','close']) and values['volume']>=0
            good=good and values['low']<=min(values['open'],values['close'])<=max(values['open'],values['close'])<=values['high']
            if not good:
                invalid.append({'pair':pair,'timestamp':t,'row':row})
            result[t]=row
    if invalid:
        (ROOT/'reports/invalid_rows.json').write_text(json.dumps(invalid,indent=2),encoding='utf-8')
        raise ValueError(f'{len(invalid)} invalid rows; no cleaned model input produced')
    output={};last_positive=None
    for t,row in sorted(result.items()):
        positive=Decimal(row['volume'])>0
        if positive:
            last_positive=t
        output[t]={**row,'positive_volume':positive,
            'minutes_since_positive_volume':None if last_positive is None else (t-last_positive)//60}
    return output,duplicates


def extrema(rows,key,time_key='available_time_utc'):
    valid=[r for r in rows if r.get(key) not in ('',None)]
    low=min(valid,key=lambda r:Decimal(str(r[key])))
    high=max(valid,key=lambda r:Decimal(str(r[key])))
    return {'min':str(low[key]),'min_time_utc':low[time_key],
        'max':str(high[key]),'max_time_utc':high[time_key]}


def main():
    manifest=json.loads((ROOT/'raw/download_manifest.json').read_text(encoding='utf-8'))
    month_start=ts('2023-03-01T00:00:00Z');month_end=ts('2023-04-01T00:00:00Z')
    all_start=ts(manifest['raw_period_start_utc']);all_end=ts(manifest['raw_period_end_exclusive_utc'])
    grid=list(range(month_start,month_end,60))
    quality={'dataset_id':manifest['dataset_id'],'exchange':'Bitstamp','step_seconds':60,
        'month_bar_open_start_utc':utc(month_start),'month_bar_open_end_exclusive_utc':utc(month_end),
        'expected_month_rows':len(grid),'price_field':'close',
        'availability_rule':'source candle timestamp treated as bar open; close becomes available at timestamp + 60 seconds',
        'local_gap_fill':'none','interpolation':'none','pairs':{}}
    series={}
    for pair,label in [('usdcusd','USDC_USD'),('usdtusd','USDT_USD')]:
        data,duplicates=load_pair(pair,manifest);series[pair]=data
        missing=[t for t in grid if t not in data]
        month=[]
        for t in grid:
            if t not in data:
                continue
            r=data[t]
            month.append({'bar_open_time_utc':utc(t),'available_time_utc':utc(t+60),
                'bar_open_unix':t,**{k:r[k] for k in ['open','high','low','close','volume']},
                'positive_volume':r['positive_volume'],
                'minutes_since_positive_volume':r['minutes_since_positive_volume'],
                'exchange':'Bitstamp','pair':pair,'locally_filled':False})
        write_csv(ROOT/'clean'/f'{label}_1m_2023_03.csv',month)
        zeros=[not data[t]['positive_volume'] if t in data else False for t in grid]
        ages=[r['minutes_since_positive_volume'] for r in data.values() if r['minutes_since_positive_volume'] is not None]
        quality['pairs'][pair]={'raw_unique_rows_including_feb28':len(data),
            'month_rows':len(month),'duplicate_rows':len(duplicates),'invalid_rows':0,
            'missing_minutes':len(missing),'missing_time_utc':[utc(t) for t in missing],
            'zero_volume_minutes':sum(zeros),'zero_volume_percent':round(100*sum(zeros)/len(grid),4),
            'max_consecutive_zero_volume_minutes':max_consecutive(zeros),
            'close':extrema(month,'close'),'intrabar_low':extrema(month,'low','bar_open_time_utc')['min']}
    # The paired table uses source bar-open timestamps. Missing observations stay empty.
    paired=[];points=[]
    for t in range(all_start,all_end,60):
        c,u=series['usdcusd'].get(t),series['usdtusd'].get(t)
        good=c is not None and u is not None
        if good:
            pc=int(Decimal(c['close'])*WAD);pt=int(Decimal(u['close'])*WAD)
            q=pc*WAD//pt
            with localcontext() as ctx:
                ctx.prec=50
                qstr=format(Decimal(q)/WAD,'f')
        else:
            pc=pt=q=qstr=''
        p={'bar_open_time_utc':utc(t),'available_time_utc':utc(t+60),
            'price_usdc_usd':c['close'] if c else '',
            'price_usdt_usd':u['close'] if u else '',
            'q_usdt_per_usdc':qstr,'price_usdc_wad':pc,'price_usdt_wad':pt,'q_wad':q,
            'volume_usdc':c['volume'] if c else '', 'volume_usdt':u['volume'] if u else '',
            'usdc_positive_volume':c['positive_volume'] if c else '',
            'usdt_positive_volume':u['positive_volume'] if u else '',
            'usdc_minutes_since_positive_volume':c['minutes_since_positive_volume'] if c else '',
            'usdt_minutes_since_positive_volume':u['minutes_since_positive_volume'] if u else '',
            'both_prices_present':good,'locally_filled':False}
        if month_start<=t<month_end:
            paired.append(p)
        points.append({'available_time_unix':t+60,**p})
    write_csv(ROOT/'clean/paired_USDC_USDT_USD_1m_2023_03.csv',paired)
    quality['paired_missing_minutes']=sum(not r['both_prices_present'] for r in paired)
    quality['q']=extrema(paired,'q_usdt_per_usdc')
    point_fields=['timestamp_utc','scenario_timestamp','price_usdc_usd','price_usdt_usd',
        'q_usdt_per_usdc','price_usdc_wad','price_usdt_wad','q_wad','usdc_positive_volume',
        'usdt_positive_volume','usdc_minutes_since_positive_volume','usdt_minutes_since_positive_volume',
        'both_prices_present','locally_filled']
    def model_rows(left,right):
        rows=[]
        for p in points:
            t=p['available_time_unix']
            if left<=t<right:
                r={'timestamp_utc':utc(t),'scenario_timestamp':t-left}
                r.update({k:p[k] for k in point_fields if k not in r})
                rows.append(r)
        return rows
    month_model=model_rows(month_start,month_end)
    write_csv(ROOT/'clean/model_input_2023_03.csv',month_model)
    event_start=ts('2023-03-09T00:00:00Z');event_end=ts('2023-03-16T00:00:00Z')
    event=model_rows(event_start,event_end)
    warmup=model_rows(event_start-5*60,event_start)
    for r in warmup:
        r['scenario_timestamp']-=5*60
    write_csv(ROOT/'clean/model_input_event_2023_03_09_to_16.csv',event)
    write_csv(ROOT/'clean/warmup_event_5m.csv',warmup)
    quality['event_window']={'start_utc':utc(event_start),'end_exclusive_utc':utc(event_end),
        'expected_rows':(event_end-event_start)//60,'actual_rows':len(event),
        'missing_price_rows':sum(not r['both_prices_present'] for r in event),
        'warmup_rows':len(warmup),'local_gap_fill':'none',
        'price_usdc_usd':extrema(event,'price_usdc_usd','timestamp_utc'),
        'price_usdt_usd':extrema(event,'price_usdt_usd','timestamp_utc'),
        'q':extrema(event,'q_usdt_per_usdc','timestamp_utc')}
    for pair,prefix in [('usdcusd','usdc'),('usdtusd','usdt')]:
        ages=[r[f'{prefix}_minutes_since_positive_volume'] for r in event]
        quality['event_window'][f'{prefix}_zero_volume_minutes']=sum(not r[f'{prefix}_positive_volume'] for r in event)
        quality['event_window'][f'{prefix}_max_minutes_since_positive_volume']=max(x for x in ages if x is not None)
        quality['event_window'][f'{prefix}_rows_age_above_5m']=sum(x is not None and x>5 for x in ages)
    quality['ready_as_minute_close_input']=(len(event)==(event_end-event_start)//60
        and len(warmup)==5 and all(r['both_prices_present'] for r in event+warmup))
    quality['coverage_status']='COMPLETE_NATIVE_1M_GRID' if quality['paired_missing_minutes']==0 else 'MISSING_OBSERVATIONS'
    quality['research_scope']='Observed venue-specific Bitstamp spot closes; not a consolidated market index and not Curve transaction data.'
    quality['extreme_prints_note']=(
        f"USDC minimum minute close {quality['pairs']['usdcusd']['close']['min']} USD and "
        f"USDT maximum minute close {quality['pairs']['usdtusd']['close']['max']} USD "
        'are retained exactly as returned by Bitstamp. See cross_venue_spot_checks.json; two Kraken checks are diagnostics only.')
    quality['interpretation']='Minute OHLC closes from one exchange. Zero-volume bars are source-provided prices; age is a volume-based proxy. These are not independent fresh trades each minute or Curve pool observations.'
    (ROOT/'reports/quality_report.json').write_text(json.dumps(quality,indent=2),encoding='utf-8')
    print(json.dumps(quality,indent=2))


if __name__=='__main__':
    main()
