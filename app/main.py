# The Shelfcast app: web pages and a JSON API that show the results saved in the serving tables in PostgreSQL.
# It only reads them. The models ran earlier, in scripts/score_models.py (batch prediction).
#
# Pages: /orders (the two-week orders of one store), /days-at-risk (the days flagged as likely spikes),
# /accuracy (how good the forecasts and orders were, measured after the two weeks).
#
# Run from the repo root: uv run uvicorn app.main:app --reload
# Then open http://localhost:8000 for the pages, or http://localhost:8000/docs for the API.

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from shelfcast.database import get_engine
from shelfcast.reasons import reason_in_words

FORECASTER_NAME = 'shelfcast_forecaster'
CLASSIFIER_NAME = 'shelfcast_spike_classifier'

# the web app; the title and description appear on the /docs page
app = FastAPI(title='Shelfcast',
              description='Two-week grocery orders, days at risk of a spike and forecast accuracy, from the serving tables.')

# the HTML pages live in app/templates (the path starts from the repo root, where the app is started)
templates = Jinja2Templates(directory='app/templates')

# one engine for the whole app: it opens database connections only when a page needs data
engine = get_engine()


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


@app.get('/')
def start_page():
    # The start page is the orders page.
    return RedirectResponse(url='/orders')


@app.get('/orders')
def orders_page(request: Request, store: int = 1, family: str = 'all'):
    # The orders of one store for the 14 days after the forecast date, for one family or for all of them.

    # 1. the newest forecaster run: its orders are the current ones
    forecaster_run = newest_run(FORECASTER_NAME)

    # 2. the two pickers (and the checks on the chosen store and family)
    stores, family_names, city = load_pickers(store, family)

    # 3. the orders of the store, with each item's family and class
    #    (when family is 'all', the last condition keeps every family; otherwise only the chosen one)
    query = text('select orders.item_nbr, items.family, items.item_class, orders.has_promotion, '
                 'orders.forecast_total, orders.starting_from, orders.extra_stock, orders.order_units '
                 'from serving.orders as orders '
                 'join serving.items as items on orders.item_nbr = items.item_nbr '
                 'where orders.scoring_run_id = :run_id and orders.store_nbr = :store '
                 "and (:family = 'all' or items.family = :family) "
                 'order by items.family, orders.order_units desc, orders.item_nbr')
    orders = pd.read_sql(query, engine, params={'run_id': int(forecaster_run['scoring_run_id']),
                                                'store': store, 'family': family})

    # 4. the numbers in the form the page shows them
    orders['forecast_total'] = orders['forecast_total'].round(1)
    orders['extra_stock_percent'] = (orders['extra_stock'] * 100).round(2)
    orders['promotion'] = 'No'
    orders.loc[orders['has_promotion'], 'promotion'] = 'Yes'
    from_baseline = orders['starting_from'] == 'baseline'
    orders.loc[from_baseline, 'starting_from'] = '4-week average'

    # 5. a short summary above the table (numbers with a thousands separator: 212,391)
    summary = {
        'orders': '{:,}'.format(len(orders)),
        'units': '{:,}'.format(int(orders['order_units'].sum())),
        'from_model': '{:,}'.format(int((orders['starting_from'] == 'model').sum())),
        'from_baseline': '{:,}'.format(int(from_baseline.sum())),
    }

    # 6. the dates: the orders cover the 14 days after the forecast date
    forecast_date = pd.Timestamp(forecaster_run['forecast_date'])
    first_day = forecast_date + pd.Timedelta(days=1)
    last_day = forecast_date + pd.Timedelta(days=14)

    # 7. the page
    return templates.TemplateResponse(request, 'orders.html', {
        'page': 'orders',
        'store': store,
        'city': city,
        'family': family,
        'stores': stores,
        'families': family_names,
        'orders': orders.to_dict('records'),
        'summary': summary,
        'forecast_date': str(forecast_date.date()),
        'first_day': str(first_day.date()),
        'last_day': str(last_day.date()),
        'footer': 'Forecaster version ' + str(forecaster_run['model_version'])
                  + ', scoring run ' + str(forecaster_run['scoring_run_id']) + '.',
    })


