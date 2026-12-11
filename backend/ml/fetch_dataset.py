"""Reproducible, two-pass single-product extraction. Never substitutes synthetic data."""
from pathlib import Path
import argparse
import json
import os
import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow as pa
from datasets import load_dataset
from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
CACHE = DATA / 'single_commodity_frn50k.parquet'
SOURCE = 'Dingdong-Inc/FreshRetailNet-50K'
REVISION = os.getenv('FRN_REVISION', 'main')
FEATURES = ['hour', 'remaining_day_hours', 'day_of_week', 'is_weekend', 'discount',
            'holiday_flag', 'activity_flag', 'avg_temperature', 'precpt', 'avg_humidity',
            'store_id', 'city_id', 'lag_1h_sales', 'lag_24h_sales', 'rolling_3h_sales']


def batches(columns=None, product_id=None, selection_stats=False):
    ds = load_dataset(SOURCE, split='train', streaming=True, revision=REVISION)
    if columns is not None:
        ds = ds.select_columns(columns)
    # Arrow batches avoid decoding millions of unrelated Python rows and hourly arrays.
    ds = ds.with_format('arrow')
    for table in ds.iter(batch_size=50000):
        if product_id is not None:
            table = table.filter(pc.equal(table['product_id'], product_id))
            if not len(table):
                continue
        if selection_stats:
            flags = pc.list_flatten(table['hours_stock_status']).to_numpy().reshape(-1,24).max(axis=1)
            table = table.drop(['hours_stock_status']).append_column('stockout', pa.array(flags))
        yield table.to_pandas()


def fetch(force=False, product_id=None):
    global REVISION
    DATA.mkdir(parents=True, exist_ok=True)
    if CACHE.exists() and not force:
        cached = pd.read_parquet(CACHE)
        if product_id is None or int(cached.product_id.iloc[0]) == product_id:
            return cached
    # Resolve once so both streaming passes use exactly the same immutable snapshot.
    REVISION = HfApi().dataset_info(SOURCE, revision=REVISION).sha
    # These IDs are anonymized. No unsupported semantic dairy label is inferred.
    stats = []
    print('Pass 1/2: scanning all training rows for eligible perishable SKU', flush=True)
    for i, frame in enumerate(batches(['product_id', 'dt', 'sale_amount', 'discount', 'hours_stock_status'], selection_stats=True)):
        frame['discounted'] = (frame.discount.gt(0) & frame.discount.lt(1)).astype(int)
        frame['positive_price'] = frame.discount.where(frame.discount.gt(0))
        stats.append(frame.groupby('product_id').agg(rows=('dt', 'size'),
                     volume=('sale_amount', 'sum'), discounted=('discounted', 'sum'),
                     stockouts=('stockout', 'sum'), price_min=('positive_price','min'),
                     price_max=('positive_price','max')))
        if i % 20 == 0:
            print(f'  scanned {(i+1)*50000:,} rows', flush=True)
    totals = pd.concat(stats).groupby(level=0).agg({'rows':'sum','volume':'sum','discounted':'sum',
                'stockouts':'sum','price_min':'min','price_max':'max'})
    (DATA / 'candidate_statistics.json').write_text(totals.to_json(orient='index'), encoding='utf-8')
    eligible = totals[(totals.discounted / totals.rows >= .15) & (totals.stockouts > 0)
                      & ((totals.price_max-totals.price_min) >= .05)]
    if product_id is not None:
        eligible = eligible.loc[eligible.index == product_id]
    if eligible.empty:
        raise ValueError('No SKU satisfies >=15% discounted rows and stockout presence.')
    # Prefer the requested full-SKU row range; never truncate or combine commodities.
    in_target = eligible[eligible.rows.between(15000,35000)]
    if product_id is None and not in_target.empty:
        eligible = in_target
    chosen = int(eligible.sort_values('volume', ascending=False).index[0])
    print(f'Pass 2/2: extracting ALL rows for product_id={chosen}', flush=True)
    pieces = []
    for i, f in enumerate(batches(product_id=chosen)):
        selected = f.loc[f.product_id == chosen].copy()
        if not selected.empty:
            pieces.append(selected)
        if i % 20 == 0:
            print(f'  extracted {sum(len(p) for p in pieces):,} matching SKU rows', flush=True)
    result = pd.concat(pieces, ignore_index=True).sort_values(['store_id', 'dt'])
    validate(result)
    tmp = CACHE.with_suffix('.tmp.parquet')
    result.to_parquet(tmp, index=False)
    tmp.replace(CACHE)
    (DATA / 'selection.json').write_text(json.dumps({
        'source': SOURCE, 'revision': REVISION, 'split': 'train', 'product_id': chosen,
        'selection': 'Highest volume among eligible SKUs in the requested 15,000–35,000 store-day range when available; >=15% positive discounted rows, stockouts, >=0.05 positive price range',
        'category_note': 'Anonymized category IDs; dairy identity cannot be established from this schema.',
        'candidate_statistics': totals.loc[chosen].to_dict(),
        'row_target_met': bool(15000 <= len(result) <= 35000)
    }, indent=2), encoding='utf-8')
    return result


