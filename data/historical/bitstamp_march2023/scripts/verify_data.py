"""Verify the delivered data against raw responses; no internet or third-party packages."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from clean_prices import ts

ROOT=Path(__file__).resolve().parents[1]
WAD=10**18


def read(name):
    with (ROOT/'clean'/name).open(encoding='utf-8') as f:
        return list(csv.DictReader(f))


def main():
    manifest=json.loads((ROOT/'raw/download_manifest.json').read_text(encoding='utf-8'))
    data={pair:{} for pair in ('usdcusd','usdtusd')}
    for r in manifest['requests']:
        p=ROOT/r['path'];blob=p.read_bytes()
        assert hashlib.sha256(blob).hexdigest()==r['sha256'],p
        for row in json.loads(blob)['data']['ohlc']:
            t=int(row['timestamp'])
            assert t not in data[r['pair']],(r['pair'],t)
            data[r['pair']][t]=row
    paired=read('paired_USDC_USDT_USD_1m_2023_03.csv')
    assert len(paired)==44640
    for r in paired:
        t=ts(r['bar_open_time_utc'])
        assert ts(r['available_time_utc'])==t+60
        assert r['price_usdc_usd']==data['usdcusd'][t]['close']
        assert r['price_usdt_usd']==data['usdtusd'][t]['close']
        pc=int(Decimal(r['price_usdc_usd'])*WAD);pt=int(Decimal(r['price_usdt_usd'])*WAD)
        assert int(r['q_wad'])==pc*WAD//pt
        assert int(r['price_usdc_wad'])==pc and int(r['price_usdt_wad'])==pt
        assert r['locally_filled']=='False'
    for name,n in [('model_input_2023_03.csv',44640),('model_input_event_2023_03_09_to_16.csv',10080),('warmup_event_5m.csv',5)]:
        rows=read(name)
        assert len(rows)==n,(name,len(rows))
        times=[ts(r['timestamp_utc']) for r in rows]
        assert all(b-a==60 for a,b in zip(times,times[1:]))
        for r,t in zip(rows,times):
            assert r['both_prices_present']=='True'
            assert r['price_usdc_usd']==data['usdcusd'][t-60]['close']
            assert r['price_usdt_usd']==data['usdtusd'][t-60]['close']
            assert 10**16<=int(r['q_wad'])<=2*WAD
        if name.startswith('warmup'):
            assert [int(r['scenario_timestamp']) for r in rows]==[-300,-240,-180,-120,-60]
        else:
            assert int(rows[0]['scenario_timestamp'])==0
    result={'status':'PASS','raw_responses_verified':len(manifest['requests']),
        'paired_rows_verified_against_exact_raw_closes':len(paired),
        'full_month_model_rows':44640,'event_model_rows':10080,'real_warmup_rows':5,
        'checks':['raw_sha256','unique_raw_timestamps','UTC_minute_grid',
            'close_available_at_bar_end','independent_USD_pairs','ratio_integer_pipeline',
            'no_local_fill_or_interpolation','model_domain','warmup_precedes_event']}
    (ROOT/'reports/verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
