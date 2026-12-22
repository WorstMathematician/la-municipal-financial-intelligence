"""Archive the public dashboard without deduplicating or modifying source rows."""
import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

URL = 'https://pcard.lacontroller.app/'
FIELDS = ['department','fiscal_year','date','merchant','merchant_state','category_group','category_code','amount']
BASELINE = {'rows':113121,'above_5000':276,'rounded_total_millions':'31.3'}
ALIASES = {'transaction_date':'date','transaction_amount':'amount','merchant_category_code':'category_code'}

def header(value):
    key = re.sub(r'[^a-z0-9]+','_',str(value or '').strip().lower()).strip('_')
    return ALIASES.get(key,key)

def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

def amount(value):
    s = str(value).strip().replace('$','').replace(',','')
    if s.startswith('(') and s.endswith(')'):
        s = '-'+s[1:-1]
    n = Decimal(s)
    if not n.is_finite(): raise ValueError('nonfinite amount')
    if n != n.quantize(Decimal('.01')): raise ValueError('sub-cent amount')
    return n

def rows_from(path):
    if path.suffix.lower()=='.csv':
        with path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.reader(f)
            yield next(reader)
            yield from reader
    elif path.suffix.lower()=='.xlsx':
        from openpyxl import load_workbook
        book=load_workbook(path,read_only=True,data_only=True)
        try:
            candidates=[]
            for sheet in book:
                cols=next(sheet.iter_rows(values_only=True),())
                if set(FIELDS).issubset(map(header,cols)): candidates.append(sheet)
            if len(candidates)!=1: raise ValueError(f'Expected one matching worksheet; found {len(candidates)}')
            yield from candidates[0].iter_rows(values_only=True)
        finally:
            book.close()
    else: raise ValueError('Expected CSV or XLSX; preserve other formats for manual review')

def validate(path,expected):
    iterator=iter(rows_from(path))
    cols=list(next(iterator)); normalized=list(map(header,cols))
    if any(normalized.count(key)!=1 for key in FIELDS):
        raise ValueError(f'Missing or ambiguous transaction headers: {cols}')
    ix={key:normalized.index(key) for key in FIELDS}
    count=large=bad=blanks=0
    total=gross=credits=Decimal('0')
    years=Counter(); missing=Counter()
    for row in iterator:
        if not any(v is not None and str(v).strip() for v in row):
            blanks+=1; continue
        count+=1
        if len(row)!=len(cols): bad+=1; continue
        for key,i in ix.items():
            if row[i] is None or not str(row[i]).strip(): missing[key]+=1
        years[str(row[ix['fiscal_year']])]+=1
        try: n=amount(row[ix['amount']])
        except (InvalidOperation,ValueError): bad+=1; continue
        total+=n; gross+=max(n,0); credits+=min(n,0); large+=n>5000
    rounded=str((total/1000000).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))
    checks={'row_count':count==expected['rows'],'all_amounts_parse':bad==0,
            'required_fields':not any(missing[k] for k in ('department','fiscal_year','date','merchant','amount')),
            'fiscal_year_scope':set(years)=={'2023','2024','2025'}}
    if expected.get('above_5000') is not None: checks['large_transactions']=large==expected['above_5000']
    if expected.get('rounded_total_millions') is not None: checks['rounded_net_total']=rounded==expected['rounded_total_millions']
    return {'rows':count,'above_5000':large,'net_usd':str(total),'gross_usd':str(gross),
            'signed_credits_usd':str(credits),'rounded_total_millions':rounded,'invalid_rows_or_amounts':bad,
            'blank_rows':blanks,'fiscal_year_counts':dict(years),'missing_fields':dict(missing),
            'source_headers':list(map(str,cols)),'checks':checks,'passed':all(checks.values())}

def capture_export(dest,headed=False):
    from playwright.sync_api import sync_playwright
    observed=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=not headed)
        try:
            page=browser.new_page(accept_downloads=True)
            def observe(response):
                req=response.request
                if req.resource_type in ('xhr','fetch','document'):
                    u=urlsplit(response.url)
                    observed.append({'url':urlunsplit((u.scheme,u.netloc,u.path,'','')),
                        'status':response.status,'resource_type':req.resource_type,
                        'content_type':response.headers.get('content-type','')})
            page.on('response',observe)
            try:
                page.goto(URL,wait_until='domcontentloaded',timeout=120000)
                button=page.get_by_text('Export to Excel',exact=True).first
                button.wait_for(state='visible',timeout=120000)
                page.get_by_text(re.compile(r'Showing\s+1\s+to\s+\d+\s+of\s+[\d,]+\s+entries',re.I)).first.wait_for(timeout=120000)
                (dest/'dashboard.txt').write_text(page.locator('body').inner_text(),encoding='utf-8')
                (dest/'dashboard.html').write_text(page.content(),encoding='utf-8')
                page.screenshot(path=str(dest/'dashboard.png'),full_page=True,timeout=60000)
                with page.expect_download(timeout=180000) as event:
                    button.click(timeout=30000)
                download=event.value
                filename=Path(download.suggested_filename).name
                if not filename or filename in {'.','..'}: raise ValueError('Unsafe export filename')
                target=dest/'raw'/filename
                download.save_as(str(target))
                return target
            finally:
                (dest/'network_metadata.json').write_text(json.dumps(observed,indent=2),encoding='utf-8')
        finally:
            browser.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path)
    parser.add_argument('--out',type=Path,default=Path('data/snapshots'))
    parser.add_argument('--headed',action='store_true')
    parser.add_argument('--expected-rows',type=int,default=BASELINE['rows'])
    parser.add_argument('--expected-large',type=int,default=BASELINE['above_5000'])
    parser.add_argument('--expected-total-millions',default=BASELINE['rounded_total_millions'])
    args=parser.parse_args()
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    dest=args.out/stamp
    (dest/'raw').mkdir(parents=True,exist_ok=False)
    expected={'rows':args.expected_rows,'above_5000':args.expected_large,'rounded_total_millions':args.expected_total_millions}
    manifest={'source_url':URL,'capture_started_utc':stamp,'method':'manual_export_import' if args.input else 'automated_official_export','expected_dashboard_baseline':expected,'status':'incomplete'}
    try:
        if args.input:
            target=dest/'raw'/args.input.name
            shutil.copyfile(args.input,target)
        else: target=capture_export(dest,args.headed)
        manifest['raw_file']=str(target.relative_to(dest))
        manifest['sha256']=sha256(target)
        manifest['size_bytes']=target.stat().st_size
        manifest['validation']=validate(target,expected)
        manifest['status']='verified_against_baseline' if manifest['validation']['passed'] else 'review_required'
    except Exception as exc:
        manifest['error']=f'{type(exc).__name__}: {exc}'
    finally:
        manifest['completed_utc']=datetime.now(timezone.utc).isoformat()
        manifest['files']={str(f.relative_to(dest)):sha256(f) for f in sorted(dest.rglob('*')) if f.is_file()}
        (dest/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        print(f'{dest}: {manifest["status"]}')
        if 'error' in manifest: print(manifest['error'])
    return 0 if manifest['status']=='verified_against_baseline' else 1

if __name__=='__main__':
    raise SystemExit(main())
