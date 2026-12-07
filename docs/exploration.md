# Exploration guided by the decision

Step 2.5 of the playbook: what moves the Spanish day-ahead price and how much a battery is worth, before any model. Evidence: the notebook [analysis/f2/exploration.ipynb](../analysis/f2/exploration.ipynb) (`make exploration`), run on data `data-2026-12-07-c6a90843` (OMIE's final prices, 1 January 2018 to 7 December 2026).

Every euro figure is the **ceiling**: what the reference battery of [battery.md](battery.md) (1 MW, 2 MWh, 88 % round trip, 15 EUR/MWh of wear, at most 2 cycles a day, empty at midnight) would earn if it knew the actual prices in advance (perfect foresight, D-037). No forecast can beat it; models will be reported as a share of it. No model was evaluated on the test period (D-013).

## Findings

1. **The ceiling went from almost nothing to over 200 EUR per day.**

   | Year | Mean price (EUR/MWh) | Mean daily spread | Ceiling, EUR/day | EUR/year (per MW) | Cycles/day | Idle days |
   |---|---|---|---|---|---|---|
   | 2018 | 57.3 | 18.4 | 4.5 | 1,651 | 0.27 | 272 |
   | 2019 | 47.7 | 16.9 | 3.6 | 1,304 | 0.23 | 285 |
   | 2020 | 34.0 | 16.9 | 3.2 | 1,182 | 0.28 | 260 |
   | 2021 | 111.9 | 49.6 | 45.5 | 16,617 | 0.89 | 93 |
   | 2022 | 167.5 | 94.4 | 117.5 | 42,892 | 1.32 | 11 |
   | 2023 | 87.1 | 73.3 | 96.7 | 35,310 | 1.37 | 6 |
   | 2024 | 63.0 | 71.3 | 98.3 | 35,985 | 1.25 | 26 |
   | 2025 | 65.3 | 100.4 | 155.8 | 56,852 | 1.44 | 1 |
   | 2026 (to 7 Dec) | 93.9 | 143.6 | 227.2 | 77,482 | 1.36 | 1 |

   Before 2021 the battery stayed idle three days in four: a spread of 17 EUR/MWh does not cover the losses and the wear (selling must beat `buy / 0.88 + 15`). A battery's value is a recent phenomenon, and the history before 2021 says little about it.

2. **The spread is solar against gas.** Solar pulls the middle of the day down (spring 2026: about 5 EUR/MWh from 10:00 to 16:00) while the evening is set by gas plants. Since 2023 the daily spread explains the ceiling almost entirely (correlation 0.96). In the second half of 2026 gas went from about 40 to 69 EUR/MWh on average and the ceiling reached 300 to 380 EUR/day a month.

3. **Negative prices are new and growing**: none before 2024; 2.8 % of periods in 2024, 3.9 % in 2025, 8.6 % in 2026 (13 % at zero or below), never below -15 EUR/MWh. The battery is paid to charge then; the optimiser must allow it (case 4 of battery.md).

4. **Regimes** (euros per day of the ceiling): before the gas crisis 3.8; gas crisis 69 (114 with the Iberian exception); 2023 97; 2024 to September 2025 125; quarter-hour market 209. The blackout of 28 April 2025 left no mark on the day-ahead price of that day (its auction closed the day before): 126 EUR, an ordinary day.

5. **Portugal adds little so far.** The zones split in 3 % to 11 % of periods, more each year (2026: 11 %, average gap 15.5 EUR/MWh). A linear forecast fitted on 2022 to November 2024 does slightly worse on the validation period with Portugal's past prices than without (MAE 15.68 against 15.34 EUR/MWh). The group stays for the ablation in euros (D-012), with low expectations.

6. **The planned test period is not like the validation period** (market facts only):

   | Period | Days | Mean price | Gas | Mean spread | Ceiling, EUR/day | 10th - 90th percentile | Negative days |
   |---|---|---|---|---|---|---|---|
   | Validation, Dec 2024 - Nov 2025 | 365 | 68.1 | 37.5 | 100.7 | 157.3 | 55 - 263 | 89 |
   | of which hourly (to Sep 2025) | 304 | 68.3 | 38.9 | 99.0 | 153.9 | 50 - 261 | 85 |
   | Test, Dec 2025 - Nov 2026 | 365 | 90.0 | 54.3 | 137.9 | 216.6 | 42 - 384 | 121 |
   | first half (Dec - May) | 182 | 51.3 | 39.7 | 91.8 | 135.3 | 33 - 256 | 82 |
   | second half (Jun - Nov) | 183 | 128.4 | 68.9 | 183.7 | 297.4 | 151 - 430 | 39 |

   The test period's ceiling is 38 % higher, almost all of it from the second half (gas). And the validation period is hourly for 304 of its 365 days, while the test is all quarter-hours (F0: deciding per quarter-hour adds about 4 %). Euros alone would not compare across the two periods; the share of the ceiling captured does. Decision D-038: the periods stay, and they are compared through the share of the ceiling captured, with the euros beside it.
