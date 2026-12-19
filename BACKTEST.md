# Backtest av xP-modellen

Körd 2026-12-19 med planeraren 4.1 (`python3 tools/backtest.py`). Rådata: `data/processed/backtest.json`.

## 1. Sanna prognoser (sparade före deadline)

Inga sparade prognoser med utfall ännu.

### FPL Cats egen prediction record (privat jämförelse)

Ur FPL Cats `/record`: deras prognos frystes strax före deadline, med FPL:s ep_next från samma tid. Alla spelare med utfall, även de som fick 0 minuter. Lägre MSE/MAE är bättre.

| Omgång | Spelare | FPL Cat MAE | FPL ep_next MAE | FPL Cat MSE | FPL ep_next MSE | FPL Cat ρ | FPL ep_next ρ |
|---|---|---|---|---|---|---|---|
| GW6 | 667 | 1.07 | 1.17 | 4.19 | 5.57 | 0.73 | 0.71 |
| GW7 | 667 | 1.10 | 1.28 | 3.83 | 6.10 | 0.72 | 0.65 |
| GW8 | 668 | 1.12 | 1.30 | 4.05 | 6.08 | 0.73 | 0.69 |
| GW9 | 669 | 1.02 | 1.01 | 3.26 | 3.72 | 0.76 | 0.76 |
| GW10 | 670 | 1.06 | 1.11 | 3.86 | 4.65 | 0.77 | 0.75 |
| GW11 | 672 | 1.20 | 1.20 | 4.89 | 5.64 | 0.74 | 0.71 |
| GW12 | 674 | 1.10 | 1.12 | 4.48 | 5.35 | 0.74 | 0.76 |
| GW13 | 675 | 1.01 | 1.14 | 3.31 | 4.76 | 0.77 | 0.73 |
| GW14 | 677 | 1.14 | 1.15 | 4.36 | 5.04 | 0.75 | 0.77 |
| GW15 | 679 | 1.18 | 1.16 | 4.78 | 5.44 | 0.72 | 0.71 |

