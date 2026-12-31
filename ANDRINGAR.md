# Ändringar i 5.1

Förbättrat gränssnitt på samma grund. xP, vikter, bytesmotor, chipregler, budget och datakällor är oförändrade: samma data ger samma planer som 5.0.

| Typ | Ändring |
|---|---|
| Mitt lag | "Viktigast nu" direkt efter planen: varningar, byte, kapten och chip, alla går att trycka på. Övriga detaljer är hopfällda |
| Spelarkort | xP störst med minuter bredvid, färgprick för matchens svårighet, "!" för tveksam och "×" för trolig frånvaro. Långa namn görs smalare i stället för att kapas |
| Egen version | Knappar för att växla mellan förslaget och din version, lista över ändringar, skillnad i xP och risk (chansen att minst en i elvan inte spelar). Formation går att välja |
| Transfers | Huvudförslaget först och två andra vägar, räknade med samma snabbsökning (`strategies`, `simulate(..., first=...)`). Ett alternativ kan väljas, och då visas laget med det. Vinsten visas på fem omgångar utan nedräkning av senare omgångar, så talet skiljer från 5.0 |
| Analys | Ny del "Säsongen": poäng mot snittet, ranking, kaptener, byten, använda chips och spelarnas poäng. Väntat mot utfall och prognosernas miss som diagram |
| Coachen | Svar som kort med tal, säkerhet, risk och alternativ. Följdfrågor, tryckbara spelare och knappar till rätt del av appen |
| Spelarprofil | Sammanfattning överst, "Varför det här värdet" och xP uppdelat på mål, assist, nolla med mera. Resten är hopfällt |
| Fel rättat | Öppnades sidan direkt på en annan flik än Mitt lag saknades bytesförslaget och Deadlinekollens räknare |
| Data | Dina egna lag hämtas för alla klara omgångar från samma FPL-adress som förut (en gång per omgång, sparas i cachen) |

# Ändringar i 5.0

Ny app runt samma beräkningar. xP, vikter, bytesmotor, chipregler, budget och datakällor är oförändrade: samma data ger samma planer som 4.3.

| Typ | Ändring |
|---|---|
| Design | Ny grund: ett typsnitt (Archivo), lugnare färger, smal topprad och fyra flikar. Appen öppnas på **Mitt lag** med hela planen och bänken på en skärm. Egen layout för platta och dator |
| Nytt | **Egna ändringar** av kapten, vicekapten, elva och bänkordning, med skillnaden i xP. Förslaget skrivs aldrig över |
| Nytt | **Deadlinekoll:** fem punkter att godkänna, plus skador, bank och datans ålder. Ändras förslaget behövs ett nytt godkännande |
| Nytt | **Coachen:** svarar från sidans siffror med vinst, säkerhet, risk och alternativ. Regelbaserad, ingen extern tjänst |
| Nytt | **Byta nu eller spara?** Samma sökning med och utan byte i första omgången (`simulate(..., hold=True)`). Påverkar inte planen |
| Nytt | Godkänn och avvisa byten, filter på form, xP och matcher, chips omgång för omgång, säsongen mot snittet och dina ligor |
| Nytt | **Råden sparas** per omgång (`rad` i `prognoser/xp_gw*.json`) och jämförs med utfallet under Analys → Modellen |
| Förtydligande | Vinstchansen visas som "med den planen" eller "utan byten". Förut stod två olika tal utan förklaring |

Begränsningar: tidigare råd om byten och chips finns inte sparade och kan inte utvärderas. Godkännanden finns bara i den webbläsare där de gjordes. Säkerheten i coachens svar (hög, medel, låg) är en enkel regel (hur många modeller som håller med och hur stor skillnaden är), inte en uppmätt sannolikhet.

# Ändringar i 4.3

