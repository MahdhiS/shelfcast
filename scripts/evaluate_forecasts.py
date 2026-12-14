# The review step (review time, after the 14 days): compares the forecasts and the orders with what really sold,
# for the app's forecast accuracy page ("can I trust these orders?").
#
# The real sales come from the warehouse (analytics_marts.fct_sales), the official record of what was sold,
# not from the files the forecasts and orders were built from. So when the scores below match notebooks 07 and 09,
# two independent paths agree: the warehouse in PostgreSQL, and the feature table built on Databricks.
#
# Safe to run again: earlier rows for the same scoring run are replaced, inside one transaction.
# Run from the repo root, after scripts/build_orders.py: uv run python scripts/evaluate_forecasts.py

import io
import os
from urllib.parse import quote_plus

import numpy as np
import pandas as pd
import psycopg2
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from shelfcast.metrics import wape
from shelfcast.orders import add_four_week_baseline, add_orders
from shelfcast.windows import make_windows

FORECASTER_NAME = 'shelfcast_forecaster'

# the scores printed for the test window by notebooks/07_model_analysis.ipynb (section 11)
# and notebooks/09_order_quantities.ipynb (section 5)
NOTEBOOK_MODEL_WAPE_DAY = 54.41
NOTEBOOK_BASELINE_WAPE_DAY = 62.15
NOTEBOOK_MODEL_WAPE_ORDER = 27.21
NOTEBOOK_BASELINE_WAPE_ORDER = 31.61
NOTEBOOK_ALL_ORDERS_COVERED = 93.76
NOTEBOOK_ALL_ORDERS_SHORT = 4.46
NOTEBOOK_ALL_ORDERS_LEFT_OVER = 52.0
NOTEBOOK_ORDERS_COMPARED = 173069
NOTEBOOK_MODEL_LEFT_OVER = 51.52
NOTEBOOK_BASELINE_LEFT_OVER = 64.64
NOTEBOOK_FEWER_LEFT_OVER = 20.3


def latest_run(engine, model_name, forecast_date):
    # The newest scoring run of a model for the forecast date (written by scripts/score_models.py).
    query = text('select max(scoring_run_id) as scoring_run_id from serving.scoring_runs '
                 'where model_name = :model_name and forecast_date = :forecast_date')
    result = pd.read_sql(query, engine, params={'model_name': model_name, 'forecast_date': forecast_date})
    run_id = result['scoring_run_id'][0]
    if pd.isna(run_id):
        raise ValueError('no scoring run of ' + model_name + ' for ' + str(forecast_date) + ': run score_models.py first')
    return int(run_id)


def check_score(name, found, notebook, decimals):
    # Stops the script if a score does not match the notebook (rounded as the notebook printed it).
    print(name, ': ', round(found, decimals), ' notebook: ', notebook)
    if round(found, decimals) != notebook:
        raise ValueError(name + ' does not match the notebook')


def order_results(orders, order_column):
    # The three order scores (as notebook 09): the share of orders that covered their sales,
    # and the units short and the units left over, in percent of the units sold.
    units_sold = orders['sales_total'].sum()
    covered = orders[order_column] >= orders['sales_total']
    units_short = (orders['sales_total'] - orders[order_column]).clip(lower=0)
    units_left_over = (orders[order_column] - orders['sales_total']).clip(lower=0)
    return {
        'covered_percent': covered.mean() * 100,
        'units_short_percent': units_short.sum() / units_sold * 100,
        'left_over_percent': units_left_over.sum() / units_sold * 100,
    }


def score_group(group_days, group_orders):
    # Every score of one row of the accuracy table, for one group (all, one store or one family).
    # WAPE uses every scored day and every order (as notebook 07);
    # the order results compare the two recipes on the same orders (as notebook 09).
    compared = group_orders[group_orders['baseline_has_extra_stock']]
    model_results = order_results(compared, 'order_units')
    baseline_results = order_results(compared, 'baseline_order_units')
    return {
        'orders': len(compared),
        'model_wape_day': wape(group_days['sales'], group_days['forecast']),
        'baseline_wape_day': wape(group_days['sales'], group_days['forecast_4_weeks']),
        'model_wape_order': wape(group_orders['sales_total'], group_orders['forecast_total']),
        'baseline_wape_order': wape(group_orders['sales_total'], group_orders['baseline_total']),
        'model_covered_percent': model_results['covered_percent'],
        'baseline_covered_percent': baseline_results['covered_percent'],
        'model_units_short_percent': model_results['units_short_percent'],
        'baseline_units_short_percent': baseline_results['units_short_percent'],
        'model_left_over_percent': model_results['left_over_percent'],
        'baseline_left_over_percent': baseline_results['left_over_percent'],
    }


