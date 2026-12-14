# The Shelfcast app: web pages and a JSON API that show the results saved in the serving tables in PostgreSQL.
# It only reads them. The models ran earlier, in scripts/score_models.py (batch prediction).
#
# Run from the repo root: uv run uvicorn app.main:app --reload
# Then open http://localhost:8000 for the pages, or http://localhost:8000/docs for the API.

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

from shelfcast.database import get_engine

# the web app; the title and description appear on the /docs page
app = FastAPI(title='Shelfcast',
              description='Two-week grocery orders, days at risk of a spike and forecast accuracy, from the serving tables.')

# the HTML pages live in app/templates (the path starts from the repo root, where the app is started)
templates = Jinja2Templates(directory='app/templates')

# one engine for the whole app: it opens database connections only when a page needs data
engine = get_engine()


@app.get('/')
def home_page(request: Request):
    # The start page. For now it only proves that the app can read the serving tables: it lists the scoring runs.

    # 1. every scoring run, oldest first (date_trunc drops the fractions of a second from the time)
    query = text('select scoring_run_id, model_name, model_version, forecast_date, '
                 "date_trunc('second', scored_at) as scored_at "
                 'from serving.scoring_runs order by scoring_run_id')
    runs = pd.read_sql(query, engine)

    # 2. the page, filled with the runs (one dictionary per run, so the template can loop over them)
    return templates.TemplateResponse(request, 'home.html', {'runs': runs.to_dict('records')})