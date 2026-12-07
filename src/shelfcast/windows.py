# The 5 evaluation windows: 4 validation folds and 1 test.
# Every notebook imports them from here, so every forecast is split the same way.
# Why these dates: docs/evaluation.md

import pandas as pd

# the baselines look at the 28 days up to and including the forecast date
HISTORY_DAYS = 28

# every forecast covers the 14 days after the forecast date
SCORED_DAYS = 14


def make_windows():
    # 1. the windows and their forecast dates (all Tuesdays)
    windows = pd.DataFrame({
        'window': ['fold_1', 'fold_2', 'fold_3', 'fold_4', 'test'],
        'role': ['validation', 'validation', 'validation', 'validation', 'test'],
        'forecast_date': pd.to_datetime(['2016-12-13', '2017-06-20', '2017-07-04', '2017-07-18', '2017-08-01']),
    })

    # 2. the first history day: 28 days including the forecast date, so 27 days before it
    windows['first_history_date'] = windows['forecast_date'] - pd.Timedelta(days=HISTORY_DAYS - 1)

    # 3. the scored days: from the day after the forecast date, for 14 days
    windows['first_scored_date'] = windows['forecast_date'] + pd.Timedelta(days=1)
    windows['last_scored_date'] = windows['forecast_date'] + pd.Timedelta(days=SCORED_DAYS)

    return windows

def scored_rows_for_window(daily_rows, window_row):
    # The rows a forecast is scored on, in one window (docs/evaluation.md, section 7):
    # the 14 scored days of every series that existed on the forecast date.
    # daily_rows needs the columns date, store_nbr and item_nbr (other columns are kept).

    # 1. the rows in the history days: from the first history date up to and including the forecast date
    in_history = (daily_rows['date'] >= window_row['first_history_date']) & (daily_rows['date'] <= window_row['forecast_date'])
    history_rows = daily_rows[in_history]

    # 2. the series that existed on the forecast date: at least one row in the history days
    existing_series = history_rows[['store_nbr', 'item_nbr']].drop_duplicates()

    # 3. the rows on the 14 scored days
    in_scored_days = (daily_rows['date'] >= window_row['first_scored_date']) & (daily_rows['date'] <= window_row['last_scored_date'])
    scored_days_rows = daily_rows[in_scored_days]

    # 4. keep only the series that existed on the forecast date (inner = keep rows found in both)
    window_scored = scored_days_rows.merge(existing_series, on=['store_nbr', 'item_nbr'], how='inner')

    # 5. label the rows with their window
    window_scored['window'] = window_row['window']

    return window_scored