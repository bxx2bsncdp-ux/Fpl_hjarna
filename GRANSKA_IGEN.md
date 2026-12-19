# Ny genomgång av FPL-planeraren 4.1

Klistra in texten under strecket i en ny chatt (Claude Code med repot `bxx2bsncdp-ux/Fpl_hjarna`).

---

Gå igenom FPL-planeraren en gång till, från början till slut. Svara på svenska.

**Läs först:** CLAUDE.md (regler), HANDOVER.md (läget), README.md, ANDRINGAR.md (vad 4.1 ändrade), KALLOR.md, STATISTIK.md, BACKTEST.md och TESTRESULTAT.md. Läs sedan hela `fpl_planer.py`, `tools/` och `tests/` innan du ändrar något.

**Läget:** 4.1 ligger på `main` och bygger https://bxx2bsncdp-ux.github.io/Fpl_hjarna/ fyra gånger per dygn. Hemligheterna `FPLCAT_API_KEY` och `STRIKER_API_KEY` ligger som Repository secrets och når fram (FPL Cat ger GW17–22, StrikerAPI 142 spelare). 89 tester går igenom på Python 3.13 och 3.9.

## Granska i den här ordningen

1. **Korrekthet mot FPL:s regler**
   - Budget, bank, säljpris (halva vinsten, avrundat nedåt) och köppris för lag som startade efter GW1.
   - Fria byten (max 5, sparas), minuspoäng och chipens effekt på byten (Wildcard, Free Hit).
   - Formation och klubbgräns läses från FPL:s API, inte hårdkodat.
   - Automatiska byten, vicekapten, dubbel- och blankomgångar.
   - Chipregler och chipfönster för säsongens två halvor.
   - Att snabbsökningen och open-fpl-solver har samma mål och ger rimligt lika planer.
2. **Data och källor**
   - Att varje källa (FPL, FPL-Core-Insights, StrikerAPI, FPL Cat, Understat, cupdata, vaastav, fplcache) fungerar, och att sidan visar rätt status när en källa är nere.
   - Att gammal cache aldrig används tyst och att xG från olika leverantörer aldrig blandas.
   - Att nycklar aldrig hamnar i sidan, loggen, repot eller `data/processed/`.
   - Att FPL Cat-krediten ("Projections: FPL Cat model" med länk till fplcat.com) står överallt där siffrorna visas.
3. **Modellen och backtesten**
   - Leta efter dataläckage: ingen framtida information i features, skadeläge eller pris.
   - Att utvärderingen tar med spelare som fick 0 minuter.
   - De kända begränsningarna i HANDOVER.md: dyra spelare underskattas, P90-taket är för lågt, nyförvärv får xP 0, EP_BLEND och WC-värdet är antaganden.
   - Vikter ändras bara om felet på valideringssäsongen blir minst 0,5 % lägre.
4. **Sidan på iPhone**
   - Alla flikar i 390 och 320 px med Playwright: inget sidledsspill, inga JavaScript-fel, knappar minst 44 px.
   - Att det som visas stämmer med beräkningen (bank, byten, kapten, chips).
5. **Robusthet**
   - Kör `FPL_MOCK=data/raw python3 fpl_planer.py snabb` och en körning med nät.
   - Testa när en eller flera källor är nere.
   - Att `fpl_planer.txt` är identisk med `fpl_planer.py`.

## Arbetssätt

- Börja med en rapport: varje fel eller förbättring med plats i koden, hur allvarligt det är och ett förslag. Skriv den i `GRANSKNING_4.2.md`.
- Rätta sedan i faser. Varje rättat fel får ett test. Kör hela testsviten efter varje fas.
- Bygg inte om det som fungerar. Hitta inte på data, källor eller regler. Dölj inte fel.
- Arbeta på en egen gren (`claude/fpl-4.2`) och slå ihop med `main` först när jag har godkänt.
- Uppdatera ANDRINGAR.md, TESTRESULTAT.md och HANDOVER.md när du är klar.

Kör alla faser utan att fråga mig mellan dem, och redovisa till sist vad som rättades, vad som testades och vad som fortfarande är begränsat.
