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

Prognoser från GW6, för spelare med minuter tidigare i säsongen och match i omgången. Inga skadenyheter fanns historiskt: alla räknas som tillgängliga.

| Säsong | Fall | MAE | RMSE | Bias | ρ | MAE form5 | ρ form5 | MAE startade | Minuter MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 16225 | 1.32 | 2.37 | 0.14 | 0.70 | 1.55 | 0.56 | 2.25 | 17.2 |
| 2024-25 | 16330 | 1.30 | 2.27 | 0.12 | 0.70 | 1.50 | 0.58 | 2.17 | 17.0 |
| 2025-26 | 15744 | 1.45 | 2.41 | 0.11 | 0.68 | 1.69 | 0.54 | 2.33 | 17.9 |
| 2026-27 | 2211 | 1.56 | 2.42 | 0.08 | 0.62 | 1.78 | 0.48 | 2.31 | 17.7 |

*form5* = snittpoäng i lagets fem senaste omgångar, en enkel jämförelse.

### Start och 0 minuter (Brier, lägre är bättre)

| Säsong | Start | Start, samma chans för alla | 0 minuter | 10+ | 10+, samma chans för alla |
|---|---|---|---|---|---|
| 2023-24 | 0.109 | 0.245 | 0.110 | 0.0255 | 0.0272 |
| 2024-25 | 0.115 | 0.246 | 0.108 | 0.0219 | 0.0233 |
| 2025-26 | 0.121 | 0.248 | 0.110 | 0.0276 | 0.0288 |
| 2026-27 | 0.124 | 0.250 | 0.126 | 0.0251 | 0.0260 |

### Golv och tak (P10–P90)

Poäng är heltal, så andelen under P10 och över P90 blir under 10 % även när fördelningen stämmer. Därför jämförs utfallet med andelen modellen själv väntar sig.

| Säsong | Under P10 (väntat) | Över P90 (väntat) | Inom | Prognos 10+ | Utfall 10+ |
|---|---|---|---|---|---|
| 2023-24 | 1.9 % (1.6 %) | 7.7 % (5.8 %) | 90.4 % | 1.96 % | 2.80 % |
| 2024-25 | 1.7 % (1.6 %) | 7.7 % (5.8 %) | 90.5 % | 1.82 % | 2.39 % |
| 2025-26 | 1.7 % (1.6 %) | 8.1 % (6.2 %) | 90.2 % | 2.18 % | 2.97 % |
| 2026-27 | 3.3 % (1.9 %) | 8.8 % (6.2 %) | 87.9 % | 2.38 % | 2.67 % |

### Per position (MAE / bias / ρ)

| Säsong | MV | FÖR | MIT | ANF |
|---|---|---|---|---|
| 2023-24 | 1.45 / 0.08 / 0.67 | 1.37 / 0.05 / 0.60 | 1.25 / 0.18 / 0.74 | 1.40 / 0.22 / 0.76 |
| 2024-25 | 1.33 / 0.08 / 0.71 | 1.31 / 0.03 / 0.62 | 1.23 / 0.15 / 0.72 | 1.51 / 0.28 / 0.76 |
| 2025-26 | 1.49 / 0.07 / 0.66 | 1.62 / 0.02 / 0.61 | 1.31 / 0.15 / 0.73 | 1.48 / 0.24 / 0.72 |
| 2026-27 | 1.83 / 0.24 / 0.47 | 1.67 / -0.01 / 0.60 | 1.45 / 0.08 / 0.60 | 1.55 / 0.29 / 0.72 |

### Per prisklass (MAE / bias / ρ)

| Säsong | < £5,0 | £5,0–7,4 | £7,5–9,9 | £10,0+ |
|---|---|---|---|---|
| 2023-24 | 1.07 / 0.05 / 0.65 | 1.63 / 0.23 / 0.67 | 2.85 / 0.67 / 0.50 | 3.40 / 0.99 / 0.54 |
| 2024-25 | 1.02 / 0.05 / 0.65 | 1.55 / 0.19 / 0.66 | 2.88 / 0.48 / 0.40 | 3.46 / 0.59 / 0.58 |
| 2025-26 | 1.22 / 0.05 / 0.66 | 1.59 / 0.14 / 0.64 | 2.73 / 0.52 / 0.41 | 2.52 / 0.49 / 0.63 |
| 2026-27 | 1.32 / 0.04 / 0.64 | 1.65 / 0.10 / 0.58 | 2.68 / 0.21 / 0.32 | 3.32 / -0.07 / 0.44 |

### Kaptensval (snittpoäng för kaptenen, utan dubbling, bland de 20 mest valda)

| Säsong | Omgångar | Egen modell | form5 | Mest vald | Bästa i efterhand |
|---|---|---|---|---|---|
| 2023-24 | 33 | 7.21 | 5.27 | 5.88 | 15.55 |
| 2024-25 | 33 | 9.27 | 7.06 | 7.06 | 14.85 |
| 2025-26 | 33 | 5.88 | 4.06 | 5.45 | 13.67 |
| 2026-27 | 5 | 5.80 | 6.40 | 6.20 | 13.40 |

### Före (inställningarna när körningen startade) och efter godkända ändringar