Projections: [FPL Cat model](https://fplcat.com)

## 2. Tidigare säsonger (planerarens egen modell, omgång för omgång)

Prognoser från GW6, för spelare med minuter tidigare i säsongen och nyförvärv (även med 0 minuter), med match i omgången. Inga skadenyheter fanns historiskt: alla räknas som tillgängliga.

| Säsong | Fall | MAE | RMSE | Bias | ρ | MAE form5 | ρ form5 | MAE startade | Minuter MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 18698 | 1.16 | 2.21 | 0.11 | 0.72 | 1.35 | 0.61 | 2.25 | 15.2 |
| 2024-25 | 18451 | 1.16 | 2.14 | 0.10 | 0.72 | 1.34 | 0.63 | 2.17 | 15.4 |
| 2025-26 | 17383 | 1.33 | 2.30 | 0.09 | 0.71 | 1.53 | 0.60 | 2.33 | 16.4 |
| 2026-27 | 2342 | 1.48 | 2.36 | 0.08 | 0.64 | 1.69 | 0.52 | 2.31 | 16.9 |

*form5* = snittpoäng i lagets fem senaste omgångar, en enkel jämförelse.

### Start och 0 minuter (Brier, lägre är bättre)

| Säsong | Start | Start, samma chans för alla | 0 minuter | 10+ | 10+, samma chans för alla |
|---|---|---|---|---|---|
| 2023-24 | 0.095 | 0.235 | 0.098 | 0.0221 | 0.0237 |
| 2024-25 | 0.102 | 0.237 | 0.098 | 0.0194 | 0.0207 |
| 2025-26 | 0.109 | 0.242 | 0.101 | 0.0250 | 0.0263 |
| 2026-27 | 0.118 | 0.249 | 0.122 | 0.0237 | 0.0246 |

### Golv och tak (P10–P90)

Poäng är heltal, så andelen under P10 och över P90 blir under 10 % även när fördelningen stämmer. Därför jämförs utfallet med andelen modellen själv väntar sig.

| Säsong | Under P10 (väntat) | Över P90 (väntat) | Inom | Prognos 10+ | Utfall 10+ |
|---|---|---|---|---|---|
| 2023-24 | 1.6 % (1.4 %) | 6.9 % (5.5 %) | 91.5 % | 1.71 % | 2.43 % |
| 2024-25 | 1.5 % (1.4 %) | 7.0 % (5.6 %) | 91.5 % | 1.63 % | 2.11 % |
| 2025-26 | 1.5 % (1.4 %) | 7.4 % (6.0 %) | 91.1 % | 2.02 % | 2.70 % |
| 2026-27 | 3.1 % (1.8 %) | 8.5 % (6.2 %) | 88.5 % | 2.26 % | 2.52 % |

### Per position (MAE / bias / ρ)

| Säsong | MV | FÖR | MIT | ANF |
|---|---|---|---|---|
| 2023-24 | 1.07 / 0.04 / 0.75 | 1.21 / 0.04 / 0.63 | 1.12 / 0.16 / 0.77 | 1.26 / 0.19 / 0.77 |
| 2024-25 | 1.08 / 0.05 / 0.74 | 1.16 / 0.03 / 0.65 | 1.13 / 0.12 / 0.75 | 1.38 / 0.24 / 0.78 |
| 2025-26 | 1.21 / 0.06 / 0.74 | 1.47 / 0.03 / 0.65 | 1.21 / 0.12 / 0.75 | 1.41 / 0.20 / 0.74 |
| 2026-27 | 1.45 / 0.18 / 0.70 | 1.64 / 0.01 / 0.61 | 1.38 / 0.06 / 0.64 | 1.49 / 0.29 / 0.73 |

### Per prisklass (MAE / bias / ρ)

| Säsong | < £5,0 | £5,0–7,4 | £7,5–9,9 | £10,0+ |
|---|---|---|---|---|
| 2023-24 | 0.89 / 0.04 / 0.67 | 1.61 / 0.21 / 0.68 | 2.85 / 0.67 / 0.50 | 3.40 / 0.99 / 0.54 |
| 2024-25 | 0.86 / 0.03 / 0.67 | 1.55 / 0.17 / 0.66 | 2.88 / 0.48 / 0.40 | 3.46 / 0.60 / 0.58 |
| 2025-26 | 1.03 / 0.04 / 0.69 | 1.58 / 0.12 / 0.65 | 2.74 / 0.50 / 0.41 | 2.54 / 0.37 / 0.62 |
| 2026-27 | 1.20 / 0.05 / 0.67 | 1.63 / 0.09 / 0.59 | 2.67 / 0.18 / 0.33 | 3.32 / -0.07 / 0.44 |

### Kaptensval (snittpoäng för kaptenen, utan dubbling, bland de 20 mest valda)

| Säsong | Omgångar | Egen modell | form5 | Mest vald | Bästa i efterhand |
|---|---|---|---|---|---|
| 2023-24 | 33 | 7.21 | 5.27 | 5.88 | 15.55 |
| 2024-25 | 33 | 9.18 | 7.06 | 7.06 | 14.85 |
| 2025-26 | 33 | 5.88 | 4.06 | 5.45 | 13.67 |
| 2026-27 | 5 | 5.80 | 6.40 | 6.20 | 13.40 |

### Före (inställningarna när körningen startade) och efter godkända ändringar

| Säsong | MAE före | MAE efter | ρ före | ρ efter | Brier 10+ före | Brier 10+ efter | 10+ prognos före | 10+ prognos efter | 10+ utfall |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 1.163 | 1.163 | 0.724 | 0.724 | 0.02210 | 0.02210 | 1.71 % | 1.71 % | 2.43 % |
| 2024-25 | 1.163 | 1.163 | 0.724 | 0.724 | 0.01938 | 0.01938 | 1.63 % | 1.63 % | 2.11 % |
| 2025-26 | 1.326 | 1.326 | 0.714 | 0.714 | 0.02500 | 0.02500 | 2.02 % | 2.02 % | 2.70 % |
| 2026-27 | 1.484 | 1.484 | 0.645 | 0.645 | 0.02371 | 0.02371 | 2.26 % | 2.26 % | 2.52 % |

## 3. Viktprov

Vald på 2023-24 och 2024-25, prövad på 2025-26. Byte bara om felet (MSE) på 2025-26 minskar minst 0.5 %.

| Vikt | Nu | Bäst på träning | MSE validering nu | MSE validering ny | Vinst | Beslut |
|---|---|---|---|---|---|---|
| SUB_MINUTES | 22.0 | 22.0 | 5.2881 | 5.2881 | +0.00 % | behåll |
| START_RECENT_W | 0.5 | 0.5 | 5.2881 | 5.2881 | +0.00 % | behåll |
| XG_SHARE | 0.85 | 0.85 | 5.2881 | 5.2881 | +0.00 % | behåll |
| XA_SHARE | 0.85 | 0.7 | 5.2881 | 5.2873 | +0.01 % | behåll |
| TEAM_XG_W | 0.65 | 0.65 | 5.2881 | 5.2881 | +0.00 % | behåll |
| PRIOR_SCALE | 0.75 | 1.0 | 5.2881 | 5.2809 | +0.14 % | behåll |

### FPL:s svårighet mot egen lagstyrka

SquadPilot skriver i sitt repo att FPL:s egen svårighet (1–5) slog deras egna lagstyrkor när hela säsonger spelades om. Prövat här på xP-felet. vaastavs svårighet är värdet i slutet av säsongen, vilket ger FPL:s svårighet en liten fördel.

| | MSE träning | MSE 2025-26 | ρ 2025-26 | Kapten 2025-26 |
|---|---|---|---|---|
| Egen lagstyrka | 4.7139 | 5.2881 | 0.7138 | 5.88 |
| FPL:s svårighet (lutning 0.25) | 4.7205 | 5.2761 | 0.7157 | 6.48 |

Beslut: egen lagstyrka behålls (+0.23 % på 2025-26; kravet är minst 0.5 % och bättre även på träningen).

### Bonus kopplad till mål, assist och nolla

Tidigare räknades bonus oberoende av mål. Nu kommer bonus oftare när spelaren gör mål eller assist, eller (för MV och FÖR) håller nollan, enligt en tabell från tidigare säsonger. Snittet är oförändrat, så xP påverkas inte; bara golv, tak och chans till 10+.

| | Brier 10+ | Prognos 10+ | Utfall 10+ | Under P10 | Över P90 |
|---|---|---|---|---|---|
| Oberoende bonus (2025-26) | 0.02518 | 1.48 % | 2.70 % | 1.7 % | 7.8 % |
| Kopplad bonus (2025-26) | 0.02500 | 2.02 % | 2.70 % | 1.5 % | 7.4 % |

Beslut: används (+0.73 %).

### Spridning mellan matcher (MATCH_K)

| MATCH_K | Brier 10+ (träning) | Prognos 10+ | Utfall 10+ |
|---|---|---|---|
| 0.0 | 0.02075 | 1.67 % | 2.27 % |
| 8.0 | 0.02074 | 1.70 % | 2.27 % |
| 4.0 | 0.02073 | 1.72 % | 2.27 % |
| 3.0 | 0.02073 | 1.74 % | 2.27 % |
| 2.0 | 0.02072 | 1.76 % | 2.27 % |
| 1.5 | 0.02071 | 1.79 % | 2.27 % |

Validering 2025-26: 0.02500 → 0.02498 (+0.07 %). Beslut: behålls (0.0).

Uppmätta minuter per inhopp (2023-24, 2024-25, 2025-26, 2026-27): **18.2** (planeraren antog 22).

## 4. BPS → bonus 2026-27

BPS ändrades inför 2026-27. Ny tabell anpassad på GW1–10 (1199 fall), prövad på GW11+ (1233 fall), källa GW1-15 från FPL:s matchdata. Kvadratfel per match (lägre är bättre):

| Vikt BPS | Gammal tabell (äldre säsonger) | Ny tabell (2026-27) |
|---|---|---|
| 0.0 | 0.45750 | 0.45750 |
| 0.4 | 0.43536 | 0.43431 |
| 0.6 | 0.42967 | 0.42901 |
| 0.8 | 0.42757 | 0.42792 |
| 1.0 | 0.42907 | 0.43102 |

Beslut: gammal tabell behålls (den nya var inte bättre på GW11+)

## 5. Varje del för sig (4.1)

Samma omgångar, spelare (även de som fick 0 minuter) och regler i alla rader. FPL:s läge före varje deadline kommer från fplcache (senaste kopian före deadline, högst 3 dygn gammal): status, chance_of_playing, skadenyheten, lagstyrka och ep_next. MSE, lägre är bättre. Validering: 2025-26.

| Steg | MSE 2023-24 | MSE 2024-25 | MSE 2025-26 | MSE 2026-27 | ρ 2025-26 | 0 min Brier 2025-26 | Minuter MAE 2025-26 |
|---|---|---|---|---|---|---|---|
| 4.0: inga nyheter, ingen lagnormering | 5.210 | 4.818 | 5.604 | 5.830 | 0.639 | 0.1326 | 20.4 |
| + nyheter före deadline | 4.979 | 4.626 | 5.345 | 5.575 | 0.712 | 0.1069 | 17.4 |
| + FPL:s lagstyrka | 4.974 | 4.624 | 5.342 | 5.569 | 0.712 | 0.1069 | 17.4 |
| + lagnormerad startchans (FPL Forecast) | 4.886 | 4.551 | 5.270 | 5.523 | 0.715 | 0.1014 | 16.4 |
| + ep_next (EP_BLEND), som live | 4.866 | 4.560 | 5.288 | 5.558 | 0.714 | 0.1014 | 16.4 |
| FPL:s ep_next ensam (jämförelse) | 6.088 | 5.775 | 6.633 | 7.420 | 0.635 | – | – |


## 6. Nyförvärv (4.1.1)

Spelare som kom till klubben efter säsongens första omgång (vaastav: ny klubb eller ny i spelet). I 4.1 fick en spelare med 0 minuter startchans 0, och matcherna innan han kom räknades som missade starter. I 4.1.1 räknas bara klubbens matcher sedan han kom, med en förhandsbedömning: förra säsongens startandel (krympt mot positionens och prisklassens nivå) och takt (justerad för lagstyrka), annars halva nivån för positionen och prisklassen (från £5,0). Samma fall i båda raderna, även nyförvärv med 0 minuter. MSE, lägre är bättre.

| Säsong | Fall | MSE 4.1 | MSE 4.1.1 | Nyförvärv | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 | 0 min Brier 4.1 | 0 min Brier 4.1.1 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 18698 | 4.8713 | 4.8658 | 5032 | 2.323 | 2.297 | 0.081 | 0.049 | 0.0842 | 0.0797 |
| 2024-25 | 18451 | 4.5629 | 4.5601 | 4453 | 1.878 | 1.860 | 0.054 | 0.014 | 0.0771 | 0.0725 |
| 2025-26 (validering) | 17383 | 5.2951 | 5.2881 | 3993 | 2.632 | 2.594 | 0.104 | 0.033 | 0.0887 | 0.0821 |

Nyförvärv per underlag i nya klubben (alla säsonger ihop):

| Grupp | Fall | MSE 4.1 | MSE 4.1.1 | Bias 4.1 | Bias 4.1.1 |
|---|---|---|---|---|---|
| 0 min i nya klubben | 6323 | 0.173 | 0.158 | 0.009 | -0.025 |
| 1–449 min i nya klubben | 4267 | 2.839 | 2.775 | 0.181 | 0.094 |
| 450+ min i nya klubben | 2888 | 6.009 | 6.008 | 0.083 | 0.067 |

Valideringsfelet 2025-26 ändras -0.13 %. Regeln för 4.1.1: nyförvärvslogiken används bara om valideringsfelet inte blir sämre. **Används.** Parametrarna (NEW_K 3, NEW_LOW 0,5, NEW_SHRINK 10, NEW_TEAM_EXP 0,5) är antaganden; NEW_LOW_COST (£5,0) valdes på träningssäsongerna. Lagjusteringen (0, 0,5 eller 1) gav under 0,01 % skillnad.


## Vad som inte fanns historiskt

- Utan fplcache-kopior: skadenyheter, status, chance_of_playing, ep_next och FPL:s lagstyrka (då räknas alla som tillgängliga). Med kopiorna (del 3 och del 2 från 4.1) finns de, som de såg ut före deadline.
- FPL-Core-Insights (straffordning), Understat och cup- och Europamatcher. Förra säsongen per spelare finns bara för nyförvärv (del 6), som live.
- Poängreglerna är dagens, men defensiva bidrag räknas bara från 2025-26 (då de infördes).
- 2026-27 pågår. BPS ändrades, så bonus i den säsongen jämförs mot en tabell från äldre säsonger.
