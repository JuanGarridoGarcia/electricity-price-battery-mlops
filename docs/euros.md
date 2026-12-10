# Every forecast in euros

Playbook phase F4, step 4.3. Version 1, 10 December 2026. How a price becomes a battery plan is in [battery.md](battery.md) (section 6, the optimiser of step 4.1); the baseline strategies are in [strategies.md](strategies.md); the forecasts are those of F3 ([backtest.md](backtest.md)). Decision D-066 (the segments) is in [decisions.md](decisions.md).

## 1. What is measured

Each forecast run of F3 gives a price for every period of the next day. The optimiser of step 4.1 plans the reference battery (1 MW, 2 MWh, 88 % round trip, 15 EUR/MWh of degradation) on that price, and the plan is settled with the final OMIE price, the money the battery would really have made. The forecast used is the run's point forecast, the same number its MAE scores, so "a lower MAE against more euros" compares like with like. Calibration (D-054) does not move the point forecast, so the calibrated runs give the same euros and are not listed apart; the quantiles and scenarios come in step 4.4.

Next to the forecasts run the baselines of step 4.2 on the same days: the ceiling (`perfect_foresight`, planned with the actual prices), the `naive` (tomorrow like today), the `fixed_rule` (a timetable by month and hour, D-063) and `mean7` (the mean of the last 7 days, D-005). Code `src/electricity_battery/battery/euros.py`; command `make euros PLAN=official`, about a minute per plan.

The forecasts of each plan are the best recipe of each family in that plan on validation ([backtest.md](backtest.md)) and the two means of D-053 built from them: in the official plan (11:00) `lear_ensemble`, `lightgbm_from_2023` and `mlp_lear_inputs_from_2019`; in the fallback plan (10:00) `lear_from_2023`, `lightgbm_from_2019_weighted` and `mlp_extended_from_2019`. `combination_classics` is the mean of the LEAR and the LightGBM, `combination_with_mlp` adds the network.

- **Period** (D-038, D-064): validation, 1 December 2024 to 30 November 2025, 365 days. The test period comes once, in step 4.5, with everything chosen.
- **Paired comparisons**: a difference between two strategies is the mean over the same days of their daily euros. Its 95 % interval comes from a moving-block bootstrap: 5,000 resamples of the year built from blocks of 7 days in a row, because the days of a week are alike and resampling single days would make the interval too narrow (test T-213). An interval that leaves out zero is called clear. Two strategies differ by about 28 EUR on a typical day, so only a few euros a day over a year can be told apart from noise.
- **Missing forecasts**: a day where a forecast misses a period is left out for every strategy and counted (T-215). No forecast missed any day.
- **Segments** (D-066): the seasons, working days against weekends and holidays, days with a price at or below 0, spike days (the 10 % with the highest daily maximum), hourly against quarter-hour days, and thirds of the days by the money at stake (the ceiling of the day). A segment of fewer than 30 days would be shown but would not decide; all of them have more.

The tables are checked against the saved runs by test T-219. Data version `data-2026-12-07-c6a90843`.

## 2. Official plan (11:00)

### Euros and MAE

EUR/day and capture rate (total euros / total of the ceiling) of the reference battery; MAE of the forecast in EUR/MWh over the same days; equivalent full cycles per day; share of losing days; worst day; and the correlation over days between a day's MAE and the euros lost against the ceiling that day.

<!-- euros official -->