def copy_rows(cursor, rows, table):
    # Writes a DataFrame into a table with COPY, through a CSV file kept in memory (as scripts/score_models.py).
    csv_in_memory = io.StringIO()
    rows.to_csv(csv_in_memory, index=False, header=False)
    csv_in_memory.seek(0)
    column_list = ', '.join(rows.columns)
    cursor.copy_expert('COPY serving.' + table + ' (' + column_list + ') FROM STDIN WITH (FORMAT csv)', csv_in_memory)


# 1. connect: SQLAlchemy to read (as scripts/load_raw.py), psycopg2 to write (as scripts/load_train.py)
load_dotenv()
user = os.getenv('DB_USER')
password = os.getenv('DB_PASSWORD')
host = os.getenv('DB_HOST')
port = os.getenv('DB_PORT')
db_name = os.getenv('DB_NAME')
safe_password = quote_plus(password)
engine = create_engine(f'postgresql+psycopg2://{user}:{safe_password}@{host}:{port}/{db_name}')

# 2. the test window: forecast date 2017-08-01, history from 2017-07-05, scored days to 2017-08-15
windows = make_windows()
test_row = windows[windows['window'] == 'test'].iloc[0]
forecast_date = test_row['forecast_date'].date()
forecaster_run_id = latest_run(engine, FORECASTER_NAME, forecast_date)
print('forecast date: ', forecast_date, ' forecaster run: ', forecaster_run_id)

# 3. the real sales of the 42 days, from the warehouse: returns count as 0 (DI-14, as in the feature table)
query = text('select store_nbr, item_nbr, date, greatest(unit_sales, 0) as sales from analytics_marts.fct_sales '
             'where date >= :first_date and date <= :last_date')
real_sales = pd.read_sql(query, engine, params={'first_date': test_row['first_history_date'].date(),
                                                'last_date': test_row['last_scored_date'].date()})
real_sales['date'] = pd.to_datetime(real_sales['date'])
print('warehouse rows with sales: ', len(real_sales))

# 4. every forecast of the run, with what really sold that day (no row in the warehouse = nothing sold)
query = text('select store_nbr, item_nbr, date, forecast from serving.forecasts where scoring_run_id = :run_id')
scored_days = pd.read_sql(query, engine, params={'run_id': forecaster_run_id})
scored_days['date'] = pd.to_datetime(scored_days['date'])
scored_days = scored_days.merge(real_sales, on=['store_nbr', 'item_nbr', 'date'], how='left')
scored_days['sales'] = scored_days['sales'].fillna(0)

# 5. the 4-week baseline's forecast for every scored day, from the 28 history days of the warehouse
in_history = real_sales['date'] <= test_row['forecast_date']
history_rows = real_sales[in_history]
scored_days = add_four_week_baseline(scored_days, history_rows)

# 6. each item's family (for the family breakdown), from the warehouse
items = pd.read_sql(text('select item_nbr, family from analytics_marts.dim_item'), engine)
scored_days = scored_days.merge(items, on='item_nbr', how='left')
print('scored days: ', len(scored_days), ' without a family: ', scored_days['family'].isna().sum())

# 7. the orders made on the forecast date (scripts/build_orders.py), each with what really sold in its 14 days
query = text('select store_nbr, item_nbr, forecast_total, baseline_total, size_group, has_promotion, order_units '
             'from serving.orders where scoring_run_id = :run_id')
orders = pd.read_sql(query, engine, params={'run_id': forecaster_run_id})
orders['has_promotion'] = orders['has_promotion'].astype('int64')
sales_totals = scored_days.groupby(['store_nbr', 'item_nbr'])['sales'].sum()
sales_totals = sales_totals.reset_index()
sales_totals = sales_totals.rename(columns={'sales': 'sales_total'})
orders = orders.merge(sales_totals, on=['store_nbr', 'item_nbr'], how='left')
orders = orders.merge(items, on='item_nbr', how='left')

# 8. the benchmark: the same recipe on the 4-week baseline, with the baseline's own extra stock (notebook 09, section 4).
#    Giving add_orders the baseline's total as the forecast makes every order start from the baseline.
baseline_input = orders[['store_nbr', 'item_nbr', 'baseline_total', 'size_group', 'has_promotion']].copy()
baseline_input['forecast_total'] = baseline_input['baseline_total']
baseline_extra_stock = pd.read_csv('data/processed/extra_stock_by_group_baseline.csv')
baseline_orders = add_orders(baseline_input, baseline_extra_stock)
orders['baseline_order_units'] = baseline_orders['order_units'].values
orders['baseline_has_extra_stock'] = np.isfinite(baseline_orders['extra_stock'].values)
print('orders: ', len(orders), ' without real sales: ', orders['sales_total'].isna().sum())
print()

