# Ändringar i 4.1 (pågår)

## Datakällor och statistik (steg 1)

Undersökningen av källorna står i [KALLOR.md](KALLOR.md). xP-modellen är oförändrad: prognoserna är identiska med 4.0 på samma data (största skillnad 0,0).

| Typ | Ändring |
|---|---|
| Fel | Tre fält i FPL-Core-Insights är tomma den här säsongen: `big_chances_missed`, `defensive_contributions` och `tackles`. 4.0 summerade dem som 0. Nu tas tomma fält inte med, och de visas som tomma på sidan och i databasen. |
| Fel | **Understat:** när hämtningen misslyckades använde 4.0 en äldre sparad kopia i modellen. Nu används en gammal kopia aldrig som aktuell data. Sidan visar "Saknas" och datum för senaste lyckade hämtning. |
| Fel | **Träffsäkerhet:** räknades bara för spelare som spelade, så missar för skadade och petade syntes inte. Nu räknas alla med en prognos, även med 0 minuter. Felet för bara de som spelade och Brier för chansen till 0 minuter visas också. |
| Fel | **FPL-Core-Insights helt nere** (bara 404-svar) visades som "Inte använd". Nu visas "Saknas". |
| Förbättring | Fält som redan fanns i FPL-Core-Insights läses nu: `xa`, mål och assist (`core_goals`, `core_assists`), `touches`, `final_third_passes`, `accurate_crosses`, `aerial_duels_won`, `duels_won`, `headed_clearances`, `dribbled_past`, och målvakternas `saves_inside_box`, `high_claim`, `sweeper_actions` och `goals_conceded`. |
| Förbättring | **Källspårning:** varje fält i statistikdatabasen har källa, typ (observerad eller beräknad) och täckning. Fält med samma namn i två källor får prefix och blandas aldrig ihop. Värden sparas per omgång som historik. |
| Förbättring | **Lagstatistik** från FPL:s matcher och Core `matches.csv`: xG, npxG, skott, stora chanser och touches i boxen, för och emot. Mål, insläppta och nollor. För senaste 4 och 6 matcher, säsong, hemma och borta. Visas i Analys. |
| Förbättring | **Spelardetaljen:** ny tabell "Statistik per källa" med xG och xA från FPL, FPL-Core-Insights och Understat sida vid sida, plus skott, chanser och defensiva fält, för senaste 6 och säsong. |
| Förbättring | **Källtabellen** visar antal spelare med data och antal fält per källa, och vilka fält som är tomma i källan. |
| Förbättring | Understat läses före statistikdatabasen, så att dess värden kan visas separat. |

# Ändringar från 3.1 till 4.0

Varje punkt är märkt med en av tre typer:
- **Fel:** något räknades fel i 3.1.
- **Begränsning:** en modellbegränsning som nu mäts eller hanteras.
- **Förbättring:** nytt eller bättre.

Versionerna motsvarar faserna i uppdraget: 3.2 är fas 2, 3.3 fas 3 och så vidare. Fas 1 var bara granskning och ändrade ingen kod. 4.0 är samma kod som 3.6, med det nya versionsnumret när hela uppdraget var klart.

## 3.2: regler och tester (fas 2)

| Typ | Ändring |
|---|---|
| Fel | **Gula kort:** gränserna 19 och 32 räknas nu på lagets spelade ligamatcher, inte på omgångsnumret. Blanka omgångar räknas inte. |
| Fel | **Automatiska byten:** en bänkspelare byts bara in om elvan blir laglig, annars tas nästa i bänkordningen. Målvakt byts bara mot målvakt. |
| Förbättring | Minuspoängen är en konstant (`HIT_COST` = 4, märkt som antagande eftersom regeln inte finns i API:t). Tidigare var 4:an hårdkodad på fem ställen. |
| Förbättring | Fria byten, säljpris, chipfönster och poängregler är egna funktioner med tester (29 tester). |
| Kontrollerat, inte fel | Fria byten efter Wildcard eller Free Hit behåller antalet utan +1. Det var redan rätt. |
| Fel (litet) | En oanvänd variabel är borttagen. Den påverkade inte resultatet. |

## 3.3: statistikdatabas och osäkerhet (fas 3)

| Typ | Ändring |
|---|---|
| Förbättring | **Statistikdatabas** (`data/raw/statistik.json`): fönster för senaste 3, 4, 5 och 6 omgångarna, säsongen, hemma och borta, totalt och per 90. Från FPL (20 fält) och FPL-Core-Insights (skott, chanser, touches i boxen, xGOT, tacklingar med mera). |
| Förbättring | **xP uppdelat per del:** chans att spela, startchans, förväntade minuter, mål, assist, nolla, insläppta, räddningar, defensiva bidrag, bonus och kort. |
| Förbättring | **Osäkerhet per spelare:** poängfördelning per match med golv (P10), median, tak (P90) och chans till 10+. Etiketterna Säker, Tak och Chansning. |
| Förbättring | Varje vikt i koden är märkt som kalibrerad eller som ett antagande med motivering. |

## 3.4: backtest (fas 4)

