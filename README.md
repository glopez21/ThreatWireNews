# ThreatWire News

Real-time cybersecurity intelligence dashboard. Scrapes multiple security news sources, stores to PostgreSQL, and displays on a dark-themed web dashboard.

## Architecture

```
┌─────────────┐     ┌────────────┐     ┌──────────────┐
│   Scraper   │────>│ PostgreSQL │<────│  Dashboard    │
│ (5 sources) │     │            │     │  (Flask UI)   │
└─────────────┘     └────────────┘     └──────────────┘
                          │
                    ┌─────┴─────┐
                    │   Redis   │
                    └───────────┘
                          │
                    ┌─────┴─────┐
                    │ Scheduler │ (hourly cron)
                    └───────────┘
```

## Quick Start

```bash
git clone https://github.com/glopez21/ThreatWireNews.git
cd ThreatWireNews

# Configure
cp .env.example .env

# Build and run
docker compose up -d

# Scrape articles (first run)
docker compose up scraper

# Access the dashboard
open http://localhost:8000
```

The scraper runs automatically every hour via the scheduler service. On first deploy, run it manually once to populate the database.

## Services

| Service | Port | Description |
|---------|------|-------------|
| Dashboard | 8000 | Web UI + REST API |
| PostgreSQL | 15432 | Article storage |
| Redis | 16379 | Caching layer |
| Scraper | - | Runs once, triggered by scheduler |
| Scheduler | - | Cron-based hourly scraper trigger |

## News Sources

| Source | Slug | Method |
|--------|------|--------|
| The Hacker News | thn | Web scraping |
| Network World | nww | RSS feed |
| The Register | reg | Web scraping |
| CyberNews | cn | Web scraping |
| GBHackers | gbh | Web scraping (may be Cloudflare-blocked) |

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard homepage |
| `GET /articles` | Paginated article browser |
| `GET /api/articles` | JSON articles (supports `?limit=`, `?offset=`, `?source=`, `?q=`) |
| `GET /api/sources` | Source list |
| `GET /api/stats` | Article/source counts |
| `GET /api/search?q=` | Full-text search |
| `GET /health` | Health check |

## Configuration

All configuration is via `.env` (see `.env.example`). Key settings:

- `SCRAPER_MAX_ARTICLES` — max articles per source per scrape (default: 20)
- `SCRAPE_SCHEDULE` — cron schedule for automatic scraping (default: `0 * * * *` = hourly)
- `DASHBOARD_PORT` — host port for web UI (default: 8000)

## Tech Stack

- **Scraper**: Python, BeautifulSoup, requests
- **Storage**: PostgreSQL 15
- **Cache**: Redis 7
- **Dashboard**: Flask, Jinja2
- **Orchestration**: Docker Compose

## License

MIT