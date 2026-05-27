#!/usr/bin/env python3
"""
Database connection and query module.

Supports PostgreSQL as primary data source with automatic
fallback to JSON files when the database is unavailable.

Usage:
    from db import get_db, get_articles, get_sources, get_stats
"""

import os
import json
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager

try:
    import psycopg2
    import psycopg2.extras

    HAS_POSTGRES = True
except ImportError:
    HAS_POSTGRES = False

# =============================================================================
# Configuration
# =============================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

DB_CONFIG = {
    "host": os.environ.get("POSTGRES_HOST", "localhost"),
    "port": os.environ.get("POSTGRES_PORT", "5432"),
    "dbname": os.environ.get("POSTGRES_DB", "threatwirenews"),
    "user": os.environ.get("POSTGRES_USER", "newsuser"),
    "password": os.environ.get("POSTGRES_PASSWORD", "newspass"),
}

REDIS_CONFIG = {
    "host": os.environ.get("REDIS_HOST", "localhost"),
    "port": int(os.environ.get("REDIS_PORT", "6379")),
    "db": 0,
    "decode_responses": True,
}

DEFAULT_DATA_DIR = os.path.join(PROJECT_ROOT, "data", "scraped")
DATA_DIR = os.environ.get("DATA_DIR", DEFAULT_DATA_DIR)

if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR, exist_ok=True)

DB_AVAILABLE = False
REDIS_AVAILABLE = False


# =============================================================================
# Connection Management
# =============================================================================
def check_db_available():
    global DB_AVAILABLE
    if not HAS_POSTGRES:
        DB_AVAILABLE = False
        return False
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        conn.close()
        DB_AVAILABLE = True
    except Exception:
        DB_AVAILABLE = False
    return DB_AVAILABLE


def check_redis_available():
    global REDIS_AVAILABLE
    try:
        import redis

        r = redis.Redis(**REDIS_CONFIG)
        r.ping()
        REDIS_AVAILABLE = True
    except Exception:
        REDIS_AVAILABLE = False
    return REDIS_AVAILABLE


@contextmanager
def get_db():
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


# =============================================================================
# Redis Cache
# =============================================================================
_cache = None


def get_cache():
    global _cache
    if _cache is not None:
        return _cache
    try:
        import redis

        _cache = redis.Redis(**REDIS_CONFIG)
        _cache.ping()
        return _cache
    except Exception:
        return None


def cache_get(key):
    cache = get_cache()
    if cache is None:
        return None
    try:
        data = cache.get(key)
        if data:
            return json.loads(data)
    except Exception:
        pass
    return None


def cache_set(key, value, ttl=300):
    cache = get_cache()
    if cache is None:
        return
    try:
        cache.setex(key, ttl, json.dumps(value, default=str))
    except Exception:
        pass


# =============================================================================
# Data Access - Database
# =============================================================================
def get_articles_db(limit=100, offset=0, source=None, search=None):
    with get_db() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            if search:
                cur.execute(
                    """SELECT a.*, s.name AS source_name, s.slug AS source_slug,
                              sm.summary_text AS ai_summary, sm.model AS summary_model
                       FROM articles a
                       JOIN sources s ON a.source_id = s.id
                       LEFT JOIN summaries sm ON a.id = sm.article_id
                       WHERE NOT a.is_duplicate
                         AND a.search_vector @@ plainto_tsquery('english', %s)
                       ORDER BY a.published_date DESC NULLS LAST, a.created_at DESC
                       LIMIT %s OFFSET %s""",
                    (search, limit, offset),
                )
            elif source:
                cur.execute(
                    """SELECT a.*, s.name AS source_name, s.slug AS source_slug,
                              sm.summary_text AS ai_summary, sm.model AS summary_model
                       FROM articles a
                       JOIN sources s ON a.source_id = s.id
                       LEFT JOIN summaries sm ON a.id = sm.article_id
                       WHERE NOT a.is_duplicate AND s.slug = %s
                       ORDER BY a.published_date DESC NULLS LAST, a.created_at DESC
                       LIMIT %s OFFSET %s""",
                    (source, limit, offset),
                )
            else:
                cur.execute(
                    """SELECT a.*, s.name AS source_name, s.slug AS source_slug,
                              sm.summary_text AS ai_summary, sm.model AS summary_model
                       FROM articles a
                       JOIN sources s ON a.source_id = s.id
                       LEFT JOIN summaries sm ON a.id = sm.article_id
                       WHERE NOT a.is_duplicate
                       ORDER BY a.published_date DESC NULLS LAST, a.created_at DESC
                       LIMIT %s OFFSET %s""",
                    (limit, offset),
                )

            rows = cur.fetchall()
            return [_article_to_dict(r) for r in rows]


