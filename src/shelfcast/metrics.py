# Scoring functions used for every model, so all models are compared the same way.
# Score in real units: convert log1p forecasts back with np.expm1 first.

import numpy as np
from sklearn.metrics import mean_absolute_error


def mae(actual, forecast):
    # Average size of the error, in units
    return mean_absolute_error(actual, forecast)


def wape(actual, forecast):
    # Total error as a percent of total sales.
    # Not MAPE: MAPE divides by each day's sales and breaks on zero-sales days.
    actual = np.asarray(actual)
    forecast = np.asarray(forecast)
    total_error = np.abs(actual - forecast).sum()
    total_actual = actual.sum()
    return total_error / total_actual * 100


def bias(actual, forecast):
    # Percent. Above 0: forecast too high (waste). Below 0: too low (empty shelves).
    actual = np.asarray(actual)
    forecast = np.asarray(forecast)
    total_forecast = forecast.sum()
    total_actual = actual.sum()
    return (total_forecast - total_actual) / total_actual * 100