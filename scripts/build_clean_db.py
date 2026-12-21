"""
build_clean_db.py  –  Rohdatenbank (kino_raw.sqlite) -> bereinigte Analyse-DB (kino_clean.sqlite)

Aufruf (aus dem Repo-Hauptordner, Skript liegt in scripts/):
    python scripts/build_clean_db.py
Standardpfade:  data/raw/kino.sqlite  ->  data/clean/kino_clean.sqlite
Eigene Pfade:   python scripts/build_clean_db.py <raw.sqlite> <clean.sqlite>

Die Rohdatenbank wird nur gelesen, nie verändert. Jeder Schritt landet in der Tabelle
`cleaning_log` (Integrationsdokumentation: Zeilen vorher/nachher).
"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent            # Repo-Hauptordner (Skript liegt in scripts/)
RAW = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "raw" / "kino.sqlite"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "clean" / "kino_clean.sqlite"

# ---- Entscheidungen (im Notebook begründen!) ---------------------------------------
WINDOW_START, WINDOW_END = "2026-10-26", "2026-11-30"   # ab 01.12. Programm noch unvollständig veröffentlicht
MAIN_CINEMA_IDS = [1, 19, 21, 52]                       # blue Cinema Maxx, Cameo, Kiwi Center, Kiwi Loge
MANUAL_MATCHES = {
    "Lieblingsmenschen - Die aussergewöhnliche Freundschaft von Agnes und Amir": 1185542,
    "Mumbo Jumbo - Da Mumbo Jumbo blev kæmpestor": 1218067,
    "The Black Ball - La bola negra": 1422041,
    # Auto-Match falsch (gleichnamige Kurzfilme mit 10 Min. Laufzeit und 0 Stimmen), korrigiert anhand outnow.ch:
    "Kill Your Darlings": 1140969,      # Schweizer Animations-Kurzfilm 2023 (Thirza Ingold), statt TMDb 1451543
    "Blood Money": 1766421,             # albanischer Krimi 2026 (Enkelejd Lluca), statt TMDb 1688963
}
# TMDb-Daten der manuell gematchten Filme werden hier zwischengespeichert, damit das Skript
# auch ohne API-Key reproduzierbar läuft (Datei wird beim ersten Lauf mit Key erzeugt/ergänzt).
TMDB_CACHE = ROOT / "data" / "raw" / "tmdb_manual_cache.csv"
KEY = ["cinema_id", "film_title", "start_time"]         # eindeutige Vorstellung
# -------------------------------------------------------------------------------------

log = []


def log_step(step, description, before, after):
    log.append((step, description, int(before), int(after)))
    print(f"[{step}] {description}: {before} -> {after}")


def fetch_movies_from_tmdb(ids):
    """Holt Filmdaten für TMDb-IDs, die (z.B. nach manuellem Matching) noch nicht in `movies` stehen.
    Braucht die Umgebungsvariable TMDB_API_KEY (API-Key oder v4-Read-Token)."""
    import os
    from datetime import datetime

    import requests

    key = os.environ.get("TMDB_API_KEY")
    if not key:
        return pd.DataFrame()               # ohne Key: Filme bleiben "pending" (siehe Schritt 6b)
    headers, params = {}, {}
    if len(key) > 40:                       # langes Token = v4 Read Access Token
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    rows = []
    for tid in ids:
        r = requests.get(f"https://api.themoviedb.org/3/movie/{tid}", headers=headers, params=params, timeout=20)
        r.raise_for_status()
        j = r.json()
        rows.append({
            "tmdb_id": tid, "title": j.get("title"), "original_title": j.get("original_title"),
            "release_date": j.get("release_date"), "genres": ", ".join(g["name"] for g in j.get("genres", [])),
            "vote_average": j.get("vote_average"), "vote_count": j.get("vote_count"),
            "popularity": j.get("popularity"), "runtime": j.get("runtime"),
            "original_language": j.get("original_language"), "fetched_at": datetime.now().astimezone().isoformat(),
        })
    return pd.DataFrame(rows)


# 1. Rohdaten lesen (read-only) ---------------------------------------------------------
raw = sqlite3.connect(f"file:{RAW}?mode=ro", uri=True)
scr = pd.read_sql("SELECT * FROM screenings", raw)
runs = pd.read_sql("SELECT * FROM runs", raw)
cinemas = pd.read_sql("SELECT * FROM cinemas", raw)
movies = pd.read_sql("SELECT * FROM movies", raw)
fmap = pd.read_sql("SELECT * FROM film_map", raw)
raw.close()
log_step("01_raw", "screenings Rohzeilen (alle Snapshots)", len(scr), len(scr))

# 2. Zeitfenster ------------------------------------------------------------------------
n0 = len(scr)
scr = scr[(scr.show_date >= WINDOW_START) & (scr.show_date <= WINDOW_END)].copy()
log_step("02_window", f"Zeitfenster {WINDOW_START} bis {WINDOW_END}", n0, len(scr))

# 3. Snapshots zusammenführen: jede Vorstellung nur einmal ------------------------------
scr = scr.sort_values(["scrape_date", "id"])
last_scrape = scr.groupby("show_date").scrape_date.max()           # letzter Snapshot je Tag
in_last = set(map(tuple, scr[scr.scrape_date == scr.show_date.map(last_scrape)][KEY].values))
shows = scr.drop_duplicates(KEY, keep="last").copy()               # Attribute aus jüngstem Snapshot
log_step("03_dedupe", "Duplikate aus überlappenden Snapshots entfernt (Kino, Film, Startzeit)", len(scr), len(shows))

# 4. Abgesagte Vorstellungen: im letzten Snapshot des Tages fehlend, obwohl noch nicht gestartet
runs["d"] = runs.started_at.str[:10]
run_ts = pd.to_datetime(runs.groupby("d").started_at.max().str[:19])
shows["start_dt"] = pd.to_datetime(shows.start_time.str[:19])
shows["last_run_ts"] = shows.show_date.map(last_scrape).map(run_ts)
shows["in_last"] = [tuple(r) in in_last for r in shows[KEY].values]
cancelled = (~shows.in_last) & (shows.start_dt >= shows.last_run_ts)
n0 = len(shows)
shows = shows[~cancelled].copy()
log_step("04_cancelled", "abgesagte/verschobene Vorstellungen entfernt", n0, len(shows))

# 5. Merkmale der Vorstellung -----------------------------------------------------------
shows["language"] = shows.language.fillna("unknown")
shows["weekday"] = shows.start_dt.dt.dayofweek                      # 0 = Montag
shows["hour"] = shows.start_dt.dt.hour
shows["is_weekend"] = (shows.weekday >= 5).astype(int)
shows["daypart"] = pd.cut(shows.hour, [-1, 11, 16, 19, 24], labels=["vormittag", "nachmittag", "abend", "spaet"]).astype(str)

# 6. Matching Filmtitel -> TMDb (inkl. manueller Korrekturen) ----------------------------
fmap["match_source"] = "auto"
for title, tid in MANUAL_MATCHES.items():
    fmap.loc[fmap.film_title == title, ["tmdb_id", "match_score", "status", "match_source"]] = [tid, 1.0, "matched", "manual"]
fmap["low_confidence"] = ((fmap.status == "matched") & (fmap.match_score < 0.9)).astype(int)
shows = shows.merge(fmap[["film_title", "tmdb_id"]], on="film_title", how="left")
_multi = fmap[fmap.tmdb_id.notna()].groupby("tmdb_id").film_title.apply(list)
for _tid, _titles in _multi[_multi.str.len() > 1].items():
    print(f"HINWEIS: TMDb-ID {int(_tid)} ist mehreren Titeln zugeordnet und wird zu EINEM Film zusammengefasst: {_titles}")
n_unm = shows.tmdb_id.isna().sum()
log_step("06_match", "Vorstellungen mit TMDb-Match (vorher: gesamt, nachher: gematcht)", len(shows), len(shows) - n_unm)

# 6b. Fehlende Filmdaten (z.B. manuell gematchte Filme) bei TMDb nachladen ------------------
n_movies0 = len(movies)
missing = sorted(set(fmap.tmdb_id.dropna().astype(int)) - set(movies.tmdb_id.astype(int)))
cache = pd.read_csv(TMDB_CACHE) if TMDB_CACHE.exists() else pd.DataFrame(columns=movies.columns)
from_cache = cache[cache.tmdb_id.isin(missing)]
to_fetch = sorted(set(missing) - set(from_cache.tmdb_id.astype(int)))
fetched = fetch_movies_from_tmdb(to_fetch) if to_fetch else pd.DataFrame()
if len(fetched):
    pd.concat([cache, fetched], ignore_index=True).to_csv(TMDB_CACHE, index=False)
movies = pd.concat([movies, from_cache, fetched], ignore_index=True)
if missing:
    log_step("06b_tmdb_fetch", f"fehlende TMDb-Filme ergänzt (Cache: {len(from_cache)}, API: {len(fetched)})",
             n_movies0, len(movies))
pending = sorted(set(missing) - set(movies.tmdb_id.astype(int)))
if pending:                                  # kein Key und nicht im Cache -> Titel vorerst ohne Match
    titles = fmap.loc[fmap.tmdb_id.isin(pending), "film_title"].tolist()
    print(f"WARNUNG: keine TMDb-Daten für {pending} {titles} -> vorerst ungematcht. "
          "Mit export TMDB_API_KEY=... erneut ausführen.")
    fmap.loc[fmap.tmdb_id.isin(pending), ["tmdb_id", "status", "match_source"]] = [np.nan, "unmatched", "pending_tmdb"]
    shows.loc[shows.film_title.isin(titles), "tmdb_id"] = np.nan
    log_step("06c_pending", f"Vorstellungen ohne TMDb-Daten (manueller Match ausstehend: {titles})",
             len(shows) - shows.tmdb_id.isna().sum() + shows.film_title.isin(titles).sum(), len(shows) - shows.tmdb_id.isna().sum())

# 7. TMDb-Daten bereinigen ---------------------------------------------------------------
m = movies.copy()
m["runtime"] = m.runtime.replace(0, np.nan)                         # 0 = fehlend
m.loc[m.vote_count == 0, "vote_average"] = np.nan                   # keine Stimmen = keine Bewertung
m["release_date"] = pd.to_datetime(m.release_date, errors="coerce")
m["age_days"] = (pd.Timestamp(WINDOW_START) - m.release_date).dt.days
# Filmalter relativ zum Fensterbeginn (26.10.), TMDb-Hauptstarttermin (meist Welt-/US-Start, nicht CH-Start)
# im_zeitfenster: Start nach dem 26.10. | neu: 0-30 Tage | laufend: 31-180 Tage | alt: > 180 Tage
m["release_phase"] = pd.cut(m.age_days, [-10_000, -1, 30, 180, 100_000],
                            labels=["im_zeitfenster", "neu", "laufend", "alt"]).astype(str)
m["is_recent"] = (m.age_days <= 30).astype(int)
m["log_popularity"] = np.log1p(m.popularity)
m["log_votes"] = np.log1p(m.vote_count)
g = m.genres.fillna("")
for col, pat in {"is_family": "Family|Animation", "is_horror": "Horror", "is_documentary": "Documentary",
                 "is_comedy": "Comedy", "is_drama": "Drama", "is_action": "Action|Adventure"}.items():
    m[col] = g.str.contains(pat).astype(int)
m["n_genres"] = g.apply(lambda x: len([t for t in x.split(",") if t.strip()]))
m["is_english"] = (m.original_language == "en").astype(int)
genre_long = (m[["tmdb_id", "genres"]].assign(genre=g.str.split(", ")).explode("genre")
              .query("genre != ''")[["tmdb_id", "genre"]])
m["release_date"] = m.release_date.dt.strftime("%Y-%m-%d")
log_step("07_movies", "TMDb-Filme (runtime=0 / vote=0 -> NULL, Features berechnet)", len(movies), len(m))

# 8. Neue Datenbank schreiben ------------------------------------------------------------
cinemas["in_analysis"] = cinemas.cinema_id.isin(MAIN_CINEMA_IDS).astype(int)
shows_out = shows.drop(columns=["id", "start_dt", "last_run_ts", "in_last", "year_hint", "auditorium", "age_rating"])
shows_out = shows_out.rename(columns={"scrape_date": "last_seen"}).reset_index(drop=True)
shows_out.insert(0, "show_id", np.arange(1, len(shows_out) + 1))

OUT.parent.mkdir(parents=True, exist_ok=True)
if OUT.exists():
    OUT.unlink()
con = sqlite3.connect(OUT)
cinemas.to_sql("cinemas", con, index=False)
shows_out.to_sql("shows", con, index=False)
m.to_sql("movies_clean", con, index=False)
genre_long.to_sql("movie_genres", con, index=False)
fmap.to_sql("film_map_final", con, index=False)

# 9. Analysetabellen per SQL -------------------------------------------------------------
con.executescript("""
CREATE INDEX idx_shows_film ON shows(film_title);
CREATE INDEX idx_shows_cinema ON shows(cinema_id);

