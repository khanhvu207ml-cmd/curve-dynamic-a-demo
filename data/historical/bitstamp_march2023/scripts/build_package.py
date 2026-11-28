"""Create a portable data snapshot with provenance and SHA-256 of every payload file."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import platform
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    verification=json.loads((ROOT/'reports/verification.json').read_text(encoding='utf-8'))
    if verification['status']!='PASS':
        raise RuntimeError('verification must pass before packaging')
    files=[]
    for p in sorted(ROOT.rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts or p.name=='provenance_manifest.json':
            continue
        files.append({'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,
            'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    quality=json.loads((ROOT/'reports/quality_report.json').read_text(encoding='utf-8'))
    manifest={'dataset_id':'bitstamp_usdc_usdt_usd_1m_march2023_v1',
        'created_at_utc':datetime.now(timezone.utc).isoformat(),'packaged_with_python':platform.python_version(),
        'source_venue':'Bitstamp','source_quote_currency':'USD','native_candle_step_seconds':60,
        'source_documentation':'https://www.bitstamp.net/api/',
        'raw_snapshot_metadata':'raw/download_manifest.json',
        'main_period':'March 2023 UTC, 44640 bars per pair',
        'additional_raw_period':'28 February 2023 UTC for prehistory/warm-up',
        'close_availability_rule':'source candle timestamp + 60 seconds',
        'price_handling':'exact close strings; no local filling, clipping, winsorization or interpolation',
        'ratio_pipeline':'pcWad=int(Decimal(pc)*1e18); ptWad=int(Decimal(pt)*1e18); qWad=pcWad*1e18//ptWad',
        'cross_venue_check_scope':'Kraken trades for two selected minutes only; Bitstamp series unchanged',
        'structural_verification':verification,'quality_summary':quality,
        'evaluation_status':'historical ABM evaluation NOT_RUN; this artifact supplies data and preprocessing only',
        'files':files}
    (ROOT/'provenance_manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    out=ROOT.parent/'output/USDC_USDT_USD_March2023_1m_Bitstamp.zip'
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in sorted(ROOT.rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts:
                z.write(p,Path(ROOT.name)/p.relative_to(ROOT))
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
    print(json.dumps({'output':str(out),'bytes':out.stat().st_size,'payload_files':len(files)+1,
        'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},indent=2))


if __name__=='__main__':
    main()
