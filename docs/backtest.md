# Backtest

How every forecast of the project is evaluated (step 3.1, D-039 to D-041), the baselines every model must beat and how runs are tracked (step 3.2, D-042, D-043). Code in `src/electricity_battery/backtest/`.

## 1. What a backtest is

A backtest replays the past as if it were live. For each delivery day of a period, the engine takes the decision day before it, gives the recipe only what was known at the plan's hour (10:00 fallback or 11:00 official, D-031), lets it train, asks for the forecast of every period of the delivery day, and keeps it. At the end, the forecasts are compared with the actual prices.

Example: to forecast Sunday 15 March 2020, the recipe trains with data up to Saturday 14 March at 11:00 (prices up to the 14th, published on the 13th at 15:30), forecasts the 24 prices of the 15th and is compared with the actual ones. Then the same is done for the 16th with one more day of data, and so on. With the naive baseline, the daily errors of 15 to 21 March 2020 were 8.8, 5.4, 2.0, 2.3, 2.9, 2.5 and 1.6 EUR/MWh: the jump on the first days of the COVID lockdown, and the recovery once the new regime was in the data, are what a single train/test split would hide.

What is evaluated is a **recipe**, not a model: features, algorithm, how it tunes, its window and how often it retrains. A model is what the recipe produces from the data up to one day. Live, the same recipe makes a new model every k days, so the backtest is the best estimate of how the recipe will behave live.

- **Each model's test is the next day**: a model trained with data up to D is scored on D + 1, which it has never seen.
- **Tuning** happens either outside, with fixed settings compared over the validation period, or inside, each day, with a slice of the recipe's own past (for example its last 8 weeks). Which one is decided in each model's step.

## 2. Periods (D-039)

Counted by delivery day; the decision is taken the day before.

| Period | Delivery days | Days | Use |
|---|---|---|---|
| diagnostic | 2020-01-01 to 2024-11-30 | 1,796 | other regimes (COVID, gas crisis, Iberian exception); never to choose |
| validation | 2024-12-01 to 2025-11-30 | 365 | choose windows, settings and recipes (D-013) |
| test | 2025-12-01 to 2026-11-30 | 365 | once, at the end, with everything chosen; locked |

From 2026-12-01 on, days belong to the live period (F5, F6), not to a new test.

- **The lock**: the engine refuses any day of the test period unless called with `--final`, which also needs committed code and writes one line in [test_runs.md](test_runs.md).
- No day before the validation period is scored with settings chosen on it (that would use its future): diagnostic runs use settings fixed in advance or tuned with each day's own past.
- The score of the winning recipe on the validation period is optimistic (the choice saw all of it) and is never reported as the result; only the test score is.

## 3. Window and retraining (D-040, D-041)

- **Window**: expanding (a fixed first day; it grows) or rolling (the last N days). The candidates of D-013 are compared for every recipe; a recipe may carry the rolling windows of its published definition (the LEAR averages 8 weeks, 12 weeks, 3 and 4 years). Each recipe ends with one window, chosen on validation with D-013's rule once euros exist (step 4.3).
- **Retraining**: every k days and re-tuning every m days (m a multiple of k), on a fixed calendar counted from the first day of the period, so a resumed or repeated run fits on the same days. Between retrainings, the last model forecasts with each day's fresh features. Budget: one validation run (365 days, both plans, one window) in at most 2 hours on the cloud machine; the summary warns when it is over.
- Rough costs measured on 7 December 2026 with prototypes (4 cores): a LEAR-like fit (96 LASSO) 3.7 s from 2019 and 0.7 s from 2023; LightGBM with one quantile and 500 trees 2.5 s and 1.5 s.

## 4. Leakage

1. **Training rows**: the recipe's plan, delivery days inside its window up to the decision day, each with the version of OMIE's price known at the plan's hour (D-032), so a price revised later is trained in its old version and scored in its final one.
2. **Rows to forecast**: every period of the next day, as the feature table built them at the plan's hour (D-035); never the target.
3. **Recipes read no data themselves**: only what `fit` and `predict` receive.
4. **Leak audit** in every run: on 5 days (fixed seed) the recipe is fitted twice (point forecast and quantiles) with the real data and once with everything after the decision day replaced by noise. Two different forecasts with the same data stop the run as not reproducible; a forecast that changes when only the future changed stops it as a leak. Nothing is stored as a result.

