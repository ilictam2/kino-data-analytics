"""Test ohne Internet: python -m tests.test_parser
Nutzt eine echte, gespeicherte Programmseite (tests/fixtures)."""
from pathlib import Path
from collections import Counter
from src.scrape_cinema import parse_program

html = (Path(__file__).parent / "fixtures" / "outnow_winterthur_2026-10-26.html").read_text(encoding="utf-8")
res = parse_program(html, "2026-10-26")
assert len(res) == 62, len(res)
assert Counter(r.cinema for r in res) == {"Kiwi Center": 31, "blue Cinema Maxx": 18, "Kiwi Loge": 11, "Cameo": 2}
bibi = [r for r in res if r.film_title.startswith("Bibi")][0]
assert bibi.start_time.startswith("2026-10-26T14:30") and bibi.language == "de" and bibi.year_hint == 2026
assert sum(r.is_4dx for r in res) == 3 and sum(r.is_3d for r in res) == 1
assert any(r.original_title == "The Perfect Holiday" for r in res)
print("Parser-Test OK:", len(res), "Vorstellungen,", len({r.film_title for r in res}), "Filme")
