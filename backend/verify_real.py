"""Run after initialization to verify the real cached dataset and API end to end."""
import json
import urllib.request
from pathlib import Path
import numpy as np
import pandas as pd
from ml.fetch_dataset import CACHE

BASE = 'http://localhost:8000'


def call(path, body=None):
    request = urllib.request.Request(BASE+path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def verify():
    daily = pd.read_parquet(CACHE)
    assert daily.product_id.nunique() == 1
    assert (daily.discount.gt(0) & daily.discount.lt(1)).mean() >= .15
    assert any(np.any(x) for x in daily.hours_stock_status)
    summary = call('/api/dataset/summary')
    metrics = call('/api/model/metrics')
    assert summary['store_days'] == len(daily)
    assert metrics['split']['train_end'] < metrics['split']['test_start']
    proposed = metrics['models'][-1]
    assert proposed['monotonicity_compliance_pct'] == 100
    prediction = call('/api/pricing/optimize', {'hour':14,'remaining_stock':80})
    assert len(prediction['curves']) == 25
    assert all(b['demand'] <= a['demand']+1e-8 for a,b in zip(prediction['curves'],prediction['curves'][1:]))
    assert prediction['surplus'] == max(c['surplus'] for c in prediction['curves'])
    result = call('/api/pricing/backtest-day', {})
    for p in result['policies']:
        assert abs(sum(h['sold'] for h in p['trace'])+p['waste']-100) < 1e-7
    report = {'product_id':summary['product_id'],'store_days':len(daily),
              'hourly_rows':summary['hourly_rows'],'store_count':summary['store_count'],
              'row_target_met':summary['row_target_met'],'models':metrics['models'],
              'checks':'Single SKU, eligibility, temporal split, 25 candidates, monotonicity, objective maximum, API, backtest conservation passed',
              'example_price':prediction['price'],'example_backtest':{k:v for k,v in result.items() if k!='policies'}}
    Path('data/verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    verify()