| Typ | Ändring |
|---|---|
| Modell | **Samlad xP:** egen modell, Core-prognos, pl-catalogue och FPL Cat vägs ihop och styr byten, kapten, elva, chips och ligasimulering. Varje modell visas fortfarande för sig. Saknas en källa används vikterna för de som finns. En gammal kopia vägs inte in, och en spelare som inte kan spela får aldrig xP från en äldre prognos. |
| Förbättring | **Risknivå på sidan:** Säker, Balans eller Chans väljs i toppen och ändrar veckans drag, kapten, laget, planen och "Modellens förslag". Valet sparas i webbläsaren till nästa omgång. Nivån med störst chans i ligan märks "råd" om skillnaden är större än slumpen. |
| Ändring | Chans tar högst ett extra byte (−4) per omgång. Förut kunde den föreslå −12. |
| Förbättring | **Enklare sida:** Översikt är en tredjedel kortare, förklaringar och siffror per modell ligger under "Därför", Analys visar en del i taget, valfria källor som saknas nämns med en rad längst ner. "Läkarrummet" visar bara spelare som riskerar att missa omgången. Straffskyttar listas inte längre som varningar. |
| Fel | Sidan kunde krascha om ett gjort byte inte kändes igen (en variabel skrevs över). |
| Borttaget | Tabellen "Din trupp: egen modell mot FPL Cat". Samma siffror finns i "Din trupp: alla modeller". |

Mätningen (`tools/samlad.py`), med prognoserna som de såg ut före varje deadline. Vikterna valdes på tidigare omgångar än de prövades på:

| Omgångar framåt | Vikter (egen / Core / pl-cat. / FPL Cat) | Prov på | MSE egen | MSE samlad | Skillnad |
|---|---|---|---|---|---|
| 1 | 0,30 / 0,20 / 0 / 0,50 | GW12–15 | 5,933 | 5,794 | −2,4 % |
| 1, utan FPL Cat | 0,45 / 0,55 / 0 | GW13–17 | 5,609 | 5,467 | −2,5 % |
| 2 | 0,55 / 0,45 / 0 | GW14–17 | 6,142 | 6,078 | −1,1 % |
| 3 | 0,55 / 0,25 / 0,20 | GW14–17 | 6,368 | 6,288 | −1,2 % |
| 5 | 0,45 / 0,20 / 0,35 | GW15–17 | 6,603 | 6,444 | −2,4 % |

Gränsen i reglerna är 0,5 % på 2025-26. De öppna prognoserna finns inte för den säsongen, så provet är gjort på 2026-27 med få omgångar.
Steg 4 och 6 är inte mätta: 4 är mitt emellan 3 och 5, 6 är som 5. Golv, tak, minuter och startchans kommer fortfarande från egen modell.

# Ändringar i 4.2

| Typ | Ändring |
|---|---|
| Fel | Bygget kunde krascha när Understat var nere och en äldre kopia fanns (tidpunkten sparades i ett format som inte gick att läsa). |
| Ändring | FPL Cat: när Pro-provperioden är slut (HTTP 403) visas gratisversionen med en omgång, med en förklaring i källtabellen. |
| Förbättring | **Två nya öppna prognoser:** Core-prognos (5 omgångar) och pl-catalogue (resten av säsongen). De visas i spelardetaljen, för truppen under Analys och i träffsäkerhetstabellen. De vägs inte in i xP. Fel spelar-ID, fel omgång eller gamla filer upptäcks och syns i källtabellen. |
| Förbättring | **Andra åsikt om bytet** på Översikt: vad varje annan modell säger att bytet ger, och om de håller med. |
| Förbättring | **Läget i ligan** på Översikt: plats, avstånd uppåt per omgång, vinstchans och om mer risk lönar sig. Plan A, B och C prövas mot samma simulerade utfall. Ett råd ges bara om skillnaden är större än två standardfel. Spelstilen ändras aldrig automatiskt. |
| Kontroll | `big_chances_missed` och `core_tackles` är tomma i källans CSV-filer. Kolumnnamnen stämmer, så det finns inget att rätta. |
| Ändring | De sista a-Shell-texterna är borttagna. `VERSION = "4.2"`. |

Egen xP, vikter och bytesmotorn är oförändrade.

# Ändringar i 4.1.1

