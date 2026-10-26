"""Einstiegspunkt: python -m src.update_database"""
import logging
import os
import sys
import time
from datetime import datetime, timedelta

import requests

from . import config, db, scrape_cinema
from .fetch_tmdb import TMDb

log = logging.getLogger("update")


def match_films(conn, tmdb: TMDb, now_iso: str):
    rows = conn.execute(
        """SELECT s.film_title, MAX(s.year_hint) AS y, MAX(s.original_title) AS alt
           FROM screenings s LEFT JOIN film_map f ON f.film_title = s.film_title
           WHERE f.film_title IS NULL OR f.status != 'matched'
           GROUP BY s.film_title"""
    ).fetchall()
    for row in rows:
        title = row["film_title"]
        try:
            tmdb_id, score = tmdb.best_match(title, row["y"], row["alt"])
            if tmdb_id:
                db.upsert_movie(conn, tmdb.details(tmdb_id), now_iso)
                db.set_film_map(conn, title, tmdb_id, score, "matched", now_iso)
                log.info("Zugeordnet: %-40s -> TMDb %s (%.2f)", title, tmdb_id, score)
            else:
                db.set_film_map(conn, title, None, score, "unmatched", now_iso)
                log.warning("NICHT zugeordnet: %s (bester Score %.2f)", title, score)
            conn.commit()
        except requests.RequestException as e:
            log.error("TMDb-Fehler bei '%s': %s", title, e)


def refresh_movies(conn, tmdb: TMDb, now: datetime):
    limit = (now - timedelta(days=config.TMDB_REFRESH_DAYS)).isoformat()
    ids = [r[0] for r in conn.execute(
        "SELECT tmdb_id FROM movies WHERE fetched_at < ? LIMIT 100", (limit,))]
    for tid in ids:
        try:
            db.upsert_movie(conn, tmdb.details(tid), now.isoformat())
        except requests.RequestException as e:
            log.error("TMDb-Refresh %s fehlgeschlagen: %s", tid, e)
    conn.commit()


def main() -> int:
    config.LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(config.LOG_PATH, encoding="utf-8"), logging.StreamHandler()],
    )
    now = datetime.now(config.TZ)
    today = now.date()
    conn = db.connect()
    session = requests.Session()
    session.headers["User-Agent"] = config.USER_AGENT

    ok = failed = saved = 0
    for slug in config.LOCATION_SLUGS:
        for offset in range(config.DAYS_AHEAD + 1):
            day = today + timedelta(days=offset)
            html = scrape_cinema.fetch_day(session, slug, day, today)
            if html is None:
                failed += 1
                continue
            ok += 1
            screenings = scrape_cinema.parse_program(html, day)
            if not screenings:
                log.warning("0 Vorstellungen gefunden für %s %s – Seitenstruktur geändert?", slug, day)
            saved += db.replace_screenings(conn, today.isoformat(), day.isoformat(),
                                           config.SOURCE_NAME, screenings)
            log.info("%s %s: %d Vorstellungen", slug, day, len(screenings))
            time.sleep(config.REQUEST_DELAY_SECONDS)

    key = os.environ.get("TMDB_API_KEY", "").strip()
    if key:
        tmdb = TMDb(key)
        match_films(conn, tmdb, now.isoformat())
        refresh_movies(conn, tmdb, now)
    else:
        log.warning("TMDB_API_KEY nicht gesetzt – TMDb-Schritt übersprungen")

    matched = conn.execute("SELECT COUNT(*) FROM film_map WHERE status='matched'").fetchone()[0]
    unmatched = conn.execute("SELECT COUNT(*) FROM film_map WHERE status!='matched'").fetchone()[0]
    conn.execute(
        """INSERT INTO runs (started_at, pages_ok, pages_failed, screenings_saved,
           titles_matched, titles_unmatched) VALUES (?,?,?,?,?,?)""",
        (now.isoformat(), ok, failed, saved, matched, unmatched))
    conn.commit()
    log.info("Fertig: %d Seiten ok, %d fehlgeschlagen, %d Vorstellungen, %d/%d Filme zugeordnet",
             ok, failed, saved, matched, matched + unmatched)
    return 1 if (ok == 0 or saved == 0) else 0   # rot im GitHub-Actions-Tab = Warnsignal


if __name__ == "__main__":
    sys.exit(main())
