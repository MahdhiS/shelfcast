import pandas as pd

from shelfcast.orders import add_four_week_baseline, add_orders, size_groups


def test_baseline_is_the_average_of_the_same_weekday():
    # a series sold 8 units on one Monday of the 4 and nothing on the other days: its Monday baseline is 8 / 4 = 2
    history_rows = pd.DataFrame({
        'store_nbr': [1, 1],
        'item_nbr': [10, 10],
        'date': pd.to_datetime(['2017-07-10', '2017-07-11']),   # a Monday and a Tuesday
        'sales': [8.0, 0.0],
    })
    scored_rows = pd.DataFrame({
        'store_nbr': [1, 1],
        'item_nbr': [10, 10],
        'date': pd.to_datetime(['2017-08-07', '2017-08-09']),   # a Monday, and a Wednesday with no history
    })

    with_baseline = add_four_week_baseline(scored_rows, history_rows)

    assert list(with_baseline['forecast_4_weeks']) == [2.0, 0.0]


def test_size_groups_put_a_cut_off_in_the_lower_group():
    average_daily_sales = pd.Series([0.0, 0.29, 0.30, 10.86, 50.0])

    groups = size_groups(average_daily_sales)

    assert list(groups) == [1, 1, 2, 8, 9]


def test_order_adds_the_extra_stock_and_rounds_up():
    # forecast 10.2 units, extra stock 50%: 10.2 x 1.5 = 15.3, rounded up to 16
    order_table = pd.DataFrame({'forecast_total': [10.2], 'baseline_total': [9.0], 'size_group': [5], 'has_promotion': [0]})
    extra_stock_table = pd.DataFrame({'size_group': [5], 'has_promotion': [0], 'extra_stock': [0.5]})

    orders = add_orders(order_table, extra_stock_table)

    assert orders['order_units'][0] == 16


def test_size_group_1_without_promotion_starts_from_the_baseline():
    # the same small seller twice: without a promotion it starts from the baseline (1), with one from the model (3)
    order_table = pd.DataFrame({
        'forecast_total': [3.0, 3.0],
        'baseline_total': [1.0, 1.0],
        'size_group': [1, 1],
        'has_promotion': [0, 1],
    })
    extra_stock_table = pd.DataFrame({'size_group': [1, 1], 'has_promotion': [0, 1], 'extra_stock': [1.0, 1.0]})

    orders = add_orders(order_table, extra_stock_table)

    assert list(orders['starting_from']) == ['baseline', 'model']
    assert list(orders['order_units']) == [2, 6]