# Trains a model and scores its forecasts in the same way for every model,
# so every model in the project is compared fairly (docs/evaluation.md).

import pandas as pd

from shelfcast.metrics import mae, wape, bias


def forecast_window(model, sample, window_scored, window_row, feature_columns,
                    target_column='sales_capped', first_training_date='2014-04-01'):
    # Trains the model for one window, then forecasts that window's scored rows.

    # 1. training rows: from the first training date up to and including the forecast date
    after_start = sample['date'] >= first_training_date
    up_to_forecast_date = sample['date'] <= window_row['forecast_date']
    training_rows = sample[after_start & up_to_forecast_date]

    # 2. train the model on them
    model.fit(training_rows[feature_columns], training_rows[target_column])

    # 3. forecast the scored rows (keep the keys and the real sales, for scoring)
    forecasts = window_scored[['window', 'date', 'store_nbr', 'item_nbr', 'sales']].copy()
    forecasts['forecast'] = model.predict(window_scored[feature_columns])

    # 4. sales cannot be negative, so a forecast below 0 becomes 0
    forecasts['forecast'] = forecasts['forecast'].clip(lower=0)

    return forecasts


def score_windows(forecasts, forecast_column='forecast'):
    # WAPE, MAE and bias for each window, then the average of the 4 validation folds.
    # The scores are always against the real sales (sales), never the capped sales.
    score_rows = []

    # 1. the three scores for each window
    for window in forecasts['window'].unique():
        window_forecasts = forecasts[forecasts['window'] == window]
        actual = window_forecasts['sales']
        forecast = window_forecasts[forecast_column]
        score_rows.append({
            'window': window,
            'wape': wape(actual, forecast),
            'mae': mae(actual, forecast),
            'bias': bias(actual, forecast),
        })
    scores = pd.DataFrame(score_rows)

    # 2. the simple average of the validation folds (the test is not included)
    fold_scores = scores[scores['window'] != 'test']
    average_row = {
        'window': 'average_4_folds',
        'wape': fold_scores['wape'].mean(),
        'mae': fold_scores['mae'].mean(),
        'bias': fold_scores['bias'].mean(),
    }
    scores = pd.concat([scores, pd.DataFrame([average_row])], ignore_index=True)

    return scores