"""Generate deterministic artificial screening cases, not evidence of fraud."""
import numpy as np
import pandas as pd
from pathlib import Path
rng=np.random.default_rng(42)
rows=[]
for i in range(900):
    date=pd.Timestamp('2023-07-01')+pd.Timedelta(days=int(rng.integers(0,650)))
    rows.append([f'TEST DEPT {i%3}',date.year+(date.month>=7),date,f'TEST VENDOR {i%18}','CA','TEST GROUP','TEST CATEGORY',round(float(rng.lognormal(4.7,.65)),2)])
for amount,merchant in [(700,'TEST SPLIT'),(650,'TEST SPLIT'),(250,'TEST DUP'),(250,'TEST DUP'),(12000,'TEST LARGE'),(-333,'TEST CREDIT'),(990,'TEST NEAR')]:
    rows.append(['TEST DEPT 0',2025,pd.Timestamp('2025-01-15'),merchant,'CA','TEST GROUP','TEST CATEGORY',amount])
path=Path(__file__).parent/'data/synthetic.csv'
path.parent.mkdir(parents=True,exist_ok=True)
pd.DataFrame(rows,columns=['Department','Fiscal Year','Date','Merchant','Merchant State','Category Group','Category Code','Amount']).to_csv(path,index=False)
