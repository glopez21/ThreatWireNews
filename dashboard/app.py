#!/usr/bin/env python3
"""
Web/API Service

Flask-based web server with REST API and web UI for cybersecurity news.
Supports PostgreSQL (Phase 2) with JSON file fallback (Phase 1).

Dependencies (install with uv):
    uv add flask psycopg2-binary redis

Usage:
    python app.py
    DATA_DIR=/path/to/data python app.py
    POSTGRES_HOST=localhost python app.py
"""

import os
import html
from datetime import datetime
from json import dumps as json_dumps

from flask import Flask, render_template_string, jsonify, request

from db import get_articles, get_sources, get_stats, DB_AVAILABLE, REDIS_AVAILABLE

try:
    import init_db
    init_db.main()
except Exception as e:
    print(f"[app] Warning: Could not run database init: {e}")


def _sanitize_for_js(articles):
    clean = []
    for a in articles:
        clean.append(
            {
                "source": a.get("source", ""),
                "title": a.get("title", "").replace("`", "'").replace("\n", " "),
                "date": a.get("date", ""),
                "author": a.get("author", ""),
                "content": a.get("content", "").replace("`", "'").replace("\n", " "),
                "summary": (a.get("summary") or "")
                .replace("`", "'")
                .replace("\n", " "),
                "url": a.get("url", ""),
            }
        )
    return clean


app = Flask(__name__)


NAV_BAR = """
<nav class="navbar">
    <div class="nav-brand">
        <span class="nav-icon">&#128225;</span>
        <span class="nav-title">ThreatWire News</span>
    </div>
    <div class="nav-links">
        <a href="/" class="nav-link{% if page == 'home' %} active{% endif %}">Dashboard</a>
        <a href="/articles" class="nav-link{% if page == 'articles' %} active{% endif %}">Articles</a>
    </div>
</nav>
"""

MODAL_JS = """
<script>
function openArticle(source, title, date, author, content, url) {
    document.getElementById('modal-source').textContent = source;
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-meta').textContent = (date || '') + ' | ' + (author || '');
    var bodyEl = document.getElementById('modal-body');
    if (content && content.length > 10) {
        bodyEl.textContent = content;
    } else if (url) {
        bodyEl.innerHTML = '<em>Loading article content...</em>';
        fetch('/api/articles?q=' + encodeURIComponent(title.substring(0, 60)))
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (data && data.length > 0 && data[0].content) {
                    bodyEl.textContent = data[0].content;
                } else {
                    bodyEl.textContent = 'Click "Read Original" to view the full article.';
                }
            })
            .catch(function() {
                bodyEl.textContent = 'Click "Read Original" to view the full article.';
            });
    } else {
        bodyEl.textContent = 'Click "Read Original" to view the full article.';
    }
    document.getElementById('modal-url').href = url;
    document.getElementById('article-modal').style.display = 'block';
    document.body.style.overflow = 'hidden';
}
function closeModal() {
    document.getElementById('article-modal').style.display = 'none';
    document.body.style.overflow = '';
}
document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') closeModal();
});
</script>
"""

