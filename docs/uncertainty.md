# Decision under uncertainty

Playbook phase F4, step 4.4. Version 1, 10 December 2026. The question of the step: does planning the battery on the price scenarios of F3 earn more euros than planning on the point forecast? The optimiser of step 4.1 is in [battery.md](battery.md), the euro backtest of step 4.3 in [euros.md](euros.md), the calibration and scenarios in [backtest.md](backtest.md) (D-054, D-055). Decision D-067 is in [decisions.md](decisions.md).

## 1. What is compared

The battery sends one plan for the next day: how much to buy and sell in each period. With a forecast of one price per period, the optimiser of step 4.1 plans on that price (`point`). With 100 scenarios of the whole day (D-055: tomorrow's calibrated ranges, D-054, with the way past days moved together), the plan can be chosen over all of them at once. The scenario optimiser (`optimise_scenarios` in `src/electricity_battery/battery/optimiser.py`) still gives one plan, the one that maximises

    (1 - r) x (mean of its euros over the scenarios) + r x (mean of its euros over the worst 10 % of scenarios)

The second term is the CVaR at 10 % (conditional value at risk): the money of the bad days the scenarios foresee. The risk weight r goes from 0 (`risk_0.0`, only the mean: this plan is exactly the plan of the mean price of the scenarios, since euros are linear in prices; test T-222) to 1 (`risk_1.0`, only the bad scenarios). The CVaR is written as a linear programme (Rockafellar and Uryasev, 2000), so HiGHS solves a day of 100 scenarios in about 30 ms (T-228). The battery's limits are written once, for both optimisers (T-225).

- **Forecast**: the candidate of F3, `combination_with_mlp` (the mean of the LEAR, the LightGBM and the network, D-053). Its point forecast is the `point` strategy, the same plan as in [euros.md](euros.md) (test T-229). Its scenarios come from its calibrated runs with a window of 182 days and of 56 days (D-054 and D-055 keep both: Juan's reservation on the window).
- **Period**: validation, 1 December 2024 to 30 November 2025. The first 28 days have no scenarios (a calibration needs 28 past days), so 337 days are compared; the 28 are counted, not guessed (T-226).
- **Comparisons**: every plan is settled with the final OMIE price and compared with `point` on the same days, with the 7-day block bootstrap of step 4.3 (5,000 resamples, seed 2026). An interval that leaves out zero is called clear.
- **Columns**: EUR/day and capture (total euros / total of the ceiling); the mean of the worst 10 % of real days; the difference with `point` and its interval; and what the plan expected before the day, over the scenarios: its mean, and the mean of its worst 10 % of scenarios.

Code `src/electricity_battery/battery/uncertainty.py`; command `make uncertainty PLAN=official` (both windows, about 3.5 minutes per plan); results in `decision/uncertainty/` of the results copy (D-065). The tables are checked against the saved runs by test T-230. Data version `data-2026-12-07-c6a90843`.

## 2. Official plan (11:00)

### Reference battery, window 182 days

<!-- uncertainty official w182 -->

| Strategy | Risk weight | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval | Expected over the scenarios (EUR/day) | Expected worst 10 % of scenarios (EUR) |
|---|---|---|---|---|---|---|---|---|
| `point` | - | 153.46 | 94.5 % | 33.08 | - | - | 136.84 | 62.32 |
| `risk_0.0` | 0.0 | 152.19 | 93.7 % | 31.46 | -1.27 | [-2.10; -0.54] | 138.15 | 64.32 |
| `risk_0.1` | 0.1 | 152.03 | 93.6 % | 31.49 | -1.43 | [-2.32; -0.67] | 138.07 | 66.05 |
| `risk_0.3` | 0.3 | 151.68 | 93.4 % | 31.82 | -1.78 | [-2.61; -1.06] | 137.61 | 67.93 |
| `risk_0.5` | 0.5 | 150.47 | 92.7 % | 31.30 | -2.99 | [-3.88; -2.21] | 136.52 | 69.55 |
| `risk_0.7` | 0.7 | 148.16 | 91.2 % | 29.59 | -5.30 | [-6.46; -4.25] | 134.57 | 70.85 |
| `risk_1.0` | 1.0 | 142.67 | 87.9 % | 25.18 | -10.79 | [-13.50; -8.56] | 130.05 | 71.67 |

### Reference battery, window 56 days

<!-- uncertainty official w56 -->

| Strategy | Risk weight | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval | Expected over the scenarios (EUR/day) | Expected worst 10 % of scenarios (EUR) |
|---|---|---|---|---|---|---|---|---|
| `point` | - | 153.46 | 94.5 % | 33.08 | - | - | 136.68 | 55.67 |
| `risk_0.0` | 0.0 | 152.14 | 93.7 % | 31.14 | -1.32 | [-2.06; -0.63] | 137.87 | 57.03 |
| `risk_0.1` | 0.1 | 151.87 | 93.5 % | 30.68 | -1.59 | [-2.41; -0.88] | 137.77 | 58.94 |
| `risk_0.3` | 0.3 | 151.42 | 93.3 % | 30.34 | -2.04 | [-3.07; -1.14] | 137.15 | 61.31 |
| `risk_0.5` | 0.5 | 149.73 | 92.2 % | 29.97 | -3.73 | [-4.89; -2.67] | 135.41 | 63.90 |
| `risk_0.7` | 0.7 | 146.64 | 90.3 % | 27.52 | -6.82 | [-8.62; -5.21] | 132.17 | 66.06 |
| `risk_1.0` | 1.0 | 139.74 | 86.1 % | 20.75 | -13.72 | [-16.76; -11.15] | 125.95 | 67.13 |

### Every battery, window 182 days

The 4 MWh battery (D-008) and the reference battery taxed at 7 % of its sales at a positive price (D-006).

<!-- batteries official w182 -->

| Battery | Strategy | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval |
|---|---|---|---|---|---|---|
| four_hours | `point` | 253.44 | 96.0 % | 50.52 | - | - |
| four_hours | `risk_0.0` | 251.89 | 95.4 % | 48.74 | -1.55 | [-2.46; -0.72] |
| four_hours | `risk_0.3` | 251.36 | 95.2 % | 48.81 | -2.08 | [-3.25; -1.05] |
| four_hours | `risk_1.0` | 240.03 | 90.9 % | 32.25 | -13.41 | [-16.66; -10.43] |
| reference | `point` | 153.46 | 94.5 % | 33.08 | - | - |
| reference | `risk_0.0` | 152.19 | 93.7 % | 31.46 | -1.27 | [-2.10; -0.54] |
| reference | `risk_0.3` | 151.68 | 93.4 % | 31.82 | -1.78 | [-2.61; -1.06] |
| reference | `risk_1.0` | 142.67 | 87.9 % | 25.18 | -10.79 | [-13.50; -8.56] |
| taxed | `point` | 132.47 | 93.5 % | 19.53 | - | - |
| taxed | `risk_0.0` | 131.64 | 93.0 % | 18.56 | -0.83 | [-1.53; -0.18] |
| taxed | `risk_0.3` | 130.71 | 92.3 % | 17.52 | -1.76 | [-2.58; -0.97] |
| taxed | `risk_1.0` | 120.39 | 85.0 % | 2.50 | -12.08 | [-15.05; -9.22] |

## 3. Fallback plan (10:00)

### Reference battery, window 182 days

<!-- uncertainty fallback w182 -->

| Strategy | Risk weight | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval | Expected over the scenarios (EUR/day) | Expected worst 10 % of scenarios (EUR) |
|---|---|---|---|---|---|---|---|---|
| `point` | - | 150.59 | 92.7 % | 28.70 | - | - | 129.92 | 47.97 |
| `risk_0.0` | 0.0 | 149.93 | 92.3 % | 27.70 | -0.66 | [-1.47; 0.13] | 130.71 | 48.21 |
| `risk_0.1` | 0.1 | 149.76 | 92.2 % | 27.90 | -0.83 | [-1.60; -0.07] | 130.65 | 49.23 |
| `risk_0.3` | 0.3 | 148.55 | 91.5 % | 27.17 | -2.04 | [-3.18; -1.05] | 130.12 | 51.35 |
| `risk_0.5` | 0.5 | 146.49 | 90.2 % | 26.31 | -4.10 | [-5.83; -2.63] | 128.76 | 53.37 |
| `risk_0.7` | 0.7 | 143.57 | 88.4 % | 24.20 | -7.02 | [-9.35; -5.04] | 126.62 | 54.81 |
| `risk_1.0` | 1.0 | 136.21 | 83.9 % | 15.17 | -14.38 | [-18.14; -11.06] | 120.90 | 55.79 |

### Reference battery, window 56 days

<!-- uncertainty fallback w56 -->

| Strategy | Risk weight | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval | Expected over the scenarios (EUR/day) | Expected worst 10 % of scenarios (EUR) |
|---|---|---|---|---|---|---|---|---|
| `point` | - | 150.59 | 92.7 % | 28.70 | - | - | 130.02 | 41.14 |
| `risk_0.0` | 0.0 | 149.84 | 92.3 % | 26.82 | -0.75 | [-1.64; 0.16] | 130.87 | 41.22 |
| `risk_0.1` | 0.1 | 149.75 | 92.2 % | 27.89 | -0.84 | [-1.79; 0.06] | 130.79 | 42.86 |
| `risk_0.3` | 0.3 | 148.74 | 91.6 % | 27.29 | -1.85 | [-3.06; -0.71] | 130.14 | 45.39 |
| `risk_0.5` | 0.5 | 147.06 | 90.6 % | 25.82 | -3.53 | [-5.18; -2.12] | 128.83 | 47.37 |
| `risk_0.7` | 0.7 | 142.74 | 87.9 % | 22.35 | -7.85 | [-10.91; -5.29] | 126.11 | 49.19 |
| `risk_1.0` | 1.0 | 133.92 | 82.5 % | 7.12 | -16.67 | [-22.10; -12.00] | 118.45 | 50.37 |

### Every battery, window 182 days

<!-- batteries fallback w182 -->

| Battery | Strategy | EUR/day | Capture | Worst 10 % of days (EUR) | Against point (EUR/day) | 95 % interval |
|---|---|---|---|---|---|---|
| four_hours | `point` | 248.52 | 94.1 % | 44.83 | - | - |
| four_hours | `risk_0.0` | 248.26 | 94.0 % | 43.37 | -0.26 | [-1.10; 0.47] |
| four_hours | `risk_0.3` | 246.58 | 93.4 % | 42.32 | -1.94 | [-3.08; -0.96] |
| four_hours | `risk_1.0` | 225.63 | 85.4 % | 18.98 | -22.88 | [-28.57; -17.56] |
| reference | `point` | 150.59 | 92.7 % | 28.70 | - | - |
| reference | `risk_0.0` | 149.93 | 92.3 % | 27.70 | -0.66 | [-1.47; 0.13] |
| reference | `risk_0.3` | 148.55 | 91.5 % | 27.17 | -2.04 | [-3.18; -1.05] |
| reference | `risk_1.0` | 136.21 | 83.9 % | 15.17 | -14.38 | [-18.14; -11.06] |
| taxed | `point` | 129.03 | 91.1 % | 16.58 | - | - |
| taxed | `risk_0.0` | 129.31 | 91.3 % | 12.96 | 0.28 | [-0.76; 1.49] |
| taxed | `risk_0.3` | 127.36 | 89.9 % | 13.07 | -1.67 | [-3.08; -0.35] |
| taxed | `risk_1.0` | 114.66 | 81.0 % | -0.12 | -14.37 | [-18.64; -10.27] |

## 4. What the numbers say

1. **The scenarios do not earn more than the point forecast.** In the official plan, the plan of the mean over the scenarios (`risk_0.0`) makes 1.27 EUR/day less than `point`, a clear difference, with either window and every battery. In the fallback plan the difference is smaller and not clear for the reference battery (-0.66 EUR/day, interval [-1.47; 0.13]). Nowhere does a scenario plan earn clearly more.
2. **Weighing the bad scenarios costs money and does not protect the bad days.** Each step of the risk weight lowers the euros, down to -10.79 EUR/day at `risk_1.0` (official, 182 days). The CVaR plans were meant to lift the worst days, but the mean of the worst 10 % of real days also falls, from 33.08 to 25.18 EUR. The plans do what they promise on the scenarios (their expected worst 10 % of scenarios rises from 62.32 to 71.67 EUR) and that promise does not hold on the real days.
3. **Why.** A single plan over scenarios can only use what the scenarios know beyond the point forecast. The scenarios of D-055 are drawn around the same calibrated median and carry the shape of past days (how hours moved together), not new information on tomorrow's level: their bad tails are not the days that turn out bad. Their mean is not the point forecast either: the calibrated ranges are not symmetric around the median (D-054 moves each side on its own and the tails go on beyond the P5 and the P95), so the mean of the scenarios drifts from the median, and on these days the drift costs money. The scenarios are also more pessimistic than reality: the `point` plan expected 136.84 EUR/day over the scenarios and earned 153.46.
4. **The window does not change the answer**: 56 and 182 days give the same order and differences within about 0.5 EUR/day for the mean plan.

**Answer to the question of the step**: on validation, the uncertainty of F3 did not translate into euros for a battery that sends one plan a day. D-067: production keeps the point forecast; the scenarios stay in F3's runs for what they do show (honest ranges, step 3.5) and this experiment is kept and can be run again (`make uncertainty`).

**When to look again**: if the scenarios ever carry information on the level of tomorrow's prices (for example scenarios drawn from the same weeks of earlier years, left for phase 6 with D-044 and D-055), or if the battery could adapt its plan to the price (bids that depend on the price, or the intraday market): then the plan is no longer one plan for every scenario, and the scenarios could pay. Both are out of the scope of F4.
