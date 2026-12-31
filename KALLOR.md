# Datakällor i 4.1

Undersökt 2026-12-19. Alla källor som används är gratis. FPL:s API, FPL-Core-Insights, Understat, vaastav och fplcache kräver ingen nyckel. StrikerAPI och FPL Cat Pro använder valfria nycklar (GitHub-hemligheterna `STRIKER_API_KEY` och `FPLCAT_API_KEY`); utan dem hoppas StrikerAPI över och FPL Cat ger bara nästa omgång.

## Används

| Källa | Vad | Villkor och åtkomst | Om den är nere |
|---|---|---|---|
| **FPL:s API** (fantasy.premierleague.com/api) | Spelare, lag, priser, poäng, minuter, starter, skador, ägande, byten, matcher, statistik per omgång (`event/{gw}/live`), ditt lag och ligan | Öppet API som FPL:s egen app använder. Hämtas högst en gång i timmen, och spelade omgångar sparas för gott | Planeraren kan inte räkna. Sparad kopia används och markeras som gammal |
| **FPL-Core-Insights** (github.com/olbauday/FPL-Core-Insights) | Per spelare och match: xG, xA, xGOT, skott, touches, skapade chanser, defensiva aktioner, målvakter. Per match och lag: xG, npxG, skott, stora chanser, touches i boxen. Cup- och Europamatcher | Öppet dataset på GitHub | Planeraren fortsätter utan. Sidan visar "Saknas" |
| **Understat** (understat.com) | xG, npxG, xA, xGChain och xGBuildup per spelare och säsong. Egen xG-modell | Inget officiellt API, så sidan läses som en webbläsare och högst en gång per omgång. Valfri | Används inte. En gammal kopia används aldrig som aktuell data. Sidan visar datum för senaste lyckade hämtning |
| **vaastav/Fantasy-Premier-League** (GitHub, MIT) | Tidigare säsonger för kalibrering och backtest. Från 4.1.1 också i körningen: förra säsongens klubb per spelare (`players_raw`, `teams`) och lagens mål per match (`fixtures`), för att justera nyförvärvens xG/xA för lagstyrka | Öppet dataset. Förra säsongen sparas för gott | Kalibrering och backtest kan inte köras om. I körningen: nyförvärvens takt justeras inte, och källtabellen visar "Saknas" |
| **StrikerAPI** (strikerapi.com) | Egen xG och xA (de 100 bästa per fält), visas per källa | Gratisnyckel, 500 krediter per månad; 10 per spelad omgång. Se raden nedan | Används inte. Ingen gammal kopia |
| **FPL Cat** (fplcat.com) | En andra modells prognoser per spelare och omgång: xP, förväntade minuter, startchans, chans att spela och P10–P90. Med nyckel 6 omgångar, utan nyckel nästa omgång. Dessutom deras prediction record (`/record`) för backtesten | Dokumentationen sparad i [docs/fplcat-api.md](docs/fplcat-api.md). Nyckeln `FPLCAT_API_KEY` (GitHub-hemlighet, aldrig i git eller på sidan). Anropas bara från Python, aldrig från sidan (API:t tillåter inte webbläsare). Cache 15 minuter. **Villkor 1:** sidan på GitHub Pages är publik, så "Projections: FPL Cat model" med en vanlig länk till fplcat.com står i källtabellen, i spelardetaljen, i jämförelsen i Analys och i sidfoten. Rådata säljs eller delas inte vidare | Sparad kopia visas som "Gammal kopia" om den gäller rätt omgång, annars "Saknas". Körningen fortsätter alltid |
| **Core-prognos** (github.com/cooperoliver-py/FPL-Core-Insights, `predictions/latest.csv`) | En andra modells xP per spelare för 5 omgångar. FPL:s spelar-ID, kontrolleras mot `code` | Ingen nyckel. Ingen licensfil: README (ärvd från originalprojektet) säger att datan får användas fritt och ber om en länk. Uppdateras dagligen | Raden visas som "Saknas" eller "Gammal kopia". Används inte om nästa omgång saknas |
| **pl-catalogue** (github.com/oladeeayo/pl-catalogue, `gws/xP1.csv`) | En andra modells xP per spelare och match för resten av säsongen. FPL:s spelar-ID, kontrolleras mot namnet | Ingen nyckel. Fritt för icke-kommersiellt bruk med länk och namn. Uppdateras varje vecka | Som ovan |
| **fplcache** (github.com/Randdalf/fplcache, Unlicense) | FPL:s bootstrap-static fyra gånger per dygn sedan 2021. Backtesten tar den sista kopian före varje deadline (högst 3 dygn gammal): status, chance_of_playing, skadenyhet, lagstyrka och ep_next | Bara backtesten (`tools/fplcache.py`). Datan är FPL:s, sparas i `data/raw` och publiceras inte | Backtesten körs som i 4.0, utan nyheter |

