# The Shelfcast app: web pages and a JSON API that show the results saved in the serving tables in PostgreSQL.
# It only reads them. The models ran earlier, in scripts/score_models.py (batch prediction).
#
# Pages, for people:                  / (the start page), /orders, /days-at-risk, /accuracy
# JSON API, for other systems:        /api/orders, /api/days-at-risk, /api/accuracy (listed on /docs)
# Each page and its API route use the same loading function, so they always show the same numbers.
#
# Run from the repo root: uv run uvicorn app.main:app --reload
# Then open http://localhost:8000 for the pages, or http://localhost:8000/docs for the API.

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from shelfcast.database import get_engine
from shelfcast.reasons import reason_in_words

FORECASTER_NAME = 'shelfcast_forecaster'
CLASSIFIER_NAME = 'shelfcast_spike_classifier'

# the web app; the title and description appear on the /docs page
app = FastAPI(title='Shelfcast',
              description='Two-week grocery orders, days at risk of a spike and forecast accuracy, from the serving tables.')

# the HTML pages live in app/templates, the style sheet in app/static (paths start from the repo root)
templates = Jinja2Templates(directory='app/templates')
app.mount('/static', StaticFiles(directory='app/static'), name='static')

# one engine for the whole app: it opens database connections only when a page needs data
engine = get_engine()


# ---------- shared helpers ----------

def newest_run(model_name):
    # The newest scoring run of a model (written by scripts/score_models.py):
    # its id, model version, forecast date and threshold (the threshold is empty for the forecaster).
    query = text('select scoring_run_id, model_version, forecast_date, threshold from serving.scoring_runs '
                 'where model_name = :model_name order by scoring_run_id desc limit 1')
    runs = pd.read_sql(query, engine, params={'model_name': model_name})
    if len(runs) == 0:
        raise HTTPException(status_code=503, detail='no scoring run of ' + model_name + ': run scripts/score_models.py first')
    return runs.iloc[0]


def load_pickers(store, family):
    # The stores and families for the two pickers, and the chosen store's city.
    # A store or a family that does not exist gets a clear "not found" answer.
    stores = pd.read_sql(text('select store_nbr, city from serving.stores order by store_nbr'), engine)
    families = pd.read_sql(text('select distinct family from serving.items order by family'), engine)
    family_names = list(families['family'])

    if store not in list(stores['store_nbr']):
        raise HTTPException(status_code=404, detail='store ' + str(store) + ' not found')
    if family != 'all' and family not in family_names:
        raise HTTPException(status_code=404, detail='family ' + family + ' not found')

    city = stores.loc[stores['store_nbr'] == store, 'city'].iloc[0]
    return stores.to_dict('records'), family_names, city


def long_date(day):
    # A date as people write it: 1 August 2017.
    day = pd.Timestamp(day)
    return str(day.day) + ' ' + day.strftime('%B %Y')


def short_date(day):
    # A date in a table: Fri 4 Aug.
    day = pd.Timestamp(day)
    return day.strftime('%a') + ' ' + str(day.day) + ' ' + day.strftime('%b')


def fortnight_text(run):
    # The 14 days after the run's forecast date, as people write them: 2 to 15 August 2017.
    first_day = pd.Timestamp(run['forecast_date']) + pd.Timedelta(days=1)
    last_day = pd.Timestamp(run['forecast_date']) + pd.Timedelta(days=14)
    if first_day.month == last_day.month:
        return str(first_day.day) + ' to ' + long_date(last_day)
    return long_date(first_day) + ' to ' + long_date(last_day)


def model_footer(run, model_name):
    # The line at the bottom of a page: which model version made the numbers.
    return ('Numbers from the model ' + model_name + ', version ' + str(run['model_version'])
            + ' in the MLflow model registry (scoring run ' + str(run['scoring_run_id']) + ').')


def run_details(run):
    # The scoring run a result comes from, for the API answers.
    return {
        'scoring_run_id': int(run['scoring_run_id']),
        'model_version': int(run['model_version']),
        'forecast_date': str(run['forecast_date']),
    }


# ---------- loading functions (one per page, shared with its API route) ----------

