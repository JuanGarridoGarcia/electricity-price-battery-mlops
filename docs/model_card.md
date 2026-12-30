# Model card: day-ahead price forecast of Spain

Playbook step 3.6, 9 December 2026; choice and euros updated on 30 December 2026. The candidate forecast of phase 3, champion since step 4.5: the mean of three models, calibrated, with scenarios of whole days. It was chosen in euros on validation ([D-069](decisions.md#d-069)), and the test period was used once, at the end ([promotion.md](promotion.md)). Decisions (D-xxx) are in [decisions.md](decisions.md), results in [backtest.md](backtest.md).

## Intended use

- **What it forecasts**: the price of every period (hours, and quarter-hours since 1 October 2025) of the Spanish day-ahead market for delivery day D+1, as seven quantiles (0.05 to 0.95, D-043), a point forecast (the median) and 100 scenarios of the whole day (D-055).
- **When**: at the decision time of D-031, 11:00 Madrid on day D with REE's forecasts for D+1 (official plan), or at 10:00 without them (fallback plan), before the auction closes at 12:00.
- **For whom**: the battery of phase 4 (1 MW, 2 MWh, 88 % round trip, [battery.md](battery.md)), which buys and sells at the auction price, and a person who wants to know why the forecast is what it is.
- **Not for**: trading real money (the euros are simulated, [problem.md](problem.md)); intraday or balancing markets; other bidding zones; horizons beyond D+1; a battery large enough to move the price.

## Data

- **Target**: OMIE's marginal price of Spain, the version known at the decision time (D-032); scored against its last version.
- **Inputs**: the feature table of step 2.4 ([features.md](features.md)): prices of the previous days, REE's demand, wind and solar forecasts, gas (MIBGAS), calendar and holidays, market regimes; each value as it was known at the decision time.
- **Members of the official plan** (D-053): `lear_ensemble` (LEAR, 4 windows), `lightgbm_from_2023` (quantile LightGBM, from 2023) and `mlp_lear_inputs_from_2019` (the network with LEAR's inputs, from 2019).
- **Members of the fallback plan**: `lear_from_2023`, `lightgbm_from_2019_weighted` and `mlp_extended_from_2019`.
- **Combination and calibration**: the plain mean of the members' quantiles (`combination_with_mlp`), then conformal recalibration on the last 56 or 182 days (D-054), then the empirical-copula scenarios (D-055).
- **Periods** (D-039): chosen on validation (1 December 2024 to 30 November 2025); the test period (1 December 2025 to 30 November 2026) was locked while the model was chosen and was used once, in step 4.5.

## Metrics by segment

On the 337 calibrated days of validation (from the 29th day). MAE and pinball loss in EUR/MWh; the share of the time each central interval held the actual price (honest values: 50, 80 and 90 %).

| Plan | Window | Days | MAE | Pinball | 50 % held | 80 % held | 90 % held |
|---|---|---|---|---|---|---|---|
| fallback | 56 | 337 | 15.48 | 4.42 | 48.6% | 78.3% | 88.5% |
| fallback | 182 | 337 | 15.48 | 4.41 | 47.4% | 78.4% | 89.1% |
| official | 56 | 337 | 11.52 | 3.39 | 49.4% | 79.4% | 88.8% |
| official | 182 | 337 | 11.52 | 3.39 | 49.3% | 79.4% | 89.2% |

For reference, the naive daily forecast has an MAE of 20.29 over the whole period. By segment (official plan, 56 days, [table](backtest.md#segments-of-the-candidate-step-36)): the MAE goes from 9.50 at night to 14.32 in the winter, with 13.01 in the evening and 12.59 on spike days. The 80 % interval holds 75 to 86 % in every segment.

## Euros

Euros choose the model (D-005). On the test period, with the official plan and the reference battery, this forecast earns 203.60 EUR/day, 94.0 % of perfect foresight and 8.56 EUR/day more than the 7-day mean; with the fallback plan, 198.40 EUR/day, 91.6 % ([promotion.md](promotion.md#3-the-champion-on-the-test-period)). A forecast that is better in EUR/MWh is not always better in euros: what matters is getting the order of the cheap and dear hours right.

## Explanations

How to read why the model forecast a price (D-058): each forecast is shared out among seven families of inputs, in EUR/MWh, so that base plus shares is the forecast. LightGBM by TreeSHAP; the network and LEAR by integrated gradients written in PyTorch; the candidate as the mean of the three.

Example, Tuesday 16 September 2025 at 21:00, official plan ([table](backtest.md#explanation-of-tuesday-16-september-2025-at-2100-step-36)): the candidate forecast 134.9 (the actual price was 198.95). From a base of 102.0, wind and solar add 14.6 (little of either in the evening), the residual demand 10.6 (seen by LightGBM only), the previous days' prices 6.3 and the demand 2.3; the gas takes 1.3 off. LightGBM alone: base 71.8, residual demand +31.9, prices +23.0, wind and solar +7.7, gas -3.9.

Overall ([permutation importance](backtest.md#permutation-importance-step-36)), the previous days' prices matter most (the MAE grows by 18.2 when they are shuffled), then wind and solar (5.1), residual demand (3.4) and demand (1.8); gas and calendar hardly at all.

## Model tests

What makes the model acceptable, run automatically (`make model-check` and the network tests):

- **By segment** (D-056): in each of 14 segments it beats the naive forecasts by Diebold-Mariano at 5 %, is at most 10 % worse than the best single model, and its 80 % interval holds 70 to 90 %. Passed in both plans and windows; one warning: summer 2025, MAE 5.4 % above LightGBM's.
- **Deliberately bad models fail**: the naive forecast, LightGBM without calibration and the candidate with the naive forecast in its solar hours.
- **Behaviour** (D-057): more solar lowers the noon forecast, more wind lowers and more demand raises the day's, on every one of 8 sample days and for every member; more gas raises it on average (+0.77 EUR/MWh for 20 % more) but not on 2 of 8 days. On the weekday national holidays its MAE (12.75) is half that of the naive forecast.
- **Calibration and scenarios** (D-054, D-055): every interval within 3 points of its size; scenarios with the history's correlation between hours (within 0.10).

## Limits

- **Spikes**: a spike the day's inputs do not announce is missed (the example above: 60 EUR/MWh below, outside the 90 % interval), and no scenario goes beyond 1.5 gaps past the 5 % and 95 % quantiles.
- **Honest on average, not every month**: the calibration learns from the weeks before, so when a month turns rougher (June 2025: 61 %) the ranges are short until it catches up. The windows of 56 or 182 days do not know the season (my reservation in D-055, for phase 6).
- **Gas**: only LightGBM sees it, and its trees are not monotonic: a higher gas price does not raise the forecast every day.
- **Quarter-hours**: forecast as hours plus a fixed profile of the last 8 weeks (D-044); validation has only 61 quarter-hour days.
- **Chosen on validation**: the members and settings were picked there, so their validation figures are slightly optimistic; those of the test period are in [promotion.md](promotion.md#4-what-the-test-says).

## Risks

- **Late or missing inputs**: if REE's forecasts are not out by 11:30 the fallback plan is used (MAE 15.48 instead of 11.52, D-031); a missing input leaves the models without a forecast for the periods it feeds.
- **A change of market rules** (a new regime like the switch to quarter-hours) is only learnt as days pile up; the scenarios only draw shapes of past days.
- **Drift**: the members are refitted weekly or daily, but a long change of the market (gas, solar growth) moves the errors; phase 6 watches them.
- **A broken refit**: a new version is registered every day; it forecasts only after it passes the gates of D-061 (it loads, reads the same columns, gives a whole day with levels in order and stays within 25 EUR/MWh of the champion), otherwise the champion of the day before stays and the reason is recorded. A person can go back to an earlier champion ([registry.md](registry.md)).
- **Price taker**: a large battery would move the price it is paid; the euros assume it does not ([problem.md](problem.md)).
