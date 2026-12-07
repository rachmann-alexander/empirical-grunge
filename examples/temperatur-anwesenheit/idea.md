# Idee

> Technische Testdaten für empirical-grunge: Daten und Interviews sind erfunden.

## Forschungsfrage und Hypothesen
FF: Wie wirkt sich die Außentemperatur auf die Zahl der Studierenden aus, die an einem Vorlesungstag in die Fakultät kommen?

- H1: Je höher die Tageshöchsttemperatur, desto weniger Studierende kommen in die Fakultät.
- H2: Der Zusammenhang ist umgekehrt U-förmig: An kalten und an heißen Tagen kommen weniger Studierende als an milden Tagen.
- H3: An Regentagen kommen mehr Studierende, weil Aktivitäten im Freien entfallen.

## Hintergrund
Präsenzlehre konkurriert mit Aufzeichnungen und Lernen zu Hause. Wetter beeinflusst Pendelwege (Fahrrad, ÖPNV) und das Raumklima in Hörsälen ohne Klimaanlage. Für die Raumplanung und die Lüftung der Gebäude ist wichtig, wie stark die Anwesenheit mit dem Wetter schwankt.

## Design
Beobachtungsstudie (Feldexperiment im weiteren Sinn: die Temperatur variiert natürlich, die Fakultät greift nicht ein) über zwei Semester. Einheit der Analyse ist der Vorlesungstag. Ergänzend drei qualitative Interviews mit Studierenden (Mixed Methods, sequenziell: die Interviews erklären die quantitativen Befunde).

## Stichprobe
- Quantitativ: alle Vorlesungstage (Mo–Fr, ohne Feiertage) im Sommersemester 2026 und im Wintersemester 2026/27 bis zum 18.12.2026.
- Qualitativ: drei Studierende des Fachbereichs (B1–B3), gezielt ausgewählt nach Anreiseweg (Fahrrad, ÖPNV, Auto).

## Messung
Die Spalten von data/anwesenheit_temperatur.csv erklärt data/codebook.md.
- Abhängige Variable: anwesende_studierende (Eintritte an den Drehkreuzen, 8–16 Uhr).
- Unabhängige Variable: temperatur_max_c (Tageshöchstwert, DWD-Station Krefeld).
- Kontrollvariablen: Wochentag (Freitag), Regen, Prüfungsphase, Semesterwoche.

## Analyse
Pearson- und Spearman-Korrelation; ANOVA über drei Temperaturbänder; Welch-t-Test für Hitzetage über 25 °C; OLS-Regression mit quadratischem Temperaturterm und Kontrollvariablen. Interviews: qualitative Inhaltsanalyse nach Kuckartz mit deduktiven und induktiven Kategorien.
