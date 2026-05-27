# ThreatWireNews Development Notes

## Project Overview

ThreatWireNews is a cybersecurity news aggregation platform that scrapes multiple sources, stores articles in PostgreSQL, caches via Redis, and displays them through a Flask dashboard. It runs as a set of Docker containers orchestrated by docker-compose.

## Architecture

```
┌─────────────┐     ┌──────────┐     ┌───────────┐
│  Scheduler   │────▶│ Scraper   │────▶│ PostgreSQL │
│  (scheduler  │     │ (5 source │     │  (articles, │
│   .py)       │     │  scrapers)│     │   sources,   │
└──────┬───────┘     └──────────┘     │   summaries) │
       │                              └──────┬──────┘
       │                                     │
       │         ┌──────────┐                │
       ├────────▶│  Redis   │◀───────────────┤
       │         │  (cache) │                │
       │         └────┬─────┘                │
       │              │                      │
       │         ┌────┴──────┐               │
       │         │ Dashboard  │◀─────────────┘
       │         │ (Flask +   │
       │         │  gunicorn) │
       │         └───────────┘
       │              │
       └──webhook──▶│WEBHOOK_URL│
```

**Container layout** (docker-compose):

| Container  | Image             | Purpose                                | Port          |
|------------|-------------------|----------------------------------------|---------------|
| postgres   | postgres:15-alpine| Persistent article storage             | 25432:5432    |
| redis      | redis:7-alpine    | Cache layer (article queries, scrape status) | 26379:6379 |
| scraper    | custom (Python 3.12) | Runs `scheduler.py` as entry point  | —             |
| dashboard  | custom (Python 3.12) | gunicorn serving Flask app on :8000 | 28000:8000    |

All containers sit on the `twn-network` bridge network.

## Scheduler

**File:** `scraper/scheduler.py`

- Runs as the scraper container's CMD (`python scheduler.py`)
- Sleeps for a random interval between `SCRAPE_INTERVAL_MIN` and `SCRAPE_INTERVAL_MAX` hours (default 2-4h)
- On each cycle, calls `main_scraper.py --all --max N` via `subprocess.run`
- Handles SIGTERM/SIGINT gracefully — finishes current scrape before exiting
- Timeout per cycle configurable via `SCRAPER_TIMEOUT` (default 600s)
- After each cycle:
  1. Reads the latest scraped JSON file and checks titles/content for critical keywords
  2. If critical articles found, POSTs a JSON payload to `WEBHOOK_URL`
  3. Updates Redis keys `scrape:last_run` and `scrape:next_run` with timestamps
  4. Calculates and stores the next scheduled run time

**Critical keywords:** `ransomware`, `zero-day`, `0day`, `actively exploited`, `data breach`, `critical vulnerability`, `cve-`

## Scraper Details

**File:** `scraper/main_scraper.py` + `scraper/scrapers/*.py`

Five source scrapers, each a standalone Python script:

| Code | Source          | Method                  | Notes                                      |
|------|-----------------|-------------------------|---------------------------------------------|
| thn  | The Hacker News | Web scraping            | Filters links by `datetime.now().year`     |
| nww  | NetworkWorld    | RSS-first               | Parses RSS XML, falls back to web scraping |
| reg  | The Register    | Web scraping            | Filters links by `datetime.now().year`     |
| cn   | CyberNews       | Web scraping            | **BLOCKED** — Cloudflare 403               |
| gbh  | GBHackers        | RSS-first, web fallback | **BLOCKED** — Cloudflare 403 on both       |

All scrapers share a `request_with_retry()` pattern:
- Max 3 retries with exponential backoff (`2^attempt + 0.5*attempt` seconds)
- Special handling for HTTP 403 (retries with backoff, then gives up)
- 0.5s delay between individual article requests

Each scraper outputs JSON, CSV, and Markdown files to `data/scraped/`.

`main_scraper.py` then:
1. Finds the latest JSON output for each source
2. Calls `db_store.store_articles()` to persist to PostgreSQL (deduplication via `UNIQUE(source_id, url)`)
3. `db_store.bust_cache()` clears article/search/stats/chart Redis keys after storing

## Dashboard

**File:** `dashboard/app.py`, `dashboard/db.py`

- Served by **gunicorn** with 2 workers, 120s timeout (`dashboard/Dockerfile`)
- Flask app with inline HTML templates (Jinja2 rendered via `render_template_string`)
- Two main pages:
  - `/` — Dashboard: featured article, per-source cards, charts (bar + line), scrape status, severity badges
  - `/articles` — Paginated article list with source filters, search, keyboard navigation (j/k, arrows)

### Data flow

1. `db.py` checks PostgreSQL first, falls back to JSON files if DB unavailable
2. Redis caching wraps all query functions (`get_articles`, `get_stats`, `get_chart_data`) with 300s TTL
3. Cache is auto-busted by `db_store.bust_cache()` after each scrape cycle