| Strategy | EUR/day | Capture | MAE (EUR/MWh) | Cycles/day | Losing days | Worst day (EUR) | Daily MAE and lost euros |
|---|---|---|---|---|---|---|---|
| `perfect_foresight` | 157.25 | 100.0 % | - | 1.44 | 0.0 % | 0.00 | - |
| `naive` | 132.27 | 84.1 % | 20.29 | 1.44 | 2.5 % | -63.71 | 0.44 |
| `fixed_rule` | 133.34 | 84.8 % | 35.70 | 1.34 | 3.0 % | -20.65 | 0.12 |
| `mean7` | 138.42 | 88.0 % | 24.32 | 1.48 | 2.7 % | -47.93 | 0.18 |
| `combination_with_mlp` | 148.19 | 94.2 % | 11.54 | 1.44 | 0.5 % | -15.06 | 0.10 |
| `combination_classics` | 147.85 | 94.0 % | 12.02 | 1.45 | 0.5 % | -15.15 | 0.08 |
| `lear_ensemble` | 145.90 | 92.8 % | 13.65 | 1.45 | 0.5 % | -14.37 | 0.15 |
| `lightgbm_from_2023` | 145.71 | 92.7 % | 11.69 | 1.45 | 1.1 % | -8.73 | 0.14 |
| `mlp_lear_inputs_from_2019` | 145.06 | 92.2 % | 12.26 | 1.40 | 0.5 % | -10.43 | 0.13 |

Rank correlation (Spearman) between MAE and euros per day over the eight strategies with a forecast: -0.81.

### Paired differences

Euros per day of the first strategy minus the second, with the 95 % block bootstrap interval.

<!-- paired official -->

| Strategy | Against | Difference (EUR/day) | 95 % interval | Clear |
|---|---|---|---|---|
| `lear_ensemble` | `naive` | +13.62 | [10.58; 16.66] | yes |
| `lear_ensemble` | `fixed_rule` | +12.55 | [9.05; 16.21] | yes |
| `lear_ensemble` | `mean7` | +7.48 | [4.70; 10.12] | yes |
| `lightgbm_from_2023` | `naive` | +13.44 | [10.97; 16.18] | yes |
| `lightgbm_from_2023` | `fixed_rule` | +12.37 | [9.16; 15.84] | yes |
| `lightgbm_from_2023` | `mean7` | +7.30 | [4.73; 9.95] | yes |
| `mlp_lear_inputs_from_2019` | `naive` | +12.79 | [9.76; 15.88] | yes |
| `mlp_lear_inputs_from_2019` | `fixed_rule` | +11.72 | [8.41; 15.07] | yes |
| `mlp_lear_inputs_from_2019` | `mean7` | +6.65 | [3.89; 9.23] | yes |
| `combination_classics` | `naive` | +15.58 | [12.96; 18.35] | yes |
| `combination_classics` | `fixed_rule` | +14.50 | [11.32; 18.05] | yes |
| `combination_classics` | `mean7` | +9.43 | [6.96; 12.08] | yes |
| `combination_with_mlp` | `naive` | +15.92 | [13.19; 18.69] | yes |
| `combination_with_mlp` | `fixed_rule` | +14.85 | [11.59; 18.26] | yes |
| `combination_with_mlp` | `mean7` | +9.78 | [7.19; 12.33] | yes |
| `lear_ensemble` | `lightgbm_from_2023` | +0.18 | [-1.55; 1.70] | no |
| `lear_ensemble` | `mlp_lear_inputs_from_2019` | +0.83 | [-0.66; 2.34] | no |
| `lear_ensemble` | `combination_classics` | -1.95 | [-3.07; -1.07] | yes |
| `lear_ensemble` | `combination_with_mlp` | -2.29 | [-3.45; -1.21] | yes |
| `lightgbm_from_2023` | `mlp_lear_inputs_from_2019` | +0.65 | [-0.99; 2.67] | no |
| `lightgbm_from_2023` | `combination_classics` | -2.13 | [-3.11; -1.19] | yes |
| `lightgbm_from_2023` | `combination_with_mlp` | -2.48 | [-3.45; -1.38] | yes |
| `mlp_lear_inputs_from_2019` | `combination_classics` | -2.79 | [-4.33; -1.58] | yes |
| `mlp_lear_inputs_from_2019` | `combination_with_mlp` | -3.13 | [-4.44; -2.04] | yes |
| `combination_classics` | `combination_with_mlp` | -0.34 | [-0.78; 0.20] | no |
| `fixed_rule` | `naive` | +1.07 | [-2.31; 4.36] | no |
| `mean7` | `naive` | +6.14 | [3.36; 9.02] | yes |