COMMON_STYLES = """
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body {
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
        background: linear-gradient(135deg, #0f0f1a 0%, #1a1a2e 50%, #0d1b2a 100%);
        min-height: 100vh;
        color: #e0e0e0;
    }
    .container { max-width: 1400px; margin: 0 auto; padding: 0 20px 20px; }

    /* Navigation */
    .navbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 12px 30px;
        background: rgba(10,10,30,0.95);
        border-bottom: 1px solid rgba(0,217,255,0.15);
        position: sticky;
        top: 0;
        z-index: 100;
        backdrop-filter: blur(10px);
    }
    .nav-brand { display: flex; align-items: center; gap: 10px; }
    .nav-icon { font-size: 1.5em; }
    .nav-title {
        color: #00d9ff;
        font-size: 1.3em;
        font-weight: bold;
        text-shadow: 0 0 20px rgba(0,217,255,0.3);
    }
    .nav-links { display: flex; gap: 8px; }
    .nav-link {
        color: #aaa;
        text-decoration: none;
        padding: 8px 18px;
        border-radius: 8px;
        font-size: 0.9em;
        transition: all 0.2s;
    }
    .nav-link:hover { color: #fff; background: rgba(0,217,255,0.1); }
    .nav-link.active { color: #00d9ff; background: rgba(0,217,255,0.15); }

    /* Section Title */
    .section-title {
        color: #00d9ff;
        font-size: 1.4em;
        margin-bottom: 20px;
        padding-bottom: 10px;
        border-bottom: 1px solid rgba(0,217,255,0.3);
    }

    /* Source Tag */
    .card-source, .hero-source, .tag-source {
        display: inline-block;
        background: rgba(0,217,255,0.2);
        color: #00d9ff;
        padding: 4px 12px;
        border-radius: 15px;
        font-size: 0.7em;
        font-weight: bold;
    }
    .hero-source {
        background: linear-gradient(135deg, #00d9ff, #0088aa);
        color: #0a0a15;
        padding: 6px 16px;
        font-size: 0.75em;
        margin-bottom: 15px;
    }

    /* Modal */
    .modal-overlay {
        display: none;
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        background: rgba(0,0,0,0.8);
        z-index: 200;
        overflow-y: auto;
        padding: 40px 20px;
    }
    .modal-overlay.open { display: block; }
    .modal-content {
        max-width: 800px;
        margin: 0 auto;
        background: #1a1a2e;
        border-radius: 16px;
        border: 1px solid rgba(0,217,255,0.3);
        padding: 40px;
        position: relative;
    }
    .modal-close {
        position: absolute;
        top: 15px; right: 20px;
        background: none;
        border: 1px solid rgba(255,255,255,0.2);
        color: #aaa;
        font-size: 1.5em;
        cursor: pointer;
        border-radius: 8px;
        width: 36px; height: 36px;
        display: flex; align-items: center; justify-content: center;
        transition: all 0.2s;
    }
    .modal-close:hover { color: #fff; border-color: rgba(0,217,255,0.5); }
    .modal-source { margin-bottom: 10px; }
    .modal-title {
        color: #fff;
        font-size: 1.8em;
        line-height: 1.3;
        margin-bottom: 10px;
    }
    .modal-meta { color: #777; font-size: 0.85em; margin-bottom: 25px; }
    .modal-body {
        color: #bbb;
        font-size: 1em;
        line-height: 1.8;
        white-space: pre-wrap;
    }
    .modal-actions {
        margin-top: 30px;
        display: flex;
        gap: 12px;
    }
    .btn {
        display: inline-block;
        padding: 10px 24px;
        border-radius: 8px;
        text-decoration: none;
        font-weight: bold;
        font-size: 0.9em;
        transition: all 0.2s;
    }
    .btn-primary {
        background: linear-gradient(135deg, #00d9ff, #0088aa);
        color: #0a0a15;
    }
    .btn-primary:hover { opacity: 0.85; }
    .btn-secondary {
        background: rgba(255,255,255,0.08);
        color: #ccc;
        border: 1px solid rgba(255,255,255,0.15);
    }
    .btn-secondary:hover { border-color: rgba(0,217,255,0.4); color: #fff; }

    /* Footer */
    footer {
        text-align: center;
        margin-top: 60px;
        padding: 30px;
        color: #444;
        font-size: 0.85em;
        border-top: 1px solid rgba(255,255,255,0.05);
    }

    @media (max-width: 600px) {
        .navbar { flex-direction: column; gap: 10px; padding: 10px 15px; }
        .modal-content { padding: 20px; }
        .modal-title { font-size: 1.3em; }
    }
"""

