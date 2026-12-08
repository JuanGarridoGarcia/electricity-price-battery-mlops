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

Results go to `DATA_DIR/backtests/<run id>/`: `spec.json` (recipe, parameters, window, k, m, plan, period, data version, commit), `days/` (one file per delivery day, which is what lets a stopped run go on where it was), `tuning/`, `predictions.parquet` (forecast, actual, error) and `summary.json`. The run id is a hash of the spec, so a new recipe, plan, period, data version or commit gives a new run and results never mix.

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

**Better than noise: Diebold-Mariano.** Two recipes over the same days give two daily losses (the minute-weighted MAE of a day, or the mean pinball loss of its seven levels): one number per day, so a day counts once (as in Lago et al.). The test asks whether the mean of their difference is below zero by more than its day-to-day spread allows, with the Harvey-Leybourne-Newbold small-sample correction and a Student t; one-sided, at 5 %. `make compare` runs it on the newest runs of two recipes.

## 8. Results

Validation, run on 8 December 2026 with data `data-2026-12-07-c6a90843` (365 days, both plans, every day scored, leak audit passed; about 13 s per run). T-108 checks this table against a new run.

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

- Both plans give the same naive forecasts: they only use prices known before both plans.
- Yesterday beats last week: in a market set by the sun and the wind, yesterday's weather is closer than last week's. The mixed naive only wins on quarter-hour days (22.80 against 23.07); it loses heavily in December 2024 (44.32 against 22.33), when wind came and went in spells of days: REE's wind forecast averaged 16.1 GW on Sunday 8 December (price 22 EUR/MWh) and 1.3 GW on Sunday 29 December (136 EUR/MWh), so the same weekday a week earlier was often another regime. The daily naive is therefore the point reference to beat.
- The daily naive by segment: hourly days 19.73, quarter-hour days 23.07 (the 61 days from 1 October 2025); December 2024 22.33, 2025-H1 20.09, 2025-H2 20.10.
- The probabilistic naive is nearly honest: its 50, 80 and 90 % intervals held the actual price 48.2 %, 77.7 % and 87.9 % of the time, slightly narrow. That is the reference for the calibration of step 3.5.

Diagnostic (official plan, step 3.1): `naive_daily` MAE 17.50, RMSE 28.57. By half year: 2020 4.8 and 5.9; 2021 10.9 and 21.1; 2022 29.0 and 26.4; 2023 21.8 and 19.4; 2024 14.6 and 21.9 EUR/MWh. The error follows the level and volatility of the market, which is why D-038 compares periods through the share of the ceiling and not through raw errors.
