# =============================================================================
# Postais da Parnaiba — Dockerfile
# Multi-stage build for optimized production image
# =============================================================================

# --- Base stage (shared) -----------------------------------------------------
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN pip install --no-cache-dir poetry && \
    poetry config virtualenvs.create false

COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-interaction --no-ansi

# --- Development stage -------------------------------------------------------
FROM base AS development

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# --- Production stage --------------------------------------------------------
FROM base AS production

COPY app/ /app/app/

RUN mkdir -p static/uploads

EXPOSE 8000

# Render (and most PaaS) injects the port via $PORT; default to 8000 locally.
# X-Forwarded-For is client-controlled, so it is not trusted here; the real
# client IP comes from the header named in CLIENT_IP_HEADER.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