@app.get('/days-at-risk')
def days_at_risk_page(request: Request, store: int = 1, family: str = 'all'):
    # The days of one store that the spike classifier flagged, each with the 3 inputs that raised its chance most.

    # 1. the newest classifier run: its flagged days are the current ones
    classifier_run = newest_run(CLASSIFIER_NAME)
    run_id = int(classifier_run['scoring_run_id'])

    # 2. the two pickers (and the checks on the chosen store and family)
    stores, family_names, city = load_pickers(store, family)

    # 3. the flagged days of the store, with each item's family, the riskiest first on each date
    query = text('select days.date, days.item_nbr, items.family, days.probability, days.forecast, '
                 'days.minimum_spike_units '
                 'from serving.days_at_risk as days '
                 'join serving.items as items on days.item_nbr = items.item_nbr '
                 'where days.classifier_run_id = :run_id and days.store_nbr = :store '
                 "and (:family = 'all' or items.family = :family) "
                 'order by days.date, days.probability desc, days.item_nbr')
    days = pd.read_sql(query, engine, params={'run_id': run_id, 'store': store, 'family': family})

    # 4. the reasons of the store's flagged days, in rank order (1 = the biggest push up)
    query = text('select date, item_nbr, reason_rank, input_name, input_value from serving.spike_reasons '
                 'where scoring_run_id = :run_id and store_nbr = :store '
                 'order by date, item_nbr, reason_rank')
    reasons = pd.read_sql(query, engine, params={'run_id': run_id, 'store': store})

    # 5. each reason as a sentence (src/shelfcast/reasons.py)
    sentences = []
    for input_name, input_value in zip(reasons['input_name'], reasons['input_value']):
        sentences.append(reason_in_words(input_name, input_value))
    reasons['sentence'] = sentences

    # 6. the sentences of each day, kept together: (date, item) -> its list of sentences
    sentences_by_day = {}
    for row in reasons.itertuples():
        day_key = (row.date, row.item_nbr)
        if day_key not in sentences_by_day:
            sentences_by_day[day_key] = []
        sentences_by_day[day_key].append(row.sentence)

    # 7. the numbers in the form the page shows them, and each day's sentences
    days['chance_percent'] = (days['probability'] * 100).round(1)
    days['forecast'] = days['forecast'].round(1)
    day_rows = days.to_dict('records')
    for day in day_rows:
        day['reasons'] = sentences_by_day.get((day['date'], day['item_nbr']), [])

    # 8. a short summary above the table
    summary = {
        'days': '{:,}'.format(len(days)),
        'items_involved': '{:,}'.format(days['item_nbr'].nunique()),
        'threshold_percent': round(float(classifier_run['threshold']) * 100, 2),
    }

    # 9. the page
    return templates.TemplateResponse(request, 'days_at_risk.html', {
        'page': 'days_at_risk',
        'store': store,
        'city': city,
        'family': family,
        'stores': stores,
        'families': family_names,
        'days': day_rows,
        'summary': summary,
        'footer': 'Spike classifier version ' + str(classifier_run['model_version'])
                  + ', scoring run ' + str(run_id) + '.',
    })


@app.get('/accuracy')
def accuracy_page(request: Request, breakdown: str = 'store'):
    # How good the forecasts and the orders were, overall and for each store or family,
    # measured after the 14 days against the real sales (scripts/evaluate_forecasts.py).

    # 1. the newest forecaster run, and a breakdown that exists
    forecaster_run = newest_run(FORECASTER_NAME)
    if breakdown not in ['store', 'family']:
        raise HTTPException(status_code=404, detail='breakdown ' + breakdown + ' not found: use store or family')

    # 2. every accuracy row of the run (1 overall, then one per store and one per family)
    query = text('select * from serving.accuracy where forecaster_run_id = :run_id')
    accuracy = pd.read_sql(query, engine, params={'run_id': int(forecaster_run['scoring_run_id'])})
    if len(accuracy) == 0:
        raise HTTPException(status_code=503, detail='no accuracy yet: run scripts/evaluate_forecasts.py first')

    # 3. the scores in the form the page shows them (2 decimals)
    score_columns = []
    for column in accuracy.columns:
        if column.startswith('model_') or column.startswith('baseline_'):
            score_columns.append(column)
    accuracy[score_columns] = accuracy[score_columns].round(2)

    # 4. the overall row, for the cards at the top
    overall = accuracy[accuracy['breakdown'] == 'overall'].iloc[0]

    # 5. the rows of the chosen breakdown, the worst model WAPE per day first
    groups = accuracy[accuracy['breakdown'] == breakdown].copy()
    groups = groups.sort_values('model_wape_day', ascending=False)

    # 6. a readable name for each group: "Store 44, Quito" for a store, the family name for a family
    if breakdown == 'store':
        stores = pd.read_sql(text('select store_nbr, city from serving.stores'), engine)
        stores['group_value'] = stores['store_nbr'].astype(str)
        groups = groups.merge(stores[['group_value', 'city']], on='group_value', how='left')
        groups['group_name'] = 'Store ' + groups['group_value'] + ', ' + groups['city']
    else:
        groups['group_name'] = groups['group_value']
    orders_text = []
    for number in groups['orders']:
        orders_text.append('{:,}'.format(number))
    groups['orders'] = orders_text

    # 7. the numbers for the chart (Chart.js draws it in the browser from these lists),
    #    and its height: 22 pixels per bar pair plus room for the title and the axis
    chart = {
        'labels': list(groups['group_name']),
        'model': list(groups['model_wape_day']),
        'baseline': list(groups['baseline_wape_day']),
        'height': len(groups) * 22 + 80,
    }

    # 8. the two weeks that were measured
    forecast_date = pd.Timestamp(forecaster_run['forecast_date'])
    first_day = forecast_date + pd.Timedelta(days=1)
    last_day = forecast_date + pd.Timedelta(days=14)

    # 9. the page
    return templates.TemplateResponse(request, 'accuracy.html', {
        'page': 'accuracy',
        'breakdown': breakdown,
        'overall': overall.to_dict(),
        'orders_compared': '{:,}'.format(int(overall['orders'])),
        'groups': groups.to_dict('records'),
        'chart': chart,
        'first_day': str(first_day.date()),
        'last_day': str(last_day.date()),
        'footer': 'Forecaster version ' + str(forecaster_run['model_version'])
                  + ', scoring run ' + str(forecaster_run['scoring_run_id']) + '.',
    })