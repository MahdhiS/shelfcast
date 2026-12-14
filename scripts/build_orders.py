# The order step (decision time, the forecast date): turns the forecasts in the serving tables into
# two-week orders and a list of days at risk of a spike, for the store managers.
# It also copies the item and store names from the warehouse into the serving schema, so the app reads only that schema.
#
# It never reads the real sales of the two weeks it orders for: only the 28 history days and the promotion plan,
# which are known on the forecast date. The real sales are used later, by scripts/evaluate_forecasts.py.
#
# Safe to run again: earlier rows from the same scoring runs are replaced, inside one transaction.
# Run from the repo root, after scripts/score_models.py: uv run python scripts/build_orders.py

import numpy as np
import pandas as pd
from sqlalchemy import text

from shelfcast.data import load_modelling_sample
from shelfcast.database import connect, copy_rows, get_engine, latest_run
from shelfcast.orders import add_four_week_baseline, add_orders, size_groups
from shelfcast.windows import make_windows, scored_rows_for_window

FORECASTER_NAME = 'shelfcast_forecaster'
CLASSIFIER_NAME = 'shelfcast_spike_classifier'

# a spike sells more than 3 times its normal sales and more than 10 units (notebooks/08_spike_classifier.ipynb, section 2)
SPIKE_TIMES_NORMAL = 3
SPIKE_MINIMUM_UNITS = 10


# 1. connect for reading (src/shelfcast/database.py); the connection for writing is opened in step 15
engine = get_engine()

# 2. the test window: forecast date 2017-08-01 (src/shelfcast/windows.py)
windows = make_windows()
test_row = windows[windows['window'] == 'test'].iloc[0]
forecast_date = test_row['forecast_date'].date()
print('forecast date: ', forecast_date)

# 3. the newest scoring runs for this date
forecaster_run_id = latest_run(engine, FORECASTER_NAME, forecast_date)
classifier_run_id = latest_run(engine, CLASSIFIER_NAME, forecast_date)
print('scoring runs used: forecaster', forecaster_run_id, ', classifier', classifier_run_id)

# 4. what is known on the forecast date: the 28 history days (with their sales) and the plan for the 14 days
#    (the promotion flag; the real sales of the 14 days are dropped here and never used)
window_rows = load_modelling_sample('data/processed/test_window_all_series.parquet')
in_history = (window_rows['date'] >= test_row['first_history_date']) & (window_rows['date'] <= test_row['forecast_date'])
history_rows = window_rows[in_history][['store_nbr', 'item_nbr', 'date', 'sales']].copy()
scored_rows = scored_rows_for_window(window_rows, test_row)
plan_rows = scored_rows[['store_nbr', 'item_nbr', 'date', 'on_promotion']].copy()
del window_rows, scored_rows

# 5. the model's forecasts from the serving tables, added to every planned day
query = text('select store_nbr, item_nbr, date, forecast from serving.forecasts where scoring_run_id = :run_id')
forecasts = pd.read_sql(query, engine, params={'run_id': forecaster_run_id})
forecasts['date'] = pd.to_datetime(forecasts['date'])
plan_rows = plan_rows.merge(forecasts, on=['store_nbr', 'item_nbr', 'date'], how='left')
print('planned days: ', len(plan_rows), ' without a forecast: ', plan_rows['forecast'].isna().sum())

# 6. the 4-week baseline's forecast for every planned day (src/shelfcast/orders.py)
plan_rows = add_four_week_baseline(plan_rows, history_rows)

# 7. one row per two-week order: each series' 14 days added up (has_promotion = 1 if any promotion day is planned)
order_columns = {'forecast': 'sum', 'forecast_4_weeks': 'sum', 'on_promotion': 'max'}
order_table = plan_rows.groupby(['store_nbr', 'item_nbr'])[list(order_columns)].agg(order_columns)
order_table = order_table.reset_index()
order_table = order_table.rename(columns={'forecast': 'forecast_total', 'forecast_4_weeks': 'baseline_total',
                                          'on_promotion': 'has_promotion'})

# 8. each series' size: its average daily sales over its rows in the 28 history days, then its size group
series_size = history_rows.groupby(['store_nbr', 'item_nbr'])['sales'].mean()
series_size = series_size.reset_index()
series_size = series_size.rename(columns={'sales': 'average_sales_last_28_days'})
order_table = order_table.merge(series_size, on=['store_nbr', 'item_nbr'], how='left')
order_table['size_group'] = size_groups(order_table['average_sales_last_28_days'])

# 9. the orders, with the extra stock chosen on the validation folds (notebook 09, section 3)
extra_stock_table = pd.read_csv('data/processed/extra_stock_by_group.csv')
orders = add_orders(order_table, extra_stock_table)

# 10. the checks: one order per series, every order found its group's extra stock, no order below 0
print('orders: ', len(orders))
print('orders without an extra stock: ', orders['extra_stock'].isna().sum())
print('orders starting from the model: ', (orders['starting_from'] == 'model').sum(),
      ' from the baseline: ', (orders['starting_from'] == 'baseline').sum())
if orders['extra_stock'].isna().sum() > 0:
    raise ValueError('some orders found no extra stock for their group')
if (orders['order_units'] < 0).sum() > 0:
    raise ValueError('some orders are below 0')
print()

# 11. the days at risk: the flagged days, each with its forecast and the smallest number of units a spike would sell
query = text('select store_nbr, item_nbr, date, probability from serving.spike_risk '
             'where scoring_run_id = :run_id and is_flagged')