def validate(frame):
    required = set(FEATURES) - {'hour', 'remaining_day_hours', 'day_of_week', 'is_weekend',
                               'lag_1h_sales', 'lag_24h_sales', 'rolling_3h_sales'}
    required |= {'dt', 'product_id', 'hours_sale', 'hours_stock_status', 'sale_amount',
                 'first_category_id', 'second_category_id', 'third_category_id'}
    if not required.issubset(frame.columns):
        raise ValueError(f'Missing columns: {required - set(frame.columns)}')
    if frame.empty or frame.product_id.nunique() != 1:
        raise ValueError('Exactly one product must be present.')
    if frame.duplicated(['store_id', 'dt']).any():
        raise ValueError('Duplicate store-day records.')
    for name in ['hours_sale', 'hours_stock_status']:
        if not frame[name].map(len).eq(24).all():
            raise ValueError(f'{name} must have 24 elements.')
    if not all(np.isin(v, [0, 1]).all() for v in frame.hours_stock_status):
        raise ValueError('Stockout flags must be binary.')


def hourly(frame):
    validate(frame)
    out = frame.loc[frame.index.repeat(24)].copy().reset_index(drop=True)
    out['hour'] = np.tile(np.arange(24), len(frame))
    out['hourly_sales'] = np.concatenate(frame.hours_sale.to_numpy()).astype(float)
    out['is_stockout'] = np.concatenate(frame.hours_stock_status.to_numpy()).astype(int)
    out = out.drop(columns=['hours_sale', 'hours_stock_status'])
    out['dt'] = pd.to_datetime(out.dt)
    out['timestamp'] = out.dt + pd.to_timedelta(out.hour, unit='h')
    out = out.sort_values(['store_id', 'timestamp']).reset_index(drop=True)
    out['remaining_day_hours'] = 23 - out.hour
    out['day_of_week'] = out.dt.dt.dayofweek
    out['is_weekend'] = out.day_of_week.ge(5).astype(int)
    # A zero price multiplier is not usable support for normal retail elasticity.
    # Keep the original daily cache intact; represent unusable price features as missing.
    out['discount'] = out.discount.where(out.discount.gt(0))
    # Timestamp joins avoid calling the previous observed row "24h" across missing days.
    lookup = out.set_index(['store_id', 'timestamp']).hourly_sales
    for hours in [1, 24]:
        idx = pd.MultiIndex.from_arrays([out.store_id, out.timestamp - pd.Timedelta(hours=hours)])
        out[f'lag_{hours}h_sales'] = lookup.reindex(idx).to_numpy()
    prior = []
    for h in [1, 2, 3]:
        idx = pd.MultiIndex.from_arrays([out.store_id, out.timestamp - pd.Timedelta(hours=h)])
        prior.append(lookup.reindex(idx).to_numpy())
    out['rolling_3h_sales'] = pd.DataFrame(np.array(prior).T).mean(axis=1).to_numpy()
    return out.sort_values(['dt', 'hour', 'store_id']).reset_index(drop=True)


def summary(frame):
    stock = np.concatenate(frame.hours_stock_status.to_numpy())
    stores = sorted(int(x) for x in frame.store_id.unique())
    result = {
        'source': SOURCE, 'product_id': int(frame.product_id.iloc[0]),
        'categories': {c: sorted(int(x) for x in frame[c].unique()) for c in
                       ['first_category_id', 'second_category_id', 'third_category_id']},
        'store_days': len(frame), 'hourly_rows': len(frame)*24, 'store_count': len(stores),
        'stores': stores, 'date_range': [str(frame.dt.min()), str(frame.dt.max())],
        'stockout_pct': float(stock.mean()*100),
        'discounted_pct': float((frame.discount.gt(0) & frame.discount.lt(1)).mean()*100),
        'nonpositive_discount_pct': float(frame.discount.le(0).mean()*100),
        'discount_distribution': [{'discount': float(k), 'rows': int(v)} for k, v in
                                  frame.discount.round(2).value_counts().sort_index().items()],
        'row_target_met': bool(15000 <= len(frame) <= 35000),
        'category_note': 'Category IDs are anonymized; the dataset does not supply a dairy product name.',
        'sample_rows': json.loads(frame.head(5).to_json(orient='records')),
    }
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--product-id', type=int)
    args = parser.parse_args()
    print(json.dumps(summary(fetch(args.force, args.product_id)), indent=2))
