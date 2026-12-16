# Smoke tests for the app: does it start, and does it answer?
# They need no database: they only use routes that do not read the serving tables.
# The pages themselves need PostgreSQL, so their content is not checked here.

from fastapi.testclient import TestClient

from app.main import app

# a pretend browser that sends requests to the app without starting a server
client = TestClient(app)


def test_app_starts_and_shows_the_api_docs():
    # 1. ask for the /docs page, the list of API routes
    response = client.get('/docs')

    # 2. 200 means the app answered with a page
    assert response.status_code == 200


def test_the_three_api_routes_exist():
    # 1. FastAPI describes every API route in /openapi.json
    response = client.get('/openapi.json')
    routes = response.json()['paths']

    # 2. the three routes the README and the pages promise
    assert '/api/orders' in routes
    assert '/api/days-at-risk' in routes
    assert '/api/accuracy' in routes


def test_the_style_sheet_is_served():
    # the pages need the style sheet from app/static
    response = client.get('/static/style.css')
    assert response.status_code == 200