# The image for the Shelfcast app (FastAPI): the app's code and only the packages it needs.
# The models and the data are not inside. The app reads the serving tables in PostgreSQL,
# and gets the database login when the container starts, never at build time.
#
# Build (from the repo root):  docker build -t shelfcast-app .
# Run on your laptop:          docker run --env-file .env -e DB_HOST=host.docker.internal -p 8000:8000 shelfcast-app

# 1. start from Linux + Python 3.12, with the extras removed
FROM python:3.12-slim

# 2. copy the uv program from uv's official image (the same version as on the laptop)
COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /usr/local/bin/uv

# 3. work in the folder /app inside the image
WORKDIR /app

# 4. install the packages: only the main list in pyproject.toml, exact versions from uv.lock
#    (done before the code is copied, so a code change does not reinstall every package)
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups --no-install-project --no-cache

# 5. copy the code the app needs (README.md too: pyproject.toml points to it)
COPY README.md ./
COPY src ./src
COPY app ./app

# 6. install the shelfcast package itself
RUN uv sync --locked --no-default-groups --no-cache

# 7. run as a normal user, not root
RUN useradd --create-home shelfcast
USER shelfcast

# 8. use the packages installed in step 4
ENV PATH="/app/.venv/bin:$PATH"

# 9. start the app: open to outside the container, on Render's PORT or 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]