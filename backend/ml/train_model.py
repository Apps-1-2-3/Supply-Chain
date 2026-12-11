"""Temporal benchmarks; latent stockout targets are explicitly reported as proxies."""
import json
import os
import time
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import r2_score, mean_absolute_error, mean_squared_error
from threadpoolctl import threadpool_limits
from .fetch_dataset import fetch, hourly, summary, FEATURES

ARTIFACTS = Path(__file__).resolve().parent / 'artifacts'
NAMES = ['Naive Censored', 'Unconstrained De-Censored', 'Proposed Two-Stage Monotonic']
_THREAD_LIMITER = threadpool_limits(limits=int(os.getenv('MARGINOS_THREADS', '4')))


def estimator(monotonic=False):
    cst = [(-1 if c == 'discount' else 1 if c == 'remaining_day_hours' else 0) for c in FEATURES]
    return HistGradientBoostingRegressor(max_iter=140, max_leaf_nodes=23,
        learning_rate=.075, l2_regularization=2, random_state=42,
        monotonic_cst=cst if monotonic else None)


def scores(y, pred):
    return {'r2': float(r2_score(y, pred)), 'rmse': float(mean_squared_error(y, pred)**.5),
            'mae': float(mean_absolute_error(y, pred)),
            'wape_pct': float(np.abs(y-pred).sum()/max(np.abs(y).sum(), 1e-9)*100)}


