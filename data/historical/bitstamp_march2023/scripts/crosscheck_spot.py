"""Two Kraken trade-window spot checks, not a second complete monthly price dataset.

Checks are selected by the Bitstamp extrema for provenance diagnostics only;
they never replace or modify the delivered Bitstamp series.
"""
import csv
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parents[1]


def main():
    folder=ROOT/'raw/kraken_spot_checks';folder.mkdir(exist_ok=True)
    settings=[('USDCUSD','2023-03-11T07:17:00Z','0.81029'),
              ('USDTUSD','2023-03-13T17:07:00Z','1.04755')]
    reports=[]
    for pair,when,bitstamp in settings:
        start=int(datetime.fromisoformat(when.replace('Z','+00:00')).timestamp())
        url='https://api.kraken.com/0/public/Trades?'+urlencode({'pair':pair,'since':start*10**9})
        dest=folder/f'{pair}_{start}.json'
        metadata=dest.with_suffix('.meta.json')
        if dest.exists() and metadata.exists():
            raw=dest.read_bytes();meta=json.loads(metadata.read_text(encoding='utf-8'))
            assert hashlib.sha256(raw).hexdigest()==meta['sha256']
        else:
            with urlopen(Request(url,headers={'User-Agent':'AcademicStablecoinData/1.0'}),timeout=30) as r:
                raw=r.read()
            meta={'url':url,'retrieved_at_utc':datetime.now(timezone.utc).isoformat(),
                'sha256':hashlib.sha256(raw).hexdigest(),'role':'spot_check_only_not_full_month',
                'path':dest.relative_to(ROOT).as_posix()}
            dest.write_bytes(raw)
            metadata.write_text(json.dumps(meta,indent=2),encoding='utf-8')
        o=json.loads(raw,parse_float=Decimal)
        if o['error']:
            raise RuntimeError(o['error'])
        key=next(k for k in o['result'] if k!='last')
        trades=o['result'][key]
        assert Decimal(trades[-1][2])>=start+60,'sample does not cover complete target minute'
        window=[x for x in trades if start<=Decimal(x[2])<start+60]
        prices=[Decimal(x[0]) for x in window]
        reports.append({'pair':pair,'bar_open_time_utc':when,'bitstamp_close_usd':bitstamp,
            'kraken_target_minute_trades':len(window),'kraken_open_usd':str(prices[0]),
            'kraken_high_usd':str(max(prices)),'kraken_low_usd':str(min(prices)),
            'kraken_close_usd':str(prices[-1]),'kraken_volume':str(sum(Decimal(x[1]) for x in window)),
            'raw_path':meta['path'],'sha256':meta['sha256']})
    obj={'scope':'two targeted cross-venue diagnostics; not an unbiased sample and not a complete Kraken monthly series',
        'purpose':'Show that extreme prints can be venue-specific; original Bitstamp prices retained',
        'checks':reports}
    (ROOT/'reports/cross_venue_spot_checks.json').write_text(json.dumps(obj,indent=2),encoding='utf-8')
    print(json.dumps(obj,indent=2))


if __name__=='__main__':
    main()
