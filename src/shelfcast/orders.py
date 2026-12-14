# The order recipe: turns 14-day forecasts into order quantities.
# The rules come from notebooks/09_order_quantities.ipynb (sections 3 and 5), where they were chosen on the
# validation folds and checked once on the test. Notebook 09 keeps its own copy of this code.

import numpy as np
import pandas as pd

# the size groups' upper limits (average daily sales), from notebooks/07_model_analysis.ipynb, section 4
SIZE_CUT_OFFS = [-np.inf, 0.29, 0.71, 1.25, 1.89, 2.75, 3.96, 6.04, 10.86, np.inf]
SIZE_GROUPS = [1, 2, 3, 4, 5, 6, 7, 8, 9]


def add_four_week_baseline(scored_rows, history_rows):
    # Adds the 4-week baseline's forecast to every scored row (column forecast_4_weeks):
    # the average of the same weekday over the 28 history days (notebooks/03_baselines.ipynb).
    # history_rows needs store_nbr, item_nbr, date and sales; scored_rows needs store_nbr, item_nbr and date.

    # 1. each series' total sales on each weekday of the 28 history days, divided by the 4 weeks
    history = history_rows[['store_nbr', 'item_nbr', 'date', 'sales']].copy()
    history['weekday'] = history['date'].dt.day_of_week
    weekday_totals = history.groupby(['store_nbr', 'item_nbr', 'weekday'])['sales'].sum()
    baseline = weekday_totals / 4
    baseline = baseline.reset_index()
    baseline = baseline.rename(columns={'sales': 'forecast_4_weeks'})

    # 2. each scored day gets the baseline of its weekday; no history on that weekday means 0
    with_baseline = scored_rows.copy()
    with_baseline['weekday'] = with_baseline['date'].dt.day_of_week
    with_baseline = with_baseline.merge(baseline, on=['store_nbr', 'item_nbr', 'weekday'], how='left')
    with_baseline['forecast_4_weeks'] = with_baseline['forecast_4_weeks'].fillna(0)
    with_baseline = with_baseline.drop(columns='weekday')
    return with_baseline


def size_groups(average_daily_sales):
    # Puts each series in its size group (1 = the smallest sellers, 9 = the biggest), from its average daily sales.
    # A value equal to a cut-off goes in the lower group (for example 0.29 is group 1, 0.30 is group 2).
    groups = pd.cut(average_daily_sales, bins=SIZE_CUT_OFFS, labels=SIZE_GROUPS)
    return groups.astype('int64')


def add_orders(order_table, extra_stock_table):
    # Adds the order to each row of order_table (one row per series, for the 14 days).
    # order_table needs forecast_total, baseline_total, size_group and has_promotion;
    # extra_stock_table needs size_group, has_promotion and extra_stock (data/processed/extra_stock_by_group.csv).

    # 1. the starting forecast: the model's total, but the baseline's for size group 1 without a promotion
    #    (notebook 07, section 9: there the baseline forecasts the smallest sellers better)
    orders = order_table.copy()
    orders['starting_from'] = 'model'
    from_baseline = (orders['size_group'] == 1) & (orders['has_promotion'] == 0)
    orders.loc[from_baseline, 'starting_from'] = 'baseline'
    orders['starting_forecast'] = orders['forecast_total']
    orders.loc[from_baseline, 'starting_forecast'] = orders.loc[from_baseline, 'baseline_total']

    # 2. each order's group's extra stock
    orders = orders.merge(extra_stock_table[['size_group', 'has_promotion', 'extra_stock']],
                          on=['size_group', 'has_promotion'], how='left')

    # 3. the order: the starting forecast plus the extra stock, rounded up to whole units (never below 0)
    #    (a group without a usable extra stock gets no order: the 4-week baseline's recipe has such groups, notebook 09)
    orders['order_units'] = np.ceil(orders['starting_forecast'] * (1 + orders['extra_stock']))
    orders['order_units'] = orders['order_units'].clip(lower=0)
    return orders