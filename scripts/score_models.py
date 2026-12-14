# Batch scoring: runs the two registered champion models on the test window and writes their predictions
# to the serving tables in PostgreSQL, where the app reads them.
#
# Why this step exists, even though the data is fixed:
# - the days-at-risk page needs the top reasons (SHAP) for each flagged day, and only the loaded model can give them
# - it loads the models from the MLflow registry, so every prediction is labelled with the model version that made it
# - on this one forecast date it must reproduce Kaggle's test scores, which proves the models, the columns
#   and the category columns all work outside Kaggle
# On growing data, this step would run every week for the new forecast date.
#
# Safe to run again: an earlier run for the same model, version and forecast date is replaced, inside one transaction.
# The orders, days at risk and accuracy built from the earlier run are deleted with it, because they are out of date:
# after a rerun, run scripts/build_orders.py and scripts/evaluate_forecasts.py again.
# Run from the repo root (it takes a few minutes): uv run python scripts/score_models.py

from datetime import datetime

import mlflow
import pandas as pd
import shap
from mlflow import MlflowClient
from sklearn.metrics import average_precision_score

from shelfcast.data import load_modelling_sample
from shelfcast.database import connect, copy_rows, table_exists
from shelfcast.modelling import score_windows
from shelfcast.windows import make_windows, scored_rows_for_window

FORECASTER_NAME = 'shelfcast_forecaster'
CLASSIFIER_NAME = 'shelfcast_spike_classifier'

# the test scores the Kaggle runs printed for this forecast date (kaggle/01 and kaggle/02, logged in MLflow)
# this comparison is a one-time proof: on a new forecast date there is nothing to compare against yet
KAGGLE_FORECASTER_WAPE = 54.41
KAGGLE_FORECASTER_BIAS = 3.32
KAGGLE_FORECASTER_MAE = 2.552
KAGGLE_CLASSIFIER_AVERAGE_PRECISION = 0.2009
KAGGLE_CLASSIFIER_PRECISION = 0.3726
KAGGLE_CLASSIFIER_RECALL = 0.1316

# inputs that are never empty (docs/features.md); the lags can be empty, and LightGBM handles that
COLUMNS_NEVER_EMPTY = [
    'day_of_week',
    'day_of_month',
    'family',
    'on_promotion',
    'store_nbr',
    'item_nbr',
    'item_class',
    'is_perishable',
]

# how many reasons are kept for each flagged day (the biggest pushes up)
REASONS_PER_DAY = 3

# the tables the later steps build from a scoring run, and the column that points to the run
# (scripts/build_orders.py makes orders and days_at_risk; scripts/evaluate_forecasts.py makes accuracy)
TABLES_BUILT_FROM_A_RUN = [
    ['orders', 'scoring_run_id'],
    ['days_at_risk', 'classifier_run_id'],
    ['days_at_risk', 'forecaster_run_id'],
    ['accuracy', 'forecaster_run_id'],
]


def check_inputs(rows, model_columns):
    # Stops the script if the inputs are not what the model needs.

    # 1. every column the model was trained on is there
    missing_columns = []
    for column in model_columns:
        if column not in rows.columns:
            missing_columns.append(column)
    if len(missing_columns) > 0:
        raise ValueError('columns missing: ' + str(missing_columns))

    # 2. no empty values in the columns that are never empty
    for column in COLUMNS_NEVER_EMPTY:
        if column in model_columns:
            empty_values = rows[column].isna().sum()
            if empty_values > 0:
                raise ValueError(column + ' has ' + str(empty_values) + ' empty values')

    print('inputs checked: ', len(model_columns), 'columns, ', len(rows), 'rows')


def check_score(name, found, kaggle, decimals):
    # Stops the script if a score does not match the Kaggle run (rounded as Kaggle's number is).
    print(name, ': ', round(found, decimals), ' Kaggle: ', kaggle)
    if round(found, decimals) != kaggle:
        raise ValueError(name + ' does not match the Kaggle run')


