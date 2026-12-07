# Checks the train-forecast-score functions on tiny examples where the answers are known.
# DummyRegressor is a scikit-learn model that always predicts one number, so its forecasts are easy to check.

import pandas as pd
import pytest
from sklearn.dummy import DummyRegressor

from shelfcast.modelling import forecast_window, score_windows
from shelfcast.windows import make_windows

fold_1 = make_windows().iloc[0]  # forecast date 2016-12-13


def make_tiny_sample():
    # one series: 2 days before the forecast date, 1 scored day after it
    return pd.DataFrame({
        'window': ['fold_1', 'fold_1', 'fold_1'],
        'date': pd.to_datetime(['2016-12-12', '2016-12-13', '2016-12-14']),
        'store_nbr': [1, 1, 1],
        'item_nbr': [100, 100, 100],
        'sales': [2.0, 4.0, 9.0],
        'sales_capped': [2.0, 4.0, 9.0],
        'on_promotion': [0, 0, 1],
    })


def test_forecast_window_trains_only_on_days_up_to_the_forecast_date():
    sample = make_tiny_sample()
    scored = sample[sample['date'] == '2016-12-14']

    # the mean model learns the average of its training rows: (2 + 4) / 2 = 3, not (2 + 4 + 9) / 3
    model = DummyRegressor(strategy='mean')
    forecasts = forecast_window(model, sample, scored, fold_1, ['on_promotion'])

    assert forecasts['forecast'].iloc[0] == pytest.approx(3.0)


def test_forecast_window_never_forecasts_below_zero():
    sample = make_tiny_sample()
    scored = sample[sample['date'] == '2016-12-14']

    # a model that always says -5 must be turned into 0
    model = DummyRegressor(strategy='constant', constant=-5.0)
    forecasts = forecast_window(model, sample, scored, fold_1, ['on_promotion'])

    assert forecasts['forecast'].iloc[0] == 0


def test_score_windows_averages_the_folds_without_the_test():
    # fold_1: 20% WAPE (2 too high on sales of 10), fold_2: 0%, test: 100%
    forecasts = pd.DataFrame({
        'window': ['fold_1', 'fold_1', 'fold_2', 'fold_2', 'test'],
        'sales': [10.0, 10.0, 10.0, 10.0, 10.0],
        'forecast': [12.0, 12.0, 10.0, 10.0, 20.0],
    })

    scores = score_windows(forecasts)
    average = scores[scores['window'] == 'average_4_folds']

    # (20 + 0) / 2 = 10: the test's 100% is left out of the average
    assert average['wape'].iloc[0] == pytest.approx(10.0)
    assert scores[scores['window'] == 'test']['wape'].iloc[0] == pytest.approx(100.0)