| Typ | Ändring |
|---|---|
| Förbättring | **`tools/backtest.py`:** planerarens egen modell körs omgång för omgång på 2023-24 till 2026-27, med bara data från före varje omgång. Mått: MAE, RMSE, bias, rangkorrelation, Brier för start, 0 minuter och 10+, fel i minuter, täckning för P10 och P90, per position, per prisklass och för kaptensvalet. |
| Förbättring | Regel för vikter: de väljs på 2023-24 och 2024-25 och används bara om valideringssäsongen 2025-26 blir minst 0,5 % bättre. |
| Fel | **Taket var för lågt** eftersom bonusen räknades oberoende av mål och nolla. Nu hänger de ihop, vilket gav +0,69 % (godkänt). |
| Begränsning | BPS-tabellen prövades om för 2026-27 (BPS ändrades). Den nya var inte bättre, så den gamla behålls. |
| Begränsning | Mätt och dokumenterat: spelare från £7,5 underskattas med 0,5–1 p per omgång, och P90 är något för lågt. |
| Förbättring | Prognosfilerna sparar startchans, 0 minuter, minuter, P10/P90 och 10+, så att riktiga prognoser kan mätas framöver. |
| Förbättring | Backtesten körs i GitHub varje tisdag. FPL:s svårighet 1–5 jämfördes med egen lagstyrka, och den egna behölls. |
| Förbättring | SquadPilot stängs alltid av i GitHub (repot saknar licens) och fungerar bara lokalt. |

## 3.5: byten, lag och chips (fas 5)

| Typ | Ändring |
|---|---|
| Begränsning | **Max 4 byten per omgång** är borttaget, även i open-fpl-solver. |
| Fel | **Bench Boost** värderades med hela bänkens poäng. Nu räknas bara det som kommer utöver normala automatiska byten. |
| Förbättring | Värdet av sparade byten avtar: 1,3, sedan 0,7 gånger det förra per extra sparat byte. Planen gäller minst 6 omgångar. |
| Förbättring | **Exakta automatiska byten** över upp till 256 scenarier: flera spelare som uteblir, bänkspelare som uteblir, formationsregler, målvakt mot målvakt. |
| Förbättring | Kaptenens extra poäng räknas med vicekaptenens täckning. |
| Förbättring | **Tre planer:** A (högst xP), B (riskjusterad) och C (uppsida i ligan), med kostnad, bank, minuspoäng, golv och tak per omgång och skillnad mot A. |
| Förbättring | Chips visar bästa och näst bästa omgång, värdet om chipet sparas och nettovärdet. Chips från olika fönster räknas var för sig. |
| Förbättring | Bekräftade prisändringar visas skilt från den uppskattade trenden. |
| Förbättring | Logg över gjorda byten: köpt mot såld spelare sedan bytet. |

## 3.6: gränssnitt och leverans (fas 6 och 7)

| Typ | Ändring |
|---|---|
| Förbättring | **Fem flikar:** Översikt, Laget, Transfers, Spelare och Analys. Tidigare fanns tre: Mitt lag, Ligan och Statistik. |
| Förbättring | **Transfers-verktyg i sidan:** sälj och köp. Bank, klubbgräns, minuspoäng och xP per omgång räknas direkt med samma regler som Python (test). Jämförelse med modellens förslag. |
| Förbättring | **Spelare:** sök, filter, sortering och jämförelse av 2–4 spelare med diagram (inline-SVG). |
| Förbättring | **Spelardetalj:** tryck på en spelare för att se verkliga poäng, xP framåt med golv och tak, minuter per omgång och statistikfönster. |
| Förbättring | Planen visar förväntade minuter per spelare. Bänken visas i inbytesordning. |
| Förbättring | **Datakällor:** status och tid för senaste hämtning för varje källa. Om en källa fallerar syns en varning på Översikt. |
| Förbättring | Sidans storlek visas i rapporten: publicerad omkring 410 kB, lokalt omkring 820 kB. |
| Fel | **Utan nät** försökte planeraren hämta varje fil tre gånger och tog 52 s. Nu märker den att nätet är nere och läser cachen direkt (12 s). |
| Fel | `tools/backtest.py --snabb` skrev över den fullständiga BACKTEST.md. Nu skrivs resultatet till `data/processed/backtest_snabb.json`. |
| Förbättring | README med installation, datakällor, hur xP räknas och begränsningar. Testresultaten finns i TESTRESULTAT.md. |

## Inte gjort

- **Modulindelningen** som föreslogs i fas 1 är inte gjord. Planeraren är fortfarande en fil, eftersom det är enklast att hämta och köra i a-Shell. Den kan delas upp senare utan att resultatet ändras.
- **Understat** behålls som valfri källa. I den här miljön gick den inte att nå, så den delen är inte provkörd mot riktig data.

## Tester

| Version | Tester |
|---|---|
| 3.1 | 0 |
| 3.2 | 29 |
| 3.3 | 34 |
| 3.4 | 35 |
| 3.5 | 43 |
| 3.6 | 48 |
| 4.0 | 48 |

Alla tester går igenom på Python 3.9 och 3.13.
