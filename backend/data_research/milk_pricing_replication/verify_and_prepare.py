"""Read-only audit and provenance-preserving preparation of authors' real milk data.

Never changes the application or source workbook. Never pairs unrelated lab people
with supermarket sales, and never fabricates individual expiry timestamps.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from scipy.optimize import minimize

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'prepared'
LITRES_PER_HALF_US_GALLON=1.892705892

def metrics(y,p):
    return {'mae':float(mean_absolute_error(y,p)),'rmse':float(mean_squared_error(y,p)**.5),
            'r2':float(r2_score(y,p))}

def prepare():
    OUT.mkdir(exist_ok=True)
    manifest=json.loads((ROOT/'source_manifest.json').read_text())
    for f in manifest['files']:
        assert hashlib.sha256((ROOT/f['path']).read_bytes()).hexdigest()==f['sha256']
    workbook=ROOT/'data/rawdata_study2.xlsx'
    raw=pd.read_excel(workbook,sheet_name='2023 data')
    raw.columns=raw.columns.str.strip()
    assert not raw.duplicated(['date','upc']).any()
    assert not raw[['date','upc','units','sales','ppu']].isna().any().any()
    assert raw[['units','sales','ppu']].ge(0).all().all()
    reconciliation=float((raw.sales-raw.units*raw.ppu).abs().max())
    assert reconciliation<1e-8
    # Explicit mapping, cross-checked against raw descriptions and author code.
    mapping={81920600230:('skim','standard',None,None),81920600231:('2_percent','standard',None,None),
             81920600232:('whole','standard',None,None),81920600250:('skim','8_to_21_days',8,21),
             81920600251:('skim','0_to_3_days',0,3),81920600252:('2_percent','8_to_21_days',8,21),
             81920600253:('2_percent','0_to_3_days',0,3),81920600254:('whole','8_to_21_days',8,21),
             81920600255:('whole','0_to_3_days',0,3)}
    assert set(raw.upc)==set(mapping)
    records=[]
    for i,r in raw.iterrows():
        kind,band,lower,upper=mapping[int(r.upc)]
        date=pd.Timestamp(r.date)
        phase='pre_experiment' if date<pd.Timestamp('2023-09-12') else 'uniform_price_week' if date<pd.Timestamp('2023-09-19') else 'expiry_based_price_week'
        records.append({'date':date.date().isoformat(),'upc':str(r.upc),'milk_type':kind,
            'description':r.description,'shelf_life_band':band,'shelf_life_lower_days':lower,
            'shelf_life_upper_days':upper,'exact_expiry_timestamp':None,
            'units_sold':int(r.units),'revenue_usd':float(r.sales),'price_usd_per_half_gallon':float(r.ppu),
            'litres_sold':float(r.units*LITRES_PER_HALF_US_GALLON),
            'price_usd_per_litre':float(r.ppu/LITRES_PER_HALF_US_GALLON),
            'phase':phase,'source_file':'rawdata_study2.xlsx','source_sheet':'2023 data','source_excel_row':int(i+2)})
    field=pd.DataFrame(records)
    field.to_csv(OUT/'milk_field_sales_all_types.csv',index=False)
    selected=field[field.milk_type.eq('2_percent')].copy()
    selected.to_csv(OUT/'milk_2percent_half_gallon_sales.csv',index=False)
    assert selected.milk_type.nunique()==1
    # Laboratory participants are an independent experiment, not matching store customers.
    labraw=pd.read_csv(ROOT/'data/rawdata_study1.csv')
    lab=labraw[['Day','Session','Treatment','Subject','Round','SL','Bid']].copy()
    lab['participant_id']=lab.Session.astype(str)+'_'+lab.Subject.astype(str)
    lab['source_csv_row']=lab.index+2
    lab=lab.rename(columns={'SL':'remaining_shelf_life_days','Bid':'bid_usd_per_experiment_container'})
    lab['is_initial_round_without_shelf_life']=lab.Round.eq(1)
    lab.to_csv(OUT/'milk_lab_bids_with_provenance.csv',index=False)
    # Exclude pre-information round, missing bids, and past-label-date observations
    # for a model scoped to nonnegative remaining shelf life.
    eligible=lab[(lab.Round!=1)&lab.remaining_shelf_life_days.ge(0)&lab.bid_usd_per_experiment_container.notna()].copy()
    eligible.to_csv(OUT/'milk_lab_nonnegative_shelf_life_training.csv',index=False)
    groups=eligible.participant_id
    tr,te=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(eligible,groups=groups))
    train,test=eligible.iloc[tr],eligible.iloc[te]
    assert not set(train.participant_id)&set(test.participant_id)
    estimator=IsotonicRegression(increasing=True,out_of_bounds='clip').fit(train.remaining_shelf_life_days,train.bid_usd_per_experiment_container)
    truth=test.bid_usd_per_experiment_container.to_numpy()
    pred=estimator.predict(test.remaining_shelf_life_days)
    baseline=np.repeat(train.bid_usd_per_experiment_container.mean(),len(test))
    valuation={'target':'Observed incentivized auction bid in USD, NOT supermarket litres sold',
        'split':'80/20 held-out participants; all repeated bids by a participant remain together',
        'train_participants':train.participant_id.nunique(),'test_participants':test.participant_id.nunique(),
        'train_rows':len(train),'test_rows':len(test),
        'mean_bid_baseline':metrics(truth,baseline),'learned_monotonic_shelf_life_model':metrics(truth,pred),
        'learned_shelf_life_points':[{'days':float(d),'predicted_bid_usd':float(b)} for d,b in zip(estimator.X_thresholds_,estimator.y_thresholds_)],
        'note':'Shape constraint is a modeling prior; bid levels are learned. Information-treatment groups are pooled. This is an independent feasibility check, not replication of the paper Tobit/panel models.'}
    # Small, explicit future-date count-model feasibility check for the fixed milk type.
    dates=sorted(selected.date.unique())
    cutoff=dates[int(len(dates)*.8)]
    selected['dow']=pd.to_datetime(selected.date).dt.dayofweek
    def features(f):
        x=[np.ones(len(f)),np.log(f.price_usd_per_half_gallon.to_numpy())]
        x += [f.shelf_life_band.eq(b).astype(float).to_numpy() for b in ['0_to_3_days','8_to_21_days']]
        x += [f.dow.eq(d).astype(float).to_numpy() for d in range(1,7)]
        return np.column_stack(x)
    trf=selected[selected.date<cutoff];tef=selected[selected.date>=cutoff]
    x,y=features(trf),trf.units_sold.to_numpy(float)
    penalty=.1
    def objective(beta):
        eta=x@beta;mu=np.exp(np.clip(eta,-20,20))
        loss=np.sum(mu-y*eta)+penalty*np.sum(beta[1:]**2)
        grad=x.T@(mu-y);grad[1:]+=2*penalty*beta[1:]
        return loss,grad
    b0=np.zeros(x.shape[1]);b0[0]=np.log(max(y.mean(),.01))
    fitted=minimize(objective,b0,jac=True,method='L-BFGS-B',bounds=[(None,None),(None,0)]+[(None,None)]*(x.shape[1]-2))
    assert fitted.success,fitted.message
    p=np.exp(np.clip(features(tef)@fitted.x,-20,20))
    mean_by_band=trf.groupby('shelf_life_band').units_sold.mean()
    base=tef.shelf_life_band.map(mean_by_band).to_numpy(float)
    field_fit={'scope':'Exploratory 2% half-gallon milk daily unit-sales model; no deployment claim',
        'train_end':trf.date.max(),'test_start':cutoff,'train_dates':trf.date.nunique(),'test_dates':tef.date.nunique(),
        'train_rows':len(trf),'test_rows':len(tef),'mean_by_shelf_life_band_baseline':metrics(tef.units_sold,base),
        'poisson_price_band_weekday_model':metrics(tef.units_sold,p),
        'learned_log_price_coefficient':float(fitted.x[1]),'optimizer_converged':bool(fitted.success),
        'training_price_levels':sorted(trf.price_usd_per_half_gallon.unique()),
        'note':'Very small single-store pilot; policy week, availability and competing shelf-life alternatives confound unrestricted elasticity interpretation. Negative price sign is constrained. Test dates are not used to fit parameters.'}
    old=pd.read_excel(workbook,sheet_name='2022 data');old.columns=old.columns.str.strip()
    olddiff=(old.sales-old.units*old.ppu).abs()
    audit={'repository':manifest['repository'],'commit':manifest['commit'],'dashboard_changed':False,
        'original_workbook_sheets':pd.ExcelFile(workbook).sheet_names,
        'verified_field_data':{'rows_2023':len(field),'unique_dates':field.date.nunique(),
            'date_range':[field.date.min(),field.date.max()],'upcs':field.upc.nunique(),
            'prices_usd_per_half_gallon':sorted(field.price_usd_per_half_gallon.unique()),
            'zero_sales_rows':int(field.units_sold.eq(0).sum()),'max_revenue_reconciliation_error_usd':reconciliation,
            'two_percent_rows':len(selected),'two_percent_units':int(selected.units_sold.sum()),
            'two_percent_litres':float(selected.litres_sold.sum()),
            'shelf_bands':field.groupby('shelf_life_band').size().to_dict(),
            '2022_ppu_inconsistent_rows':int(olddiff.gt(.01).sum()),
            '2022_decision':'Excluded from prepared model table; do not repair or silently use ppu/revpunt.',
            'exact_expiry_available':False,'inventory_or_procurement_cost_available':False},
        'verified_lab_data':{'raw_rows':len(lab),'participants':lab.participant_id.nunique(),
            'missing_bid_rows':int(lab.bid_usd_per_experiment_container.isna().sum()),
            'initial_round_no_shelf_life_rows':int(lab.is_initial_round_without_shelf_life.sum()),
            'shelf_life_levels_days':sorted(lab.remaining_shelf_life_days.dropna().unique()),'eligible_nonnegative_rows':len(eligible)},
        'valuation_model_feasibility':valuation,'field_model_feasibility':field_fit,
        'decision':{'supported':'Empirical day-level milk shelf-life valuation modeling and an exploratory expiry-band/price sales prototype.',
            'not_confirmed':'Reliable 4-hour vs 5-hour litres sold, exact batch expiry, inventory-censored demand, an Indian retailer INR price response, or validated profit gain.',
            'fusion_rule':'Use lab valuation and supermarket sales as separate linked research components. There is no participant-to-sales key; no row-level merge or assigned expiry timestamp is legitimate.',
            'raw_quantity_meaning':'Field units are observed half-gallon containers sold. Lab bids are valuations, never relabeled quantities.'}}
    (OUT/'verification_report.json').write_text(json.dumps(audit,indent=2,allow_nan=False,default=lambda x:int(x) if isinstance(x,np.integer) else float(x)),encoding='utf-8')
    print(json.dumps(audit,indent=2,default=lambda x:int(x) if isinstance(x,np.integer) else float(x)))

if __name__=='__main__': prepare()
