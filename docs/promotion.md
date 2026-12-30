# Promotion rules and the first champion

Playbook phase F4, step 4.5. Version 1, 11 December 2026. The euro backtest is in [euros.md](euros.md), the decision under uncertainty in [uncertainty.md](uncertainty.md), the registry and its gates in [registry.md](registry.md). Decisions D-068 (the rule) and D-069 (the first champion and the test period) are in [decisions.md](decisions.md).

## 1. The rule (D-068)

What runs in production is a pair: a forecast and a way of turning it into a battery plan. Since D-067 the strategy is the point plan of step 4.1, so the pairs differ by their forecast. Euros decide (D-005); error and calibration are requirements. A challenger replaces the champion when all of these hold:

1. over a year (365 days) of backtest days it was not chosen on, its plans earn more euros than the champion's, with the 95 % interval of the paired block bootstrap of step 4.3 above 0;
2. its MAE on the same days is at most 5 % above the champion's;
3. its calibrated 80 % interval holds the price 77 to 83 % of the time;
4. it passes the model tests of D-056 (in each of 14 segments: better than the naive forecasts, at most 10 % worse than the best single model, an 80 % interval that holds 70 to 90 %);
5. after at least 56 days in shadow (phase F6), it does not lose euros clearly there.

Otherwise the champion stays, and every reason is reported at once. Why a year: on validation the daily difference between two close forecasts (the mean with and without the network) has an effective standard deviation of 5.1 EUR, and between different families (the mean against LightGBM alone) 10.4 EUR; seeing a gain of 2 EUR/day with 80 % power takes 51 and 211 days. The rule is `registry/rules.py` (`challenger_verdict`, `requirements`); the evidence is built from saved runs by `battery/promotion.py`, never typed in.

## 2. The first champion (D-069)

With no champion yet, a forecast is eligible when it earns more than the best baseline of step 4.2 by more than noise and meets requirements 3 and 4 over a year of days; the eligible forecast with the most euros becomes champion. Evidence: the euro run of step 4.3 on validation (1 December 2024 to 30 November 2025, 365 days, reference battery), each forecast calibrated with a window of 182 days (D-054, the coverage is over its 337 calibrated days) and the model tests of D-056 against the calibrated best recipe of each family and the naive forecasts. Command `make promotion PLAN=official`, about 30 s; results in `decision/promotion/validation_<plan>/`. The tables are checked against the saved runs by test T-234.

### Official plan (11:00)

<!-- candidates official -->

| Forecast | EUR/day | Against `mean7` (EUR/day) | 95 % interval | MAE (EUR/MWh) | 80 % interval held | Model tests (D-056) | Eligible |
|---|---|---|---|---|---|---|---|
| `lear_ensemble` | 145.90 | 7.48 | [4.70; 10.12] | 13.65 | 80.7 % | failed | no |
| `lightgbm_from_2023` | 145.71 | 7.30 | [4.73; 9.95] | 11.69 | 81.2 % | failed | no |
| `mlp_lear_inputs_from_2019` | 145.06 | 6.65 | [3.89; 9.23] | 12.26 | 79.6 % | failed | no |
| `combination_classics` | 147.85 | 9.43 | [6.96; 12.08] | 12.02 | 80.6 % | failed | no |
| `combination_with_mlp` | 148.19 | 9.78 | [7.19; 12.33] | 11.54 | 79.4 % | passed | yes |

Every other forecast as a challenger against the champion (before any shadow):

<!-- challengers official -->

| Challenger | Against the champion (EUR/day) | 95 % interval | Its MAE | Verdict | Reasons |
|---|---|---|---|---|---|
| `lear_ensemble` | -2.29 | [-3.45; -1.21] | 13.65 | keep | euros -2.29 EUR/day, interval [-3.45; -1.21] not above 0; the model tests of D-056 failed; MAE 13.65 against the champion's 11.54 |
| `lightgbm_from_2023` | -2.48 | [-3.45; -1.38] | 11.69 | keep | euros -2.48 EUR/day, interval [-3.45; -1.38] not above 0; the model tests of D-056 failed |
| `mlp_lear_inputs_from_2019` | -3.13 | [-4.44; -2.04] | 12.26 | keep | euros -3.13 EUR/day, interval [-4.44; -2.04] not above 0; the model tests of D-056 failed; MAE 12.26 against the champion's 11.54 |
| `combination_classics` | -0.34 | [-0.78; 0.20] | 12.02 | keep | euros -0.34 EUR/day, interval [-0.78; 0.20] not above 0; the model tests of D-056 failed |

### Fallback plan (10:00)

<!-- candidates fallback -->

