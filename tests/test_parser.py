"""Schneller Test ohne Internet: python -m tests.test_parser"""
from src.scrape_cinema import parse_program

HTML = """
<h1>Tuesday, 4. August 2026</h1>
<section><h2>blue Cinema Maxx</h2><p>Zürcherstr. 1-3, 8400 Winterthur</p>
<ul>
<li><h3>Grease</h3><p>Grease (1978)</p><p>• Musical, Romance</p>
  <ol><li>Auditorium: 6</li><li>Language: D</li><li>Age: 12</li></ol></li>
<li><h3>Spider-Man: Brand New Day</h3><p>• Action, Sci-Fi</p>
  <ol><li>Auditorium: 1</li><li>Language: D</li><li>Age: 14</li></ol>
  <ol><li>Auditorium: 4</li><li>Language: D</li><li>3D</li><li>4DX</li><li>Age: 14</li></ol>
  <ol><li>Auditorium: 6</li><li>Language: E/d/f</li><li>Age: 14</li></ol></li>
</ul></section>
<section><h2>Kino Beispiel</h2><p>Neumarkt 11-13, 8400 Winterthur</p>
<ul><li><h3>Der perfekte Urlaub</h3><p>2026 · Comedy</p>
  <ol><li>Auditorium: 1</li><li>Language: D</li></ol></li></ul></section>
"""

res = parse_program(HTML, "2026-08-04")
assert len(res) == 5, len(res)
assert res[0].film_title == "Grease" and res[0].year_hint == 1978 and res[0].age_rating == "12"
spid = [r for r in res if r.film_title.startswith("Spider")]
assert len(spid) == 3 and spid[1].is_3d and spid[1].is_4dx and spid[2].language == "E/d/f"
assert res[4].cinema == "Kino Beispiel" and res[4].year_hint == 2026
print("Parser-Test OK:", len(res), "Vorstellungen")
