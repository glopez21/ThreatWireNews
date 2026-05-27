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

from flask import Flask, render_template_string, jsonify, request, send_from_directory

import json as json_module

from db import get_articles, get_sources, get_stats, get_chart_data, get_cache, DB_AVAILABLE, REDIS_AVAILABLE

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


SEVERITY_RULES = [
    (["ransomware", "ransom", "lockbit", "blackcat", "alphv"], "critical", "#ff0040"),
    (["zero-day", "0day", "zero day", "0-day", "actively exploited"], "critical", "#ff0040"),
    (["cve-", "vulnerability", "exploit", "patch"], "high", "#ff6600"),
    (["data breach", "data leak", "credential", "stolen data", "leak"], "high", "#ff6600"),
    (["malware", "trojan", "backdoor", "botnet", "rootkit"], "medium", "#ffee00"),
    (["phishing", "scam", "social engineering"], "medium", "#ffee00"),
    (["ddos", "outage", "disruption"], "low", "#00e676"),
]

def _tag_severity(title, content=""):
    text = (title + " " + content).lower()
    for keywords, level, color in SEVERITY_RULES:
        for kw in keywords:
            if kw in text:
                return {"level": level, "color": color}
    return None


app = Flask(__name__, static_folder="static", static_url_path="")


@app.route("/favicon.svg")
def favicon():
    return send_from_directory("static", "favicon.svg", mimetype="image/svg+xml")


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
        border-bottom: 1px solid rgba(0,230,118,0.15);
        position: sticky;
        top: 0;
        z-index: 100;
        backdrop-filter: blur(10px);
    }
    .nav-brand { display: flex; align-items: center; gap: 10px; }
    .nav-icon { font-size: 1.5em; }
    .nav-title {
        color: #00e676;
        font-size: 1.3em;
        font-weight: bold;
        text-shadow: 0 0 20px rgba(0,230,118,0.3);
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
    .nav-link:hover { color: #fff; background: rgba(0,230,118,0.1); }
    .nav-link.active { color: #00e676; background: rgba(0,230,118,0.15); }

    /* Section Title */
    .section-title {
        color: #00e676;
        font-size: 1.4em;
        margin-bottom: 20px;
        padding-bottom: 10px;
        border-bottom: 1px solid rgba(0,230,118,0.3);
    }

    /* Source Tag */
    .card-source, .hero-source, .tag-source {
        display: inline-block;
        background: rgba(0,230,118,0.2);
        color: #00e676;
        padding: 4px 12px;
        border-radius: 15px;
        font-size: 0.7em;
        font-weight: bold;
    }
    .hero-source {
        background: linear-gradient(135deg, #00e676, #00c853);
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
        border: 1px solid rgba(0,230,118,0.3);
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
    .modal-close:hover { color: #fff; border-color: rgba(0,230,118,0.5); }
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
        background: linear-gradient(135deg, #00e676, #00c853);
        color: #0a0a15;
    }
    .btn-primary:hover { opacity: 0.85; }
    .btn-secondary {
        background: rgba(255,255,255,0.08);
        color: #ccc;
        border: 1px solid rgba(255,255,255,0.15);
    }
    .btn-secondary:hover { border-color: rgba(0,230,118,0.4); color: #fff; }

    .severity-badge { display: inline-block; vertical-align: middle; }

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
    <meta http-equiv="refresh" content="3600">
    <title>ThreatWire News</title>
    <link rel="icon" type="image/svg+xml" href="/favicon.svg">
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
            border: 1px solid rgba(0,230,118,0.15);
        }
        h1 {
            color: #00e676;
            font-size: 2.2em;
            margin-bottom: 8px;
            text-shadow: 0 0 30px rgba(0,230,118,0.4);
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
            background: linear-gradient(135deg, rgba(0,230,118,0.08) 0%, rgba(0,100,60,0.08) 100%);
            padding: 12px 24px;
            border-radius: 10px;
            border: 1px solid rgba(0,230,118,0.25);
            text-align: center;
            min-width: 100px;
        }
        .stat-value { color: #00e676; font-size: 1.6em; font-weight: bold; }
        .stat-label { color: #aaa; font-size: 0.7em; text-transform: uppercase; letter-spacing: 1px; }

        /* Featured */
        .featured-section { margin-bottom: 50px; }
        .hero-card {
            background: linear-gradient(135deg, rgba(0,60,40,0.4) 0%, rgba(20,20,40,0.6) 100%);
            border-radius: 20px;
            padding: 35px;
            border: 2px solid rgba(0,230,118,0.4);
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 30px;
            transition: all 0.3s;
            cursor: pointer;
        }
        .hero-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 20px 60px rgba(0,230,118,0.15);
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
            color: #00e676;
            text-decoration: none;
            font-weight: bold;
            margin-top: 20px;
            transition: all 0.3s;
        }
        .hero-link:hover { color: #fff; text-shadow: 0 0 15px rgba(0,230,118,0.8); }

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
            border-color: rgba(0,230,118,0.4);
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

        /* Chart Section */
        .chart-section {
            margin: 30px 0 40px;
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 25px;
        }
        .chart-card {
            background: rgba(255,255,255,0.03);
            border-radius: 15px;
            border: 1px solid rgba(255,255,255,0.08);
            padding: 20px;
        }
        .chart-title {
            color: #ffee00;
            font-size: 1em;
            margin-bottom: 15px;
            padding-bottom: 8px;
            border-bottom: 1px solid rgba(255,238,0,0.2);
        }
        .bar-chart { display: flex; flex-direction: column; gap: 8px; }
        .bar-row {
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .bar-label {
            min-width: 110px;
            font-size: 0.8em;
            color: #aaa;
            text-align: right;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }
        .bar-track {
            flex: 1;
            background: rgba(255,255,255,0.05);
            border-radius: 4px;
            height: 18px;
            overflow: hidden;
        }
        .bar-fill {
            height: 100%;
            border-radius: 4px;
            background: linear-gradient(90deg, #ffee00, #ff3333);
            transition: width 0.6s ease;
            min-width: 2px;
        }
        .bar-count {
            font-size: 0.8em;
            color: #ffee00;
            min-width: 30px;
        }
        .line-chart-container { position: relative; }
        .line-chart-svg { width: 100%; height: 180px; }
        .line-chart-svg text { fill: #888; font-size: 10px; }
        .line-chart-svg .grid-line { stroke: rgba(255,255,255,0.06); stroke-width: 1; }
        .line-chart-svg .area-fill { fill: url(#areaGradient); }
        .line-chart-svg .line-path { fill: none; stroke: #ffee00; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }
        .line-chart-svg .data-dot { fill: #ffee00; stroke: #1a1a2e; stroke-width: 2; }
        .line-chart-svg .data-dot:hover { r: 5; fill: #ff3333; }
        .line-chart-svg .val-label { fill: #ffee00; font-size: 9px; font-weight: bold; }
        @media (max-width: 700px) {
            .chart-section { grid-template-columns: 1fr; }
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
        <div class="scrape-status" style="text-align:center;margin-top:12px;font-size:0.8em;color:#888;">
            {% if scrape_last %}<span>Last scraped: {{ scrape_last }}</span>{% endif %}
            {% if scrape_next %}<span style="margin-left:20px;">Next scrape: {{ scrape_next }}</span>{% endif %}
        </div>

        {% if articles %}
        <section class="chart-section">
            <div class="chart-card">
                <h3 class="chart-title">Articles by Source</h3>
                <div class="bar-chart">
                    {% for item in chart_sources %}
                    <div class="bar-row">
                        <span class="bar-label">{{ item.source }}</span>
                        <div class="bar-track"><div class="bar-fill" style="width:{{ item.pct }}%"></div></div>
                        <span class="bar-count">{{ item.count }}</span>
                    </div>
                    {% endfor %}
                </div>
            </div>
            <div class="chart-card">
                <h3 class="chart-title">Last 10 Days Activity</h3>
                <div class="line-chart-container">
                    <svg class="line-chart-svg" viewBox="0 0 500 180" preserveAspectRatio="xMidYMid meet">
                        <defs>
                            <linearGradient id="areaGradient" x1="0%" y1="0%" x2="0%" y2="100%">
                                <stop offset="0%" style="stop-color:#ffee00;stop-opacity:0.3"/>
                                <stop offset="100%" style="stop-color:#ffee00;stop-opacity:0.02"/>
                            </linearGradient>
                        </defs>
                        {% for i in range(1, 5) %}
                        <line class="grid-line" x1="40" y1="{{ 10 + (i - 1) * 38 }}" x2="490" y2="{{ 10 + (i - 1) * 38 }}" />
                        {% endfor %}
                        <polyline class="area-fill" points="{{ chart_daily_svg_area }}" />
                        <polyline class="line-path" points="{{ chart_daily_svg_line }}" />
                        {% for pt in chart_daily_points %}
                        <circle class="data-dot" cx="{{ pt.x }}" cy="{{ pt.y }}" r="3.5" />
                        <text class="val-label" x="{{ pt.x }}" y="{{ pt.y - 8 }}" text-anchor="middle">{{ pt.count }}</text>
                        <text x="{{ pt.x }}" y="172" text-anchor="middle" font-size="9">{{ pt.label }}</text>
                        {% endfor %}
                    </svg>
                </div>
            </div>
        </section>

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
                    {% if card.severity %}<span class="severity-badge" style="background:{{ card.severity.color }};color:#000;font-size:0.65em;padding:2px 8px;border-radius:10px;font-weight:bold;margin-left:8px;">{{ card.severity.level }}</span>{% endif %}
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
    <meta http-equiv="refresh" content="3600">
    <title>ThreatWire News - Articles</title>
    <link rel="icon" type="image/svg+xml" href="/favicon.svg">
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
            color: #00e676;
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
        .filter-btn:hover { border-color: rgba(0,230,118,0.4); color: #fff; }
        .filter-btn.active {
            background: rgba(0,230,118,0.2);
            border-color: rgba(0,230,118,0.5);
            color: #00e676;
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
        .search-box:focus { outline: none; border-color: rgba(0,230,118,0.5); }
        .search-btn {
            padding: 10px 20px;
            border-radius: 10px;
            border: 1px solid rgba(0,230,118,0.4);
            background: rgba(0,230,118,0.15);
            color: #00e676;
            font-size: 0.9em;
            font-weight: bold;
            cursor: pointer;
            transition: all 0.2s;
        }
        .search-btn:hover { background: rgba(0,230,118,0.25); }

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
            border-color: rgba(0,230,118,0.3);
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
        .pagination a:hover { background: rgba(0,230,118,0.1); color: #00e676; }
        .pagination .current {
            background: rgba(0,230,118,0.2);
            color: #00e676;
            border: 1px solid rgba(0,230,118,0.4);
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
            <button class="search-btn" onclick="doSearch()">Search</button>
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
                    {% if article.severity %}<span class="severity-badge" style="background:{{ article.severity.color }};color:#000;font-size:0.55em;padding:1px 6px;border-radius:8px;font-weight:bold;margin-top:2px;">{{ article.severity.level }}</span>{% endif %}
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
    function doSearch() {
        var q = document.getElementById('search-input').value.trim();
        window.location.href = '/articles' + (q ? '?q=' + encodeURIComponent(q) : '');
    }
    document.getElementById('search-input').addEventListener('keydown', function(e) {
        if (e.key === 'Enter') { doSearch(); }
    });
    var articleItems = document.querySelectorAll('.article-item');
    var currentIdx = -1;
    document.addEventListener('keydown', function(e) {
        if (e.target.tagName === 'INPUT') return;
        if (e.key === 'ArrowDown' || e.key === 'j') {
            e.preventDefault();
            currentIdx = Math.min(currentIdx + 1, articleItems.length - 1);
            articleItems[currentIdx].scrollIntoView({behavior:'smooth',block:'center'});
            articleItems[currentIdx].style.borderColor = 'rgba(255,238,0,0.6)';
            if (currentIdx > 0) articleItems[currentIdx-1].style.borderColor = '';
        } else if (e.key === 'ArrowUp' || e.key === 'k') {
            e.preventDefault();
            currentIdx = Math.max(currentIdx - 1, 0);
            articleItems[currentIdx].scrollIntoView({behavior:'smooth',block:'center'});
            articleItems[currentIdx].style.borderColor = 'rgba(255,238,0,0.6)';
            if (currentIdx < articleItems.length - 1) articleItems[currentIdx+1].style.borderColor = '';
        } else if (e.key === 'Enter' && currentIdx >= 0) {
            articleItems[currentIdx].click();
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
        source_cards.append({"name": source, "article": top, "count": len(source_arts), "severity": _tag_severity(top.get("title", ""), top.get("content", ""))})
    articles = all_articles[:50]
    last_updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    scrape_status = {"last_scrape": None, "next_scrape": None}
    try:
        import json as j
        cache = get_cache()
        if cache:
            ls = cache.get("scrape:last_run")
            ns = cache.get("scrape:next_run")
            if ls:
                scrape_status["last_scrape"] = ls.decode() if isinstance(ls, bytes) else ls
            if ns:
                scrape_status["next_scrape"] = ns.decode() if isinstance(ns, bytes) else ns
    except Exception:
        pass

    chart_data = get_chart_data()
    max_source = max((s["count"] for s in chart_data["sources"]), default=1) or 1
    chart_sources = [
        {"source": s["source"], "count": s["count"], "pct": round(s["count"] / max_source * 100)}
        for s in chart_data["sources"]
    ]
    max_daily = max((d["count"] for d in chart_data["daily"]), default=1) or 1
    chart_daily = [
        {"label": d["day"][5:], "count": d["count"], "pct": round(d["count"] / max_daily * 100)}
        for d in chart_data["daily"]
    ]
    if not chart_daily:
        chart_daily = [{"label": "N/A", "count": 0, "pct": 0}]

    svg_left = 40
    svg_right = 490
    svg_top = 14
    svg_bottom = 156
    chart_w = svg_right - svg_left
    chart_h = svg_bottom - svg_top
    n = len(chart_daily) if chart_daily else 1
    step = chart_w / max(n - 1, 1)
    chart_daily_points = []
    for i, d in enumerate(chart_daily):
        x = svg_left + i * step if n > 1 else (svg_left + svg_right) / 2
        y = svg_bottom - (int(d["count"]) / max_daily * chart_h) if max_daily > 0 else svg_bottom
        chart_daily_points.append({"x": round(x, 1), "y": round(y, 1), "count": d["count"], "label": d["label"]})
    line_points = " ".join(f"{pt['x']},{pt['y']}" for pt in chart_daily_points)
    area_points = f"{svg_left},{svg_bottom} {line_points} {svg_right},{svg_bottom}" if n > 1 else line_points
    chart_daily_svg_line = line_points
    chart_daily_svg_area = area_points

    return render_template_string(
        INDEX_TEMPLATE,
        articles=articles,
        source_cards=source_cards,
        total_articles=len(all_articles),
        total_sources=len(sources),
        last_updated=last_updated,
        chart_sources=chart_sources,
        chart_daily=chart_daily,
        chart_daily_points=chart_daily_points,
        chart_daily_svg_line=chart_daily_svg_line,
        chart_daily_svg_area=chart_daily_svg_area,
        scrape_last=scrape_status.get("last_scrape", ""),
        scrape_next=scrape_status.get("next_scrape", ""),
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
    for a in articles:
        a["severity"] = _tag_severity(a.get("title", ""), a.get("content", ""))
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


@app.route("/api/chart-data")
def api_chart_data():
    return jsonify(get_chart_data())


@app.route("/api/search")
def api_search():
    query = request.args.get("q", "")
    if not query:
        return jsonify({"error": "Parameter 'q' is required"}), 400
    articles = get_articles(limit=50, search=query)
    return jsonify({"query": query, "count": len(articles), "results": articles})


@app.route("/api/rss")
def api_rss():
    from datetime import datetime as dt
    articles = get_articles(limit=50)
    items = []
    for a in articles:
        items.append(f"""<item>
      <title>{html.escape(a.get('title',''))}</title>
      <link>{html.escape(a.get('url',''))}</link>
      <description>{html.escape((a.get('content','') or '')[:300])}</description>
      <pubDate>{html.escape(a.get('date',''))}</pubDate>
      <category>{html.escape(a.get('source',''))}</category>
    </item>""")
    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>ThreatWire News</title>
    <link>http://localhost:8000/</link>
    <description>Cybersecurity Intelligence Feed</description>
    <language>en</language>
    <lastBuildDate>{dt.utcnow().strftime('%a, %d %b %Y %H:%M:%S GMT')}</lastBuildDate>
    {''.join(items)}
  </channel>
</rss>"""
    return rss, 200, {"Content-Type": "application/xml; charset=utf-8"}


@app.route("/api/scrape-status")
def api_scrape_status():
    from db import get_cache
    cache = get_cache()
    status = {"last_scrape": None, "next_scrape": None, "sources": {}}
    try:
        if cache:
            last_scrape = cache.get("scrape:last_run")
            next_scrape = cache.get("scrape:next_run")
            if last_scrape:
                status["last_scrape"] = last_scrape.decode() if isinstance(last_scrape, bytes) else last_scrape
            if next_scrape:
                status["next_scrape"] = next_scrape.decode() if isinstance(next_scrape, bytes) else next_scrape
            source_errors = cache.get("scrape:source_errors")
            if source_errors:
                import json as j
                data = j.loads(source_errors.decode() if isinstance(source_errors, bytes) else source_errors)
                status["sources"] = data
    except Exception:
        pass
    return jsonify(status)


@app.route("/api/webhook-config")
def api_webhook_config():
    url = os.environ.get("WEBHOOK_URL", "")
    return jsonify({
        "webhook_url": bool(url),
        "critical_keywords_count": len(["ransomware", "zero-day", "0day", "actively exploited", "data breach", "critical vulnerability", "cve-"]),
    })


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