def replace_earlier_run(cursor, model_name, model_version, forecast_date):
    # Deletes an earlier run for the same model, version and forecast date: its rows in every table,
    # including the rows the later steps built from it. Every row that points to the run must go before the run itself,
    # or PostgreSQL refuses the delete (the foreign keys protect against rows pointing to a run that no longer exists).
    cursor.execute(
        'select scoring_run_id from serving.scoring_runs '
        'where model_name = %s and model_version = %s and forecast_date = %s',
        (model_name, model_version, forecast_date))
    earlier_runs = cursor.fetchall()

    for earlier_run in earlier_runs:
        earlier_run_id = earlier_run[0]

        # 1. the rows the later steps built from this run (a table that was never made has nothing to delete)
        for table, run_column in TABLES_BUILT_FROM_A_RUN:
            if table_exists(cursor, table):
                cursor.execute('delete from serving.' + table + ' where ' + run_column + ' = %s', (earlier_run_id,))

        # 2. the run's own rows, then the run
        for table in ['forecasts', 'spike_risk', 'spike_reasons']:
            cursor.execute('delete from serving.' + table + ' where scoring_run_id = %s', (earlier_run_id,))
        cursor.execute('delete from serving.scoring_runs where scoring_run_id = %s', (earlier_run_id,))

    if len(earlier_runs) > 0:
        print(model_name, ': replaced the earlier run for', forecast_date,
              '(any orders, days at risk and accuracy built from it were deleted too: run build_orders.py and evaluate_forecasts.py again)')
    else:
        print(model_name, ': first run for', forecast_date)


def add_run(cursor, model_name, model_version, forecast_date, scored_at, threshold):
    # Adds one row to scoring_runs and gives back its new scoring_run_id.
    cursor.execute(
        'insert into serving.scoring_runs (model_name, model_version, forecast_date, scored_at, threshold) '
        'values (%s, %s, %s, %s, %s) returning scoring_run_id',
        (model_name, model_version, forecast_date, scored_at, threshold))
    return cursor.fetchone()[0]


# Stage 1: the forecaster

# 1. the champion forecaster from the registry, and its version number
mlflow.set_tracking_uri('sqlite:///mlflow.db')
client = MlflowClient()
forecaster_version = client.get_model_version_by_alias(FORECASTER_NAME, 'champion')
forecaster = mlflow.lightgbm.load_model('models:/' + FORECASTER_NAME + '@champion')
forecaster_columns = forecaster.feature_name()
print(FORECASTER_NAME, ': version', forecaster_version.version)

# 2. the test window: forecast date 2017-08-01 (src/shelfcast/windows.py)
windows = make_windows()
test_row = windows[windows['window'] == 'test'].iloc[0]
forecast_date = test_row['forecast_date'].date()
print('forecast date: ', forecast_date)

# 3. every series' rows in the test window, with small types; numbers that are names become categories
#    (the same steps as kaggle/01_final_model_all_series.ipynb)
window_rows = load_modelling_sample('data/processed/test_window_all_series.parquet')
for column in ['store_nbr', 'item_nbr', 'item_class']:
    window_rows[column] = window_rows[column].astype('category')

# 4. the scored rows: the 14 days after the forecast date, for every series that existed on it
scored_rows = scored_rows_for_window(window_rows, test_row)
check_inputs(scored_rows, forecaster_columns)

# 5. the forecasts (a forecast below 0 becomes 0, as in every notebook)
forecasts = scored_rows[['window', 'store_nbr', 'item_nbr', 'date', 'sales']].copy()
forecasts['forecast'] = forecaster.predict(scored_rows[forecaster_columns])
forecasts['forecast'] = forecasts['forecast'].clip(lower=0)

# 6. the check: the same test scores as the Kaggle run
scores = score_windows(forecasts)
test_scores = scores[scores['window'] == 'test'].iloc[0]
check_score('forecaster WAPE', test_scores['wape'], KAGGLE_FORECASTER_WAPE, 2)
check_score('forecaster bias', test_scores['bias'], KAGGLE_FORECASTER_BIAS, 2)
check_score('forecaster MAE', test_scores['mae'], KAGGLE_FORECASTER_MAE, 3)
print()

# Stage 2: the spike classifier

