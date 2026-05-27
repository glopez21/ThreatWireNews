# ThreatWireNews — Known Issues

## Blocked Sources

### CyberNews (cn) — 403 Forbidden

- **Status:** Fully blocked by Cloudflare protection
- **Symptom:** All requests to `https://cybernews.com` return HTTP 403
- **Behavior:** `request_with_retry()` attempts 3 retries with exponential backoff (`2^attempt + 0.5*attempt`s), but Cloudflare consistently rejects all requests
- **Impact:** Zero articles collected from this source. No data flows to dashboard.
- **Affected file:** `scraper/scrapers/cybernews_scraper.py`

### GBHackers (gbh) — 403 Forbidden

- **Status:** Fully blocked by Cloudflare protection on both homepage and RSS
- **Symptom:** Both `https://gbhackers.com` and `https://gbhackers.com/feed/` return HTTP 403
- **Behavior:** RSS-first approach implemented (`get_articles_from_rss()` tries feed first, falls back to web scraping), but Cloudflare blocks both endpoints
- **Impact:** Zero articles collected from this source. No data flows to dashboard.
- **Affected file:** `scraper/scrapers/gbhackers_scraper.py`

## Fixed Issues

### Hardcoded year filter (TheHackerNews, TheRegister)

- **Was:** Both scrapers had hardcoded `/2026/` in their link filtering logic
- **Fix:** Replaced with `datetime.now().year` so the filter uses the current year dynamically
- **Files:** `scraper/scrapers/thehackernews_scraper.py:217`, `scraper/scrapers/theregister_scraper.py:162`

### Flask development server warning

- **Was:** Dashboard used Flask's built-in dev server, which produced a "do not use in production" warning
- **Fix:** Switched to gunicorn in the Dockerfile (`gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 120 app:app`)
- **File:** `dashboard/Dockerfile`

## Open Issues

### Color scheme inconsistency

The currently deployed dashboard mixes two color vocabularies:

| Element         | Current color           | Context       |
|-----------------|-------------------------|---------------|
| Nav, titles, buttons, source tags, pagination | `#00d9ff` (cyan) | UI/brand |
| Chart bars, line chart, data dots, area fill  | `#ffee00` + `#ff3333` (neon yellow/red gradient) | Data visualization |
| Severity: critical | `#ff0040` | Tagging |
| Severity: high     | `#ff6600` | Tagging |
| Severity: medium   | `#ffee00` | Tagging |
| Severity: low       | `#00d9ff` | Tagging |

This results in cyan appearing as both a UI accent and a "low severity" badge, while neon yellow appears as both a chart color and "medium severity." Needs a design decision to unify the palette.

### Duplicate `scrape_runs` table definition

`schema.sql` defines `scrape_runs` twice — once with UUID PK + source FK (line 29-39) and once with serial PK + aggregate tracking (line 89-98). The second definition will fail if the table already exists. The `CREATE TABLE IF NOT EXISTS` mitigates this, but the schema should be cleaned up to use one canonical definition.