# 9. the checks: the same scores as notebooks 07 and 09
overall = score_group(scored_days, orders)
check_score('model WAPE per day', overall['model_wape_day'], NOTEBOOK_MODEL_WAPE_DAY, 2)
check_score('baseline WAPE per day', overall['baseline_wape_day'], NOTEBOOK_BASELINE_WAPE_DAY, 2)
check_score('model WAPE per order', overall['model_wape_order'], NOTEBOOK_MODEL_WAPE_ORDER, 2)
check_score('baseline WAPE per order', overall['baseline_wape_order'], NOTEBOOK_BASELINE_WAPE_ORDER, 2)
all_orders = order_results(orders, 'order_units')
check_score('all model orders: covered %', all_orders['covered_percent'], NOTEBOOK_ALL_ORDERS_COVERED, 2)
check_score('all model orders: units short %', all_orders['units_short_percent'], NOTEBOOK_ALL_ORDERS_SHORT, 2)
check_score('all model orders: units left over %', all_orders['left_over_percent'], NOTEBOOK_ALL_ORDERS_LEFT_OVER, 2)
check_score('orders compared', overall['orders'], NOTEBOOK_ORDERS_COMPARED, 0)
check_score('same orders: model left over %', overall['model_left_over_percent'], NOTEBOOK_MODEL_LEFT_OVER, 2)
check_score('same orders: baseline left over %', overall['baseline_left_over_percent'], NOTEBOOK_BASELINE_LEFT_OVER, 2)
fewer_left_over = (1 - overall['model_left_over_percent'] / overall['baseline_left_over_percent']) * 100
check_score('fewer units left over %', fewer_left_over, NOTEBOOK_FEWER_LEFT_OVER, 1)
print()

# 10. one row per group: all, then each store, then each family
score_rows = []
overall['breakdown'] = 'overall'
overall['group_value'] = 'all'
score_rows.append(overall)

for store_nbr, store_days in scored_days.groupby('store_nbr'):
    store_orders = orders[orders['store_nbr'] == store_nbr]
    store_scores = score_group(store_days, store_orders)
    store_scores['breakdown'] = 'store'
    store_scores['group_value'] = str(store_nbr)
    score_rows.append(store_scores)

for family, family_days in scored_days.groupby('family'):
    family_orders = orders[orders['family'] == family]
    family_scores = score_group(family_days, family_orders)
    family_scores['breakdown'] = 'family'
    family_scores['group_value'] = family
    score_rows.append(family_scores)

accuracy = pd.DataFrame(score_rows)
accuracy.insert(0, 'forecaster_run_id', forecaster_run_id)
first_columns = ['forecaster_run_id', 'breakdown', 'group_value']
other_columns = []
for column in accuracy.columns:
    if column not in first_columns:
        other_columns.append(column)
accuracy = accuracy[first_columns + other_columns]
print('accuracy rows: ', len(accuracy), ' stores: ', (accuracy['breakdown'] == 'store').sum(),
      ' families: ', (accuracy['breakdown'] == 'family').sum())

# 11. the table, made the first time only
create_table = '''
create table if not exists serving.accuracy (
    forecaster_run_id             integer not null references serving.scoring_runs (scoring_run_id),
    breakdown                     text not null,
    group_value                   text not null,
    orders                        integer not null,
    model_wape_day                double precision not null,
    baseline_wape_day             double precision not null,
    model_wape_order              double precision not null,
    baseline_wape_order           double precision not null,
    model_covered_percent         double precision not null,
    baseline_covered_percent      double precision not null,
    model_units_short_percent     double precision not null,
    baseline_units_short_percent  double precision not null,
    model_left_over_percent       double precision not null,
    baseline_left_over_percent    double precision not null,
    primary key (forecaster_run_id, breakdown, group_value)
);
'''

# 12. one transaction: replace the earlier rows for this run, then write the new ones
connection = psycopg2.connect(user=user, password=password, host=host, port=port, dbname=db_name)
with connection:
    with connection.cursor() as cursor:
        cursor.execute(create_table)
        cursor.execute('delete from serving.accuracy where forecaster_run_id = %s', (forecaster_run_id,))
        copy_rows(cursor, accuracy, 'accuracy')

# 13. the check: did every row arrive?
with connection.cursor() as cursor:
    cursor.execute('select count(*) from serving.accuracy where forecaster_run_id = %s', (forecaster_run_id,))
    rows_in_database = cursor.fetchone()[0]
print('accuracy : rows in database', rows_in_database, ', expected', len(accuracy), ', match', rows_in_database == len(accuracy))
connection.close()