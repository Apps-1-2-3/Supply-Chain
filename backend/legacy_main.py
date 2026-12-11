import asyncio
from contextlib import asynccontextmanager
from datetime import date as CalendarDate
from threading import Lock
import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ConfigDict
from ml.train_model import ARTIFACTS, train
from ml.optimizer import optimize, backtest

runtime = {'bundle': None, 'status': 'starting', 'error': None}
training_lock = Lock()


def initialize():
    if not training_lock.acquire(blocking=False):
        raise RuntimeError('Training already in progress')
    try:
        runtime.update(status='training', error=None)
        if (ARTIFACTS / 'metrics.json').exists() and (ARTIFACTS / 'bundle.joblib').exists():
            bundle = joblib.load(ARTIFACTS / 'bundle.joblib')
        else:
            bundle = train()
        runtime.update(bundle=bundle, status='ready')
    except Exception as exc:
        runtime.update(status='error', error=str(exc))
    finally:
        training_lock.release()


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(asyncio.to_thread(initialize))
    yield
    if not task.done():
        task.cancel()


app = FastAPI(title='MarginOS', version='1.0.0', lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:3000', 'http://127.0.0.1:3000'],
                   allow_methods=['GET', 'POST'], allow_headers=['*'])


def bundle():
    if runtime['bundle'] is None:
        raise HTTPException(503, detail={'status': runtime['status'], 'error': runtime['error']})
    return runtime['bundle']


class PricingState(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    hour: int = Field(14, ge=0, le=23)
    remaining_stock: float = Field(80, ge=0, le=10000)
    avg_temperature: float = Field(25, ge=-10, le=55)
    precpt: float = Field(0, ge=0, le=200)
    holiday_flag: int = Field(0, ge=0, le=1)
    store_id: int | None = None
    date: CalendarDate | None = None
    base_mrp: float = Field(60, gt=0, le=10000)
    procurement_cost: float = Field(38, ge=0, le=10000)
    disposal_cost: float = Field(8, ge=0, le=10000)
    lag_1h_sales: float | None = Field(None, ge=0)
    lag_24h_sales: float | None = Field(None, ge=0)
    rolling_3h_sales: float | None = Field(None, ge=0)


class BacktestState(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    date: CalendarDate | None = None
    store_id: int | None = None
    initial_stock: float = Field(100, gt=0, le=10000)


def checked_state(state, b):
    data = state.model_dump(exclude_none=True, mode='json')
    if 'store_id' in data and str(data['store_id']) not in b['manifest']['store_city']:
        raise HTTPException(422, 'Store is outside this single-commodity training set.')
    return data


@app.get('/api/health')
def health():
    return {'status': runtime['status'], 'error': runtime['error'], 'serving_model': runtime['bundle'] is not None}


@app.get('/api/dataset/summary')
def dataset_summary():
    return bundle()['summary']


@app.get('/api/model/metrics')
def model_metrics():
    return bundle()['metrics']


@app.post('/api/model/retrain')
def retrain():
    if not training_lock.acquire(blocking=False):
        raise HTTPException(409, 'A training run is already active.')
    runtime.update(status='training', error=None)
    try:
        updated = train()
        runtime.update(bundle=updated, status='ready')
        return updated['metrics']
    except Exception as exc:
        runtime.update(status='error', error=str(exc))
        raise HTTPException(500, str(exc)) from exc
    finally:
        training_lock.release()


@app.post('/api/pricing/optimize')
def pricing(state: PricingState):
    b = bundle()
    return optimize(b, checked_state(state, b))


@app.get('/api/pricing/backtest-options')
def options():
    bundle()
    test = pd.read_parquet(ARTIFACTS / 'test_hourly.parquet', columns=['dt', 'store_id'])
    pairs = test.groupby(['dt', 'store_id']).size()
    return [{'date': str(d.date()), 'store_id': int(s)} for (d,s), n in pairs.items() if n == 24]


@app.post('/api/pricing/backtest-day')
def backtest_day(state: BacktestState):
    b = bundle()
    try:
        return backtest(b, pd.read_parquet(ARTIFACTS / 'test_hourly.parquet'), checked_state(state, b))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