Grenen `fix/4.1.1`, tre faser. Planeraren körs bara i GitHub Actions och sidan visas på GitHub Pages.

## Fas 1: nyförvärv (M1 i GRANSKNING_4.1.md)

| Typ | Ändring |
|---|---|
| Fel | **Nyförvärv fick startchans 0** så länge de hade 0 minuter, och klubbens matcher innan de kom räknades som missade starter. Nu räknas bara matcherna sedan spelaren kunde spela för klubben (FPL:s `team_join_date` efter deadline i GW1). |
| Förbättring | **Förhandsbedömning** som väger 3 matcher: förra säsongens startandel i PL (`history_past`, krympt mot nivån för positionen och prisklassen), annars halva nivån från £5,0 och ingen bedömning under £5,0. Minuter per start från förra säsongen. |
| Förbättring | **Takt:** förra säsongens xG, xA och övriga per 90-värden, justerade för skillnaden i anfallsstyrka mellan gamla och nya laget (förra säsongens klubb och lagens mål per match ur vaastav; byte inom PL under säsongen: årets lagstyrka). Utan förra säsongen: snittet för positionen och prisklassen. |
| Förbättring | **Bredare osäkerhet** (förhandsdata räknas som halva underlaget) och märkningen "Ny" / "Nyförvärv / lite underlag" på sidan, med när han kom, matcher, starter och minuter sedan dess. |
| Förbättring | **vaastav** visas som egen rad i källtabellen. Saknas förra säsongen räknas takten utan lagjustering. |
| Förbättring | **Backtesten** tar med nyförvärv även med 0 minuter och jämför 4.1 med 4.1.1 på samma fall (BACKTEST.md del 6). Valideringsfelet 2025-26: 5,2951 → 5,2881 (−0,13 %). Nyförvärv: 2,632 → 2,594 (−1,4 %). Bättre på alla tre säsongerna och i alla underlagsgrupper. Inga vikter ändrades. |
| Fel | Spelarkorten på planen var 43 px breda vid 320 px. Nu minst 44 px. |

## Fas 2: småfel i koden

| Typ | Ändring |
|---|---|
| Fel | `START_RECENT_W` i koden var 0,75 med kommentaren "75 %", men kalibreringen använder 0,5. Nu 0,5 i koden också (ingen ändring i körningen). Ett test kontrollerar att de stämmer. |
| Fel | Kommentaren för StrikerAPI stod efter `fplcat`-raden i `load_cfg`. |
| Fel | `fpl_installningar.json` öppnades utan `encoding="utf-8"`. Nu utf-8 vid läsning och skrivning. |
| Fel | Ett fel i ligasimuleringen syntes bara i loggen. Nu går den via `safe()` och syns under Datakällor. |
| Förbättring | Statistiktabellen byggs i `stat_rows()`. Olika antal rubriker och värden ger ett fel i stället för förskjutna kolumner. Testat för alla kombinationer av SquadPilot, Core och Understat. |
| Förbättring | **Testerna kördes aldrig i GitHub Actions.** Nytt arbetsflöde `tester.yml` kör alla tester och jämför `fpl_planer.txt` med `fpl_planer.py` vid varje push. Testet av sidans JavaScript hoppas inte över i CI. |

## Fas 3: dokumentation

| Typ | Ändring |
|---|---|
| Ändring | Körmiljön i CLAUDE.md, README.md och HANDOVER.md: bara GitHub Actions och GitHub Pages. a-Shell-instruktionerna och kravet på Python 3.9 är borttagna. Kravet på bara standardbiblioteket står kvar. SquadPilot beskrivs som inte använd (på sidan också). |
| Fel | Siffror som inte stämde mellan filerna: antal tester (README 48, HANDOVER 89; nu 109 överallt), P90-täckningen (README 8,9 % mot 7,0 %, HANDOVER 8,1 % mot 6,2 %; nu 7,4 % mot väntat 6,0 % på 2025-26 enligt BACKTEST.md) och KALLOR.md som sa att ingen källa kräver nyckel (StrikerAPI och FPL Cat Pro använder valfria nycklar). |
| Ändring | STATISTIK.md beskriver nyförvärvsmodellen och dess parametrar. `VERSION = "4.1.1"`. |

