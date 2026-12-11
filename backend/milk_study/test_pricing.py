import unittest
from fastapi.testclient import TestClient
from main import app
from milk_study.pricing import PricingScenario, optimize_scenario
from milk_study.customer_demand import learned_evidence

class PricingTests(unittest.TestCase):
    def test_learned_customer_response_and_support(self):
        e=learned_evidence()
        self.assertAlmostEqual(e['log_price_coefficient'],-.6341310973890434,places=5)
        self.assertLess(e['heldout_mae_containers'],e['baseline_mae_containers'])
        self.assertLess(e['train_end'],e['test_start'])
        r=optimize_scenario(PricingScenario(expiry_hours=48,baseline_lph=.2))
        self.assertLess(r['full_price']['sold_litres'],80)
        self.assertLess(r['full_price']['profit'],1760)
        self.assertTrue(r['best']['within_observed_price_support'])
        self.assertTrue(any(not p['within_observed_price_support'] for p in r['curve']))
        self.assertEqual(r['best']['profit'],max(p['profit'] for p in r['curve'] if p['within_observed_price_support']))

    def test_demand_calibration_not_guaranteed_sellout(self):
        a=optimize_scenario(PricingScenario(baseline_lph=.2))
        b=optimize_scenario(PricingScenario(baseline_lph=.4))
        for x,y in zip(a['curve'],b['curve']):
            self.assertAlmostEqual(y['demand_litres'],2*x['demand_litres'])
            self.assertLessEqual(x['sold_litres'],x['demand_litres'])
            self.assertLessEqual(x['sold_litres'],80)
        # Manual sliders do not silently override the fitted response in learned mode.
        c=optimize_scenario(PricingScenario(baseline_lph=.2,elasticity=4,freshness_floor=.9))
        self.assertEqual(a['full_price']['demand_litres'],c['full_price']['demand_litres'])
        manual=optimize_scenario(PricingScenario(demand_mode='assumption'))
        self.assertNotIn('demand_evidence',manual)

    def test_accounting_and_optimum(self):
        r=optimize_scenario(PricingScenario())
        self.assertEqual(len(r['curve']),25)
        self.assertEqual(r['best']['profit'],max(p['profit'] for p in r['curve'] if p['within_observed_price_support']))
        for p in r['curve']:
            self.assertAlmostEqual(p['sold_litres']+p['waste_litres'],80)
            self.assertAlmostEqual(p['profit'],p['revenue']-p['procurement_cost']-p['disposal_cost'])
        for a,b in zip(r['curve'],r['curve'][1:]):
            self.assertGreaterEqual(a['demand_litres'],b['demand_litres'])
    def test_expiry_horizon(self):
        for hours in [4,5,24,48]:
            r=optimize_scenario(PricingScenario(expiry_hours=hours))
            self.assertGreaterEqual(r['best']['gain_vs_full_price'],-1e-8)
        a=optimize_scenario(PricingScenario(expiry_hours=4))
        b=optimize_scenario(PricingScenario(expiry_hours=48))
        self.assertLess(a['full_price']['demand_litres'],b['full_price']['demand_litres'])
    def test_edge_cases(self):
        r=optimize_scenario(PricingScenario(expiry_hours=0))
        self.assertIsNone(r['recommendation_price'])
        self.assertEqual(r['best']['sold_litres'],0)
        self.assertEqual(r['best']['profit'],-80*(38+8))
        r=optimize_scenario(PricingScenario(stock_litres=0))
        self.assertEqual(r['best']['profit'],0)
        self.assertIsNone(r['recommendation_price'])
    def test_api(self):
        with TestClient(app) as c:
            self.assertEqual(c.post('/api/milk/optimize',json={}).status_code,200)
            for body in [{'expiry_hours':-1},{'mrp':0},{'stock_litres':-2},{'elasticity':9}]:
                self.assertEqual(c.post('/api/milk/optimize',json=body).status_code,422)
            self.assertEqual(c.get('/api/milk/pricing-audit').status_code,200)
            self.assertEqual(c.get('/api/milk/demand-evidence').status_code,200)
            self.assertEqual(c.get('/api/milk/pricing-study/download').status_code,200)
            self.assertEqual(c.post('/api/milk/optimize',json={'expiry_hours':73}).status_code,422)

    def test_whole_packets_and_financials(self):
        for size in [500,1000]:
            s=PricingScenario(pack_size_ml=size,stock_litres=5,baseline_lph=10)
            r=optimize_scenario(s)
            for p in r['curve']:
                for key in ['demand_packs','sold_packs','waste_packs','price_per_pack']:
                    self.assertIsInstance(p[key],int)
                self.assertEqual(p['sold_packs']+p['waste_packs'],5000//size)
                self.assertEqual(p['sold_packs'],min(5000//size,p['demand_packs']))
                self.assertLessEqual(p['sold_litres'],p['demand_litres']+1e-9)
                self.assertEqual(p['revenue'],p['sold_packs']*p['price_per_pack'])
                self.assertEqual(p['profit'],p['revenue']-s.cost*5-s.disposal*p['waste_litres'])
            self.assertGreaterEqual(r['best']['profit'],r['full_price']['profit'])
        # A demand forecast below one packet cannot create fractional sales revenue.
        r=optimize_scenario(PricingScenario(baseline_lph=.01))
        self.assertTrue(all(p['sold_packs']==0 and p['revenue']==0 for p in r['curve']))

    def test_packet_validation_and_small_price_grid(self):
        with TestClient(app) as c:
            for body in [{'stock_litres':4.9},{'pack_size_ml':500,'stock_litres':4.9},{'pack_size_ml':250},{'mrp':60.5}]:
                self.assertEqual(c.post('/api/milk/optimize',json=body).status_code,422)
            response=c.post('/api/milk/optimize',json={'pack_size_ml':500,'stock_litres':4.5,'mrp':2})
            self.assertEqual(response.status_code,200)
            r=response.json()
            self.assertEqual(len(r['curve']),1)
            self.assertEqual(r['curve'][0]['sold_packs']+r['curve'][0]['waste_packs'],9)
if __name__=='__main__': unittest.main()