## Undersökta men inte integrerade

| Källa | Resultat | Varför inte |
|---|---|---|
| **StrikerAPI** (strikerapi.com) | Kontrollerat på deras egna sidor 2026-12-19. **Gratis:** 500 krediter per månad, ingen kortuppgift, 44 av 45 anrop ingår, historik för de två senaste säsongerna. **Kostnad per anrop:** `get_game` 5 krediter (en match: alla spelares rad med StrikerAPI:s **egen xG och xA** från skottpositioner, skott, skott på mål, skapade chanser, minuter, start), `get_events` 10 (alla skott med position och xG), `get_schedule` 2 (kommande matcher, med deras modells vinstchans och förväntade mål), `get_player_games` 5 per spelare. **Villkor:** personliga projekt är tillåtna, liksom att lagra data, räkna fram egna värden och träna modeller. Inte tillåtet: dela nyckeln, kringgå krediterna, dela rådata vidare som fil eller dataset, skrapa webbplatsen | **Integrerad som valfri källa (steg 2).** `get_game` visade sig sakna xG och xA per spelare (bara per lag), så planeraren använder `get_leaders` för xG och xA: säsongssumma och minuter för de 100 bästa per fält (API:ts gräns, `limit` över 100 ger HTTP 400). Det kostar 2 anrop à 5 krediter per spelad omgång, omkring 40–50 krediter i månaden, och svaret sparas per omgång så att flera körningar inte kostar mer. Spelare utanför topp 100 saknar värde (de får inte 0). Spelarna kopplas till FPL:s ID med namn och lag; StrikerAPI:s lagförkortningar (MNC, NFO) lärs in från spelare med unikt namn, och vid flera möjliga träffar görs ingen koppling. GW16: 142 spelare kopplade. Kräver en egen gratisnyckel (konto på strikerapi.com) och att värden **mcp.strikerapi.com** är tillåten. Nyckeln läses från miljövariabeln `STRIKER_API_KEY` eller GitHub-hemligheten med samma namn, och skrivs aldrig i koden eller på sidan. Rådata hamnar bara i `data/raw`, som inte ligger i det publika repot |
| **xGstats** (xgstats.com) | En webbplats med tabeller, skyttelistor och skottkartor med xG för Premier League 26/27. Inget öppet API (`/api/` är spärrat i robots.txt) | **Villkoren förbjuder skrapning:** "Any other copying, scraping or republishing of the statistics is not allowed." Integreras inte |
| **Openplay** | Hittade inget dataset med det namnet. Närmast: StatsBomb Open Data. Där finns Premier League bara för 2015-16, för icke-kommersiellt bruk | Täcker inte aktuell säsong. Kan bli aktuellt för forskning om skottmodeller, men inte för FPL-prognoser |
| **Onside Arena** (onsidearena.com, 2026-12-30) | Öppen CSV (CC BY 4.0) men bara nästa omgång | Ger inget utöver FPL Cats gratisversion, och villkoren förbjuder skrapning av resten |
| **FPL Forecast** (zaki2993, 2026-12-30) | Publicerar 5 omgångar per spelare, MIT | Modellen bygger på FotMob, vars villkor förbjuder automatisk hämtning |
| **Speglingar av Understat på GitHub** | vaastav har Understat till och med 2024-25, men inte 2025-26 eller 2026-27 | Kopior skapar samma beroende som Understat, och licensen är oklar |
| **FBref, Sofascore, FotMob** | Har egna xG-modeller | Villkoren förbjuder automatisk hämtning. Värdarna är inte tillåtna här |

