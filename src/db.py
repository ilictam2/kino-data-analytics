"""SQLite-Schema und Schreibfunktionen."""
import sqlite3
from . import config

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS cinemas (
    cinema_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    address   TEXT NOT NULL,
    UNIQUE (name, address)
);

-- Eine Zeile = eine erfasste Vorstellung in einem Programm-Snapshot
CREATE TABLE IF NOT EXISTS screenings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scrape_date TEXT NOT NULL,      -- Erhebungsdatum (Snapshot)
    show_date   TEXT NOT NULL,      -- Tag der Vorstellung
    source      TEXT NOT NULL,
    cinema_id   INTEGER NOT NULL REFERENCES cinemas(cinema_id),
    film_title  TEXT NOT NULL,
    year_hint   INTEGER,
    original_title TEXT,
    movie_url   TEXT,
    start_time  TEXT,               -- Beginn der Vorstellung (ISO)
    language    TEXT,
    video_format TEXT,
    is_3d       INTEGER NOT NULL DEFAULT 0,
    is_4dx      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_screenings_dates ON screenings (scrape_date, show_date);

CREATE TABLE IF NOT EXISTS movies (
    tmdb_id           INTEGER PRIMARY KEY,
    title             TEXT,
    original_title    TEXT,
    release_date      TEXT,
    genres            TEXT,
    vote_average      REAL,
    vote_count        INTEGER,
    popularity        REAL,
    runtime           INTEGER,
    original_language TEXT,
    fetched_at        TEXT NOT NULL
);

-- Zuordnung Kinotitel -> TMDb (inkl. Qualität, für die Integrations-Doku)
CREATE TABLE IF NOT EXISTS film_map (
    film_title  TEXT PRIMARY KEY,
    tmdb_id     INTEGER REFERENCES movies(tmdb_id),
    match_score REAL,
    status      TEXT NOT NULL,      -- matched | unmatched
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at        TEXT NOT NULL,
    pages_ok          INTEGER,
    pages_failed      INTEGER,
    screenings_saved  INTEGER,
    titles_matched    INTEGER,
    titles_unmatched  INTEGER
);

-- Vorstellungen pro Film/Kino/Tag je Snapshot
CREATE VIEW IF NOT EXISTS v_film_counts AS
SELECT s.scrape_date, s.show_date, c.name AS cinema, s.film_title,
       f.tmdb_id, COUNT(*) AS n_screenings
FROM screenings s
JOIN cinemas c ON c.cinema_id = s.cinema_id
LEFT JOIN film_map f ON f.film_title = s.film_title
GROUP BY s.scrape_date, s.show_date, c.name, s.film_title, f.tmdb_id;

-- Analysebasis: Vorstellungen + Filmmerkmale
CREATE VIEW IF NOT EXISTS v_dataset AS
SELECT v.*, m.title AS tmdb_title, m.release_date, m.genres, m.vote_average,
       m.vote_count, m.popularity, m.runtime, m.original_language
FROM v_film_counts v
LEFT JOIN movies m ON m.tmdb_id = v.tmdb_id;
"""


def connect(path=None):
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn):
    """Spalten nachrüsten, falls die DB mit einer älteren Version angelegt wurde."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(screenings)")}
    for col, typ in (("original_title", "TEXT"), ("movie_url", "TEXT"), ("start_time", "TEXT"),
                     ("video_format", "TEXT"), ("language", "TEXT"),
                     ("is_3d", "INTEGER NOT NULL DEFAULT 0"), ("is_4dx", "INTEGER NOT NULL DEFAULT 0")):
        if col not in have:
            conn.execute(f"ALTER TABLE screenings ADD COLUMN {col} {typ}")
    conn.commit()


def _cinema_id(conn, name, address):
    conn.execute("INSERT OR IGNORE INTO cinemas (name, address) VALUES (?, ?)", (name, address))
    return conn.execute(
        "SELECT cinema_id FROM cinemas WHERE name = ? AND address = ?", (name, address)
    ).fetchone()[0]


def replace_screenings(conn, scrape_date, show_date, source, screenings):
    """Idempotent: erneutes Ausführen am selben Tag erzeugt keine Dubletten."""
    conn.execute(
        "DELETE FROM screenings WHERE scrape_date = ? AND show_date = ? AND source = ?",
        (scrape_date, show_date, source),
    )
    for s in screenings:
        cid = _cinema_id(conn, s.cinema, s.address)
        conn.execute(
            """INSERT INTO screenings (scrape_date, show_date, source, cinema_id, film_title,
               year_hint, original_title, movie_url, start_time, language, video_format,
               is_3d, is_4dx)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (scrape_date, show_date, source, cid, s.film_title, s.year_hint,
             s.original_title, s.movie_url, s.start_time, s.language, s.video_format,
             int(s.is_3d), int(s.is_4dx)),
        )
    conn.commit()
    return len(screenings)


def upsert_movie(conn, d, fetched_at):
    conn.execute(
        """INSERT INTO movies (tmdb_id, title, original_title, release_date, genres,
           vote_average, vote_count, popularity, runtime, original_language, fetched_at)
           VALUES (:tmdb_id,:title,:original_title,:release_date,:genres,:vote_average,
                   :vote_count,:popularity,:runtime,:original_language,:fetched_at)
           ON CONFLICT(tmdb_id) DO UPDATE SET
             title=excluded.title, original_title=excluded.original_title,
             release_date=excluded.release_date, genres=excluded.genres,
             vote_average=excluded.vote_average, vote_count=excluded.vote_count,
             popularity=excluded.popularity, runtime=excluded.runtime,
             original_language=excluded.original_language, fetched_at=excluded.fetched_at""",
        {**d, "fetched_at": fetched_at},
    )


def set_film_map(conn, film_title, tmdb_id, score, status, updated_at):
    conn.execute(
        """INSERT INTO film_map (film_title, tmdb_id, match_score, status, updated_at)
           VALUES (?,?,?,?,?)
           ON CONFLICT(film_title) DO UPDATE SET tmdb_id=excluded.tmdb_id,
             match_score=excluded.match_score, status=excluded.status,
             updated_at=excluded.updated_at""",
        (film_title, tmdb_id, score, status, updated_at),
    )
