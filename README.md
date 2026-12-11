# MarginOS — Expiry-Aware Milk Pricing & Revenue Management

The home dashboard is a retailer pricing desk for whole 500 ml or 1 litre milk packets. Enter packet count, hours to expiry, regular price and procurement/disposal costs per packet, and normal packets sold per calendar hour. It compares up to 25 distinct whole-rupee packet prices. Charts, cards and the trade-off table show whole packet demand, sales and leftovers. Revenue and profit use these complete-packet sales, not fractional sales hidden by formatting. Select a price to inspect its accounting. The API retains litre-based calibration and costs internally; pack_size_ml selects 500 or 1000 (default).

**Customer demand is now included by default.** The learned mode fits a penalized Poisson model to the verified 2% milk supermarket pilot. Its log-price coefficient and near-expiry factor are learned from actual milk unit sales, prices, shelf-life bands and weekday; negative price direction is constrained. Sales are always capped by both predicted customer demand and available stock. The manual assumption mode remains separately selectable.

The displayed INR recommendation is still a calibrated research scenario: the retailer supplies normal litres/hour and MRP. MRP maps to the study reference price of USD 2.59 by a price ratio, not a currency conversion. We do not claim the US pilot validates an Indian store's absolute customer volume or INR willingness to pay. The default normal rate of 1 L/hour is an editable example, not measured local demand.

`backend/milk_study/customer_demand.py` fits on the original training dates only, through 19 September 2023, and caches the fitted evidence in process. Test data starts 20 September. Learned price coefficient: approximately −0.634; test MAE: 3.24 half-gallon containers versus 3.54 baseline on 18 rows across six future dates. There are only 38 training rows and one differentiated-price training day, so this is exploratory evidence, not a causal elasticity or reliable deployment validation.

A separate willingness-to-pay panel shows observed control-group auction bids by shelf life. These bids are in USD per study container, not rupee-per-litre customer acceptance probabilities. They support the customer valuation explanation and are not multiplied into demand again.

Learned mode currently applies only to the observed 0–3-day group. Four and five hours share the same learned freshness group; a constant-rate prorating assumption accounts for their different selling windows. No finer hourly freshness preference is claimed. Prices outside the near-expiry training support are marked extrapolation and cannot win the recommendation.

The older household forecasting study remains at `/milk-evidence`; it is not the pricing-response training source.

For example, with 80 litres, 48 hours remaining and a retailer normal rate of 0.2 L/calendar hour, the learned calibrated model estimates about 0.60 L of near-expiry demand at ₹60/L, not an automatic sellout. With 1 litre packets this is rounded down to zero complete packets, and the batch profit is −₹3,680 at the default ₹38 procurement and ₹8 disposal costs. This is a conditional model example, not a claim about real Indian consumers. The source store offered fresher competing milk, so its near-expiry demand ratio may not transfer to a retailer selling only one batch.

## Actual-data audit before dashboard changes

`backend/milk_study/pricing_data_audit.json` records the inspected data. The verified Complete Journey product has 7,861 purchase lines and 73 observed paid-price values, but no batch expiry, inventory, full-store sales, or posted prices in nonpurchase periods. These records cannot establish expiry-driven price response.

An additional public file, `DataFrek/Dairy_Data/dairy_dataset.csv`, was downloaded and inspected. It contains 4,325 rows, including 429 milk rows; 346 milk rows have their `Date` after their listed `Expiration Date`. This requires clarification of date semantics and retailer collection provenance before use. It has **not** been selected as verified empirical pricing data. A 20-row sample is saved as `candidate_dairy_milk_sample.csv` for audit. No claim is made that merely containing expiry columns establishes authentic operational records.

A subsequent author-repository audit located the actual milk pricing experiment: `backend/data_research/milk_pricing_replication/prepared/milk_2percent_half_gallon_sales.csv`. This supplies linked prices, daily unit sales and shelf-life bands for the learned demand mode. Exact batch expiry times and inventory histories remain unavailable. The original broad source audit above is retained as a historical record; current pricing evidence is available from `/api/milk/demand-evidence`. Scholarly context: https://doi.org/10.3168/jds.2022-22968 and https://ssrn.com/abstract=6051095; coefficients from these studies are not silently transferred to a different retailer.

## Manual comparison model and surplus accounting

For remaining time H, normal calendar-hour sales rate b, regular price M, candidate price p, elasticity e, freshness reference R and terminal retention f:

```text
freshness(r) = f + (1-f) * min(r/R, 1)
opportunity(H) = integral from 0 to H of freshness(r) dr
demand(p,H) = b * opportunity(H) * (p/M)^(-e)
sold_packets = min(stock_packets, floor(demand / packet_litres))
sold = sold_packets * packet_litres
unsold = remaining litres - sold
revenue = p * sold
profit = revenue - procurement_cost * initial_litres - disposal_cost * unsold
gain = candidate profit - full-price profit, for the same batch and expiry
```

The integrated freshness expression accounts for milk becoming less attractive as it approaches expiry during the selling horizon, rather than assuming constant initial freshness throughout. This functional form and its coefficients are assumptions, not a fitted spoilage process. A ±25% demand sensitivity comparison is not a statistical confidence interval. Procurement is sunk for this batch; charging it on the entire inventory captures the cost of unsold milk without double counting it. A negative maximum is shown as a loss, not converted into a positive KPI. No sale is recommended at expiry, with zero stock, or with zero assumed demand.

