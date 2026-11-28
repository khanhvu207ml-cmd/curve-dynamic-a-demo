"""Download exact 60-second USD-quoted OHLC responses. Standard library only.

Run from any directory: python scripts/download_bitstamp.py
Cached responses are reused only when their URL and SHA-256 match the manifest.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DOCS = 'https://www.bitstamp.net/api/'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def timestamp(s):
    return int(datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat().replace('+00:00','Z')


def fetch(job):
    pair, start, end = job  # end exclusive; at most 1000 minutes
    n=(end-start)//60
    url=f'https://www.bitstamp.net/api/v2/ohlc/{pair}/?'+urlencode({'step':60,'limit':n,'end':end-60})
    folder=ROOT/'raw/bitstamp'/pair
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'{start}_{end}.json'
    meta=path.with_suffix('.meta.json')
    if path.exists() and meta.exists():
        info=json.loads(meta.read_text(encoding='utf-8'))
        if info['url']==url and info['sha256']==sha(path.read_bytes()):
            return info
    last=None
    for attempt in range(4):
        try:
            req=Request(url,headers={'User-Agent':'AcademicStablecoinData/1.0 (+public OHLC research)'})
            with urlopen(req,timeout=30) as response:
                raw=response.read()
                headers={k:response.headers.get(k) for k in ['Date','Content-Type','ETag','Last-Modified'] if response.headers.get(k)}
                status=response.status
            obj=json.loads(raw)
            if obj.get('data',{}).get('pair') != {'usdcusd':'USDC/USD','usdtusd':'USDT/USD'}[pair]:
                raise ValueError(f'unexpected market in response: {obj}')
            rows=obj['data']['ohlc']
            if not rows:
                raise ValueError(f'empty response {pair} {utc(start)}')
            actual=[int(x['timestamp']) for x in rows]
            if len(actual)!=len(set(actual)) or actual!=sorted(actual):
                raise ValueError('duplicate or unordered timestamps in response')
            if any(t<start or t>=end or t%60 for t in actual):
                raise ValueError(f'response outside requested minute grid: {pair} {actual[0]}..{actual[-1]}')
            info={'pair':pair,'url':url,'request_window_start_utc':utc(start),
                'request_window_end_exclusive_utc':utc(end),'step_seconds':60,'requested_rows':n,
                'response_rows':len(rows),'http_status':status,'http_headers':headers,
                'retrieved_at_utc':datetime.now(timezone.utc).isoformat(),
                'path':path.relative_to(ROOT).as_posix(),'sha256':sha(raw),'bytes':len(raw)}
            path.write_bytes(raw)
            meta.write_text(json.dumps(info,indent=2),encoding='utf-8')
            return info
        except (HTTPError,URLError,TimeoutError,OSError,ValueError) as exc:
            last=exc
            if attempt<3:
                time.sleep(2**attempt)
    raise RuntimeError(f'download failed: {url}: {type(last).__name__}: {last}')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workers',type=int,default=3)
    args=ap.parse_args()
    # One extra day supplies real pre-event warm-up and a lookback for quote-age diagnostics.
    start=timestamp('2023-02-28T00:00:00Z')
    end=timestamp('2023-04-01T00:00:00Z')
    jobs=[]
    for pair in ['usdcusd','usdtusd']:
        for left in range(start,end,1000*60):
            jobs.append((pair,left,min(left+1000*60,end)))
    rows=[]
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures={executor.submit(fetch,j):j for j in jobs}
        for i,future in enumerate(as_completed(futures),1):
            rows.append(future.result())
            if i%10==0 or i==len(jobs):
                print(f'downloaded {i}/{len(jobs)} response batches',flush=True)
    rows.sort(key=lambda x:(x['pair'],x['request_window_start_utc']))
    manifest={'dataset_id':'bitstamp_usdc_usdt_usd_1m_march2023_v1',
        'source_type':'exchange_public_spot_OHLC_API','exchange':'Bitstamp','documentation':DOCS,
        'raw_period_start_utc':utc(start),'raw_period_end_exclusive_utc':utc(end),
        'requested_month':'2023-03','quote_currency':'USD','step_seconds':60,
        'request_count':len(rows),'requests':rows,
        'note':'Exact JSON responses retained. Zero-volume candles are retained and flagged during cleaning.'}
    (ROOT/'raw/download_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({'responses':len(rows),'raw_rows':sum(r['response_rows'] for r in rows),
        'raw_bytes':sum(r['bytes'] for r in rows)},indent=2))


if __name__=='__main__':
    main()
