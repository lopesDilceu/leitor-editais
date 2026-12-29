FROM python:3.12-slim AS python-base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Tesseract lê as páginas escaneadas, chamado pelo OCRmyPDF.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/app ./app

# Testes: docker build --target test .
FROM python-base AS test
COPY backend/requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
COPY backend/pytest.ini ./
COPY backend/tests ./tests
RUN python -m pytest -n 4

FROM python-base AS openapi
RUN python -m app.export_openapi > /openapi.json

FROM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
COPY --from=openapi /openapi.json /tmp/openapi.json
RUN npx openapi-typescript /tmp/openapi.json -o src/api/schema.d.ts && npm test && npm run build

FROM python-base AS final
RUN useradd --uid 1000 --user-group --no-create-home app \
    && mkdir /data && chown app:app /data
COPY --from=frontend /frontend/dist ./static
USER 1000:1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --start-interval=1s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
# Um só processo: o worker de jobs roda dentro dele.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
