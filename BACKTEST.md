# Backtest av xP-modellen

Körd 2026-12-29 med planeraren 4.1.1 (`python3 tools/backtest.py`). Rådata: `data/processed/backtest.json`.

## 1. Sanna prognoser (sparade före deadline)

Spelare som spelade minst 1 minut. MAE = snittfel i poäng, ρ = rangkorrelation.

| Omgång | Version | Spelare | Egen MAE | FPL ep_next MAE | FPL Cat MAE | Blandning MAE | SquadPilot | Egen ρ | FPL ρ | FPL Cat ρ |
|---|---|---|---|---|---|---|---|---|---|---|
| GW16 | 3.1 | 310 | 1.97 | 2.13 | – | 1.97 | saknas | 0.42 | 0.35 | – |
| GW17 | 4.1.1 | 306 | 1.93 | 2.10 | 1.96 | 1.93 | saknas | 0.39 | 0.32 | 0.39 |

Bara 2 omgång(ar) med utfall: för lite för att dra slutsatser om vilken källa som är bäst. Från 3.4 sparas även startchans, chans till 0 minuter, förväntade minuter, P10, P90 och chans till 10+, så att Brier-poäng och täckning kan mätas på sanna prognoser framöver.

## 2. Tidigare säsonger (planerarens egen modell, omgång för omgång)

Prognoser från GW6, för spelare med minuter tidigare i säsongen och nyförvärv (även med 0 minuter), med match i omgången. Inga skadenyheter fanns historiskt: alla räknas som tillgängliga.

| Säsong | Fall | MAE | RMSE | Bias | ρ | MAE form5 | ρ form5 | MAE startade | Minuter MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 18698 | 1.27 | 2.28 | 0.07 | 0.65 | 1.35 | 0.61 | 2.24 | 19.3 |
| 2024-25 | 18451 | 1.25 | 2.19 | 0.06 | 0.66 | 1.34 | 0.63 | 2.15 | 18.7 |
| 2025-26 | 17383 | 1.43 | 2.37 | 0.05 | 0.64 | 1.53 | 0.60 | 2.32 | 19.9 |
| 2026-27 | 2342 | 1.59 | 2.42 | 0.03 | 0.57 | 1.69 | 0.52 | 2.32 | 19.8 |

*form5* = snittpoäng i lagets fem senaste omgångar, en enkel jämförelse.

### Start och 0 minuter (Brier, lägre är bättre)

| Säsong | Start | Start, samma chans för alla | 0 minuter | 10+ | 10+, samma chans för alla |
|---|---|---|---|---|---|
| 2023-24 | 0.122 | 0.235 | 0.133 | 0.0222 | 0.0237 |
| 2024-25 | 0.124 | 0.237 | 0.128 | 0.0195 | 0.0207 |
| 2025-26 | 0.132 | 0.242 | 0.132 | 0.0251 | 0.0263 |
| 2026-27 | 0.139 | 0.249 | 0.151 | 0.0238 | 0.0246 |

### Golv och tak (P10–P90)

Poäng är heltal, så andelen under P10 och över P90 blir under 10 % även när fördelningen stämmer. Därför jämförs utfallet med andelen modellen själv väntar sig.

| Säsong | Under P10 (väntat) | Över P90 (väntat) | Inom | Prognos 10+ | Utfall 10+ |
|---|---|---|---|---|---|
| 2023-24 | 1.8 % (1.3 %) | 7.5 % (6.5 %) | 90.7 % | 1.71 % | 2.43 % |
| 2024-25 | 1.8 % (1.2 %) | 7.6 % (6.5 %) | 90.7 % | 1.63 % | 2.11 % |
| 2025-26 | 1.7 % (1.3 %) | 8.1 % (6.9 %) | 90.2 % | 2.03 % | 2.70 % |
| 2026-27 | 3.1 % (1.7 %) | 9.0 % (6.9 %) | 88.0 % | 2.31 % | 2.52 % |

### Per position (MAE / bias / ρ)

| Säsong | MV | FÖR | MIT | ANF |
|---|---|---|---|---|
| 2023-24 | 1.14 / 0.03 / 0.71 | 1.33 / -0.03 / 0.55 | 1.22 / 0.13 / 0.69 | 1.38 / 0.16 / 0.69 |
| 2024-25 | 1.12 / 0.06 / 0.72 | 1.24 / -0.03 / 0.59 | 1.22 / 0.11 / 0.68 | 1.52 / 0.16 / 0.69 |
| 2025-26 | 1.25 / 0.06 / 0.72 | 1.59 / -0.02 / 0.58 | 1.34 / 0.06 / 0.67 | 1.47 / 0.22 / 0.68 |
| 2026-27 | 1.52 / 0.18 / 0.67 | 1.76 / -0.05 / 0.54 | 1.47 / 0.03 / 0.55 | 1.61 / 0.21 / 0.66 |

