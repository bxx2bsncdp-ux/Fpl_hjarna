# Granskning av 4.0 inför 4.1 (fas 1)

Granskad 2026-12-19 mot riktig data (GW17 nästa, GW16 pågår). Inget i koden är ändrat i den här fasen.

## Utgångsläge

- 48 tester går igenom (Python 3.13). Python 3.9 finns inte i containern och prövas i en senare fas.
- En hel körning (`python3 fpl_planer.py snabb`) tar 11 s. Den föreslår Evanilson → Calvert-Lewin med Haaland som kapten.
- Understat svarade "We will come back soon". Planeraren fortsatte med 100 % FPL-xG och visar det på sidan, som det ska.
- open-fpl-solver och pulp finns inte här, så snabbsökningen användes.

## Kontrollerat och rätt

| Del | Hur det kontrollerades |
|---|---|
| Säljpris: inköp + halva ökningen, avrundat nedåt, och nuvarande pris vid sänkning | Koden och tester |
| Fria byten: +1 per omgång, högst 5, minuspoäng visar exakt antal, Wildcard/Free Hit behåller antalet utan +1 | Riktig historik från ett lag i ligan: 4 byten utan minuspoäng i GW15 och sedan −4 för 2 byten i GW16 stämmer bara med regeln "behåller antalet utan +1" |
| Chipfönster (GW1/2–19 och 20–38), max fria byten, klubbgräns, poängregler | Läses från `bootstrap-static` |
| Formation (1 MV, 3–5 FÖR, 2–5 MIT, 1–3 ANF), automatiska byten i bänkordning, MV bara mot MV | `autosub_exact` och tester |
| Kapten och vice: vicekaptenen bara om kaptenen inte spelar | `captain_exact` |
| Free Hit: laget återställs efteråt, och banken tas från samma omgång | `load_manager`, `plan_from_squads` |
| Transfers-verktyget i sidan: bank, klubbgräns, minuspoäng, samma position | JavaScript-koden |

## Status i 4.1

Alla fel F1–F10 är rättade, och F11 hittades och rättades under arbetet. Se [ANDRINGAR.md](ANDRINGAR.md) och `tests/test_korrekthet.py`. M1 är åtgärdad i 4.1.1 (nyförvärv, se ANDRINGAR.md). M2–M7 står kvar som begränsningar, utom M5 (backtesten mäter fortfarande bara xP, men nu med FPL:s läge före deadline) och M6 (FDR används inte i modellen).

## Fel (räknas fel idag eller kan göra det)

| # | Var | Fel | Påverkan |
|---|---|---|---|
| F1 | `plan_from_squads` | Banken uppdateras aldrig i solverns planer (`w["bank"]` sätts aldrig). Varje omgång visar banken från start. | Fel bank per omgång på sidan när open-fpl-solver används (GitHub) |
| F2 | `project` → `D.p0` | Chansen att inte spela räknas på en match även i dubbelomgångar | Automatiska byten och vicekapten räknas för pessimistiskt i dubbelomgångar. Ingen dubbelomgång finns i GW17–30 just nu, så felet är vilande. |
| F3 | `expected_minutes`, `card_bans` | Inhoppsminuter är hårdkodade till 22,0 i stället för `SUB_MINUTES`. Backtesten och kalibreringen får ändra den konstanten. | Solverns xMins och avstängningsrisken följer inte modellen om konstanten ändras |
| F4 | `milp_squad` | Klubbgränsen är hårdkodad till 3, och `D.team_limit` används inte | Inget idag, eftersom FPL säger 3 |
| F5 | `sell_price` | Säljavgiften är hårdkodad till ½, och `transfers_sell_on_fee` i API:t används inte | Inget idag (0,5) |
| F6 | `load_manager` | Inköpspriset för spelare i startlaget räknas som `nu − cost_change_start`. Det stämmer bara för lag som startade i GW1 (`started_event`). | Fel säljpris för lag som startat senare |
| F7 | `card_bans` | Avstängningen läggs på nästa *omgång*, inte på lagets nästa *match* | Fel om laget har en blank omgång |
| F8 | `model_accuracy` (sidan) | Felet (MAE) räknas bara för spelare som spelade minst 1 minut | Missar för skadade och petade spelare döljs, och träffsäkerheten ser bättre ut än den är |
| F9 | Snabbsökning mot solver | Olika mål: rabatt 0,92 mot 0,90, olika värde av att spara byten (1,3/0,91/… mot 2,0/1,6/1,3/1,1) och en straffavgift på 0,2 per byte bara i solvern | De två motorerna kan föreslå olika byten för samma prognos |
| F10 | BACKTEST.md | Körd med 3.4, inte med 4.0 | Dokumentationen beskriver inte modellen som körs |

