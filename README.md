# FPL-planeraren 5.1

Privat planerare för Fantasy Premier League. Allt ligger i en fil, `fpl_planer.py`, och den behöver bara Pythons standardbibliotek.
Planeraren körs bara i GitHub Actions. Resultatet är en statisk HTML-sida med fem flikar som publiceras på GitHub Pages och fungerar offline när den väl är laddad.

- Sidan: https://bxx2bsncdp-ux.github.io/Fpl_hjarna/
- Ändringar från 3.1 till 4.0, 4.1, 4.1.1, 4.2, 4.3, 5.0 och 5.1: [ANDRINGAR.md](ANDRINGAR.md)
- Datakällor, villkor och FPL Forecast-analysen: [KALLOR.md](KALLOR.md)
- Testresultat: [TESTRESULTAT.md](TESTRESULTAT.md)
- All statistik som används, fält för fält: [STATISTIK.md](STATISTIK.md)
- Backtest av modellen: [BACKTEST.md](BACKTEST.md)

## Installation

Planeraren körs i GitHub Actions och sidan visas på GitHub Pages. Inget behöver installeras på telefonen.

### GitHub Actions och GitHub Pages

1. Lägg filerna i ett eget repo (det här: `bxx2bsncdp-ux/Fpl_hjarna`).
2. Settings → Pages → Source: **GitHub Actions**.
3. Ange `team_id` i `fpl_installningar.json`, eller lägg lag-ID:t som hemlighet `FPL_TEAM_ID` (Settings → Secrets → Actions).
4. Arbetsflödena körs sedan av sig själva:

| Arbetsflöde | När | Vad |
|---|---|---|
| `fpl.yml` | 4 gånger per dygn (05:17, 11:17, 17:17, 23:17 UTC) och vid "Run workflow" | Kör planeraren och publicerar sidan. Sparar prognoser i `data/processed/prognoser/` |
| `backtest.yml` | Tisdagar 04:17 UTC | Backtest och mätning av sparade prognoser mot utfallet |
| `kalibrera.yml` | Den 2:a varje månad | Kalibrerar modellens konstanter |
| `tester.yml` | Vid varje push som ändrar koden, testerna eller kalibreringen | Kör alla tester och kontrollerar att `fpl_planer.txt` är lika med `fpl_planer.py` |

Om du redan gjort byten i appen: Actions → FPL-planeraren → Run workflow, och skriv dem i rutan **byten**, till exempel
`Szoboszlai > Ødegaard, Van Hecke > Muharemović`. Rutan **fria byten** gäller antalet som är kvar. Knappen **Uppdatera nu** på sidan leder dit.
FPL visar inte byten före deadline, så planeraren känner inte till dem på något annat sätt.

I GitHub installeras också **pulp** och **open-fpl-solver** (Apache-2.0, låst version). De är valfria: saknas de används planerarens egen snabbsökning.

### StrikerAPI-nyckel (valfri)

1. Skapa ett gratiskonto på strikerapi.com och kopiera nyckeln. Ingen kortuppgift behövs.
2. Lägg nyckeln som hemligheten `STRIKER_API_KEY` under Settings → Secrets and variables → Actions → **Repository secrets** (inte i en miljö, då når den inte arbetsflödet).

Utan nyckel hoppas källan över och sidan visar "Saknas: ingen nyckel".

### FPL Cat-nyckel (valfri)

Utan nyckel hämtas FPL Cats gratisversion (bara nästa omgång). Med en Pro-nyckel: 6 omgångar och deras prediction record.

Lägg nyckeln som hemligheten `FPLCAT_API_KEY` under Settings → Secrets and variables → Actions → **Repository secrets**.

Sidan på GitHub Pages är publik. FPL Cats villkor kräver då texten "Projections: FPL Cat model" med en vanlig länk till fplcat.com där siffrorna visas. Den finns i källtabellen, i spelardetaljen, i Analys och i sidfoten, och ska stå kvar om sidan görs om.

## Inställningar (`fpl_installningar.json`)

