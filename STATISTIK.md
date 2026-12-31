# Statistik som FPL-planeraren använder

**xP** = statistiken påverkar de förväntade poängen och därmed planen.
**Visas** = statistiken visas på sidan men ändrar inte xP.

## FPL:s API

### Spelare (`bootstrap-static` → `elements`)

| Fält | Används till |
|---|---|
| `expected_goals`, `expected_assists` | xP: mål- och assisttakt per 90 minuter (85 % xG/xA, 15 % faktiska mål/assist). xG blandas med Understat, se nedan |
| `goals_scored`, `assists` | xP: 15 % av mål- och assisttakten |
| `bps` | xP: BPS per 90 översätts till förväntad bonus per 90 (tabell kalibrerad på vaastav). Väger 60 % av bonusen (`vikter.bps_bonus`) |
| `bonus` | xP: bonuspoäng per 90, väger 40 % av bonusen |
| `expected_goals_conceded` | xP: målvakter och försvarare. Spelarens xGC per 90 väger 50 % mot lagets försvar vid nollchans och insläppta mål (`vikter.xgc_spelare`). Under 450 minuter krymps den mot lagets värde (`vikter.xgc_krymp_min`) |
| `clean_sheets` | Kontroll, inte xP: modellens förväntade nollor i spelade matcher jämförs med faktiska nollor per lag (`data/processed/nollkontroll.json`) |
| `saves` | xP: räddningar per 90 (målvakter) |
| `yellow_cards`, `red_cards` | xP: kortavdrag per 90, och risk för avstängning när en spelare är ett gult från avstängning |
| `defensive_contribution` | xP: andel matcher över gränsen för +2 (försvarare 10, mittfältare och anfallare 12) |
| `minutes`, `starts` | xP: startchans och minuter per start |
| `ep_next` | xP: väger 15 % i nästa omgång. Sparas också i prognosfilen |
| `ep_this` | Sparas i prognosfilen (för träffsäkerhet) |
| `status`, `chance_of_playing_next_round`, `news` | xP: chans att vara tillgänglig, och datum för återkomst ur nyhetstexten |
| `penalties_order` | xP: förste straffskytt får lagets straff-xG |
| `direct_freekicks_order`, `corners_and_indirect_freekicks_order` | Visas: fasta situationer i Statistik |
| `now_cost`, `cost_change_start` | Pris, budget och säljpris |
| `selected_by_percent` | Ägande, difs och troliga kaptener hos rivaler |
| `transfers_in_event`, `transfers_out_event` | Visas: nettoköp och trolig prisändring i natt |
| `element_type`, `team`, `web_name`, `first_name`, `second_name`, `code` | Position, lag, namn, tröja och koppling till Understat |

### Lag (`bootstrap-static` → `teams`)

| Fält | Används till |
|---|---|
| `strength_attack_home/away`, `strength_defence_home/away` | xP: utgångsläge för lagstyrkan (krymps mot det) |
| `strength_overall_home/away` | xP: reserv när anfall- och försvarsvärdena är 0 (som den här säsongen) |
| `name`, `short_name`, `code` | Namn och klubbmärke |

### Omgångar (`bootstrap-static` → `events`)

| Fält | Används till |
|---|---|
| `deadline_time`, `is_next`, `is_current`, `finished`, `data_checked` | Vilken omgång som planeras, och när data är färdig |
| `most_captained` | Världens mallkapten (påverkar rivalernas troliga kaptener) |

### Matcher (`fixtures`)

| Fält | Används till |
|---|---|
| `team_h_score`, `team_a_score` | xP: lagstyrka (35 % mål, 65 % xG) |
| `event`, `team_h`, `team_a`, `kickoff_time`, `finished` | Matchschema, blank- och dubbelomgångar, vila mellan matcher |
| `team_h_difficulty`, `team_a_difficulty` | xP: reserv om lagstyrkan inte går att räkna |

### Poäng per match (`event/{gw}/live`; modellen använder de 10 senaste, statistikdatabasen alla)

