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

## Was das Notebook aktuell macht
1. Daten laden: Es findet data/kino.sqlite selbst und zeigt Zeilenzahlen pro Tabelle sowie die bisherigen Läufe.
2. Datenqualität und Integration: Es zählt, wie viele Filmtitel mit TMDb verknüpft wurden und wie viele nicht. Es listet die nicht zugeordneten Titel auf und zeigt die unsichersten Zuordnungen zur Stichprobenprüfung. Genau das verlangt die Aufgabenstellung für die Integrations-Doku.
3. Datensatz bauen: Pro Film wird die Summe der Vorstellungen über alle Kinos und Tage berechnet, das ist die Zielvariable n_screenings. Es werden nur die Tagesprogramme verwendet (show_date = scrape_date), damit keine Vorstellung doppelt zählt. Daraus entstehen Merkmale wie Filmalter, Hauptgenre und logarithmierte Stimmenzahl bzw. Popularität. Filme ohne Zuordnung oder ohne Bewertung fliegen für das Modell raus. Die Anzahl wird ausgegeben.
4. EDA: Es gibt Kennzahlen und fehlende Werte, einen Check auf Überdispersion und die Verteilung der Vorstellungen. Dazu kommen Top-10-Filme, Streudiagramme für H1 und H2, ein Boxplot für H3, Vergleich der Kinos, Wochentage, Startzeiten und eine Korrelationsmatrix.
5. Hypothesentests: Spearman-Korrelation für Bewertung und Filmalter (H1, H2) und ein Kruskal-Wallis-Test für Genres (H3).
6. Modelle: Verglichen werden eine Baseline (immer der Mittelwert), lineare Regression und Poisson-Regression. Bewertet wird mit R², RMSE und MAE, einmal auf einem Test-Split und einmal per Kreuzvalidierung. Da ihr wohl nur wenige Dutzend Filme habt, ist die Kreuzvalidierung aussagekräftiger. Zur Interpretation gibt es ein Poisson- und ein Negative-Binomial-Modell mit Koeffizienten und p-Werten.
7. Interpretation: Eine Vorlage für Ergebnisse und Grenzen, die ihr später ausfüllt.
