# Datakällor i 4.1

Undersökt 2026-12-19. Alla källor som används är gratis och kräver ingen nyckel.

## Används

| Källa | Vad | Villkor och åtkomst | Om den är nere |
|---|---|---|---|
| **FPL:s API** (fantasy.premierleague.com/api) | Spelare, lag, priser, poäng, minuter, starter, skador, ägande, byten, matcher, statistik per omgång (`event/{gw}/live`), ditt lag och ligan | Öppet API som FPL:s egen app använder. Hämtas högst en gång i timmen, och spelade omgångar sparas för gott | Planeraren kan inte räkna. Sparad kopia används och markeras som gammal |
| **FPL-Core-Insights** (github.com/olbauday/FPL-Core-Insights) | Per spelare och match: xG, xA, xGOT, skott, touches, skapade chanser, defensiva aktioner, målvakter. Per match och lag: xG, npxG, skott, stora chanser, touches i boxen. Cup- och Europamatcher | Öppet dataset på GitHub | Planeraren fortsätter utan. Sidan visar "Saknas" |
| **Understat** (understat.com) | xG, npxG, xA, xGChain och xGBuildup per spelare och säsong. Egen xG-modell | Inget officiellt API, så sidan läses som en webbläsare och högst en gång per omgång. Valfri | Används inte. En gammal kopia används aldrig som aktuell data. Sidan visar datum för senaste lyckade hämtning |
| **vaastav/Fantasy-Premier-League** (GitHub, MIT) | Tidigare säsonger för kalibrering och backtest | Öppet dataset | Kalibrering och backtest kan inte köras om |

## Undersökta men inte integrerade

| Källa | Resultat | Varför inte |
|---|---|---|
| **StrikerAPI** | En oberoende recension (sportsapis.dev) uppger en gratisnivå på 500 krediter per månad utan kort, där ett anrop kostar 1–10 krediter. Täcker uppställningar, skottpositioner med xG och odds | Kräver konto och API-nyckel. 500 krediter räcker inte till omkring 600 spelare varje omgång. Värdarna strikerapi.com och api.strikerapi.com är inte tillåtna i den här miljön, så varken dokumentationen, gratisnivån eller täckningen av Premier League kunde verifieras. Ingen integration byggs mot ett API som inte kan provas |
| **xGstats** | Hittade ingen tjänst med det namnet. Värden xgstats.com är inte tillåten här | Inget att verifiera |
| **PL Catalogue** | Hittade inget dataset med det namnet. Närmast: datahub.io (Football-Data.co.uk, matchresultat utan xG) och OpenML (äldre spelarbetyg) | Inget som tillför något utöver det som redan finns |
| **Openplay** | Hittade inget dataset med det namnet. Närmast: StatsBomb Open Data. Där finns Premier League bara för 2015-16, för icke-kommersiellt bruk | Täcker inte aktuell säsong. Kan bli aktuellt för forskning om skottmodeller, men inte för FPL-prognoser |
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

Källor för undersökningen: [sportsapis.dev om StrikerAPI](https://sportsapis.dev/apis/strikerapi), [DataHub, English Premier League](https://datahub.io/core/english-premier-league), [StatsBomb open data via KU Leuven](https://github.com/ML-KULeuven/soccer_xg), [TheStatsAPI xG](https://thestatsapi.com/football/xg) (betald, används inte).