@threadpool_limits.wrap(limits=4)
def train():
    start = time.perf_counter()
    daily = fetch()
    print(f'Expanding SKU {daily.product_id.iloc[0]}: {len(daily):,} store-days', flush=True)
    data = hourly(daily)
    dates = sorted(data.dt.unique())
    if len(dates) < 10:
        raise ValueError('At least 10 distinct dates required for temporal validation.')
    cutoff = pd.Timestamp(dates[int(len(dates)*.8)])
    train_df, test = data[data.dt < cutoff].copy(), data[data.dt >= cutoff].copy()
    X = train_df[FEATURES]
    observed = train_df.is_stockout.eq(0)
    print(f'Stage 1: {observed.sum():,} in-stock training hours; future holdout starts {cutoff.date()}', flush=True)
    stage1 = estimator().fit(X[observed], train_df.loc[observed, 'hourly_sales'])
    recovered = train_df.hourly_sales.to_numpy().copy()
    recovered[~observed] = np.maximum(0, stage1.predict(X[~observed]))
    models = []
    for i, name in enumerate(NAMES):
        print(f'Training benchmark: {name}', flush=True)
        models.append(estimator(i == 2).fit(X, train_df.hourly_sales if i == 0 else recovered))
    # Only in-stock test hours have observable demand ground truth.
    test_observed = test.is_stockout.eq(0)
    evaluation = test.loc[test_observed]
    if len(evaluation) < 2:
        raise ValueError('No observable future demand for evaluation.')
    # Define stockout-prone stores from TRAINING only, avoid future-based feature selection.
    prone_stores = train_df.groupby('store_id').is_stockout.mean()
    prone_stores = prone_stores[prone_stores >= prone_stores.median()].index
    prone = evaluation.store_id.isin(prone_stores)
    rng = np.random.default_rng(42)
    contexts = test.iloc[rng.choice(len(test), min(64, len(test)), replace=False)][FEATURES]
    discounts = np.linspace(.5, 1, 25)
    grid = contexts.loc[contexts.index.repeat(25)].copy()
    grid['discount'] = np.tile(discounts, len(contexts))
    proxy = np.maximum(0, stage1.predict(test[FEATURES]))
    reports, curves = [], []
    predictions = []
    for name, model in zip(NAMES, models):
        pred = np.maximum(0, model.predict(evaluation[FEATURES]))
        predictions.append(pred)
        report = {'name': name, **scores(evaluation.hourly_sales.to_numpy(), pred)}
        truth = evaluation.loc[prone, 'hourly_sales'].to_numpy()
        report['stockout_prone_bias_pct'] = float((truth-pred[prone]).sum()/max(truth.sum(), 1e-9)*100)
        matrix = np.maximum(0, model.predict(grid)).reshape(-1, 25)
        report['monotonicity_compliance_pct'] = float((np.diff(matrix, axis=1) <= 1e-8).mean()*100)
        censored = test.is_stockout.to_numpy() == 1
        full_pred = np.maximum(0, model.predict(test[FEATURES]))
        report['latent_stockout_proxy_bias_pct'] = float((proxy[censored]-full_pred[censored]).sum()/max(proxy[censored].sum(), 1e-9)*100)
        reports.append(report)
        curves.append({'name': name, 'points': [{'discount': float(d), 'demand': float(y)} for d, y in zip(discounts, matrix.mean(axis=0))]})
    subset = evaluation.sample(min(2500, len(evaluation)), random_state=42)
    perm = permutation_importance(models[-1], subset[FEATURES], subset.hourly_sales,
                                 n_repeats=3, random_state=42, scoring='neg_mean_absolute_error')
    importance = sorted([{'feature': f, 'importance': float(v), 'std': float(s)} for f,v,s in
                        zip(FEATURES, perm.importances_mean, perm.importances_std)],
                        key=lambda x: x['importance'], reverse=True)
    sample_ids = rng.choice(len(evaluation), min(250, len(evaluation)), replace=False)
    scatter = [{'actual': float(evaluation.hourly_sales.iloc[i]),
                'predicted': float(predictions[-1][i])} for i in sample_ids]
    stock_days = test.groupby(['store_id', 'dt']).is_stockout.sum()
    key = stock_days.idxmax()
    day = test[(test.store_id == key[0]) & (test.dt == key[1])]
    latent = np.maximum(0, stage1.predict(day[FEATURES]))
    recovery = [{'hour': int(r.hour), 'observed': float(r.hourly_sales),
                 'recovered': float(latent[i] if r.is_stockout else r.hourly_sales),
                 'is_stockout': int(r.is_stockout)} for i, (_, r) in enumerate(day.iterrows())]
    defaults = train_df[FEATURES].median().to_dict()
    default_store = int(train_df.store_id.mode().iloc[0])
    defaults['store_id'] = default_store
    defaults['city_id'] = int(train_df.loc[train_df.store_id == default_store, 'city_id'].iloc[0])
    # Retail conversion is an explicit scenario assumption, not inferred physical units.
    positive = train_df.loc[observed & train_df.hourly_sales.gt(0), 'hourly_sales']
    unit_scale = float(5/max(positive.median(), .01))
    # Calibrate protection uncertainty on an inner TRAINING window, never the outer test set.
    inner_cut = pd.Timestamp(sorted(train_df.dt.unique())[int(train_df.dt.nunique()*.8)])
    inner_train = train_df[(train_df.dt < inner_cut) & train_df.is_stockout.eq(0)]
    inner_val = train_df[(train_df.dt >= inner_cut) & train_df.is_stockout.eq(0)]
    calibration = estimator().fit(inner_train[FEATURES], inner_train.hourly_sales)
    residual_sigma = float(np.std(inner_val.hourly_sales-calibration.predict(inner_val[FEATURES])))
    manifest = {'features': FEATURES, 'defaults': defaults, 'unit_scale': unit_scale,
                'residual_sigma': residual_sigma,
                'discount_support': [float(train_df.discount.min()), float(train_df.discount.max())],
                'store_city': {str(int(k)): int(v) for k,v in train_df.groupby('store_id').city_id.first().items()}}
    metrics = {'models': reports, 'feature_importances': importance, 'scatter': scatter,
               'elasticity': curves, 'recovery': recovery, 'recovery_day': str(key[1].date()),
               'split': {'train_start': str(pd.Timestamp(dates[0]).date()),
                         'train_end': str(train_df.dt.max().date()),
                         'test_start': str(cutoff.date()), 'test_end': str(test.dt.max().date()),
                         'train_rows': len(train_df), 'test_rows': len(test),
                         'observed_test_rows': len(evaluation)},
               'evaluation_note': 'R²/RMSE/MAE/WAPE use only in-stock future hours. True demand during stockouts is unobserved. Positive signed bias denotes underestimation. Latent stockout bias uses Stage-1 predictions as a proxy, not ground truth.',
               'limitations': ['Observational discount associations are not causal price elasticities.',
                  'Teacher imputation has uncertainty and assumes censoring is conditionally explainable.',
                  'Monotonic trees are non-increasing step functions, not guaranteed smooth curves.',
                  'remaining_day_hours is determined by hour; its constraint holds with other inputs fixed.',
                  'Validation uses rolling one-hour predictions with previously observed sales, not a day-ahead forecast.',
                  'Protection uncertainty is calibrated on a chronological inner training window, independent of the outer test set.'],
               'trained_at': pd.Timestamp.now(tz='UTC').isoformat(),
               'training_seconds': round(time.perf_counter()-start, 2)}
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    print('Saving model bundle, held-out rows and measured metrics', flush=True)
    # Bundle is the runtime source of truth; atomic replacement prevents mixed model generations.
    bundle = {'stage1': stage1, 'models': models, 'manifest': manifest, 'metrics': metrics,
              'summary': summary(daily)}
    test.to_parquet(ARTIFACTS / 'test_hourly.parquet', index=False)
    temporary = ARTIFACTS / 'bundle.tmp'
    joblib.dump(bundle, temporary)
    os.replace(temporary, ARTIFACTS / 'bundle.joblib')
    tmp = ARTIFACTS / 'metrics.tmp'
    tmp.write_text(json.dumps(metrics, indent=2, allow_nan=False), encoding='utf-8')
    os.replace(tmp, ARTIFACTS / 'metrics.json')
    return bundle


if __name__ == '__main__':
    print(json.dumps(train()['metrics'], indent=2))
