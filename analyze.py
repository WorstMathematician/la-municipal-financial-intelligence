"""Retrospective public expenditure screening, not fraud classification."""
import argparse, hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from acquire import FIELDS, rows_from, header, amount
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def ingest(path):
    path=Path(path)
    it=iter(rows_from(path)); cols=list(map(header,next(it)))
    if any(cols.count(k)!=1 for k in FIELDS): raise ValueError('Missing or ambiguous schema')
    d=pd.DataFrame(list(it),columns=cols)[FIELDS].copy()
    d.insert(0,'source_row',np.arange(2,len(d)+2))
    for c in ['department','merchant','merchant_state','category_group','category_code']:
        d[c]=d[c].astype('string').str.strip().str.upper().str.replace(r'\s+',' ',regex=True).replace('',pd.NA)
    d['date']=pd.to_datetime(d.date,errors='coerce',format='mixed').dt.normalize()
    d['fiscal_year']=pd.to_numeric(d.fiscal_year,errors='coerce')
    def cents(v):
        try: return int(amount(v)*100)
        except (ValueError,ArithmeticError): return None
    d['amount_cents']=d.amount.map(cents).astype('Int64')
    d['amount']=d.amount_cents.astype(float)/100
    d['computed_fy']=d.date.dt.year+(d.date.dt.month>=7).astype(int)
    invalid=d[['date','amount','department','merchant','fiscal_year']].isna().any(axis=1)|~d.fiscal_year.isin([2023,2024,2025])
    q={'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'input_rows':len(d),'valid_rows':int((~invalid).sum()),'quarantined_rows':int(invalid.sum()),'row_count_matches_dashboard':len(d)==113121}
    return d.loc[~invalid].copy().reset_index(drop=True),d.loc[invalid].copy(),q

def peer_features(d):
    p=d.loc[d.amount.gt(0)].copy();p['log_amount']=np.log1p(p.amount)
    p['peer_z']=np.nan;p['peer_n']=0;p['peer_level']='none'
    for keys in [['department','category_code','fiscal_year'],['category_code','fiscal_year'],['fiscal_year']]:
        g=p.groupby(keys,dropna=False).log_amount
        n=g.transform('size');med=g.transform('median')
        scale=(g.transform('quantile',q=.75)-g.transform('quantile',q=.25))/1.349
        take=p.peer_z.isna() & n.ge(30) & scale.gt(.01)
        p.loc[take,'peer_z']=((p.log_amount-med)/scale).loc[take]
        p.loc[take,'peer_n']=n.loc[take];p.loc[take,'peer_level']='+'.join(keys)
    return p[['peer_z','peer_n','peer_level']]

def screen(d):
    d=d.copy();p=d.amount.gt(0);neg=d.amount.lt(0)
    d['month']=d.date.dt.to_period('M').astype(str);d['weekend']=d.date.dt.dayofweek.ge(5)
    d['fy_mismatch']=d.fiscal_year.ne(d.computed_fy)
    d['merchant_normalized']=d.merchant.str.replace(r'[^A-Z0-9 ]',' ',regex=True).str.replace(r'\s+',' ',regex=True).str.strip()
    keys=['department','date','merchant_normalized','amount_cents','merchant_state','category_group','category_code']
    d['exact_match_count']=d.groupby(keys,dropna=False).source_row.transform('size')
    d['duplicate_candidate']=p & d.exact_match_count.gt(1)
    g=d.loc[p].groupby(['department','merchant_normalized','date'],dropna=False).amount_cents
    d['same_day_count']=g.transform('size').reindex(d.index).fillna(0).astype(int)
    d['same_day_total']=g.transform('sum').reindex(d.index).fillna(0).astype(float)/100
    d['same_day_max']=g.transform('max').reindex(d.index).fillna(0).astype(float)/100
    for limit in (1000,5000):
        d[f'above_{limit}']=p & d.amount.gt(limit)
        d[f'near_{limit}']=p & d.amount.ge(.95*limit) & d.amount.le(limit)
        d[f'split_{limit}']=p & d.same_day_count.ge(2) & d.same_day_total.gt(limit) & d.same_day_max.le(limit)
    d['rounded_high']=p & d.amount.ge(500) & d.amount_cents.mod(10000).eq(0)
    d['outside_ca']=d.merchant_state.notna() & d.merchant_state.ne('CA').fillna(False)
    charges=d.loc[p,['department','merchant_normalized','date','amount_cents']]
    lookup={k:np.sort(v.date.values) for k,v in charges.groupby(['department','merchant_normalized','amount_cents'])}
    def prior(r):
        dates=lookup.get((r.department,r.merchant_normalized,-r.amount_cents))
        if dates is None:return False
        t=np.datetime64(r.date);i=np.searchsorted(dates,t,side='right')-1
        return bool(i>=0 and t-dates[i]<=np.timedelta64(90,'D'))
    d['credit_no_matching_charge_90d']=False
    if neg.any():d.loc[neg,'credit_no_matching_charge_90d']=~d.loc[neg].apply(prior,axis=1)
    d=d.join(peer_features(d));d['peer_high']=d.peer_z.ge(4)
    for col,key in [('dept_merchant_count','merchant_normalized'),('dept_category_count','category_code')]:
        d[col]=d.loc[p].groupby(['department',key],dropna=False).source_row.transform('size').reindex(d.index).fillna(0)
    ix=d.index[p];d['isolation_percentile']=np.nan;d['isolation_top_1pct']=False
    if len(ix)>=100:
        x=pd.DataFrame({'log_amount':np.log1p(d.loc[ix,'amount']),'peer_z':d.loc[ix,'peer_z'].fillna(0),'peer_missing':d.loc[ix,'peer_z'].isna().astype(int),'log_day_total':np.log1p(d.loc[ix,'same_day_total']),'log_day_count':np.log1p(d.loc[ix,'same_day_count']),'log_merchant_count':np.log1p(d.loc[ix,'dept_merchant_count']),'log_category_count':np.log1p(d.loc[ix,'dept_category_count']),'weekend':d.loc[ix,'weekend'].astype(int),'outside_ca':d.loc[ix,'outside_ca'].astype(int)})
        model=IsolationForest(n_estimators=150,random_state=42,n_jobs=-1).fit(x)
        scores=pd.Series(-model.score_samples(x),index=ix)
        d.loc[ix,'isolation_percentile']=scores.rank(pct=True)
        d.loc[scores.sort_values(ascending=False,kind='stable').head(int(np.ceil(len(ix)*.01))).index,'isolation_top_1pct']=True
    weights={'duplicate_candidate':3,'peer_high':3,'isolation_top_1pct':2,'credit_no_matching_charge_90d':2,'fy_mismatch':1,'rounded_high':1}
    flags=list(weights)+['above_1000','above_5000','split_1000','split_5000','near_1000','near_5000']
    for f in flags:d[f]=d[f].fillna(False).astype(bool)
    d['review_score']=sum(d[k].astype(int)*w for k,w in weights.items())+np.select([d.above_5000,d.above_1000],[3,1],default=0)+np.select([d.split_5000,d.split_1000],[3,2],default=0)+(d.near_1000|d.near_5000).astype(int)
    d['reasons']=d[flags].apply(lambda r:';'.join(k for k in flags if r[k]),axis=1)
    return d,flags

def output(d,flags,q,bad,out,mode):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    p=d.amount.gt(0);n=d.amount.lt(0);flagged=d.review_score.gt(0)
    def total(mask):return int(d.loc[mask,'amount_cents'].sum())
    q.update({'mode':mode,'gross_cents':total(p),'credits_signed_cents':total(n),'net_cents':int(d.amount_cents.sum()),'flagged_unique_rows':int(flagged.sum()),'flagged_positive_cents':total(flagged&p),'flagged_credit_magnitude_cents':-total(flagged&n)})
    (out/'summary.json').write_text(json.dumps(q,indent=2))
    bad.to_csv(out/'quarantine.csv',index=False)
    d.sort_values(['review_score','amount'],ascending=False).to_csv(out/'scored_transactions.csv',index=False)
    d.loc[flagged].sort_values(['review_score','amount'],ascending=False).to_csv(out/'review_queue.csv',index=False)
    pd.DataFrame([{'flag':f,'rows':int(d[f].sum()),'positive_cents':total(d[f]&p),'credit_magnitude_cents':-total(d[f]&n)} for f in flags]).to_csv(out/'flag_summary.csv',index=False)
    d.loc[p].groupby(['department','merchant_normalized','date'],dropna=False).agg(count=('amount','size'),total_cents=('amount_cents','sum'),max_cents=('amount_cents','max'),split_1000=('split_1000','max'),split_5000=('split_5000','max')).query('split_1000 or split_5000',engine='python').reset_index().to_csv(out/'split_groups.csv',index=False)
    d.loc[d.duplicate_candidate].groupby(['department','date','merchant_normalized','amount_cents','merchant_state','category_group','category_code'],dropna=False).agg(count=('amount','size'),total_cents=('amount_cents','sum')).reset_index().to_csv(out/'duplicate_groups.csv',index=False)
    d['flagged']=flagged;d['positive_cents']=d.amount_cents.clip(lower=0);d['credit_cents']=d.amount_cents.clip(upper=0)
    for keys,name in [(['fiscal_year'],'year'),(['department'],'department'),(['department','month'],'department_month'),(['merchant_normalized'],'merchant'),(['category_group','category_code'],'category'),(['merchant_state'],'state')]:
        a=d.groupby(keys,dropna=False).agg(rows=('amount','size'),net_cents=('amount_cents','sum'),gross_cents=('positive_cents','sum'),credits_cents=('credit_cents','sum'),flagged=('flagged','sum'),median_usd=('amount','median')).reset_index()
        a['flag_rate']=a.flagged/a.rows;a.sort_values('gross_cents',ascending=False).to_csv(out/f'{name}_summary.csv',index=False)
    v=d.loc[p].groupby(['department','merchant_normalized']).amount.sum();share=v/v.groupby(level=0).transform('sum')
    share.pow(2).groupby(level=0).sum().rename('merchant_hhi').to_csv(out/'department_concentration.csv')
    m=d.groupby(['department','month']).positive_cents.sum().rename('gross_cents').reset_index().sort_values(['department','month'])
    m['prior_6_observed_median']=m.groupby('department').gross_cents.transform(lambda x:x.shift().rolling(6,min_periods=6).median());m['ratio']=m.gross_cents/m.prior_6_observed_median.replace(0,np.nan);m.to_csv(out/'monthly_spikes.csv',index=False)
    pd.DataFrame([{'threshold':t,'charges_above':int((p&d.amount.gt(t)).sum()),'same_day_crossing_rows':int((p&d.same_day_count.ge(2)&d.same_day_total.gt(t)&d.same_day_max.le(t)).sum())} for t in [500,1000,2000,3000,5000,10000]]).to_csv(out/'threshold_sensitivity.csv',index=False)
    if p.any():
        fig,ax=plt.subplots(figsize=(8,4));ax.hist(np.log10(d.loc[p,'amount']),bins=40);ax.set(xlabel='log10 positive amount (USD)',ylabel='Transactions',title=f'{mode}: distribution of charges');fig.tight_layout();fig.savefig(out/'amount_distribution.png',dpi=150);plt.close(fig)
        fig,ax=plt.subplots(figsize=(9,4));(d.groupby('month').positive_cents.sum()/100).sort_index().plot(ax=ax);ax.set(title=f'{mode}: monthly gross charges',ylabel='USD',xlabel='Month');fig.tight_layout();fig.savefig(out/'monthly_spending.png',dpi=150);plt.close(fig)
    return q

def main():
    a=argparse.ArgumentParser();a.add_argument('input');a.add_argument('--out',required=True);a.add_argument('--mode',choices=['public-export','synthetic','dashboard-preview'],required=True);args=a.parse_args()
    if args.mode=='public-export':
        from acquire import validate,BASELINE
        if not validate(Path(args.input),BASELINE)['passed']:raise ValueError('Full export baseline failed')
    d,bad,q=ingest(args.input)
    if d.empty or (args.mode=='public-export' and len(bad)):raise ValueError('No valid rows or quarantine requires review')
    d,flags=screen(d);print(json.dumps(output(d,flags,q,bad,args.out,args.mode),indent=2))
if __name__=='__main__':main()