| Fält | Används till |
|---|---|
| `expected_goals`, `expected_assists`, `goals_scored`, `assists`, `bonus`, `bps`, `expected_goals_conceded`, `saves`, `yellow_cards`, `red_cards`, `defensive_contribution`, `minutes` | xP: samma takter som ovan, viktade mot de senaste omgångarna |
| `starts` | xP: startchans (senaste omgångarna väger mest) |
| `minutes` | xP: minuter per start, andel starter med 60+ min, chans att hoppa in |
| `expected_goals` (summerat per lag) | xP: lagens anfall och försvar |
| `total_points` | Träffsäkerhet: utfall att jämföra prognoserna med |

### Förra säsongen (`element-summary/{id}` → `history_past`)

| Fält | Används till |
|---|---|
| `expected_goals`, `expected_assists`, `goals_scored`, `assists`, `bonus`, `bps`, `saves`, `yellow_cards`, `defensive_contribution`, `minutes` | xP: utgångsläge för spelare med under 450 minuter i år |

### Ditt lag

| Källa och fält | Används till |
|---|---|
| `entry/{id}/history` → `current` (`event_transfers`, `event_transfers_cost`, `points`), `chips` | Fria byten, chips kvar, poäng per omgång |
| `entry/{id}/transfers` → `element_in`, `element_out`, `element_in_cost`, `element_out_cost`, `event` | Inköpspriser (säljpris) och byten som redan är gjorda |
| `entry/{id}/event/{gw}/picks` → `picks`, `active_chip`, `entry_history.bank` | Truppen och banken |
| `entry/{id}` → `leagues.classic` | Dina ligor och din placering |

### Ligan och rivalerna

| Källa och fält | Används till |
|---|---|
| `leagues-classic/{id}/standings` → `entry`, `entry_name`, `player_name`, `total`, `rank` | Tabellen och ligasimuleringen |
| Rivalernas `picks` → `element`, `is_captain`, `multiplier`, `active_chip` | Effektivt ägande (EO), hot och vapen, kaptensvanor de senaste 5 omgångarna |

## FPL-Core-Insights

| Fil och fält | Används till |
|---|---|
| `playermatchstats.csv` → `xg`, `penalties_scored`, `penalties_missed`, `minutes_played` | xP: straffar flyttas från tidigare skytt till nuvarande. Visas: npxG/90 |
| `playermatchstats.csv` → `touches_opposition_box` | xP: justerar xG-utgångsläget för spelare med under 450 minuter. Visas: Box/90 |
| `playermatchstats.csv` → `xgot` | Visas: xGOT/90 |
| `playermatchstats.csv` → `goals_prevented` | Visas: målvakternas räddade mål över förväntat |
| `matches.csv` → `home_xg_set_play`, `away_xg_set_play`, `finished` | Visas: fasta situationer per lag |
| `fixtures.csv` (per omgång) → `kickoff_time`, `tournament`, `home_team`, `away_team` | Visas: cup- och Europamatcher högst 4 dagar före ligamatchen. Påverkar xP via kortare vila |
| Europa-turneringarnas `playermatchstats.csv` → `minutes_played` | Visas: taggen "Europa i veckan" |

## Understat

| Fält | Används till |
|---|---|
| `npxG`, `time` | xP: mål-takten = 50 % FPL:s xG (utan spelarens egna straffar) + 50 % Understats npxG (`vikter.understat_xg`). Straff-xG läggs till separat som tidigare. Understat väger mindre för spelare med få minuter (vikt × minuter / (minuter + 270)) |
| `xG` | xP: används i stället för `npxG` om straffdatan från FPL-Core-Insights saknas, så att straffar varken räknas dubbelt eller försvinner |
| `xGChain`, `xGBuildup` | Visas: xGChain/90 och xGBuild/90 i Statistik |
| `player_name`, `team_title` | Koppling till FPL-spelare. Spelare med speltid som saknar koppling får 100 % FPL-xG och listas i `data/raw/understat_utan_xg.txt` |

