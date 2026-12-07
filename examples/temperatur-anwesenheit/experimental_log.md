# Experimental log

> Technische Testdaten: zufällig erzeugt (Seed 20261207), keine echte Erhebung.

## Stichprobe
- 121 Vorlesungstage (Montag bis Freitag ohne Feiertage): 66 im Sommersemester 2026 (13.04.–17.07.2026), 55 im Wintersemester 2026/27 (05.10.–18.12.2026).
- Zählung: Drehkreuze an den beiden Eingängen der Fakultät, Summe der Eintritte 8–16 Uhr, Mehrfacheintritte derselben Karte gefiltert.
- Temperatur: Tageshöchstwert der DWD-Station Krefeld; Niederschlag: Tagessumme.

## Deskriptive Statistik
- Anwesende Studierende pro Tag: M = 735.8, SD = 57.1, Min = 598, Max = 883.
- Tageshöchsttemperatur: M = 12.4 °C, SD = 7.3 °C, Min = -1.5 °C, Max = 29.9 °C.
- Tage mit Regen: 50 (41.3 %).

| Temperaturband | Tage | M | SD |
|---|---|---|---|
| unter 10 °C | 46 | 724.4 | 50.2 |
| 10 bis 20 °C | 57 | 757.8 | 53.8 |
| über 20 °C | 18 | 695.1 | 55.4 |

## Zusammenhang Temperatur und Anwesenheit
- Pearson: r = -0.08, p = .377 (n = 121). Spearman: rho = -0.03, p = .757.
- Einfaktorielle ANOVA über die drei Temperaturbänder: F(2, 118) = 11.42, p < .001, eta² = 0.162.
- Heiße Tage (über 25 °C, n = 7) gegen übrige Tage (n = 114): M = 681.0 gegen 739.1; Welch-t(6.5) = -2.25, p = .062, Cohens d = -1.05.

## Regressionsmodell (OLS)
Abhängige Variable: anwesende Studierende pro Tag. Temperatur quadratisch, um einen umgekehrt U-förmigen Verlauf zu prüfen (H2).

| Prädiktor | b | SE | t | p |
|---|---|---|---|---|
| Konstante | 745.39 | 14.57 | 51.15 | < .001 |
| Temperatur (°C) | 6.31 | 1.75 | 3.60 | < .001 |
| Temperatur² / 10 | -2.52 | 0.67 | -3.75 | < .001 |
| Freitag | -80.64 | 8.93 | -9.03 | < .001 |
| Regen | 11.31 | 7.21 | 1.57 | = .119 |
| Prüfungsphase | 60.99 | 13.08 | 4.66 | < .001 |
| Semesterwoche | -4.68 | 1.31 | -3.58 | < .001 |

- R² = 0.567, korrigiertes R² = 0.544, F(6, 114) = 24.88, n = 121.
- Scheitelpunkt der quadratischen Temperaturfunktion: 12.5 °C (höchste vorhergesagte Anwesenheit).

## Hypothesen
- H1 (je wärmer, desto weniger Studierende): nicht gestützt; kein linearer Zusammenhang (r = -0.08, p = .377).
- H2 (umgekehrt U-förmiger Verlauf): gestützt, quadratischer Term b = -2.52, p < .001.
- H3 (Regen erhöht die Anwesenheit): nicht gestützt (b = 11.31, p = .119).

## Weitere Beobachtungen
- An zwei Hitzetagen im Juli fielen laut Fachschaft Lehrveranstaltungen im Hörsaal H1 aus (keine Klimaanlage); die Zählung enthält diese Tage.
- In der Prüfungsphase zählen auch Studierende anderer Fachbereiche, die die Lernplätze nutzen.
- Qualitative Ergänzung: drei leitfadengestützte Interviews (data/interviews.md), inhaltsanalytisch codiert (Codes in data/codebook.md).
