# Production Google Cloud Run Dockerfile for ENERGIX AI 4.0 FastAPI Backend
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080 \
    ENERGIX_ENV=production

WORKDIR /app

# libgomp1 is required by LightGBM / XGBoost OpenMP runtime on Debian slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy backend application source, migrations, and all AI model artifacts
COPY alembic.ini ./
COPY alembic ./alembic
COPY api ./api
COPY db ./db
COPY model ./model
COPY universal ./universal
COPY nilm ./nilm
COPY recommend ./recommend
COPY realtime ./realtime
COPY data ./data

# Run as non-root user
RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --proxy-headers"]
