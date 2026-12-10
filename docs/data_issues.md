# Data issues

Every data-quality problem found, its impact, and how it is handled.
Found during profiling ([notebook](../notebooks/01_profiling.ipynb)), while building the weather tables (`scripts/geocode_cities.py`, `scripts/load_weather.py`) and during the exploratory analysis ([notebook](../notebooks/02_eda.ipynb)); column meanings are in the [data dictionary](data_dictionary.md).

**Status:** Decided (handling agreed); Proposed (to be confirmed); Open (decision pending); Noted (no action needed)

When a decided issue is implemented, the **Handled in** column names the dbt model, test, script or analysis that deals with it. "Feature table" means the step that builds the model's input table, before the forecasting model is trained.

---

## holidays_events.csv

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-01 | Several rows can share a date and place | 7 date + place pairs (bridge + additional day; earthquake event + another event; Guayaquil 2016-07-24) | Joining sales to holidays would duplicate sales rows (join fan-out) | Squash to one row per date per place, with flags (`is_holiday`, `is_bridge`, …), before joining | Decided | `int_holidays_squashed` (group by date + place; key test) |
| DI-02 | A transferred holiday's official date is a normal working day | 12 `transferred = True` rows, each paired with a `type = Transfer` row | Flagging the official date as a holiday marks working days as holidays | Treat the `Transfer` date as the holiday and the official date as a normal day | Decided | `int_holidays_squashed` (transferred rows removed) |
| DI-03 | Bridge days and make-up Work Days | 5 Bridge days (Mon/Fri) paired with 5 Work Days (Saturdays) | A bridge behaves like a holiday; a work day is a Saturday people work | Separate flags for bridge and work day | Decided | `int_holidays_squashed` (`is_bridge`, `is_work_day` flags) |
| DI-04 | Inconsistent descriptions | 2 Transfer rows (Cuenca 2017-04-13, Ibarra 2017-09-29) lack the "Traslado" prefix | Rows can't be paired by description text | Pair by place and holiday name, not by description | Noted | `int_holidays_squashed` (no pairing needed: transferred rows dropped, Transfer rows kept) |
| DI-05 | Unexplained transfer | Fundación de Guayaquil moved from Monday 2016-07-25 to Sunday 2016-07-24 | Small, one local holiday | Keep as recorded | Noted | `int_holidays_squashed` (kept as recorded) |

## oil.csv

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-06 | No rows on weekends | Mon–Fri only, 243–244 rows each | No price for Saturdays and Sundays | Fill with the last known price | Decided | `fct_oil_daily` (last known price) |
| DI-07 | Null prices on US market holidays | 43 nulls: 42 on NYSE holidays, 1 unexplained (2017-07-03) | Gaps on those dates | Fill with the last known price | Decided | `fct_oil_daily` (last known price) |
| DI-08 | Extends past the sales data | Runs to 2017-08-31; sales end 2017-08-15 | Those 16 days are unused. Risk of leakage if future prices are used as features | Oil is left out of the model: monthly changes in oil price and in sales per item are not linked (correlation 0.04, EDA 4.2). If oil is ever added, features use only prices from before the forecast date | Decided | `notebooks/02_eda.ipynb` (4.2: oil left out) |

## transactions.csv

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-09 | Missing stores in early January 2016 | 2016-01-02: 36 stores, 2016-01-03: none, 2016-01-04: 14; train has normal sales (~100k rows a day) on those days | Transaction counts look artificially low | Treat as missing, not as low | Decided | `fct_transactions` (gaps left as missing) |
| DI-10 | Whole days missing | Christmas 2013–2016 and 2016-01-01 (stores closed) | No transactions on those days | Expected: stores closed | Noted | `fct_transactions` (no rows added) |

