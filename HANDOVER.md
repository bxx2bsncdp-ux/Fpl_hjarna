# Överlämning till en ny chatt (2026-12-31, 5.0)

Läs först **CLAUDE.md** (regler), sedan den här filen och README.md. Svara användaren på svenska.

## Läget

- **FPL-planeraren 5.0** är byggd på grenen `ui/ny-app`. 4.3 ligger på `main` och bygger sidan tills grenen slås ihop. Vad som ändrats står i ANDRINGAR.md, testerna i TESTRESULTAT.md, källorna i KALLOR.md och granskningen i GRANSKNING_4.1.md.
- **Repo:** `bxx2bsncdp-ux/Fpl_hjarna` (publikt).
- **Sida:** https://bxx2bsncdp-ux.github.io/Fpl_hjarna/ (byggs av `fpl.yml` fyra gånger per dygn från `main`).
- **Användaren:** lag-ID står i `fpl_installningar.json`. Huvudliga **ÅsaFPL** (626946). Andra ligor: BaraBen (171609) och HedinJudas (597948).
- **Planeraren körs bara i GitHub Actions** och sidan läses på GitHub Pages (iPhone, Safari). a-Shell används inte längre.

## Öppet

1. **4.1 är sammanslagen med `main`** (c5d975f).
2. **Hemligheterna `FPLCAT_API_KEY` och `STRIKER_API_KEY`** ligger som Repository secrets (inte i en miljö) och når fram: FPL Cats Pro-provperiod gick ut 2026-12-29, så nyckeln ger nu gratisversionen (1 omgång). Med Pro ger samma nyckel 6 omgångar igen. StrikerAPI drar 10 krediter per spelad omgång. Lokalt ligger nycklarna i `.env.local` och `.striker_nyckel` (ignoreras av git). Miljön `github-pages` används för publiceringen och får inte tas bort.
3. **FPL Cat:s villkor:** sidan är publik, så "Projections: FPL Cat model" med en vanlig länk till fplcat.com måste stå där siffrorna visas (källtabellen, spelardetaljen, Analys, sidfoten). Ber användaren om att ta bort den: påminn först om att det är ett villkor.
4. **Samlad xP (4.3):** egen modell, Core-prognos, pl-catalogue och FPL Cat vägs ihop i `blend_models` med vikterna i `BLEND`. Mät om med `python3 tools/samlad.py` när fler omgångar är spelade (resultat i `data/processed/samlad.json`). Valideringssäsongen 2025-26 går inte att använda, för de öppna prognoserna finns bara för 2026-27.
5. **Märkningen `v4.0`** fanns inte på GitHub senast. Kontrollera med `git ls-remote --tags origin`.
6. **Understat** svarar "We will come back soon". Planeraren fortsätter utan och visar det.
7. **Kvarvarande modellbegränsningar** (BACKTEST.md): spelare från £7,5 underskattas (bias +0,4–0,5 p på 2025-26), taket (P90) är för lågt (7,4 % över P90 mot väntat 6,0 % på 2025-26), EP_BLEND och WC-värdet är antaganden. Nyförvärv (M1) är åtgärdat i 4.1.1, men parametrarna NEW_K, NEW_LOW, NEW_SHRINK och NEW_TEAM_EXP är antaganden.
8. **Idéer från FPL Forecast** som inte är införda: utvärdering med en free hit-trupps riktiga poäng och standardfel i block (BETTER/WORSE/CAN'T TELL).

9. **Core-prognos och pl-catalogue** (4.2) drivs av privatpersoner och kan försvinna. Prognoserna sparas per omgång (`prog_core`, `prog_plcat` i `xp_gw*.json`) och jämförs under Analys, Modellen. En gammal kopia vägs inte in.
10. **Risknivåerna** (4.3): Säker, Balans och Chans är plan B, A och C. Alla räknas i varje körning och väljs på sidan (sparas i webbläsaren, `fpl-risk`). `HIT_CAP_C`, `RISK_B`, `UP_C` och `RISK_MIN_PCT` är val eller antaganden. Rådet (`risk_call`) bygger på ligasimuleringen utan rivalernas byten och chips.

## Bra att veta

- **Två commits innehåller modellnamnet:** 24033ed och ce0ad6e. Användaren har bestämt att de ska stå kvar. Skriv inte om historiken.
- **SquadPilot** saknar licens. Siffrorna får inte publiceras, och källan stängs av i CI (`main()`), så den används inte.
- **Sparad data (`data/raw/`) finns inte i repot.** I GitHub ligger den i Actions-cachen. I en ny container finns ingen sparad data förrän planeraren har körts en gång med nät. Tillåtna värdar i miljön: fantasy.premierleague.com, resources.premierleague.com, understat.com, strikerapi.com, fplcat.com och github-värdarna. fplcache-kopiorna för backtesten hämtas med `python3 tools/fplcache.py` (kräver git).
- **vaastav-säsongerna** för kalibrering och backtest hämtas till `data/raw/vaastav/` från raw.githubusercontent.com (merged_gw, fixtures och players_raw). Planeraren hämtar också förra säsongens teams, players_raw och fixtures för nyförvärvens lagjustering.
- **Testerna** körs av `tester.yml` vid varje push som ändrar koden.
- **Testa sidan** med Playwright, som finns förinstallerad, i 390 och 320 px. Kontrollera sidledsspill, JavaScript-fel och att knappar är minst 44 px.

## Karta över koden (`fpl_planer.py`, cirka 6 400 rader)

| Del | Funktion |
|---|---|
| Hämtning, cache, källstatus | `fetch`, `fetch_csv`, `fetch_json_url`, `src_log`, `SOURCES`, `NET` |
| Data och regler | `load_all` (bootstrap, matcher, ditt lag, fria byten), `apply_manual_transfers` |
| Valfria källor | `load_cups`, `load_core`, `build_stats`, `load_understat`, `load_squadpilot` |
| Modell | `team_ratings`, `player_features`, `fixture_dist`, `project`, `uncertainty` |
| Nyförvärv | `join_gws`, `load_history`, `hist_entry`, `load_prev_teams`, `new_team_factors` |
| Andra modeller | `load_fplcat`, `load_alt`, `alt_models`, `blend_models`, `second_opinion` |
| Liga | `load_rivals`, `simulate_league`, `risk_call`, `risk_bar`, `lage_html` |
| Byten och chips | `simulate`, `autosub_exact`, `captain_exact`, `plan_variants`, `run_solver` (open-fpl-solver), `chip_values`, `assign_chips` |
| Delar per risknivå | `plan_parts`, `by_level` |
| Sidan | `CSS`, `JS` (flikar, spelardetalj, Transfers, Spelare), `page_data` (JSON), `build_report`, `stat_rows`, `sources_html` |
| Körning | `main` |

## Kommandon

    python3 -m unittest discover -s tests          # 132 tester
    python3 fpl_planer.py snabb                    # hel körning (hämtar data)
    FPL_MOCK=data/raw python3 fpl_planer.py snabb  # mot sparade API-svar
    python3 tools/samlad.py                        # vikter för den samlade prognosen
    python3 tools/kalibrera.py                     # kalibrering
    python3 tools/backtest.py [--snabb]            # backtest
    cp fpl_planer.py fpl_planer.txt                # håll textkopian lika
