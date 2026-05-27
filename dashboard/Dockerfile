FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir flask requests psycopg2-binary redis gunicorn

COPY app.py db.py init_db.py ./
COPY schema.sql /app/schema.sql
COPY static/ /app/static/

RUN mkdir -p /app/data/scraped /app/logs

EXPOSE 8000

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120", "app:app"]