### API endpoints

| Endpoint           | Description                          |
|--------------------|--------------------------------------|
| `/api/articles`    | JSON article list (limit, offset, source, q) |
| `/api/sources`     | Active sources list                   |
| `/api/stats`       | Total articles, sources, last updated |
| `/api/chart-data`  | Source counts + daily articles (10 days) |
| `/api/search?q=`   | Search articles by query              |
| `/api/rss`         | RSS 2.0 feed of latest 50 articles   |
| `/api/scrape-status`| Last/next scrape timestamps + source errors |
| `/api/webhook-config`| Whether webhook is configured + keyword count |
| `/health`          | Service health (DB + Redis status)    |

### Severity tagging

Articles are tagged by keyword matching in title + content:

| Level    | Keywords                                           | Color   |
|----------|----------------------------------------------------|---------|
| critical | ransomware, zero-day, 0day, actively exploited, data breach, critical vulnerability, cve- | #ff0040 |
| high     | vulnerability, exploit, patch, cve-                | #ff6600 |
| medium   | malware, trojan, backdoor, botnet, rootkit, phishing, scam, social engineering | #ffee00 |
| low      | ddos, outage, disruption                           | #00d9ff |

### Color scheme

- **UI accents:** cyan `#00d9ff` (nav, section titles, buttons, source tags, pagination)
- **Charts:** neon yellow `#ffee00` + red `#ff3333` gradient (bar fills, line chart, area gradient)
- **Background:** dark gradient `#0f0f1a` → `#1a1a2e` → `#0d1b2a`

## Key Environment Variables

| Variable              | Default            | Description                              |
|-----------------------|--------------------|------------------------------------------|
| `SCRAPE_INTERVAL_MIN` | 2                  | Min hours between scrape cycles          |
| `SCRAPE_INTERVAL_MAX` | 4                  | Max hours between scrape cycles          |
| `SCRAPER_MAX_ARTICLES`| 20                 | Max articles per source per cycle        |
| `SCRAPER_TIMEOUT`     | 600                | Per-cycle timeout in seconds             |
| `WEBHOOK_URL`         | (empty)            | URL for critical-alert POST notifications|
| `WEBHOOK_MAX_ARTICLES`| 10                 | Max critical articles per webhook call   |
| `POSTGRES_HOST`       | postgres           | PostgreSQL host                           |
| `POSTGRES_PORT`       | 5432               | PostgreSQL port                           |
| `POSTGRES_DB`         | threatwirenews     | Database name                             |
| `POSTGRES_USER`       | twnuser / newsuser | Database user (differs between services) |
| `POSTGRES_PASSWORD`   | twnpass / newspass | Database password (differs between services)|
| `REDIS_HOST`          | redis              | Redis host                                |
| `REDIS_PORT`          | 6379               | Redis port                                |
| `LOG_LEVEL`           | INFO               | Python logging level                      |

## Database Schema

**File:** `schema/schema.sql` / `dashboard/schema.sql` (identical)

Four main tables:

### `sources`
- `id` (UUID PK), `name`, `slug` (unique), `base_url`, `scraper_class`, `active`, `scrape_interval`, `max_articles`

### `articles`
- `id` (UUID PK), `source_id` (FK → sources), `run_id` (FK → scrape_runs), `title`, `url` (unique per source), `author`, `content`, `summary`, `published_date`, `metadata` (JSONB), `is_duplicate`
- Auto-generated `search_vector` (TSVECTOR) for full-text search with weighted vectors (A=title, B=author, C=content)

### `summaries`
- `id` (UUID PK), `article_id` (FK → articles), `model`, `summary_text`, `max_length`, `min_length`
- Unique per (article_id, model) — supports multiple summarization models

### `scrape_runs`
- Two schemas: UUID-based (per-source tracking) and serial-based (aggregate tracking)
- Tracks status, articles found/stored, error messages

**Views:** `latest_articles` (joins articles + sources + summaries), `source_stats` (per-source counts with 7-day window)

## Cache Busting

1. `db_store.store_articles()` calls `bust_cache()` after storing new articles
2. `bust_cache()` deletes all Redis keys matching `articles:*`, `search:*`, `stats:*`, `chart_data:*`
3. `scheduler.py` updates Redis `scrape:last_run` and `scrape:next_run` timestamps after each cycle
4. Dashboard `db.py` sets 300s TTL on cached query results

## Webhook System

1. After each successful scrape, scheduler reads the latest JSON output
2. Each article's title + content is checked against `CRITICAL_KEYWORDS`
3. Matching articles are collected (up to `WEBHOOK_MAX_ARTICLES`)
4. If any critical articles found, a JSON payload is POSTed to `WEBHOOK_URL`
5. Payload format: `{"text": "...", "articles": [{"title", "url", "source"}]}`