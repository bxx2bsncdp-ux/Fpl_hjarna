# Backtest av xP-modellen

Körd 2026-12-19 med planeraren 3.4 (`python3 tools/backtest.py`). Rådata: `data/processed/backtest.json`.

## 1. Sanna prognoser (sparade före deadline)

Inga sparade prognoser med utfall ännu.

## 2. Tidigare säsonger (planerarens egen modell, omgång för omgång)

Prognoser från GW6, för spelare med minuter tidigare i säsongen och match i omgången. Inga skadenyheter fanns historiskt: alla räknas som tillgängliga.

| Säsong | Fall | MAE | RMSE | Bias | ρ | MAE form5 | ρ form5 | MAE startade | Minuter MAE |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 16225 | 1.44 | 2.44 | 0.10 | 0.61 | 1.55 | 0.56 | 2.26 | 20.9 |
| 2024-25 | 16330 | 1.39 | 2.32 | 0.08 | 0.62 | 1.50 | 0.58 | 2.17 | 20.2 |
| 2025-26 | 15744 | 1.55 | 2.48 | 0.07 | 0.61 | 1.69 | 0.54 | 2.33 | 20.9 |
| 2026-27 | 2211 | 1.66 | 2.47 | 0.05 | 0.55 | 1.78 | 0.48 | 2.32 | 20.3 |

*form5* = snittpoäng i lagets fem senaste omgångar, en enkel jämförelse.

### Start och 0 minuter (Brier, lägre är bättre)

| Säsong | Start | Start, samma chans för alla | 0 minuter | 10+ | 10+, samma chans för alla |
|---|---|---|---|---|---|
| 2023-24 | 0.133 | 0.245 | 0.145 | 0.0256 | 0.0272 |
| 2024-25 | 0.135 | 0.246 | 0.138 | 0.0220 | 0.0233 |
| 2025-26 | 0.141 | 0.248 | 0.141 | 0.0277 | 0.0288 |
| 2026-27 | 0.141 | 0.250 | 0.153 | 0.0252 | 0.0260 |

### Golv och tak (P10–P90)

Poäng är heltal, så andelen under P10 och över P90 blir under 10 % även när fördelningen stämmer. Därför jämförs utfallet med andelen modellen själv väntar sig.

| Säsong | Under P10 (väntat) | Över P90 (väntat) | Inom | Prognos 10+ | Utfall 10+ |
|---|---|---|---|---|---|
| 2023-24 | 2.3 % (1.6 %) | 8.5 % (6.8 %) | 89.3 % | 1.95 % | 2.80 % |
| 2024-25 | 2.1 % (1.5 %) | 8.4 % (6.7 %) | 89.5 % | 1.81 % | 2.39 % |
| 2025-26 | 2.1 % (1.5 %) | 8.9 % (7.0 %) | 88.9 % | 2.19 % | 2.97 % |
| 2026-27 | 3.2 % (1.8 %) | 9.3 % (6.8 %) | 87.5 % | 2.41 % | 2.67 % |

### Per position (MAE / bias / ρ)

| Säsong | MV | FÖR | MIT | ANF |
|---|---|---|---|---|
| 2023-24 | 1.54 / 0.07 / 0.62 | 1.49 / -0.02 / 0.51 | 1.35 / 0.16 / 0.66 | 1.53 / 0.19 / 0.67 |
| 2024-25 | 1.39 / 0.09 / 0.68 | 1.40 / -0.02 / 0.56 | 1.32 / 0.14 / 0.64 | 1.64 / 0.21 / 0.67 |
| 2025-26 | 1.54 / 0.07 / 0.65 | 1.72 / -0.03 / 0.54 | 1.43 / 0.10 / 0.64 | 1.54 / 0.26 / 0.66 |
| 2026-27 | 1.90 / 0.25 / 0.43 | 1.78 / -0.05 / 0.53 | 1.53 / 0.06 / 0.53 | 1.67 / 0.22 / 0.64 |

### Per prisklass (MAE / bias / ρ)

| Säsong | < £5,0 | £5,0–7,4 | £7,5–9,9 | £10,0+ |
|---|---|---|---|---|
| 2023-24 | 1.16 / 0.01 / 0.58 | 1.77 / 0.20 / 0.57 | 3.03 / 0.74 / 0.40 | 3.71 / 1.08 / 0.41 |
| 2024-25 | 1.10 / 0.00 / 0.59 | 1.67 / 0.16 / 0.57 | 2.99 / 0.61 / 0.35 | 3.69 / 0.58 / 0.49 |
| 2025-26 | 1.31 / 0.00 / 0.60 | 1.70 / 0.11 / 0.56 | 2.85 / 0.60 / 0.31 | 2.73 / 0.50 / 0.58 |
| 2026-27 | 1.42 / 0.01 / 0.57 | 1.74 / 0.08 / 0.51 | 2.95 / 0.02 / 0.22 | 3.42 / 0.04 / 0.42 |

### Kaptensval (snittpoäng för kaptenen, utan dubbling, bland de 20 mest valda)

| Säsong | Omgångar | Egen modell | form5 | Mest vald | Bästa i efterhand |
|---|---|---|---|---|---|
| 2023-24 | 33 | 7.06 | 5.27 | 5.88 | 15.55 |
| 2024-25 | 33 | 8.55 | 7.06 | 7.06 | 14.85 |
| 2025-26 | 33 | 6.06 | 4.06 | 5.45 | 13.67 |
| 2026-27 | 5 | 7.40 | 6.40 | 6.20 | 13.40 |

