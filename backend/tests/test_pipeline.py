"""Synthetic unit-test fixtures only. Application training never uses these records."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from ml.fetch_dataset import hourly, FEATURES
from ml.train_model import train
from ml.optimizer import optimize, backtest, feature_frame
import main


def fixture():
    rows = []
    for store in [0, 1, 2]:
        for i, dt in enumerate(pd.date_range('2024-01-01', periods=20)):
            discount = [.6, .8, 1.][i % 3]
            latent = np.array([(1+store)*(.01+(h%6)*.01)*(2-discount) for h in range(24)])
            stock = np.array([int(h in [17,18] and i%3==0) for h in range(24)])
            sales = latent*(1-stock)
            rows.append(dict(store_id=store,city_id=0,product_id=5,dt=str(dt.date()),
                management_group_id=0,first_category_id=1,second_category_id=2,third_category_id=3,
                sale_amount=float(sales.sum()),hours_sale=sales,hours_stock_status=stock,
                stock_hour6_22_cnt=int(stock[6:23].sum()),discount=discount,holiday_flag=i%7==0,
                activity_flag=0,precpt=0.,avg_temperature=20+i*.1,avg_humidity=65.,avg_wind_level=1.))
    return pd.DataFrame(rows)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.artifacts = Path(cls.tmp.name)
        cls.daily = fixture()
        with patch('ml.train_model.fetch', return_value=cls.daily), patch('ml.train_model.ARTIFACTS', cls.artifacts):
            cls.b = train()
        cls.test = pd.read_parquet(cls.artifacts/'test_hourly.parquet')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_temporal_boundary_and_single_sku(self):
        split = self.b['metrics']['split']
        self.assertLess(split['train_end'], split['test_start'])
        self.assertEqual(self.test.product_id.nunique(), 1)
        self.assertEqual(self.b['metrics']['models'][2]['monotonicity_compliance_pct'], 100)

    def test_lags_use_past_and_missing_days_are_missing(self):
        daily = self.daily[~((self.daily.store_id==0)&(self.daily.dt=='2024-01-02'))].reset_index(drop=True)
        data = hourly(daily)
        row = data[(data.store_id==0)&(data.dt==pd.Timestamp('2024-01-03'))&(data.hour==0)].iloc[0]
        self.assertTrue(pd.isna(row.lag_24h_sales))
        self.assertTrue(pd.isna(row.lag_1h_sales))
        self.assertTrue(pd.isna(row.rolling_3h_sales))
        row = data[(data.store_id==1)&(data.dt==pd.Timestamp('2024-01-01'))&(data.hour==4)].iloc[0]
        expected = self.daily.iloc[20].hours_sale[1:4].mean()
        self.assertAlmostEqual(row.rolling_3h_sales, expected)

    def test_both_monotonic_constraints(self):
        grid = feature_frame(self.b, {}, [14]*101, np.linspace(.5,1,101))
        pred = self.b['models'][-1].predict(grid)
        self.assertTrue(np.all(np.diff(pred)<=1e-9))
        grid = grid.iloc[:24].copy()
        grid['discount'] = .8
        grid['remaining_day_hours'] = np.arange(24)
        self.assertTrue(np.all(np.diff(self.b['models'][-1].predict(grid))>=-1e-9))

    def test_optimizer_accounting_and_zero_inventory(self):
        result = optimize(self.b, {'hour':14,'remaining_stock':80})
        self.assertEqual(len(result['curves']),25)
        self.assertEqual(result['surplus'], max(x['surplus'] for x in result['curves']))
        zero = optimize(self.b, {'hour':23,'remaining_stock':0})
        self.assertEqual(zero['surplus'],0)
        self.assertEqual(zero['protected_stock'],0)
        json.dumps(result, allow_nan=False)

    def test_backtest_conserves_inventory(self):
        result = backtest(self.b,self.test,{'initial_stock':75})
        for policy in result['policies']:
            sold = sum(p['sold'] for p in policy['trace'])
            self.assertAlmostEqual(sold+policy['waste'],75)
            self.assertTrue(all(p['stock']>=0 for p in policy['trace']))
        with self.assertRaises(ValueError):
            backtest(self.b,self.test,{'date':'1900-01-01'})

    def test_api_validation_and_real_bundle_contract(self):
        with patch.object(main,'initialize',return_value=None), patch.object(main,'ARTIFACTS',self.artifacts):
            main.runtime.update(bundle=self.b,status='ready',error=None)
            with TestClient(main.app) as client:
                for path in ['/api/health','/api/dataset/summary','/api/model/metrics','/api/pricing/backtest-options']:
                    self.assertEqual(client.get(path).status_code,200)
                self.assertEqual(client.post('/api/pricing/optimize',json={'hour':24}).status_code,422)
                self.assertEqual(client.post('/api/pricing/optimize',json={'remaining_stock':-1}).status_code,422)
                self.assertEqual(client.post('/api/pricing/optimize',json={'store_id':99999}).status_code,422)
                self.assertEqual(client.post('/api/pricing/optimize',json={}).status_code,200)
                self.assertEqual(client.post('/api/pricing/backtest-day',json={}).status_code,200)
                with patch.object(main,'train',return_value=self.b):
                    self.assertEqual(client.post('/api/model/retrain').status_code,200)
                main.training_lock.acquire()
                try:
                    self.assertEqual(client.post('/api/model/retrain').status_code,409)
                finally:
                    main.training_lock.release()


if __name__ == '__main__':
    unittest.main()