## 5. Scores

Errors are weighted by the length of each period, so an hour weighs the same on an hourly day as on a quarter-hour day (validation mixes both). Each run gives MAE, RMSE and bias over the whole run and by half year, resolution (hourly and quarter-hour days) and regime (D-038), plus the coverage: the share of the time with both a forecast and an actual price. A period without either is counted, not scored; a NaN or infinite forecast stops the run. Euros and the share of the ceiling come in phase 4.

**Quantiles (D-043).** A probabilistic recipe also forecasts seven quantiles per period: 0.05, 0.10, 0.25, 0.50, 0.75, 0.90 and 0.95. The quantile q is the price the actual one stays below with probability q. Each level is scored with the pinball loss (below the actual price it costs q per euro, above it 1 - q per euro, so the true quantile loses least), and the run reports the loss of each level, their mean (`pinball`), and how often the 50, 80 and 90 % central intervals held the actual price (`interval_50`, `interval_80`, `interval_90`; honest ones are near 0.5, 0.8 and 0.9). The same weighting by minutes and the same segments apply. Levels that cross, NaN or infinite values stop the run; a period without quantiles is counted, not scored (`quantile_minutes`).

## 6. Running it

```
make features FROM=2019-01-01 TO=2026-12-06   # the feature table, from the clean table
make backtest RECIPE=naive_daily PERIOD=validation [PLAN=official]
make compare RECIPE=lear_1092 [AGAINST=naive_daily] [LOSS=pinball]   # Diebold-Mariano
make mlflow-ui                                 # compare runs in the browser, http://127.0.0.1:5000
make track                                     # rebuild the MLflow store from the run folders
```

Results go to `DATA_DIR/backtests/<run id>/`: `spec.json` (recipe, parameters, window, k, m, plan, period, data version, commit), `days/` (one file per delivery day, which is what lets a stopped run go on where it was), `tuning/`, `progress.json` (time and fits so far, so a resumed run reports its whole cost, E-033), `predictions.parquet` (forecast, actual, error) and `summary.json`. The run id is a hash of the spec, so a new recipe, plan, period, data version or commit gives a new run and results never mix.

**Tracking (D-042).** Every run of the command is also logged in MLflow: an SQLite store in `DATA_DIR/mlflow/`, never in the repository, with the spec as parameters, the run id, data version, commit, use and leak audit as tags, every score (overall and `by_half.2025-H1.mae`, `by_regime.iberian_exception.pinball` and so on) as metrics, and `spec.json`, `summary.json` and `audit.json` as files. The folders stay the source of truth: logging a run twice keeps one, and `make track` remakes a lost store from them. `MLFLOW_TRACKING_URI` points the logging elsewhere if needed.

## 7. Recipes

### Baselines (step 3.2)

The minimum reference every model must beat, as recipes of the engine:

- `naive_daily`: the price of the same period on the decision day (`price_lag1`).
- `naive_weekly`: the same period one week earlier (`price_lag7`).
- `naive_mixed`: the classic naive of the literature: last week's price on Mondays, Saturdays and Sundays, whose yesterday is a different kind of day, and yesterday's on the rest.
- `naive_quantiles`: the probabilistic naive. Its point forecast is the daily naive; its quantiles add to it the empirical quantiles (linear interpolation) of its own errors (actual minus `price_lag1`) over the last 56 delivery days, at the same Madrid hour. With fewer than 28 days of errors it gives no quantiles. On quarter-hour days each quarter is one error, so an hour of the quarter-hour market weighs four times an hourly one in the sample; fine for a baseline.

### Classical models (step 3.3)

Two strong models from the literature, both forecasting hours and giving quarters back with a shared profile (D-044): the target of an hour is the mean of its periods; the forecast of an hour goes to each of its periods plus the usual distance of that quarter from its hour over the last 56 quarter-hour days (zero before October 2025, and with fewer than 14 such days). It moves the seven levels alike, so they do not cross. Subject to review in step 3.4 and in F6, because the shape of the quarters has a yearly pattern.

