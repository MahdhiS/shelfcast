# Checks the evaluation windows against the rules in docs/evaluation.md.

import pandas as pd

from shelfcast.windows import make_windows

windows = make_windows()


def test_five_windows():
    # 4 validation folds, then 1 test
    assert len(windows) == 5
    assert list(windows['role']) == ['validation', 'validation', 'validation', 'validation', 'test']


def test_test_window_ends_on_the_last_day_of_the_data():
    # the last day with real sales is 2017-08-15
    test_window = windows[windows['window'] == 'test']
    assert test_window['last_scored_date'].iloc[0] == pd.Timestamp('2017-08-15')


def test_every_forecast_date_is_a_tuesday():
    # day_of_week: 0 = Monday, 1 = Tuesday
    assert (windows['forecast_date'].dt.day_of_week == 1).all()


def test_summer_windows_are_back_to_back():
    # from fold_2 to the test, each window starts the day after the previous one ends
    summer = windows[windows['window'] != 'fold_1'].reset_index(drop=True)
    for i in range(1, len(summer)):
        previous_last_day = summer['last_scored_date'][i - 1]
        this_first_day = summer['first_scored_date'][i]
        assert this_first_day == previous_last_day + pd.Timedelta(days=1)