## Fält i FPL:s API som har undersökts

- **`team/set-piece-notes/`** svarar, men innehåller bara "Check back for additional notes soon". Straff-, hörn- och frisparksordningen finns redan i `bootstrap-static` och används.
- **`price_change_projections`, `price_change_percent` och `price_change_hourly_rate`** finns per spelare men är odokumenterade. Värdena går inte att tolka säkert (`likelihood` 1 och −1 stämmer inte med tecknet på `projected_percent`). De används därför inte. Planeraren behåller sin egen tumregel för prisändringar, och den står som tumregel på sidan.
- **`element-summary/{id}/`** ger samma fält per match som `event/{gw}/live`, plus pris och ägande per omgång. Det hämtas bara för spelare med lite speltid (förra säsongen).
- **`event-status/`** och **`dream-team/{gw}/`** tillför inget för prognoserna.

## FPL-Core-Insights: fält och täckning (2026-27, rader med minuter)

| Fält | Täckning | Används i 4.1 |
|---|---|---|
| xg, total_shots, shots_on_target | 49 % (tomt = inga skott) | Ja, som förut |
| **xa** | 68 % | **Nytt** i statistiken |
| **goals, assists** | 93 % | **Nytt**, som `core_goals` och `core_assists`, skilda från FPL:s |
| touches_opposition_box, chances_created, blocks | 93–94 % | Ja, som förut |
| tackles_won, interceptions, recoveries, clearances | 100 % | Ja, som förut |
| **touches, final_third_passes, accurate_crosses, aerial_duels_won, duels_won, headed_clearances, dribbled_past** | 40–100 % | **Nytt** |
| xgot | 22 % (bara skott på mål) | Ja, som förut |
| saves, xgot_faced, goals_prevented, **saves_inside_box, high_claim, sweeper_actions, goals_conceded** | 6–7 % (bara målvakter) | Nytt: de fyra sista |
| **big_chances_missed** | **0 %** | Var med i 4.0 och visades som 0 för alla. Nu markerad som tom |
| **defensive_contributions, tackles** | **0 %** | Tomma i källan. FPL:s egna fält används |

Fält med samma namn i FPL och FPL-Core-Insights får prefixet `core_` och blandas aldrig ihop.

