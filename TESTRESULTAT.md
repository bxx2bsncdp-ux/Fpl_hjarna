# Testresultat 5.1 (2026-12-31)

| Test | Resultat |
|---|---|
| `python3 -m unittest discover -s tests` | 140 av 140 godkända. 8 nya för strategier, egna lag, eget val av byte och följdfrågor |
| 5.0 och 5.1 på samma sparade data | Samma byten, kaptener, chips och poäng i alla tre nivåer |
| Playwright i 390, 320, 820 och 1440 px | Alla flikar, coachen, formation, egen version, transferval, diagram och spelarprofil. Inget sidledsspill, inga JavaScript-fel |
| Inte provat | Riktig iPhone |

# Testresultat 5.0 (2026-12-31)

| Test | Resultat |
|---|---|
| `python3 -m unittest discover -s tests` | 132 av 132 godkända. 9 nya i `tests/test_app.py`, varav 5 kör sidans JavaScript i node |
| 4.3 och 5.0 på samma sparade data | Samma byten, kaptener, chips och poäng i alla tre nivåer |
| Sidan i 390, 320, 820 och 1440 px, alla flikar | Inget sidledsspill, inga JavaScript-fel, knappar minst 44 px, kontrast minst 4,5:1, text minst 12 px |
| Egen ändring, omladdning, risknivå, Återställ | Ändringen finns kvar, gäller bara sin risknivå, och Återställ ger förslaget tillbaka |
| Deadlinekoll, godkänn och avvisa | Sparas efter omladdning. Avvisat byte visar laget utan bytet |
| Coachen | Elva frågor, även en den inte kan svara på och en med HTML-kod |
| Utan JavaScript | Laget, bytet och planen visas |

# Testresultat 4.3 (2026-12-31)

| Test | Resultat |
|---|---|
| `python3 -m unittest discover -s tests` | 123 av 123 godkända |
| Körning med nätet | Klar på 10 s lokalt. Understat nere, StrikerAPI utan giltig nyckel lokalt: båda visas som saknade och planen räknas ändå |
| Körning med sparad data (`FPL_MOCK`) | Klar, egen modell används för de källor som saknas |
| Sidan i 390 och 320 px, alla fem flikar | Inget sidledsspill, inga JavaScript-fel, knappar minst 44 px, kontrast minst 4,5:1 |
| Riskväljaren | Byter veckans drag, kapten, lag, plan och "Modellens förslag". Valet finns kvar efter omladdning. Utan JavaScript visas bara den förvalda nivån |
| Riskrådet med 6 olika slumpfrön | Samma råd (Chans) alla gånger: +2,9 till +4,2 procentenheter vinstchans mot Balans |
| Samlad prognos | Lägre fel än egen modell på alla fyra mätta avstånd, se ANDRINGAR.md |

# Testresultat 4.2

Körda 2026-12-30/31.

| Test | Resultat |
|---|---|
| Enhetstester, `python3 -m unittest discover -s tests` | 119 av 119 OK. Nya: 10 i `tests/test_prognoser.py` |
| Hel körning med nät, `python3 fpl_planer.py snabb` | OK, 10 s. Core-prognos 692 spelare GW19–23, pl-catalogue 692 spelare GW19–24 |
| Hel körning mot sparade svar, `FPL_MOCK=data/raw` | OK, 10 s |
| Ena prognoskällan nere, fel spelar-ID, fel omgång, gammal fil | Källan används inte eller märks som gammal, den andra visas ändå (enhetstester) |
| Ligasimuleringen med och utan planerna A, B och C | Samma vinstchans och slutplats (oförändrad) |
| Riskrådet med 8 olika slumpfrön, GW19 | Samma råd i alla 8. Plan C mot plan A: +2,1 till +4,1 procentenheter vinstchans, standardfel cirka 0,7 |
| Sidan i Playwright, 390 och 320 px, alla fem flikar och spelardetaljen | Inget sidledsspill, inga JavaScript-fel, inga knappar under 44 px, ingen text under 4,5:1 i kontrast |

# Testresultat 4.1.1

Körda 2026-12-19 med Python 3.13 (GitHub Actions använder 3.12). Python 3.9 krävs inte längre.

| Test | Resultat |
|---|---|
| Enhetstester, `python3 -m unittest discover -s tests` | 109 av 109 OK, 0 överhoppade (även med `CI=true`). Nya: 15 i `tests/test_nyforvarv.py`, 5 i `tests/test_sidan.py` |
| Arbetsflödet `tester.yml` på grenen `fix/4.1.1` | OK i GitHub Actions |
| `pyflakes` på planeraren, verktygen och testerna | Inga fel |
| Hel körning mot sparade svar, `FPL_MOCK=data/raw python3 fpl_planer.py snabb` | OK, 7 s |
| Hel körning med nät, `python3 fpl_planer.py snabb` | OK, 9 s. 61 nyförvärv, 20 med förra säsongen i PL. vaastav "Hämtad". StrikerAPI 142 spelare, FPL Cat 683 spelare GW17–22 |
| Hel backtest, `python3 tools/backtest.py` | 707 s. Nyförvärv: valideringsfelet 2025-26 −0,13 %, nyförvärv −1,4 %. Inga vikter ändrades (BACKTEST.md del 6) |
| `fpl_planer.txt` mot `fpl_planer.py` | Identiska |
| Sidan i Playwright, 390 och 320 px, alla fem flikar | Inget sidledsspill, inga JavaScript-fel, inga knappar under 44 px. Spelardetaljen för ett nyförvärv visar "Nyförvärv / lite underlag" och märkningen "Ny" |