| Forecast | EUR/day | Against `mean7` (EUR/day) | 95 % interval | MAE (EUR/MWh) | 80 % interval held | Model tests (D-056) | Eligible |
|---|---|---|---|---|---|---|---|
| `lear_from_2023` | 142.28 | 3.86 | [1.64; 6.00] | 16.69 | 79.2 % | failed | no |
| `lightgbm_from_2019_weighted` | 139.54 | 1.13 | [-1.18; 3.48] | 17.05 | 78.8 % | failed | no |
| `mlp_extended_from_2019` | 141.85 | 3.44 | [0.91; 5.95] | 16.30 | 79.1 % | failed | no |
| `combination_classics` | 144.34 | 5.92 | [3.61; 8.19] | 16.10 | 78.6 % | passed | yes |
| `combination_with_mlp` | 145.10 | 6.68 | [4.32; 9.04] | 15.67 | 78.4 % | passed | yes |

<!-- challengers fallback -->

| Challenger | Against the champion (EUR/day) | 95 % interval | Its MAE | Verdict | Reasons |
|---|---|---|---|---|---|
| `lear_from_2023` | -2.82 | [-4.19; -1.50] | 16.69 | keep | euros -2.82 EUR/day, interval [-4.19; -1.50] not above 0; the model tests of D-056 failed; MAE 16.69 against the champion's 15.67 |
| `lightgbm_from_2019_weighted` | -5.55 | [-7.21; -4.04] | 17.05 | keep | euros -5.55 EUR/day, interval [-7.21; -4.04] not above 0; the model tests of D-056 failed; MAE 17.05 against the champion's 15.67 |
| `mlp_extended_from_2019` | -3.25 | [-4.53; -1.92] | 16.30 | keep | euros -3.25 EUR/day, interval [-4.53; -1.92] not above 0; the model tests of D-056 failed |
| `combination_classics` | -0.76 | [-1.59; 0.00] | 16.10 | keep | euros -0.76 EUR/day, interval [-1.59; 0.00] not above 0 |

**Champion of both plans: `combination_with_mlp`**, the mean of LEAR, LightGBM and the network (the members of each plan in [backtest.md](backtest.md)), calibrated with 182 days, with the point plan. `registry/forecaster.py` holds this recipe (`FORECASTERS`, test T-234). The single models fail the model tests because each is more than 10 % worse than another family in some segment (for example LightGBM's pinball loss at night, 16.9 % above the network's); the mean without the network fails them in the official plan (weekends and holidays, 10.7 % above LightGBM) and passes in the fallback plan, where it is eligible but earns less.

## 3. The champion on the test period

The test period (1 December 2025 to 30 November 2026) was locked since step 3.1 (D-039) and is used once, for the champion only, with nothing chosen on it: the champion, its three members, the baselines and the ceiling, in both plans. If it goes badly it is reported and nothing changes. A second run refuses to write over the first (T-236). Every backtest that touched the test period is in [test_runs.md](test_runs.md) (the six member runs; the means, their calibration and this euro run only read those forecasts, so the engine logs no line for them). Command `electricity-battery final --plan official --final`; results in `decision/final/test_<plan>/`.

### Official plan (11:00)

<!-- final official -->

| Strategy | EUR/day | Capture | MAE (EUR/MWh) | Cycles/day | Worst day (EUR) |
|---|---|---|---|---|---|
| `perfect_foresight` | 216.59 | 100.0 % | - | 1.36 | 0.25 |
| `fixed_rule` | 188.35 | 87.0 % | 57.59 | 1.46 | -50.18 |
| `naive` | 186.41 | 86.1 % | 22.93 | 1.35 | -69.66 |
| `mean7` | 195.04 | 90.1 % | 26.07 | 1.40 | -59.18 |
| `lear_ensemble` | 202.93 | 93.7 % | 17.08 | 1.39 | -55.12 |
| `lightgbm_from_2023` | 198.42 | 91.6 % | 14.52 | 1.39 | -46.26 |
| `mlp_lear_inputs_from_2019` | 199.76 | 92.2 % | 16.99 | 1.37 | -48.99 |
| `combination_with_mlp` | 203.60 | 94.0 % | 15.14 | 1.38 | -39.90 |

<!-- final paired official -->

| Champion against | EUR/day | 95 % interval | Clear |
|---|---|---|---|
| `fixed_rule` | 15.25 | [11.72; 19.02] | yes |
| `naive` | 17.19 | [11.29; 22.73] | yes |
| `mean7` | 8.56 | [5.85; 11.28] | yes |

### Fallback plan (10:00)

<!-- final fallback -->

