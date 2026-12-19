# Regler för det här repot

Privat FPL-planerare för ett lag (lag-ID i `fpl_installningar.json`). Huvudligan är **ÅsaFPL**.
Svara användaren på svenska. Läs HANDOVER.md (läget och det som är öppet), README.md (översikt), STATISTIK.md (alla fält och vikter), ANDRINGAR.md (historik) och BACKTEST.md innan du ändrar modellen.

## Git
- Skriv aldrig modellnamnet i commit-meddelanden, PR-texter eller filer som pushas.
- Skriv aldrig om historiken och tvångspusha aldrig (`--force`, `rebase` av pushade commits, `reset` av main).
- Versionen 4.0 är märkt `v4.0`. Återställ med `git checkout v4.0 -- .` och en vanlig commit, inte med tvångspush.
- Arbetsflödet `fpl.yml` committar `data/processed/` själv. Gör `git pull --rebase` innan du pushar.

## Körmiljö (får inte brytas)
- `fpl_planer.py` är en körbar fil med bara Pythons standardbibliotek. Den körs bara i GitHub Actions (Python 3.12 i arbetsflödena), och sidan visas på GitHub Pages.
- pulp och open-fpl-solver är valfria och används bara om de finns.
- Utdata är en statisk HTML-sida som fungerar offline. Allt interaktivt görs i JavaScript i sidan med inbäddad JSON. Inga externa bibliotek, mobil först (390 px, testa även 320 px), mörk sportig stil.
- Håll `fpl_planer.txt` identisk med `fpl_planer.py`.

## Data och regler
- Hitta aldrig på statistik, källor eller regler. Poängregler, chipfönster, max fria byten och klubbgräns läses från `bootstrap-static`. Det som inte finns där står som antagande i koden och på sidan.
- Inga hårdkodade spelare, priser eller skador.
- Varje prognos visas som en prognos, med osäkerhet. Varje datakälla visar när den senast hämtades, och en källa som fallerar syns på sidan.
- **SquadPilot** (`baliddeki/squadpilot-models`) saknar licens: bara inspiration, ingen kod kopieras, och siffrorna får aldrig publiceras. Det stängs av i GitHub Actions och används alltså inte.
- Respektera källornas villkor och kringgå inga spärrar.
- Håll användarens personuppgifter privata. Skicka dem inte till externa tjänster.
- Vikter i modellen ändras bara om backtesten (`tools/backtest.py`) visar minst 0,5 % lägre fel på valideringssäsongen.

## Arbetssätt
- Gör en fas eller ett avgränsat steg i taget. Redovisa vad som ändrats, testresultat och vad som är kvar, och vänta på godkännande innan nästa steg.
- Skilj på fel (räknas fel idag), modellbegränsning och förbättring.
- Koden ska gå att köra efter varje steg. Kör `python3 -m unittest discover -s tests` (körs också av `tester.yml` vid push) och en hel körning, t.ex. `FPL_MOCK=data/raw python3 fpl_planer.py snabb` när sparad data finns.
- Behåll det som fungerar: datakällorna, cachen i `data/raw`, kalibreringen, open-fpl-solver, ligasimuleringen, rivalernas EO och kaptensvanor, manuellt angivna byten, cup- och Europamatcher, FPL_MOCK och CI-läget. Ändra bara med en angiven orsak.