## Kvar

- `NEW_K`, `NEW_LOW`, `NEW_SHRINK`, `NEW_TEAM_EXP` och `NEW_N90` är antaganden (backtesten visade små skillnader mellan rimliga värden). Lagjusteringen har bara kunnat prövas på 6–13 byten inom PL per säsong.
- Modellbegränsningarna från 4.1 står kvar: dyra spelare underskattas, taket (P90) är för lågt.

# Ändringar i 4.1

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

## StrikerAPI (steg 2)

| Typ | Ändring |
|---|---|
| Förbättring | **Ny valfri källa: StrikerAPI**, gratis (500 krediter per månad). Ger en **egen xG och xA** från skottpositioner, alltså en andra modell vid sidan av Opta (FPL och FPL-Core-Insights). Säsongssumma för de 100 bästa per fält. Lagras som `st_xg` och `st_xa` och blandas aldrig ihop med FPL- eller Core-xG. |
| Förbättring | Nyckeln läses bara från miljövariabeln `STRIKER_API_KEY` eller den lokala filen `.striker_nyckel` (i `.gitignore`). I GitHub: hemligheten `STRIKER_API_KEY`. Den skrivs aldrig i koden, inställningarna, databasen eller på sidan. |
| Förbättring | Högst 2 anrop (10 krediter) per spelad omgång, sparat i `data/raw/striker_{säsong}_GW{n}.json`. Kvarvarande krediter visas i källtabellen och varnas om under 25. |
| Förbättring | Fel hanteras som för Understat: ingen nyckel, nekad nyckel (401/403), slut på krediter (402) eller nere ger "Saknas" med orsak och senaste lyckade datum. En äldre kopia används aldrig. Körningen fortsätter alltid. |
| Förbättring | Spelardetaljen visar xG och xA från StrikerAPI (märkt "Striker") bredvid FPL, Core och Understat. |
| Begränsning | Påverkar **inte** xP. Den gratis historiken (två säsonger) räcker inte ännu för backtesten, som bygger på vaastav. Se nästa steg. |

## Korrekthet: F1–F11 (steg 4)

Felen kommer från [GRANSKNING_4.1.md](GRANSKNING_4.1.md). Varje fel har ett test i `tests/test_korrekthet.py`.

| Typ | Ändring |
|---|---|
| Fel | **F1:** med open-fpl-solver uppdaterades aldrig banken mellan omgångarna. Nu följer banken bytena (samma räkning som snabbsökningen) och återställs efter Free Hit |
| Fel | **F2:** chansen att inte spela räknades på en match även i dubbelomgångar. Nu räknas chansen att spela minst en av matcherna. Vilande just nu: ingen dubbelomgång före GW30 |
| Fel | **F3:** inhoppsminuterna var hårdkodade till 22 i solverns xMins och i avstängningsrisken. Nu används `SUB_MINUTES`, som modellen |
| Fel | **F4:** klubbgränsen i heltalsoptimeringen var hårdkodad till 3. Nu `squad_team_limit` från API:t |
| Fel | **F5:** säljavgiften var hårdkodad till hälften. Nu `transfers_sell_on_fee` från API:t (i dag 0,5, så inget ändras) |
| Fel | **F6:** inköpspriset för spelare från startlaget var säsongens startpris. Det stämmer bara för lag som startade i GW1. Nu läses priset i lagets första omgång (`started_event`) från spelarens historik |
| Fel | **F7:** en avstängning lades på nästa omgång, inte på lagets nästa match. Nu hoppas blanka omgångar över, och i en dubbelomgång räknas halva |
| Fel | **F9:** snabbsökningen och open-fpl-solver hade olika mål: rabatt 0,92 mot 0,90, värdet av sparade byten 1,3/0,91/0,64/0,45 mot 2,0/1,6/1,3/1,1, ett extra straff på 0,2 per byte och ett värde för pengar på banken bara i solvern. Nu får solvern samma mål (`solver_objective`) |
| Fel | **F11 (ny):** formationen (1 MV, 3–5 FÖR, 2–5 MIT, 1–3 ANF) och truppens form var hårdkodade. Nu läses de från `element_types` i `bootstrap-static` (`load_rules`), som CLAUDE.md kräver. Samma värden i dag |
| Fel | **F10:** BACKTEST.md är körd om med 4.1 |
| Förbättring | **Viktprov med FPL:s läge före deadline:** `START_RECENT_W` 0,75 → 0,5 (valideringsfel −0,56 %, klarar regeln). Övriga vikter, FPL:s svårighet (−0,21 %), MATCH_K och BPS-tabellen behålls. Den kopplade bonusen klarar regeln igen (Brier 10+ −0,76 %) |
| Förbättring | Versionen är 4.1 |

