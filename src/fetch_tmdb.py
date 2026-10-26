"""Quelle B: Filmmerkmale über die TMDb-API (https://developer.themoviedb.org)."""
import difflib
import logging
import re
import time
import unicodedata

import requests

from . import config

log = logging.getLogger(__name__)
API = "https://api.themoviedb.org/3"


def normalize(title: str) -> str:
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)", " ", t)          # Klammern wie "(1978)" entfernen
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio()


class TMDb:
    def __init__(self, key: str):
        self.s = requests.Session()
        # v4-Token ("Read Access Token") ist sehr lang, v3-Key hat 32 Zeichen
        self.bearer = len(key) > 40
        self.key = key
        if self.bearer:
            self.s.headers["Authorization"] = f"Bearer {key}"

    def _get(self, path, **params):
        if not self.bearer:
            params["api_key"] = self.key
        for _ in range(3):
            r = self.s.get(f"{API}{path}", params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", 2)) + 1)
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("TMDb: Rate-Limit")

    def best_match(self, title: str, year_hint: int | None = None, alt_title: str | None = None):
        """Gibt (tmdb_id | None, bester_score) zurück."""
        names = [n for n in (title, alt_title) if n]
        queries = [(title, "de-DE"), (title, "en-US")]
        if alt_title:
            queries.append((alt_title, "en-US"))
        best_id, best_score = None, 0.0
        for q, lang in queries:
            data = self._get("/search/movie", query=q, language=lang, include_adult="false")
            for r in data.get("results", [])[:10]:
                sim = max(similarity(n, c) for n in names
                          for c in (r.get("title") or "", r.get("original_title") or ""))
                score = sim
                year = (r.get("release_date") or "")[:4]
                if year_hint and year.isdigit():
                    score += 0.1 if abs(int(year) - year_hint) <= 1 else -0.15
                score += min(r.get("popularity", 0), 100) / 10000  # Tie-Breaker
                if score > best_score:
                    best_id, best_score = r["id"], score
            if best_score >= 0.95:
                break
        best_score = min(best_score, 1.0)
        if best_score >= config.TMDB_MATCH_THRESHOLD:
            return best_id, best_score
        return None, best_score

    def details(self, tmdb_id: int) -> dict:
        d = self._get(f"/movie/{tmdb_id}", language="en-US")
        return {
            "tmdb_id": d["id"],
            "title": d.get("title"),
            "original_title": d.get("original_title"),
            "release_date": d.get("release_date"),
            "genres": ", ".join(g["name"] for g in d.get("genres", [])),
            "vote_average": d.get("vote_average"),
            "vote_count": d.get("vote_count"),
            "popularity": d.get("popularity"),
            "runtime": d.get("runtime"),
            "original_language": d.get("original_language"),
        }
