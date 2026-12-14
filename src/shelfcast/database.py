# Database code shared by the scripts and the app: connecting to PostgreSQL, writing rows into the serving tables,
# and finding the scoring runs. Before this file, the same code was copied into three scripts.
#
# The login details come from the .env file in the repo root (see .env.example).
# load_dotenv looks for .env starting from this file's folder and moving up, so it finds the one in the repo root.
# A setting that is already in the environment wins over .env (useful later, when the app runs somewhere else).

import io
import os
from urllib.parse import quote_plus

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()


def get_engine():
    # A SQLAlchemy engine, for reading tables with pandas (as scripts/load_raw.py).
    user = os.getenv('DB_USER')
    password = os.getenv('DB_PASSWORD')
    host = os.getenv('DB_HOST')
    port = os.getenv('DB_PORT')
    db_name = os.getenv('DB_NAME')

    # URL-encode: special characters break the URL
    safe_password = quote_plus(password)
    return create_engine(f'postgresql+psycopg2://{user}:{safe_password}@{host}:{port}/{db_name}')


def connect():
    # A psycopg2 connection, for writing with COPY (as scripts/load_train.py).
    # The settings are passed one by one, so the password needs no encoding here.
    return psycopg2.connect(
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        host=os.getenv('DB_HOST'),
        port=os.getenv('DB_PORT'),
        dbname=os.getenv('DB_NAME'),
    )


def copy_rows(cursor, rows, table):
    # Writes a DataFrame into a serving table with COPY (as scripts/load_train.py), through a CSV file kept in memory.
    csv_in_memory = io.StringIO()
    rows.to_csv(csv_in_memory, index=False, header=False)
    csv_in_memory.seek(0)
    column_list = ', '.join(rows.columns)
    cursor.copy_expert('COPY serving.' + table + ' (' + column_list + ') FROM STDIN WITH (FORMAT csv)', csv_in_memory)


def table_exists(cursor, table):
    # True if the serving table has been made already (each script makes its own tables the first time it runs).
    cursor.execute('select count(*) from information_schema.tables where table_schema = %s and table_name = %s',
                   ('serving', table))
    return cursor.fetchone()[0] > 0


def latest_run(engine, model_name, forecast_date):
    # The newest scoring run of a model for the forecast date (written by scripts/score_models.py).
    query = text('select max(scoring_run_id) as scoring_run_id from serving.scoring_runs '
                 'where model_name = :model_name and forecast_date = :forecast_date')
    result = pd.read_sql(query, engine, params={'model_name': model_name, 'forecast_date': forecast_date})
    run_id = result['scoring_run_id'][0]
    if pd.isna(run_id):
        raise ValueError('no scoring run of ' + model_name + ' for ' + str(forecast_date) + ': run score_models.py first')
    return int(run_id)