def get_sources_db():
    with get_db() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT name, slug FROM sources WHERE active = TRUE ORDER BY name"
            )
            return [{"name": r["name"], "slug": r["slug"]} for r in cur.fetchall()]


def get_stats_db():
    with get_db() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """SELECT COUNT(*) AS total_articles,
                          COUNT(DISTINCT source_id) AS total_sources,
                          MAX(created_at) AS last_updated
                   FROM articles WHERE NOT is_duplicate"""
            )
            row = cur.fetchone()
            return {
                "total_articles": row["total_articles"],
                "total_sources": row["total_sources"],
                "last_updated": row["last_updated"].isoformat()
                if row["last_updated"]
                else None,
            }


def get_chart_data_db():
    with get_db() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """SELECT s.name AS source, s.slug, COUNT(a.id) AS count
                   FROM sources s
                   LEFT JOIN articles a ON a.source_id = s.id AND NOT a.is_duplicate
                   WHERE s.active = TRUE
                   GROUP BY s.name, s.slug
                   ORDER BY count DESC"""
            )
            source_counts = [
                {"source": r["source"], "slug": r["slug"], "count": r["count"]}
                for r in cur.fetchall()
            ]
            cur.execute(
                """SELECT DATE(created_at) AS day, COUNT(*) AS count
                   FROM articles
                   WHERE NOT is_duplicate
                     AND created_at >= NOW() - INTERVAL '10 days'
                   GROUP BY DATE(created_at)
                   ORDER BY day"""
            )
            daily_counts = [
                {"day": r["day"].isoformat() if hasattr(r["day"], "isoformat") else str(r["day"]), "count": r["count"]}
                for r in cur.fetchall()
            ]
            return {"sources": source_counts, "daily": daily_counts}


def _article_to_dict(row):
    result = {
        "id": str(row["id"]),
        "source": row.get("source_name", row.get("source", "Unknown")),
        "title": row["title"],
        "url": row["url"],
        "author": row.get("author", ""),
        "content": row.get("content", ""),
        "date": row["published_date"].strftime("%B %d, %Y")
        if row.get("published_date")
        else "",
    }
    if row.get("ai_summary"):
        result["summary"] = row["ai_summary"]
    elif row.get("summary"):
        result["summary"] = row["summary"]
    return result


# =============================================================================
# Data Access - JSON Fallback
# =============================================================================
def get_articles_json(limit=100, offset=0, source=None, search=None):
    articles = _load_json_articles()

    if source:
        articles = [
            a
            for a in articles
            if a.get("source", "").lower().replace(" ", "") == source.lower()
        ]

    if search:
        search_lower = search.lower()
        articles = [
            a
            for a in articles
            if search_lower in a.get("title", "").lower()
            or search_lower in a.get("content", "").lower()
        ]

    return articles[offset : offset + limit]


def get_sources_json():
    articles = _load_json_articles()
    sources = sorted(set(a.get("source", "Unknown") for a in articles))
    return [{"name": s, "slug": s.lower().replace(" ", "")} for s in sources]


def get_stats_json():
    articles = _load_json_articles()
    sources_list = sorted(set(a.get("source", "Unknown") for a in articles))
    return {
        "total_articles": len(articles),
        "total_sources": len(sources_list),
        "last_updated": datetime.now().isoformat(),
    }


def get_chart_data_json():
    articles = _load_json_articles()
    source_counts = []
    for src in sorted(set(a.get("source", "Unknown") for a in articles)):
        count = len([a for a in articles if a.get("source") == src])
        source_counts.append({"source": src, "slug": src.lower().replace(" ", ""), "count": count})
    return {"sources": source_counts, "daily": []}


