# Överlämning till en ny chatt (2026-12-19)

Läs först **CLAUDE.md** (regler), sedan den här filen och README.md. Svara användaren på svenska.

## Läget

- **FPL-planeraren 4.0 är klar.** Uppdraget "3.1 → 4.0" är genomfört i faserna 1–7, alla godkända av användaren. Vad som ändrats står i ANDRINGAR.md, och testerna i TESTRESULTAT.md.
- **Repo:** `bxx2bsncdp-ux/Fpl_hjarna` (publikt), gren `main`.
- **Sida:** https://bxx2bsncdp-ux.github.io/Fpl_hjarna/ (byggs av `fpl.yml` fyra gånger per dygn).
- **Användaren:** lag-ID står i `fpl_installningar.json`. Huvudliga **ÅsaFPL** (626946). Andra ligor: BaraBen (171609) och HedinJudas (597948).
- **Användaren kör** på iPhone i a-Shell och läser sidan i Safari. Senaste körningen (GW17): Evanilson → Calvert-Lewin, kapten Haaland.

## Öppet

1. **Märkningen `v4.0` finns inte på GitHub.** Den förra sessionen fick inte pusha märkningar (proxyn svarade 403). Användaren skulle skapa den själv under Releases på commit 36bfab3. Kontrollera med `git ls-remote --tags origin`. Försök inte ta dig runt spärren.
2. **Understat är inte testat mot riktig data.** När den förra sessionen försökte hämta Understat från kod nekades det ("Unauthorized Access"). Kringgå inte det. I a-Shell hämtas Understat om `"understat": true`. Saknas den räknar planeraren med 100 % FPL-xG och visar det på sidan.
3. **Sanna prognoser:** prognoser sparas före varje deadline i `data/processed/prognoser/`. `backtest.yml` mäter dem varje tisdag mot ep_next. Det finns ännu inga avslutade omgångar med sparade prognoser, eftersom GW16 spelades 2026-12-19.
4. **Modulindelningen** (förslag från fas 1) är inte gjord. Planeraren är en fil med avsikt. Gör den bara om användaren ber om det.
5. **Kända modellbegränsningar** (BACKTEST.md):
   - Spelare från £7,5 underskattas med 0,5–1 p per omgång.
   - Taket (P90) är för lågt: 8,9 % av utfallen hamnar över P90, mot väntat 7,0 %.
6. **`gjorda_byten`** i `fpl_installningar.json` gäller GW16 och har gått ut. Planeraren ignorerar sådana byten efter deadline (`manual_transfers_valid`).

## Bra att veta

- **Två commits innehåller modellnamnet:** 24033ed och ce0ad6e. Användaren har bestämt att de ska stå kvar. Skriv inte om historiken.
- **SquadPilot** saknar licens. Siffrorna får bara användas lokalt och stängs av i CI (`main()`).
- **Sparad data (`data/raw/`) finns inte i repot.** I GitHub ligger den i Actions-cachen. I en ny container finns ingen sparad data förrän planeraren har körts en gång med nät. Tillåtna värdar i miljön: fantasy.premierleague.com, resources.premierleague.com, understat.com och github-värdarna.
- **vaastav-säsongerna** för kalibrering och backtest hämtas till `data/raw/vaastav/` från raw.githubusercontent.com.
- **Testa sidan** med Playwright, som finns förinstallerad, i 390 och 320 px. Kontrollera sidledsspill, JavaScript-fel och att knappar är minst 44 px.

## Karta över koden (`fpl_planer.py`, cirka 5 450 rader)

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

    python3 -m unittest discover -s tests          # 48 tester, även med python3.9
    python3 fpl_planer.py snabb                    # hel körning (hämtar data)
    FPL_MOCK=data/raw python3 fpl_planer.py snabb  # mot sparade API-svar
    python3 tools/kalibrera.py                     # kalibrering
    python3 tools/backtest.py [--snabb]            # backtest
    cp fpl_planer.py fpl_planer.txt                # håll textkopian lika
