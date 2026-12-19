# FPL-planeraren

Planerare för Fantasy Premier League i en enda fil: `fpl_planer.py` (bara Pythons standardbibliotek).

- **iPhone (a-Shell):** `python3 fpl_planer.py` eller `python3 fpl_planer.py snabb`. Rapporten blir `fpl_rapport.html`.
- **GitHub:** arbetsflödet `.github/workflows/fpl.yml` kör planeraren fyra gånger per dygn och publicerar sidan på GitHub Pages.
  Starta en körning direkt under Actions → FPL-planeraren → Run workflow (eller knappen "Uppdatera nu" på sidan).

## Inställningar (`fpl_installningar.json`)

| Nyckel | Betydelse |
|---|---|
| `team_id` | Ditt lag-ID |
| `huvudliga` | Ligan som rapporten fokuserar på |
| `horizon` | Antal omgångar i planen (4–8) |
| `style` | 0 = Säker, 1 = Balans, 2 = Chans |
| `bank` | `null` = från FPL, annars miljoner, t.ex. `0.5` |
| `fria_byten` / `fria_byten_gw` | Antal fria byten och omgången det gäller (`null` = beräknat) |

## Kalibrering (`tools/kalibrera.py`)

Kalibrerar modellens konstanter (formvikt, startchans, lagstyrka och spridningen i ligasimuleringen) på de tre
senaste säsongerna plus den pågående, med data från [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League) (MIT).
Varje prognos bygger bara på omgångar före den omgång som prognostiseras, och ett läckagetest kontrollerar det vid varje körning.
Ett nytt värde används bara om det minskar felet med minst 0,5 % på den senaste avslutade säsongen, som hålls utanför valet.

Resultatet sparas i `data/processed/kalibrering.json`, som planeraren läser. Arbetsflödet `kalibrera.yml` kör det den 2:a varje månad.

    python3 tools/kalibrera.py          # kalibrera
    python3 tools/kalibrera.py --test   # bara läckagetestet

## Datakällor och mappar

| Källa | Funktion | Används till |
|---|---|---|
| FPL:s API (`urls.fpl_api`) | `load_all`, `load_manager`, `load_rivals` | Spelare, matcher, ditt lag, ligan. `bootstrap-static` och `fixtures` hämtas högst en gång i timmen; uppställningar och live-poäng sparas för gott när omgången är klar |
| FPL-Core-Insights (`urls.core_*`) | `load_cups`, `load_core` | Cup- och Europamatcher, straffar, avslut, målvakter |
| Understat (`urls.understat_*`) | `load_understat` | npxG i mål-takten (50 %, `vikter.understat_xg`) och xGChain/xGBuildup per 90 i Statistik. Skrapas (inget officiellt API), högst en gång per omgång, sparas som CSV i `data/raw/`. Spelare kopplas via namn och lag; omatchade loggas i `data/raw/understat_omatchade.txt`. Stängs av med `"understat": false` |
| vaastav/Fantasy-Premier-League (`urls.vaastav`, MIT) | `tools/kalibrera.py` | Bara kalibrering och backtest |
| SquadPilot (`urls.squadpilot`) | `load_squadpilot` | Avstängd (`"squadpilot": false`): repot saknar licens |

- `data/raw/` – rådata från källorna (cache, sparas inte i repot)
- `data/processed/prognoser/` – alla källors prognoser per omgång (ep_next, ep_this, egen xP), sparade fram till deadline
- `data/processed/kalibrering.json` – konstanter och BPS→bonus-tabellen från kalibreringen
- `data/processed/nollkontroll.json` – modellens nollor mot faktiska per lag (kontroll)

Lag-id (`team_id`), liga-id (`league`) och alla adresser (`urls`) står i `fpl_installningar.json`. Varje valfri källa som
misslyckas ger en varning och ett tomt resultat, så sidan byggs ändå.

## Backtest (`tools/backtest.py`)

Kör planerarens xP-modell bakåt på tidigare säsonger och jämför med utfallet:

    python3 tools/backtest.py            # mätning, viktprov, bonus- och BPS-prov (cirka 8 minuter)
    python3 tools/backtest.py --snabb    # bara mätning med nuvarande vikter

Vikter väljs på 2023-24 och 2024-25 och används bara om felet på 2025-26 blir minst 0,5 % lägre.
Körs automatiskt varje tisdag i GitHub (`.github/workflows/backtest.yml`) och mäter då även dina sparade prognoser mot utfallet.

## Sidan (fem flikar)

- **Översikt:** deadline, lagets xP, veckans byten, kapten och vice, chip den här veckan, skador och avstängningar, och en varning om någon datakälla fallerade.
- **Laget:** planen med tröjor (förväntade minuter och xP under namnet), bänken i inbytesordning, varningar, poängens delar och planen för 6–8 omgångar. Tryck på en spelare för detaljer.
- **Transfers:** sälj och köp själv; bank, klubbgräns, minuspoäng och xP per omgång räknas direkt i sidan (samma regler för elva, automatiska byten och kapten som i Python, se testet `JsMatchesPython`). Jämför med modellens förslag och planerna A, B och C.
- **Spelare:** sök, filtrera på position, lag, pris och ägande, sortera på xP, xGI/90, xP/£, minuter, form, matcher och ägande, och jämför 2–4 spelare med diagram.
- **Analys:** ligan (ÅsaFPL), chips, difs, lag- och matchstatistik, modellens träffsäkerhet, backtest och datakällornas status med tid.

All data för Transfers och Spelare ligger som JSON i sidan, så den fungerar offline. Utan JavaScript visas alla flikar under varandra och Spelare som tabeller. Sidans storlek står längst ner.

**SquadPilot** (`"squadpilot": true`) fungerar bara lokalt i a-Shell. I GitHub stängs det av automatiskt, eftersom deras repo saknar licens och siffrorna inte får publiceras.
Resultat: `BACKTEST.md`. Historiskt saknas skadenyheter, FPL:s ep_next före deadline och flera av planerarens källor; se BACKTEST.md.

## Tester

Körs utan nätverk och utan FPL_MOCK. Testerna prövar rena funktioner och reglerna mot en kopia av FPL:s API-svar (`tests/fixtures/`):

    python3 -m unittest discover -s tests -v

Det som testas: säljpris, fria byten (inkl. chipveckor och minuspoäng), minuspoängens kostnad, chipfönster, budget och klubbgräns, laglig elva, automatiska byten, poängregler per position, gula kort (räknas på lagets ligamatcher), att poängfördelningens snitt stämmer med xP för alla positioner, statistikfönstren 3/4/5/6/säsong/hemma/borta, datakällornas status och att sidans JavaScript räknar laget som Python (kräver node, annars hoppas testet över).

