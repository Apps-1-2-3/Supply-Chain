# Reading the results responsibly

MarginOS is an empirical teaching and experimentation system. The presence of a monotonic constraint does not establish causal elasticity, and agreement with an imputation teacher does not prove recovered demand is correct.

## What can be tested directly

- A single product occurs in the cached dataset; eligibility checks apply across all its store-days.
- Training and testing dates are disjoint and ordered. The temporal split is global across stores.
- Exact timestamp-based lags use past observed sales. Missing hours do not silently become consecutive hours.
- The proposed price curve is non-increasing with all other covariates held fixed; the remaining-horizon constraint is non-decreasing in the same conditional sense.
- Future in-stock sales are observable and support honest forecast error comparisons.
- The optimizer chooses a maximum over its 25 reported candidate surplus values.
- A replay conserves initial inventory and charges procurement once, including for unsold stock.

## What needs assumptions

- Lost demand during censored hours: identification assumes demand can be learned from uncensored observations. This can fail under informative censoring or omitted inventory replenishment decisions.
- Observational price response: discounts may be endogenous to expected demand and inventory. Monotonicity is an economic prior, not an identification strategy.
- Normal protection levels: residual independence, approximate normality and fixed peak segment definitions are teaching assumptions. The displayed spill and spoilage indicators are scenario exposure ratios, not calibrated event probabilities.
- Physical units and INR: normalized data does not reveal physical units or local MRP. Conversion and cost parameters are explicitly scenario inputs.
- Daily weather: historical daily means summarize the whole day. An online deployment must replace them with information available at decision time; out-of-time validation alone cannot resolve that information mismatch.
- Counterfactual revenue: no row provides outcomes under all 25 alternative prices. The policy laboratory uses a shared demand model rather than claiming historical causal policy lift.

## Useful next experiments

Use multiple forward validation windows, blocked uncertainty intervals, controlled price interventions, documented category mappings, calibrated inventory-replenishment features, and shelf-life/temperature measurements before making operational claims. Keep the original final future window untouched while tuning on earlier folds. Validate the imputation mechanism using known in-stock hours with artificial censoring, while recognizing that this does not fully reproduce actual stockout selection.
