"""Zentrale Einstellungen. Hier passt ihr an, WAS erhoben wird."""
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "kino.sqlite"
RAW_DIR = ROOT / "data" / "raw"
LOG_PATH = ROOT / "logs" / "collection.log"
TZ = ZoneInfo("Europe/Zurich")

# Quelle A: Kinoprogramm (Programmseite pro Ort und Tag).
# Den Slug (z. B. "Winterthur") seht ihr in der Adresszeile, wenn ihr im Browser
# einen Ort auswählt. Weitere Orte einfach in die Liste eintragen.
SOURCE_NAME = "outnow.ch"
BASE_URL = "https://outnow.ch/en/Cinema-schedules/{slug}/{date}/"
LOCATION_SLUGS = ["Winterthur"]

# Wie viele Tage im Voraus pro Lauf erfasst werden (0 = nur heute).
DAYS_AHEAD = 7
REQUEST_DELAY_SECONDS = 3  # Pause zwischen Seitenabrufen (höflich bleiben)
USER_AGENT = "UniProjektKinoBot/1.0 (Studienprojekt Data Analytics, nicht-kommerziell)"

# Quelle B: TMDb
TMDB_MATCH_THRESHOLD = 0.75  # Mindestähnlichkeit für automatische Zuordnung
TMDB_REFRESH_DAYS = 7        # Bewertungen/Votes nach X Tagen neu abrufen