-- Film x Kino, inkl. Nullen (Film wird in diesem Kino NICHT gespielt)
CREATE TABLE analysis_film_cinema AS
WITH films AS (
    SELECT s.tmdb_id, MIN(s.film_title) AS film_title
    FROM shows s JOIN cinemas c USING(cinema_id)
    WHERE c.in_analysis = 1 AND s.tmdb_id IS NOT NULL
    GROUP BY s.tmdb_id
), grid AS (
    SELECT f.tmdb_id, f.film_title, c.cinema_id, c.name AS cinema
    FROM films f CROSS JOIN cinemas c WHERE c.in_analysis = 1
), cnt AS (
    SELECT tmdb_id, cinema_id, COUNT(*) AS n_shows, COUNT(DISTINCT show_date) AS n_days,
           SUM(is_3d) AS n_3d, SUM(is_4dx) AS n_4dx, SUM(is_weekend) AS n_weekend,
           SUM(language = 'de') AS n_de, SUM(language = 'en') AS n_en
    FROM shows WHERE tmdb_id IS NOT NULL GROUP BY tmdb_id, cinema_id
)
SELECT g.tmdb_id, g.film_title, g.cinema_id, g.cinema,
       COALESCE(c.n_shows, 0) AS n_shows, COALESCE(c.n_days, 0) AS n_days,
       COALESCE(c.n_3d, 0) AS n_3d, COALESCE(c.n_4dx, 0) AS n_4dx,
       COALESCE(c.n_weekend, 0) AS n_weekend, COALESCE(c.n_de, 0) AS n_de, COALESCE(c.n_en, 0) AS n_en,
       CASE WHEN c.n_shows IS NULL THEN 0 ELSE 1 END AS is_played,
       m.title, m.release_date, m.genres, m.original_language, m.runtime, m.vote_average, m.vote_count,
       m.popularity, m.log_popularity, m.log_votes, m.age_days, m.release_phase, m.is_recent,
       m.is_family, m.is_horror, m.is_documentary, m.is_comedy, m.is_drama, m.is_action,
       m.n_genres, m.is_english
