"""Analyze only a verified snapshot, rechecking the raw file checksum."""
import argparse,json
from pathlib import Path
from acquire import sha256,validate,BASELINE
from analyze import ingest,screen,output

def run(manifest_path,out):
    p=Path(manifest_path).resolve()
    m=json.loads(p.read_text())
    raw=(p.parent/m['raw_file']).resolve()
    if not raw.is_relative_to(p.parent/'raw'):raise ValueError('Raw file escapes snapshot')
    if m['status']!='verified_against_baseline' or sha256(raw)!=m['sha256'] or not validate(raw,BASELINE)['passed']:
        raise ValueError('Snapshot failed independent validation')
    d,bad,q=ingest(raw)
    if len(bad) or len(d)!=BASELINE['rows']:raise ValueError('Analysis row count or quarantine mismatch')
    d,flags=screen(d)
    return output(d,flags,q,bad,out,'public-export')

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('manifest');a.add_argument('--out',default='results/public-export');args=a.parse_args()
    print(json.dumps(run(args.manifest,args.out),indent=2))