### By segment

EUR/day and capture rate of every strategy in every segment of D-066.

<!-- segments official -->

| Segment | Days | `perfect_foresight` | `naive` | `fixed_rule` | `mean7` | `combination_with_mlp` | `combination_classics` | `lear_ensemble` | `lightgbm_from_2023` | `mlp_lear_inputs_from_2019` |
|---|---|---|---|---|---|---|---|---|---|---|
| all days | 365 | 157.3 (100 %) | 132.3 (84 %) | 133.3 (85 %) | 138.4 (88 %) | 148.2 (94 %) | 147.8 (94 %) | 145.9 (93 %) | 145.7 (93 %) | 145.1 (92 %) |
| winter 2024-25 | 90 | 138.2 (100 %) | 104.8 (76 %) | 107.0 (77 %) | 112.6 (82 %) | 127.3 (92 %) | 126.3 (91 %) | 126.1 (91 %) | 123.1 (89 %) | 124.9 (90 %) |
| spring 2025 | 92 | 141.8 (100 %) | 118.1 (83 %) | 118.5 (84 %) | 121.6 (86 %) | 133.6 (94 %) | 133.2 (94 %) | 131.7 (93 %) | 131.9 (93 %) | 128.5 (91 %) |
| summer 2025 | 92 | 169.7 (100 %) | 156.6 (92 %) | 159.8 (94 %) | 160.4 (95 %) | 164.5 (97 %) | 164.5 (97 %) | 159.9 (94 %) | 163.9 (97 %) | 162.4 (96 %) |
| autumn 2025 | 91 | 179.2 (100 %) | 149.2 (83 %) | 147.7 (82 %) | 158.6 (89 %) | 167.1 (93 %) | 167.1 (93 %) | 165.7 (92 %) | 163.7 (91 %) | 164.2 (92 %) |
| working days | 253 | 167.9 (100 %) | 141.4 (84 %) | 143.4 (85 %) | 150.5 (90 %) | 157.8 (94 %) | 157.6 (94 %) | 155.2 (92 %) | 155.3 (92 %) | 154.1 (92 %) |
| weekends and holidays | 112 | 133.2 (100 %) | 111.6 (84 %) | 110.6 (83 %) | 111.1 (83 %) | 126.5 (95 %) | 125.9 (94 %) | 124.8 (94 %) | 124.1 (93 %) | 124.6 (94 %) |
| days with a price at or below 0 | 119 | 152.3 (100 %) | 134.9 (89 %) | 133.7 (88 %) | 138.1 (91 %) | 146.4 (96 %) | 146.0 (96 %) | 144.4 (95 %) | 144.9 (95 %) | 143.1 (94 %) |
| spike days (top 10%) | 37 | 225.0 (100 %) | 184.3 (82 %) | 190.3 (85 %) | 204.6 (91 %) | 211.0 (94 %) | 209.6 (93 %) | 208.6 (93 %) | 207.3 (92 %) | 206.1 (92 %) |
| hourly days | 304 | 153.9 (100 %) | 130.9 (85 %) | 132.8 (86 %) | 136.1 (88 %) | 146.0 (95 %) | 145.6 (95 %) | 143.5 (93 %) | 143.7 (93 %) | 142.9 (93 %) |
| quarter-hour days | 61 | 174.0 (100 %) | 139.0 (80 %) | 135.8 (78 %) | 149.8 (86 %) | 159.3 (92 %) | 159.2 (91 %) | 157.9 (91 %) | 155.6 (89 %) | 155.8 (90 %) |
| low stake | 121 | 72.4 (100 %) | 52.7 (73 %) | 53.6 (74 %) | 53.7 (74 %) | 64.0 (88 %) | 63.3 (87 %) | 62.4 (86 %) | 61.6 (85 %) | 61.0 (84 %) |
| middle stake | 122 | 153.8 (100 %) | 131.4 (85 %) | 131.9 (86 %) | 137.7 (90 %) | 144.9 (94 %) | 144.8 (94 %) | 142.3 (93 %) | 142.7 (93 %) | 141.3 (92 %) |
| high stake | 122 | 244.9 (100 %) | 212.0 (87 %) | 213.9 (87 %) | 223.1 (91 %) | 235.0 (96 %) | 234.7 (96 %) | 232.4 (95 %) | 232.2 (95 %) | 232.2 (95 %) |

