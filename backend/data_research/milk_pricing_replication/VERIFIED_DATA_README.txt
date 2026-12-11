VERIFIED REAL MILK PRICING DATA — AUDIT ONLY; DASHBOARD UNCHANGED

SOURCE
Author repository: https://github.com/aaronadalja/dynamic-milk-pricing-replication-1
Paper: Dynamic pricing to reduce retail dairy shrink: Evidence from lab and grocery store experiments
Authors: Aaron Adalja, Aljosa Trmcic, Saumya Desai, Yixuan Wang, Leonie Kemmerling, Martin Wiedmann
Paper URL: https://ssrn.com/abstract=6051095
Pinned commit: a40198f59fc7eca526e0d206b34f78013a5b2623
Original URLs, byte sizes and SHA-256 hashes: source_manifest.json
Downloaded originals are unchanged. No dashboard, API, app model or app training artifact was modified during this audit.

WHAT WAS ACTUALLY VERIFIED
The original rawdata_study2.xlsx contains three sheets: 2023 data, 2022 data, combined.
2023 data has 168 daily observations, 28 dates (2023-08-29 to 2023-09-25), nine UPCs, and three milk types: 2%, skim and whole.
The observed fields include date, UPC, description, units, sales and ppu (price per unit).
The three prices are USD 1.39, 2.59 and 3.39 per recorded container.
Every 2023 sales value reconciles to units multiplied by ppu, to floating-point tolerance.
There are 18 observed zero-unit rows, no duplicate date/UPC keys, no missing required fields, and no negative units/prices/revenue.
The product descriptions encode 0-3-day and 8-21-day shelf-life groups. Author replication code explicitly maps these groups.
The standard/medium group has no exact remaining days in the workbook; its numeric bounds are left blank rather than invented.
Shelf-life group codes use separate UPCs. A UPC is therefore not a different milk commodity in this pricing experiment; the two-percent extract fixes milk composition and package category while retaining age-coded UPCs.

PREPARED FILES
prepared/milk_2percent_half_gallon_sales.csv
  Main fixed-milk-type sales dataset. 56 rows, 28 dates, three age-coded UPCs.
  Total observed containers: 588.
  Columns: actual USD price, actual units/revenue, source shelf-life group, date, milk type, source row and explicitly derived litre quantities.
  The three standard UPC descriptions explicitly identify half-gallon packaging. The same package format is used for age-coded counterparts in this preparation. The per-litre conversion is a documented interpretation of that study package format, not an extra observed measure. Original container units remain authoritative.
  One half US gallon = 1.892705892 litres. No currency conversion to INR is performed.

prepared/milk_field_sales_all_types.csv
  All 168 original 2023 milk observations, with provenance and conservative shelf-life-group mappings.

prepared/milk_lab_bids_with_provenance.csv
  A separate incentivized auction experiment: 1,520 rows from 152 unique session/subject participants.
  Remaining shelf-life levels: -1, 0, 1, 3, 5, 7, 10, 14 and 19 days.
  Initial round has no shelf-life information (152 rows); one bid is missing.
  Bid means willingness to pay in USD for the experiment container. It is NOT a retail transaction price or a quantity sold.
  The survey Size variable concerns usual purchasing behavior; it is not used to infer the experiment container size.

prepared/milk_lab_nonnegative_shelf_life_training.csv
  1,215 rows: excludes the initial no-information round, missing bids and the past-date (-1 day) condition for a model scoped to nonnegative shelf life.

prepared/verification_report.json
  Exact audit checks, source decisions and isolated model results.

MODEL FEASIBILITY CHECKS — NOT PRODUCTION VALIDATION
1. Lab valuation: increasing isotonic regression learns bid levels from observed bids at stated shelf lives.
   Split by participant, not by individual bid: 121 training and 31 test participants.
   Test MAE: 0.8317 USD versus 0.9792 for the training-mean baseline.
   Test R2: 0.2227. This predicts bids, NOT litres sold.

2. Field sales: penalized Poisson count model using log price, shelf-life band and weekday.
   Same 2% milk type; training through 2023-09-19, testing 2023-09-20 through 2023-09-25.
   Training: 38 rows across 22 dates. Testing: 18 rows across six dates.
   The training window contains all three prices, but only one date under the differentiated-price policy.
   Price coefficient is constrained nonpositive; the fitted coefficient is -0.6341 and not on the zero boundary.
   Test MAE: 3.2350 containers, versus 3.5354 for the training-mean-by-shelf-band baseline.
   Test R2: 0.3847.
   This shows that an empirical price-and-expiry-band sales prototype can be fitted. It does NOT establish deployment reliability, a causal elasticity, or actual incremental profit.
   The pilot is small, price changes coincide with policy timing, shelf groups compete, availability is unobserved and only three prices are observed.

SOURCE QUALITY ISSUES RETAINED, NOT SILENTLY REPAIRED
The 2022 sheet's ppu values fail the units*ppu=sales reconciliation on 80 of 81 rows. That sheet is excluded from the model table. The original workbook is preserved.
The authors' R code uses capitalization/naming that does not always match the workbook. Preparation uses actual headers and an explicit UPC map cross-checked against raw product descriptions, including SKIM versus SKM spellings.
The combined sheet is not appended to the source rows because it includes overlapping observations and comparisons.

WHAT THE DATA SUPPORTS
An academically defensible, small empirical milk shelf-life valuation study and exploratory daily milk pricing model using observed shelf-life bands and observed USD prices.
Retailer-supplied inventory/cost parameters could be combined with the learned model for an explicitly conditional revenue/profit optimization demonstration. Cost inputs would remain inputs, not learned outcomes.

WHAT IT DOES NOT SUPPORT BY ITSELF
Exact per-batch expiry timestamps; reliable 4-hour-versus-5-hour demand predictions; inventory-censoring recovery; wastage/procurement cost estimation; an Indian retailer's INR elasticity; or confirmed out-of-sample profit lift.
The 0-3-day band cannot be turned into exact individual hours by assigning midpoints or random values.
Reliable absolute sales volumes for a new retailer would require calibration and new data.

CUSTOM DATASET / FUSION RULE
These prepared CSVs form a provenance-preserving research data package. The field table already links actual prices, quantities and age groups, so an artificial merge of unrelated sales and expiry records is unnecessary.
Lab participants are not the store's identified customers. Keep lab valuation and field sales separate, or connect them through an explicitly specified and validated structural model. Do not merge on generic date or milk name, randomize expiry dates, or label sampled synthetic outcomes as actual sales.

REPRODUCE
From the project root:
python backend/data_research/milk_pricing_replication/verify_and_prepare.py

Source use: cite the authors and repository. This archive's file listing contains no standalone LICENSE; do not invent a license declaration. Check author terms before redistributing an adapted dataset publicly.
