<div align="center">

# ⚡ ThreatWire News

**Real-time cybersecurity intelligence dashboard**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0+-000000.svg)](https://flask.palletsprojects.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1.svg)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker_Compose-2496ED.svg)](https://docs.docker.com/compose/)

[Report Bug](https://github.com/glopez21/ThreatWireNews/issues) · [Request Feature](https://github.com/glopez21/ThreatWireNews/issues)

</div>

---

ThreatWire News is a self-hosted cybersecurity news aggregation platform that scrapes multiple threat intelligence sources, stores articles in PostgreSQL with full-text search, and presents them through a dark-themed real-time dashboard.

Built as a single `docker compose up -d` command — no external dependencies, no API keys required.

## Why ThreatWire?

Security teams and researchers need to track vulnerabilities, breaches, and threat actors across dozens of sources. ThreatWire News automates that process:

- **Automated collection** — scrapes 5 cybersecurity news sources every 2-4 hours with random jitter
- **Persistent storage** — articles stored in PostgreSQL with deduplication by URL
- **Instant search** — full-text search across all collected articles
- **Zero configuration** — one command to deploy, schema auto-creates on first run
- **Self-contained** — no external APIs, no accounts, no keys

## Architecture

```
┌──────────────────────────────┐     ┌────────────┐     ┌──────────────┐
│ Scraper + Scheduler          │     │ PostgreSQL │     │  Dashboard    │
│ (2-4h randomized interval)   │────>│  + FTS     │<────│  (Flask UI)   │
└──────────────────────────────┘     └────────────┘     └──────────────┘
                                           │                    │
                                     ┌─────┴─────┐
                                     │   Redis    │
                                     │  (cache)   │
                                     └───────────┘
```

Each scrape run pulls articles, deduplicates against existing entries, and stores fresh content directly to PostgreSQL. The dashboard queries the database with Redis caching for sub-second page loads.

## Quick Start

```bash
git clone https://github.com/glopez21/ThreatWireNews.git
cd ThreatWireNews

cp .env.example .env
docker compose up -d

# First scrape — populates the database
docker compose up scraper
```

Open [http://localhost:8000](http://localhost:8000) — that's it.

The scheduler automatically re-scrapes every 2-4 hours with random jitter to avoid predictable patterns. No manual intervention needed.

## Dashboard

| | |
|---|---|
| **Homepage** | Featured article, per-source cards, article counts |
| **Articles** | Paginated browser with source filtering and search |
| **Article Modal** | Full content reader with link to original source |
| **REST API** | JSON endpoints for articles, sources, stats, and search |

Dark-themed UI designed for extended monitoring sessions.

## News Sources

| Source | Slug | Method | Avg. Articles |
|--------|------|--------|---------------|
| The Hacker News | `thn` | Web scraping | 25-30 |
| Network World | `nww` | RSS feed | 15-20 |
| The Register | `reg` | Web scraping | 40-50 |
| CyberNews | `cn` | Web scraping | 10-16 |
| GBHackers | `gbh` | Web scraping | Varies (may be blocked) |

Configure `SCRAPER_MAX_ARTICLES` in `.env` to cap per-source limits.

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard homepage |
| `GET /articles` | Paginated article browser with filtering |
| `GET /api/articles` | JSON — `?limit=`, `?offset=`, `?source=`, `?q=` |
| `GET /api/sources` | Active source list |
| `GET /api/stats` | Article and source counts |
| `GET /api/search?q=` | Full-text search |
| `GET /health` | Service health check |

All endpoints return JSON. The `/api/articles` endpoint supports pagination and source filtering for integration with other tools.

## Configuration

All settings live in `.env` (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DASHBOARD_PORT` | `8000` | Dashboard host port |
| `POSTGRES_PORT_EXPOSED` | `15432` | PostgreSQL host port |
| `REDIS_PORT_EXPOSED` | `16379` | Redis host port |
| `SCRAPER_MAX_ARTICLES` | `20` | Max articles per source per run |
| `SCRAPE_INTERVAL_MIN` | `2` | Minimum hours between scrapes |
| `SCRAPE_INTERVAL_MAX` | `4` | Maximum hours between scrapes |
| `LOG_LEVEL` | `INFO` | Python logging level |

## Tech Stack

| Layer | Technology |
|-------|------------|
| Scraping | Python, BeautifulSoup, lxml, requests |
| Storage | PostgreSQL 15 (full-text search via `tsvector`) |
| Cache | Redis 7 |
| Dashboard | Python, Flask, Jinja2 |
| Scheduling | Python (randomized interval) |
| Orchestration | Docker Compose |

## Project Structure

```
ThreatWireNews/
├── scraper/
│   ├── main_scraper.py          # Orchestrator — runs all scrapers
│   ├── scheduler.py             # Auto-scraper with 2-4h random intervals
│   ├── db_store.py              # PostgreSQL storage with dedup
│   └── scrapers/
│       ├── thehackernews_scraper.py
│       ├── networkworld_scraper.py
│       ├── theregister_scraper.py
│       ├── cybernews_scraper.py
│       └── gbhackers_scraper.py
├── dashboard/
│   ├── app.py                   # Flask web UI and REST API
│   ├── db.py                    # Database queries with JSON fallback
│   ├── init_db.py               # Auto-schema creation and migration
│   └── schema.sql               # PostgreSQL schema (idempotent)
├── docker-compose.yml
├── .env.example
└── README.md
```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.