### Battery scenarios

The same forecasts with the 4-hour battery of D-008 (1 MW, 4 MWh) and with the 7 % tax on sales at a positive price of D-006; each battery is planned again for its own parameters.

<!-- batteries official -->

| Strategy | 2 MWh (reference) | 4 MWh (D-008) | 7 % tax (D-006) |
|---|---|---|---|
| `perfect_foresight` | 157.25 (100.0 %) | 256.12 (100.0 %) | 136.27 (100.0 %) |
| `naive` | 132.27 (84.1 %) | 222.53 (86.9 %) | 112.92 (82.9 %) |
| `fixed_rule` | 133.34 (84.8 %) | 221.73 (86.6 %) | 109.97 (80.7 %) |
| `mean7` | 138.42 (88.0 %) | 231.24 (90.3 %) | 117.51 (86.2 %) |
| `combination_with_mlp` | 148.19 (94.2 %) | 245.12 (95.7 %) | 126.98 (93.2 %) |
| `combination_classics` | 147.85 (94.0 %) | 245.15 (95.7 %) | 126.86 (93.1 %) |
| `lear_ensemble` | 145.90 (92.8 %) | 242.30 (94.6 %) | 125.95 (92.4 %) |
| `lightgbm_from_2023` | 145.71 (92.7 %) | 242.75 (94.8 %) | 123.91 (90.9 %) |
| `mlp_lear_inputs_from_2019` | 145.06 (92.2 %) | 242.04 (94.5 %) | 123.23 (90.4 %) |

## 3. Fallback plan (10:00)

The plan of 10:00, used when the 11:00 one cannot be made (D-031): REE's forecasts for the next day are not out yet, so the models see less.

### Euros and MAE

<!-- euros fallback -->

| Strategy | EUR/day | Capture | MAE (EUR/MWh) | Cycles/day | Losing days | Worst day (EUR) | Daily MAE and lost euros |
|---|---|---|---|---|---|---|---|
| `perfect_foresight` | 157.25 | 100.0 % | - | 1.44 | 0.0 % | 0.00 | - |
| `naive` | 132.27 | 84.1 % | 20.29 | 1.44 | 2.5 % | -63.71 | 0.44 |
| `fixed_rule` | 133.34 | 84.8 % | 35.70 | 1.34 | 3.0 % | -20.65 | 0.12 |
| `mean7` | 138.42 | 88.0 % | 24.32 | 1.48 | 2.7 % | -47.93 | 0.18 |
| `combination_with_mlp` | 145.10 | 92.3 % | 15.67 | 1.43 | 1.1 % | -15.51 | 0.12 |
| `combination_classics` | 144.34 | 91.8 % | 16.10 | 1.44 | 1.1 % | -44.14 | 0.17 |
| `lear_from_2023` | 142.28 | 90.5 % | 16.69 | 1.48 | 1.6 % | -25.34 | 0.12 |
| `mlp_extended_from_2019` | 141.85 | 90.2 % | 16.30 | 1.37 | 1.1 % | -10.82 | 0.18 |
| `lightgbm_from_2019_weighted` | 139.54 | 88.7 % | 17.05 | 1.40 | 2.2 % | -56.25 | 0.22 |

Rank correlation (Spearman) between MAE and euros per day over the eight strategies with a forecast: -0.90.

