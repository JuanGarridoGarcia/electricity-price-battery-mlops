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

The test period (1 December 2025 to 30 November 2026) was locked since step 3.1 (D-039) and is used once, for the champion only, with nothing chosen on it: the champion, its three members, the baselines and the ceiling, in both plans. If it goes badly it is reported and nothing changes. A second run refuses to write over the first (T-236). Every run that touched the test period is in [test_runs.md](test_runs.md). Command `electricity-battery final --plan official --final`; results in `decision/final/test_<plan>/`.

### Official plan (11:00)

<!-- final official -->

<!-- final paired official -->

### Fallback plan (10:00)

<!-- final fallback -->

<!-- final paired fallback -->

## 4. What the test says

To be written from the run.
