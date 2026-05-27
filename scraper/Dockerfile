FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir requests beautifulsoup4 lxml psycopg2-binary redis

COPY main_scraper.py db_store.py scheduler.py ./
COPY scrapers/ ./scrapers/

RUN mkdir -p /app/data/scraped /app/logs

ENV SCRAPE_MODE=scheduled

CMD ["python", "scheduler.py"]