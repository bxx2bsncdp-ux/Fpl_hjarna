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

Resultatet sparas i `kalibrering.json`, som planeraren läser. Arbetsflödet `kalibrera.yml` kör det den 2:a varje månad.

    python3 tools/kalibrera.py          # kalibrera
    python3 tools/kalibrera.py --test   # bara läckagetestet
