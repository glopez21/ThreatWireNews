-- =============================================================================
-- ThreatWire News - PostgreSQL Schema
-- =============================================================================

-- Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";      -- Trigram similarity for fuzzy search
CREATE EXTENSION IF NOT EXISTS "unaccent";      -- Accent-insensitive search

-- =============================================================================
-- SOURCES - News sources to scrape
-- =============================================================================
CREATE TABLE IF NOT EXISTS sources (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name            VARCHAR(255) NOT NULL UNIQUE,
    slug            VARCHAR(100) NOT NULL UNIQUE,
    base_url        VARCHAR(500) NOT NULL,
    scraper_class   VARCHAR(255) NOT NULL,
    active          BOOLEAN DEFAULT TRUE,
    scrape_interval INTEGER DEFAULT 3600,        -- seconds between scrapes
    max_articles    INTEGER DEFAULT 20,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- =============================================================================
-- SCRAPE RUNS - Track each scraping execution
-- =============================================================================
CREATE TABLE IF NOT EXISTS scrape_runs (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_id       UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    status          VARCHAR(20) NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'completed', 'failed', 'partial')),
    articles_found  INTEGER DEFAULT 0,
    articles_new    INTEGER DEFAULT 0,
    error_message   TEXT,
    started_at      TIMESTAMPTZ DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);

-- =============================================================================
-- ARTICLES - Core article data
-- =============================================================================
CREATE TABLE IF NOT EXISTS articles (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_id       UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    run_id          UUID REFERENCES scrape_runs(id) ON DELETE SET NULL,
    title           VARCHAR(1000) NOT NULL,
    url             VARCHAR(2000) NOT NULL,
    author          VARCHAR(500),
    content         TEXT NOT NULL,
    summary         TEXT,
    published_date  DATE,
    metadata        JSONB DEFAULT '{}',           -- flexible: tags, categories, severity, etc.
    is_duplicate    BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW(),

    -- Full-text search vector
    search_vector   TSVECTOR GENERATED ALWAYS AS (
                        setweight(to_tsvector('english', COALESCE(title, '')), 'A') ||
                        setweight(to_tsvector('english', COALESCE(author, '')), 'B') ||
                        setweight(to_tsvector('english', COALESCE(content, '')), 'C')
                    ) STORED,

    -- Prevent duplicate articles from same source
    UNIQUE(source_id, url)
);

-- =============================================================================
-- SUMMARIES - AI-generated summaries with model tracking
-- =============================================================================
CREATE TABLE IF NOT EXISTS summaries (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    article_id      UUID NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    model           VARCHAR(255) NOT NULL DEFAULT 'facebook/bart-large-cnn',
    summary_text    TEXT NOT NULL,
    max_length      INTEGER DEFAULT 150,
    min_length      INTEGER DEFAULT 50,
    created_at      TIMESTAMPTZ DEFAULT NOW(),

    UNIQUE(article_id, model)
);

-- =============================================================================
-- INDEXES
-- =============================================================================

CREATE TABLE IF NOT EXISTS scrape_runs (
    id SERIAL PRIMARY KEY,
    started_at TIMESTAMP NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'running',
    sources_run TEXT[],
    articles_found INTEGER DEFAULT 0,
    articles_stored INTEGER DEFAULT 0,
    error_message TEXT
);

-- Articles
CREATE INDEX IF NOT EXISTS idx_articles_source       ON articles(source_id);
CREATE INDEX IF NOT EXISTS idx_articles_published     ON articles(published_date DESC);
CREATE INDEX IF NOT EXISTS idx_articles_created       ON articles(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_search        ON articles USING GIN(search_vector);
CREATE INDEX IF NOT EXISTS idx_articles_not_duplicate ON articles(source_id) WHERE NOT is_duplicate;
CREATE INDEX IF NOT EXISTS idx_articles_metadata      ON articles USING GIN(metadata);

-- Sources
CREATE INDEX IF NOT EXISTS idx_sources_active         ON sources(active) WHERE active = TRUE;
CREATE INDEX IF NOT EXISTS idx_sources_slug            ON sources(slug);

-- Scrape runs
CREATE INDEX IF NOT EXISTS idx_runs_source_date       ON scrape_runs(source_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status            ON scrape_runs(status);

-- Summaries
CREATE INDEX IF NOT EXISTS idx_summaries_article      ON summaries(article_id);

-- =============================================================================
-- VIEWS - Common queries
-- =============================================================================

-- Latest articles with source info
CREATE OR REPLACE VIEW latest_articles AS
SELECT
    a.id, a.title, a.url, a.author, a.content, a.summary,
    a.published_date, a.created_at, a.metadata,
    s.name AS source_name, s.slug AS source_slug,
    sm.summary_text AS ai_summary, sm.model AS summary_model
FROM articles a
JOIN sources s ON a.source_id = s.id
LEFT JOIN summaries sm ON a.id = sm.article_id
WHERE NOT a.is_duplicate
ORDER BY a.published_date DESC NULLS LAST, a.created_at DESC;

-- Article counts by source
CREATE OR REPLACE VIEW source_stats AS
SELECT
    s.id, s.name, s.slug, s.active,
    COUNT(a.id) AS total_articles,
    COUNT(a.id) FILTER (WHERE a.published_date >= NOW() - INTERVAL '7 days') AS last_7_days,
    MAX(a.created_at) AS last_scraped
FROM sources s
LEFT JOIN articles a ON s.id = a.source_id AND NOT a.is_duplicate
GROUP BY s.id, s.name, s.slug, s.active;

-- =============================================================================
-- SEED DATA - Insert default sources
-- =============================================================================
INSERT INTO sources (name, slug, base_url, scraper_class, max_articles) VALUES
    ('The Hacker News', 'thn', 'https://thehackernews.com', 'TheHackerNewsScraper', 25),
    ('NetworkWorld', 'nww', 'https://networkworld.com', 'NetworkWorldScraper', 20),
    ('The Register', 'reg', 'https://theregister.com', 'TheRegisterScraper', 50),
    ('CyberNews', 'cn', 'https://cybernews.com', 'CyberNewsScraper', 16),
    ('GBHackers', 'gbh', 'https://gbhackers.com', 'GBHackersScraper', 20)
ON CONFLICT (slug) DO NOTHING;