# Shelfcast

[![Tests](https://github.com/MahdhiS/shelfcast/actions/workflows/tests.yml/badge.svg)](https://github.com/MahdhiS/shelfcast/actions/workflows/tests.yml)

**Shelfcast forecasts the next two weeks of sales for every item in 54 supermarkets, turns each forecast into an order, and warns about days when an item could suddenly sell far more than usual.** Built on 125 million rows of real sales from Corporación Favorita, a grocery chain in Ecuador.

![The Shelfcast app: start page](docs/images/app_start_page.png)

**Results on a two-week test window that no earlier choice used** (forecast date 1 August 2017):

- **Orders:** orders built from the forecasts leave **20.3% fewer units on the shelf** than orders built the same way from a 4-week average (51.52% against 64.64% of the units sold), with about the same share of orders covered (93.74% against 93.64%).
- **Forecast:** an error of **54.41%** per item, per store, per day, against 62.15% for the 4-week average. Over the 14 days a store orders for, the error is **27.21%** against 31.61%.
- **Spike warnings:** **37%** of the days the classifier flags are real sales spikes, against 8% for a simple promotion rule and 1.6% for a random guess.

> **Status:** finished. The pipeline, the app, its Docker image and the CI tests are done.

**Data engineering highlights**

- **ELT pipeline:** 125,497,040 sales rows loaded into PostgreSQL with `COPY`. Every row count is checked against the profiling results.
- **Tested dbt warehouse:** 18 models in staging, intermediate and marts layers, with 49 data tests (keys, relationships, custom checks and a reconciliation test).
- **Data quality, documented:** 28 data issues found, each with its evidence, impact and handling in [data_issues.md](docs/data_issues.md).
- **Second data source from APIs:** 22 store cities geocoded and daily weather loaded, with checks. One geocoding error passed every automatic check and was caught by a manual review.
- **Two platforms:** the raw data is also loaded into Databricks straight from Kaggle with PySpark ([notebook](databricks/01_load_raw.ipynb)). The same dbt project builds the whole warehouse there too: 18 models and 49 tests pass, with no model changes.
- **Feature table with PySpark:** 160,737,414 rows (every series on every open day, with its earlier sales), built on Databricks after a PostgreSQL timing test estimated about 76 minutes. A second method checks the lags for leakage: 0 of 157,330,839 rows differ ([notebook](databricks/02_build_features.ipynb), [columns](docs/features.md)).

**Exploratory analysis highlights** ([notebook](notebooks/02_eda.ipynb))

Each question starts with a hypothesis and ends with a decision for the forecasting model.

- **Growth came from more products, not more sales per product:** total daily sales grew 2.2 times from 2013 to 2017, but each item sold between 8.1 and 9.2 units a day in every year.
- **The calendar matters most:** Sundays sell 20% to 28% more than an average day, December 11% to 19% more than an average month, and the first day of each month 15% more than normal.
- **Promotions:** the median product in a store sells 30% more on promotion days.
- **The 2016 earthquake:** sales per item rose 42% more than in the same week of 2015, for one week (difference-in-differences).
- **Tested and left out:** oil prices, local holidays and weather change sales by little or nothing. Drinks and frozen foods move 1% to 3% with temperature, too little to need weather forecasts.

**Modelling highlights** ([results](#results))

- **A ladder of models:** two baselines, then Ridge, then LightGBM. Each step changes one thing, so each gain has one cause. Every choice was made on 4 validation folds split by time, and the test window was scored once.
- **Final forecaster:** LightGBM with a Tweedie objective and 19 features, tuned with Optuna and trained on every series (113,733,891 rows) on Kaggle, because training needed 28.9 GB of memory.
- **Honest error analysis:** even a perfect forecast would score 27.56% on these days, because one item's daily sales go up and down by chance. The model beats the 4-week average in all 54 stores and 22 cities ([notebook](notebooks/07_model_analysis.ipynb)).
- **Spike classifier with SHAP:** a LightGBM classifier gives every day a probability of a spike, and SHAP gives the top 3 reasons for each flagged day ([notebook](notebooks/08_spike_classifier.ipynb)).
- **Orders:** the forecast plus a safety margin for each of 18 groups (9 sales sizes, with or without a planned promotion), set so that 9 in 10 orders cover their sales ([notebook](notebooks/09_order_quantities.ipynb)).

**MLOps and app highlights** ([pipeline](#how-the-pipeline-runs), [app](#the-app))

- **Model registry:** both final models are versioned in the MLflow model registry, and each version links back to the run, settings and test score that made it.
- **Batch scoring:** a script loads the registered models and writes 2,437,820 forecasts, 13,490 flagged days and 40,470 reasons to a PostgreSQL serving schema. It reproduces the test scores from Kaggle exactly.
- **Independent review:** a review step reads the real sales from the warehouse, not from the files the models used, and all 11 of its checks match the notebook results.
- **FastAPI app:** pages for people and a JSON API for other systems, with every number traceable to a model version.
- **Docker and CI:** the app ships as a small Docker image with only the 7 packages it needs, and GitHub Actions runs the 29 tests on a clean computer on every push.

**Business report highlights** ([details](#business-report-power-bi))

- **Power BI report for managers:** 3 pages on the dbt marts, with DAX measures checked against the warehouse and row-level security by city.

---

## Why

Supermarkets lose money in both directions: too little stock means empty shelves and lost sales, too much means waste, especially for perishable food. Shelfcast turns daily sales history, the calendar, holidays and promotions into forecasts a store can order from. Oil prices and weather were tested and left out, because they barely change sales ([analysis](notebooks/02_eda.ipynb)).

## Data

| Source | What | Size |
|---|---|---|
| [Corporación Favorita (Kaggle)](https://www.kaggle.com/competitions/favorita-grocery-sales-forecasting/data) | Daily item sales for 54 stores in Ecuador, 2013-01-01 to 2017-08-15, plus stores, items, transactions, holidays and oil prices | 125M sales rows |
| [Open-Meteo](https://open-meteo.com/) historical weather (ERA5) | Daily max/min temperature and precipitation for the 22 store cities, 2013-01-01 to 2017-08-15 | 37,136 rows |

The raw data is not included in this repo (size and licence). See [Getting started](#getting-started) to download it.

Weather data by [Open-Meteo.com](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), based on ERA5 from the Copernicus Climate Change Service. City coordinates from the Open-Meteo Geocoding API (GeoNames).

## Architecture

```mermaid
flowchart TD
    A[Kaggle CSVs + Open-Meteo weather] --> B[Python ingest]
    B --> C[(PostgreSQL: raw)]
    C --> D[dbt: staging → intermediate → marts + tests]
    D --> P[Power BI report for managers]
    D --> N[EDA notebook]
    A --> K[PySpark load on Databricks: shelfcast.raw]
    K --> L[Same dbt project on Databricks: marts + tests]
    L --> M[PySpark feature table: 160M rows]
    M --> E[Baselines, Ridge, LightGBM forecast, spike classifier + SHAP]
    E --> F[MLflow: experiments + model registry]
    F --> S[Batch scoring, orders, days at risk]
    S --> T[(PostgreSQL: serving)]
    D --> R[Review: real sales from the warehouse]
    R --> T
    T --> G[FastAPI app: pages + JSON API]
```

| Layer | Tools |
|---|---|
| Ingestion | Python, pandas, psycopg2 (PostgreSQL `COPY`), requests (Open-Meteo APIs), PySpark on Databricks |
| Warehouse | PostgreSQL and Databricks (Delta tables), dbt Core (with data tests and docs) |
| Feature engineering | PySpark on Databricks |
| Modelling | scikit-learn (Ridge, logistic regression), LightGBM, Optuna, SHAP; final training on Kaggle |
| Tracking and registry | MLflow |
| Serving | PostgreSQL serving schema, FastAPI, Jinja2, Chart.js |
| Reporting | Power BI Desktop (Import mode, DAX, row-level security) |
| Testing | pytest (unit tests and app smoke tests), dbt data tests, checks inside every script |
| Packaging and CI | Docker (the app image), GitHub Actions (the tests on every push) |

## Warehouse

The dbt project in `shelfcast_dbt/` turns the raw tables into a tested warehouse. It follows the medallion pattern: raw is bronze, staging and intermediate are silver, marts are gold.

| Layer | PostgreSQL schema | What it does |
|---|---|---|
| Sources | `raw` | Untouched copies of the CSVs and weather tables, loaded by `scripts/` |
| Staging | `analytics_staging` | One view per source: renames and type fixes only |
| Intermediate | `analytics_intermediate` | Shared logic used by more than one mart (holidays) |
| Marts | `analytics_marts` | The tables everything downstream reads |

The marts are several fact tables at different grains that share the same dimensions:

```
                      dim_item
                         │
dim_store ────────── fct_sales ────────── dim_date
   │  │            (125M rows)               │
   │  └── fct_transactions              fct_oil_daily
   ├───── fct_weather_daily (via city)
   └───── dim_place_holidays (via city / state)
```

| Table | Grain | Holds |
|---|---|---|
| `fct_sales` | store × item × day | Units sold and promotion flag, exactly as recorded |
| `fct_sales_daily_store_family` | store × family × day | Daily totals per product family, a summary of `fct_sales` (2.06M rows) with a reconciliation test |
| `fct_transactions` | store × day | Receipts per store |
| `fct_oil_daily` | day | Oil price, last known price carried over weekends |
| `fct_weather_daily` | city × day | Max/min temperature and precipitation |
| `dim_date` | day | Calendar, paydays, national holidays (only things known in advance) |
| `dim_store` | store | City, province, type, coordinates |
| `dim_item` | item | Family, class, perishable |
| `dim_place_holidays` | date × place | Regional and local holidays |

Every table has a primary-key test, and every fact key is tested against its dimension. Holiday rows are squashed to one per date and place before any join, so joins can't duplicate sales. The marts record what happened (returns, gaps, outliers included); forecast-specific cleaning happens in the [feature table](#feature-table-on-databricks). Column details are in the [data dictionary](docs/data_dictionary.md#warehouse-dbt-marts).

## Business report (Power BI)

A Power BI report for managers, built on the dbt marts: 3 pages, DAX measures checked against the warehouse, and row-level security by city. Screenshots of every page are in [powerbi/](powerbi/README.md).

![Sales overview page](docs/images/powerbi_sales_overview.png)

## Feature table on Databricks

The models need one row for every series (one item in one store) on every day the store was open, with the sales 14, 21, 28 and 364 days earlier. Built from the 125 million sales rows, that is 192,412,080 rows before the closed days and the days before 2014-04-01 are removed.

**Why Databricks:** a timing test in PostgreSQL, on a 10% sample, estimated about 76 minutes for the full table, and more sort memory did not help. So this one step runs with PySpark on Databricks, which splits the work across many workers. The rest of the project (warehouse, analysis, Power BI) stays on PostgreSQL. The models read exports of the feature table on a laptop and on Kaggle.

**The Databricks pipeline** (catalog shelfcast):

```
1. databricks/01_load_raw.ipynb                raw files          -> shelfcast.raw.*         the raw tables; row counts match PostgreSQL
2. dbt build --target databricks               shelfcast.raw      -> shelfcast.analytics_*   the same dbt project: 18 models, 49 tests
3. databricks/02_build_features.ipynb          the marts          -> shelfcast.features.daily_sales_features
4. databricks/03_export_modelling_data.ipynb   the feature table  -> the files the models read (samples, test window, spike labels)
```

**The table:** 160,737,414 rows and 35 columns, from 2014-04-01 to 2017-08-15. Every input is known 14 days before its day, because the models forecast 14 days ahead. Every column, its basis and the columns left out on purpose are in [features.md](docs/features.md).

- **Zero days added with care:** a day with no sale counts as 0 only when the store was open, and only from the series' first sale. 7 product families with a 4 to 5 month gap in 2015 start again after the gap ([DI-28](docs/data_issues.md)).
- **Checked:** every sale landed on exactly one day (totals match to the last digit), the lags were checked by hand and by a second method (0 of 157,330,839 rows differ), and no join added rows.
- **Very large days capped for training only:** 11,833 days (0.0074%) are lowered; the models are always scored against the real sales ([DI-15](docs/data_issues.md)).

The table lives on Databricks, not in this repo. The three steps above rebuild it (see [Getting started](#getting-started)).

## Results

**How every forecast is scored** ([evaluation](docs/evaluation.md)): 4 validation folds and 1 test window, each a forecast date and the 14 days after it, split by time. Every choice was made on the folds; the test window (forecast date 2017-08-01) was scored once, at the end. WAPE is the total error as a percent of total sales (lower is better); bias above 0 means forecasting too much.

**The model ladder** (4 validation folds, 10% sample of the series):

| Step | WAPE | Bias |
|---|---|---|
| 4-week average, same weekday ([notebook](notebooks/03_baselines.ipynb)) | 61.0% | -4.1% |
| Ridge, core features + store and item ([notebook](notebooks/04_ridge.ipynb)) | 57.6% | -26.9% |
| LightGBM, Tweedie objective, 19 features, tuned ([notebook](notebooks/05_lightgbm.ipynb)) | 53.26% | -3.57% |

The Tweedie objective fixed the forecasts that were too low in total (bias -24.72% with a log1p target, +0.20% with Tweedie).

**The final forecaster on the test window** (2,437,820 rows; [notebook](notebooks/06_final_models.ipynb), [Kaggle run](kaggle/01_final_model_all_series.ipynb)):

| Level | Final model | 4-week average |
|---|---|---|
| One item, one store, one day | 54.41% | 62.15% |
| One item, one store, 14-day total (what an order needs) | 27.21% | 31.61% |
| One family, one store, one day | 13.07% | 17.49% |

**How to read the 54.41%** ([analysis](notebooks/07_model_analysis.ipynb)):

- **It is the hardest level to forecast.** Even a perfect forecast would score 27.56% on these days (the noise floor), because one item's daily sales go up and down by chance.
- **The error depends on size:** 200.14% for the smallest sellers, 42.08% for the largest, who sell 53% of the units. For the smallest sellers, the orders use the 4-week average.
- **The model wins almost everywhere:** in all 54 stores, all 22 cities and 28 of 33 families. The groups where the 4-week average wins sell 1.89% of the units or less.
- **What drives it (SHAP):** recent sales first, then the item and the store, then the weekday, promotions and the day of the month.

**The spike classifier** ([notebook](notebooks/08_spike_classifier.ipynb), [Kaggle run](kaggle/02_final_spike_classifier.ipynb)). A spike is a day that sells more than 3 times its normal sales and more than 10 units. Spikes are 1.65% of days but hold 8.91% of the units sold. On the test window:

| Method | Share of flags that are real spikes (precision) | Share of spikes flagged (recall) |
|---|---|---|
| Random guess | 1.57% | |
| Rule: flag every promotion day | 7.58% | 29.50% |
| LightGBM classifier, threshold 0.2687 | **37.26%** | 13.16% |

Most spikes are still not flagged, and 6 in 10 flags are false alarms. So the flags do not change the orders: the app shows each flagged day with its probability and its top 3 reasons, and the store manager decides.

**The orders** ([notebook](notebooks/09_order_quantities.ipynb)). Each order is the 14-day forecast plus the safety margin of its group, rounded up. The margins were set on the validation folds; on the test, the same recipe was applied to the 4-week average, and both were compared on the same 173,069 orders:

| | Orders from the model | Orders from the 4-week average |
|---|---|---|
| Orders that covered their sales | 93.74% | 93.64% |
| Units short (% of units sold) | 4.46% | 4.71% |
| Units left over (% of units sold) | 51.52% | 64.64% |

Covering 9 in 10 orders costs stock, so the units left over mean little on their own. What matters is the comparison: 20.3% fewer units left over, with fewer units short.

## How the pipeline runs

The models were trained once. The scripts below then run them the way a store chain would every week: score, build the orders, and two weeks later check them against what really sold. The data ends on 2017-08-15, so here they run once, for the forecast date 2017-08-01. On growing data, a scheduler (such as a Databricks Job) would run them every week.

```
scripts/register_models.py     the two final models -> MLflow model registry (version 1, alias champion)
scripts/score_models.py        registry -> serving.forecasts, serving.spike_risk, serving.spike_reasons (top 3 SHAP reasons)
scripts/build_orders.py        forecasts -> serving.orders and serving.days_at_risk (uses only what is known on the forecast date)
        ... two weeks pass ...
scripts/evaluate_forecasts.py  real sales from the warehouse -> serving.accuracy
app/main.py                    serving schema -> pages and JSON API (reads only, never runs a model)
```

- **Every prediction is labelled** with the model name and version that made it (`serving.scoring_runs`), so any number in the app can be traced to a model.
- **Checks inside the scripts:** batch scoring reproduces the Kaggle test scores (WAPE 54.41, bias 3.32, precision 0.3726), and the review step reproduces 11 numbers from notebooks 07 and 09. A script stops if a check fails.
- **Safe to run again:** each script replaces its earlier results inside one transaction.
- **Self-contained serving layer:** the app reads only the `serving` schema, so an online database needs only these small tables, not the 125-million-row warehouse.

Results of the run: 2,437,820 forecasts; 13,490 flagged days with 40,470 reasons; 174,130 orders (139,614 from the model, 34,516 from the 4-week average for the smallest sellers without a promotion).

## The app

A FastAPI app with pages for people and a JSON API for other systems. Each page answers one question. A plain answer comes first, for a store manager; a "Behind this page" box names the methods, for a reviewer.

**Orders: how many units of each item should this store order for 2 to 15 August?** Click any order to see the recipe behind it.

![Orders page with an order slip](docs/images/app_orders_receipt.png)

**Days at risk: on which days might an item sell far more than usual?** Each flagged day shows its probability, the size a spike would need, and the model's top 3 reasons in plain words.

![Days at risk page](docs/images/app_days_at_risk.png)

**Forecast accuracy: can these orders be trusted?** The scores from the review step, overall and by store or family, next to the 4-week average.

![Forecast accuracy page](docs/images/app_accuracy.png)

![Average error per day for all 54 stores](docs/images/app_accuracy_by_store.png)

**JSON API** (listed with a "Try it out" button on `/docs`):

| Address | Inputs | What comes back |
|---|---|---|
| `/api/orders` | `store` (required), `family` | The scoring run, and every order with its raw numbers |
| `/api/days-at-risk` | `store` (required), `family` | The scoring run, and each flagged day with its reasons (input, value, push) |
| `/api/accuracy` | `breakdown` (`store` or `family`) | The overall scores and one row per store or family |

Each page and its API address use the same loading function, so they always show the same numbers.

## Progress

- [x] Project setup (uv, Python 3.12)
- [x] Profiling of all six raw files ([notebook](notebooks/01_profiling.ipynb), [data dictionary](docs/data_dictionary.md))
- [x] Raw data loaded into PostgreSQL (125,497,040 sales rows, all counts checked against profiling)
- [x] City coordinates and historical weather for 22 cities
- [x] dbt warehouse: staging, intermediate and marts with 49 data tests and docs (also connected to Databricks)
- [x] Raw data loaded into Databricks straight from Kaggle with PySpark, row counts checked against PostgreSQL ([notebook](databricks/01_load_raw.ipynb))
- [x] The same dbt warehouse built and tested on Databricks (18 models, 49 tests)
- [x] Exploratory analysis: 7 chapters, each ending in a decision for the model ([notebook](notebooks/02_eda.ipynb))
- [x] Feature table on Databricks with PySpark, 160,737,414 rows, leakage-checked ([notebook](databricks/02_build_features.ipynb), [columns](docs/features.md))
- [x] Evaluation design: 5 windows split by time, WAPE, MAE and bias, with unit tests ([evaluation](docs/evaluation.md))
- [x] Two baselines built from the feature table: the score every model must beat ([notebook](notebooks/03_baselines.ipynb))
- [x] Ridge and LightGBM forecasts, tracked in MLflow ([Ridge](notebooks/04_ridge.ipynb), [LightGBM](notebooks/05_lightgbm.ipynb))
- [x] Final forecaster trained on every series on Kaggle, scored once on the test window ([notebook](notebooks/06_final_models.ipynb))
- [x] Error analysis and SHAP ([notebook](notebooks/07_model_analysis.ipynb))
- [x] Spike classifier with SHAP ([notebook](notebooks/08_spike_classifier.ipynb))
- [x] Order quantities ([notebook](notebooks/09_order_quantities.ipynb))
- [x] Power BI report for managers: sales overview, stores and store detail, with row-level security
- [x] MLflow model registry, batch scoring, orders and review into a PostgreSQL serving schema
- [x] FastAPI app: orders, days at risk, forecast accuracy and a JSON API
- [x] Docker image for the app, and CI on GitHub Actions that runs the tests on every push

## Repo layout

```
shelfcast/
├── .github/workflows/   # tests.yml: CI, runs the tests on every push
├── app/                 # the FastAPI app
│   ├── main.py              # routes: the pages and the JSON API
│   ├── templates/           # the HTML pages (Jinja2)
│   └── static/              # style sheet and link preview image
├── data/                # raw CSVs and processed files (not in git)
├── databricks/          # notebooks that run on Databricks, in run order
│   ├── 01_load_raw.ipynb                # raw files into Databricks tables
│   ├── 02_build_features.ipynb          # the feature table the models learn from
│   └── 03_export_modelling_data.ipynb   # exports the files the models read, and the spike labels
├── docs/
│   ├── data_dictionary.md   # what every column means, and where that comes from
│   ├── data_issues.md       # data-quality problems and how each is handled
│   ├── evaluation.md        # how every forecast is split and scored
│   ├── features.md          # every column of the feature table, with its basis
│   └── images/              # screenshots of the app and the report
├── kaggle/              # the final models, trained on every series (needs more memory than a laptop)
├── notebooks/
│   ├── 01_profiling.ipynb          # first look at every raw file
│   ├── 02_eda.ipynb                # exploratory analysis: what drives sales, and the decisions for the model
│   ├── 03_baselines.ipynb          # the two baselines every model must beat
│   ├── 04_ridge.ipynb              # Ridge, the linear benchmark
│   ├── 05_lightgbm.ipynb           # LightGBM: target, training start, features, tuning
│   ├── 06_final_models.ipynb       # the final forecaster and its test score
│   ├── 07_model_analysis.ipynb     # where the model wins and loses, and SHAP
│   ├── 08_spike_classifier.ipynb   # spike labels, the classifier, its threshold and SHAP
│   └── 09_order_quantities.ipynb   # from forecast to order, and the test against the 4-week average
├── powerbi/
│   ├── README.md                     # screenshots of every page
│   └── shelfcast_sales_report.pbix   # Power BI report (open with Power BI Desktop)
├── scripts/             # load the raw data; register, score, build orders and review
├── shelfcast_dbt/       # dbt project
│   ├── models/staging/      # one view per raw table + sources.yml (source tests)
│   ├── models/intermediate/ # shared logic (holidays)
│   ├── models/marts/        # fact and dimension tables + marts.yml (model tests)
│   ├── tests/               # custom tests on the raw data
│   └── profiles.yml         # connections (PostgreSQL and Databricks), secrets read from .env
├── sql/                 # checks run after each load (kept for reference; they now also run as dbt tests)
├── src/shelfcast/       # reusable Python code: metrics, evaluation windows, data loading, modelling,
│                        # the order recipe, reasons in words, database connection
├── tests/               # unit tests and app smoke tests (uv run pytest)
├── Dockerfile           # the image for the app (.dockerignore keeps secrets and data out)
├── pyproject.toml
└── uv.lock
```

## Getting started

**Prerequisites:** Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL.

1. **Install dependencies**
   ```bash
   uv sync
   ```
2. **Download the data.** On the [Kaggle data page](https://www.kaggle.com/competitions/favorita-grocery-sales-forecasting/data), accept the competition rules, download the files and extract these CSVs into `data/raw/`:
   `train.csv`, `items.csv`, `stores.csv`, `transactions.csv`, `oil.csv`, `holidays_events.csv`
3. **Database.** Create a PostgreSQL database called `shelfcast` with a schema called `raw`. Copy `.env.example` to `.env` and fill in your connection details (`.env` is never committed).
4. **Load the data** (run from the repo root, in this order):
   ```bash
   uv run python scripts/test_connection.py   # checks the database connection
   uv run python scripts/load_raw.py          # stores, items, oil, holidays_events, transactions
   uv run python scripts/load_train.py        # train (125M rows, uses PostgreSQL COPY)
   uv run python scripts/geocode_cities.py    # coordinates for the 22 store cities
   uv run python scripts/load_weather.py      # daily weather for those cities (takes about 4 minutes)
   ```
   The checks in `sql/raw_checks.sql` and `sql/weather_checks.sql` list the expected results.
5. **Build and test the warehouse** (run from inside `shelfcast_dbt/`; dbt reads the connection details from `.env`):
   ```bash
   uv run --env-file ../.env dbt deps      # installs dbt_utils
   uv run --env-file ../.env dbt build     # builds every model and runs every test (fct_sales takes about 20 minutes)
   uv run --env-file ../.env dbt docs generate
   uv run --env-file ../.env dbt docs serve   # model documentation and lineage graph in the browser
   ```
   After the first build, `dbt build --exclude fct_sales` rebuilds everything except the 125M-row table.
   For the Databricks version, fill in the `DATABRICKS_*` values in `.env` and add `--target databricks`.
6. **Databricks (needed for the feature table).** In a Databricks workspace, in this order:
   1. Store your Kaggle API token as a Databricks secret named kaggle_api_token in shelfcast.raw. The notebook reads it by name, so the token never appears in a notebook.
   2. Export raw.city_coordinates and raw.weather_daily from PostgreSQL as CSV files with a header row (city_coordinates.csv, weather_daily.csv) and upload them to /Volumes/shelfcast/raw/landing/open_meteo.
   3. Import and run databricks/01_load_raw.ipynb.
   4. Build the warehouse on Databricks, from inside shelfcast_dbt/:
      ```bash
      uv run --env-file ../.env dbt build --target databricks
      ```
   5. Import and run databricks/02_build_features.ipynb.
   6. Import and run databricks/03_export_modelling_data.ipynb. Download the files it writes to data/processed/, with the names given in each section. The notebooks and the Kaggle runs read them.
7. **Models.** Run notebooks/03 to 09 in order. The two final models are trained on Kaggle (kaggle/01 and kaggle/02, up to about 29 GB of memory); save their model files in data/processed/ as the notebooks say. Every run is logged to MLflow in `mlflow.db` at the repo root (not in git). To browse the runs:
   ```bash
   uv run mlflow ui --backend-store-uri sqlite:///mlflow.db
   ```
8. **The pipeline** (run from the repo root, in this order; each script prints its checks):
   ```bash
   uv run python scripts/register_models.py      # the two final models into the MLflow registry
   uv run python scripts/score_models.py         # forecasts, spike probabilities and reasons into the serving schema
   uv run python scripts/build_orders.py         # orders and days at risk
   uv run python scripts/evaluate_forecasts.py   # the review against the real sales
   ```
9. **The app:**
   ```bash
   uv run uvicorn app.main:app --reload
   ```
   Open http://localhost:8000 for the pages, or http://localhost:8000/docs for the API.

   Or with Docker (Docker Desktop). The image holds only the app; it reads the serving tables from your PostgreSQL:
   ```bash
   docker build -t shelfcast-app .
   docker run --rm --env-file .env -e DB_HOST=host.docker.internal -p 8000:8000 shelfcast-app
   ```
10. **Tests:** `uv run pytest` runs the 29 tests: 26 unit tests (scoring functions, evaluation windows, data loading, modelling helpers, the order recipe and the reasons in words) and 3 smoke tests that check the app starts and answers. GitHub Actions runs the same tests on every push (.github/workflows/tests.yml).
11. **Power BI report (optional, Windows).** Open `powerbi/shelfcast_sales_report.pbix` in Power BI Desktop. The saved data opens straight away. To refresh from your own database, go to Transform data, Edit parameters, set `Server` and `Database`, then Refresh and enter your PostgreSQL login. No password is stored in the file.

## Documentation

- [Data dictionary](docs/data_dictionary.md): every column, labelled Official (Kaggle), Observed (our checks) or Unknown
- [Data issues](docs/data_issues.md): every data problem found and how it is handled
- [Exploratory analysis](notebooks/02_eda.ipynb): findings and decisions, with a summary at the top and a decisions table at the end
- [Feature table](docs/features.md): every column, why it is there, and what was left out
- [Evaluation](docs/evaluation.md): how every forecast is split and scored, and why the windows have these dates
- [Modelling notebooks](notebooks/): baselines, Ridge, LightGBM, the final models, error analysis, the spike classifier and the orders, each with a summary at the top
- [Databricks notebooks](databricks/) and [Kaggle notebooks](kaggle/): the raw load, the feature table, the exports and the final training runs
- [Business report](#business-report-power-bi): the Power BI pages, screenshots and design choices

## Author

Mahdhi Shafraz, Data Science undergraduate, SLIIT. [LinkedIn](https://www.linkedin.com/in/mahdhi-shafraz/)

Every design decision and data issue is documented in this repo.