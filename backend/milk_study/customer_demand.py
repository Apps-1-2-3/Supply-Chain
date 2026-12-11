"""Fit only on the verified milk pilot's training dates. No dashboard assumptions fitted."""
from functools import lru_cache
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
from scipy.optimize import minimize

ROOT=Path(__file__).resolve().parents[1]/'data_research'/'milk_pricing_replication'

@lru_cache(maxsize=1)
def learned_evidence():
    path=ROOT/'prepared'/'milk_2percent_half_gallon_sales.csv'
    data=pd.read_csv(path)
    if not data.milk_type.eq('2_percent').all():
        raise ValueError('Customer demand source must contain only the verified 2% milk type.')
    data['dow']=pd.to_datetime(data.date).dt.dayofweek
    dates=sorted(data.date.unique());cut=dates[int(len(dates)*.8)]
    train,test=data[data.date<cut],data[data.date>=cut]
    def x(f):
        return np.column_stack([np.ones(len(f)),np.log(f.price_usd_per_half_gallon),
            f.shelf_life_band.eq('0_to_3_days').astype(float),
            f.shelf_life_band.eq('8_to_21_days').astype(float),
            *[f.dow.eq(d).astype(float) for d in range(1,7)]])
    X,y=x(train),train.units_sold.to_numpy(float)
    def loss(b):
        eta=X@b;mu=np.exp(np.clip(eta,-20,20))
        grad=X.T@(mu-y);grad[1:]+=.2*b[1:]
        return float(np.sum(mu-y*eta)+.1*np.sum(b[1:]**2)),grad
    start=np.zeros(X.shape[1]);start[0]=np.log(max(y.mean(),.01))
    fit=minimize(loss,start,jac=True,method='L-BFGS-B',bounds=[(None,None),(None,0)]+[(None,None)]*8)
    if not fit.success: raise ValueError('Milk demand fit failed: '+str(fit.message))
    pred=np.exp(np.clip(x(test)@fit.x,-20,20))
    naive=test.shelf_life_band.map(train.groupby('shelf_life_band').units_sold.mean()).to_numpy()
    lab=pd.read_csv(ROOT/'prepared'/'milk_lab_nonnegative_shelf_life_training.csv')
    control=lab[lab.Treatment.eq('Control')]
    wtp=[{'remaining_days':float(day),'median_bid_usd':float(f.bid_usd_per_experiment_container.median()),
          'mean_bid_usd':float(f.bid_usd_per_experiment_container.mean()),'observations':len(f)}
         for day,f in control.groupby('remaining_shelf_life_days')]
    near=train[train.shelf_life_band.eq('0_to_3_days')]
    return {'log_price_coefficient':float(fit.x[1]),'near_expiry_log_factor':float(fit.x[2]),
        'near_expiry_relative_demand':float(np.exp(fit.x[2])),
        'model':'Penalized Poisson: price + shelf-life band + weekday',
        'train_rows':len(train),'test_rows':len(test),'test_dates':test.date.nunique(),
        'train_end':train.date.max(),'test_start':cut,
        'heldout_mae_containers':float(np.abs(test.units_sold.to_numpy()-pred).mean()),
        'baseline_mae_containers':float(np.abs(test.units_sold.to_numpy()-naive).mean()),
        'source_reference_price_usd':2.59,
        'near_expiry_price_support_usd':[float(near.price_usd_per_half_gallon.min()),float(near.price_usd_per_half_gallon.max())],
        'source_rows_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'source_url':'https://github.com/aaronadalja/dynamic-milk-pricing-replication-1',
        'willingness_to_pay':wtp,'wtp_participants':control.participant_id.nunique(),
        'wtp_note':'Observed control-group auction bids in USD per study container, not a probability that an Indian customer will buy at a rupee price. Not multiplied into sales a second time.',
        'limitations':['56 total daily pilot records; only six future test dates and one differentiated-price date in training.',
           'Near-expiry milk competed with fresher alternatives in the source store; its relative demand may differ when no fresher milk is available.',
           'The negative price sign is a model constraint; the coefficient magnitude is fitted from sales.',
           'Price and shelf-life group associations do not establish a causal price intervention effect.',
           'No evidence distinguishes freshness preference at four versus five hours; both belong to the observed 0–3-day group.',
           'Normal store sales rate and mapping of Indian MRP to the study reference price remain retailer calibration assumptions.']}

def demand_at_price(price,mrp,hours,normal_lph):
    e=learned_evidence()
    # Preserve only learned relative response. MRP maps to study reference, NOT FX conversion.
    equivalent=e['source_reference_price_usd']*price/mrp
    ratio=np.exp(e['near_expiry_log_factor']+e['log_price_coefficient']*np.log(equivalent/e['source_reference_price_usd']))
    # Constant-rate prorating of daily evidence is explicit; no learned sub-day freshness effect.
    demand=float(normal_lph*hours*ratio)
    support=e['near_expiry_price_support_usd']
    return demand,{'study_equivalent_price_usd':float(equivalent),'relative_demand':float(ratio),
                   'within_observed_price_support':bool(support[0]-1e-9<=equivalent<=support[1]+1e-9)}
