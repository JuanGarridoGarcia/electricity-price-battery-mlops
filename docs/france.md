# France as an input (step 2.4, D-097)

Spain and France are joined by one border, and the two prices are the same in a third of the hours (33 to 41 % in 2023-2025). Would the forecast earn more if it knew what happens in France? This page says what was tried and what it earned on validation (December 2024 to November 2025). The test year was not used. Decision D-097; tests T-328 to T-336.

The answer is no: with France the champion earns 0.45 €/day less in the official plan, and nothing clear in the fallback plan. The group `france` stays in the catalogue, switched off, like `portugal`.

## 1. What France gives before the decision

What ENTSO-E publishes, and when, was measured over a week (D-076, D-077). At 10:00 and 11:00 on D, before the bids for D + 1:

| What | Known at | Feature |
|---|---|---|
| The French price of each period of D | 18:00 on D - 1 | `fr_price_lag1`, its daily mean, the spread with Spain and the share of coupled periods |
| The capacity of the border for D + 1, each hour | offered 11:00 on D, forecast 08:00 on D | `capacity_fr_es`, `capacity_es_fr` (the forecast when the offered one is not known yet) |
| French nuclear generation of D - 1 | two hours after each period | `fr_nuclear_lag2_mean` |

What would help most comes later: France's wind, solar and generation forecasts for D + 1 come out in the afternoon of D (13:15 to 17:40), after both plans. The French demand forecast has no history that can be trusted (D-077). The definitions are in [features.md](features.md).

The history comes from ENTSO-E from 2015: 156 downloads, 2.6 million rows (data version `data-2026-12-22-620341e8`). The checks found gaps that went to the quarantine (249 series-days, among them the French price of 20 November 2026), so the nuclear feature is empty on 2 of the 365 validation days (0.9 % of the rows). LightGBM takes empty values as they are.

## 2. How it was measured

A first look, with LightGBM on fixed settings, said that the error did not move: in the official plan the French prices changed the MAE by +0.07 €/MWh [-0.10; 0.24], all of France by +0.15, and each feature alone stayed within ±0.08. Fixed settings may hide something, so the measure was done the whole way, as D-068 asks of any challenger:

1. **Only LightGBM changes.** A recipe with the group `france` added to the base groups, for each plan: `lightgbm_from_2023_france` (official) and `lightgbm_from_2019_weighted_france` (fallback), the same as the champion's member but for the inputs. Settings searched and trained on the calendar of the recipe.
2. **Inside the champion.** The mean of LEAR, LightGBM with France and the network, calibrated on 182 days, against the champion as it is (D-069). LEAR and the network were run again on the new data version: their forecasts are the same as before, to the last decimal, and so are the champion's euros (148.19 and 145.10 €/day, as in [euros.md](euros.md)).
3. **Judged by D-068**: euros with a 95 % interval above zero over 365 days, MAE no more than 5 % worse, the 80 % band holding 77 to 83 %, and the model tests (D-056). `make france PLAN=...` does all of it and saves `decision/france/validation_<plan>/summary.json`.

## 3. What it earned

LightGBM alone (MAE in €/MWh):

<!-- lightgbm_official -->

| Without France | MAE | With France | MAE | Difference |
|---|---|---|---|---|
| `lightgbm_from_2023` | 11.69 | `lightgbm_from_2023_france` | 12.10 | +0.41 |

<!-- lightgbm_fallback -->

| Without France | MAE | With France | MAE | Difference |
|---|---|---|---|---|
| `lightgbm_from_2019_weighted` | 17.05 | `lightgbm_from_2019_weighted_france` | 16.69 | -0.36 |

Inside the champion, official plan (decides at 11:00):

<!-- france_official -->

| Champion | €/day | MAE (€/MWh) | 80 % band holds | Model tests |
|---|---|---|---|---|
| without France (champion) | 148.19 | 11.54 | 79.4 % | passed |
| with France | 147.74 | 11.66 | 79.5 % | passed |
| difference | -0.45 [-0.72; -0.17] | +0.12 |  | keep |

Fallback plan (decides at 10:00):

<!-- france_fallback -->

| Champion | €/day | MAE (€/MWh) | 80 % band holds | Model tests |
|---|---|---|---|---|
| without France (champion) | 145.10 | 15.67 | 78.4 % | passed |
| with France | 144.95 | 15.54 | 78.2 % | passed |
| difference | -0.15 [-0.69; 0.47] | -0.13 |  | keep |

In the official plan France makes LightGBM worse and costs money, with an interval wholly below zero. In the fallback plan it helps LightGBM a little (the fallback has no forecasts of the delivery day, so the border capacity tells it something), but in the champion the gain in error does not turn into euros. Neither passes D-068.

## 4. What stays

- The group `france` is in the catalogue and off in the base models, like `portugal`. The two recipes are kept to repeat the measure (`make france`) and are never candidates (`NOT_A_CANDIDATE`).
- The daily flow keeps downloading France as it does since 12 December 2026: the offered border capacity is a source of the official plan (D-076), and a year of French data made at the time (D-077) is what a later measure would need.
- The French history from 2015 stays in the project's files and does not go to the flow's storage, since no model in production uses it.
- To try again: France's forecasts for D + 1 only arrive after both plans. A plan that decides after 17:40 does not exist in this market, so what could change the answer is a better use of the same inputs, not more of them.
