# MarginOS — Predictive Dynamic Pricing Engine for Perishable Retail

Local Python + Next.js research application for **Semester VII, Global Supply Chain Management, IM375TGN, Unit IV**. No Docker or Kubernetes.

## Run locally (Windows PowerShell)

Prerequisites: Python 3.11+ and Node.js 20.9+ with npm. Allow disk space and network access for the initial scan of 4.5 million training records. The first run can take several minutes or longer depending on bandwidth; cached runs avoid rescanning Hugging Face.

Terminal 1, from this directory:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Terminal 2:

```powershell
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). API documentation: [http://localhost:8000/docs](http://localhost:8000/docs).

The API starts immediately, then initializes data/models in a background thread. `/api/health` reports `starting`, `training`, `ready`, or `error`; model-dependent endpoints return HTTP 503 until ready. The dashboard polls readiness. During a retrain, the previous model remains available. Do not run multiple backend workers or multiple training processes against the same artifact directory. `--reload` is convenient for development; omit it for a classroom session so source changes cannot interrupt initialization.

Optional: copy `frontend/.env.example` to `.env.local` to change the API URL. CORS permits localhost/127.0.0.1 port 3000. If Next.js selects another port, free port 3000 or update the CORS allowlist.

## Real data ingestion

Source: [Dingdong-Inc/FreshRetailNet-50K](https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-50K), training split, CC BY 4.0. See the dataset card and associated paper for attribution and normalization details. **MarginOS never substitutes synthetic data for application training.** Synthetic data exists only in isolated unit tests.

```powershell
cd backend
python -m ml.fetch_dataset
python -m ml.train_model
```

The extractor uses `datasets.load_dataset(..., split="train", streaming=True)` in two complete passes. Pass one aggregates volume, discount incidence and stockout presence for every product. Pass two extracts **every store-day** for the highest-volume product in the requested 15,000–35,000 store-day range (when an eligible product exists there), with at least 15% positive discounted days, stockout events, and a positive-price multiplier range of at least 0.05. Nonpositive multipliers do not count as evidence of usable discount variation; they remain in the daily cache and become missing price features in modeling. All candidate statistics are retained in `backend/data/candidate_statistics.json`. A Parquet cache is written immediately to `backend/data/single_commodity_frn50k.parquet`. Selection provenance is written to `backend/data/selection.json`. New extractions resolve the dataset revision to one immutable commit before either pass. Subsequent training reads this local cache.

The schema anonymizes category and product IDs. It does **not** establish a dairy product name. The app reports the exact category hierarchy rather than inventing a commodity identity. The requested 15,000–35,000 store-day range is prioritized during selection, never achieved by truncation or combining SKUs: actual counts and `row_target_met` are reported. To select a known verified product instead, use `python -m ml.fetch_dataset --force --product-id ID`, then retrain. The requested ID must meet the eligibility rules, including the positive-price variation safeguard. For reproducibility against a particular upstream version, set `$env:FRN_REVISION="<dataset commit SHA>"` before fetching.

## Methodology

Verified local run (10 December 2026): SKU **70**, category IDs **4 / 28 / 81**, **371 stores**, **33,390 store-days**, **801,360 hourly observations**. Dataset revision: `c374e85975c82816c495acfa904cc55ab14a47d3`. Training dates are 28 March–7 June 2024; test dates are 8–25 June 2024. The primary benchmark evaluates **95,054 observable future in-stock hours**. Training took 62.53 seconds on this machine after caching.

| Model | Future in-stock R² | RMSE | Stockout-prone signed bias | Monotonicity |
|---|---:|---:|---:|---:|
| Naive Censored | 0.3837 | 0.21775 | 22.44% | 94.08% |
| Unconstrained De-Censored | 0.4210 | 0.21105 | 12.41% | 97.20% |
| Proposed Two-Stage Monotonic | 0.4250 | 0.21033 | 11.50% | 100% |

These are measured results, not acceptance thresholds or promises. The proposed model has slightly worse MAE/WAPE than the unconstrained recovered model. Full results are in `backend/ml/artifacts/metrics.json`; end-to-end checks are in `backend/data/verification.json`. SKU 267 was rejected because its multipliers were only 0 and 1; SKU 4 was outside the requested store-day range. Their small extracted caches are retained locally for audit.

1. Expand each store-day's 24 hourly arrays; `1` means stockout. Create calendar, weather, discount and inventory-horizon features. Past sales lags use exact timestamp joins within each store; missing calendar hours remain missing. The three-hour rolling mean uses **only prior hours**.
2. Split by unique calendar dates: the first 80% train, final 20% test. No test targets enter training, feature defaults, unit scaling, or protection calibration. Rolling one-hour evaluation can use previously observed test-hour sales, as a real next-hour prediction would; it is not a day-ahead claim. Daily mean weather and daily discount are supplied scenario inputs; real deployment would need forecasts or intraday observations.
3. Fit Stage 1 only on in-stock training hours. Replace stockout training targets with its nonnegative predictions. Stage 1 assumes uncensored examples explain censored conditions; stockouts can be informative, so this recovery is uncertain.
4. Fit the three benchmarks on identical training dates and evaluate on identical observable future hours. The proposed Stage-2 HistGradientBoostingRegressor constrains `discount` to −1 and `remaining_day_hours` to +1. Stores/cities are numeric anonymized identifiers, which is a modeling limitation.
5. Report R², RMSE, MAE, WAPE, signed underestimation bias for training-defined stockout-prone stores, grid-based monotonicity compliance, permutation importance, scatter points, and a recovery example. Feature importance is the change in held-out MAE after permutation; negative values are preserved. Monotonicity is tested across 64 future contexts and 25 candidate discounts, holding other inputs fixed.

**Ground truth matters:** true lost demand during stockouts is unavailable. Primary test metrics therefore use only in-stock hours. `stockout_prone_bias_pct` measures in-stock hours in stores identified as stockout-prone from training. `latent_stockout_proxy_bias_pct` compares forecasts to Stage-1 estimates at censored test hours and is explicitly a **proxy**. It is not independent evidence that Stage 1 recovered true demand. No positive model-quality improvement is hard-coded. A constrained model can have worse R² than an unconstrained model.

Monotonic trees produce non-increasing **step functions**, not guaranteed smooth functions. Since `remaining_day_hours = 23 − hour`, its mathematical constraint applies while holding other inputs fixed and does not promise that all real chronological demand trajectories decline monotonically. Learned discount response is an observational association, not a causal elasticity estimate.

## Economics and protection

Default scenario: ₹60 MRP, ₹38 procurement per initial batch unit, ₹8 disposal per leftover unit. Source sales are normalized: the median positive in-stock hourly training sale maps to **5 retail units**. The resulting scale is stored in the manifest and returned by inference. This is a teaching scenario, not recovered physical unit data.

The optimizer queries 25 discount candidates from 0.50 to 1.00 over all remaining hours. Hourly forecasts and cumulative remaining-day demand are returned separately. It computes:

```text
C_H = max(0, floor(mu_H + NormalPPF(1 - p_L/p_H) * sigma_H))
```

High-price peaks are 09:00 and 16:00–19:00. Uncertainty uses residuals from a chronological **inner training** calibration split, with square-root aggregation assuming independent hourly errors. Protection levels are zero after the final future peak. Equal prices need no segmented reservation.

With no peak reservation, the objective is exactly the supplied batch formula (with weather-adjusted disposal cost):

```text
surplus(d) = d * MRP * min(I, forecast(d))
             - procurement * I - effective_disposal * max(0, I - forecast(d))