### Paired differences

<!-- paired fallback -->

| Strategy | Against | Difference (EUR/day) | 95 % interval | Clear |
|---|---|---|---|---|
| `lear_from_2023` | `naive` | +10.00 | [7.23; 12.99] | yes |
| `lear_from_2023` | `fixed_rule` | +8.93 | [5.85; 12.33] | yes |
| `lear_from_2023` | `mean7` | +3.86 | [1.64; 6.00] | yes |
| `lightgbm_from_2019_weighted` | `naive` | +7.27 | [5.10; 9.67] | yes |
| `lightgbm_from_2019_weighted` | `fixed_rule` | +6.20 | [2.96; 9.77] | yes |
| `lightgbm_from_2019_weighted` | `mean7` | +1.13 | [-1.18; 3.48] | no |
| `mlp_extended_from_2019` | `naive` | +9.58 | [6.97; 12.33] | yes |
| `mlp_extended_from_2019` | `fixed_rule` | +8.51 | [5.61; 11.68] | yes |
| `mlp_extended_from_2019` | `mean7` | +3.44 | [0.91; 5.95] | yes |
| `combination_classics` | `naive` | +12.06 | [9.61; 14.63] | yes |
| `combination_classics` | `fixed_rule` | +10.99 | [7.72; 14.50] | yes |
| `combination_classics` | `mean7` | +5.92 | [3.61; 8.19] | yes |
| `combination_with_mlp` | `naive` | +12.82 | [10.33; 15.46] | yes |
| `combination_with_mlp` | `fixed_rule` | +11.75 | [8.57; 15.18] | yes |
| `combination_with_mlp` | `mean7` | +6.68 | [4.32; 9.04] | yes |
| `lear_from_2023` | `lightgbm_from_2019_weighted` | +2.73 | [0.70; 4.91] | yes |
| `lear_from_2023` | `mlp_extended_from_2019` | +0.43 | [-1.40; 2.17] | no |
| `lear_from_2023` | `combination_classics` | -2.06 | [-3.48; -0.67] | yes |
| `lear_from_2023` | `combination_with_mlp` | -2.82 | [-4.19; -1.50] | yes |
| `lightgbm_from_2019_weighted` | `mlp_extended_from_2019` | -2.31 | [-4.37; -0.41] | yes |
| `lightgbm_from_2019_weighted` | `combination_classics` | -4.79 | [-6.30; -3.31] | yes |
| `lightgbm_from_2019_weighted` | `combination_with_mlp` | -5.55 | [-7.21; -4.04] | yes |
| `mlp_extended_from_2019` | `combination_classics` | -2.49 | [-3.93; -0.92] | yes |
| `mlp_extended_from_2019` | `combination_with_mlp` | -3.25 | [-4.53; -1.92] | yes |
| `combination_classics` | `combination_with_mlp` | -0.76 | [-1.59; 0.00] | no |
| `fixed_rule` | `naive` | +1.07 | [-2.31; 4.36] | no |
| `mean7` | `naive` | +6.14 | [3.36; 9.02] | yes |

### By segment

<!-- segments fallback -->