## train.csv

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-11 | Zero-sales days have no row | Official; only 34% of the 367M possible store × item × day rows exist | A missing row can mean zero sales, a store not open yet, or an item not on sale yet | Fill with 0 from each store-item's first sale to the last day of the data (2017-08-15), and only on days the store sold something. EDA 1.1: 155,317,677 rows with zero-fill inside the active periods, 160,486,563 up to the end of the data (before closed days are removed), and 33.1% of active days have no sales. EDA 1.5: most long breaks with no sale end with a sale, so forecasts and scores cover every series from its first sale, and the zeros run to the end of the data, not to the last sale. Exception for 7 families: DI-28 | Decided | databricks/02_build_features.ipynb (zero-fill); docs/evaluation.md (which rows are scored) |
| DI-12 | Stores opened during the period | 8 stores opened after 2013; store 52 on 2017-04-20 (118 days of history) | Rows before opening aren't zero sales; store 52 has little history | No zero-filling before a store's first day; expect weaker forecasts for store 52 | Decided | databricks/02_build_features.ipynb (zeros only on days the store sold something), with DI-11; docs/evaluation.md (only those days are scored) |
| DI-13 | Promotions not recorded before 2014-04-01 | `onpromotion` empty for 100% of rows before that date and none after (21.66M rows, 17.3%) | Empty means unknown, not "no promotion" | Start the training window on 2014-04-01 or later (still 3.4 years and three Christmases). EDA 5.1 confirms the first day with promotion data is 2014-04-01. A second window from 2015-07-01 is also tested (DI-26) | Decided | databricks/02_build_features.ipynb (the table starts on 2014-04-01); docs/evaluation.md (section 6: the two training starts) |
| DI-14 | Negative sales (returns) | 7,795 rows | Demand can't be negative | Count negatives as 0, in the history used for forecasts and in the sales used for scoring | Decided | databricks/02_build_features.ipynb (step 5: returns count as 0) |
| DI-15 | Extreme values | Max 89,440 (store 39, MEATS item 1976284, sold on only 25 days); min −15,372 (store 18, BEVERAGES item 1166474, 3 days after a 9,025 spike; item normally ~10 a day) | A few very large days can pull the model away from normal days during training | Cap for training only. A day is capped if it sold more than 10 times the item's usual sales (the average over the 28 days before it) and more than 214 units. A capped day gets the higher of these two lines. The real sales are kept, and the model is always scored against them. The lags and averages use the capped sales. How 10 and 214 were chosen: see "DI-15: how the cap numbers were chosen" below | Decided | databricks/02_build_features.ipynb (step 6, sales_capped) |
| DI-16 | Fractional sales mean kilograms | 8.19M rows (6.5%), all in weighed families (PRODUCE, MEATS, POULTRY, …) | One overall error figure mixes kilograms with pieces | Report the WAPE and the bias per family as well as overall | Decided | notebooks/07_model_analysis.ipynb (section 5) |
| DI-17 | Christmas missing every year | No rows on 2013–2016-12-25 | Stores closed | Expected | Noted | |
| DI-25 | `unit_sales` is a 4-byte float | Stored as `real` in PostgreSQL and `FLOAT` on Databricks: about 7 significant digits. Total sales are 1,073,610,268.79 units; at that size a 4-byte float can only store steps of 64 | Sums of `unit_sales` lose small amounts, and the PostgreSQL sum of a `real` column is itself a `real` | Cast to an exact decimal (`dbt.type_numeric()`: numeric(28,6) on PostgreSQL, decimal(28,6) on Databricks) before summing | Decided | `fct_sales_daily_store_family` (reconciliation test `assert_sales_daily_store_family_reconciles`) |
| DI-26 | The number of items selling changes in steps before mid-2015 | Items selling per day grew from 44,842 (2013) to 104,882 (2017), with ups and downs in 2014, a drop in early 2015 and a jump in mid-2015. Sales per item stays between 8.1 and 9.2 in every year (EDA 2.1) | Total sales look like growth when they are not. If items were missing from the data for some weeks, zero-fill would add false zeros there | Compare periods with sales per item, never totals. Test two training windows, from 2014-04-01 and from 2015-07-01. EDA 1.6 confirmed one such gap: 7 whole families are missing from January to May 2015 (DI-28) | Open (modelling stage) | `notebooks/02_eda.ipynb` (sales per item from 2.2 on); docs/evaluation.md (section 6: the two training starts) |
| DI-27 | Promotion data starts slowly | The share of items selling that are on promotion starts near 0 in April 2014 and grows over the first months; 2.6% in 2014 (April to December), 3.8% in 2015, 9.9% in 2016, 11.6% in 2017 (EDA 5.1) | Promotions may be under-recorded in the first months, so the model could learn a weaker promotion effect there | The same window test as DI-26: the window from 2015-07-01 skips this period | Open (modelling stage) | docs/evaluation.md (section 6: the two training starts) |
| DI-28 | 7 families have no sales for 4 to 5 months in 2015 | Baby care, celebration, home care, ladieswear, pet supplies, players and electronics, and school and office supplies: first seen in EDA 6.2. EDA 1.6: the last sale before the gap is on 2014-12-31 in all 7 families; they come back on 2015-05-04 (home care), 2015-05-25 (pet supplies) or 2015-06-01 (the other 5), a gap of 123 to 151 days. 162 of their 207 items sold before the gap. All 7 stop on the same day in every store, which looks like missing data | Zero-fill would add false zeros in the gap for 162 items. They also can't be compared with 2015 in EDA 6.2 | For these 7 families, start each series at its first sale in 2015 or later, so it starts again after the gap. Their 2014 rows are not used | Decided | `notebooks/02_eda.ipynb` (1.6); databricks/02_build_features.ipynb |

### DI-15: how the cap numbers were chosen

**Why 214 units:** in the exploratory analysis, a 1% random sample of sale days (1,039,233 rows from 2014-04-01 to 2017-08-15) showed that 99.9% of them sold 214 units or fewer (question 1.4 in notebooks/02_eda.ipynb). So a day of 214 units or fewer is never capped, even if it is far above the item's usual sales. This protects the normal days of small items. For example, an item that usually sells 2 units and sells 30 on a promotion day keeps its 30.