# Testresultat 4.1

Körda 2026-12-19 med Python 3.13 och 3.9.25.

| Test | Resultat |
|---|---|
| Enhetstester, `python3 -m unittest discover -s tests` | 56 av 56 OK på 3.13 och 3.9 (48 gamla och 8 nya i `tests/test_kallor.py`) |
| Hel körning med nät, `python3 fpl_planer.py snabb` | OK, 8 s, samma förslag som 4.0 (Evanilson → Calvert-Lewin, kapten Haaland) |
| Hel körning på Python 3.9 | OK |
| xP 4.0 mot 4.1 på samma sparade data (`FPL_MOCK`) | Största skillnad 0,0: modellen är orörd |
| FPL-Core-Insights nere (fel adress, ingen cache) | Körningen går klart med samma förslag. Sidan visar "Saknas: ingen spelardata hittades". Statistiken visar bara FPL-fält (20) |
| Understat nere ("We will come back soon") | Fortsätter utan. Sidan visar "Saknas, aldrig hämtad. Används inte i modellen" |
| Understat nere med en gammal kopia (test) | Kopian används inte. Datum för senaste lyckade hämtning visas |
| Sidan i Playwright, 390 och 320 px | Inget sidledsspill, inga JavaScript-fel, inga knappar under 44 px. "Statistik per källa" öppnas i spelardetaljen, och "Lagstatistik" finns i Analys |

**Steg 4, korrekthet och version 4.1:** 89 av 89 tester OK på 3.13 och 3.9.25 (10 nya i `tests/test_korrekthet.py`, ett per fel: F1 bank i solverns plan och efter Free Hit, F3, F5 och regler från API:t, F7 blank och dubbelomgång, F9 samma mål, F11 formation från API:t). Hel körning med nät och med `FPL_MOCK`: OK, 7–10 s. Hel backtest `python3 tools/backtest.py`: 641 s, BACKTEST.md skriven med 4.1. Sidan i alla fem flikar i 390 och 320 px: inget sidledsspill när animationerna är klara, inga JavaScript-fel, inga synliga knappar under 44 px (de 1 px små radioknapparna är dolda kontroller med etiketter). Förslaget GW17: Evanilson → Calvert-Lewin; kapten Calvert-Lewin (stilen Balans väljer den mindre kapten-valda när skillnaden är liten: 5,11 mot Haalands 5,39 xP).

**Steg 3, FPL Forecast, fplcache och FPL Cat:** 79 av 79 tester OK på 3.13 och 3.9.25 (17 nya: `tests/test_forecast.py` och `tests/test_fplcat.py`). `fixed_places` stämmer med uppräkning av alla utfall (9 decimaler) och summerar till exakt 10. Hel körning med FPL Cat-nyckel: 683 spelare för GW17–22; andra körningen inom 15 minuter använde cachen. Sidan i 390 och 320 px: inget spill och inga JavaScript-fel. Spelardetaljen visar "Andra modell: FPL Cat" med källhänvisningen, och sidan har 3 statiska länkar till fplcat.com. Nyckeln finns inte i sidan, i `statistik.json` eller i git (`.env.local` ignoreras). Backtest `--snabb`: 100 s med fplcache-kopior för 2023-24 till 2025-26 (38 av 38 omgångar) och 16 omgångar av 2026-27. Två fel hittades av testerna och rättades: säsongsmappen i `tools/fplcache.py` och fel status för en FPL Cat-kopia från fel omgång.

**Steg 2, StrikerAPI:** 62 av 62 tester OK på 3.13 och 3.9.25 (6 nya). Hel körning med riktig nyckel: 142 spelare kopplade, 10 krediter använda, andra körningen samma omgång använde cachen (inga krediter). Haaland: xG 9,99 i StrikerAPI mot 12,58 i FPL, sparade separat. Sidan i 390 och 320 px: inget spill, inga JavaScript-fel, nyckeln finns varken i sidan eller i `statistik.json`. `FPL_MOCK`: källan är avstängd. Nya tester: lagförkortningar lärs in och tvetydiga namn kopplas inte, ingen nyckel ger "Saknas" utan anrop, avstängd som standard, gammal kopia används inte när API:t är nere, cache per omgång, och StrikerAPI-xG hålls separat i databasen.

