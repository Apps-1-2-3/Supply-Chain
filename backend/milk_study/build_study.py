"""Milk-only empirical study; no invented stockouts, expiry, or hourly inventory."""
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import rdata
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent

@threadpool_limits.wrap(limits=4)
def build():
    cache = ROOT/'transactions.parquet'
    if cache.exists():
        tx = pd.read_parquet(cache)
    else:
        print('Reading original retail transactions', flush=True)
        tx = rdata.read_rds(ROOT/'transactions.rds')
        tx.to_parquet(cache,index=False)
    products = pd.read_csv(ROOT/'milk_product_metadata.csv',dtype={'product_id':str})
    milk = products[(products.product_category.str.strip()=='FLUID MILK PRODUCTS') &
                    (products.product_type.str.strip()=='FLUID MILK WHITE ONLY') &
                    products.package_size.str.strip().isin(['1 GA','1 GAL','GAL','128 OZ'])]
    tx['product_id'] = tx.product_id.astype(str)
    raw_time=tx.transaction_timestamp
    tx['date'] = pd.to_datetime(raw_time,unit='s' if pd.api.types.is_numeric_dtype(raw_time) else None,utc=True).dt.tz_convert(None).dt.normalize()
    dates = sorted(tx.date.unique())
    cutoff = pd.Timestamp(dates[int(len(dates)*.8)])
    candidates = tx[(tx.date<cutoff)&tx.product_id.isin(milk.product_id)&tx.quantity.gt(0)]
    chosen = candidates.groupby('product_id').quantity.sum().idxmax()
    meta = milk.set_index('product_id').loc[chosen].to_dict()
    selected = tx[tx.product_id.eq(chosen)&tx.quantity.gt(0)].copy()
    selected['observed_unit_price_usd'] = selected.sales_value/selected.quantity
    selected = selected.merge(milk,on='product_id',how='left',validate='many_to_one')
    selected.to_csv(ROOT/'milk_single_sku_transactions.csv',index=False)
    selected.to_parquet(ROOT/'milk_single_sku_transactions.parquet',index=False)
    daily = selected.groupby('date').agg(purchased_packs=('quantity','sum'),
                revenue_usd=('sales_value','sum'),purchase_lines=('quantity','size'))
    # Missing purchase dates mean no recorded purchases in the sampled panel, NOT stockouts.
    daily = daily.reindex(pd.date_range(min(dates),max(dates),freq='D'),fill_value=0)
    daily.index.name='date'
    daily['day_of_week'] = daily.index.dayofweek
    daily['month'] = daily.index.month
    for lag in [1,7,14,28]:
        daily[f'lag_{lag}d'] = daily.purchased_packs.shift(lag)
    for window in [7,28]:
        daily[f'prior_{window}d_mean'] = daily.purchased_packs.shift(1).rolling(window).mean()
    daily.to_csv(ROOT/'milk_daily_model_data.csv')
    features = ['day_of_week','month','lag_1d','lag_7d','lag_14d','lag_28d','prior_7d_mean','prior_28d_mean']
    usable = daily.dropna(subset=features)
    training, test = usable[usable.index<cutoff],usable[usable.index>=cutoff]
    print(f'Milk SKU {chosen}: {len(selected)} purchase rows; fitting future-date benchmarks',flush=True)
    models = {'Ridge':make_pipeline(StandardScaler(),Ridge(alpha=20)),
              'Gradient boosting':HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=7,
                          min_samples_leaf=20,l2_regularization=10,random_state=42)}
    preds = {'Seasonal naive':test.lag_7d.to_numpy()}
    for name,model in models.items():
        model.fit(training[features],training.purchased_packs)
        preds[name] = np.maximum(0,model.predict(test[features]))
    reports=[]
    actual = test.purchased_packs.to_numpy()
    for name,pred in preds.items():
        reports.append({'model':name,'mae':float(mean_absolute_error(actual,pred)),
            'rmse':float(mean_squared_error(actual,pred)**.5),'r2':float(r2_score(actual,pred)),
            'wape_pct':float(np.abs(actual-pred).sum()/max(actual.sum(),1)*100)})
    report = {'commodity':'Milk','definition':'One identified product: plain white fluid milk, one-gallon package',
        'product_id':chosen,'metadata':meta,'source':'84.51° Customer Journey study via completejourney',
        'source_url':'https://bradleyboehmke.github.io/completejourney/reference/products.html',
        'transaction_rows':len(selected),'stores':int(selected.store_id.nunique()),
        'households':int(selected.household_id.nunique()),'date_range':[str(daily.index.min().date()),str(daily.index.max().date())],
        'train_end':str(training.index.max().date()),'test_start':str(test.index.min().date()),'test_days':len(test),
        'target':'Daily packs purchased by the study household panel, aggregated across observed stores',
        'selection':'Highest training-period purchased volume among verified one-gallon plain white milk products',
        'models':reports,'best_by_test_mae':min(reports,key=lambda r:r['mae'])['model'],
        'validation':'Rolling one-day-ahead holdout; lag features use only previous observed purchases. No contemporaneous price or revenue is used as a future predictor.',
        'limitations':['Purchases cover a household panel, not total store demand.',
            'No observed inventory, expiry, spoilage, stockout flags, or procurement costs.',
            'Package count is not litres. Prices are USD, not INR.',
            'Data verifies milk type and size, but brand names and fat percentage are not supplied.',
            'This dataset cannot validate the previous hourly stockout-recovery or clearance optimizer.'],
        'predictions':[{'date':str(d.date()),'actual':float(actual[i]),**{n:float(p[i]) for n,p in preds.items()}} for i,d in enumerate(test.index)]}
    (ROOT/'milk_report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    joblib.dump({'models':models,'features':features,'report':report},ROOT/'milk_models.joblib')
    print(json.dumps({k:v for k,v in report.items() if k!='predictions'},indent=2))

if __name__=='__main__':
    build()
