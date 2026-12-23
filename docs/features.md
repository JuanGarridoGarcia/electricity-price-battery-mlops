# Features

Step 2.4 of the playbook: the table a model learns from and predicts with. It is built from the clean table of step 2.3 by `src/electricity_battery/features/build.py`; the list of features lives in `features/catalogue.py` (moved there in step 3.3, so a model can ask for its columns without reaching the builder, T-86), and this page and the code hold the same fields (test T-80).

How it is built:

- **One row per decision day D, plan and period of the delivery day D+1** (D-035). The plans are those of D-031: the fallback at 10:00 on D and the official one at 11:00 on D. A delivery day has 96 rows per plan (92 or 100 on clock-change days), or 24 (23 or 25) before the quarter-hour market of 1 October 2025.
- **Every input is read as known at the plan's hour**, through the one query of step 2.3 (`clean.query.as_of_many`, the same rule as `as_of`, test T-74). A value published after the plan's hour cannot reach a row: test T-73 replaces everything known after that hour with nonsense and checks that no feature changes.
- **Lags count from the delivery day**: `lag1` is day D, `lag2` is D - 1, `lag3` is D - 2 and `lag7` is D - 6, the same weekday as the delivery day one week earlier. The price of D is published at 15:30 on D - 1, so it is the newest price either plan can know.
- **"The same period" of an earlier day is looked up by Madrid clock time** (test T-76): an hourly day gives its hour to the four quarters; 02:00 to 03:00, which does not exist on the spring clock-change day, takes 01:00 to 02:00; the two 02:00 to 03:00 of the autumn day are averaged. Means over days of different resolution weigh each period by its length (test T-77).
- **The backtest and the daily run are the same function** (`features`), asked for many days or one (tests T-74, T-86). `make features FROM=... TO=...` (or `electricity-battery features`) writes `data/features/features.parquet` with the data version of the clean table (D-034) in its metadata.
- **The target is not in this table.** `features/labels.py` joins OMIE's final price of each period for training and evaluation only (test T-81).

## Columns

Keys: `decision_day`, `plan`, `decision_at` (UTC), `delivery_day`, `delivery_start` (UTC), `resolution_min`. Control, not a feature: `price_source_lag1` says where the prices of D came from (`omie`; `esios` when OMIE was missing, D-014; empty when neither was there).

