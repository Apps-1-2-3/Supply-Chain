from statistics import NormalDist
import numpy as np
import pandas as pd
from .fetch_dataset import FEATURES
from threadpoolctl import threadpool_limits


def feature_frame(bundle, state, hours, discounts):
    manifest = bundle['manifest']
    rows = []
    for hour, discount in zip(hours, discounts):
        row = dict(manifest['defaults'])
        row.update({k: v for k, v in state.items() if k in FEATURES})
        row.update(hour=int(hour), remaining_day_hours=23-int(hour), discount=float(discount))
        if 'store_id' in state:
            row['city_id'] = manifest['store_city'][str(int(state['store_id']))]
        if state.get('date'):
            dow = pd.Timestamp(state['date']).dayofweek
            row.update(day_of_week=dow, is_weekend=int(dow >= 5))
        rows.append(row)
    return pd.DataFrame(rows)[FEATURES]


@threadpool_limits.wrap(limits=4)
def optimize(bundle, state):
    hour = int(state.get('hour', 14))
    inventory = float(state.get('remaining_stock', 80))
    mrp = float(state.get('base_mrp', 60))
    procurement = float(state.get('procurement_cost', 38))
    disposal = float(state.get('disposal_cost', 8))
    scale = bundle['manifest']['unit_scale']
    discounts = np.linspace(.5, 1, 25)
    # Optimize sales through expiry, reporting current-hour demand separately.
    hours = np.tile(np.arange(hour, 24), 25)
    ds = np.repeat(discounts, 24-hour)
    X = feature_frame(bundle, state, hours, ds)
    demand = np.maximum(0, bundle['models'][-1].predict(X)).reshape(25, -1)*scale
    naive = np.maximum(0, bundle['models'][0].predict(X)).reshape(25, -1)*scale
    peak_hours = [h for h in [9, 16, 17, 18, 19] if h > hour]
    if peak_hours:
        peak_x = feature_frame(bundle, state, peak_hours, np.ones(len(peak_hours)))
        mu = float(np.maximum(0, bundle['models'][-1].predict(peak_x)).sum()*scale)
        sigma = float(bundle['manifest']['residual_sigma']*scale*len(peak_hours)**.5)
    else:
        mu = sigma = 0.
    temperature = float(state.get('avg_temperature', 25))
    spoilage = float(np.clip((temperature-18)*.012, 0, .35))
    effective_disposal = disposal*(1+spoilage)
    curves = []
    for i, d in enumerate(discounts):
        z = NormalDist().inv_cdf(float(np.clip(1-d, 1e-6, 1-1e-6)))
        protected = max(0, int(np.floor(mu+z*sigma))) if peak_hours and d < 1 else 0
        # Future peak stock is held for full-price buyers, rather than sold at clearance now.
        high_sold = min(inventory, protected, mu) if d < 1 else 0.
        low_demand = float(demand[i].sum())
        if high_sold:
            peak_mask = np.isin(np.arange(hour, 24), peak_hours)
            low_demand = float(demand[i][~peak_mask].sum()) + max(0, float(demand[i][peak_mask].sum())-high_sold)
        low_sold = min(max(0, inventory-high_sold), low_demand)
        waste = max(0, inventory-high_sold-low_sold)
        revenue = float(mrp*(d*low_sold+high_sold))
        surplus = revenue-procurement*inventory-effective_disposal*waste
        curves.append({'discount': float(d), 'price': float(d*mrp),
                       'demand': float(demand[i, 0]), 'remaining_day_demand': float(demand[i].sum()),
                       'naive_demand': float(naive[i, 0]), 'surplus': float(surplus),
                       'revenue': revenue, 'waste': float(waste), 'protected_stock': protected,
                       'high_price_sales': float(high_sold)})
    best = max(curves, key=lambda x: (x['surplus'], x['discount']))
    support = bundle['manifest']['discount_support']
    return {**best, 'curves': curves, 'profit_margin_pct': best['surplus']/max(best['revenue'], 1e-9)*100,
            'spoilage_risk_pct': best['waste']/max(inventory, 1)*100,
            'spill_risk_pct': max(0, mu-inventory)/max(mu, 1)*100,
            'censoring_bias_pct': max(0, best['demand']-best['naive_demand'])/max(best['demand'], 1e-9)*100,
            'weather_spoilage_multiplier': 1+spoilage,
            'channel': 'Protect peak / controlled clearance' if best['protected_stock'] else 'Open retail sales',
            'unit_scale': scale, 'training_discount_support': support,
            'extrapolation': bool(best['discount'] < support[0] or best['discount'] > support[1]),
            'assumptions': 'Normalized sales mapped to retail units. Full-day scenarios hold lag features fixed; weather raises disposal exposure. Procurement is sunk for this batch. Protection adds full-price peak sales to the supplied single-price surplus formula.'}


