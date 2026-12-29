# Calibrating and training again (step 6.3)

The system trains itself on a calendar, and nothing enters production without passing the gates. This page says what happens and when, what a warning does (nothing to the model), and what was measured to decide it. Decisions D-094 (warnings), D-095 (limits) and D-096 (the quarter-hour profile); tests T-321 to T-327.

## 1. The calendar

| What | How often | Decided in |
|---|---|---|
| Calibration of the intervals, on the last 182 days | Every day | D-054, D-069 |
| LEAR: trained, with its settings | Every day | D-061 |
| LightGBM and the network: trained | Every 7 days | D-047, D-052 |
| LightGBM and the network: settings searched again | Every 91 days | D-047, D-052 |
| Limits of "normal" for the model and its band | Once per recipe | D-095 |
| Limits of the drift | Every day | D-088 |

A model in production is therefore at most 6 days old. The windows of data are those of each recipe, here for the official plan: from 2023 for LightGBM, from 2019 for the network, and the last 56 to 1,456 days for LEAR's four models ([backtest.md](backtest.md)).

If the feature table lacks years that a recipe asks for, the training refuses and says from which day to build it (T-322). In the daily flow the last good version goes on and an issue opens.

## 2. The cycle

1. **Evening of day D.** The data of the day are downloaded and checked. What fails a critical rule goes to the quarantine and is not trained on.
2. The version of D + 1 is fitted: each member trains if its calendar says so, and otherwise is the one of the version before.
3. **Morning of D + 1.** The version passes the four gates of D-061 (it loads, same signature, a whole forecast, not too far from the champion) or stays out, and the champion goes on.
4. The champion forecasts D + 2, the battery is planned, and the prices known that afternoon say what it earned.

A different recipe never enters this way. It waits as a challenger for the rule of D-068: a year of days it was not chosen on with clearly more euros, the requirements, and 56 days in shadow. T-324 lives a whole cycle on made-up data, with a version that fails a gate and prices in quarantine.

## 3. A warning trains nothing (D-094)

A warning says that the model has done worse than usual for some days ([monitoring.md](monitoring.md)). Would it help to do something about the model then? Measured on validation (December 2024 to November 2025), inside the champion, which earns 148.19 €/day. The test year was not used.

Training outside the calendar, minus the champion as it is. "Both" are LightGBM and the network, trained and with their settings searched again; the 8 dates are 28 and 56 days after each search of the calendar, followed for 28 days each:

<!-- training -->

| What | Days | €/day | 95 % interval | MAE (€/MWh) | 95 % interval |
|---|---|---|---|---|---|
| Both, on 8 dates | 224 | -0.28 | [-0.97; 0.32] | +0.01 | [-0.08; 0.12] |
| Only LightGBM, on 8 dates | 224 | -0.25 | [-0.92; 0.29] | -0.02 | [-0.09; 0.05] |
| Only the network, on 8 dates | 224 | -0.29 | [-0.72; 0.05] | +0.03 | [-0.03; 0.12] |
| Both, on the warning of 10 May 2025 | 28 | +0.04 | [-1.64; 1.98] | +0.37 | [0.08; 0.46] |
| LightGBM every day | 365 | -0.02 | [-0.30; 0.29] | -0.09 | [-0.15; -0.03] |

The other warning of that year, 31 May 2025, fell on a day when the calendar searches the settings anyway, so there was nothing to compare.

Using another plan on the days a warning was on:

<!-- switching -->

| Plan | Days | €/day more than the champion |
|---|---|---|
| The fallback plan | 6 | -1.60 |
| The 7-day mean | 6 | -2.55 |
| The naive forecast | 6 | +0.57 |