## Vikter i `fpl_installningar.json` → `vikter`

| Nyckel | Standard | Betyder |
|---|---|---|
| `bps_bonus` | 0.6 | Andel av bonusen från BPS |
| `xgc_spelare` | 0.5 | Andel av insläppta mål från spelarens egen xGC (MV och FÖR) |
| `xgc_krymp_min` | 450 | Minuter under vilka spelarens xGC krymps mot lagets |
| `understat_xg` | 0.5 | Andel av mål-takten från Understat |

Saknas ett fält eller en källa används beräkningen från före ändringen, med en varning i körningen.

## Spelregler från FPL (inte statistik, men styr poängen)

`bootstrap-static` → `game_config.scoring`: poängregler per position för: mål, assist, nolla, insläppta mål, räddningar, defensiva bidrag, bonus och kort. Testas mot en kopia i `tests/fixtures/`.

`bootstrap-static` → `game_settings`: `squad_team_limit` (max 3 per klubb), `max_extra_free_transfers` (4, alltså max 5 fria byten), `transfers_sell_on_fee`.

`bootstrap-static` → `chips`: chipfönstren (`start_event`, `stop_event`).

Antaganden som inte finns i API:t: minuspoäng −4 per extra byte (`HIT_COST`), defensiva bidrag 10/12 för +2 (`DC_THRESHOLD`), gula kort med avstängning efter 5 kort t.o.m. lagets 19:e ligamatch och 10 kort t.o.m. 32:a (`YC_RULES`).

## Kalibrering (`tools/kalibrera.py`, vaastav/Fantasy-Premier-League)

| Fält i `merged_gw.csv` | Används till |
|---|---|
| `expected_goals`, `expected_assists`, `minutes` | Formvikt och krympning för xG/xA-takten |
| `starts`, `minutes` | Vikt för startchansen |
| `expected_goals` (per lag och match), `was_home`, `fixture`, `opponent_team` | Vikt för lagstyrkan |
| `total_points` | Spridningen i ligasimuleringen |
| `bps`, `bonus`, `minutes` | Tabellen BPS per 90 → bonus per 90 (BPS-takt före omgången mot bonus i omgången) |
| `element`, `position`, `team`, `GW` | Koppling och ordning |

`xP` i den datan används inte: den sparas efter omgången och skulle läcka facit.

## Statistikdatabas (`data/raw/statistik.json`, ny i 3.3, utbyggd i 4.1)

Byggs vid varje körning för spelare med minuter. Påverkar inte xP. Visas i spelardetaljen ("Statistik per källa") och i Analys ("Lagstatistik").
Fönster: senaste **3 / 4 / 5 / 6** omgångar som spelarens lag spelat, **säsong**, **hemma** och **borta**
(hemma/borta bara för omgångar med en match). Varje fönster har `omg`, `min`, totaler (`tot`) och per 90 (`p90`).
Per 90 räknas på källans egna minuter: FPL:s minuter för FPL-fält och Core-minuterna för Core-fält.
**Startchans, vikt för senaste omgångarna (4.1):** `START_RECENT_W` är 0,5 (var 0,75). Backtesten med FPL:s läge före deadline valde 0,5 på 2023-24 och 2024-25, och valideringsfelet på 2025-26 blev 0,56 % lägre (5,857 → 5,824). Värdet sparas i `data/processed/kalibrering.json` och läses vid start.

**Startchans per lag (4.1):** `TEAM_NORM = True`. Startchansen gånger tillgängligheten villkoras per lag och omgång så att varje lag startar exakt 1 målvakt och 10 utespelare (Poisson-binomial, `fixed_places`, metod från FPL Forecast). Spelare med 0 % tillgänglighet påverkas inte, men lämnar plats åt lagkamraterna. Tak 0,97. Godkänd i backtest: MSE −1,06 % på 2025-26.