Källor för undersökningen: [StrikerAPI priser](https://strikerapi.com/pricing), [StrikerAPI villkor](https://strikerapi.com/terms), [StrikerAPI get_game](https://strikerapi.com/docs/get-game), [xGstats villkor](https://xgstats.com/terms), [sportsapis.dev om StrikerAPI](https://sportsapis.dev/apis/strikerapi), [DataHub, English Premier League](https://datahub.io/core/english-premier-league), [StatsBomb open data via KU Leuven](https://github.com/ML-KULeuven/soccer_xg), [TheStatsAPI xG](https://thestatsapi.com/football/xg) (betald, används inte).


## FPL Forecast (github.com/zaki2993/fpl-forecast, MIT): analys och vad som återanvänds

Projektet lästes i sin helhet 2026-12-19 (commit f270524): `fetch`, `build`, `features`, `next_features`, `next_experts`,
`next_model`, `optimize`, `evaluate`, `final_test`, `live`, `chip_test`. MIT-licens, (c) 2026 zakaryae.

| Del | Hur FPL Forecast gör | Bedömning för planeraren |
|---|---|---|
| Modell | Tre "experter" (LightGBM: baseline, en strukturell poängmodell och en startmodell) staplade med vikter per grupp (MV/FÖR och anfall, rotation eller ordinarie) | LightGBM, numpy, pandas och scipy kan inte användas: planeraren ska gå med bara Pythons standardbibliotek. De tränade modellerna finns inte i repot |
| xP per match | Startchans × poäng som startare + (1 − startchans) × poäng som inhoppare. Poängdelarna: mål som andel av lagets väntade mål, Poisson för räddningar (golv(S/3)) och insläppta (golv(G/2)), bonus från mål, assist och nolla | Planeraren gör redan samma uppdelning, med exakt Poisson för räddningar och insläppta (`e_floor_div`). Inget att hämta |
| **Startchans per lag** | Startchanserna villkoras så att varje lag startar exakt 1 målvakt och 10 utespelare (`fixed_places`, Poisson-binomial) | **Återanvänd** som `fixed_places` och `team_starts` i `fpl_planer.py`, omskriven till rent Python med källhänvisning. Backtest: MSE −1,06 % på 2025-26 och bättre alla fyra säsongerna. Påslagen (`TEAM_NORM`) |
| Skador och nyheter | FPL:s chance_of_playing före deadline ur fplcache, 0 % = 0 poäng | Planeraren gör redan detta live. **Återanvänt för backtesten:** fplcache som källa till FPL:s läge före deadline (egen kod) |
| Odds | football-data.co.uk (högst 2 hämtningar i veckan, för privat bruk) och footP (privat) | Används inte: footP är privat, och oddsen tillför en ny beroende källa |
| Matchstatistik | FotMob | **Används inte.** FotMobs villkor förbjuder automatisk hämtning utan skriftligt tillstånd (FPL Forecast skriver det själv) |
| Fem omgångar framåt | Samma modell per match, summerad per omgång | Planeraren har 6–8 omgångar med samma uppdelning |
| Spelar-ID | FPL:s element-id per säsong, en egen ID-tabell mot FotMob | Planeraren använder FPL:s ID. fplcache-kopiornas ID stämmer med vaastav för 99,4 % av raderna (resten: spelare tillagda efter deadline eller lagbyte) |
| Utan dataläckage | Bara data från före deadline, fixturelistan som den såg ut vid deadline, säsonger för träning, validering och sluttest | Samma princip i `tools/backtest.py`. Nu även nyheterna före deadline |
| Utvärdering | Riktiga poäng för en laglig free hit-trupp per omgång, standardfel i block, BETTER/WORSE/CAN'T TELL, A/A-prov | Bra idé, inte införd ännu: CLAUDE.md:s regel (0,5 % lägre fel på valideringssäsongen) gäller. Kandidat till senare |
| Trupp | MILP: 100,0, 2-5-5-3, högst 3 per klubb | Planeraren har redan samma regler (`milp_squad`, open-fpl-solver) |

## Jämförelse av de öppna prognoserna (2026-12-31)

Mätt med `tools/samlad.py`. pl-catalogues prognoser är tagna ur git-historiken, så de är exakt de som var publicerade före varje deadline.

| Omgångar framåt | Vikter (egen / Core / pl-cat. / FPL Cat) | Prov på | MSE egen | MSE samlad | Skillnad |
|---|---|---|---|---|---|
| 1 | 0,30 / 0,20 / 0 / 0,50 | GW12–15 | 5,933 | 5,794 | −2,4 % |
| 1, utan FPL Cat | 0,45 / 0,55 / 0 | GW13–17 | 5,609 | 5,467 | −2,5 % |
| 2 | 0,55 / 0,45 / 0 | GW14–17 | 6,142 | 6,078 | −1,1 % |
| 3 | 0,55 / 0,25 / 0,20 | GW14–17 | 6,368 | 6,288 | −1,2 % |
| 5 | 0,45 / 0,20 / 0,35 | GW15–17 | 6,603 | 6,444 | −2,4 % |

Alla vägs in i samlad xP från 4.3. FPL Cats villkor tillåter det så länge "Projections: FPL Cat model" med länken visas.
