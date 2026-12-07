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