## Modellbegränsningar

- **M1 Nyförvärv:** en spelare med 0 minuter får startchans 0, och xP blir 0 tills han spelat. Det blir viktigt i januarifönstret (GW20+).
- **M2 Dyra spelare och tak:** spelare från £7,5 underskattas med 0,5–1 p per omgång, och för få utfall hamnar över P90 (8,9 % mot väntat 7,0 %). Detta är känt sedan tidigare.
- **M3 Wildcard-värdet** dras av med 1,5 p per kvarvarande omgång. Det är ett antagande som varken förklaras eller prövas.
- **M4 Bytessökningen** värderar bänken med en enklare regel än planens exakta automatiska byten. Det ger små skillnader mellan sökningen och planens poäng.
- **M5 Backtesten** mäter bara xP per spelare, inte om bytesplanen ger fler poäng.
- **M6 Läckage:** vaastavs `fixtures.csv` innehåller FPL:s svårighet som den såg ut i slutet av säsongen. Det läcker lite i provet av `TEAM_SOURCE = "fdr"`. Resten av backtesten använder bara omgångar före den som prognostiseras.
- **M7 Regelantaganden som inte står i API:t:** −4 per extra byte, att Free Hit inte får spelas två omgångar i rad, och gulkortsgränserna (5 före match 19, 10 före match 32). De står som antaganden i koden och ska stå så på sidan också.

## Förbättringar som går att göra

- **P1 Prisändringar:** FPL publicerar nu `price_change_projections` per spelare och `price_change_deadlines`. Planeraren använder en egen tumregel (`price_trend`). FPL:s egna fält kan användas i stället, och källan anges.
- **P2 Backtest på planen:** spela upp planerarens val omgång för omgång på en tidigare säsong (poäng efter minuspoäng). Då prövas också bytes- och chiplogiken, inte bara xP.
- **P3 Samma mål för båda motorerna** (se F9), och ett test som kontrollerar att de ger samma värde på samma trupp.
- **P4 UI:** felet och träffsäkerheten ska visas ärligt (F8). Datakvalitet per spelare (få minuter, ny klubb, saknas i Understat) och en tydligare jämförelse mellan planerna A/B/C och deras risk.

## Förslag till faser för 4.1

| Fas | Innehåll | Tester |
|---|---|---|
| 2 Korrekthet | F1–F8 | Nya enhetstester för varje fel, plus hel körning |
| 3 Prognoser | M1 (nyförvärv, bara om backtesten inte blir sämre), P1 (FPL:s prisprognos), F10/M6: kör om backtesten med 4.1 | Backtest före och efter, där vikter bara ändras vid minst 0,5 % lägre fel |
| 4 Optimering | F9/P3 (samma mål), M3 (förklara eller pröva Wildcard-värdet), M4, P2 (backtest på planen) | Test att båda motorerna ger samma värde |
| 5 UI | P4, granskning i 390 och 320 px med Playwright | Sidledsspill, JavaScript-fel, knappar på minst 44 px |
| 6 Leverans | VERSION 4.1, ANDRINGAR/TESTRESULTAT/README/HANDOVER, Python 3.9, `fpl_planer.txt` | Alla tester på 3.9 och 3.13 |