### Per prisklass (MAE / bias / ρ)

| Säsong | < £5,0 | £5,0–7,4 | £7,5–9,9 | £10,0+ |
|---|---|---|---|---|
| 2023-24 | 0.97 / 0.01 / 0.61 | 1.77 / 0.15 / 0.57 | 3.04 / 0.71 / 0.40 | 3.74 / 1.00 / 0.39 |
| 2024-25 | 0.92 / 0.00 / 0.62 | 1.67 / 0.13 / 0.56 | 3.02 / 0.55 / 0.33 | 3.78 / 0.45 / 0.48 |
| 2025-26 | 1.11 / 0.01 / 0.63 | 1.72 / 0.07 / 0.55 | 2.86 / 0.54 / 0.31 | 2.83 / 0.32 / 0.55 |
| 2026-27 | 1.30 / 0.01 / 0.60 | 1.73 / 0.06 / 0.51 | 2.98 / -0.07 / 0.23 | 3.44 / -0.01 / 0.42 |

### Kaptensval (snittpoäng för kaptenen, utan dubbling, bland de 20 mest valda)

| Säsong | Omgångar | Egen modell | form5 | Mest vald | Bästa i efterhand |
|---|---|---|---|---|---|
| 2023-24 | 33 | 6.18 | 5.27 | 5.88 | 15.55 |
| 2024-25 | 33 | 8.61 | 7.06 | 7.06 | 14.85 |
| 2025-26 | 33 | 5.88 | 4.06 | 5.45 | 13.67 |
| 2026-27 | 5 | 7.40 | 6.40 | 6.20 | 13.40 |

### Före (inställningarna när körningen startade) och efter godkända ändringar

| Säsong | MAE före | MAE efter | ρ före | ρ efter | Brier 10+ före | Brier 10+ efter | 10+ prognos före | 10+ prognos efter | 10+ utfall |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 1.272 | 1.272 | 0.647 | 0.647 | 0.02223 | 0.02223 | 1.71 % | 1.71 % | 2.43 % |
| 2024-25 | 1.249 | 1.249 | 0.659 | 0.659 | 0.01948 | 0.01948 | 1.63 % | 1.63 % | 2.11 % |
| 2025-26 | 1.432 | 1.432 | 0.641 | 0.641 | 0.02510 | 0.02510 | 2.03 % | 2.03 % | 2.70 % |
| 2026-27 | 1.590 | 1.590 | 0.569 | 0.569 | 0.02381 | 0.02381 | 2.31 % | 2.31 % | 2.52 % |

## 3. Viktprov

Vald på 2023-24 och 2024-25, prövad på 2025-26. Byte bara om felet (MSE) på 2025-26 minskar minst 0.5 %.

| Vikt | Nu | Bäst på träning | MSE validering nu | MSE validering ny | Vinst | Beslut |
|---|---|---|---|---|---|---|
| SUB_MINUTES | 22.0 | 22.0 | 5.6013 | 5.6013 | +0.00 % | behåll |
| START_RECENT_W | 0.5 | 0.75 | 5.6013 | 5.5743 | +0.48 % | behåll |
| XG_SHARE | 0.85 | 0.7 | 5.6013 | 5.6031 | -0.03 % | behåll |
| XA_SHARE | 0.85 | 0.7 | 5.6013 | 5.5998 | +0.03 % | behåll |
| TEAM_XG_W | 0.65 | 0.65 | 5.6013 | 5.6013 | +0.00 % | behåll |
| PRIOR_SCALE | 0.75 | 1.0 | 5.6013 | 5.5958 | +0.10 % | behåll |

### FPL:s svårighet mot egen lagstyrka

SquadPilot skriver i sitt repo att FPL:s egen svårighet (1–5) slog deras egna lagstyrkor när hela säsonger spelades om. Prövat här på xP-felet. vaastavs svårighet är värdet i slutet av säsongen, vilket ger FPL:s svårighet en liten fördel.

| | MSE träning | MSE 2025-26 | ρ 2025-26 | Kapten 2025-26 |
|---|---|---|---|---|
| Egen lagstyrka | 5.0126 | 5.6013 | 0.6408 | 5.88 |
| FPL:s svårighet (lutning 0.2) | 5.0294 | 5.599 | 0.6427 | 6.67 |

Beslut: egen lagstyrka behålls (+0.04 % på 2025-26; kravet är minst 0.5 % och bättre även på träningen).

### Bonus kopplad till mål, assist och nolla

Tidigare räknades bonus oberoende av mål. Nu kommer bonus oftare när spelaren gör mål eller assist, eller (för MV och FÖR) håller nollan, enligt en tabell från tidigare säsonger. Snittet är oförändrat, så xP påverkas inte; bara golv, tak och chans till 10+.

