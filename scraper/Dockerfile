FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir requests beautifulsoup4 lxml psycopg2-binary

COPY main_scraper.py db_store.py ./
COPY scrapers/ ./scrapers/

RUN mkdir -p /app/data/scraped /app/logs

CMD ["python", "main_scraper.py", "--all"]