**Nyförvärv (4.1.1):** spelare vars `team_join_date` (FPL) ligger efter deadline i GW1. Startchansen räknas bara på klubbens matcher sedan omgången då han kunde spela (samma vägning med `START_RECENT_W`), krympt mot en förhandsbedömning som väger `NEW_K` = 3 matcher:

- förra säsongen i PL (`history_past`, bara säsongen innan): starter + `NEW_SHRINK` (10) × nivån, delat med lagets matcher (en per omgång, 38) + 10. Nivån = snittet av startandel för spelare i samma position och prisklass (< £5,0, £5,0–7,4, £7,5–9,9, £10,0+) som varit i klubben hela säsongen
- utan förra säsongen: `NEW_LOW` (0,5) × nivån från `NEW_LOW_COST` (£5,0), annars 0 (billigaste prisklassen är oftast unga spelare)
- minuter per start från förra säsongen (45–90), annars 80
- takt per 90 (xG, xA, mål, assist, bonus, räddningar, kort, defensiva bidrag, BPS) från förra säsongen om han spelade minst 450 min, gånger 0,85 och med dubbla låtsasminuter som andra med förra säsongen. Annars snittet för positionen och prisklassen (spelare med minst 450 min)
- lagjustering av xG, xA, mål och assist: (nya lagets anfallsstyrka / gamla lagets)^`NEW_TEAM_EXP` (0,5), begränsad till 0,67–1,5. Förra säsongen: mål per match mot ligasnittet ur vaastav (uppflyttat lag: årets styrka). Byte inom PL under säsongen: årets lagstyrka
- osäkerheten (`n90`): förhandsdatan räknas bara till `NEW_N90` (0,5), så golv och tak blir bredare
- märks "Ny" och "Nyförvärv / lite underlag" på sidan så länge han har under 450 minuter i nya klubben

`NEW_K`, `NEW_LOW`, `NEW_SHRINK`, `NEW_TEAM_EXP` och `NEW_N90` är antaganden. `NEW_LOW_COST` valdes på träningssäsongerna. Backtest (BACKTEST.md del 6): valideringsfelet 2025-26 −0,13 %, nyförvärv −1,4 %.

**Samlad xP (4.3):** egen modell vägs ihop med Core-prognos, pl-catalogue och FPL Cat (`BLEND`, `blend_models`). Vikterna beror på hur många omgångar framåt det gäller och vilka källor som finns:

| Omgångar framåt | Vikter (egen / Core / pl-cat. / FPL Cat) | Prov på | MSE egen | MSE samlad | Skillnad |
|---|---|---|---|---|---|
| 1 | 0,30 / 0,20 / 0 / 0,50 | GW12–15 | 5,933 | 5,794 | −2,4 % |
| 1, utan FPL Cat | 0,45 / 0,55 / 0 | GW13–17 | 5,609 | 5,467 | −2,5 % |
| 2 | 0,55 / 0,45 / 0 | GW14–17 | 6,142 | 6,078 | −1,1 % |
| 3 | 0,55 / 0,25 / 0,20 | GW14–17 | 6,368 | 6,288 | −1,2 % |
| 5 | 0,45 / 0,20 / 0,35 | GW15–17 | 6,603 | 6,444 | −2,4 % |

Mät om med `python3 tools/samlad.py`.

StrikerAPI (`st_xg`, `st_xa`, valfri) finns bara i fönstret **säsong**, per 90 på StrikerAPI:s egna minuter, och bara för de 100 bästa per fält.

**Källspårning (4.1).** Filen innehåller:
- `falt`: för varje fält källan, typen (`observerad` eller `beräknad`), täckningen i källan och hur beräknade fält räknas.
- `kallor`: status, senaste hämtning och felmeddelande per källa, och för Understat datum för senaste lyckade hämtning.
- `per_omgang`: värden per spelare och omgång, som historik.
- `lag`: lagstatistik.
- `tomma_falt`: fält som är tomma i källan den här säsongen. De tas inte med, så att de inte ser ut som 0.