def load_orders(store, family):
    # The orders of one store for the 14 days after the forecast date, for one family or for all of them.
    forecaster_run = newest_run(FORECASTER_NAME)

    # (when family is 'all', the last condition keeps every family; otherwise only the chosen one)
    query = text('select orders.item_nbr, items.family, items.item_class, orders.has_promotion, '
                 'orders.forecast_total, orders.baseline_total, orders.average_sales_last_28_days, orders.size_group, '
                 'orders.starting_from, orders.extra_stock, orders.order_units '
                 'from serving.orders as orders '
                 'join serving.items as items on orders.item_nbr = items.item_nbr '
                 'where orders.scoring_run_id = :run_id and orders.store_nbr = :store '
                 "and (:family = 'all' or items.family = :family) "
                 'order by items.family, orders.order_units desc, orders.item_nbr')
    orders = pd.read_sql(query, engine, params={'run_id': int(forecaster_run['scoring_run_id']),
                                                'store': store, 'family': family})
    return forecaster_run, orders


def load_days_at_risk(store, family):
    # The days of one store that the spike classifier flagged, the riskiest first on each date,
    # each with its reasons (the inputs that raised its chance most) as a list.
    classifier_run = newest_run(CLASSIFIER_NAME)
    run_id = int(classifier_run['scoring_run_id'])

    # 1. the flagged days, with each item's family
    query = text('select days.date, days.item_nbr, items.family, days.probability, days.forecast, '
                 'days.minimum_spike_units '
                 'from serving.days_at_risk as days '
                 'join serving.items as items on days.item_nbr = items.item_nbr '
                 'where days.classifier_run_id = :run_id and days.store_nbr = :store '
                 "and (:family = 'all' or items.family = :family) "
                 'order by days.date, days.probability desc, days.item_nbr')
    days = pd.read_sql(query, engine, params={'run_id': run_id, 'store': store, 'family': family})

    # 2. the reasons of the store's flagged days, in rank order (1 = the biggest push up)
    query = text('select date, item_nbr, reason_rank, input_name, input_value, push from serving.spike_reasons '
                 'where scoring_run_id = :run_id and store_nbr = :store '
                 'order by date, item_nbr, reason_rank')
    reasons = pd.read_sql(query, engine, params={'run_id': run_id, 'store': store})

    # 3. each reason with its sentence (src/shelfcast/reasons.py), kept together per day: (date, item) -> its reasons
    reasons_by_day = {}
    for row in reasons.itertuples():
        day_key = (row.date, row.item_nbr)
        if day_key not in reasons_by_day:
            reasons_by_day[day_key] = []
        reasons_by_day[day_key].append({
            'rank': int(row.reason_rank),
            'input_name': row.input_name,
            'input_value': row.input_value,
            'push': float(row.push),
            'sentence': reason_in_words(row.input_name, row.input_value),
        })

    # 4. one dictionary per day, with its list of reasons
    day_rows = days.to_dict('records')
    for day in day_rows:
        day['reasons'] = reasons_by_day.get((day['date'], day['item_nbr']), [])
    return classifier_run, day_rows


def load_accuracy(breakdown):
    # How good the forecasts and the orders were, overall and for each store or family,
    # measured after the 14 days against the real sales (scripts/evaluate_forecasts.py).
    forecaster_run = newest_run(FORECASTER_NAME)
    if breakdown not in ['store', 'family']:
        raise HTTPException(status_code=404, detail='breakdown ' + breakdown + ' not found: use store or family')

    # 1. every accuracy row of the run (1 overall, then one per store and one per family)
    query = text('select * from serving.accuracy where forecaster_run_id = :run_id')
    accuracy = pd.read_sql(query, engine, params={'run_id': int(forecaster_run['scoring_run_id'])})
    if len(accuracy) == 0:
        raise HTTPException(status_code=503, detail='no accuracy yet: run scripts/evaluate_forecasts.py first')

    # 2. the overall row, and the rows of the chosen breakdown with the worst model WAPE per day first
    overall = accuracy[accuracy['breakdown'] == 'overall'].iloc[0]
    groups = accuracy[accuracy['breakdown'] == breakdown].copy()
    groups = groups.sort_values('model_wape_day', ascending=False)

    # 3. a readable name for each group: "Store 44, Quito" for a store, the family name for a family
    if breakdown == 'store':
        stores = pd.read_sql(text('select store_nbr, city from serving.stores'), engine)
        stores['group_value'] = stores['store_nbr'].astype(str)
        groups = groups.merge(stores[['group_value', 'city']], on='group_value', how='left')
        groups['group_name'] = 'Store ' + groups['group_value'] + ', ' + groups['city']
        groups = groups.drop(columns='city')
    else:
        groups['group_name'] = groups['group_value']
    return forecaster_run, overall, groups


# ---------- pages, for people (hidden from /docs: they answer with HTML, not data) ----------