Nya tester (steg 1): källorna hålls isär när fält har samma namn i FPL och Core, tomma fält tas inte med, varje fält har källa, typ och täckning, Understat syns bara när hämtningen är aktuell, lagstatistik med fönster och saknade värden, gammal Understat-kopia används inte, träffsäkerheten räknar spelare med 0 minuter, och statistiken per källa filtreras på position.

# Testresultat 4.0

Körda 2026-12-19 på 3.6, som är samma kod som 4.0 utom versionsnumret. Enhetstesterna är körda igen på 4.0. Körningarna gjordes på sparad data (`data/raw/`, `data/raw/vaastav/`), med Python 3.13 och 3.9.
"Utan nät" betyder att all trafik spärrades med en proxy som inte svarar.

## Enhetstester

    python3 -m unittest discover -s tests -v

| Python | Tester | Resultat |
|---|---|---|
| 3.13 | 48 | OK (0,1 s) |
| 3.9 | 48 | OK (0,1 s) |

Testerna täcker:
- säljpris, fria byten (även Wildcard och Free Hit), minuspoäng, chipfönster, budget och klubbgräns
- laglig elva, exakta automatiska byten (7 fall), vicekaptenens täckning, värdet av sparade byten
- poängregler per position mot en kopia av FPL:s `game_config`
- gula kort på lagets ligamatcher
- att poängfördelningens snitt stämmer med xP för alla positioner, och med kopplad bonus
- statistikfönstren
- datakällornas status, att JSON i sidan inte kan bryta HTML
- att sidans JavaScript ger exakt samma lag-xP som Python

## Planeraren

| Körning | Tid | Resultat |
|---|---|---|
| `FPL_MOCK=data/raw python3 fpl_planer.py snabb` | 8 s | Klar. GW17: Evanilson → Calvert-Lewin, kapten Haaland, vice Calvert-Lewin. Bench Boost GW21 |
| Samma, utan nät | 7 s | Samma plan |
| Utan nät och utan FPL_MOCK (cachen som reserv) | 12 s (var 52 s före rättningen) | Samma plan. Sidan visar "FPL API: gammal kopia (inget nät)" på Översikt och i tabellen över datakällor |
| Python 3.9 (FPL_MOCK) | 8 s | Klar, samma plan |
| GitHub-läge (`CI=true`) | 8 s | `site/index.html` 410 kB, varav 173 kB spelardata |
| GitHub Actions, commit 17a0888 | 1 min 35 s | Lyckades, sidan publicerad |

Ligan ÅsaFPL i simuleringen: vinstchans 2,5 %, topp 3 12 %, trolig slutplats 9 (8 av 10 mellan 3 och 12).

## Kalibrering och backtest (utan nät, sparade säsonger)

| Körning | Tid | Resultat |
|---|---|---|
| `tools/kalibrera.py` | 11 s | 1 240 matcher, 30 886 spelarmatcher. `kalibrering.json` oförändrad (samma resultat som den sparade) |
| `tools/backtest.py --snabb` | 74 s | Exakt samma siffror som i BACKTEST.md |

| Säsong | Fall | MAE egen | MAE form | Rang egen | Brier start | Under P10 (väntat) | Över P90 (väntat) |
|---|---|---|---|---|---|---|---|
| 2023-24 | 16 225 | 1,436 | 1,552 | 0,613 | 0,133 | 2,3 % (1,6) | 8,5 % (6,8) |
| 2024-25 | 16 330 | 1,388 | 1,503 | 0,624 | 0,135 | 2,1 % (1,5) | 8,4 % (6,7) |
| 2025-26 (validering) | 15 744 | 1,552 | 1,688 | 0,605 | 0,141 | 2,1 % (1,5) | 8,9 % (7,0) |
| 2026-27 (GW1-10) | 2 211 | 1,655 | 1,782 | 0,546 | 0,141 | 3,2 % (1,8) | 9,3 % (6,8) |

## Sidan i webbläsare (Chromium, Playwright)

Testat i 390 och 320 px, med mobilläge och pekskärm.

| Kontroll | 390 px | 320 px |
|---|---|---|
| Laddning (processorn nedsatt 4×) | 0,3–0,8 s | – |
| Laddning (normal) | – | 0,07 s |
| Sidledsspill i någon flik | nej | nej |
| JavaScript-fel | inga | inga |
| Spelardetalj öppnas och stängs | ja | ja |
| Sälj och köp i Transfers | ja (0,2 s per omräkning) | ja |
| Modellens förslag i Transfers | +6,1 xP, samma byte som planen | samma |
| Sökning och jämförelse av 3 spelare med diagram | ja | ja |
| Knappar och länkar under 44 px | inga (utom dolda radioknappar) | – |
| Utan JavaScript | alla 5 flikar visas, Spelare som tabeller | – |

Laddningstiden är mätt i en dator med nedsatt processor, inte på en riktig iPhone.

## Inte testat

- Understat mot riktig data. Källan har inte provkörts i den här miljön. Planeraren räknar då med 100 % FPL-xG och visar det.
- SquadPilot, som är avstängd i GitHub och i testkörningarna.
- open-fpl-solver lokalt. Den testas bara i GitHub Actions, där den installeras.