days_at_risk = pd.read_sql(query, engine, params={'run_id': classifier_run_id})
days_at_risk['date'] = pd.to_datetime(days_at_risk['date'])
days_at_risk = days_at_risk.merge(forecasts, on=['store_nbr', 'item_nbr', 'date'], how='left')
print('days at risk: ', len(days_at_risk), ' without a forecast: ', days_at_risk['forecast'].isna().sum())
if days_at_risk['forecast'].isna().sum() > 0:
    raise ValueError('some days at risk have no forecast')

# 12. a spike sells more than 3 times normal and more than 10 units; on the forecast date the normal sales
#     of the day are not known yet, so the day's forecast stands in for them.
#     "more than 12.3 units" in whole units means at least 13, so: the whole part, plus 1
spike_line = np.maximum(days_at_risk['forecast'] * SPIKE_TIMES_NORMAL, SPIKE_MINIMUM_UNITS)
days_at_risk['minimum_spike_units'] = np.floor(spike_line) + 1
days_at_risk['minimum_spike_units'] = days_at_risk['minimum_spike_units'].astype('int64')
print()

# 13. the rows to write, with the scoring runs they come from
order_rows = orders[['store_nbr', 'item_nbr', 'forecast_total', 'baseline_total', 'average_sales_last_28_days',
                     'size_group', 'has_promotion', 'starting_from', 'extra_stock', 'order_units']].copy()
order_rows['has_promotion'] = order_rows['has_promotion'] == 1
order_rows['order_units'] = order_rows['order_units'].astype('int64')
order_rows.insert(0, 'scoring_run_id', forecaster_run_id)
risk_rows = days_at_risk[['store_nbr', 'item_nbr', 'date', 'probability', 'forecast', 'minimum_spike_units']].copy()
risk_rows.insert(0, 'forecaster_run_id', forecaster_run_id)
risk_rows.insert(0, 'classifier_run_id', classifier_run_id)

# 13b. the names the app shows, from the warehouse: each item's family and class, each store's city and state
#      (the data has no product names, so the family and class are the most an app can show about an item)
item_rows = pd.read_sql(text('select item_nbr, family, item_class, is_perishable from analytics_marts.dim_item'), engine)
store_rows = pd.read_sql(text('select store_nbr, city, state from analytics_marts.dim_store'), engine)
items_without_family = (~order_rows['item_nbr'].isin(item_rows['item_nbr'])).sum()
print('items: ', len(item_rows), ' stores: ', len(store_rows), ' orders whose item has no family: ', items_without_family)
if items_without_family > 0:
    raise ValueError('some ordered items are not in analytics_marts.dim_item')

# 14. the tables, made the first time only
create_tables = '''
create table if not exists serving.orders (
    scoring_run_id              integer not null references serving.scoring_runs (scoring_run_id),
    store_nbr                   smallint not null,
    item_nbr                    integer not null,
    forecast_total              double precision not null,
    baseline_total              double precision not null,
    average_sales_last_28_days  double precision not null,
    size_group                  smallint not null,
    has_promotion               boolean not null,
    starting_from               text not null,
    extra_stock                 double precision not null,
    order_units                 integer not null,
    primary key (scoring_run_id, store_nbr, item_nbr)
);

create table if not exists serving.days_at_risk (
    classifier_run_id    integer not null references serving.scoring_runs (scoring_run_id),
    forecaster_run_id    integer not null references serving.scoring_runs (scoring_run_id),
    store_nbr            smallint not null,
    item_nbr             integer not null,
    date                 date not null,
    probability          double precision not null,
    forecast             double precision not null,
    minimum_spike_units  integer not null,
    primary key (classifier_run_id, store_nbr, item_nbr, date)
);

create table if not exists serving.items (
    item_nbr       integer primary key,
    family         text not null,
    item_class     integer not null,
    is_perishable  boolean not null
);

create table if not exists serving.stores (
    store_nbr  smallint primary key,
    city       text not null,
    state      text not null
);
'''

# 15. one transaction: replace the earlier rows from the same runs, then write the new ones
#     (the names belong to no run: the whole names tables are replaced)
connection = connect()
with connection:
    with connection.cursor() as cursor:
        cursor.execute(create_tables)
        cursor.execute('delete from serving.orders where scoring_run_id = %s', (forecaster_run_id,))
        cursor.execute('delete from serving.days_at_risk where classifier_run_id = %s', (classifier_run_id,))
        copy_rows(cursor, order_rows, 'orders')
        copy_rows(cursor, risk_rows, 'days_at_risk')
        cursor.execute('delete from serving.items')
        cursor.execute('delete from serving.stores')
        copy_rows(cursor, item_rows, 'items')
        copy_rows(cursor, store_rows, 'stores')

# 16. the check: did every row arrive?
row_checks = [
    ['orders', 'scoring_run_id', forecaster_run_id, len(order_rows)],
    ['days_at_risk', 'classifier_run_id', classifier_run_id, len(risk_rows)],
]
with connection.cursor() as cursor:
    for table, run_column, run_id, expected_rows in row_checks:
        cursor.execute('select count(*) from serving.' + table + ' where ' + run_column + ' = %s', (run_id,))
        rows_in_database = cursor.fetchone()[0]
        print(table, ': rows in database', rows_in_database, ', expected', expected_rows,
              ', match', rows_in_database == expected_rows)
    for table, expected_rows in [['items', len(item_rows)], ['stores', len(store_rows)]]:
        cursor.execute('select count(*) from serving.' + table)
        rows_in_database = cursor.fetchone()[0]
        print(table, ': rows in database', rows_in_database, ', expected', expected_rows,
              ', match', rows_in_database == expected_rows)
connection.close()