**Why 10 times the usual sales:** the exploratory analysis measured how much a day rises above normal for known reasons. The table shows the largest value found for each effect (for Sunday and December, the highest of the yearly values; for the others, the main result of the question):

| Effect | Rise | Question in notebooks/02_eda.ipynb |
|---|---|---|
| Sunday | 1.28 times | 2.2 |
| December | 1.19 times | 2.3 |
| Extra holiday days around Christmas | 1.22 times | 3.1 |
| First day of the month | 1.15 times | 4.1 |
| Promotion (median series) | 1.30 times | 5.2 |
| Earthquake week | about 1.42 times (sales per item rose 42% more than in the same week of 2015) | 6.1 |

When several effects fall on the same day, they multiply. If a Sunday, December, an extra holiday day, the first day of the month and a promotion all fell on one day: 1.28 x 1.19 x 1.22 x 1.15 x 1.30 = about 2.8 times normal. With the earthquake week (the biggest single effect) in place of the promotion: about 3.0 times normal.

So even the strongest known combination stays near 3 times the usual sales. A safety margin of 3 times on top of that gives about 8.3 to 9.1. This is rounded up to 10. A day above 10 times the usual sales is far beyond what the known effects explain.

**Why the higher of the two lines:** a capped day still sold a lot. If an item usually sold 0 units, 10 times the usual sales would be 0, and the cap would erase a real sale. The higher line keeps at least 214 units.

**Limitations:**
- The first day of a series has no usual sales, so it is never capped.
- After a very large day, the usual sales stay high for the next 28 days. So a second large day soon after may not be capped.
- 10 is a judgement, not a value fitted to the data. The effects above are averages, and single items can rise more.

**Result (databricks/02_build_features.ipynb, section 11):** the cap changed 11,833 days, 0.0074% of all days in the feature table. They held 4,222,071.9 units, 0.48% of all units sold. The biggest day (89,440 units) becomes 1,551.1. A few days stay high where an item has no normal history before them (item 1162932 in store 2: 15,000 units kept, 30,000 lowered only to 25,000).

## stores.csv and items.csv

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-18 | Undocumented codes | Store `type` (A–E) and `cluster` (1–17) have no official meaning; item `class` is a code with no name | Can't be interpreted | Use as plain labels | Noted | |
| DI-19 | Family name contains commas | `LIQUOR,WINE,BEER` | Awkward in SQL and file exports | Clean family names into a tidy format in staging | Decided | `stg_items` |
| DI-20 | Catalogue items never sold | 64 of 4,100 items have no sales | Nothing to forecast for them | Exclude from the forecasting list | Decided | databricks/02_build_features.ipynb (a series starts at its first sale, so these items never get a series) |
## city_coordinates (geocoding, built by us)

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-21 | stores.csv uses short everyday city names, GeoNames uses official names | "Libertad": the real town (La Libertad, Guayas, −2.233, −80.910) was not in the top 10 results. "Playas": the exact-name match was an inland village next to Daule (−1.65, −80.02); the coastal town is General Villamil (−2.632, −80.388), with a "Playas" airfield beside it. "Santo Domingo": the provincial capital is "Santo Domingo de los Colorados" | Wrong or missing coordinates, so a city would get another place's weather. The Playas mistake passed all automatic checks and was caught only by looking at the coordinates | Explicit name mapping for these 3 cities; every match also checked for name, province and place type, and all 22 checked by eye | Decided | `scripts/geocode_cities.py` (`search_names`) |

## weather_daily (Open-Meteo, built by us)

| ID | Issue | Evidence | Impact | Handling | Status | Handled in |
|---|---|---|---|---|---|---|
| DI-22 | Precipitation totals look too high in some cities | Quito 2,778 mm a year, against about 1,100 mm in a station-based climate summary (other model-based sites give about 2,900–3,000, so it is a weather-model bias, not a loading error). Babahoyo 6,688, Quevedo 6,336 and Guaranda 4,376 also look high (not verified) | Absolute rain amounts are not trustworthy, especially in the Andes; day-to-day changes within a city still carry information | Compare each city's rain only with its own days, never raw millimetres between cities. EDA 7.1 to 7.3: rain and temperature change sales per item by less than 1% overall, and drinks and frozen foods by 1% to 3%, so weather is left out of the model | Decided | `notebooks/02_eda.ipynb` (7.1 to 7.3: weather left out) |
| DI-23 | Weather is a grid-square value, not a station reading | ERA5 squares are about 25 km; Quito's request snapped to −0.25, −78.5. Salinas and La Libertad have identical precipitation | Nearby towns can share identical rain values; local differences inside a square are lost | Expected for reanalysis data; document it | Noted | |
| DI-24 | The default source mixes datasets, and ERA5-Land has no precipitation in the API | Quito test: `era5_land` had 1,688 of 1,688 precipitation values missing; `era5` complete; the default (`best_match`) took temperature from ERA5-Land and rain from ERA5 | A source switch inside the series could look like a weather change to the model | Pin one source, ERA5, for every variable and every year | Decided | `scripts/load_weather.py` (`models=era5`) |