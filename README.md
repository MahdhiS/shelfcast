# Shelfcast

**Grocery demand forecasting and replenishment system** built on 125 million rows of real supermarket sales.

Shelfcast predicts how many units of each product each store will sell over the next 14 days, recommends order quantities, explains unusual demand, and tracks forecast accuracy over time.

> **Status:** in progress. Data engineering, exploratory analysis, the Power BI sales report, the baselines and the feature table are done. Next: the forecasting models. Results will appear here as they are produced.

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
    M --> Q[Baselines: the score to beat]
    M --> E[Models: K-means clusters, LightGBM forecast, spike classifier + SHAP]
    E --> F[MLflow experiment tracking]
    F --> G[FastAPI service + dashboard]
```

| Layer | Tools |
|---|---|
| Ingestion | Python, pandas, psycopg2 (PostgreSQL `COPY`), requests (Open-Meteo APIs), PySpark on Databricks |
| Warehouse | PostgreSQL and Databricks (Delta tables), dbt Core (with data tests and docs) |
| Feature engineering | PySpark on Databricks |
| Modelling | scikit-learn (K-means), LightGBM, SHAP |
| Tracking | MLflow |
| Serving | FastAPI, Jinja2, Chart.js |
| Reporting | Power BI Desktop (Import mode, DAX, row-level security) |
| Production (planned) | Docker, GitHub Actions, Databricks Jobs |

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

**Why Databricks:** a timing test in PostgreSQL, on a 10% sample, estimated about 76 minutes for the full table, and more sort memory did not help. So this one step runs with PySpark on Databricks, which splits the work across many workers. The rest of the project (warehouse, analysis, Power BI) stays on PostgreSQL. The baselines read a small export of the feature table on a laptop.

**The Databricks pipeline** (catalog shelfcast):

```
1. databricks/01_load_raw.ipynb                raw files          -> shelfcast.raw.*         the raw tables; row counts match PostgreSQL
2. dbt build --target databricks               shelfcast.raw      -> shelfcast.analytics_*   the same dbt project: 18 models, 49 tests
3. databricks/02_build_features.ipynb          the marts          -> shelfcast.features.daily_sales_features
4. databricks/03_export_modelling_data.ipynb   the feature table  -> a 23 MB file with the days the baselines need
```

**The table:** 160,737,414 rows and 35 columns, from 2014-04-01 to 2017-08-15. Every input is known 14 days before its day, because the models forecast 14 days ahead. Every column, its basis and the columns left out on purpose are in [features.md](docs/features.md).

- **Zero days added with care:** a day with no sale counts as 0 only when the store was open, and only from the series' first sale. 7 product families with a 4 to 5 month gap in 2015 start again after the gap ([DI-28](docs/data_issues.md)).
- **Checked:** every sale landed on exactly one day (totals match to the last digit), the lags were checked by hand and by a second method (0 of 157,330,839 rows differ), and no join added rows.
- **Very large days capped for training only:** 11,833 days (0.0074%) are lowered; the models are always scored against the real sales ([DI-15](docs/data_issues.md)).

The table lives on Databricks, not in this repo. The three steps above rebuild it (see [Getting started](#getting-started)).

## Results

**How every forecast is scored** ([evaluation](docs/evaluation.md)): 4 validation folds and 1 test window, each a forecast date and the 14 days after it, split by time. Every forecast is scored on the same 11,819,317 rows from the feature table. WAPE is the total error as a percent of total sales (lower is better); bias above 0 means forecasting too much.

**Baselines** ([notebook](notebooks/03_baselines.ipynb)):

| Baseline | WAPE, average of 4 folds | WAPE, test window | Bias, December fold |
|---|---|---|---|
| Last week (same weekday) | 68.7% | 74.4% | -21.0% |
| 4-week average (same weekday) | 61.2% | 62.1% | -21.2% |

The 4-week average is the score every model must beat. Both baselines forecast December about a fifth too low.

*Coming next:* Ridge and LightGBM forecast accuracy against these baselines, per-family accuracy, spike-classifier precision and recall, and a link to the live demo.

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
- [ ] Ridge and LightGBM forecast, tracked in MLflow
- [ ] Product clustering, spike classifier with SHAP, order quantities
- [ ] FastAPI service and monitoring dashboard
- [x] Power BI report for managers: sales overview, stores and store detail, with row-level security
- [ ] Power BI forecast accuracy page
- [ ] Databricks Job, Docker, CI, live demo

## Repo layout

```
shelfcast/
├── data/raw/            # Kaggle CSVs (not in git)
├── databricks/          # notebooks that run on Databricks, in run order
│   ├── 01_load_raw.ipynb                # raw files into Databricks tables
│   ├── 02_build_features.ipynb          # the feature table the models learn from
│   └── 03_export_modelling_data.ipynb   # exports the days the baselines need
├── docs/
│   ├── data_dictionary.md   # what every column means, and where that comes from
│   ├── data_issues.md       # data-quality problems and how each is handled
│   ├── evaluation.md        # how every forecast is split and scored
│   ├── features.md          # every column of the feature table, with its basis
│   └── images/              # report screenshots
├── notebooks/
│   ├── 01_profiling.ipynb   # first look at every raw file
│   ├── 02_eda.ipynb         # exploratory analysis: what drives sales, and the decisions for the model
│   └── 03_baselines.ipynb   # the two baselines every model must beat
├── powerbi/
│   ├── README.md                     # screenshots of every page
│   └── shelfcast_sales_report.pbix   # Power BI report (open with Power BI Desktop)
├── scripts/             # load the raw data and build the weather tables
├── shelfcast_dbt/       # dbt project
│   ├── models/staging/      # one view per raw table + sources.yml (source tests)
│   ├── models/intermediate/ # shared logic (holidays)
│   ├── models/marts/        # fact and dimension tables + marts.yml (model tests)
│   ├── tests/               # custom tests on the raw data
│   └── profiles.yml         # connections (PostgreSQL and Databricks), secrets read from .env
├── sql/                 # checks run after each load (kept for reference; they now also run as dbt tests)
├── src/shelfcast/       # reusable Python code (metrics: WAPE, MAE, bias; windows: the 5 evaluation windows)
├── tests/               # unit tests (uv run pytest)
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
   6. Import and run databricks/03_export_modelling_data.ipynb. Download the part- file it writes (in /Volumes/shelfcast/features/exports/baseline_windows) and save it as data/processed/baseline_windows.parquet. The baselines notebook reads it.
