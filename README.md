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