Six days prove little, but nothing here pays for the extra parts. A fresh model does matter: left 91 days without training, LightGBM loses 1.36 €/MWh ([backtest.md](backtest.md#refit-policies)). The calendar already takes care of that.

## 4. The limits do not move (D-095)

Limits that are renewed learn to accept a bad model. Here the first year of history sets the limits and the second is judged with them:

<!-- limits -->

| Limits | Warnings of a healthy model | Days under warning, replaced by the naive forecast | Days under warning, replaced by the fallback model |
|---|---|---|---|
| fixed | 3 | 199 | 45 |
| renewed every day | 3 | 63 | 26 |

This reads the test year, as the limits themselves do: it says how a warning behaves and chooses nothing about the model.

## 5. The quarter-hour profile waits for a live year (D-096)

The champion forecasts hours and gives the quarters back with the mean shape of the last 56 days (D-044). Three candidates were written on 22 December 2026, before the days that will judge them:

| Candidate | Days it averages |
|---|---|
| `daily` | The last 56, recomputed every day in every member. Today only LEAR does it; LightGBM and the network do it when they train (E-096) |
| `recent` | The last 56, with a weight that halves every 7 days |
| `year_before` | The 28 days around the same date of the year before (364 days back, the same weekday) |

On the 61 quarter-hour days of validation, against the champion's 159.34 €/day:

<!-- profiles -->

| Profile | €/day | 95 % interval |
|---|---|---|
| no_profile | -2.20 | [-4.09; -0.67] |
| daily | +0.38 | [0.03; 0.95] |
| recent | +1.15 | [0.61; 1.84] |

`year_before` cannot be measured there, since the market had no quarter-hours before October 2025. These figures choose nothing: they are 61 days of one autumn, and `recent` was picked among eight variants on those same days.

`make profiles ARGS="--live"` compares the three on the live days, over a copy of the state in `DATA_DIR`. Until there are 365 it says that nothing is chosen, and it refuses the test year (T-326). The first full year ends in December 2027.

## 6. A cycle in the live system

The first weekly training after the start, on 28 and 29 December 2026, as it happened (T-327).

**Evening of 28 December.** The clock started the run at 16:05. The data passed every critical rule. It was the seventh day of LightGBM and the network, so all three members of each plan trained: 1 min 56 s for the official plan and 1 min 17 s for the fallback plan, against about 10 seconds on a day when only LEAR trains. The settings of LightGBM and the network stayed as they were: the calendar searches them again every 91 days.

What each member was trained for, in the version before (8) and in the new one (9). The day is the one whose morning uses it, and the training is made the evening before:

<!-- first-cycle -->

| Plan | Member | Version before | New version | Settings of |
|---|---|---|---|---|
| Official | `lear_ensemble` | 8: 28 Dec | 9: 29 Dec | 29 Dec |
| Official | `lightgbm_from_2023` | 8: 22 Dec | 9: 29 Dec | 22 Dec |
| Official | `mlp_lear_inputs_from_2019` | 8: 22 Dec | 9: 29 Dec | 22 Dec |
| Fallback | `lear_from_2023` | 8: 28 Dec | 9: 29 Dec | 29 Dec |
| Fallback | `lightgbm_from_2019_weighted` | 8: 22 Dec | 9: 29 Dec | 22 Dec |
| Fallback | `mlp_extended_from_2019` | 8: 22 Dec | 9: 29 Dec | 22 Dec |

**Morning of 29 December.** Version 9 of both plans loaded, kept the signature of version 8, forecast every period and stayed within 25 EUR/MWh of it. It passed the four gates of D-061, became champion and made both plans of 30 December. Neither the safety plan nor version 8 was needed.

**Evening of 29 December.** The prices of 30 December came out and the first plans of version 9 were scored:

<!-- first-day -->

| Plan | Version | Delivery day | Made at | Euros | Share of the maximum |
|---|---|---|---|---|---|
| Official | 9 | 30 Dec | 11:02 | 13.37 | 17.4 % |
| Fallback | 9 | 30 Dec | 10:07 | 18.37 | 24.0 % |

It was a bad day. The most that could be earned was 76.62 EUR, against 354.06 the day before: the forecasts showed little sun and little wind, the price hardly fell at midday (120 EUR/MWh in its cheapest hour) and only one cycle was worth its cost. The evening peak came at 20:00 and the model expected it at 18:00, and it also made a cycle before midday that lost money. The simple strategies earned little too: the fixed rule 33.26 EUR, the mean of 7 days 9.63 and the naive forecast -3.17.

**Was it the training?** No sign of it. `analysis/f6/first_day.py` makes the forecast of that day again with LightGBM and the network as they were trained on 22 December and as they were on 29 December. It repeats the published forecast to 0.8 EUR/MWh on average, not exactly. With the weekly training the error is 14.26 EUR/MWh and the plan earns 19.20 EUR; without it, 14.05 EUR/MWh and 10.88 EUR. Both are poor, and the published plan and its repetition are already 6 EUR apart, so the 8 EUR between them say nothing. One day cannot judge a training: section 3 does it with a year.

## 7. To measure it again

`analysis/f6/retraining.py`: `fit` makes one training outside the calendar and `tables` prints the tables of sections 3 and 4. `analysis/f6/first_cycle.py` keeps the log lines of section 6 and prints its tables, and `analysis/f6/first_day.py` compares its first day with and without the training. The forecasts are kept with the other results (`make results-pull`), in `decision/retraining/`. T-325 checks the tables of sections 3 to 5 against them, and T-327 those of section 6.
