# Problem, decision and metrics in euros

Playbook step 0.1. Version 1, 4 December 2026. The decisions cited (D-xxx) are in [decisions.md](decisions.md).

## 1. The problem in one sentence

Every day, before the Spanish day-ahead auction, the system forecasts the price of each quarter-hour of the next day with its uncertainty and, with that forecast, decides when a battery charges and discharges. Value is measured in euros, against simple strategies and against the maximum possible with perfect foresight.

```
 day D, 10:00 (Madrid)                                day D, ~13:00            day D+1
 +------------------------+    +-------------------+   +-----------------+    +-------------------+
 | data published before  |--->| forecast of the   |-->| battery plan    |--> | settled with the  |
 | 10:00                  |    | 96 prices of D+1  |   | for D+1         |    | actual prices     |
 +------------------------+    | with uncertainty  |   | (96 periods)    |    | -> euros of the   |
                               +-------------------+   +-----------------+    |    day            |
                                                                              +-------------------+
```

## 2. Who decides what, and when

| Element | Definition | Decision |
|---|---|---|
| Who decides | The operator of a grid-connected battery that buys and sells in the day-ahead market (arbitrage) | Context document 01 |
| What is decided | The charge and discharge plan for D+1, with a power level per period | |
| Market | OMIE day-ahead market, Spanish zone. Out of scope: intraday markets, balancing services, contracts | Context document 03 |
| Granularity | 96 periods of 15 minutes (92 or 100 on clock-change days). Forecast and plan are per quarter-hour | D-003 |
| Decision time | 10:00 Madrid on day D, using only data published before that time. Shadow forecast at 11:30 once the system runs live | D-004 |
| Auction gate closure | 12:00 Madrid; results around 13:00 (to be confirmed with OMIE in step 0.2) | |
| The battery | Parameters (power, capacity, efficiency, degradation, cycles) to be decided in step 0.3 (C-06). Until then, the example battery is 1 MW, 2 MWh and 88 % round-trip efficiency | C-06 |

## 3. Assumptions

| Assumption | Meaning | Decision |
|---|---|---|
| Price taker | The battery is small and does not move the auction price: it buys and sells at the clearing price | D-006 |
| Settlement | Each period is paid at the actual price of that quarter-hour: euros = sum of price x (energy sold minus energy bought) | D-003 |
| Degradation | Cost per MWh discharged, always above 0, derived from the datasheet (cycle life) and the cost of replacing the capacity | D-006, value in 0.3 |
| Grid tolls and taxes | Left out of the main calculation. Additional scenario with 7 % on sales (IVPEE) in the euro backtest | D-006 |
| Simulated euros | No real market trading. Real prices, simulated battery and euros | Context document 03 |
| Every day starts and ends the same | Same state of charge at the start and end of each day, so days are comparable (value in 0.3) | C-06 |

## 4. Metrics

The decision metric is the one that decides: euros (D-005). The others are always measured and published, and they are requirements: a change is not accepted if it worsens them beyond a threshold (step 4.5).

| Level | Metric | Question it answers | Role |
|---|---|---|---|
| Decision | Euros per day | How much does the plan earn? | **Main** |
| Decision | Capture rate = euros earned / euros with perfect foresight | What share of the possible maximum does it take? | **Main** |
| Decision | Forecast value = euros with the model's forecast minus euros with the naive forecast, same strategy | How much does the model add? | Report |
| Risk | Worst day, number of losing days, CVaR of daily euros | How badly can it go? | Report |
| Point forecast | MAE and rMAE (MAE relative to the naive forecast) per quarter-hour | How wrong is it? | Requirement |
| Probabilistic forecast | Pinball loss per quantile, interval coverage and width | Is the uncertainty honest? | Requirement |
| Ranking | Hit rate on the cheapest and most expensive periods; within-day rank correlation | Does it know when to charge and discharge? | Report |

How two models or strategies are compared: over the same days, the day-by-day difference in euros, with a bootstrap confidence interval; for forecast error, the Diebold-Mariano test. The promotion rule is written as code (step 4.5).

All metrics can be computed with the planned data: actual prices arrive every day from OMIE, and the system stores its own forecasts and plans.

## 5. Baselines

| For | Baseline | What it does |
|---|---|---|
| Forecast | "Yesterday" | Price of each quarter-hour of D+1 = the same quarter of D |
| Forecast | "Last week" | = the same quarter of the same weekday one week earlier |
| Forecast | "7-day mean" | = mean of the last 7 days for that quarter. Harder to beat in euros than "yesterday" (D-005) |
| Forecast | Strong classical models | LASSO regression (LEAR-style) and LightGBM (phase F3) |
| Decision | Perfect foresight | The optimiser with the actual prices: upper bound, 100 % |
| Decision | Fixed rule | Charge in the cheapest periods of a typical profile and discharge in the most expensive ones, with no forecast |
| Decision | Naive + optimiser | The optimiser with the "7-day mean" forecast |
| Decision | Hourly plan | Same power in the four quarters of each hour; measures the value of deciding per quarter-hour (D-003) |

Reference of what the naive baselines give, measured in F0 with 399 days of real prices and the example battery without degradation: "yesterday" 205.6 €/day (85 % of the maximum), "last week" 207.0 €/day (86 %), "7-day mean" 219.1 €/day (91 %). With perfect foresight, 241.6 €/day.

## 6. Constraints

| Constraint | Consequence |
|---|---|
| Zero cost | Free data sources within their terms of use; compute on the working machine and in GitHub Actions; minimal AWS (phase F7) |
| CPU, no GPU | Models that train in minutes; the optimiser solves a day in milliseconds |
| Terms of use | Cite OMIE and REE; Open-Meteo with CC BY 4.0 attribution and non-commercial use; each source's rate limits |
| No temporal leakage | Every data point stores when it became known; anti-leakage test on the decision time (D-004) |

## 7. Risks

| Risk | Effect | What we do |
|---|---|---|
| Only about 14 months of quarter-hourly history | Few winters to train and evaluate | Decide in C-04 whether the hourly history is used, measured in the backtest |
| Data access from shared IPs (E-001, E-002) | Open-Meteo quota used up by others; REE anti-bot protection | Data audit (0.2) and the choice of sources (C-03) and of where the flow runs (C-15) |
| Republished OMIE files (E-003) | A day may not be in the expected version | Ingestion looks for the highest version and records it |
| Noisy euros | The daily difference between two forecasts varies by about 35 €; many days are needed | Long test periods (C-12) and paired comparison |
| Regime changes | Gas crisis, Iberian gas price cap, negative prices, switch to 15 minutes | C-04 and evaluation by segment |
| Changing regulation | Storage tolls and taxes under review | D-006: main calculation without them and a 7 % scenario |
| GitHub scheduled runs | Delays, and deactivation after 60 days without repo activity | Two-hour margin (D-004), daily monitoring (F6) and C-15 |
| Price-taker battery | In reality a large battery moves the price | Documented as a limitation in the model card |