@threadpool_limits.wrap(limits=4)
def backtest(bundle, test, state):
    day_str = state.get('date') or str(test.dt.min().date())
    store = state.get('store_id')
    days = test[test.dt == pd.Timestamp(day_str)]
    if store is None and len(days):
        store = int(days.store_id.iloc[0])
    day = days[days.store_id == store].sort_values('hour')
    if len(day) != 24:
        raise ValueError('Choose a held-out date and store with all 24 hours.')
    stock = float(state.get('initial_stock', 100))
    scale = bundle['manifest']['unit_scale']
    # Common independent Stage-1 evaluation oracle; no replay of observed discounted sales as causal truth.
    expanded = day.loc[day.index.repeat(25), FEATURES].copy()
    expanded['discount'] = np.tile(np.linspace(.5, 1, 25), 24)
    oracle = np.maximum(0, bundle['stage1'].predict(expanded)).reshape(24, 25)*scale
    policies = []
    for name in ['Static Full Price', 'Fixed EOD Clearance', 'MarginOS ML Engine']:
        remaining, revenue, spills, trace, sold_history = stock, 0., 0., [], []
        spill_hours = 0
        for t, (_, row) in enumerate(day.iterrows()):
            context = {k: float(row[k]) for k in FEATURES if pd.notna(row[k])}
            context.update(hour=t, remaining_stock=remaining)
            # Counterfactual recent-sales lags are recursive, never future observed sales.
            if sold_history:
                context['lag_1h_sales'] = sold_history[-1]/scale
                context['rolling_3h_sales'] = float(np.mean(sold_history[-3:]))/scale
            recommendation = optimize(bundle, context) if name == 'MarginOS ML Engine' else None
            d = recommendation['discount'] if recommendation else (.7 if name == 'Fixed EOD Clearance' and t >= 18 else 1.)
            demand = float(np.interp(d, np.linspace(.5, 1, 25), oracle[t]))
            protection = recommendation['protected_stock'] if recommendation and t not in [9,16,17,18,19] else 0
            available = max(0, remaining-min(remaining, protection)) if d < 1 else remaining
            sold = min(available, demand)
            if t in [9,16,17,18,19]:
                spills += max(0, demand-sold)
                spill_hours += int(demand-sold > 1e-9)
            remaining -= sold
            revenue += sold*d*60
            sold_history.append(sold)
            trace.append({'hour': t, 'discount': d, 'sold': sold, 'stock': remaining})
        policies.append({'name': name, 'profit': revenue-38*stock-8*remaining,
                         'waste': remaining, 'peak_unmet_units': spills, 'peak_stockout_hours': spill_hours,
                         'revenue': revenue, 'trace': trace})
    a, _, b = policies
    return {'date': day_str, 'store_id': int(store), 'policies': policies,
            'profit_gain': b['profit']-a['profit'],
            'waste_reduction_pct': (a['waste']-b['waste'])/max(a['waste'], 1e-9)*100,
            'peak_unmet_prevented': a['peak_unmet_units']-b['peak_unmet_units'],
            'peak_stockouts_prevented': a['peak_stockout_hours']-b['peak_stockout_hours'],
            'note': 'Model-based counterfactual simulation on real held-out contexts, not causal historical profit. All policies share the Stage-1 demand oracle. INR prices and physical unit conversion are scenario assumptions. Gains can be negative.'}