## FPL Forecast, fplcache och FPL Cat (steg 3)

| Typ | Ändring |
|---|---|
| Förbättring | **Lagnormerad startchans** (metoden från FPL Forecast, MIT): startchansen gånger tillgängligheten villkoras per lag och omgång på exakt 1 målvakt och 10 utespelare (`fixed_places`, `team_starts`, `TEAM_NORM`). Backtest: MSE −1,18 / −1,26 / −1,06 / −0,60 % på 2023-24, 2024-25, 2025-26 (validering) och 2026-27. Brier för start och för 0 minuter och felet i minuter blir lägre alla säsonger. MAE blir något högre (+0,02), men regeln gäller MSE. Lagens startsumma live: 10,0–11,0 mot tidigare 8,2–10,8 |
| Förbättring | **Backtesten ser FPL:s läge före deadline** (fplcache, `tools/fplcache.py`): status, chance_of_playing, skadenyhet, lagstyrka och ep_next, som de såg ut i den sista kopian före varje deadline. 4.0 räknade alla som tillgängliga. Med nyheterna: MSE −3,9 % och ρ 0,61 → 0,68 på 2025-26, Brier för 0 minuter 0,141 → 0,116. Det är inte en modelländring: planeraren gör redan så live, nu mäts det |
| Förbättring | Backtesten har en ny del 3, **varje del för sig**: 4.0, + nyheter, + lagstyrka, + lagnormering, + ep_next, på samma omgångar och spelare (även 0 minuter). FPL:s ep_next ensam som jämförelse (MSE 7,28 mot vår 5,83 på 2025-26) |
| Begränsning | **EP_BLEND** (15 % av FPL:s ep_next) kunde för första gången prövas. Träningssäsongerna väljer 7,5 %, men det sänker valideringsfelet bara 0,38 %, under gränsen 0,5 %. Vikten behålls och står kvar som antagande |
| Förbättring | **FPL Cat** som andra modell: xP, minuter, startchans och P10–P90 för 6 omgångar. Visas i spelardetaljen och som "Din trupp: egen modell mot FPL Cat" i Analys, och sparas i prognosfilen för att mätas mot utfallet. Vägs inte in i egen xP. Hämtas bara från Python, cache 15 minuter, nyckeln i `FPLCAT_API_KEY`. Källhänvisningen "Projections: FPL Cat model" med länk står överallt där siffrorna visas (villkor 1) |
| Förbättring | Backtesten läser FPL Cats prediction record: FPL Cat mot FPL:s ep_next per omgång, och FPL Cat i jämförelsen av sanna prognoser |
| Begränsning | På GW6–10 2026-27 (samma 2211 rader) har FPL Cat lägre fel än vår backtestmodell: MSE 5,73 mot 5,86, en 50/50-blandning 5,70. En blandning kan inte prövas enligt regeln, eftersom valideringssäsongen 2025-26 saknar FPL Cat-data. Den prövas när fler omgångar finns sparade |
| Fel | `tools/fplcache.py`: säsongsmappen skapades inte om deadlines redan fanns sparade (hittat av testet) |
| Fel | FPL Cat: en sparad kopia för fel omgång visades som "Gammal kopia" fast den inte användes. Nu "Saknas" (hittat av testet) |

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