- **LEAR** (D-045), the open benchmark of Lago, Marcjasz, De Schutter and Weron (Applied Energy, 2021), written again from `epftoolbox` (Apache 2.0): one LASSO per hour of the delivery day fed the whole day (the 24 prices of T-1, T-2, T-3 and T-7, REE's demand and wind plus solar forecasts for T, T-1 and T-7, and the weekday: 247 inputs, 199 in the fallback plan), scaled with the asinh-median transform, penalty by LARS and Akaike's criterion, recalibrated daily. Its quantiles (D-048) add to the forecast the quantiles of the out-of-sample errors, by hour, of a second LEAR trained without the last 56 days. Recipes: `lear_1092` (the published window), `lear_ensemble` (mean of 56, 84, 1,092 and 1,456 days), `lear_from_2019`, `lear_from_2023`.
- **LightGBM** (D-046, D-047): seven models with the quantile loss, one per level, over every hour, with the base feature groups of step 2.4 (no Portugal). Crossing levels are sorted and counted (`reordered_periods`). The point forecast is the median. Tuned inside the recipe every 91 days (12 settings drawn with a fixed seed, scored on the last 56 days of its past, trees by early stopping) and refitted weekly with the settings stored; the summary lists the settings chosen at each tuning (`tuning_choices`). Recipes for D-013's windows: `lightgbm_from_2019`, `lightgbm_from_2023`, `lightgbm_from_2019_weighted` (weights halving every year back).

### Neural network, combinations and ablation (step 3.4)

- **The network** (D-050 to D-052): a multilayer perceptron written by hand in PyTorch (our own training loop, no high-level library). One vector per day in, the 24 hours of the next day with their seven levels out (24 × 7). The network gives each hour's median and six distances made positive (`softplus`) and added outwards, so the levels cannot cross. Loss: the mean pinball loss of D-043. Inputs and prices are scaled as in LEAR (asinh-median); the asinh is monotone, so the levels survive the way back. Each fit trains five seeds (2026 to 2030): each one stops early on the last 56 days of its past (patience 30 epochs, at most 400), then trains again on the whole window for its best number of epochs; the forecast is the mean of the five, level by level, and each seed's median is stored so the summary reports the spread between seeds (`members`). Tuned inside the recipe every 91 days (12 settings drawn with a fixed seed: 2 or 3 layers, 128 to 512 units, dropout, learning rate, weight decay; scored on the last 56 days) and refitted weekly. Quarters come back with D-044's profile. Recipes, both with the window from 2019 (D-051): `mlp_lear_inputs_from_2019` (LEAR's 247 inputs, 199 in the fallback plan) and `mlp_extended_from_2019` (adds gas, its 7-day change, holidays, the regime flags, the month and, in the official plan, wind and solar apart: 303 inputs, 207 in the fallback plan).
- **The ablation** (D-051): `lightgbm_from_2023_lear_information`, LightGBM with LEAR's information only (prices of D-1, D-2, D-3 and D-7, demand and wind plus solar with their lags, weekday) plus the hour. Against `lightgbm_from_2023` it tells how much of LightGBM's lead over LEAR comes from the algorithm and how much from what it sees.
- **The combinations** (D-053): the mean, period by period and level by level, of the saved daily forecasts of the best recipe of each family on validation MAE, with equal weights: `combination_classics` (LEAR and LightGBM) and `combination_with_mlp` (the same and the network). The network adds something if the second beats the first by Diebold-Mariano. Each member's forecast was made only with what was known that day, so the mean sees no future; picking the members on validation makes their figures slightly optimistic, as any winner chosen there (D-039). `make combine NAME=combination_classics MEMBERS="lear_ensemble lightgbm_from_2023" PLAN=official` reads the newest run of each member.

**Better than noise: Diebold-Mariano.** Two recipes over the same days give two daily losses (the minute-weighted MAE of a day, or the mean pinball loss of its seven levels): one number per day, so a day counts once (as in Lago et al.). The test asks whether the mean of their difference is below zero by more than its day-to-day spread allows, with the Harvey-Leybourne-Newbold small-sample correction and a Student t; one-sided, at 5 %. `make compare` runs it on the newest runs of two recipes.

## 8. Results

