# Kino Data Analytics – automatische Datenerhebung

Sammelt täglich per GitHub Actions
1. das Kinoprogramm (Quelle A, siehe `src/config.py`) und
2. Filmmerkmale aus der TMDb-API (Quelle B)

und speichert alles in `data/kino.sqlite` (Rohdaten als `.html.gz` in `data/raw/`).

## Lokal testen (optional)
    pip install -r requirements.txt
    python -m tests.test_parser          # Parser-Test ohne Internet
    TMDB_API_KEY=xxx python -m src.update_database

## Analyse
Die View `v_dataset` enthält pro Snapshot/Tag/Kino/Film die Anzahl Vorstellungen plus TMDb-Merkmale.
Für die Regression pro Film am besten nur Zeilen mit `show_date = scrape_date` verwenden
(Tagesprogramm), damit Vorstellungen nicht mehrfach aus verschiedenen Snapshots gezählt werden.

## Quellenangabe
Filmdaten: This product uses the TMDB API but is not endorsed or certified by TMDB.

## Auswertung im Notebook
    git pull                                   # neueste Daten holen
    pip install -r requirements-analysis.txt
    jupyter notebook notebooks/01_eda_modeling.ipynb
(Alternativ in VS Code oder einem Codespace öffnen.)
