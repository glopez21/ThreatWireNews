FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir flask requests psycopg2-binary redis

COPY app.py db.py init_db.py ./
COPY schema.sql /app/schema.sql

RUN mkdir -p /app/data/scraped /app/logs

EXPOSE 8000

CMD ["python", "app.py"]