7. **Unit tests:** `uv run pytest` checks the scoring functions and the evaluation windows.
8. **Power BI report (optional, Windows).** Open `powerbi/shelfcast_sales_report.pbix` in Power BI Desktop. The saved data opens straight away. To refresh from your own database, go to Transform data, Edit parameters, set `Server` and `Database`, then Refresh and enter your PostgreSQL login. No password is stored in the file.

## Documentation

- [Data dictionary](docs/data_dictionary.md): every column, labelled Official (Kaggle), Observed (our checks) or Unknown
- [Data issues](docs/data_issues.md): every data problem found and how it is handled
- [Exploratory analysis](notebooks/02_eda.ipynb): findings and decisions, with a summary at the top and a decisions table at the end
- [Feature table](docs/features.md): every column, why it is there, and what was left out
- [Evaluation](docs/evaluation.md): how every forecast is split and scored, and why the windows have these dates
- [Baselines](notebooks/03_baselines.ipynb): the two baselines and the score to beat
- [Databricks notebooks](databricks/): the raw load, the feature table and the export, each with a summary at the top
- [Business report](#business-report-power-bi): the Power BI pages, screenshots and design choices

## Author

Mahdhi Shafraz, Data Science undergraduate, SLIIT. [LinkedIn](https://www.linkedin.com/in/mahdhi-shafraz/)

Every design decision and data issue is documented in this repo.