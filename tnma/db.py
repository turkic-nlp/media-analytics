"""SQLite database of processed articles. Holds no full text: titles, links and results only."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(
  id TEXT PRIMARY KEY, url TEXT, wayback TEXT, title TEXT, title_src TEXT,
  lang TEXT, region TEXT, source TEXT, day TEXT, day_src TEXT, scraped TEXT, words INTEGER,
  site_section TEXT, site_category TEXT,
  topic TEXT, topic_src TEXT, topic_conf REAL,
  dup_of TEXT, story TEXT, version INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS a_day ON articles(day);
CREATE INDEX IF NOT EXISTS a_story ON articles(story);
-- word stems used for stories; dropped once an article leaves the window
CREATE TABLE IF NOT EXISTS terms(id TEXT PRIMARY KEY, t BLOB);
CREATE TABLE IF NOT EXISTS mentions(id TEXT, entity TEXT, n INTEGER, PRIMARY KEY(id, entity)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS m_ent ON mentions(entity);
-- people, places, organisations ...: id = Wikidata number, type = PER, LOC, ORG, EVENT or MISC
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stories(
  id TEXT PRIMARY KEY, title TEXT, title_lang TEXT, first_day TEXT, last_day TEXT,
  articles INTEGER, originals INTEGER, sources INTEGER, regions INTEGER, languages INTEGER, topic TEXT);
CREATE TABLE IF NOT EXISTS boilerplate(source TEXT, h INTEGER, n INTEGER, PRIMARY KEY(source, h)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, name TEXT, region TEXT, lang TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INTEGER, mtime REAL);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)
    con.executescript(SCHEMA)
    return con


def get_meta(con, k, default=None):
    r = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def set_meta(con, k, v):
    con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))
