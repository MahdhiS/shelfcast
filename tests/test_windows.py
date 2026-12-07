# Checks the evaluation windows against the rules in docs/evaluation.md.

import pandas as pd

from shelfcast.windows import make_windows, scored_rows_for_window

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


def test_scored_rows_keep_only_series_that_existed_on_the_forecast_date():
    # fold_1: history days 2016-11-16 to 2016-12-13, scored days 2016-12-14 to 2016-12-27
    fold_1 = windows[windows['window'] == 'fold_1'].iloc[0]

    # 3 series in store 1 and 2:
    # (1, 100) sold in the history days: its 2 scored rows count, the row after the window does not
    # (1, 200) first sold during the scored days (a new series): left out
    # (2, 100) sold only on the first history day, then had a long break: still scored
    daily_rows = pd.DataFrame({
        'store_nbr': [1, 1, 1, 1, 1, 2, 2],
        'item_nbr': [100, 100, 100, 100, 200, 100, 100],
        'date': pd.to_datetime(['2016-12-10', '2016-12-14', '2016-12-15', '2016-12-28',
                                '2016-12-20', '2016-11-16', '2016-12-27']),
        'sales': [3.0, 2.0, 0.0, 5.0, 4.0, 1.0, 0.0],
    })

    scored = scored_rows_for_window(daily_rows, fold_1)

    assert len(scored) == 3
    assert set(zip(scored['store_nbr'], scored['item_nbr'])) == {(1, 100), (2, 100)}
    assert (scored['window'] == 'fold_1').all()