@app.get('/', include_in_schema=False)
def start_page(request: Request):
    # The start page: the headline result and what the app holds, in one screen.

    # 1. the newest runs and the overall accuracy
    forecaster_run, overall, groups = load_accuracy('store')
    classifier_run = newest_run(CLASSIFIER_NAME)

    # 2. how much each page holds
    query = text('select count(*) as orders, count(distinct store_nbr) as stores from serving.orders where scoring_run_id = :run_id')
    order_counts = pd.read_sql(query, engine, params={'run_id': int(forecaster_run['scoring_run_id'])}).iloc[0]
    query = text('select count(*) as days from serving.days_at_risk where classifier_run_id = :run_id')
    flagged_days = pd.read_sql(query, engine, params={'run_id': int(classifier_run['scoring_run_id'])})['days'][0]

    # 3. the headline: how many fewer units were left over than with the 4-week average, on the same orders
    fewer_left_over = (1 - overall['model_left_over_percent'] / overall['baseline_left_over_percent']) * 100

    # 4. the page
    return templates.TemplateResponse(request, 'home.html', {
        'page': 'home',
        'fewer_left_over': round(float(fewer_left_over), 1),
        'model_covered': round(float(overall['model_covered_percent']), 2),
        'baseline_covered': round(float(overall['baseline_covered_percent']), 2),
        'model_wape_day': round(float(overall['model_wape_day']), 2),
        'model_wape_order': round(float(overall['model_wape_order']), 2),
        'orders': '{:,}'.format(int(order_counts['orders'])),
        'stores': int(order_counts['stores']),
        'flagged_days': '{:,}'.format(int(flagged_days)),
        'fortnight': fortnight_text(forecaster_run),
        'footer': model_footer(forecaster_run, FORECASTER_NAME),
    })


@app.get('/orders', include_in_schema=False)
def orders_page(request: Request, store: int = 1, family: str = 'all'):
    # 1. the pickers (and the checks on the chosen store and family), then the orders
    stores, family_names, city = load_pickers(store, family)
    forecaster_run, orders = load_orders(store, family)

    # 2. for the receipt, from the exact numbers (before anything is rounded for the table), so its sum adds up:
    #    the forecast the order starts from, the other method's forecast, and the order before rounding up
    from_baseline = orders['starting_from'] == 'baseline'
    orders['starting_forecast'] = orders['forecast_total']
    orders.loc[from_baseline, 'starting_forecast'] = orders.loc[from_baseline, 'baseline_total']
    orders['other_forecast'] = orders['baseline_total']
    orders.loc[from_baseline, 'other_forecast'] = orders.loc[from_baseline, 'forecast_total']
    orders['before_rounding'] = (orders['starting_forecast'] * (1 + orders['extra_stock'])).round(2)
    orders['starting_forecast'] = orders['starting_forecast'].round(2)
    orders['other_forecast'] = orders['other_forecast'].round(2)
    orders['average_sales_last_28_days'] = orders['average_sales_last_28_days'].round(1)

    # 2b. the numbers and words in the form the table shows them
    orders['forecast_total'] = orders['forecast_total'].round(1)
    orders['extra_stock_percent'] = (orders['extra_stock'] * 100).round(2)
    orders['based_on'] = 'Forecast model'
    orders.loc[from_baseline, 'based_on'] = '4-week average'

    # 3. the numbers on the shelf tag (with a thousands separator: 212,391)
    summary = {
        'orders': '{:,}'.format(len(orders)),
        'units': '{:,}'.format(int(orders['order_units'].sum())),
        'from_model': '{:,}'.format(int((~from_baseline).sum())),
        'from_baseline': '{:,}'.format(int(from_baseline.sum())),
    }

    # 4. the page
    return templates.TemplateResponse(request, 'orders.html', {
        'page': 'orders',
        'store': store,
        'city': city,
        'family': family,
        'stores': stores,
        'families': family_names,
        'orders': orders.to_dict('records'),
        'summary': summary,
        'order_day': long_date(forecaster_run['forecast_date']),
        'fortnight': fortnight_text(forecaster_run),
        'footer': model_footer(forecaster_run, FORECASTER_NAME),
    })


