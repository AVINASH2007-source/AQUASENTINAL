# Multi-stage production Dockerfile for AQUASENTINAL on Render (single-origin SPA + FastAPI + WS + ML)
FROM node:22-alpine AS web-build
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_MODE=demo \
    DEMO_FILE=/tmp/aquasentinal.db \
    GEO_EXTERNAL=1 \
    PORT=8000

WORKDIR /srv
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app ./backend/app
COPY backend/migrations ./backend/migrations
COPY backend/alembic.ini ./backend/alembic.ini
COPY ml ./ml
COPY scripts/seed_demo.py ./scripts/seed_demo.py
COPY --from=web-build /web/dist ./frontend/dist

WORKDIR /srv/backend
EXPOSE 8000
CMD ["sh", "-c", "python /srv/scripts/seed_demo.py && exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
