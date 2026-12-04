# Decision log

Each decision with its date, what was decided, the alternatives and why. Open decisions (C-xx) live in document 07 of the project context package; once decided they move here as D-xxx.

| No. | Decision | Step |
|---|---|---|
| [D-001](#d-001-repository-name-c-01) | Repository name (C-01) | Before F0 |
| [D-002](#d-002-license-and-gitignore-when-creating-the-repo) | License and .gitignore when creating the repo | Before F0 |
| [D-003](#d-003-granularity-forecast-and-decide-the-96-quarter-hours-c-02) | Granularity: forecast and decide the 96 quarter-hours (C-02) | 0.1 |
| [D-004](#d-004-decision-time-1000-madrid-with-a-shadow-forecast-at-1130-c-05) | Decision time: 10:00 Madrid, with a shadow forecast at 11:30 (C-05) | 0.1 |
| [D-005](#d-005-main-metric-euros-decide-c-09) | Main metric: euros decide (C-09) | 0.1 |
| [D-006](#d-006-economic-assumptions-market-and-degradation-plus-a-7--tax-scenario) | Economic assumptions: market and degradation, plus a 7 % tax scenario | 0.1 |

## D-001. Repository name (C-01)

- Date: 3 December 2026.
- Decision: `electricity-price-battery-mlops`, public.
- Alternatives: `electricity-price-battery`, `spain-power-forecast-to-decision`, `epf-battery-mlops`.
- Why: it pairs with `credit-risk-mlops` and a recruiter understands it without acronyms. We accept that it is long.

## D-002. License and .gitignore when creating the repo

- Date: 4 December 2026.
- Decision: MIT license selected when creating the repo; no template .gitignore (a custom one is written in F1 and reviewed in its PR).
- Alternatives: Apache 2.0; no license (nobody could legally reuse the code).
- Why: MIT is the standard for portfolios, and the first commit with the license creates the `main` branch, needed to open the first PR without pushing anything directly to `main`. The license covers only the code; data from each source has its own terms.

## D-003. Granularity: forecast and decide the 96 quarter-hours (C-02)

- Date: 4 December 2026.
- Decision: the system forecasts the 96 quarter-hourly day-ahead prices of D+1 (92 or 100 on clock-change days) and the battery decides per quarter-hour. Euros are always settled with the actual 15-minute prices.
- Alternatives: B, hourly (24 prices and an hourly plan); C, mixed (hourly model plus a learned intra-hour profile); D, wait for the data audit (0.2).
- Why: it is the current market since 1 October 2025. With real OMIE prices (430 days, 1 Oct 2025 to 4 Dec 2026) and an example battery of 1 MW, 2 MWh and 88 % efficiency with perfect foresight, deciding per quarter-hour earns 5.3 % more than per hour (103,967 € versus 98,725 €); the mixed plan recovers only 46 % of that gap. Within the same hour, the median spread between the most and least expensive quarter is 7.5 €/MWh, and in 6 % of hours it exceeds 50 €/MWh (solar ramps).
- Consequences: there are only about 14 months of quarter-hourly history. Whether the earlier hourly history is used for training (each hour repeated in its four quarters, with an era flag) is decided in C-04 (history window), measured in the backtest. The hourly plan (B) will be a reference strategy in F4 to measure in euros the value of deciding per quarter-hour with real forecasts.
- Evidence: [analysis/f0/](../analysis/f0/) (`c02_analysis.py` and `c02_results.txt`).

## D-004. Decision time: 10:00 Madrid, with a shadow forecast at 11:30 (C-05)

- Date: 4 December 2026.
- Decision: the official plan for D+1 is computed at 10:00 (peninsular time, Europe/Madrid) on day D, using only data published before that time. The time is a code constant used equally by the backtest and the live flow, with an anti-leakage test. Once the flow runs live, a "shadow" forecast and plan are also computed at 11:30 and stored without being used.
- Alternatives: 11:00; 11:30; set it after the data audit (0.2).
- Why: the auction closes at 12:00 and a two-hour margin allows retries if a source fails or the scheduled run is delayed; a day without a plan costs more than an hour and a half of fresher information. REE's D+1 load forecast must be published no later than two hours before gate closure (Regulation (EU) 543/2013, article 6).
- Planned review (Juan's idea): (1) in 0.2, check which data change between 10:00 and 11:30; if an important REE forecast is published between 10:00 and 11:00, the time is reviewed once before F2; (2) if a version history of the data exists, compare both times in the backtest; (3) live, compare paired daily euros of the 10:00 plan and the shadow plan. If 11:30 wins above the noise, switch to a two-step scheme: 10:00 as fallback and 11:30 as the official plan, recording which plan was used each day.
- Watch out: GitHub Actions schedules use UTC (10:00 Madrid is 09:00 UTC in winter and 08:00 UTC in summer).

## D-005. Main metric: euros decide (C-09)

- Date: 4 December 2026.
- Decision: euros per day and the capture rate (euros earned / euros with perfect foresight) decide which forecast model and battery strategy are used. Forecast error (MAE, rMAE, pinball loss) and uncertainty quality (interval coverage, calibration) are always measured and published, and they are requirements: a change is not accepted if it worsens them beyond a threshold set in step 4.5. Euro comparisons are paired by day, over the same days, with bootstrap confidence intervals. The rule is written as code.
- Alternatives: B, forecast error decides; C, two separate rules (forecast by error, strategy by euros).
- Why: with real OMIE prices (399 days since Oct 2025) and the example battery, the naive forecast with the lowest error ("yesterday", MAE 22.6 €/MWh) earned 205.6 €/day, while another with more error ("7-day mean", MAE 25.9 €/MWh) earned 219.1 €/day; the difference, 13.5 €/day, has a 95 % interval of [10.4, 17.0]. Also, "yesterday" errs 10 €/MWh less than "last week" and earns the same. This is what the project wants to show: lower error is not always more money.
- Consequences: euros are noisy (the daily difference between two forecasts varies by about 35 €), so test periods must be long (C-12). The "7-day mean" forecast is added as a euro baseline: it already captures 91 % of the maximum.
- Evidence: [analysis/f0/](../analysis/f0/) (`c09_example.py` and `c09_results.txt`).

## D-006. Economic assumptions: market and degradation, plus a 7 % tax scenario

- Date: 4 December 2026.
- Decision: a day's euros are sales revenue minus purchase cost in the day-ahead market, minus a degradation cost per MWh discharged (always above 0; value set in step 0.3, C-06). No grid tolls or taxes in the main calculation, recorded as a project limitation. The euro backtest (F4) adds a scenario with the 7 % tax on sales (IVPEE) to check that the conclusion (which model and strategy win) does not change. The battery is assumed to be a price taker: it does not move the auction price.
- Alternatives: A, market and degradation only; B, include current tolls and taxes as parameters.
- Why: regulation is changing (Royal Decree 1063/2026 of 26 November exempts energy consumed by storage from tolls and charges, pending implementing rules; the CNMC is reviewing the 2026-2031 toll methodology; the 7 % IVPEE goes to 0 % in 2028 and it is unclear whether it applies to batteries). With real prices and the example battery, the 7 % tax lowers net euros by 13 %, and a degradation cost of 10 €/MWh lowers them by 14 % and reduces cycles from 2.46 to 1.47 per day. Degradation cannot be left out: without it euros are inflated.
- Evidence: [analysis/f0/](../analysis/f0/) (`assumptions_example.py` and `assumptions_results.txt`).
