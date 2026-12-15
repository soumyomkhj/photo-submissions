"""SQLite schema for photo_ops."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    normalized_title TEXT NOT NULL,
    organizer TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL DEFAULT 'competition',
    patronage TEXT NOT NULL DEFAULT '',
    patronage_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    normalized_url TEXT NOT NULL,
    source_name TEXT NOT NULL,
    deadline TEXT,
    entry_fee_amount REAL,
    entry_fee_currency TEXT NOT NULL DEFAULT '',
    is_free INTEGER,
    categories_json TEXT NOT NULL DEFAULT '[]',
    image_specs_json TEXT NOT NULL DEFAULT '{}',
    rules_summary TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT '',
    acceptance_rate TEXT NOT NULL DEFAULT '',
    prizes_awards TEXT NOT NULL DEFAULT '',
    raw_snippet TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'discovered',
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_url ON events(normalized_url);
CREATE INDEX IF NOT EXISTS idx_events_deadline ON events(deadline);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    profile TEXT NOT NULL DEFAULT '',
    rel_folder TEXT NOT NULL DEFAULT '',
    phash TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    orientation TEXT NOT NULL,
    is_monochrome INTEGER NOT NULL DEFAULT 0,
    exif_json TEXT NOT NULL DEFAULT '{}',
    tags_json TEXT NOT NULL DEFAULT '[]',
    genre TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    quality_score REAL NOT NULL DEFAULT 0.0,
    enabled INTEGER NOT NULL DEFAULT 1,
    indexed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_photos_sha256 ON photos(sha256);
CREATE INDEX IF NOT EXISTS idx_photos_phash ON photos(phash);

CREATE TABLE IF NOT EXISTS selections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    match_score REAL NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    rank INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'proposed',
    created_at TEXT NOT NULL,
    UNIQUE(event_id, photo_id, category)
);

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    category TEXT NOT NULL DEFAULT '',
    submitted_at TEXT NOT NULL,
    fee_paid REAL NOT NULL DEFAULT 0.0,
    confirmation_ref TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT 'pending',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS scrape_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    found_count INTEGER NOT NULL DEFAULT 0,
    created_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS discovered_sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    domain TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate',
    events_found INTEGER NOT NULL DEFAULT 0,
    discovered_at TEXT NOT NULL,
    last_checked_at TEXT NOT NULL DEFAULT ''
);
"""


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    # Safe migrations for existing DBs
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(events)").fetchall()}
    if "acceptance_rate" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN acceptance_rate TEXT NOT NULL DEFAULT ''")
    if "prizes_awards" not in cols:
        conn.execute("ALTER TABLE events ADD COLUMN prizes_awards TEXT NOT NULL DEFAULT ''")
    pcols = {r["name"] for r in conn.execute("PRAGMA table_info(photos)").fetchall()}
    if "profile" not in pcols:
        conn.execute("ALTER TABLE photos ADD COLUMN profile TEXT NOT NULL DEFAULT ''")
    if "rel_folder" not in pcols:
        conn.execute("ALTER TABLE photos ADD COLUMN rel_folder TEXT NOT NULL DEFAULT ''")
    if "enabled" not in pcols:
        conn.execute("ALTER TABLE photos ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
    conn.commit()
    return conn