| Säsong | MAE före | MAE efter | ρ före | ρ efter | Brier 10+ före | Brier 10+ efter | 10+ prognos före | 10+ prognos efter | 10+ utfall |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 1.326 | 1.321 | 0.695 | 0.697 | 0.02549 | 0.02548 | 1.96 % | 1.96 % | 2.80 % |
| 2024-25 | 1.301 | 1.297 | 0.693 | 0.695 | 0.02189 | 0.02189 | 1.82 % | 1.82 % | 2.39 % |
| 2025-26 | 1.452 | 1.450 | 0.678 | 0.679 | 0.02756 | 0.02755 | 2.19 % | 2.18 % | 2.97 % |
| 2026-27 | 1.557 | 1.559 | 0.618 | 0.617 | 0.02509 | 0.02509 | 2.38 % | 2.38 % | 2.67 % |

## 3. Viktprov

Vald på 2023-24 och 2024-25, prövad på 2025-26. Byte bara om felet (MSE) på 2025-26 minskar minst 0.5 %.

| Vikt | Nu | Bäst på träning | MSE validering nu | MSE validering ny | Vinst | Beslut |
|---|---|---|---|---|---|---|
| SUB_MINUTES | 22.0 | 22.0 | 5.857 | 5.857 | +0.00 % | behåll |
| START_RECENT_W | 0.75 | 0.5 | 5.857 | 5.8239 | +0.56 % | byt |
| XG_SHARE | 0.85 | 0.85 | 5.857 | 5.857 | +0.00 % | behåll |
| XA_SHARE | 0.85 | 0.7 | 5.857 | 5.8566 | +0.01 % | behåll |
| TEAM_XG_W | 0.65 | 0.65 | 5.857 | 5.857 | +0.00 % | behåll |
| PRIOR_SCALE | 0.75 | 1.0 | 5.857 | 5.8506 | +0.11 % | behåll |

### FPL:s svårighet mot egen lagstyrka

SquadPilot skriver i sitt repo att FPL:s egen svårighet (1–5) slog deras egna lagstyrkor när hela säsonger spelades om. Prövat här på xP-felet. vaastavs svårighet är värdet i slutet av säsongen, vilket ger FPL:s svårighet en liten fördel.

| | MSE träning | MSE 2025-26 | ρ 2025-26 | Kapten 2025-26 |
|---|---|---|---|---|
| Egen lagstyrka | 5.3652 | 5.8239 | 0.6792 | 5.88 |
| FPL:s svårighet (lutning 0.25) | 5.3737 | 5.8114 | 0.6815 | 6.52 |

Beslut: egen lagstyrka behålls (+0.22 % på 2025-26; kravet är minst 0.5 % och bättre även på träningen).

### Bonus kopplad till mål, assist och nolla

Tidigare räknades bonus oberoende av mål. Nu kommer bonus oftare när spelaren gör mål eller assist, eller (för MV och FÖR) håller nollan, enligt en tabell från tidigare säsonger. Snittet är oförändrat, så xP påverkas inte; bara golv, tak och chans till 10+.

| | Brier 10+ | Prognos 10+ | Utfall 10+ | Under P10 | Över P90 |
|---|---|---|---|---|---|
| Oberoende bonus (2025-26) | 0.02777 | 1.59 % | 2.97 % | 1.9 % | 8.5 % |
| Kopplad bonus (2025-26) | 0.02756 | 2.18 % | 2.97 % | 1.7 % | 8.1 % |

Beslut: används (+0.76 %).

### Spridning mellan matcher (MATCH_K)

| MATCH_K | Brier 10+ (träning) | Prognos 10+ | Utfall 10+ |
|---|---|---|---|
| 0.0 | 0.02368 | 1.89 % | 2.59 % |
| 8.0 | 0.02366 | 1.92 % | 2.59 % |
| 4.0 | 0.02365 | 1.95 % | 2.59 % |
| 3.0 | 0.02365 | 1.97 % | 2.59 % |
| 2.0 | 0.02364 | 1.99 % | 2.59 % |
| 1.5 | 0.02363 | 2.02 % | 2.59 % |

Validering 2025-26: 0.02755 → 0.02753 (+0.08 %). Beslut: behålls (0.0).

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
| 4.0: inga nyheter, ingen lagnormering | 5.942 | 5.405 | 6.134 | 6.099 | 0.605 | 0.1410 | 20.9 |
| + nyheter före deadline | 5.711 | 5.218 | 5.895 | 5.849 | 0.677 | 0.1162 | 18.1 |
| + FPL:s lagstyrka | 5.706 | 5.217 | 5.892 | 5.842 | 0.677 | 0.1162 | 18.1 |
| + lagnormerad startchans (FPL Forecast) | 5.638 | 5.151 | 5.829 | 5.807 | 0.680 | 0.1113 | 17.2 |
| + ep_next (EP_BLEND), som live | 5.621 | 5.164 | 5.857 | 5.857 | 0.678 | 0.1113 | 17.2 |
| FPL:s ep_next ensam (jämförelse) | 6.948 | 6.471 | 7.280 | 7.825 | 0.604 | – | – |


## Vad som inte fanns historiskt

- Utan fplcache-kopior: skadenyheter, status, chance_of_playing, ep_next och FPL:s lagstyrka (då räknas alla som tillgängliga). Med kopiorna (del 3 och del 2 från 4.1) finns de, som de såg ut före deadline.
- FPL-Core-Insights (straffordning), Understat, förra säsongen per spelare och cup- och Europamatcher.
- Poängreglerna är dagens, men defensiva bidrag räknas bara från 2025-26 (då de infördes).
- 2026-27 pågår. BPS ändrades, så bonus i den säsongen jämförs mot en tabell från äldre säsonger.
