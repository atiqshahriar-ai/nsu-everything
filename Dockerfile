# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/app/backend PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN --mount=type=secret,id=build_ca \
    if [ -r /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi && \
    python -m pip install --no-cache-dir uv==0.13.9
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=build_ca \
    if [ -r /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi && \
    uv sync --locked --no-dev --no-cache
COPY backend ./backend
COPY scripts ./scripts
COPY supabase ./supabase
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin nsu
USER nsu
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log"]
