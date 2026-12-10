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

OFFICIAL_EUROS

### Paired differences

Euros per day of the first strategy minus the second, with the 95 % block bootstrap interval.

OFFICIAL_PAIRED

### By segment

EUR/day and capture rate of every strategy in every segment of D-066.

OFFICIAL_SEGMENTS

### Battery scenarios

The same forecasts with the 4-hour battery of D-008 (1 MW, 4 MWh) and with the 7 % tax on sales at a positive price of D-006; each battery is planned again for its own parameters.

OFFICIAL_BATTERIES

## 3. Fallback plan (10:00)

The plan of 10:00, used when the 11:00 one cannot be made (D-031): REE's forecasts for the next day are not out yet, so the models see less.

### Euros and MAE

FALLBACK_EUROS

### Paired differences

FALLBACK_PAIRED

### By segment

FALLBACK_SEGMENTS

### Battery scenarios

FALLBACK_BATTERIES

## 4. What the euros say

FINDINGS