| Nyckel | Betydelse |
|---|---|
| `team_id` | Ditt lag-ID (siffrorna i fantasy.premierleague.com/entry/XXXX/) |
| `huvudliga`, `league` | Ligan sidan fokuserar på (ÅsaFPL, 626946) |
| `horizon` | Antal omgångar i planen, 6–8 |
| `style` | 0 = Säker, 1 = Balans, 2 = Chans |
| `avoid` | Spelare du inte vill köpa |
| `bank` | `null` = från FPL, annars miljoner, t.ex. `0.5` |
| `fria_byten`, `fria_byten_gw` | Fria byten och omgången det gäller (`null` = beräknat från historiken) |
| `gjorda_byten` | Byten du gjort i appen inför nästa deadline |
| `understat` | `true`/`false`: Understat som extra xG-källa |
| `fplcat` | `true`/`false`: FPL Cat som andra modell (vägs in i samlad xP) |
| `prognoser` | `true`/`false`: de öppna prognoserna Core-prognos och pl-catalogue (vägs in i samlad xP) |
| `striker` | `true`/`false`: StrikerAPI som valfri xG-källa. Kräver en gratisnyckel, se nedan |
| `squadpilot` | Används inte: SquadPilot saknar licens och stängs av i GitHub Actions (se Datakällor) |
| `vikter` | Vikter för BPS i bonusen, spelarens xGC i nollchansen och Understat i mål-takten |
| `urls` | Adresserna till alla källor |

## Sidan (fyra flikar)

- **Mitt lag** (startsidan): planen med tröjor, motståndare och xP, minuter eller pris. Tryck på en spelare för att byta kapten, vicekapten, elva eller bänkordning. Sidan visar vad ändringen gör med lagets xP, och "Återställ" tar tillbaka förslaget. Under planen: veckans byte, risknivå, kapten, varningar, var poängen kommer ifrån och matcherna.
- **Transfers:** veckans drag med skillnad per omgång, Godkänn och Avvisa, "Byta nu eller spara?", risknivå, chip, planen framåt, verktyget för egna byten, prisläget och dina gjorda byten. Avvisar du bytet visar Mitt lag laget utan det.
- **Spelare:** sök, sortera och filtrera på position, lag, pris, ägande, form, xP och matcher. Jämför 2–4 spelare. Tryck på ett namn för hela profilen.
- **Analys:** säsongen mot snittet, läget i ligan, dina ligor, chips (spela eller vänta), difs, lag, matcher, hur råden gått, modellens träffsäkerhet och datakällorna.
- **Deadlinekoll** (uppe till höger): elva, kapten, byte, chip och bänk att godkänna, plus skador, bank och hur färsk datan är.
- **Coachen** (blå knappen): svarar på frågor om kapten, byten, chips, ligan, skador, elvan och enskilda spelare utifrån sidans egna siffror. Den svarar bara när du frågar. "Kopiera frågan och mitt lag till Claude" lägger allt i urklipp; inget skickas från sidan.

Egna ändringar, godkännanden och risknivån sparas i webbläsaren, per omgång. Byten görs alltid på FPL:s egen sida.

Spelardatan ligger som JSON i sidan, så allt interaktivt görs i JavaScript utan server och utan externa bibliotek.
Utan JavaScript visas alla flikar under varandra och spelarna som tabeller. Sidans storlek står längst ner. Publicerad är sidan omkring 790 kB (cirka 150 kB komprimerad), utan bilder och typsnitt.

## Datakällor

Alla källor är gratis och nås från GitHub Actions. FPL:s API, FPL-Core-Insights, Understat och vaastav kräver ingen nyckel. StrikerAPI och FPL Cat Pro använder valfria nycklar som ligger som hemligheter i GitHub. Fallerar en valfri källa ges en varning och planeraren räknar utan den. Sidan visar då vilken källa som saknas.