In learned mode the demand expression is instead:

```text
D = normal_litres_per_hour * hours_to_expiry
    * exp(fitted_near_expiry_log_factor)
    * (price / MRP) ** fitted_log_price_coefficient
sales_packets = min(stock_packets, floor(D / packet_litres))
sales_litres = sales_packets * packet_litres
```

This learned relative response is calibrated with the retailer's rate and reference price. Daily demand is prorated at a constant rate within the near-expiry group. Cost accounting is shared by both modes.

The selected price is assumed fixed until expiry; rerun as inventory/time change. The average sales rate must include closed hours, since no opening-hours calendar is modeled. The minimum price is an editable fraction of MRP; the optimum is only over the displayed distinct whole-rupee packet prices (at most 25).

Pricing evidence: `GET /api/milk/demand-evidence`; actual pricing-study CSV: `GET /api/milk/pricing-study/download`. Pricing API: `POST /api/milk/optimize` (default JSON `{}` is a documented example scenario), and `GET /api/milk/pricing-audit`. Verify with `python -m unittest milk_study.test_pricing -v` from `backend`. Tests cover accounting, inventory conservation, expiry horizons, price-demand monotonicity, maximum selection, boundary cases and invalid API input.

This project now studies **milk**, verified through product metadata, rather than an anonymous FreshRetailNet SKU. The previous experiment is archived in `LEGACY_README.md`, `backend/legacy_main.py` and `frontend/app/legacy/` and is not evidence about milk.

## Run

Backend terminal:

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Frontend terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. API documentation: http://localhost:8000/docs. The milk data and models are already prepared locally.

## Verified dataset

Source: 84.51° Customer Journey study, distributed through the completejourney research package. Documentation: https://bradleyboehmke.github.io/completejourney/reference/products.html and https://bradleyboehmke.github.io/completejourney/reference/transactions_sample.html

One product: **1029743**. Category: **FLUID MILK PRODUCTS**. Type: **FLUID MILK WHITE ONLY**. Package: **1 GA**, one US gallon. Label: Private (the actual brand name and fat percentage are not supplied).

There are **7,861 milk purchase records**, covering **112 stores** and **1,114 study households**, within the dataset window 1 January 2017–1 January 2018. Every exported transaction is for the same milk product. Other milk types and dairy commodities are excluded.

Open `backend/milk_study/milk_single_sku_transactions.csv` in Excel. Use `milk_daily_model_data.csv` for the daily forecasting table and `milk_report.json` for measured benchmarks. The dashboard download button exports the milk-only transaction CSV.

## Predictive modeling

Target: daily one-gallon packs purchased by the observed household panel, aggregated across stores. Zero-filled dates mean no recorded panel purchases, not measured stockouts or zero market demand.

Features: weekday, month, 1/7/14/28-day purchase lags, and strictly prior 7/28-day averages. No same-day sales, revenue or observed future price enters the forecast features. The product is selected using training-period volume only.

Training ends 19 October 2017; the untouched future holdout starts 20 October 2017 and contains 74 calendar dates. Evaluation is rolling one day ahead, using previously observed purchases as lags. Calendar-day coverage does not imply complete retailer sales coverage.

| Model | MAE (packs) | RMSE (packs) | R² | WAPE |
|---|---:|---:|---:|---:|
| Seasonal naive | 13.89 | 18.35 | -0.289 | 42.89% |
| Ridge | 11.70 | 14.70 | 0.173 | 36.12% |
| Gradient boosting | 10.13 | 12.75 | 0.378 | 31.27% |

These are actual milk-model results, not the previous anonymous-SKU metrics. The seven-day recursive forecast endpoint uses the fixed Ridge benchmark; it does not select a deployment model based on the test winner. Its dates follow the historical data endpoint, not the current date. Recursive multi-day forecast quality has not been evaluated by the one-step holdout.

## Scope for presentation

This is suitable for demonstrating **single-commodity milk purchase forecasting** with clear provenance, a baseline comparison and chronological validation. It is not a validated milk dynamic-pricing or spoilage system. The source has observed purchase prices and discounts, but does not provide inventory, expiry, procurement costs, stockout flags or full-store demand. Do not reuse the old stockout recovery, hourly rush, INR margin, or revenue-lift claims.

## Reproduce and verify

```powershell
cd backend
python milk_study/inspect_source.py
python milk_study/build_study.py
python -m milk_study.verify
cd ../frontend
npm run build
```

The inspection script downloads original product metadata and transaction files. The builder caches the parsed transactions in Parquet, selects one verified milk product, exports its CSV, creates lag features, trains benchmarks, and saves results/models. R POSIXct timestamps are explicitly converted from epoch seconds. Source files, product metadata and derived CSV are retained for audit; see the package documentation for original data attribution.

The current API exposes `/api/milk/report`, `/api/milk/download`, `/api/milk/forecast`, `/api/milk/optimize`, `/api/milk/pricing-audit` and `/api/health`. The original anonymous-SKU pricing API remains archived.
