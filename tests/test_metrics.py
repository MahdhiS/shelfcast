# Checks the scoring functions on the toy example where the answers are known.
# Model X is always 2 too high. Model Y is 2 too high, then 2 too low.

import numpy as np
import pytest

from shelfcast.metrics import mae, wape, bias

actual = np.array([10, 10, 10, 10])
forecast_x = np.array([12, 12, 12, 12])
forecast_y = np.array([12, 8, 12, 8])


def test_mae():
    assert mae(actual, forecast_x) == pytest.approx(2.0)
    assert mae(actual, forecast_y) == pytest.approx(2.0)


def test_wape():
    assert wape(actual, forecast_x) == pytest.approx(20.0)
    assert wape(actual, forecast_y) == pytest.approx(20.0)


def test_bias():
    # Same WAPE, different bias: this is why bias is reported too
    assert bias(actual, forecast_x) == pytest.approx(20.0)
    assert bias(actual, forecast_y) == pytest.approx(0.0)