| Källa | Används till | Hämtas |
|---|---|---|
| FPL:s API | Spelare, priser, skador, matcher, poängregler, chipfönster, ditt lag, ligan, poäng per omgång | `bootstrap-static` och `fixtures` högst en gång i timmen. Avslutade omgångar sparas för gott |
| [FPL-Core-Insights](https://github.com/olbauday/FPL-Core-Insights) | Cup- och Europamatcher (rotationsrisk), straffar, avslut, målvakter, statistikdatabasen | Per omgång |
| [Understat](https://understat.com) | xG och npxG (50 % i mål-takten), xGChain och xGBuildup | Högst en gång per omgång. Det finns inget officiellt API. Spelarna kopplas via namn och lag |
| [StrikerAPI](https://strikerapi.com) (valfri, gratisnyckel) | En andra xG-modell: egen xG och xA för de 100 bästa, bara visning (påverkar inte xP) | Högst en gång per spelad omgång, 10 av 500 gratis krediter i månaden |
| [FPL Cat](https://fplcat.com) (valfri nyckel) | En andra modell: xP, minuter och startchans för 6 omgångar, vägs in i samlad xP. Projections: [FPL Cat model](https://fplcat.com) | Högst var 15:e minut, bara från Python |
| [Core-prognos](https://github.com/cooperoliver-py/FPL-Core-Insights) | En andra modell: xP för 5 omgångar, uppdateras dagligen. Ingen nyckel. Vägs in i samlad xP |
| [pl-catalogue](https://github.com/oladeeayo/pl-catalogue) | En andra modell: xP för resten av säsongen, uppdateras varje vecka. Ingen nyckel, bara icke-kommersiellt bruk med källhänvisning. Vägs in i samlad xP |
| [fplcache](https://github.com/Randdalf/fplcache) (Unlicense) | Bara backtest: FPL:s läge före varje deadline | Vid backtest (`tools/fplcache.py`) |
| [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League) (MIT) | Kalibrering och backtest. I körningen: förra säsongens klubb och lagens anfallsstyrka, för att justera nyförvärvens xG/xA | Vid kalibrering och backtest. Förra säsongen sparas för gott |
| SquadPilot | En andra modell, matchodds | **Används inte.** Repot saknar licens, så siffrorna får inte publiceras. Stängs av automatiskt i GitHub Actions |

Mappar:
- `data/raw/`: rådata och cache. Sparas inte i repot.
- `data/processed/prognoser/`: modellens, FPL:s och FPL Cats prognoser per omgång, sparade före deadline.
- `data/processed/kalibrering.json`: kalibrerade konstanter och backtestens godkända ändringar.
- `data/processed/backtest.json`: backtestens rådata.

Poängregler, klubbgräns, max antal sparade byten och chipfönster läses från `bootstrap-static`.
Några regler finns inte i API:t. De står som antaganden i koden: −4 per extra byte, gränserna för defensiva bidrag (10 för försvarare, 12 för mittfältare och anfallare) och avstängning för gula kort (5 kort före lagets 19:e ligamatch, 10 före den 32:a). Alla tre har du bekräftat.

## Så räknas xP

xP är förväntade poäng per spelare och omgång. De räknas med FPL:s egna poängregler, del för del:

1. **Chans att spela:** status, `chance_of_playing_next_round` och returdatum från nyheten, avstängning för gula kort (gränsen räknas på lagets spelade ligamatcher), och blank- eller dubbelomgång.
2. **Startchans och förväntade minuter:** från de senaste matcherna med avtagande vikt (kalibrerad). Inhopp räknas med uppmätta inhoppsminuter. Startchanserna i varje lag summeras till 1 målvakt och 10 utespelare.
   **Nyförvärv** (kom till klubben efter GW1 enligt FPL:s `team_join_date`): bara klubbens matcher sedan han kom räknas, med en förhandsbedömning från förra säsongen i PL (krympt mot positionens och prisklassens nivå) eller halva nivån för positionen och prisklassen (från £5,0). Takten från förra säsongen justeras för lagstyrkan, osäkerheten är bredare och spelaren märks "Ny" på sidan.
3. **Mål och assist:** spelarens xG och xA per 90. Nyare matcher väger mer, och spelare med lite speltid krymps mot förra säsongen och positionens nivå. xG blandas 50/50 med Understats npxG när den finns, och straffar läggs till separat för straffskytten. Allt skalas med lagets förväntade mål i matchen.
4. **Lagstyrka och matchsvårighet:** från lagens xG för och emot (egen modell, kalibrerad) med hemmafördel. Backtesten jämförde med FPL:s svårighet 1–5, och den egna modellen behölls.
5. **Nolla och insläppta mål:** Poisson på lagets förväntade insläppta. För målvakter och försvarare blandas spelarens egen xGC per 90 in med 50 %.
6. **Räddningar, defensiva bidrag och kort:** från takten per 90. Defensiva bidrag räknas som chansen att nå gränsen i en start.
7. **Bonus:** BPS per 90 översatt till bonus (kalibrerad tabell), blandad med bonus per 90. I poängfördelningen hänger bonusen ihop med mål, assist och nolla.
8. **Nästa omgång** blandas med 15 % av FPL:s `ep_next`. Den fångar skadenyheter som modellen kan missa.

För varje spelare och match räknas också en **poängfördelning**. Ur den kommer golv (P10), median, tak (P90) och chansen till 10+ poäng.
Etiketterna Säker, Tak, Säker + tak och Chansning skiljer säkra spelare från spelare med hög uppsida och stor osäkerhet.

**Byten och lag:**
- Planen optimerar 6–8 omgångar utan gräns för antal byten.
- Ett sparat byte är värt 1,3 xP, och varje ytterligare sparat byte är värt 0,7 gånger det förra.
- Elvan väljs efter formationsreglerna.
- Automatiska byten räknas exakt över upp till 256 scenarier, med vicekaptenen som täckning för kaptenen.
- Chips värderas mot att inte spela dem. Bench Boost räknas bara utöver de automatiska byten som ändå kommer.

**Kalibrering och backtest:**
- `tools/kalibrera.py` och `tools/backtest.py` väljer vikter på 2023-24 och 2024-25.
- En ändring godkänns bara om felet blir minst 0,5 % lägre på valideringssäsongen 2025-26.
- Varje vikt i koden är märkt som kalibrerad eller som ett antagande med motivering.

    python3 tools/kalibrera.py           # kalibrering (cirka 10 s med sparad data)
    python3 tools/backtest.py            # mätning, nyförvärvsprov och viktprov (cirka 12 min)
    python3 tools/backtest.py --snabb    # bara mätning (cirka 1 min), skrivs till data/processed/backtest_snabb.json

## Tester

    python3 -m unittest discover -s tests -v

140 tester körs utan nätverk, också i arbetsflödet `tester.yml`:
- säljpris, fria byten (även chipveckor och minuspoäng), minuspoängens kostnad, chipfönster, budget och klubbgräns
- korrekthetsfelen F1–F11 (`tests/test_korrekthet.py`): bank i planerna, dubbelomgångar, avstängningar, regler från API:t
- laglig elva, automatiska byten och vicekapten
- poängregler per position, gula kort
- att poängfördelningens snitt stämmer med xP
- lagnormerad startchans, fplcache, FPL Cat, StrikerAPI och datakällornas status
- nyförvärv (`tests/test_nyforvarv.py`): omgången från `team_join_date`, startchans, lagjustering och märkning
- statistiktabellens kolumner för alla kombinationer av källor och att ett fel i ligasimuleringen syns på sidan (`tests/test_sidan.py`)
- att sidans JavaScript räknar laget som Python (kräver node; i GitHub Actions är det ett fel om node saknas)

`FPL_MOCK=<mapp>` kör planeraren mot sparade API-svar, till exempel `FPL_MOCK=data/raw python3 fpl_planer.py snabb`.

## Begränsningar

**Modellbegränsningar**
- Spelare som kostar £7,5 eller mer underskattas (bias +0,4–0,5 poäng per omgång på 2025-26, upp till +1,0 tidigare säsonger; BACKTEST.md).
- Taket är något för lågt. Fler utfall än väntat hamnar över P90 (7,4 % mot väntat 6,0 % på 2025-26; BACKTEST.md).
- Nyförvärvens förhandsbedömning bygger på antaganden (se STATISTIK.md). Lagjusteringen har bara prövats på få spelare som bytt klubb inom PL under säsongen.
- Modellens delar antas vara oberoende inom en match, utom bonusen. Att spelare uteblir antas också vara oberoende mellan spelare.
- Golv och tak per spelare finns bara för nästa omgång.

**Saknas historiskt**
- Straffordning, Understat och cupmatcher finns inte i de historiska säsongerna. Skadenyheter, status och FPL:s `ep_next` före deadline kommer från fplcache-kopiorna.
- Jämförelsen med FPL:s `ep_next` på riktiga prognoser bygger upp sig själv, en omgång i taget.

**Antaganden**
- Värdet av sparade byten, riskavdraget i plan B och uppsidan i plan C är val av hur planen ska spela. De kan inte kalibreras.

**Verktygen**
- Transfers-verktyget på sidan räknar byten inför nästa omgång och antar att laget sedan behålls. Senare byten och chips finns i plan A.
- Understat kan ändra sin sida eller blockera skrapning. Då räknar planeraren med 100 % FPL-xG och visar det på sidan.
- Prisprognosen är en uppskattning från nettoköp. FPL:s bekräftade prisändringar visas separat.

## Filer

| Fil | Innehåll |
|---|---|
| `fpl_planer.py` | Hela planeraren (en körbar fil) |
| `fpl_planer.txt` | Samma kod som textfil, för att dela |
| `fpl_installningar.json` | Inställningar |
| `tools/kalibrera.py`, `tools/backtest.py`, `tools/fplcache.py` | Kalibrering, backtest och FPL:s läge före deadline |
| `tests/`, `tests/fixtures/` | Enhetstester |
| `.github/workflows/` | `fpl.yml`, `backtest.yml`, `kalibrera.yml`, `tester.yml` |
| `data/processed/` | Kalibrering, backtest, prognoser, nollkontroll |
| `README.md`, `STATISTIK.md`, `BACKTEST.md`, `ANDRINGAR.md`, `TESTRESULTAT.md` | Dokumentation |
| `CLAUDE.md` | Regler som en ny Claude-chatt läser automatiskt |
| `HANDOVER.md` | Läget och det som är öppet, för en ny chatt |
