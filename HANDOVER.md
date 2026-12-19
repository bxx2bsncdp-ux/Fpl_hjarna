# Överlämning till en ny chatt (2026-12-19, 4.1)

Läs först **CLAUDE.md** (regler), sedan den här filen och README.md. Svara användaren på svenska.

## Läget

- **FPL-planeraren 4.1 ligger på `main`** och bygger sidan. En ny genomgång startas med GRANSKA_IGEN.md. Vad som ändrats står i ANDRINGAR.md ("Ändringar i 4.1"), testerna i TESTRESULTAT.md, källorna och FPL Forecast-analysen i KALLOR.md, granskningen i GRANSKNING_4.1.md.
- **Repo:** `bxx2bsncdp-ux/Fpl_hjarna` (publikt).
- **Sida:** https://bxx2bsncdp-ux.github.io/Fpl_hjarna/ (byggs av `fpl.yml` fyra gånger per dygn från `main`).
- **Användaren:** lag-ID står i `fpl_installningar.json`. Huvudliga **ÅsaFPL** (626946). Andra ligor: BaraBen (171609) och HedinJudas (597948).
- **Användaren kör** på iPhone i a-Shell och läser sidan i Safari.

## Öppet

1. **4.1 är sammanslagen med `main`** (c5d975f).
2. **Hemligheterna `FPLCAT_API_KEY` och `STRIKER_API_KEY`** ligger som Repository secrets (inte i en miljö) och når fram: FPL Cat ger 6 omgångar, StrikerAPI drar 10 krediter per spelad omgång. Lokalt ligger nycklarna i `.env.local` och `.striker_nyckel` (ignoreras av git). Miljön `github-pages` används för publiceringen och får inte tas bort.
3. **FPL Cat:s villkor:** sidan är publik, så "Projections: FPL Cat model" med en vanlig länk till fplcat.com måste stå där siffrorna visas (källtabellen, spelardetaljen, Analys, sidfoten). Ber användaren om att ta bort den: påminn först om att det är ett villkor.
4. **FPL Cat i xP:** på GW6–10 2026-27 hade FPL Cat lägre fel än vår modell (MSE 5,73 mot 5,86). En blandning kan inte prövas enligt regeln förrän det finns FPL Cat-data för en valideringssäsong. Följ upp med `/record` och de sparade prognoserna (`fplcat` i `xp_gw*.json`).
5. **Märkningen `v4.0`** fanns inte på GitHub senast. Kontrollera med `git ls-remote --tags origin`.
6. **Understat** svarar "We will come back soon". Planeraren fortsätter utan och visar det.
7. **Kvarvarande modellbegränsningar** (BACKTEST.md): spelare från £7,5 underskattas, taket (P90) är för lågt (8,1 % över P90 mot väntat 6,2 % på 2025-26), nyförvärv med 0 minuter får xP 0, EP_BLEND och WC-värdet är antaganden.
8. **Idéer från FPL Forecast** som inte är införda: utvärdering med en free hit-trupps riktiga poäng och standardfel i block (BETTER/WORSE/CAN'T TELL).

## Bra att veta

- **Två commits innehåller modellnamnet:** 24033ed och ce0ad6e. Användaren har bestämt att de ska stå kvar. Skriv inte om historiken.
- **SquadPilot** saknar licens. Siffrorna får bara användas lokalt och stängs av i CI (`main()`).
- **Sparad data (`data/raw/`) finns inte i repot.** I GitHub ligger den i Actions-cachen. I en ny container finns ingen sparad data förrän planeraren har körts en gång med nät. Tillåtna värdar i miljön: fantasy.premierleague.com, resources.premierleague.com, understat.com, strikerapi.com, fplcat.com och github-värdarna. fplcache-kopiorna för backtesten hämtas med `python3 tools/fplcache.py` (kräver git).
- **vaastav-säsongerna** för kalibrering och backtest hämtas till `data/raw/vaastav/` från raw.githubusercontent.com.
- **Testa sidan** med Playwright, som finns förinstallerad, i 390 och 320 px. Kontrollera sidledsspill, JavaScript-fel och att knappar är minst 44 px.

## Karta över koden (`fpl_planer.py`, cirka 6 150 rader)

| Del | Funktion |
|---|---|
| Hämtning, cache, källstatus | `fetch`, `fetch_csv`, `fetch_json_url`, `src_log`, `SOURCES`, `NET` |
| Data och regler | `load_all` (bootstrap, matcher, ditt lag, fria byten), `apply_manual_transfers` |
| Valfria källor | `load_cups`, `load_core`, `build_stats`, `load_understat`, `load_squadpilot` |
| Modell | `team_ratings`, `player_features`, `fixture_dist`, `project`, `uncertainty` |
| Liga | `load_rivals`, `simulate_league` |
| Byten och chips | `simulate`, `autosub_exact`, `captain_exact`, `plan_variants`, `run_solver` (open-fpl-solver), `chip_values`, `assign_chips` |
| Sidan | `CSS`, `JS` (flikar, spelardetalj, Transfers, Spelare), `page_data` (JSON), `build_report`, `sources_html` |
| Körning | `main` |

## Kommandon

    python3 -m unittest discover -s tests          # 89 tester, även med python3.9
    python3 fpl_planer.py snabb                    # hel körning (hämtar data)
    FPL_MOCK=data/raw python3 fpl_planer.py snabb  # mot sparade API-svar
    python3 tools/kalibrera.py                     # kalibrering
    python3 tools/backtest.py [--snabb]            # backtest
    cp fpl_planer.py fpl_planer.txt                # håll textkopian lika