| Segment | Days | `perfect_foresight` | `naive` | `fixed_rule` | `mean7` | `combination_with_mlp` | `combination_classics` | `lear_from_2023` | `mlp_extended_from_2019` | `lightgbm_from_2019_weighted` |
|---|---|---|---|---|---|---|---|---|---|---|
| all days | 365 | 157.3 (100 %) | 132.3 (84 %) | 133.3 (85 %) | 138.4 (88 %) | 145.1 (92 %) | 144.3 (92 %) | 142.3 (90 %) | 141.9 (90 %) | 139.5 (89 %) |
| winter 2024-25 | 90 | 138.2 (100 %) | 104.8 (76 %) | 107.0 (77 %) | 112.6 (82 %) | 123.1 (89 %) | 120.9 (87 %) | 119.6 (87 %) | 120.1 (87 %) | 114.4 (83 %) |
| spring 2025 | 92 | 141.8 (100 %) | 118.1 (83 %) | 118.5 (84 %) | 121.6 (86 %) | 129.2 (91 %) | 129.4 (91 %) | 126.5 (89 %) | 123.4 (87 %) | 124.6 (88 %) |
| summer 2025 | 92 | 169.7 (100 %) | 156.6 (92 %) | 159.8 (94 %) | 160.4 (95 %) | 164.2 (97 %) | 163.0 (96 %) | 160.5 (95 %) | 162.8 (96 %) | 161.5 (95 %) |
| autumn 2025 | 91 | 179.2 (100 %) | 149.2 (83 %) | 147.7 (82 %) | 158.6 (89 %) | 163.6 (91 %) | 163.7 (91 %) | 162.3 (91 %) | 160.9 (90 %) | 157.4 (88 %) |
| working days | 253 | 167.9 (100 %) | 141.4 (84 %) | 143.4 (85 %) | 150.5 (90 %) | 154.1 (92 %) | 153.7 (92 %) | 150.9 (90 %) | 150.6 (90 %) | 149.0 (89 %) |
| weekends and holidays | 112 | 133.2 (100 %) | 111.6 (84 %) | 110.6 (83 %) | 111.1 (83 %) | 124.7 (94 %) | 123.3 (93 %) | 122.9 (92 %) | 122.0 (92 %) | 118.1 (89 %) |
| days with a price at or below 0 | 119 | 152.3 (100 %) | 134.9 (89 %) | 133.7 (88 %) | 138.1 (91 %) | 143.5 (94 %) | 143.1 (94 %) | 141.2 (93 %) | 139.5 (92 %) | 139.0 (91 %) |
| spike days (top 10%) | 37 | 225.0 (100 %) | 184.3 (82 %) | 190.3 (85 %) | 204.6 (91 %) | 207.8 (92 %) | 206.7 (92 %) | 200.8 (89 %) | 204.3 (91 %) | 201.4 (89 %) |
| hourly days | 304 | 153.9 (100 %) | 130.9 (85 %) | 132.8 (86 %) | 136.1 (88 %) | 143.1 (93 %) | 142.2 (92 %) | 139.9 (91 %) | 139.9 (91 %) | 137.9 (90 %) |
| quarter-hour days | 61 | 174.0 (100 %) | 139.0 (80 %) | 135.8 (78 %) | 149.8 (86 %) | 155.3 (89 %) | 155.2 (89 %) | 154.2 (89 %) | 151.4 (87 %) | 147.7 (85 %) |
| low stake | 121 | 72.4 (100 %) | 52.7 (73 %) | 53.6 (74 %) | 53.7 (74 %) | 59.9 (83 %) | 58.9 (81 %) | 56.6 (78 %) | 59.1 (82 %) | 56.8 (78 %) |
| middle stake | 122 | 153.8 (100 %) | 131.4 (85 %) | 131.9 (86 %) | 137.7 (90 %) | 142.6 (93 %) | 142.6 (93 %) | 140.8 (92 %) | 138.8 (90 %) | 138.1 (90 %) |
| high stake | 122 | 244.9 (100 %) | 212.0 (87 %) | 213.9 (87 %) | 223.1 (91 %) | 232.1 (95 %) | 230.9 (94 %) | 228.7 (93 %) | 227.0 (93 %) | 223.0 (91 %) |

### Battery scenarios

<!-- batteries fallback -->

