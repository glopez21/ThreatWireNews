#!/usr/bin/env python3
"""
Database storage module for the scraper pipeline.

Stores scraped articles directly into PostgreSQL,
creating sources and deduplicating by URL.
"""

import os
import logging
from datetime import datetime
from contextlib import contextmanager

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor

    HAS_POSTGRES = True
except ImportError:
    HAS_POSTGRES = False

log = logging.getLogger(__name__)

def bust_cache():
    try:
        import redis
        r = redis.Redis(
            host=os.environ.get("REDIS_HOST", "redis"),
            port=int(os.environ.get("REDIS_PORT", "6379")),
            db=0,
        )
        r.ping()
        keys = r.keys("articles:*") + r.keys("search:*") + r.keys("stats:*") + r.keys("chart_data:*")
        if keys:
            r.delete(*keys)
            log.info(f"Cache busted: deleted {len(keys)} keys")
        else:
            log.info("Cache busted: no keys to delete")
    except Exception as e:
        log.info(f"Cache bust skipped: {e}")

DB_CONFIG = {
    "host": os.environ.get("POSTGRES_HOST", "postgres"),
    "port": int(os.environ.get("POSTGRES_PORT", "5432")),
    "dbname": os.environ.get("POSTGRES_DB", "threatwirenews"),
    "user": os.environ.get("POSTGRES_USER", "newsuser"),
    "password": os.environ.get("POSTGRES_PASSWORD", "newspass"),
}

SOURCE_MAP = {
    "The Hacker News": {"slug": "thn", "base_url": "https://thehackernews.com"},
    "NetworkWorld": {"slug": "nww", "base_url": "https://networkworld.com"},
    "The Register": {"slug": "reg", "base_url": "https://theregister.com"},
    "CyberNews": {"slug": "cn", "base_url": "https://cybernews.com"},
    "GBHackers": {"slug": "gbh", "base_url": "https://gbhackers.com"},
}


@contextmanager
def get_db():
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


def ensure_source(conn, source_name):
    slug_info = SOURCE_MAP.get(source_name, {"slug": source_name.lower().replace(" ", ""), "base_url": f"https://{source_name.lower().replace(' ', '')}.com"})
    slug = slug_info["slug"]
    base_url = slug_info["base_url"]

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id FROM sources WHERE slug = %s", (slug,))
        row = cur.fetchone()
        if row:
            return row["id"]

        cur.execute(
            "INSERT INTO sources (name, slug, base_url, scraper_class, active) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (source_name, slug, base_url, f"{source_name.replace(' ', '')}Scraper", True),
        )
        return cur.fetchone()["id"]


def parse_date(date_str):
    if not date_str or date_str == "N/A":
        return None
    for fmt in ["%B %d, %Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None


def store_articles(articles):
    if not HAS_POSTGRES:
        log.warning("psycopg2 not available, skipping database storage")
        return 0

    if not articles:
        log.info("No articles to store")
        return 0

    stored = 0
    try:
        with get_db() as conn:
            source_cache = {}

            for article in articles:
                source_name = article.get("source", "Unknown")
                if source_name not in source_cache:
                    source_cache[source_name] = ensure_source(conn, source_name)
                source_id = source_cache[source_name]

                url = article.get("url", "")
                title = article.get("title", "Untitled")
                content = article.get("content", "") or title
                author = article.get("author", "")
                published_date = parse_date(article.get("date", ""))

                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            """INSERT INTO articles (source_id, title, url, author, content, published_date, created_at, is_duplicate)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, FALSE)
                               ON CONFLICT (source_id, url) DO NOTHING""",
                            (source_id, title, url, author, content, published_date, datetime.now()),
                        )
                        if cur.rowcount > 0:
                            stored += 1
                except Exception as e:
                    log.warning(f"Error storing article '{title[:50]}': {e}")
                    continue

            conn.commit()
    except Exception as e:
        log.error(f"Database connection error: {e}")
        return stored

    bust_cache()
    log.info(f"Stored {stored} new articles (skipped {len(articles) - stored} duplicates)")
    return stored