```

When protecting inventory, extend revenue to `MRP * protected_peak_sales + d * MRP * other_sales`, preventing double counting demand and inventory. The returned surplus curve includes this segment extension. Warmer conditions increase disposal exposure by a bounded 0–35% scenario factor. Weather does not imply a measured shelf-life model. Procurement cost is sunk for the given inventory, so it affects surplus but not candidate ranking. Remaining-day scenario forecasts hold lag features fixed. Candidates outside training discount support are flagged; monotonic constraints cannot supply evidence about unsupported price regions.

## Historical backtest

The policy laboratory replays real held-out **contexts**, comparing full price, fixed 30% clearance after 18:00, and MarginOS. It uses a common Stage-1 oracle for counterfactual demand, while MarginOS uses its separate Stage-2 model for decisions. Inventory is conserved, discounted sales respect future peak protection, and the policy's recent-sales lag inputs update recursively. Oracle contexts retain historical lag inputs so all policies face the same evaluation surface.

This is a **model-based counterfactual simulation**, not a causal estimate of historical profit. The data does not observe all alternative prices, physical stock balances, willingness-to-pay segments, procurement costs or disposal costs. Reported gains may be negative. A credible causal evaluation would require randomized price interventions or a separately justified causal design.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Initialization status and error |
| `GET /api/dataset/summary` | SKU, categories, counts, dates, discount distribution and sample rows |
| `GET /api/model/metrics` | Three model benchmarks, recovery, scatter, importance and elasticity curves |
| `POST /api/model/retrain` | Retrain from cached data; returns metrics and training duration |
| `POST /api/pricing/optimize` | Hour, stock, store, weather, holiday and optional observed lag inputs |
| `GET /api/pricing/backtest-options` | Valid future-date/store pairs |
| `POST /api/pricing/backtest-day` | Three-policy counterfactual simulation |

Example optimize body:

```json
{"hour":14,"remaining_stock":80,"avg_temperature":28,"precpt":0,"holiday_flag":0}
```

Omitted store, city, calendar and lag inputs use training-derived defaults. Optional `date` derives day-of-week features. Unknown stores and invalid inputs return HTTP 422. Retraining is protected by an in-process lock. The bundle is atomically replaced after training; restarting loads it. This is a local teaching application without user authentication; keep it bound to localhost.

## Verification

```powershell
cd backend
python -m unittest discover -s tests -v
cd ../frontend
npm run build
npm run typecheck
```

After the real backend reports ready, run `python verify_real.py` from `backend` for a real-data API smoke test. It writes `backend/data/verification.json`.

Tests cover exact-time lag alignment and missing days, date separation, both monotonic constraints, candidate search, zero stock, backtest conservation, API contracts and invalid states. Test fixtures are never used by the normal pipeline.

## Project layout

```text
backend/main.py                FastAPI endpoints and lifecycle
backend/ml/fetch_dataset.py    Real-data selection, cache, hourly features
backend/ml/train_model.py      Two-stage models, temporal benchmarks, artifacts
backend/ml/optimizer.py        Candidate search, peak protection, backtest
backend/ml/artifacts/          Generated model bundle, metrics, held-out rows
backend/data/                  Generated single-commodity cache and selection log
backend/tests/                 Invariant and API tests
frontend/app/                  Responsive four-tab dashboard, SVG charts, theme
```

Dashboard defaults to the requested light palette, with a persistent top-right dark-mode toggle, accessible control labels, responsive layouts and reduced-motion support. All displayed performance metrics come from the running backend.