| Strategy | 2 MWh (reference) | 4 MWh (D-008) | 7 % tax (D-006) |
|---|---|---|---|
| `perfect_foresight` | 157.25 (100.0 %) | 256.12 (100.0 %) | 136.27 (100.0 %) |
| `naive` | 132.27 (84.1 %) | 222.53 (86.9 %) | 112.92 (82.9 %) |
| `fixed_rule` | 133.34 (84.8 %) | 221.73 (86.6 %) | 109.97 (80.7 %) |
| `mean7` | 138.42 (88.0 %) | 231.24 (90.3 %) | 117.51 (86.2 %) |
| `combination_with_mlp` | 145.10 (92.3 %) | 239.65 (93.6 %) | 123.01 (90.3 %) |
| `combination_classics` | 144.34 (91.8 %) | 238.44 (93.1 %) | 123.18 (90.4 %) |
| `lear_from_2023` | 142.28 (90.5 %) | 237.78 (92.8 %) | 120.79 (88.6 %) |
| `mlp_extended_from_2019` | 141.85 (90.2 %) | 236.55 (92.4 %) | 119.40 (87.6 %) |
| `lightgbm_from_2019_weighted` | 139.54 (88.7 %) | 232.53 (90.8 %) | 118.23 (86.8 %) |

## 4. What the euros say

1. **Every forecast pays, and clearly.** In the official plan every model earns 12.8 to 15.9 EUR/day more than the naive and 6.7 to 9.8 more than the 7-day mean, with intervals far from zero. The best, `combination_with_mlp`, makes 148.19 EUR/day, 94.2 % of the ceiling: of the 25 EUR/day the naive leaves on the table it recovers about two thirds, some 5,800 EUR a year more for a 1 MW, 2 MWh battery. In the fallback plan the gain is smaller (145.10 EUR/day, 92.3 %), and the weakest model, `lightgbm_from_2019_weighted`, cannot be told apart from the 7-day mean.
2. **A lower MAE goes with more euros, but not one for one.** Over the eight strategies with a forecast the rank correlation between MAE and euros is -0.81 (official) and -0.90 (fallback). Yet the 7-day mean has a worse MAE than the naive (24.32 against 20.29 EUR/MWh) and earns 6.14 EUR/day more, clearly; and in the official plan LEAR, with the worst MAE of the three models (13.65), earns the most of them (145.90 against 145.71 for LightGBM at 11.69), though the gaps between single models are within noise. Day by day the link is weak: the correlation between a day's MAE and the euros lost that day is 0.08 to 0.22 for the models. The battery needs the order of the prices within the day (when it is cheap, when it is dear), not their level: a forecast that is too high by the same amount all day has a large MAE and gives almost the same plan. So a model is chosen in euros (D-005), and the MAE is a guide, not the judge.
3. **Averaging models pays in euros too.** Both combinations beat every single model clearly, by 2 to 3 EUR/day in the official plan. Adding the network to LEAR and LightGBM improves the MAE (11.54 against 12.02) but its gain in euros is not clear: +0.34 EUR/day official, +0.76 fallback, intervals touching zero.
4. **Where the money is.** On the days with the most at stake (the top third by ceiling, about half of all the money) the models capture 95 to 96 % in the official plan, against 87 to 91 % for the baselines; on the days with the least, 84 to 88 % against 73 to 74 %. Winter is the hardest season (89 to 92 %) and summer the easiest (94 to 97 %), where the solar valley repeats every day and even the naive takes 92 %. Quarter-hour days, since October 2025, are captured slightly less than hourly ones (89 to 92 % against 93 to 95 %).
5. **The battery scenarios do not change the order.** With 4 MWh every strategy captures more of a larger ceiling (the best 95.7 % of 256.12 EUR/day); with the 7 % tax the ceiling falls to 136.27 EUR/day and the best keeps 93.2 %. The combinations stay first in both. No plan of any battery charges and discharges in the same period.
6. **Caveats.** These figures are on validation, where the recipes were chosen, so they are slightly optimistic; the honest figure comes once, on the test period, in step 4.5. The battery is assumed not to move the price, to follow its plan exactly and to be always available.

Next (step 4.4): the plan is made on a single price per period. With the scenarios of step 3.5, maximising the expected euros of one plan is the same as planning on the mean price (euros are linear in prices), so the scenarios can add value only through risk aversion (CVaR) or bids that depend on the price.