Groups are switched on and off together, to measure in euros what each one adds (ablation, D-012). The base model uses every group but `portugal` and `france` (France's ablation: D-097, [france.md](france.md)); `columns(plan, groups)` gives the columns of a model, and a model of the fallback plan never asks for the forecasts of the delivery day.

| Feature | Group | Plans | Formula | Known from |
|---|---|---|---|---|
| `hour` | calendar | fallback, official | Madrid hour of the period (0-23) | always |
| `quarter` | calendar | fallback, official | quarter within the hour (0-3; 0 for hourly days) | always |
| `weekday` | calendar | fallback, official | weekday of the delivery day (1 Monday to 7 Sunday) | always |
| `month` | calendar | fallback, official | month of the delivery day | always |
| `weekend` | calendar | fallback, official | delivery day is Saturday or Sunday | always |
| `holiday_national` | calendar | fallback, official | delivery day is a national holiday (D-036) | official gazette, autumn of the year before |
| `holiday_share` | calendar | fallback, official | share of peninsular demand on holiday on the delivery day, REE 2025 weights (D-036) | official gazettes, autumn of the year before |
| `price_lag1` | prices_es | fallback, official | price of the same period on D | 15:30 on D - 1 |
| `price_lag2` | prices_es | fallback, official | price of the same period on D - 1 | 15:30 on D - 2 |
| `price_lag3` | prices_es | fallback, official | price of the same period on D - 2 | 15:30 on D - 3 |
| `price_lag7` | prices_es | fallback, official | price of the same period on D - 6 | 15:30 on D - 7 |
| `price_lag1_mean` | prices_es | fallback, official | time-weighted mean price of D | 15:30 on D - 1 |
| `price_lag1_min` | prices_es | fallback, official | lowest price of D | 15:30 on D - 1 |
| `price_lag1_max` | prices_es | fallback, official | highest price of D | 15:30 on D - 1 |
| `price_lag1_std` | prices_es | fallback, official | standard deviation of the prices of D | 15:30 on D - 1 |
| `price_week_mean` | prices_es | fallback, official | time-weighted mean price of D - 6 to D | 15:30 on D - 1 |
| `demand_fc` | ree_forecasts | official | REE demand forecast, hour of the period | 11:00 on D |
| `wind_fc` | ree_forecasts | official | REE wind forecast, hour of the period | 11:00 on D |
| `solar_fc` | ree_forecasts | official | REE solar PV forecast, hour of the period | 11:00 on D |
| `wind_solar_fc` | ree_forecasts | official | REE wind + PV forecast, hour of the period | 11:00 on D |
| `residual_fc` | ree_forecasts | official | demand_fc - wind_fc - solar_fc | 11:00 on D |
| `residual_fc_mean` | ree_forecasts | official | mean residual demand forecast of the delivery day | 11:00 on D |
| `residual_fc_max` | ree_forecasts | official | highest residual demand forecast of the delivery day | 11:00 on D |
| `demand_fc_lag1` | ree_forecasts | fallback, official | REE demand forecast for D, same clock hour | 11:00 on D - 1 |
| `wind_fc_lag1` | ree_forecasts | fallback, official | REE wind forecast for D, same clock hour | 11:00 on D - 1 |
| `solar_fc_lag1` | ree_forecasts | fallback, official | REE solar PV forecast for D, same clock hour | 11:00 on D - 1 |
| `demand_fc_lag7` | ree_forecasts | fallback, official | REE demand forecast for D - 6, same clock hour | 11:00 on D - 7 |
| `wind_solar_fc_lag7` | ree_forecasts | fallback, official | REE wind + PV forecast for D - 6, same clock hour | 11:00 on D - 7 |
| `gas_price` | gas | fallback, official | last MIBGAS closing price known (delivery day <= D) | 09:45 on its delivery day |
| `gas_age_days` | gas | fallback, official | D minus the delivery day of that price | 09:45 on its delivery day |
| `gas_change_7d` | gas | fallback, official | that price minus the one 7 delivery days before it | 09:45 on its delivery day |
| `quarter_hour_market` | regime | fallback, official | delivery day from 1 Oct 2025 | always |
| `iberian_exception` | regime | fallback, official | delivery day from 15 Jun 2022 to 31 Dec 2023 | Royal Decree-law 10/2022, before it started |
| `price_pt_lag1` | portugal | fallback, official | Portuguese price of the same period on D | 15:30 on D - 1 |
| `spread_es_pt_lag1_mean` | portugal | fallback, official | mean of Spain minus Portugal over D | 15:30 on D - 1 |
| `spread_es_pt_lag1_periods` | portugal | fallback, official | periods of D where Spain and Portugal differ | 15:30 on D - 1 |
| `fr_price_lag1` | france | fallback, official | French price of the same period on D | 18:00 on D - 1 (D-076) |
| `fr_price_lag1_mean` | france | fallback, official | time-weighted mean French price of D | 18:00 on D - 1 (D-076) |
| `spread_es_fr_lag1_mean` | france | fallback, official | mean of Spain minus France over the periods of D | 18:00 on D - 1 (D-076) |
| `coupled_es_fr_lag1` | france | fallback, official | share of the periods of D where Spain and France had the same price | 18:00 on D - 1 (D-076) |
| `capacity_fr_es` | france | fallback, official | capacity offered from France to Spain, hour of the period (the forecast capacity when the offered one is not known yet) | offered 11:00 on D, forecast 08:00 on D (D-076) |
| `capacity_es_fr` | france | fallback, official | capacity offered from Spain to France, hour of the period (the forecast capacity when the offered one is not known yet) | offered 11:00 on D, forecast 08:00 on D (D-076) |
| `fr_nuclear_lag2_mean` | france | fallback, official | mean French nuclear generation of D - 1 (MW) | two hours after each period (D-076) |

## Empty values

A missing input leaves its features empty, never zero, and the row stays (test T-83):

- The forecasts of the delivery day (`demand_fc` to `residual_fc_max`) are empty in every fallback row: REE publishes them at about 10:50 (D-031).
- Without OMIE's prices of D, ESIOS's are used and `price_source_lag1` says `esios`; Portugal has no fallback, so its features stay empty.
- France: a day without its French price leaves its four price features empty (the Spanish ones stay); without yesterday's nuclear generation, `fr_nuclear_lag2_mean` is empty. The offered border capacity falls back to the forecast one (D-076), as in the daily run (`border_capacity`).
- Gas: the last price known in the 17 days before, with its age in days; empty if there is none. `gas_change_7d` is empty when the price 7 delivery days before is missing.

## Not features

- **The price of the delivery day**, of Spain, Portugal or France: it comes out of the same auction (SDAC) that the bids go to, so it is never known in time. Portugal enters only with its past prices.
- **Regimes dated after the fact**: the gas crisis of 2021-2022 and the blackout of 28 April 2025. Their start and end were set once they were over, so a feature built on them would carry knowledge of the future. They are used to split and weigh the evaluation only (test T-82). The regimes that are features were fixed by rule before they started: the quarter-hour market (1 October 2025) and the Iberian exception (Royal Decree-law 10/2022, 15 June 2022 to 31 December 2023).
- **MIBGAS's reference price**: it is only in the workbook of a closed year, not available on the decision day (D-032).
- **REE's rolling forecasts** (indicators 460, 541, 542): REE overwrites them, so their history is not what was known at the time (D-032).
- **Weather**: left out by D-012; REE's forecasts carry it.
- **France's forecasts for the delivery day** (wind, solar, generation): ENTSO-E publishes them in the afternoon of D (13:15 to 17:40, measured), after both plans (D-076). France's demand forecast for the delivery day has no history that can be trusted (D-077). France enters with the prices of D, the border capacity of the delivery day and yesterday's nuclear generation, in its own group.

## Holidays

`holiday_national` is a national holiday on the delivery day. `holiday_share` is the share of the peninsular system's electricity demand that is on holiday that day (D-036): each of the 15 peninsular regions weighs its 2025 demand as published by REE (REData, `demanda/evolucion` by region; the 15 add up to 240.5 TWh against 240.6 TWh for the peninsular system). The islands, Ceuta and Melilla are separate electricity systems and do not bid in the peninsular auction. Weights are fixed: the shares barely move from year to year (Catalonia 19.2 % in 2023, 18.8 % in 2025). Holidays come from the `holidays` library (MIT), which follows the official gazettes; a national holiday has a share of 1. Examples for 2026: Maundy Thursday 0.70 (not in Catalonia nor Valencia), 23 April 0.10 (Aragon and Castile and León).