INDEX_TEMPLATE = (
    """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ThreatWire News</title>
    <style>
        """
    + COMMON_STYLES
    + """
        body { padding-top: 0; }

        /* Hero Header */
        .hero-header {
            text-align: center;
            margin-bottom: 40px;
            padding: 30px 20px;
            background: rgba(255,255,255,0.03);
            border-radius: 20px;
            border: 1px solid rgba(0,217,255,0.15);
        }
        h1 {
            color: #00d9ff;
            font-size: 2.2em;
            margin-bottom: 8px;
            text-shadow: 0 0 30px rgba(0,217,255,0.4);
        }
        .subtitle { color: #888; font-size: 1em; }

        /* Stats Row */
        .stats-row {
            display: flex;
            justify-content: center;
            gap: 40px;
            margin-top: 35px;
            margin-bottom: 10px;
            flex-wrap: wrap;
        }
        .stat-card {
            background: linear-gradient(135deg, rgba(0,217,255,0.08) 0%, rgba(0,100,150,0.08) 100%);
            padding: 20px 40px;
            border-radius: 15px;
            border: 1px solid rgba(0,217,255,0.25);
            text-align: center;
            min-width: 140px;
        }
        .stat-value { color: #00d9ff; font-size: 2.5em; font-weight: bold; }
        .stat-label { color: #aaa; font-size: 0.85em; text-transform: uppercase; letter-spacing: 1px; }

        /* Featured */
        .featured-section { margin-bottom: 50px; }
        .hero-card {
            background: linear-gradient(135deg, rgba(0,50,80,0.4) 0%, rgba(20,20,40,0.6) 100%);
            border-radius: 20px;
            padding: 35px;
            border: 2px solid rgba(0,217,255,0.4);
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 30px;
            transition: all 0.3s;
            cursor: pointer;
        }
        .hero-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 20px 60px rgba(0,217,255,0.15);
        }
        .hero-content { display: flex; flex-direction: column; justify-content: center; }
        .hero-title { color: #ffffff; font-size: 1.8em; line-height: 1.3; margin-bottom: 15px; }
        .hero-meta { color: #777; font-size: 0.85em; margin-bottom: 20px; }
        .hero-summary {
            color: #b0b0b0;
            font-size: 1em;
            line-height: 1.7;
            padding: 20px;
            background: rgba(0,0,0,0.3);
            border-radius: 12px;
            flex-grow: 1;
        }
        .hero-link {
            display: inline-block;
            color: #00d9ff;
            text-decoration: none;
            font-weight: bold;
            margin-top: 20px;
            transition: all 0.3s;
        }
        .hero-link:hover { color: #fff; text-shadow: 0 0 15px rgba(0,217,255,0.8); }

        /* Source Cards */
        .source-section { margin-bottom: 50px; }
        .source-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(480px, 1fr));
            gap: 25px;
        }
        .source-card {
            background: rgba(255,255,255,0.04);
            border-radius: 15px;
            padding: 30px;
            border: 1px solid rgba(255,255,255,0.08);
            transition: all 0.3s;
            cursor: pointer;
        }
        .source-card:hover {
            transform: translateY(-3px);
            border-color: rgba(0,217,255,0.4);
            background: rgba(255,255,255,0.06);
        }
        .card-title { color: #fff; font-size: 1.1em; line-height: 1.4; margin-bottom: 10px; }
        .card-meta { color: #666; font-size: 0.8em; margin-bottom: 12px; }
        .card-summary { color: #999; font-size: 0.9em; line-height: 1.6; }

        /* No Data */
        .no-data { text-align: center; padding: 80px 20px; color: #666; font-size: 1.2em; }

        @media (max-width: 900px) {
            .hero-card { grid-template-columns: 1fr; }
            .stats-row { gap: 20px; }
            .stat-card { min-width: 100px; padding: 15px 25px; }
            .stat-value { font-size: 2em; }
        }
        @media (max-width: 600px) {
            h1 { font-size: 1.6em; }
            .source-grid { grid-template-columns: 1fr; }
        }
    </style>
</head>
<body>
    """
    + NAV_BAR.replace("{% if page == 'home' %} active{% endif %}", " active").replace(
        "{% if page == 'articles' %} active{% endif %}", ""
    )
    + """
    <div class="container">
        <div class="hero-header">
            <h1>ThreatWire News</h1>
            <p class="subtitle">Real-Time Cybersecurity Intelligence Dashboard</p>
            <div class="stats-row">
                <div class="stat-card">
                    <div class="stat-value">{{ total_articles }}</div>
                    <div class="stat-label">Articles</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">{{ total_sources }}</div>
                    <div class="stat-label">Sources</div>
                </div>
            </div>
        </div>

        {% if articles %}
        <section class="featured-section">
            <h2 class="section-title">Featured Article</h2>
            <div class="hero-card" onclick="openArticle('{{ articles[0].source|e }}', '{{ articles[0].title|e }}', '{{ (articles[0].date or '')|e }}', '{{ (articles[0].author or '')|e }}', '', '{{ articles[0].url|e }}')">
                <div class="hero-content">
                    <span class="hero-source">{{ articles[0].source }}</span>
                    <h3 class="hero-title">{{ articles[0].title }}</h3>
                    <p class="hero-meta">{{ articles[0].date or '' }} | {{ articles[0].author or '' }}</p>
                    <a href="{{ articles[0].url }}" target="_blank" class="hero-link" onclick="event.stopPropagation()">Read Full Article &rarr;</a>
                </div>
                <div class="hero-summary">{{ articles[0].summary or articles[0].content[:500] }}</div>
            </div>
        </section>

        <section class="source-section">
            <h2 class="section-title">Latest by Source</h2>
            <div class="source-grid">
                {% for card in source_cards %}
                <div class="source-card" onclick="openArticle('{{ card.article.source|e }}', '{{ card.article.title|e }}', '{{ (card.article.date or '')|e }}', '{{ (card.article.author or '')|e }}', '', '{{ card.article.url|e }}')">
                    <span class="tag-source">{{ card.name }}</span>
                    <h4 class="card-title">{{ card.article.title }}</h4>
                    <p class="card-meta">{{ card.article.date or '' }} | {{ card.count }} articles</p>
                    <p class="card-summary">{{ card.article.summary or card.article.content[:150] }}</p>
                </div>
                {% endfor %}
            </div>
        </section>
        {% else %}
        <div class="no-data">
            <p>No articles found. Please run the scraper pipeline first.</p>
        </div>
        {% endif %}

        <footer>
            <p>Last updated: {{ last_updated }}</p>
            <p>Pipeline: Scrape &rarr; Store &rarr; Display</p>
        </footer>
    </div>

    <div id="article-modal" class="modal-overlay" onclick="if(event.target===this)closeModal()">
        <div class="modal-content">
            <button class="modal-close" onclick="closeModal()">&times;</button>
            <span id="modal-source" class="tag-source" style="margin-bottom:10px;display:inline-block;"></span>
            <h2 id="modal-title" class="modal-title"></h2>
            <p id="modal-meta" class="modal-meta"></p>
            <div id="modal-body" class="modal-body"></div>
            <div class="modal-actions">
                <a id="modal-url" href="#" target="_blank" class="btn btn-primary">Read Original</a>
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>
        </div>
    </div>

    """
    + MODAL_JS
    + """
</body>
</html>
"""
)

