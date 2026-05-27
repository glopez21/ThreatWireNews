# ThreatWireNews — Development Roadmap

## Completed (v1.0)

- [x] Automated scheduled scraping every 2-4 hours with random jitter
- [x] 5 source scrapers with retry/backoff (3 retries, exponential backoff)
- [x] PostgreSQL storage with URL-based deduplication (`UNIQUE(source_id, url)`)
- [x] Flask dashboard served via gunicorn (2 workers, port 8000)
- [x] Redis caching with auto-bust after each scrape cycle
- [x] Line chart (10-day activity timeline) using SVG with neon yellow (#ffee00) strokes and area gradient
- [x] Bar chart (articles by source) with neon yellow→red (#ffee00→#ff3333) gradient fills
- [x] Severity tagging system (critical/high/medium/low) with keyword matching and color badges
- [x] RSS 2.0 feed endpoint (`/api/rss`)
- [x] Keyboard navigation on articles page (ArrowUp/ArrowDown, j/k, Enter to open)
- [x] Webhook notifications for critical keywords (POST to configurable WEBHOOK_URL)
- [x] Scrape status API (`/api/scrape-status`) with last/next timestamps from Redis
- [x] Source status displayed on dashboard
- [x] Docker Compose deployment (postgres, redis, scraper, dashboard)
- [x] Full-text search via PostgreSQL tsvector with weighted vectors
- [x] JSON file fallback when PostgreSQL is unavailable
- [x] Health check endpoint (`/health`)

## Near-term (v1.1)

- [ ] **Unify color scheme** across entire UI — decide on a single palette for both UI elements and data visualization. Currently cyan (#00d9ff) is used for UI accents and "low" severity, while neon yellow (#ffee00) is used for chart data and "medium" severity.
- [ ] **Try `cloudscraper` library** for CyberNews and GBHackers Cloudflare bypass — minimal change to existing `request_with_retry()` pattern; swap `requests.get()` for `cloudscraper.create_scraper().get()`
- [ ] **If cloudscraper fails, evaluate FlareSolverr** as a sidecar container in docker-compose — provides a browser-based solver for Cloudflare challenges
- [ ] **Search improvements** — highlight matched search terms in article list results on the `/articles` page

## Medium-term (v1.2)

- [ ] **Admin dashboard page** — show scraper run history, error logs per source, source health (success rate, last successful scrape), and ability to trigger manual scrapes
- [ ] **Rate limiting / abuse protection** on API endpoints (`/api/articles`, `/api/search`, `/api/rss`) — consider Flask-Limiter with Redis backend
- [ ] **Dark/light theme toggle** — current UI is dark-only; add a CSS variable system and toggle button
- [ ] **Mobile-responsive improvements** — audit and fix layout issues on sub-600px viewports (article list grid, chart scaling, modal sizing)

## Long-term (v1.3+)

- [ ] **Summarization pipeline** — integrate an LLM-based summarizer that populates the `summaries` table. The schema already has a `summaries` table with `model`, `summary_text`, `min_length`, `max_length` columns. Could use `facebook/bart-large-cnn` (default in schema) or API-based models.
- [ ] **Trending/topics detection** — cluster articles across sources by topic using keyword extraction or embedding similarity; surface trending themes on the dashboard
- [ ] **Email digest delivery** — daily or weekly summary email of top articles, configurable per source and severity level
- [ ] **Custom source configuration via UI** — allow adding/removing sources and adjusting `scrape_interval`, `max_articles` from the dashboard, persisted in the `sources` table
- [ ] **WebSocket push** — real-time article updates to the dashboard without page refresh using server-sent events or WebSocket
- [ ] **Kubernetes deployment manifests** — Helm chart or raw manifests for production deployment with horizontal scaling, persistent volume claims, and secrets management