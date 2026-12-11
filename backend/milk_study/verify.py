import json
from pathlib import Path
import pandas as pd
from fastapi.testclient import TestClient
from main import app
root=Path(__file__).parent
r=json.loads((root/'milk_report.json').read_text())
data=pd.read_csv(root/'milk_single_sku_transactions.csv')
assert data.product_id.nunique()==1
assert data.product_type.str.strip().eq('FLUID MILK WHITE ONLY').all()
assert data.product_category.str.strip().eq('FLUID MILK PRODUCTS').all()
assert r['train_end']<r['test_start']
assert len(r['models'])==3
with TestClient(app) as client:
    assert client.get('/api/milk/report').status_code==200
    assert client.get('/api/milk/download').status_code==200
    result=client.post('/api/milk/forecast')
    assert result.status_code==200,result.text
    predictions=result.json()['predictions']
    assert len(predictions)==7
    assert all(p['predicted_packs']>=0 for p in predictions)
    assert predictions[0]['date']>r['date_range'][1]
print('PASS: verified milk identity, single SKU, temporal split, three benchmarks, CSV download, API, seven future forecasts')