ARTICLES_TEMPLATE = (
    """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ThreatWire News - Articles</title>
    <style>
        """
    + COMMON_STYLES
    + """
        body { padding-top: 0; }

        /* Page Header */
        .page-header {
            text-align: center;
            padding: 30px 20px 10px;
        }
        .page-header h1 {
            color: #00d9ff;
            font-size: 2em;
            margin-bottom: 5px;
        }
        .page-header p { color: #888; }

        /* Filter Bar */
        .filter-bar {
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 25px 0;
            flex-wrap: wrap;
        }
        .filter-btn {
            padding: 8px 18px;
            border-radius: 20px;
            border: 1px solid rgba(255,255,255,0.15);
            background: rgba(255,255,255,0.05);
            color: #aaa;
            cursor: pointer;
            font-size: 0.85em;
            transition: all 0.2s;
            text-decoration: none;
        }
        .filter-btn:hover { border-color: rgba(0,217,255,0.4); color: #fff; }
        .filter-btn.active {
            background: rgba(0,217,255,0.2);
            border-color: rgba(0,217,255,0.5);
            color: #00d9ff;
        }
        .search-box {
            flex: 1;
            min-width: 200px;
            padding: 10px 16px;
            border-radius: 10px;
            border: 1px solid rgba(255,255,255,0.15);
            background: rgba(255,255,255,0.05);
            color: #fff;
            font-size: 0.9em;
        }
        .search-box::placeholder { color: #666; }
        .search-box:focus { outline: none; border-color: rgba(0,217,255,0.5); }

        /* Article List */
        .article-list { display: flex; flex-direction: column; gap: 12px; margin-bottom: 40px; }
        .article-item {
            background: rgba(255,255,255,0.04);
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 12px;
            padding: 20px 25px;
            display: grid;
            grid-template-columns: auto 1fr auto;
            gap: 20px;
            align-items: center;
            cursor: pointer;
            transition: all 0.2s;
        }
        .article-item:hover {
            background: rgba(255,255,255,0.06);
            border-color: rgba(0,217,255,0.3);
            transform: translateX(4px);
        }
        .article-num {
            color: #444;
            font-size: 0.85em;
            font-weight: bold;
            min-width: 30px;
            text-align: right;
        }
        .article-info { min-width: 0; }
        .article-title-text {
            color: #fff;
            font-size: 1em;
            line-height: 1.4;
            margin-bottom: 4px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .article-snippet {
            color: #777;
            font-size: 0.85em;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .article-right {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 4px;
        }
        .article-date { color: #666; font-size: 0.75em; }
        .no-data { text-align: center; padding: 80px 20px; color: #666; font-size: 1.2em; }

        /* Pagination */
        .pagination {
            display: flex;
            justify-content: center;
            gap: 8px;
            margin-top: 30px;
        }
        .pagination a, .pagination span {
            padding: 8px 14px;
            border-radius: 8px;
            text-decoration: none;
            font-size: 0.9em;
        }
        .pagination a { color: #aaa; background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); }
        .pagination a:hover { background: rgba(0,217,255,0.1); color: #00d9ff; }
        .pagination .current {
            background: rgba(0,217,255,0.2);
            color: #00d9ff;
            border: 1px solid rgba(0,217,255,0.4);
        }
        .pagination .disabled { color: #444; pointer-events: none; }

        @media (max-width: 600px) {
            .article-item { grid-template-columns: 1fr; }
            .article-num { display: none; }
            .article-right { flex-direction: row; align-items: center; }
        }
    </style>
</head>
<body>
    """
    + NAV_BAR.replace(
        "{% if page == 'articles' %} active{% endif %}", " active"
    ).replace("{% if page == 'home' %} active{% endif %}", "")
    + """
    <div class="container">
        <div class="page-header">
            <h1>All Articles</h1>
            <p>{{ total }} articles from {{ sources|length }} sources</p>
        </div>

        <div class="filter-bar">
            <a href="/articles" class="filter-btn {{ 'active' if not current_source else '' }}">All</a>
            {% for src in sources %}
            <a href="/articles?source={{ src.slug }}" class="filter-btn {{ 'active' if current_source == src.slug else '' }}">{{ src.name }}</a>
            {% endfor %}
            <input type="text" class="search-box" placeholder="Search articles..." id="search-input" value="{{ search_query or '' }}">
        </div>

        {% if articles %}
        <div class="article-list">
            {% for article in articles %}
            <div class="article-item" onclick="openArticle('{{ article.source|e }}', '{{ article.title|e }}', '{{ (article.date or '')|e }}', '{{ (article.author or '')|e }}', '', '{{ article.url|e }}')">
                <div class="article-num">{{ offset + loop.index }}</div>
                <div class="article-info">
                    <div class="article-title-text">{{ article.title }}</div>
                    <div class="article-snippet">{{ article.source }} &mdash; {{ (article.content or '')[:120] }}</div>
                </div>
                <div class="article-right">
                    <span class="tag-source" style="font-size:0.65em;">{{ article.source }}</span>
                    <span class="article-date">{{ article.date or '' }}</span>
                </div>
            </div>
            {% endfor %}
        </div>

        {% if total_pages > 1 %}
        <div class="pagination">
            {% if page > 1 %}
            <a href="/articles?page={{ page - 1 }}{% if current_source %}&source={{ current_source }}{% endif %}{% if search_query %}&q={{ search_query }}{% endif %}">&larr; Prev</a>
            {% endif %}
            {% for p in range(1, total_pages + 1) %}
                {% if p == page %}
                <span class="current">{{ p }}</span>
                {% else %}
                <a href="/articles?page={{ p }}{% if current_source %}&source={{ current_source }}{% endif %}{% if search_query %}&q={{ search_query }}{% endif %}">{{ p }}</a>
                {% endif %}
            {% endfor %}
            {% if page < total_pages %}
            <a href="/articles?page={{ page + 1 }}{% if current_source %}&source={{ current_source }}{% endif %}{% if search_query %}&q={{ search_query }}{% endif %}">Next &rarr;</a>
            {% endif %}
        </div>
        {% endif %}

        {% else %}
        <div class="no-data">
            <p>No articles found{% if search_query %} matching "{{ search_query }}"{% endif %}.</p>
        </div>
        {% endif %}

        <footer>
            <p>Last updated: {{ last_updated }}</p>
            <p>Pipeline: Scrape &rarr; Store &rarr; Display</p>
        </footer>
    </div>

    <div id="article-modal" class="modal-overlay" onclick="if(event.target===this)closeModal()">
        <div class="modal-content">
            <button class="modal-close" onclick="closeModal()">&times;</button>
            <span id="modal-source" class="tag-source" style="margin-bottom:10px;display:inline-block;"></span>
            <h2 id="modal-title" class="modal-title"></h2>
            <p id="modal-meta" class="modal-meta"></p>
            <div id="modal-body" class="modal-body"></div>
            <div class="modal-actions">
                <a id="modal-url" href="#" target="_blank" class="btn btn-primary">Read Original</a>
                <button class="btn btn-secondary" onclick="closeModal()">Close</button>
            </div>
    </div>

    """
    + MODAL_JS
    + """
    <script>
    document.getElementById('search-input').addEventListener('keydown', function(e) {
        if (e.key === 'Enter') {
            var q = e.target.value.trim();
            window.location.href = '/articles' + (q ? '?q=' + encodeURIComponent(q) : '');
        }
    });
    </script>
</body>
</html>
"""
)