@app.get('/days-at-risk', include_in_schema=False)
def days_at_risk_page(request: Request, store: int = 1, family: str = 'all'):
    # 1. the pickers (and the checks on the chosen store and family), then the flagged days with their reasons
    stores, family_names, city = load_pickers(store, family)
    classifier_run, days = load_days_at_risk(store, family)

    # 2. the numbers in the form the page shows them
    item_numbers = []
    for day in days:
        day['chance_percent'] = round(day['probability'] * 100, 1)
        day['forecast'] = round(day['forecast'], 1)
        day['short_date'] = short_date(day['date'])
        item_numbers.append(day['item_nbr'])
        for reason in day['reasons']:
            reason['raw'] = reason['input_name'] + ' = ' + str(reason['input_value'])

    # 3. a short summary above the table
    summary = {
        'days': '{:,}'.format(len(days)),
        'items_involved': '{:,}'.format(len(set(item_numbers))),
        'threshold_percent': round(float(classifier_run['threshold']) * 100, 2),
    }

    # 4. the page
    return templates.TemplateResponse(request, 'days_at_risk.html', {
        'page': 'days_at_risk',
        'store': store,
        'city': city,
        'family': family,
        'stores': stores,
        'families': family_names,
        'days': days,
        'summary': summary,
        'fortnight': fortnight_text(classifier_run),
        'footer': model_footer(classifier_run, CLASSIFIER_NAME),
    })


@app.get('/accuracy', include_in_schema=False)
def accuracy_page(request: Request, breakdown: str = 'store'):
    # 1. the accuracy rows
    forecaster_run, overall, groups = load_accuracy(breakdown)

    # 2. the scores in the form the page shows them (2 decimals; orders with a thousands separator)
    score_columns = []
    for column in groups.columns:
        if column.startswith('model_') or column.startswith('baseline_'):
            score_columns.append(column)
    groups[score_columns] = groups[score_columns].round(2)
    overall = overall.copy()
    overall[score_columns] = overall[score_columns].astype(float).round(2)
    orders_text = []
    for number in groups['orders']:
        orders_text.append('{:,}'.format(number))
    groups['orders'] = orders_text

    # 3. the numbers for the chart (Chart.js draws it in the browser from these lists),
    #    and its height: 22 pixels per bar pair plus room for the title and the axis
    chart = {
        'labels': list(groups['group_name']),
        'model': list(groups['model_wape_day']),
        'baseline': list(groups['baseline_wape_day']),
        'height': len(groups) * 22 + 80,
    }

    # 5. the headline: how many fewer units were left over than with the 4-week average, on the same orders
    fewer_left_over = (1 - overall['model_left_over_percent'] / overall['baseline_left_over_percent']) * 100

    # 6. the page
    return templates.TemplateResponse(request, 'accuracy.html', {
        'page': 'accuracy',
        'breakdown': breakdown,
        'fewer_left_over': round(float(fewer_left_over), 1),
        'overall': overall.to_dict(),
        'orders_compared': '{:,}'.format(int(overall['orders'])),
        'groups': groups.to_dict('records'),
        'chart': chart,
        'fortnight': fortnight_text(forecaster_run),
        'footer': model_footer(forecaster_run, FORECASTER_NAME),
    })


# ---------- JSON API, for other systems (listed on /docs) ----------

@app.get('/api/orders', summary='The two-week orders of one store')
def orders_api(store: int, family: str = 'all'):
    # The same orders as the orders page, as data: extra_stock is a share (0.3192 = 31.92%),
    # starting_from is 'model' or 'baseline' (the 4-week average).
    load_pickers(store, family)
    forecaster_run, orders = load_orders(store, family)
    return {
        'run': run_details(forecaster_run),
        'store': store,
        'family': family,
        'orders': orders.to_dict('records'),
    }


@app.get('/api/days-at-risk', summary='The days of one store at risk of a spike, with their reasons')
def days_at_risk_api(store: int, family: str = 'all'):
    # The same days as the days-at-risk page, as data: probability is a share (0.4123 = 41.23%),
    # each reason has its input, value, push (in log-odds, from SHAP) and sentence.
    load_pickers(store, family)
    classifier_run, days = load_days_at_risk(store, family)
    run = run_details(classifier_run)
    run['threshold'] = float(classifier_run['threshold'])
    return {
        'run': run,
        'store': store,
        'family': family,
        'days': days,
    }


@app.get('/api/accuracy', summary='Forecast and order accuracy, overall and by store or family')
def accuracy_api(breakdown: str = 'store'):
    # The same scores as the accuracy page, as data, in percent and unrounded.
    forecaster_run, overall, groups = load_accuracy(breakdown)
    return {
        'run': run_details(forecaster_run),
        'breakdown': breakdown,
        'overall': overall.to_dict(),
        'groups': groups.to_dict('records'),
    }