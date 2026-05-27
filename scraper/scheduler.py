#!/usr/bin/env python3
"""
ThreatWire News Scheduler

Runs the scraper pipeline on a randomized interval between SCRAPE_INTERVAL_MIN
and SCRAPE_INTERVAL_MAX hours. Uses random jitter to avoid predictable scraping
patterns and to appear more organic to target sites.

Environment Variables:
    SCRAPE_INTERVAL_MIN  - Minimum hours between scrapes (default: 2)
    SCRAPE_INTERVAL_MAX  - Maximum hours between scrapes (default: 4)
    SCRAPER_MAX_ARTICLES - Max articles per source (default: 20)
    LOG_LEVEL            - Python logging level (default: INFO)
"""

import logging
import os
import random
import signal
import subprocess
import sys
import time as time_module
import json as json_module
import requests
from datetime import datetime

log = logging.getLogger("scheduler")
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

INTERVAL_MIN = float(os.environ.get("SCRAPE_INTERVAL_MIN", "2"))
INTERVAL_MAX = float(os.environ.get("SCRAPE_INTERVAL_MAX", "4"))
MAX_ARTICLES = os.environ.get("SCRAPER_MAX_ARTICLES", "20")
SCRAPER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main_scraper.py")

shutdown_requested = False


WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")
CRITICAL_KEYWORDS = [
    "ransomware", "zero-day", "0day", "actively exploited",
    "data breach", "critical vulnerability", "cve-",
]
WEBHOOK_MAX_ARTICLES = int(os.environ.get("WEBHOOK_MAX_ARTICLES", "10"))


def send_webhook(articles):
    if not WEBHOOK_URL:
        return
    critical = []
    for a in articles:
        text = (a.get("title", "") + " " + a.get("content", "")).lower()
        if any(kw in text for kw in CRITICAL_KEYWORDS):
            critical.append(a)
    if not critical:
        return
    payload = {
        "text": f"**ThreatWire Alert** - {len(critical)} critical article(s) detected:",
        "articles": [
            {"title": c.get("title", ""), "url": c.get("url", ""), "source": c.get("source", "")}
            for c in critical[:WEBHOOK_MAX_ARTICLES]
        ],
    }
    try:
        result = requests.post(
            WEBHOOK_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=10,
        )
        log.info("Webhook sent: %s", result.status_code)
    except Exception as e:
        log.warning("Webhook failed: %s", e)


def handle_signal(signum, frame):
    global shutdown_requested
    log.info("Received signal %s, shutting down after current scrape...", signum)
    shutdown_requested = True


signal.signal(signal.SIGTERM, handle_signal)
signal.signal(signal.SIGINT, handle_signal)


def next_interval():
    seconds = random.uniform(INTERVAL_MIN * 3600, INTERVAL_MAX * 3600)
    hours = seconds / 3600
    log.info("Next scrape in %.1f hours (%.0f minutes)", hours, seconds / 60)
    return seconds


def run_scraper():
    log.info("Starting scrape cycle")
    start = datetime.now()
    try:
        result = subprocess.run(
            [sys.executable, SCRAPER_SCRIPT, "--all", "--max", MAX_ARTICLES],
            timeout=int(os.environ.get("SCRAPER_TIMEOUT", "600")),
        )
        elapsed = (datetime.now() - start).total_seconds()
        if result.returncode == 0:
            log.info("Scrape completed successfully in %.0f seconds", elapsed)
            _check_critical_alerts()
        else:
            log.warning("Scrape exited with code %d in %.0f seconds", result.returncode, elapsed)
    except subprocess.TimeoutExpired:
        log.error("Scrape timed out")
    except Exception as e:
        log.error("Scrape error: %s", e)
    _update_scrape_status()


def _check_critical_alerts():
    import json
    data_dir = os.path.join(os.path.dirname(SCRAPER_SCRIPT), "data", "scraped")
    alt_dirs = ["/app/data/scraped", "/data/scraped"]
    articles = []
    for d in [data_dir] + alt_dirs:
        if os.path.isdir(d):
            import glob
            files = sorted(glob.glob(os.path.join(d, "*_articles_*.json")), key=os.path.getmtime, reverse=True)
            if files:
                try:
                    with open(files[0], "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, list):
                        articles = data
                    elif isinstance(data, dict) and "articles" in data:
                        articles = data["articles"]
                    break
                except Exception:
                    continue
    if articles:
        send_webhook(articles)


def _update_scrape_status():
    try:
        import redis
        r = redis.Redis(
            host=os.environ.get("REDIS_HOST", "redis"),
            port=int(os.environ.get("REDIS_PORT", "6379")),
            db=0,
        )
        r.ping()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        r.set("scrape:last_run", now)
        delay = next_interval()
        from datetime import timedelta
        next_time = (datetime.now() + timedelta(seconds=delay)).strftime("%Y-%m-%d %H:%M:%S")
        r.set("scrape:next_run", next_time)
        log.info("Scrape status updated in Redis")
    except Exception as e:
        log.info("Could not update scrape status in Redis: %s", e)


def main():
    log.info("ThreatWire News Scheduler starting")
    log.info("Interval: %.1f - %.1f hours", INTERVAL_MIN, INTERVAL_MAX)

    run_scraper()

    while not shutdown_requested:
        delay = next_interval()
        deadline = time_module.monotonic() + delay
        while time_module.monotonic() < deadline and not shutdown_requested:
            time_module.sleep(min(30, deadline - time_module.monotonic()))

        if shutdown_requested:
            break

        run_scraper()

    log.info("Scheduler stopped")


if __name__ == "__main__":
    main()