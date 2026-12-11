import json
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
import pandas as pd
import joblib
import numpy as np
from threadpoolctl import threadpool_limits
from .pricing import PricingScenario, optimize_scenario
from .customer_demand import learned_evidence, ROOT as PRICING_SOURCE
router=APIRouter(prefix='/api/milk')
ROOT=Path(__file__).parent
@router.post('/optimize')
def optimize(state:PricingScenario):
    return optimize_scenario(state)

@router.get('/demand-evidence')
def demand_evidence():
    return learned_evidence()

@router.get('/pricing-study/download')
def pricing_study_download():
    return FileResponse(PRICING_SOURCE/'prepared'/'milk_2percent_half_gallon_sales.csv',media_type='text/csv',filename='milk_price_demand_shelf_life.csv')

@router.get('/pricing-audit')
def pricing_audit():
    path=ROOT/'pricing_data_audit.json'
    if not path.exists(): raise HTTPException(503,'Run the source audit first.')
    return json.loads(path.read_text(encoding='utf-8'))
@router.get('/report')
def report():
    path=ROOT/'milk_report.json'
    if not path.exists(): raise HTTPException(503,'Run the milk study preparation scripts first.')
    return json.loads(path.read_text(encoding='utf-8'))
@router.get('/download')
def download():
    report()
    return FileResponse(ROOT/'milk_single_sku_transactions.csv',media_type='text/csv',filename='milk_single_commodity.csv')
@router.post('/forecast')
@threadpool_limits.wrap(limits=4)
def forecast():
    report()
    bundle=joblib.load(ROOT/'milk_models.joblib')
    daily=pd.read_csv(ROOT/'milk_daily_model_data.csv',parse_dates=['date'])
    history=daily.purchased_packs.tolist()
    predictions=[]
    for step in range(1,8):
        date=daily.date.max()+pd.Timedelta(days=step)
        row={'day_of_week':date.dayofweek,'month':date.month}
        row.update({f'lag_{lag}d':history[-lag] for lag in [1,7,14,28]})
        row.update({f'prior_{w}d_mean':float(np.mean(history[-w:])) for w in [7,28]})
        value=max(0,float(bundle['models']['Ridge'].predict(pd.DataFrame([row])[bundle['features']])[0]))
        predictions.append({'date':str(date.date()),'predicted_packs':value})
        history.append(value)
    return {'predictions':predictions,'model':'Ridge','note':'Recursive historical panel purchase forecasts; not current market demand.'}