# 1. the champion classifier, its version number and its threshold (a tag on the version, chosen in notebook 08)
classifier_version = client.get_model_version_by_alias(CLASSIFIER_NAME, 'champion')
classifier = mlflow.lightgbm.load_model('models:/' + CLASSIFIER_NAME + '@champion')
classifier_columns = classifier.feature_name()
threshold = float(classifier_version.tags['threshold'])
print(CLASSIFIER_NAME, ': version', classifier_version.version, ', threshold', round(threshold, 4))

# 2. the classifier's rows in the test window; numbers that are names become categories
#    (the same steps as kaggle/02_final_spike_classifier.ipynb and notebooks/08_spike_classifier.ipynb, section 9)
classifier_rows = load_modelling_sample('data/processed/classifier_test_window_all_series.parquet')
for column in ['store_nbr', 'item_nbr', 'store_cluster', 'item_class']:
    classifier_rows[column] = classifier_rows[column].astype('category')

# 3. the scored days with a spike label: the days the classifier was trained and tested on
#    (a day has a label when its series has the same weekday 7, 14, 21 and 28 days before)
risk_days = scored_rows_for_window(classifier_rows, test_row)
risk_days = risk_days[risk_days['is_spike'].notna()].copy()
risk_days['is_spike'] = risk_days['is_spike'].astype('int8')
check_inputs(risk_days, classifier_columns)

# 4. each day's chance of a spike, and the flag at the threshold
risk = risk_days[['store_nbr', 'item_nbr', 'date', 'is_spike']].copy()
risk['probability'] = classifier.predict(risk_days[classifier_columns])
risk['is_flagged'] = risk['probability'] >= threshold
print('scored days: ', len(risk), ' flagged: ', risk['is_flagged'].sum())

# 5. the check: the same test scores as the Kaggle run (average precision, and precision and recall at the threshold)
flagged_days = risk[risk['is_flagged']]
average_precision = average_precision_score(risk['is_spike'], risk['probability'])
precision = flagged_days['is_spike'].mean()
recall = flagged_days['is_spike'].sum() / risk['is_spike'].sum()
check_score('classifier average precision', average_precision, KAGGLE_CLASSIFIER_AVERAGE_PRECISION, 4)
check_score('classifier precision', precision, KAGGLE_CLASSIFIER_PRECISION, 4)
check_score('classifier recall', recall, KAGGLE_CLASSIFIER_RECALL, 4)
print()

# Stage 3: the reasons for each flagged day (SHAP)

# 1. the inputs of the flagged days only (risk has the same rows, in the same order, as risk_days)
flagged_inputs = risk_days[risk['is_flagged'].values]

# 2. the pushes of every input on every flagged day, in log-odds (TreeExplainer reads the model's trees directly)
explainer = shap.TreeExplainer(classifier)
shap_values = explainer(flagged_inputs[classifier_columns])

# 3. for each flagged day: the inputs that pushed its risk up the most
reason_tables = []
for position in range(len(flagged_inputs)):
    day = flagged_inputs.iloc[position]

    # 3a. every input of this day, with its value and its push
    pushes = pd.DataFrame({
        'input_name': classifier_columns,
        'input_value': shap_values.data[position],
        'push': shap_values.values[position],
    })

    # 3b. only the pushes up (a push down argues against the risk), biggest first
    pushes_up = pushes[pushes['push'] > 0]
    pushes_up = pushes_up.sort_values('push', ascending=False)
    top_reasons = pushes_up.head(REASONS_PER_DAY).copy()

    # 3c. the day it belongs to, and the rank of each reason (1 = the biggest push)
    top_reasons['reason_rank'] = range(1, len(top_reasons) + 1)
    top_reasons['store_nbr'] = day['store_nbr']
    top_reasons['item_nbr'] = day['item_nbr']
    top_reasons['date'] = day['date']
    reason_tables.append(top_reasons)

reasons = pd.concat(reason_tables, ignore_index=True)

# 4. values of different kinds (numbers, flags, names) are stored as text;
#    an empty lag (for example sales_364_days_before in a series' first year) becomes the word 'empty'
reasons['input_value'] = reasons['input_value'].astype(str)
reasons['input_value'] = reasons['input_value'].fillna('empty')
print('reasons: ', len(reasons), ' for flagged days: ', len(flagged_inputs))
print()