| Strategy | EUR/day | Capture | MAE (EUR/MWh) | Cycles/day | Worst day (EUR) |
|---|---|---|---|---|---|
| `perfect_foresight` | 216.59 | 100.0 % | - | 1.36 | 0.25 |
| `fixed_rule` | 188.35 | 87.0 % | 57.59 | 1.46 | -50.18 |
| `naive` | 186.41 | 86.1 % | 22.93 | 1.35 | -69.66 |
| `mean7` | 195.04 | 90.1 % | 26.07 | 1.40 | -59.18 |
| `lear_from_2023` | 197.45 | 91.2 % | 20.32 | 1.44 | -42.39 |
| `lightgbm_from_2019_weighted` | 191.02 | 88.2 % | 20.53 | 1.32 | -75.25 |
| `mlp_extended_from_2019` | 194.36 | 89.7 % | 21.90 | 1.41 | -48.84 |
| `combination_with_mlp` | 198.40 | 91.6 % | 19.57 | 1.39 | -50.66 |

<!-- final paired fallback -->

| Champion against | EUR/day | 95 % interval | Clear |
|---|---|---|---|
| `fixed_rule` | 10.06 | [7.04; 13.35] | yes |
| `naive` | 11.99 | [7.22; 16.20] | yes |
| `mean7` | 3.36 | [1.62; 5.12] | yes |

## 4. What the test says

Read against validation (step 4.3, [euros.md](euros.md)), reference battery; nothing below was used to choose anything.

| | Validation, official | Test, official | Validation, fallback | Test, fallback |
|---|---|---|---|---|
| Ceiling (perfect foresight), EUR/day | 157.25 | 216.59 | 157.25 | 216.59 |
| Champion, EUR/day | 148.19 | 203.60 | 145.10 | 198.40 |
| Champion, share of the ceiling | 94.2 % | 94.0 % | 92.3 % | 91.6 % |
| Champion against `mean7`, EUR/day | +9.78 [7.19; 12.33] | +8.56 [5.85; 11.28] | +6.68 [4.32; 9.04] | +3.36 [1.62; 5.12] |
| Champion's MAE (EUR/MWh) | 11.54 | 15.14 | 15.67 | 19.57 |
| Naive forecast's MAE (EUR/MWh) | 20.29 | 22.93 | 20.29 | 22.93 |
| Calibrated 80 % interval held | 79.4 % | 78.8 % | 78.4 % | 77.5 % |

1. **The share of the ceiling holds.** The test year pays more (the ceiling is 38 % higher, with wider daily spreads), and the champion keeps 94.0 % of it in the official plan (94.2 % on validation) and 91.6 % in the fallback plan (92.3 %). The same holds for the other batteries: 96.5 % with 4 MWh and 93.8 % with the tax, official plan.
2. **It beats every baseline clearly**, in both plans: +8.56 EUR/day against the 7-day mean in the official plan, about 3,100 EUR over the year for this 1 MW battery. In the fallback plan the margin over the 7-day mean is smaller, +3.36, still with its interval above 0.
3. **The error grows, the euros do not fall.** The MAE rises from 11.54 to 15.14 EUR/MWh (the naive forecast's from 20.29 to 22.93): the test year is harder to forecast, even relative to the naive. The share of the ceiling does not move, which is again the lesson of step 4.3: the battery needs the shape of the day more than its level.
4. **Calibration holds**, 78.8 % and 77.5 %, inside the 77 to 83 % that D-068 asks; the fallback plan is near the lower edge.
5. **Seen, not acted on.** On the test year LightGBM alone has a lower MAE than the champion (14.52 against 15.14) and earns 5.18 EUR/day less; LEAR alone earns 0.67 EUR/day less. The champion also has the mildest worst day of every strategy but the ceiling (-39.90 EUR, official). None of this changes the champion: choosing with the test would spend it (D-039, D-069). From now on a challenger is judged on new days, with the rule of section 1.
6. **The mean is also the surest of its range.** The share of the real prices of the test year inside the 80 % interval of each forecast of the official plan (`interval_80` in the `summary.json` of each run; the single models as they come, the champion calibrated):

| Forecast | Held by its 80 % range |
|---|---|
| `lear_ensemble` | 73.5 % |
| `lightgbm_from_2023` | 58.0 % |
| `mlp_lear_inputs_from_2019` | 76.6 % |
| `combination_with_mlp` | 78.8 % |

7. **Even someone who guessed the best simple rule every morning earns less.** Taking each day the best of `mean7`, `fixed_rule` and `naive`, known only afterwards, gives less than the champion over the 365 days: 203.60 against 201.78 EUR a day (worked out from the daily euros kept in `public/test_year.json`; T-368).

The figure to quote is therefore the test's: **203.60 EUR/day, 94.0 % of perfect foresight, +8.56 EUR/day over the best simple rule**, official plan, reference battery, 1 December 2025 to 30 November 2026.