Validation, run on 8 December 2026 with data `data-2026-12-07-c6a90843` (365 days, both plans, every day scored, leak audit passed). The naive baselines take about 13 s per run and T-108 checks their rows against a new run; the classical models are described below and T-123 checks their rows; the network, the ablation and the combinations of step 3.4 were run on 9 December 2026 (commit `91fca93`; `mlp_extended_from_2019`, official, made again on `c1ccf2f` with the fix of E-042) and T-141 checks their rows.

| Recipe | Plan | MAE (EUR/MWh) | RMSE | Pinball | 80 % interval held |
|---|---|---|---|---|---|
| `naive_daily` | fallback | 20.29 | 29.59 | - | - |
| `naive_daily` | official | 20.29 | 29.59 | - | - |
| `naive_weekly` | fallback | 30.62 | 43.10 | - | - |
| `naive_weekly` | official | 30.62 | 43.10 | - | - |
| `naive_mixed` | fallback | 23.90 | 35.79 | - | - |
| `naive_mixed` | official | 23.90 | 35.79 | - | - |
| `naive_quantiles` | fallback | 20.29 | 29.59 | 6.67 | 77.7% |
| `naive_quantiles` | official | 20.29 | 29.59 | 6.67 | 77.7% |
| `lear_1092` | fallback | 16.98 | 22.93 | 4.92 | 76.8% |
| `lear_1092` | official | 14.13 | 18.76 | 4.10 | 76.3% |
| `lear_ensemble` | fallback | 16.73 | 22.79 | 5.56 | 73.8% |
| `lear_ensemble` | official | 13.65 | 18.27 | 4.56 | 75.8% |
| `lear_from_2019` | fallback | 17.14 | 22.91 | 4.97 | 77.3% |
| `lear_from_2019` | official | 14.85 | 19.70 | 4.33 | 77.1% |
| `lear_from_2023` | fallback | 16.69 | 22.39 | 4.87 | 77.1% |
| `lear_from_2023` | official | 14.10 | 18.41 | 4.08 | 76.9% |
| `lightgbm_from_2019` | fallback | 17.36 | 24.11 | 5.14 | 68.8% |
| `lightgbm_from_2019` | official | 11.86 | 16.90 | 3.58 | 69.0% |
| `lightgbm_from_2019_weighted` | fallback | 17.05 | 23.82 | 5.06 | 66.6% |
| `lightgbm_from_2019_weighted` | official | 11.74 | 16.72 | 3.58 | 66.3% |
| `lightgbm_from_2023` | fallback | 17.24 | 23.87 | 5.08 | 68.0% |
| `lightgbm_from_2023` | official | 11.69 | 16.63 | 3.68 | 67.2% |
| `lightgbm_from_2023_lear_information` | fallback | 18.17 | 25.65 | 5.45 | 72.3% |
| `lightgbm_from_2023_lear_information` | official | 12.13 | 17.26 | 3.78 | 66.3% |
| `mlp_lear_inputs_from_2019` | fallback | 16.61 | 22.27 | 4.72 | 81.7% |
| `mlp_lear_inputs_from_2019` | official | 12.26 | 16.33 | 3.50 | 79.8% |
| `mlp_extended_from_2019` | fallback | 16.30 | 21.97 | 4.68 | 81.0% |
| `mlp_extended_from_2019` | official | 12.51 | 16.62 | 3.55 | 81.5% |
| `combination_classics` | fallback | 16.10 | 22.08 | 4.68 | 76.8% |
| `combination_classics` | official | 12.02 | 16.51 | 3.70 | 78.1% |
| `combination_with_mlp` | fallback | 15.67 | 21.49 | 4.48 | 80.4% |
| `combination_with_mlp` | official | 11.54 | 15.73 | 3.39 | 82.3% |

- Both plans give the same naive forecasts: they only use prices known before both plans.
- Yesterday beats last week: in a market set by the sun and the wind, yesterday's weather is closer than last week's. The mixed naive only wins on quarter-hour days (22.80 against 23.07); it loses heavily in December 2024 (44.32 against 22.33), when wind came and went in spells of days: REE's wind forecast averaged 16.1 GW on Sunday 8 December (price 22 EUR/MWh) and 1.3 GW on Sunday 29 December (136 EUR/MWh), so the same weekday a week earlier was often another regime. The daily naive is therefore the point reference to beat.
- The daily naive by segment: hourly days 19.73, quarter-hour days 23.07 (the 61 days from 1 October 2025); December 2024 22.33, 2025-H1 20.09, 2025-H2 20.10.
- The probabilistic naive is nearly honest: its 50, 80 and 90 % intervals held the actual price 48.2 %, 77.7 % and 87.9 % of the time, slightly narrow. That is the reference for the calibration of step 3.5.