# Stage 4: write everything to the serving tables (only reached when every check above has passed)

# 1. the rows to write, with plain whole numbers for the store and the item (category columns cannot be written)
forecast_rows = forecasts[['store_nbr', 'item_nbr', 'date', 'forecast']].copy()
risk_rows = risk[['store_nbr', 'item_nbr', 'date', 'probability', 'is_flagged']].copy()
reason_rows = reasons[['store_nbr', 'item_nbr', 'date', 'reason_rank', 'input_name', 'input_value', 'push']].copy()
for rows in [forecast_rows, risk_rows, reason_rows]:
    rows['store_nbr'] = rows['store_nbr'].astype('int64')
    rows['item_nbr'] = rows['item_nbr'].astype('int64')

# 2. the tables, made the first time only (a primary key on each, so the database refuses a duplicate row)
create_tables = '''
create schema if not exists serving;

create table if not exists serving.scoring_runs (
    scoring_run_id  serial primary key,
    model_name      text not null,
    model_version   integer not null,
    forecast_date   date not null,
    scored_at       timestamp not null,
    threshold       double precision
);

create table if not exists serving.forecasts (
    scoring_run_id  integer not null references serving.scoring_runs (scoring_run_id),
    store_nbr       smallint not null,
    item_nbr        integer not null,
    date            date not null,
    forecast        double precision not null,
    primary key (scoring_run_id, store_nbr, item_nbr, date)
);

create table if not exists serving.spike_risk (
    scoring_run_id  integer not null references serving.scoring_runs (scoring_run_id),
    store_nbr       smallint not null,
    item_nbr        integer not null,
    date            date not null,
    probability     double precision not null,
    is_flagged      boolean not null,
    primary key (scoring_run_id, store_nbr, item_nbr, date)
);

create table if not exists serving.spike_reasons (
    scoring_run_id  integer not null references serving.scoring_runs (scoring_run_id),
    store_nbr       smallint not null,
    item_nbr        integer not null,
    date            date not null,
    reason_rank     smallint not null,
    input_name      text not null,
    input_value     text not null,
    push            double precision not null,
    primary key (scoring_run_id, store_nbr, item_nbr, date, reason_rank)
);
'''

# 3. connect (src/shelfcast/database.py)
connection = connect()
scored_at = datetime.now()

# 4. one transaction: everything below is saved together at the end, or nothing is saved if any step fails
with connection:
    with connection.cursor() as cursor:
        cursor.execute(create_tables)

        # 4a. the forecaster's run and its forecasts
        replace_earlier_run(cursor, FORECASTER_NAME, int(forecaster_version.version), forecast_date)
        forecaster_run_id = add_run(cursor, FORECASTER_NAME, int(forecaster_version.version), forecast_date,
                                    scored_at, None)
        forecast_rows.insert(0, 'scoring_run_id', forecaster_run_id)
        copy_rows(cursor, forecast_rows, 'forecasts')

        # 4b. the classifier's run, its spike risk and its reasons
        replace_earlier_run(cursor, CLASSIFIER_NAME, int(classifier_version.version), forecast_date)
        classifier_run_id = add_run(cursor, CLASSIFIER_NAME, int(classifier_version.version), forecast_date,
                                    scored_at, threshold)
        risk_rows.insert(0, 'scoring_run_id', classifier_run_id)
        reason_rows.insert(0, 'scoring_run_id', classifier_run_id)
        copy_rows(cursor, risk_rows, 'spike_risk')
        copy_rows(cursor, reason_rows, 'spike_reasons')

# 5. the check: did every row arrive? (read back from the database, after the transaction is saved)
row_checks = [
    ['forecasts', forecaster_run_id, len(forecast_rows)],
    ['spike_risk', classifier_run_id, len(risk_rows)],
    ['spike_reasons', classifier_run_id, len(reason_rows)],
]
with connection.cursor() as cursor:
    for table, run_id, expected_rows in row_checks:
        cursor.execute('select count(*) from serving.' + table + ' where scoring_run_id = %s', (run_id,))
        rows_in_database = cursor.fetchone()[0]
        print(table, ': rows in database', rows_in_database, ', expected', expected_rows,
              ', match', rows_in_database == expected_rows)
connection.close()