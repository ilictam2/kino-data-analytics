"""Quelle A: Kinoprogramm abrufen und Vorstellungen auslesen.

Die Programmseiten enthalten maschinenlesbare schema.org-Daten (JSON-LD) mit
MovieTheater, Movie und ScreeningEvent. Der Parser liest diese Daten aus
(statt Text/CSS), das ist deutlich stabiler. Verifiziert an einer echten
Seite (Winterthur, 26.10.2026: 62 Vorstellungen in 4 Kinos).
"""
import gzip
import json
import logging
import re
import time
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup

from . import config

log = logging.getLogger(__name__)

YEAR_IN_URL_RE = re.compile(r"/Movies/((?:19|20)\d{2})/")


@dataclass
class Screening:
    show_date: str
    cinema: str
    address: str
    film_title: str
    original_title: str | None = None
    year_hint: int | None = None
    movie_url: str | None = None
    start_time: str | None = None      # ISO-Zeitstempel inkl. Zeitzone
    language: str | None = None
    video_format: str | None = None    # z. B. "3D 4DX"
    is_3d: bool = False
    is_4dx: bool = False


def _walk(node):
    """Alle Dicts mit @type aus verschachteltem JSON-LD einsammeln."""
    if isinstance(node, list):
        for x in node:
            yield from _walk(x)
    elif isinstance(node, dict):
        if "@type" in node:
            yield node
        for v in node.values():
            if isinstance(v, (list, dict)):
                yield from _walk(v)


def _address(addr: dict) -> str:
    street = addr.get("streetAddress", "")
    place = f"{addr.get('postalCode', '')} {addr.get('addressLocality', '')}".strip()
    return ", ".join(x for x in (street, place) if x)


def parse_program(html: str, show_date) -> list[Screening]:
    soup = BeautifulSoup(html, "html.parser")
    theaters, movies, events = {}, {}, []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for n in _walk(data):
            t = n.get("@type")
            if t == "MovieTheater":
                theaters[n["@id"]] = n
            elif t == "Movie":
                movies[n["@id"]] = n
            elif t == "ScreeningEvent":
                events.append(n)

    out = []
    seen = set()
    for e in events:
        if e.get("@id") in seen:           # Dubletten im Graph vermeiden
            continue
        seen.add(e.get("@id"))
        th = theaters.get(e.get("location", {}).get("@id"))
        mv = movies.get(e.get("workPresented", {}).get("@id"))
        if not th or not mv:
            log.warning("Vorstellung ohne Kino/Film-Verweis: %s", e.get("@id"))
            continue
        fmt = e.get("videoFormat")
        fmt = " ".join(fmt) if isinstance(fmt, list) else fmt
        langs = e.get("inLanguage")
        langs = "/".join(langs) if isinstance(langs, list) else langs
        ym = YEAR_IN_URL_RE.search(mv.get("@id", ""))
        out.append(Screening(
            show_date=str(show_date),
            cinema=th.get("name", ""),
            address=_address(th.get("address", {})),
            film_title=mv.get("name", ""),
            original_title=mv.get("alternateName"),
            year_hint=int(ym.group(1)) if ym else None,
            movie_url=mv.get("@id"),
            start_time=e.get("startDate"),
            language=langs,
            video_format=fmt,
            is_3d="3D" in (fmt or "").upper(),
            is_4dx="4DX" in (fmt or "").upper(),
        ))
    return out


# --- Abruf -----------------------------------------------------------------
_robots_cache: dict = {}


def allowed_by_robots(session, url: str) -> bool:
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = session.get(base + "/robots.txt", timeout=20)
            rp.parse(r.text.splitlines() if r.ok else [])
            _robots_cache[base] = rp
        except requests.RequestException:
            _robots_cache[base] = None   # robots.txt nicht erreichbar -> weiter
    rp = _robots_cache[base]
    return True if rp is None else rp.can_fetch(config.USER_AGENT, url)


def fetch_day(session, slug: str, day, scrape_date) -> str | None:
    url = config.BASE_URL.format(slug=slug, date=day.isoformat())
    if not allowed_by_robots(session, url):
        log.error("robots.txt verbietet den Abruf: %s", url)
        return None
    for attempt in range(1, 4):
        try:
            r = session.get(url, timeout=30)
            if r.status_code in (403, 429):
                log.error("Zugriff verweigert (%s): %s", r.status_code, url)
                return None
            r.raise_for_status()
            raw_dir = config.RAW_DIR / str(scrape_date)
            raw_dir.mkdir(parents=True, exist_ok=True)
            with gzip.open(raw_dir / f"{slug}_{day.isoformat()}.html.gz", "wt", encoding="utf-8") as f:
                f.write(r.text)
            return r.text
        except requests.RequestException as e:
            log.warning("Versuch %d/3 fehlgeschlagen (%s): %s", attempt, url, e)
            time.sleep(5 * attempt)
    return None
