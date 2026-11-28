"""Package source and actual evidence; never include dependencies, wallets, or environment files.

  python scripts/package_release.py          full archive (includes saved trajectories/actions)
  python scripts/package_release.py --lite   same, without evidence/*/trajectories/ (seed 0-2 logs);
                                             every run stays reproducible from config, seed and tape hash
"""
import json
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION='v0_3'  # v0_2 + historical Bitstamp March 2023 data and evaluation


def main():
    lite='--lite' in sys.argv[1:]
    from summarize_evidence import main as summarize
    summarize()
    out=ROOT.parent/f"output/Curve_Dynamic_A_Demo_{VERSION}{'_lite' if lite else ''}.zip"
    out.parent.mkdir(exist_ok=True)
    exclude={'.venv','node_modules','__pycache__','.git'}
    if lite:
        exclude.add('trajectories')
    files=[]
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for p in sorted(ROOT.rglob('*')):
            if not p.is_file() or any(part in exclude for part in p.relative_to(ROOT).parts):
                continue
            if p.name=='.env' or (p.name.startswith('.env.') and p.name!='.env.example') \
                    or p.suffix in ('.pyc','.log'):
                continue
            archive.write(p,Path(ROOT.name)/p.relative_to(ROOT))
            files.append(str(p.relative_to(ROOT)))
    with zipfile.ZipFile(out) as archive:
        bad=archive.testzip()
        if bad:
            raise RuntimeError(f'Corrupt archive entry {bad}')
    print(json.dumps({'archive':str(out),'lite':lite,'files':len(files),'bytes':out.stat().st_size},indent=2))


if __name__=='__main__':
    main()