FROM grid g
LEFT JOIN cnt c ON c.tmdb_id = g.tmdb_id AND c.cinema_id = g.cinema_id
JOIN movies_clean m ON m.tmdb_id = g.tmdb_id;

-- Film-Ebene (alle Hauptkinos zusammen), Grundlage für k-means
CREATE TABLE analysis_film AS
SELECT tmdb_id, MAX(film_title) AS film_title, SUM(n_shows) AS n_shows, SUM(is_played) AS n_cinemas,
       MAX(n_days) AS max_days, MAX(title) AS title, MAX(genres) AS genres, MAX(runtime) AS runtime,
       MAX(vote_average) AS vote_average, MAX(vote_count) AS vote_count, MAX(popularity) AS popularity,
       MAX(log_popularity) AS log_popularity, MAX(age_days) AS age_days, MAX(release_phase) AS release_phase,
       MAX(is_family) AS is_family, MAX(is_horror) AS is_horror, MAX(is_documentary) AS is_documentary
FROM analysis_film_cinema GROUP BY tmdb_id;

-- Vorstellungsebene (Tageszeit/Wochentag-Analysen)
CREATE VIEW v_shows_main AS
SELECT s.*, c.name AS cinema FROM shows s JOIN cinemas c USING(cinema_id) WHERE c.in_analysis = 1;
""")

n_fc = con.execute("SELECT COUNT(*) FROM analysis_film_cinema").fetchone()[0]
n_f = con.execute("SELECT COUNT(*) FROM analysis_film").fetchone()[0]
n_main = con.execute("SELECT COUNT(*) FROM v_shows_main").fetchone()[0]
n_main_m = con.execute("SELECT COUNT(*) FROM v_shows_main WHERE tmdb_id IS NOT NULL").fetchone()[0]
log_step("08_cinemas", "Vorstellungen in den 4 Hauptkinos (vorher: alle Kinos)", len(shows_out), n_main)
log_step("09_matched_main", "davon mit TMDb-Match (vorher: Hauptkinos)", n_main, n_main_m)
log_step("10_grid", "Film x Kino-Raster (vorher: Filme, nachher: Zeilen inkl. Nullen)", n_f, n_fc)

# 10. Validierung ------------------------------------------------------------------------
def check(ok, msg):
    if not ok:
        sys.exit("VALIDIERUNG FEHLGESCHLAGEN: " + msg)


check(not shows_out.duplicated(KEY).any(), "doppelte Vorstellungen in shows")
_no_movie = sorted(set(shows_out.tmdb_id.dropna().astype(int)) - set(m.tmdb_id.astype(int)))
check(not _no_movie, f"TMDb-IDs ohne Filmdaten in movies: {_no_movie} (neueste Skriptversion nutzen und TMDB_API_KEY setzen)")
_sum_grid = con.execute("SELECT SUM(n_shows) FROM analysis_film_cinema").fetchone()[0]
check(_sum_grid == n_main_m, f"Summe im Film x Kino-Raster ({_sum_grid}) passt nicht zu den gematchten Vorstellungen ({n_main_m})")
check(shows_out.show_date.between(WINDOW_START, WINDOW_END).all(), "Vorstellungen ausserhalb des Zeitfensters")

pd.DataFrame(log, columns=["step", "description", "rows_before", "rows_after"]).to_sql("cleaning_log", con, index=False)
con.commit()
con.close()
print(f"\nFertig: {OUT}")