| | Brier 10+ | Prognos 10+ | Utfall 10+ | Under P10 | Över P90 |
|---|---|---|---|---|---|
| Oberoende bonus (2025-26) | 0.02528 | 1.48 % | 2.70 % | 1.9 % | 8.4 % |
| Kopplad bonus (2025-26) | 0.02511 | 2.03 % | 2.70 % | 1.7 % | 8.1 % |

Beslut: används (+0.69 %).

### Spridning mellan matcher (MATCH_K)

| MATCH_K | Brier 10+ (träning) | Prognos 10+ | Utfall 10+ |
|---|---|---|---|
| 0.0 | 0.02086 | 1.67 % | 2.27 % |
| 8.0 | 0.02085 | 1.70 % | 2.27 % |
| 4.0 | 0.02084 | 1.72 % | 2.27 % |
| 3.0 | 0.02084 | 1.74 % | 2.27 % |
| 2.0 | 0.02083 | 1.76 % | 2.27 % |
| 1.5 | 0.02082 | 1.79 % | 2.27 % |

Validering 2025-26: 0.02510 → 0.02509 (+0.07 %). Beslut: behålls (0.0).

Uppmätta minuter per inhopp (2023-24, 2024-25, 2025-26, 2026-27): **18.2** (planeraren antog 22).

## 4. BPS → bonus 2026-27

BPS ändrades inför 2026-27. Ny tabell anpassad på GW1–10 (1199 fall), prövad på GW11+ (1762 fall), källa GW1-17 från FPL:s matchdata. Kvadratfel per match (lägre är bättre):

| Vikt BPS | Gammal tabell (äldre säsonger) | Ny tabell (2026-27) |
|---|---|---|
| 0.0 | 0.45525 | 0.45525 |
| 0.4 | 0.43405 | 0.43343 |
| 0.6 | 0.42871 | 0.42868 |
| 0.8 | 0.42688 | 0.42803 |
| 1.0 | 0.42855 | 0.43149 |

Beslut: gammal tabell behålls (den nya var inte bättre på GW11+)

## 6. Nyförvärv (4.1.1)

Spelare som kom till klubben efter säsongens första omgång (vaastav: ny klubb eller ny i spelet). I 4.1 fick en spelare med 0 minuter startchans 0, och matcherna innan han kom räknades som missade starter. I 4.1.1 räknas bara klubbens matcher sedan han kom, med en förhandsbedömning: förra säsongens startandel (krympt mot positionens och prisklassens nivå) och takt (justerad för lagstyrka), annars halva nivån för positionen och prisklassen (från £5,0). Samma fall i båda raderna, även nyförvärv med 0 minuter. MSE, lägre är bättre.

| Säsong | Fall | MSE 4.1 | MSE 4.1.1 | Nyförvärv | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 | 0 min Brier 4.1 | 0 min Brier 4.1.1 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 18698 | 5.2145 | 5.2095 | 5032 | 2.469 | 2.445 | 0.106 | 0.074 | 0.0979 | 0.0944 |
| 2024-25 | 18451 | 4.8200 | 4.8131 | 4453 | 1.973 | 1.939 | 0.063 | 0.018 | 0.0900 | 0.0855 |
| 2025-26 (validering) | 17383 | 5.6095 | 5.6013 | 3993 | 2.776 | 2.738 | 0.128 | 0.044 | 0.1023 | 0.0967 |

Nyförvärv per underlag i nya klubben (alla säsonger ihop):

| Grupp | Fall | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 |
|---|---|---|---|---|---|
| 0 min i nya klubben | 6323 | 0.176 | 0.161 | 0.013 | -0.027 |
| 1–449 min i nya klubben | 4267 | 2.994 | 2.914 | 0.219 | 0.123 |
| 450+ min i nya klubben | 2888 | 6.374 | 6.375 | 0.107 | 0.094 |

Valideringsfelet 2025-26 ändras -0.15 %. Regeln för 4.1.1: nyförvärvslogiken används bara om valideringsfelet inte blir sämre. **Används.** Parametrarna (NEW_K 3, NEW_LOW 0,5, NEW_SHRINK 10, NEW_TEAM_EXP 0,5) är antaganden; NEW_LOW_COST (£5,0) valdes på träningssäsongerna. Lagjusteringen (0, 0,5 eller 1) gav under 0,01 % skillnad.


## Vad som inte fanns historiskt

- Utan fplcache-kopior: skadenyheter, status, chance_of_playing, ep_next och FPL:s lagstyrka (då räknas alla som tillgängliga). Med kopiorna (del 3 och del 2 från 4.1) finns de, som de såg ut före deadline.
- FPL-Core-Insights (straffordning), Understat och cup- och Europamatcher. Förra säsongen per spelare finns bara för nyförvärv (del 6), som live.
- Poängreglerna är dagens, men defensiva bidrag räknas bara från 2025-26 (då de infördes).
- 2026-27 pågår. BPS ändrades, så bonus i den säsongen jämförs mot en tabell från äldre säsonger.