### Före (inställningarna när körningen startade) och efter godkända ändringar

| Säsong | MAE före | MAE efter | ρ före | ρ efter | Brier 10+ före | Brier 10+ efter | 10+ prognos före | 10+ prognos efter | 10+ utfall |
|---|---|---|---|---|---|---|---|---|---|
| 2023-24 | 1.436 | 1.436 | 0.613 | 0.613 | 0.02561 | 0.02561 | 1.95 % | 1.95 % | 2.80 % |
| 2024-25 | 1.388 | 1.388 | 0.624 | 0.624 | 0.02199 | 0.02199 | 1.81 % | 1.81 % | 2.39 % |
| 2025-26 | 1.552 | 1.552 | 0.605 | 0.605 | 0.02767 | 0.02767 | 2.19 % | 2.19 % | 2.97 % |
| 2026-27 | 1.655 | 1.655 | 0.546 | 0.546 | 0.02518 | 0.02518 | 2.41 % | 2.41 % | 2.67 % |

## 3. Viktprov

Vald på 2023-24 och 2024-25, prövad på 2025-26. Byte bara om felet (MSE) på 2025-26 minskar minst 0.5 %.

| Vikt | Nu | Bäst på träning | MSE validering nu | MSE validering ny | Vinst | Beslut |
|---|---|---|---|---|---|---|
| SUB_MINUTES | 22.0 | 22.0 | 6.1338 | 6.1338 | +0.00 % | behåll |
| START_RECENT_W | 0.75 | 0.75 | 6.1338 | 6.1338 | +0.00 % | behåll |
| XG_SHARE | 0.85 | 0.7 | 6.1338 | 6.136 | -0.03 % | behåll |
| XA_SHARE | 0.85 | 0.7 | 6.1338 | 6.1322 | +0.03 % | behåll |
| TEAM_XG_W | 0.65 | 0.65 | 6.1338 | 6.1338 | +0.00 % | behåll |
| PRIOR_SCALE | 0.75 | 1.0 | 6.1338 | 6.1256 | +0.13 % | behåll |

### FPL:s svårighet mot egen lagstyrka

SquadPilot skriver i sitt repo att FPL:s egen svårighet (1–5) slog deras egna lagstyrkor när hela säsonger spelades om. Prövat här på xP-felet. vaastavs svårighet är värdet i slutet av säsongen, vilket ger FPL:s svårighet en liten fördel.

| | MSE träning | MSE 2025-26 | ρ 2025-26 | Kapten 2025-26 |
|---|---|---|---|---|
| Egen lagstyrka | 5.6725 | 6.1338 | 0.6051 | 6.06 |
| FPL:s svårighet (lutning 0.2) | 5.6934 | 6.1299 | 0.6074 | 7.12 |

Beslut: egen lagstyrka behålls (+0.06 % på 2025-26; kravet är minst 0.5 % och bättre även på träningen).

### Bonus kopplad till mål, assist och nolla

Tidigare räknades bonus oberoende av mål. Nu kommer bonus oftare när spelaren gör mål eller assist, eller (för MV och FÖR) håller nollan, enligt en tabell från tidigare säsonger. Snittet är oförändrat, så xP påverkas inte; bara golv, tak och chans till 10+.

| | Brier 10+ | Prognos 10+ | Utfall 10+ | Under P10 | Över P90 |
|---|---|---|---|---|---|
| Oberoende bonus (2025-26) | 0.02786 | 1.59 % | 2.97 % | 2.3 % | 9.4 % |
| Kopplad bonus (2025-26) | 0.02767 | 2.19 % | 2.97 % | 2.1 % | 9.0 % |

Beslut: används (+0.69 %).

### Spridning mellan matcher (MATCH_K)

| MATCH_K | Brier 10+ (träning) | Prognos 10+ | Utfall 10+ |
|---|---|---|---|
| 0.0 | 0.02380 | 1.88 % | 2.59 % |
| 8.0 | 0.02379 | 1.92 % | 2.59 % |
| 4.0 | 0.02378 | 1.95 % | 2.59 % |
| 3.0 | 0.02377 | 1.96 % | 2.59 % |
| 2.0 | 0.02376 | 1.99 % | 2.59 % |
| 1.5 | 0.02375 | 2.02 % | 2.59 % |

Validering 2025-26: 0.02767 → 0.02765 (+0.07 %). Beslut: behålls (0.0).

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

## Vad som inte fanns historiskt

- Skadenyheter, status och chance_of_playing. Modellen ser bara att en spelare slutat starta. Det gör att Brier för 0 minuter och felet för dyra spelare blir sämre än i verklig användning.
- FPL:s ep_next före deadline. vaastavs xP-kolumn sparas efter omgången och läcker facit, så FPL jämförs bara i del 1.
- FPL-Core-Insights (straffordning), Understat, förra säsongen per spelare, cup- och Europamatcher och FPL:s lagstyrka.
- Poängreglerna är dagens, men defensiva bidrag räknas bara från 2025-26 (då de infördes).
- 2026-27 pågår. BPS ändrades, så bonus i den säsongen jämförs mot en tabell från äldre säsonger.
