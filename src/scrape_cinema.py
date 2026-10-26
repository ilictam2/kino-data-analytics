"""Quelle A: Kinoprogramm abrufen und Vorstellungen auslesen.

WICHTIG: Der Parser arbeitet bewusst auf dem sichtbaren Seitentext (nicht auf
CSS-Klassen), weil sich Klassennamen oft ändern. Er erwartet pro Kino einen
Block "Kinoname / Adresse", darunter Filme mit je einem Eintrag
"Auditorium: X / Language: Y / Age: Z" pro Vorstellung.
Wenn die Seite anders aufgebaut ist, nur parse_program() anpassen.
"""
import gzip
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

ADDRESS_RE = re.compile(r",\s*\d{4}\s+\S")
AUD_RE = re.compile(r"^(Auditorium|Saal|Salle)\s*:\s*(.+)$", re.I)
LANG_RE = re.compile(r"^(Language|Sprache|Langue)\s*:\s*(.+)$", re.I)
AGE_RE = re.compile(r"^(Age|Alter|Âge)\s*:\s*(.+)$", re.I)
FLAG_RE = re.compile(r"^(3D|4DX|IMAX|ScreenX|Dolby.*|Atmos)$", re.I)
YEAR_RE = re.compile(r"^(?:.*\()?((?:19|20)\d{2})\)?\s*(?:·.*)?$")
BULLET_RE = re.compile(r"^\s*(?:\d+\.\s+|[•·\-\*]\s*)")


@dataclass
class Screening:
    show_date: str
    cinema: str
    address: str
    film_title: str
    year_hint: int | None = None
    auditorium: str | None = None
    language: str | None = None
    age_rating: str | None = None
    is_3d: bool = False
    is_4dx: bool = False


def _is_attr(line: str) -> bool:
    return bool(AUD_RE.match(line) or LANG_RE.match(line) or AGE_RE.match(line) or FLAG_RE.match(line))


def parse_program(html: str, show_date) -> list[Screening]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer"]):
        tag.decompose()
    lines = [BULLET_RE.sub("", l).strip() for l in soup.get_text("\n").splitlines()]
    lines = [l for l in lines if l]

    out: list[Screening] = []
    cinema = address = film = None
    year = None
    expect_title = False
    cur: Screening | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""

        # Neuer Kino-Block: Name gefolgt von Adresszeile ("..., 8400 Winterthur")
        if ADDRESS_RE.search(nxt) and not _is_attr(line) and not ADDRESS_RE.search(line):
            cinema, address = line, nxt
            film, year, cur, expect_title = None, None, None, True
            i += 2
            continue

        m = AUD_RE.match(line)
        if m and cinema and film:
            cur = Screening(str(show_date), cinema, address, film, year, auditorium=m.group(2))
            out.append(cur)
            i += 1
            continue

        if cur is not None and _is_attr(line):
            if LANG_RE.match(line):
                cur.language = LANG_RE.match(line).group(2)
            elif AGE_RE.match(line):
                cur.age_rating = AGE_RE.match(line).group(2)
            elif line.upper() == "3D":
                cur.is_3d = True
            elif line.upper() == "4DX":
                cur.is_4dx = True
            i += 1
            continue

        # normale Textzeile
        if cur is not None:        # Screening-Gruppe ist zu Ende -> nächster Film
            expect_title, cur = True, None
        if cinema and expect_title:
            film, year, expect_title = line, None, False
        elif cinema and film and year is None:
            ym = YEAR_RE.match(line)
            if ym:
                year = int(ym.group(1))
        i += 1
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