Diagnostic (official plan, step 3.1): `naive_daily` MAE 17.50, RMSE 28.57. By half year: 2020 4.8 and 5.9; 2021 10.9 and 21.1; 2022 29.0 and 26.4; 2023 21.8 and 19.4; 2024 14.6 and 21.9 EUR/MWh. The error follows the level and volatility of the market, which is why D-038 compares periods through the share of the ceiling and not through raw errors.

### What the classical models show (step 3.3)

The rows of `lear_*` and `lightgbm_*` above were run on 8 and 9 December 2026, same data, commit `5bcbff2`; every day scored and the leak audit passed in all 14 runs. Each run took 6 to 53 minutes (measured from its day files, E-033), within the 2 h of D-041; LEAR's ensemble is the slowest LEAR (24 and 33 min) and the weighted LightGBM the slowest of all (28 and 53 min).

### Against the naive forecasts

Diebold-Mariano, one-sided, on daily losses over the 365 days (T-124): the MAE of each recipe against `naive_daily`, and its mean pinball loss against `naive_quantiles`. "Better" means p below 0.05.

| Recipe | Plan | p (MAE) | Better | p (pinball) | Better |
|---|---|---|---|---|---|
| `lear_1092` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lear_1092` | official | 0.0000 | yes | 0.0000 | yes |
| `lear_ensemble` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lear_ensemble` | official | 0.0000 | yes | 0.0000 | yes |
| `lear_from_2019` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lear_from_2019` | official | 0.0000 | yes | 0.0000 | yes |
| `lear_from_2023` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lear_from_2023` | official | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2019` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2019` | official | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2019_weighted` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2019_weighted` | official | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2023` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2023` | official | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2023_lear_information` | fallback | 0.0000 | yes | 0.0000 | yes |
| `lightgbm_from_2023_lear_information` | official | 0.0000 | yes | 0.0000 | yes |
| `mlp_lear_inputs_from_2019` | fallback | 0.0000 | yes | 0.0000 | yes |
| `mlp_lear_inputs_from_2019` | official | 0.0000 | yes | 0.0000 | yes |
| `mlp_extended_from_2019` | fallback | 0.0000 | yes | 0.0000 | yes |
| `mlp_extended_from_2019` | official | 0.0000 | yes | 0.0000 | yes |
| `combination_classics` | fallback | 0.0000 | yes | 0.0000 | yes |
| `combination_classics` | official | 0.0000 | yes | 0.0000 | yes |
| `combination_with_mlp` | fallback | 0.0000 | yes | 0.0000 | yes |
| `combination_with_mlp` | official | 0.0000 | yes | 0.0000 | yes |

- **Every recipe beats the naive forecasts by far more than noise**, in both plans and on both losses (statistics between -5.7 and -16.9; p below 0.0001).
- **REE's forecasts for the delivery day are worth most of the gain.** With them (official plan), LightGBM reaches 11.69 to 11.86 EUR/MWh and LEAR 13.65 to 14.85; without them (fallback plan), every recipe lands between 16.69 and 17.36. In the official plan LightGBM beats LEAR clearly (`lightgbm_from_2023` against `lear_from_2023`: 11.69 against 14.11, statistic -8.1; pinball 3.68 against 4.09, -3.9). This compares recipes, not algorithms: both start from the same table, days and knowledge at decision time, but LightGBM also sees gas, holidays and wind and solar apart, so its lead mixes being non-linear with seeing more. The ablation of step 3.4 separates the two (below). In the fallback plan they are level (`lightgbm_from_2023` 17.24 against `lear_from_2023` 16.69, not significant either way), and LightGBM is worse on quarter-hour days (19.41 against 16.70).
- **The window matters little.** For LightGBM, from 2019, from 2023 and weighted differ by 0.3 EUR/MWh at most and the differences are not significant (2023 against 2019: p 0.14). For LEAR, from 2023 beats the published 1,092 days in the fallback plan (p 0.0006) and ties in the official one; the ensemble has the best LEAR MAE in the official plan (13.65) but the worst pinball loss (its 56-day model makes the errors of D-048 noisier).
- **LightGBM's ranges are too narrow.** Its 80 % interval held 66 to 69 % of the time (50 % interval 37 to 41 %; 90 % interval 80 to 83 %); LEAR's held 74 to 77 %, close to the probabilistic naive's 77.7 %. LightGBM's levels also crossed often and were put in order (4,534 to 7,619 periods per run, of about 13,150). Calibration is step 3.5.
- **The quarter-hour profile helps a little, every time (D-044).** On the 61 quarter-hour days, the profile against giving each quarter its hour's forecast: LEAR from 2023, official, 11.62 against 12.04; LightGBM from 2023, official, 10.14 against 10.47; between 0.17 and 0.42 EUR/MWh better in all 14 runs.
- **Tuning (D-047) changes often.** In the five tunings of each LightGBM run (every 91 days), the chosen settings changed 3 or 4 times; small trees win most often (15 or 31 leaves, learning rate 0.05 or 0.1, 50 to 100 rows per leaf, L2 penalty 10). The settings of each run are in its `summary.json` (`tuning_choices`).
- By half year the models follow the naive's pattern: the first half of 2025 is the hardest (LightGBM official 13.7, LEAR 15.6 to 16.6), the second half the easiest (9.4 to 11.4).

### What the network adds (step 3.4)

Diebold-Mariano, one-sided, on daily losses over the 365 days (T-142): is the first recipe better than the second? A negative statistic favours the first; p is the chance of a gap this size if the first were not better, so a p near 1 means the second is the better one. "Best" is the recipe of each family with the lowest validation MAE in that plan: LEAR `lear_ensemble` (official) and `lear_from_2023` (fallback); LightGBM `lightgbm_from_2023` (official) and `lightgbm_from_2019_weighted` (fallback).

| Recipe | Against | Plan | Statistic (MAE) | p (MAE) | Better | Statistic (pinball) | p (pinball) | Better |
|---|---|---|---|---|---|---|---|---|
| `mlp_extended_from_2019` | `lear_from_2023` | fallback | -1.54 | 0.0627 | no | -2.17 | 0.0152 | yes |
| `mlp_extended_from_2019` | `lightgbm_from_2019_weighted` | fallback | -2.17 | 0.0155 | yes | -3.76 | 0.0001 | yes |
| `mlp_lear_inputs_from_2019` | `lear_from_2023` | fallback | -0.33 | 0.3704 | no | -1.65 | 0.0500 | no |
| `mlp_lear_inputs_from_2019` | `lightgbm_from_2019_weighted` | fallback | -1.28 | 0.0998 | no | -3.43 | 0.0003 | yes |
| `combination_with_mlp` | `combination_classics` | fallback | -4.43 | 0.0000 | yes | -6.76 | 0.0000 | yes |
| `combination_classics` | `lightgbm_from_2019_weighted` | fallback | -5.19 | 0.0000 | yes | -6.92 | 0.0000 | yes |
| `combination_with_mlp` | `lightgbm_from_2019_weighted` | fallback | -6.10 | 0.0000 | yes | -8.86 | 0.0000 | yes |
| `lightgbm_from_2023_lear_information` | `lightgbm_from_2023` | fallback | 2.85 | 0.9977 | no | 5.02 | 1.0000 | no |
| `lightgbm_from_2023_lear_information` | `lear_from_2023` | fallback | 3.51 | 0.9997 | no | 5.04 | 1.0000 | no |
| `mlp_extended_from_2019` | `lear_ensemble` | official | -3.71 | 0.0001 | yes | -8.18 | 0.0000 | yes |
| `mlp_extended_from_2019` | `lightgbm_from_2023` | official | 3.40 | 0.9996 | no | -1.66 | 0.0492 | yes |
| `mlp_lear_inputs_from_2019` | `lear_ensemble` | official | -4.24 | 0.0000 | yes | -8.20 | 0.0000 | yes |
| `mlp_lear_inputs_from_2019` | `lightgbm_from_2023` | official | 2.22 | 0.9866 | no | -2.16 | 0.0158 | yes |
| `combination_with_mlp` | `combination_classics` | official | -5.08 | 0.0000 | yes | -9.53 | 0.0000 | yes |
| `combination_classics` | `lightgbm_from_2023` | official | 2.20 | 0.9858 | no | 0.38 | 0.6481 | no |
| `combination_with_mlp` | `lightgbm_from_2023` | official | -1.04 | 0.1498 | no | -5.08 | 0.0000 | yes |
| `lightgbm_from_2023_lear_information` | `lightgbm_from_2023` | official | 1.72 | 0.9566 | no | 1.42 | 0.9222 | no |
| `lightgbm_from_2023_lear_information` | `lear_from_2023` | official | -6.28 | 0.0000 | yes | -3.26 | 0.0006 | yes |

- **The network adds information the classical models lack.** The mean of LEAR, LightGBM and the network beats the mean of LEAR and LightGBM in both plans and on both losses (official MAE 11.54 against 12.02, pinball 3.39 against 3.70; fallback 15.67 against 16.10; p below 0.0001). This is the test of D-053 (E-037): the network errs on other days than the classical models.
- **Alone, the network sits between the two classical families in the official plan.** With LEAR's inputs it beats the best LEAR clearly (12.26 against 13.65) but loses to LightGBM on MAE (11.69; the reverse test gives p 0.013). On the pinball loss it beats LightGBM (3.50 against 3.68, p 0.016), because its ranges are honest without any calibration. In the fallback plan the network is the best single family (extended inputs 16.30, against 16.69 for LEAR and 17.05 for LightGBM; better than LightGBM by more than noise, not than LEAR on MAE).
- **The network's ranges are honest.** Its 50, 80 and 90 % intervals held the actual price 51 to 53 %, 80 to 82 % and 89 to 90 % of the time, against 66 to 69 % for LightGBM's 80 % interval. Why the trees are narrower and the network is not was not measured here; it is a question for the calibration of step 3.5.
- **Extended inputs help a little without the day's forecasts and not with them.** Fallback: 16.30 against 16.61 (p 0.06 against LEAR for the extended, 0.37 for LEAR's inputs). Official: 12.51 against 12.26, slightly worse (both beat LEAR; neither beats LightGBM on MAE). Gas, holidays and the month matter more when the network lacks REE's forecasts for the day.
- **LightGBM's lead over LEAR is mostly the algorithm (ablation).** In the official plan, with LEAR's information only, LightGBM gives 12.13: better than LEAR with the same window (`lear_from_2023`, 14.10; statistic -6.3) and close to the full LightGBM (11.69; the full one is better at p 0.04). So about 2.0 of the 2.4 EUR/MWh between `lear_from_2023` and `lightgbm_from_2023` come from being non-linear, and 0.4 from the extra information. In the fallback plan it is the other way round: without the day's forecasts, LightGBM with LEAR's information is the worst model (18.17) and needs gas, holidays and the separate wind and solar to reach 17.24.
- **Combining the two classical models alone helps only in the fallback plan** (16.10 against 17.05 for LightGBM; in the official plan 12.02, worse than LightGBM alone). With the network, the combination is the best recipe in both plans; in the official plan it beats LightGBM clearly on the pinball loss (3.39 against 3.68, p below 0.0001), not on MAE (11.54 against 11.69, p 0.15). Its 80 % interval held 82 %, slightly wide.
- **Seeds (D-052).** Each seed's median scored alone: official, LEAR's inputs, 12.52 to 12.79 (standard deviation 0.11); extended 12.78 to 13.01; fallback 16.84 to 17.33 and 16.45 to 17.03. The mean of the five beats every seed (12.26 official), so averaging seeds is worth more than the spread between them.
- **Tuning.** In the official plan the tuning picked three layers of 512 units, learning rate 3e-4 and dropout 0.3 in most of the five tunings; in the fallback plan smaller networks (two layers of 128) more often. The settings of each run are in its `summary.json` (`tuning_choices`).
- **Time.** A network run took 60 to 105 minutes with 2 threads, within the 2 h of D-041 (official: 6,270 s with LEAR's inputs, two runs side by side; 5,607 s with the extended inputs, alone). The ablation took 3 and 7 minutes alone; the combinations seconds. The first official run with extended inputs (missing the clock-change day, E-042, and slowed by E-041) was replaced; its folder stays in DATA_DIR and the newest run is the one read.