JUNK_TITLE_PATTERNS = [
    "latest cyber security",
    "latest security news",
    "latest tech news",
    "latest cybersecurity",
    "cybersecurity news",
    "security news",
    "tech news",
    "| cybernews",
    "| theregister",
    "| the register",
    "| network world",
    "| hacker news",
]


def _is_junk_article(article):
    title = (article.get("title") or "").strip().lower()
    url = (article.get("url") or "").strip()
    content = (article.get("content") or "").strip()
    if len(title) < 15:
        return True
    if len(content) < 50:
        return True
    if not url or url.endswith("/") and len(url.split("/")) <= 4:
        pattern = url.rstrip("/").split("/")
        if len(pattern) <= 4:
            for p in JUNK_TITLE_PATTERNS:
                if p in title:
                    return True
    return False


def _load_json_articles():
    articles = []

    scraped_path = Path(DATA_DIR)
    if scraped_path.exists():
        all_articles = []
        for json_file in sorted(
            scraped_path.glob("*_articles_*.json"), key=os.path.getmtime, reverse=True
        ):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        all_articles.extend(data)
                    elif isinstance(data, dict) and "articles" in data:
                        all_articles.extend(data["articles"])
            except (json.JSONDecodeError, IOError):
                continue

        seen = set()
        for a in all_articles:
            if _is_junk_article(a):
                continue
            key = (a.get("title", ""), a.get("url", ""))
            if key not in seen:
                seen.add(key)
                articles.append(a)

        if articles:
            return articles

    combined_dir = Path(PROJECT_ROOT) / "data" / "combined"
    if combined_dir.exists():
        json_files = list(combined_dir.glob("combined_articles_*.json"))
        if json_files:
            latest = max(json_files, key=os.path.getmtime)
            try:
                with open(latest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
                    elif isinstance(data, dict) and "articles" in data:
                        return data["articles"]
            except (json.JSONDecodeError, IOError):
                pass

    summarized_dir = Path(PROJECT_ROOT) / "data" / "summarized"
    if summarized_dir.exists():
        json_files = list(summarized_dir.glob("summarized_articles_*.json"))
        if json_files:
            latest = max(json_files, key=os.path.getmtime)
            try:
                with open(latest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
                    elif isinstance(data, dict) and "articles" in data:
                        return data["articles"]
            except (json.JSONDecodeError, IOError):
                pass

    return articles


# =============================================================================
# Unified API
# =============================================================================
def get_articles(limit=100, offset=0, source=None, search=None):
    if source:
        cache_key = f"articles:{source}:{offset}:{limit}"
    elif search:
        cache_key = f"search:{search}:{offset}:{limit}"
    else:
        cache_key = f"articles:all:{offset}:{limit}"

    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    if DB_AVAILABLE:
        articles = get_articles_db(
            limit=limit, offset=offset, source=source, search=search
        )
    else:
        articles = get_articles_json(
            limit=limit, offset=offset, source=source, search=search
        )

    cache_set(cache_key, articles, ttl=300)
    return articles


def get_sources():
    if DB_AVAILABLE:
        return get_sources_db()
    return get_sources_json()


def get_stats():
    cached = cache_get("stats")
    if cached is not None:
        return cached

    if DB_AVAILABLE:
        stats = get_stats_db()
    else:
        stats = get_stats_json()

    cache_set("stats", stats, ttl=60)
    return stats


def get_chart_data():
    cached = cache_get("chart_data")
    if cached is not None:
        return cached

    if DB_AVAILABLE:
        data = get_chart_data_db()
    else:
        data = get_chart_data_json()

    cache_set("chart_data", data, ttl=300)
    return data


# =============================================================================
# Initialize
# =============================================================================
check_db_available()
check_redis_available()

if DB_AVAILABLE:
    print("[db] Connected to PostgreSQL")
else:
    print("[db] PostgreSQL unavailable, using JSON fallback")

if REDIS_AVAILABLE:
    print("[db] Connected to Redis cache")
else:
    print("[db] Redis unavailable, caching disabled")