Identifierare är FPL:s spelar-ID och lag-ID. FPL-Core-Insights använder samma ID. Understat kopplas via namn och lag. Vid flera möjliga träffar kopplas ingen, så det blir inga dubbla spelare.

| Källa | Fält | Kategori |
|---|---|---|
| FPL `event/{gw}/live` (alla spelade omgångar) | `minutes`, `starts`, `goals_scored`, `assists`, `expected_goals`, `expected_assists`, `expected_goal_involvements`, `expected_goals_conceded`, `goals_conceded`, `clean_sheets`, `saves`, `bonus`, `bps`, `defensive_contribution`, `tackles`, `clearances_blocks_interceptions`, `recoveries`, `yellow_cards`, `red_cards`, `total_points` | Offensivt, defensivt, speltid, målvakter |
| FPL-Core-Insights `playermatchstats.csv` | `xg`, `xa`, `total_shots`, `shots_on_target`, `xgot`, `chances_created`, `touches_opposition_box`, `touches`, `final_third_passes`, `accurate_crosses`, `tackles_won`, `interceptions`, `recoveries`, `blocks`, `clearances`, `headed_clearances`, `aerial_duels_won`, `duels_won`, `dribbled_past`, `xgot_faced`, `goals_prevented`, `saves_inside_box`, `high_claim`, `sweeper_actions`, och med prefix `core_goals`, `core_assists`, `core_goals_conceded`, `core_tackles` | Offensivt, defensivt, målvakter |
| Understat (bara när hämtningen lyckats den här omgången) | `us_xg`, `us_npxg`, `us_xa`, `us_shots`, `us_key_passes`, `us_xgchain`, `us_xgbuildup` (säsong) | Offensivt, egen xG-modell |
| Beräknat | `npxg` = Core `xg` − 0,76 × straffar. `core_xgi` = Core `xg` + `xa`. `dc_chans` = andel matcher där DC-gränsen nåddes | Offensivt, defensivt |

**Lagstatistik (`lag`, ny i 4.1).** Snitt per match för senaste 4 och 6 matcher, säsong, hemma och borta. Matcher utan värde räknas inte in, och `n` visar antalet matcher med värde när något saknas.

| Källa | Fält (för och emot) |
|---|---|
| FPL `fixtures` | mål, insläppta mål, nolla |
| FPL-Core-Insights `matches.csv` | `expected_goals_xg`, `non_penalty_xg`, `xg_open_play`, `xg_set_play`, `xg_on_target_xgot`, `total_shots`, `shots_on_target`, `shots_inside_box`, `shots_outside_box`, `big_chances`, `big_chances_missed`, `touches_in_opposition_box` |

**Tomma i källan 2026-27:** Core `big_chances_missed` (per spelare), `defensive_contributions` och `tackles`. FPL:s egna `defensive_contribution` och `tackles` används.

**Saknas per spelare:** skott i och utanför boxen och stora chanser skapade (finns bara på lagnivå), straffansvar utöver FPL:s `penalties_order`, skadehistorik.

## Osäkerhet per spelare (ny i 3.3)

Varje spelare och match får en hel poängfördelning, inte bara ett snitt:

- **Delar:** mål, assist, nolla, insläppta, räddningar, DC, bonus och kort. Varje del är en Poisson- eller ja/nej-fördelning med samma snitt som i xP.
- **Bonus hänger ihop med mål, assist och nolla (3.4):** sannolikheten för 0/1/2/3 bonus beror på position, antal mål+assist (0–3) och om nollan hölls, enligt en tabell från vaastav (matcher med 60+ min). Tabellen skalas så att snittet blir modellens bonus. Godkänd i backtesten (se BACKTEST.md).
- **Speltid:** fyra scenarier blandas: spelar inte, hoppar in (22 min), startar men under 60 min, startar 60+. Frånvaro (skada, avstängning) läggs till som 0 poäng.
- **Osäker takt:** spelare med lite underlag får bredare fördelning. Antalet förväntade händelser (xG + xA per 90 × antal 90-minuterspass) styr hur säker takten är (gammafördelning, 7 punkter).
- **Ut:** P10 (golv), median, P90 (tak), chans till 10+ och chans till 2+, per omgång och för hela horisonten.
- **Etiketter:** Säker (2+ minst 85 %), Tak (10+ minst 6 %), Säker + tak (båda), Chansning (2+ under 75 % men 10+ minst 4 %). Gränserna är beskrivande, inte kalibrerade.
- **Begränsning:** utom bonus antas delarna oberoende inom en match. Backtesten visar att chansen till 10+ fortfarande underskattas något (cirka 2,2 % mot 3,0 % i utfallet 2025-26). FPL:s ep_next och SquadPilot blandas in i xP men inte i fördelningen. Spridningen (varians/xP 2,35) ligger under övre gränsen 3,44 från kalibreringen. Om P10/P90 träffar rätt prövas i fas 4.

## Byten, lag och chips (ny i 3.5)

| Källa och fält | Används till |
|---|---|
| `entry/{id}/transfers` → `element_in`, `element_out`, `element_in_cost`, `element_out_cost`, `event` | Logg över dina byten: poäng för köpt mot såld spelare (från `event/{gw}/live` → `total_points`, bara klara omgångar). Free Hit-veckor räknas inte |
| `bootstrap-static` → `elements` → `cost_change_event`, `cost_change_start` | Priser: bekräftade ändringar (FPL), visas skilt från den egna trenden |
| `bootstrap-static` → `elements` → `transfers_in_event`, `transfers_out_event`, `selected_by_percent` | Pristrend (uppskattning, FPL:s algoritm är inte offentlig) |
| Poängfördelningen (`var`, `p90`) | Plan B (avdrag 0,06 per poäng² varians) och plan C (35 % av taket över snittet × (1 − ägande i ligan)) |
| Chans att inte spela (`p0`) per spelare | Exakta automatiska byten (upp till 256 scenarier) och vicekaptenens täckning |

Regler som inte står i API:t och därför är antaganden i koden: värdet av sparade byten (1,3 för det första, sedan × 0,7 per extra), att spelarnas frånvaro är oberoende av varandra, och att FPL:s automatiska byten behandlar startspelarna i ordningen MV, FÖR, MIT, ANF.

## Backtest (`tools/backtest.py`, ny i 3.4)

Planerarens egen modell körs omgång för omgång på 2023-24 till 2026-27 (vaastav), med bara data från före varje omgång.
Resultat i `BACKTEST.md` och `data/processed/backtest.json`. Godkända ändringar sparas under `backtest` i `kalibrering.json`.

| Mått | Fält i utfallet |
|---|---|
| MAE, RMSE, bias, rangkorrelation | `total_points` |
| Brier start / 0 minuter, fel i minuter | `starts`, `minutes` |
| Täckning P10–P90, Brier 10+ | `total_points` |
| Kaptensval bland de 20 mest valda | `selected`, `total_points` |
| BPS-tabell 2026-27 | `bps`, `bonus`, `minutes` från FPL:s `event/{gw}/live` |

Sparade prognoser (`data/processed/prognoser/xp_gw*.json`) innehåller från 3.4 även `pstart`, `p0`, `em` och `unc` (P10, median, P90, 10+), så att samma mått kan räknas på sanna prognoser.

## Hämtas men används inte i xP

- FPL-Core-Insights `playermatchstats.csv`: allt utom `xg`, straffar, `touches_opposition_box` och `minutes_played` finns i statistikdatabasen men påverkar inte xP. Varje nytt fält måste först visa i backtesten att det gör prognoserna bättre.
- FPL-Core-Insights `matches.csv`: lagstatistiken påverkar inte lagstyrkan i modellen.
- Understat: `xA`, `shots`, `key_passes`, `xGChain`, `xGBuildup` visas men påverkar inte xP.
- SquadPilot: allt (avstängt, repot saknar licens).