@app.route("/")
def index():
    from json import dumps as json_dumps

    all_articles = get_articles(limit=200)
    sources = sorted(set(a.get("source", "Unknown") for a in all_articles))
    source_cards = []
    featured = all_articles[0] if all_articles else None
    for source in sources:
        source_arts = [a for a in all_articles if a.get("source") == source]
        if not source_arts:
            continue
        top = source_arts[0]
        if featured and top.get("url") == featured.get("url") and len(source_arts) > 1:
            top = source_arts[1]
        source_cards.append({"name": source, "article": top, "count": len(source_arts)})
    articles = all_articles[:50]
    last_updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return render_template_string(
        INDEX_TEMPLATE,
        articles=articles,
        source_cards=source_cards,
        total_articles=len(all_articles),
        total_sources=len(sources),
        last_updated=last_updated,
    )


@app.route("/articles")
def articles_page():
    from json import dumps as json_dumps

    page = request.args.get("page", 1, type=int)
    per_page = 20
    source = request.args.get("source")
    search = request.args.get("q")
    offset = (page - 1) * per_page
    all_articles = get_articles(limit=1000, source=source, search=search)
    total = len(all_articles)
    articles = all_articles[offset : offset + per_page]
    sources = get_sources()
    total_pages = max(1, (total + per_page - 1) // per_page)
    last_updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return render_template_string(
        ARTICLES_TEMPLATE,
        articles=articles,
        sources=sources,
        total=total,
        page=page,
        offset=offset,
        total_pages=total_pages,
        current_source=source,
        search_query=search or "",
        last_updated=last_updated,
    )


@app.route("/api/articles")
def api_articles():
    limit = request.args.get("limit", 100, type=int)
    offset = request.args.get("offset", 0, type=int)
    source = request.args.get("source")
    search = request.args.get("q")
    articles = get_articles(limit=limit, offset=offset, source=source, search=search)
    return jsonify(articles)


@app.route("/api/sources")
def api_sources():
    return jsonify(get_sources())


@app.route("/api/stats")
def api_stats():
    return jsonify(get_stats())


@app.route("/api/search")
def api_search():
    query = request.args.get("q", "")
    if not query:
        return jsonify({"error": "Parameter 'q' is required"}), 400
    articles = get_articles(limit=50, search=query)
    return jsonify({"query": query, "count": len(articles), "results": articles})


@app.route("/health")
def health():
    status = {
        "status": "ok",
        "database": "postgresql" if DB_AVAILABLE else "json_fallback",
        "cache": "redis" if REDIS_AVAILABLE else "disabled",
    }
    return jsonify(status)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
