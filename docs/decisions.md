# Decision log

Every design decision of the project: when, what, which alternatives were considered, why, and what it implies. I take each decision after comparing its alternatives. Open decisions are numbered C-xx in my planning notes, which are not published; once taken, they are recorded here as D-xxx. Format decided in [D-022](#d-022).

Rules (tests T-36 to T-38):

- One card per decision, in number order, with a fixed anchor (`<a id="d-004">`) so that links survive a change of title.
- Under the title, one line: `Date: YYYY-MM-DD · Step: <playbook step> · Status: <status>`. Statuses: `Active`, `Proposed` (not yet taken), `Superseded by D-0XX`.
- Fields: **Context**, **Decision**, **Alternatives**, **Why**, **Consequences**. Context and Consequences are required from D-022 on; D-001 to D-021 were written before this format and keep their text unchanged.
- A decision is never deleted or rewritten. If it changes, a new decision says `Supersedes D-0XX` and the old one only changes its status to `Superseded by` the new one. A typo is fixed with a line `- **Correction (YYYY-MM-DD)**: what changed and why`.
- The wording of the whole log was reviewed once, on 30 December 2026. No decision, date, figure or reference changed (test T-38).

## Index

| ID | Date | Step | Decision | Status |
|---|---|---|---|---|
| [D-001](#d-001) | 2026-12-03 | Before F0 | Repository name (C-01) | Active |
| [D-002](#d-002) | 2026-12-04 | Before F0 | License and .gitignore when creating the repo | Active |
| [D-003](#d-003) | 2026-12-04 | 0.1 | Granularity: forecast and decide the 96 quarter-hours (C-02) | Active |
| [D-004](#d-004) | 2026-12-04 | 0.1 | Decision time: 10:00 Madrid, with a shadow forecast at 11:30 (C-05) | Superseded by D-031 |
| [D-005](#d-005) | 2026-12-04 | 0.1 | Main metric: euros decide (C-09) | Active |
| [D-006](#d-006) | 2026-12-04 | 0.1 | Economic assumptions: market and degradation, plus a 7 % tax scenario | Active |
| [D-007](#d-007) | 2026-12-04 | 0.3 | Stand-alone battery; solar plant with battery as an optional extension (C-06, part 1) | Active |
| [D-008](#d-008) | 2026-12-04 | 0.3 | Battery of 1 MW and 2 hours (2 MWh), with a 4-hour scenario (C-06, part 2) | Active |
| [D-009](#d-009) | 2026-12-04 | 0.3 | Degradation cost of 15 €/MWh and 88 % efficiency (C-06, part 3) | Active |
| [D-010](#d-010) | 2026-12-04 | 0.3 | The battery starts and ends each day empty (C-06, part 4) | Active |
| [D-011](#d-011) | 2026-12-04 | 0.3 | Cap of 2 cycles per day (C-06, part 5) | Active |
| [D-012](#d-012) | 2026-12-04 | 0.2 | Data sources: OMIE, ESIOS, MIBGAS gas and ENTSO-E, without Open-Meteo (C-03) | Active |
| [D-013](#d-013) | 2026-12-04 | 0.2 | History window: keep all history and choose the window on a validation period (C-04) | Active |
| [D-014](#d-014) | 2026-12-05 | 0.2 | ESIOS cross-checks OMIE and is the fallback price source | Active |
| [D-015](#d-015) | 2026-12-05 | 1.1 | Python 3.14 (C-18, part 1) | Active |
| [D-016](#d-016) | 2026-12-05 | 1.1 | polars in system code; pandas or numpy only at the model input (C-18, part 2) | Active |
| [D-017](#d-017) | 2026-12-05 | 1.1 | What is reused from `credit-risk-mlops` in step 1.1 (C-18, part 3) | Active |
| [D-018](#d-018) | 2026-12-05 | 1.2 | Data store: Parquet files queried with DuckDB, no server (C-13) | Active |
| [D-019](#d-019) | 2026-12-05 | 1.2 | Docker image: `python:3.14-slim` in stages, and one compose service | Active |
| [D-020](#d-020) | 2026-12-05 | 1.3 | CI: four parallel jobs with a time budget; weekly security scans and Dependabot | Active |
| [D-021](#d-021) | 2026-12-05 | 1.3 | Base image vulnerabilities: wait for the official image, with expiring exceptions | Active |
| [D-022](#d-022) | 2026-12-05 | 1.4 | Format of the decision and error logs: index plus one card per entry, with a status | Active |
| [D-023](#d-023) | 2026-12-05 | 1.3 | uv 0.13.12 everywhere, kept in step by a test | Active |
| [D-024](#d-024) | 2026-12-06 | 2.1 | Phase F2 in one pull request per step | Active |
| [D-025](#d-025) | 2026-12-06 | 2.1 | Raw data: the bytes as received plus a Parquet table rebuilt from them | Active |
| [D-026](#d-026) | 2026-12-06 | 2.1 | Data between work sessions: a copy of the landing files in the project folder | Active |
| [D-027](#d-027) | 2026-12-06 | 2.1 | Raw tables: one Parquet file per year, written safely | Active |
| [D-028](#d-028) | 2026-12-06 | 2.2 | Validation rules written with pandera | Active |
| [D-029](#d-029) | 2026-12-06 | 2.2 | Validation: critical rules stop the day, warnings report; a backfill quarantines bad days | Active |
| [D-030](#d-030) | 2026-12-06 | 2.2 | Gas: MIBGAS's Excel workbook for closed years, the CSV for the current year | Active |
| [D-031](#d-031) | 2026-12-07 | 0.2 | Decision time: official plan from 11:00 with REE's forecasts, fallback plan at 10:00 | Active |
| [D-032](#d-032) | 2026-12-07 | 2.3 | Knowledge time: the publication calendar plus a margin; revisions from the project's own download | Active |
| [D-033](#d-033) | 2026-12-07 | 2.3 | Clean data: one long table with the time each value became known | Active |
| [D-034](#d-034) | 2026-12-07 | 2.3 | Data version: the newest day plus a fingerprint of the clean table's content | Active |
| [D-035](#d-035) | 2026-12-07 | 2.4 | Feature table: one row per decision day, plan and period of the delivery day | Active |
| [D-036](#d-036) | 2026-12-07 | 2.4 | Holidays: national holiday plus the share of peninsular demand on holiday | Active |
| [D-037](#d-037) | 2026-12-07 | 2.5 | The perfect-foresight maximum lives in the package, solved with HiGHS | Active |
| [D-038](#d-038) | 2026-12-07 | 2.5 | Validation and test periods kept; the share of the ceiling compares them | Active |
| [D-039](#d-039) | 2026-12-07 | 3.1 | Backtest periods by delivery day; the test is locked in the code; a diagnostic run over 2020 to 2024 (C-12, part 1) | Active |
| [D-040](#d-040) | 2026-12-07 | 3.1 | The training window is part of the recipe: expanding or rolling (C-12, part 2) | Active |
| [D-041](#d-041) | 2026-12-07 | 3.1 | Retraining frequency is part of the recipe, on a fixed calendar and within a time budget (C-12, part 3) | Active |
| [D-042](#d-042) | 2026-12-08 | 3.2 | Every backtest run is tracked in MLflow, installed with the package, with its store in DATA_DIR (C-14, part 1) | Active |
| [D-043](#d-043) | 2026-12-08 | 3.2 | Probabilistic forecasts: seven quantiles, scored with the pinball loss and interval coverage | Active |
| [D-044](#d-044) | 2026-12-08 | 3.3 | Classical models learn hours; a shared quarter-hour profile of the last 8 weeks gives the quarters back (subject to review) | Active |
| [D-045](#d-045) | 2026-12-08 | 3.3 | LEAR as published (Lago et al. 2021), with its default window, its ensemble and D-013's windows | Active |
| [D-046](#d-046) | 2026-12-08 | 3.3 | LightGBM: seven quantile models over every hour, with the base features and levels put in order when they cross | Active |
| [D-047](#d-047) | 2026-12-08 | 3.3 | LightGBM is tuned inside the recipe every 91 days on its last 8 weeks, and refitted weekly | Active |
| [D-048](#d-048) | 2026-12-08 | 3.3 | LEAR's quantiles come from its own out-of-sample errors of the last 56 days (historical simulation) | Active |
| [D-049](#d-049) | 2026-12-09 | 3.4 | Test coverage: two floors of 90 %, the total with branches and the lines each pull request changes | Active |
| [D-050](#d-050) | 2026-12-09 | 3.4 | The neural network is a multi-output MLP written by hand in PyTorch, with quantiles that cannot cross (C-10) | Active |
| [D-051](#d-051) | 2026-12-09 | 3.4 | Two network recipes: LEAR's inputs and LEAR's inputs extended with what LightGBM sees | Active |
| [D-052](#d-052) | 2026-12-09 | 3.4 | The network is trained with early stopping and a refit, five seeds averaged, tuned every 91 days and refitted weekly | Active |
| [D-053](#d-053) | 2026-12-09 | 3.4 | Combinations: the simple mean of the best recipe of each family, the classical models with and without the network | Active |
| [D-054](#d-054) | 2026-12-09 | 3.5 | Calibration: conformal recalibration of each central interval from the scores of the last days, as a step after the run | Active |
| [D-055](#d-055) | 2026-12-09 | 3.5 | Scenarios of whole days: an empirical copula of the ranked PIT vectors of the last days (window subject to review) | Active |
| [D-056](#d-056) | 2026-12-09 | 3.6 | Model tests by segment: beat the naive forecasts, at most 10 % worse than the best single model, an honest 80 % interval, in 14 segments | Active |
| [D-057](#d-057) | 2026-12-09 | 3.6 | Behaviour tests: solar, wind and demand in the right direction every day; gas on average; holidays on the real days | Active |
| [D-058](#d-058) | 2026-12-09 | 3.6 | Explanations: TreeSHAP for LightGBM, integrated gradients by hand for the network and LEAR, their mean for the combination, permutation importance | Active |
| [D-059](#d-059) | 2026-12-09 | 3.7 | Docker image: the locked dependencies in a layer of their own, the project as a wheel in a small layer on top | Active |
| [D-060](#d-060) | 2026-12-09 | 3.7 | A registered version is the trained forecaster of one plan: its three fitted members, its signature and its calibration and scenario recipe | Active |
| [D-061](#d-061) | 2026-12-10 | 3.7 | Promotion fully automatic by rules in the code: technical gates for a new version, shadow evidence for a new recipe; rollback by hand; 30 days kept | Active |
| [D-062](#d-062) | 2026-12-10 | 4.1 | The battery optimiser is written with HiGHS's own modelling layer; perfect foresight is the same optimiser (C-07) | Active |
| [D-063](#d-063) | 2026-12-10 | 4.2 | The fixed rule: a timetable by month and hour from the December to November year before | Active |
| [D-064](#d-064) | 2026-12-10 | 4.2 | Baseline euros on validation now (diagnostic as context); on the test period only once, in step 4.5 | Active |
| [D-065](#d-065) | 2026-12-10 | 4.3 | Results that take long to compute are kept in the project folder, pushed on their own; S3 later | Active |
| [D-066](#d-066) | 2026-12-10 | 4.3 | The euro report is broken into D-056's day segments and thirds of the money at stake | Active |
| [D-067](#d-067) | 2026-12-10 | 4.4 | The battery is planned on the point forecast; planning on the scenarios (mean and CVaR) stays a measured experiment | Active |
| [D-068](#d-068) | 2026-12-10 | 4.5 | A challenger replaces the champion only when it earns more euros by more than noise over a year and meets the requirements | Active |
| [D-069](#d-069) | 2026-12-10 | 4.5 | The first champion is the calibrated mean of LEAR, LightGBM and the network (182 days) with the point plan; the test period reports it once | Active |
| [D-070](#d-070) | 2026-12-11 | 5.1 | The daily flow runs on GitHub Actions and keeps its state in a private S3 bucket (C-15) | Active |
| [D-071](#d-071) | 2026-12-11 | 5.1 | A new AWS member account only for this project (C-16, part 1) | Active |
| [D-072](#d-072) | 2026-12-11 | 5.1 | A purpose-built orchestrator: the `daily` command with idempotent steps, retries and a run record (C-14, part 2) | Active |
| [D-073](#d-073) | 2026-12-11 | 5.1 | Schedule: one morning run that waits for 10:00 and 11:00, a relief run, an evening run | Active |
| [D-074](#d-074) | 2026-12-11 | 5.1 | Failures: a chain of prepared plans down to a safety plan, seven days of catch-up, one issue per problem | Active |
| [D-075](#d-075) | 2026-12-11 | 5.1 | The AWS side is created once with Terraform from CloudShell, with a 1 $ budget before credits (C-16, part 2) | Active |
| [D-076](#d-076) | 2026-12-13 | 2.3 | France's knowledge hours: the measured publication calendar plus a margin | Active |
| [D-077](#d-077) | 2026-12-13 | 2.3 | France's demand forecast for D+1 only from the project's own download; its history is not used | Active |
| [D-078](#d-078) | 2026-12-21 | 5.1 | A clock in AWS starts the daily workflow at its hour; GitHub's crons stay as a spare | Active |
| [D-079](#d-079) | 2026-12-22 | 5.2 | The public page and its read-only API are static files on GitHub Pages, rebuilt by the daily flow (C-17) | Active |
| [D-080](#d-080) | 2026-12-22 | 5.2 | The page shows the live days and, apart and marked as a simulation, the test year | Active |
| [D-081](#d-081) | 2026-12-22 | 5.2 | The charts are SVG drawn by the project's own code, with a small script for the hover | Active |
| [D-082](#d-082) | 2026-12-22 | 5.3 | Each merge publishes a checked image to GHCR, and the daily flow runs inside it | Active |
| [D-083](#d-083) | 2026-12-22 | 5.3 | Image versions: `sha-<7>` and `<date>-<7>` that never move, and `main` for the last checked one | Active |
| [D-084](#d-084) | 2026-12-22 | 5.1 | The morning's time limit counts only its own work; downloads have their own limit of 45 minutes | Active |
| [D-085](#d-085) | 2026-12-22 | 5.3 | Vulnerabilities with no fix in Python libraries: dated exceptions, as D-021 | Active |
| [D-086](#d-086) | 2026-12-22 | 6.1 | The model is judged against the simple strategies on the same days | Active |
| [D-087](#d-087) | 2026-12-22 | 6.1 | The scores are averaged over 7 and 28 days at once | Active |
| [D-088](#d-088) | 2026-12-22 | 6.1 | Drift: the distance of each input of the champion to its most alike past stretch | Active |
| [D-089](#d-089) | 2026-12-22 | 6.2 | Warn when the official plan's 7-day mean is out of normal three days in a row | Active |
| [D-090](#d-090) | 2026-12-22 | 6.2 | The same rule for the 80 % interval, with its own issue | Active |
| [D-091](#d-091) | 2026-12-22 | 6.2 | The monitoring is shown on one more page of the public site | Active |
| [D-092](#d-092) | 2026-12-22 | 6.2 | A failed download warns only if it matters, and a spare run repeats no work | Active |
| [D-093](#d-093) | 2026-12-22 | 6.2 | The tests run in four processes at once | Active |
| [D-094](#d-094) | 2026-12-22 | 6.3 | A warning does not train anything: the calendar goes on | Active |
| [D-095](#d-095) | 2026-12-22 | 6.3 | The limits of "normal" are fixed for each recipe | Active |
| [D-096](#d-096) | 2026-12-22 | 6.3 | The quarter-hour profile stays until a live year judges three written candidates | Active |
| [D-097](#d-097) | 2026-12-23 | 2.4 | France as an input: measured in full, in euros, inside the champion | Active |
| [D-098](#d-098) | 2026-12-23 | 7.1 | The daily computing stays on GitHub Actions; AWS keeps the state and the clock (C-16, part 3) | Active |
| [D-099](#d-099) | 2026-12-23 | 7.1 | One compressed snapshot of the state, so that a run does not read it file by file | Active |
| [D-100](#d-100) | 2026-12-23 | 7.1 | A closed list of services and one region for the project's AWS account | Active |
| [D-101](#d-101) | 2026-12-23 | 7.2 | Destroying and creating again is rehearsed with a copy in the same account | Active |
| [D-102](#d-102) | 2026-12-29 | 7.3 | The public demo is the page on GitHub Pages | Active |
| [D-103](#d-103) | 2026-12-30 | 8.2 | The public site has five pages, its own fonts and image, and reads a day only when asked | Active |
| [D-104](#d-104) | 2026-12-30 | 8.2 | The README is made of pictures drawn from the site, and each part of the delivery has its own workflow | Active |
| [D-105](#d-105) | 2026-12-30 | 8.2 | Each page of the public site tells the browser to run and ask for only its own files | Active |
| [D-106](#d-106) | 2026-12-30 | 8.1 | The project takes any later uv; the CI, the image and the scripts keep one pinned version | Active |
| [D-107](#d-107) | 2027-01-01 | 8.3 | The README has a video of one day of the system, kept by GitHub outside the repository | Active |

<a id="d-001"></a>
## D-001. Repository name (C-01)

Date: 2026-12-03 · Step: Before F0 · Status: Active

- **Decision**: `electricity-price-battery-mlops`, public.
- **Alternatives**: `electricity-price-battery`, `spain-power-forecast-to-decision`, `epf-battery-mlops`.
- **Why**: it pairs with `credit-risk-mlops` and a recruiter understands it without acronyms. I accept that it is long.

<a id="d-002"></a>
## D-002. License and .gitignore when creating the repo

Date: 2026-12-04 · Step: Before F0 · Status: Active

- **Decision**: MIT license selected when creating the repo; no template .gitignore (a custom one is written in F1 and reviewed in its PR).
- **Alternatives**: Apache 2.0; no license (nobody could legally reuse the code).
- **Why**: MIT is the standard for portfolios, and the first commit with the license creates the `main` branch, needed to open the first PR without pushing anything directly to `main`. The license covers only the code; data from each source has its own terms.

<a id="d-003"></a>
## D-003. Granularity: forecast and decide the 96 quarter-hours (C-02)

Date: 2026-12-04 · Step: 0.1 · Status: Active

- **Decision**: the system forecasts the 96 quarter-hourly day-ahead prices of D+1 (92 or 100 on clock-change days) and the battery decides per quarter-hour. Euros are always settled with the actual 15-minute prices.
- **Alternatives**: B, hourly (24 prices and an hourly plan); C, mixed (hourly model plus a learned intra-hour profile); D, wait for the data audit (0.2).
- **Why**: it is the current market since 1 October 2025. With real OMIE prices (430 days, 1 Oct 2025 to 4 Dec 2026) and an example battery of 1 MW, 2 MWh and 88 % efficiency with perfect foresight, deciding per quarter-hour earns 5.3 % more than per hour (103,967 € versus 98,725 €); the mixed plan recovers only 46 % of that gap. Within the same hour, the median spread between the most and least expensive quarter is 7.5 €/MWh, and in 6 % of hours it exceeds 50 €/MWh (solar ramps).
- **Consequences**: there are only about 14 months of quarter-hourly history. Whether the earlier hourly history is used for training (each hour repeated in its four quarters, with an era flag) is decided in C-04 (history window), measured in the backtest. The hourly plan (B) will be a reference strategy in F4 to measure in euros the value of deciding per quarter-hour with real forecasts.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`c02_analysis.py` and `c02_results.txt`).

<a id="d-004"></a>
## D-004. Decision time: 10:00 Madrid, with a shadow forecast at 11:30 (C-05)

Date: 2026-12-04 · Step: 0.1 · Status: Superseded by D-031

- **Decision**: the official plan for D+1 is computed at 10:00 (peninsular time, Europe/Madrid) on day D, using only data published before that time. The time is a code constant used equally by the backtest and the live flow, with an anti-leakage test. Once the flow runs live, a "shadow" forecast and plan are also computed at 11:30 and stored without being used.
- **Alternatives**: 11:00; 11:30; set it after the data audit (0.2).
- **Why**: the auction closes at 12:00 and a two-hour margin allows retries if a source fails or the scheduled run is delayed; a day without a plan costs more than an hour and a half of fresher information. REE's D+1 load forecast must be published no later than two hours before gate closure (Regulation (EU) 543/2013, article 6).
- Planned review: (1) in 0.2, check which data change between 10:00 and 11:30; if an important REE forecast is published between 10:00 and 11:00, the time is reviewed once before F2; (2) if a version history of the data exists, compare both times in the backtest; (3) live, compare paired daily euros of the 10:00 plan and the shadow plan. If 11:30 wins above the noise, switch to a two-step scheme: 10:00 as fallback and 11:30 as the official plan, recording which plan was used each day.
- **Watch out**: GitHub Actions schedules use UTC (10:00 Madrid is 09:00 UTC in winter and 08:00 UTC in summer).

<a id="d-005"></a>
## D-005. Main metric: euros decide (C-09)

Date: 2026-12-04 · Step: 0.1 · Status: Active

- **Decision**: euros per day and the capture rate (euros earned / euros with perfect foresight) decide which forecast model and battery strategy are used. Forecast error (MAE, rMAE, pinball loss) and uncertainty quality (interval coverage, calibration) are always measured and published, and they are requirements: a change is not accepted if it worsens them beyond a threshold set in step 4.5. Euro comparisons are paired by day, over the same days, with bootstrap confidence intervals. The rule is written as code.
- **Alternatives**: B, forecast error decides; C, two separate rules (forecast by error, strategy by euros).
- **Why**: with real OMIE prices (399 days since Oct 2025) and the example battery, the naive forecast with the lowest error ("yesterday", MAE 22.6 €/MWh) earned 205.6 €/day, while another with more error ("7-day mean", MAE 25.9 €/MWh) earned 219.1 €/day; the difference, 13.5 €/day, has a 95 % interval of [10.4, 17.0]. Also, "yesterday" errs 10 €/MWh less than "last week" and earns the same. This is what the project wants to show: lower error is not always more money.
- **Consequences**: euros are noisy (the daily difference between two forecasts varies by about 35 €), so test periods must be long (C-12). The "7-day mean" forecast is added as a euro baseline: it already captures 91 % of the maximum.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`c09_example.py` and `c09_results.txt`).
- Clarification (4 Dec 2026, raised by D-011): the capture rate only compares forecasts or strategies on the **same battery**, because the maximum is computed with that battery. To choose battery parameters, or between batteries, compare euros. Otherwise the capture rate could be "improved" just by restricting the battery (a cap of 1 cycle per day raises it from 90.1 % to 93.7 % while earning 8 €/day less).

<a id="d-006"></a>
## D-006. Economic assumptions: market and degradation, plus a 7 % tax scenario

Date: 2026-12-04 · Step: 0.1 · Status: Active

- **Decision**: a day's euros are sales revenue minus purchase cost in the day-ahead market, minus a degradation cost per MWh discharged (always above 0; value set in step 0.3, C-06). No grid tolls or taxes in the main calculation, recorded as a project limitation. The euro backtest (F4) adds a scenario with the 7 % tax on sales (IVPEE) to check that the conclusion (which model and strategy win) does not change. The battery is assumed to be a price taker: it does not move the auction price.
- **Alternatives**: A, market and degradation only; B, include current tolls and taxes as parameters.
- **Why**: regulation is changing (Royal Decree 1063/2026 of 26 November exempts energy consumed by storage from tolls and charges, pending implementing rules; the CNMC is reviewing the 2026-2031 toll methodology; the 7 % IVPEE goes to 0 % in 2028 and it is unclear whether it applies to batteries). With real prices and the example battery, the 7 % tax lowers net euros by 13 %, and a degradation cost of 10 €/MWh lowers them by 14 % and reduces cycles from 2.46 to 1.47 per day. Degradation cannot be left out: without it euros are inflated.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`assumptions_example.py` and `assumptions_results.txt`).

<a id="d-007"></a>
## D-007. Stand-alone battery; solar plant with battery as an optional extension (C-06, part 1)

Date: 2026-12-04 · Step: 0.3 · Status: Active

- **Decision**: the project uses a grid-connected battery that buys and sells in the day-ahead market. A solar plant with a battery is an optional extension if there is time after F8.
- **Alternatives**: solar plant with battery from the start; stand-alone battery with no planned extension.
- **Why**: with a price-taker battery, charging with energy from the plant has the same opportunity cost as buying it from the market (the price at that moment), so the economic problem is almost the same. The solar plant mainly adds a shared grid connection limit and the handling of negative prices, in exchange for simulating production from weather data (another data source and another forecast). The stand-alone battery covers everything the project wants to show.
- **Note**: step 0.3 was done before step 0.2 because the ESIOS token had not arrived yet; the playbook order does not change.

<a id="d-008"></a>
## D-008. Battery of 1 MW and 2 hours (2 MWh), with a 4-hour scenario (C-06, part 2)

Date: 2026-12-04 · Step: 0.3 · Status: Active

- **Decision**: 1 MW of power as the unit (euros read as euros per MW, because with a price taker they scale with power) and 2 MWh of usable energy (2 hours). The euro backtest (F4) adds a scenario with 4 MWh (4 hours).
- **Alternatives**: 1 hour; 2 hours without a scenario; 4 hours.
- **Why**: with real prices (399 days, 88 % efficiency, 10 €/MWh degradation, provisional 50 % rule at midnight), the "7-day mean" forecast captures 87 % of the maximum with 1 h, 89 % with 2 h and 92 % with 4 h: the longer the battery, the less it matters to hit the exact hour, because it spreads its sales over several expensive hours. 2 h matches the current Spanish fleet (average duration 2.3 h according to REE) and leaves room for the model to show its value; the 4-hour scenario, where new projects are heading, measures how the value of the forecast changes with duration.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`size_example.py` and `size_results.txt`).

<a id="d-009"></a>
## D-009. Degradation cost of 15 €/MWh and 88 % efficiency (C-06, part 3)

Date: 2026-12-04 · Step: 0.3 · Status: Active

- **Decision**: degradation cost of 15 € per MWh delivered to the grid, and 88 % round-trip efficiency (square root on charge and on discharge). Both live in a single place in the code.
- **Alternatives**: 10 €/MWh (optimistic); 20 €/MWh (conservative).
- **Why**: cost is roughly battery cost / energy discharged over its life. With about 125 $/kWh all-in for a large project in Europe (Ember, Oct 2025) and warranties of 6,000 to 12,000 cycles (DNV), the range is about 8 to 23 $/MWh. 15 €/MWh is in the middle. With the final reference battery and perfect foresight it does 1.40 equivalent full cycles per day (about 510 per year): 8,000 cycles would last about 16 years, in line with calendar life. 88 % is the middle of the typical 85 % to 90 % for a complete system. With real prices, moving from 10 to 20 €/MWh changes the level of euros but hardly the capture rate (89 % to 87 %).
- Correction (4 Dec 2026): the first figure calculated (1.32 cycles per day, about 480 per year) counted energy delivered to the grid; equivalent full cycles are counted on the battery side (see battery.md), which gives 1.40. The decision does not change.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`deg_example.py` and `degradation_results.txt`).

<a id="d-010"></a>
## D-010. The battery starts and ends each day empty (C-06, part 4)

Date: 2026-12-04 · Step: 0.3 · Status: Active

- **Decision**: state of charge of 0 % of usable energy at 00:00 at the start and end of each day. The 2 MWh are usable energy: the manufacturer's safety margins are already excluded. Each day is independent.
- **Alternatives**: 50 % at the start and end (the example in context document 07); chaining days (what is left one day carries over to the next).
- **Why**: with real prices (430 days, perfect foresight, 2 h, 15 €/MWh degradation), the 50 % rule gives 194.4 €/day, the empty rule 209.8 €/day and optimising the whole period as one chained plan 210.9 €/day. At midnight prices are usually still high and the battery has already sold; forcing it to hold half its charge makes it buy expensive energy. Empty reaches 99.5 % of the bound and keeps days independent, which the day-by-day comparisons of D-005 need. This corrects the example value in planning document 07.
- **Note**: earlier F0 analyses used the 50 % rule; their conclusions are re-checked with the final battery in [battery.md](battery.md), section 4, and still hold.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`soc_example.py` and `soc_results.txt`).

<a id="d-011"></a>
## D-011. Cap of 2 cycles per day (C-06, part 5)

Date: 2026-12-04 · Step: 0.3 · Status: Active

- **Decision**: at most 2 equivalent full cycles per day, counted on the battery side: 4 MWh discharged from the battery, about 3.75 MWh delivered to the grid. This is on top of the degradation cost.
- **Alternatives**: no cap; cap of 1.5; cap of 1.
- **Why**: with real prices (399 days, final reference battery), with perfect foresight the battery reaches at most 2.23 cycles in a day; the cap of 2 costs 0.1 €/day (209.5 versus 209.6 €/day), while 1.5 costs 2.7 % and 1 costs 8 % of the maximum. It works as a guardrail: it stops a noisy forecast that invents price spreads, and it reflects that warranties limit use.
- Correction (4 Dec 2026): the first figures calculated counted cycles on the grid side (cap of 2 cost nothing, maximum 2.10 cycles); with battery-side counting the cap of 2 costs 0.1 €/day. The decision does not change.
- **Evidence**: [analysis/f0/](../analysis/f0/) (`cycles_battery_side.py` and `cycles_results.txt`).

<a id="d-012"></a>
## D-012. Data sources: OMIE, ESIOS, MIBGAS gas and ENTSO-E, without Open-Meteo (C-03)

Date: 2026-12-04 · Step: 0.2 · Status: Active

- **Decision**: the project uses four free sources. OMIE for the official day-ahead prices; ESIOS (REE) for the day-ahead forecasts of demand, wind and solar; MIBGAS for the daily Iberian gas price; ENTSO-E for France (prices, forecasts) and interconnection data, added once the access token arrives. Open-Meteo is not used. CO2 prices are left out.
- **Alternatives**: A, OMIE + ESIOS only; B, A + MIBGAS gas (the initial recommendation); C, B + Open-Meteo; D, C + ENTSO-E.
- **Why**: demand, wind and solar, and the gas price are what move the Spanish price most, and the three first sources cover them at zero cost. I add ENTSO-E because it widens the project: the backtest can measure in euros how much looking at France adds (an ablation: the same model with and without ENTSO-E). Open-Meteo is dropped because REE's wind and solar forecasts already translate the weather into megawatts, its past forecasts only start in 2024, and the shared cloud IP gets 429 errors (E-001). No free CO2 source with a daily history and a clear licence was found (the good ones are paid).
- **Consequences**: the pipeline must not wait for ENTSO-E; it is built and measured as an add-on. Spain and Portugal form one market (MIBEL) and OMIE's file already carries both prices, so the useful part of ENTSO-E is France and the interconnections. REE's terms forbid redistributing its data, so raw data never goes into the public repository; only the code that downloads it. `www.mibgas.es` was added to the cloud environment's allowed hosts.
- **Evidence**: [docs/data_audit.md](data_audit.md).

<a id="d-013"></a>
## D-013. History window: keep all history and choose the window on a validation period (C-04)

Date: 2026-12-04 · Step: 0.2 · Status: Active

- **Decision**: store all the history available (prices from 2014, REE's D+1 forecasts from 2019, gas from 2015) and do not pick the training window by eye. Three candidates are compared in the backtest: A, everything from 2019; B, only from 2023; C, from 2019 with regime flags and weights that favour recent data. Until the comparison is done, C is the default.
- Safeguard against choosing with the test data: the window is chosen on a validation period only (for example December 2024 to November 2025), with a rule written before any result is seen: the candidate with the most euros per day wins; if the difference is within the noise, the simplest one wins. The final test period (for example December 2025 to November 2026, all in quarter-hours) is used once, at the end, with the window already chosen, and those are the euros reported. Exact dates are fixed in step 3.1 (backtest).
- **Alternatives**: A, B or C fixed now without measuring.
- **Why**: the market changed too much to choose by eye. Up to 2020 the mean daily spread (most expensive hour minus cheapest) was 17 to 29 €/MWh; since 2023 it has been 71 to 136 €/MWh, with negative prices from April 2024 and 50 % more solar in 2026. Older years add winters and rare days but describe an almost flat day. Measuring costs nothing and is defensible; keeping only three candidates and a fixed rule limits the temptation to keep trying until something wins.
- **Flags in every candidate**: gas crisis (2021 to 2022), Iberian exception (15 Jun 2022 to 31 Dec 2023), blackout (28 Apr 2025), 15-minute market (from 1 Oct 2025). Atypical days are also evaluated apart.
- **Evidence**: [docs/data_audit.md](data_audit.md), section 5.

<a id="d-014"></a>
## D-014. ESIOS cross-checks OMIE and is the fallback price source

Date: 2026-12-05 · Step: 0.2 · Status: Active

- **Decision**: OMIE is the official price and the one used to settle the euros of each day. Every day the flow compares it with ESIOS (indicator 600, Spain) in the periods present in both; a difference above 0.01 €/MWh is a warning (test T-03), not a stop. If OMIE's file is missing when the flow needs it, the price is taken from ESIOS and the source used is recorded for that day.
- **Alternatives**: A, warning only (no fallback: if OMIE fails there is no plan that day); C, critical stop on any difference; D, no cross-check, OMIE only.
- **Why**: the audit showed both sources identical to the cent in 109,299 periods (2018 to 2026), the 18 clock-change days included, so ESIOS is a reliable fallback, and a day without a plan costs more than keeping a second path. A hard stop (C) would fail for reasons that are only publication timing (ESIOS publishes about two hours after OMIE). Both are published the afternoon before they are needed, so there is time to compare.
- **Watch out**: ESIOS must be filtered to Spain (`geo_ids[]=3`) and kept at each period's native resolution (hourly before 1 Oct 2025), as found in the audit.
- **Evidence**: [docs/data_audit.md](data_audit.md), section 3.
- **Correction (2026-12-07)**: the publication order in **Why** is wrong. The probes of 5 December 2026 saw ESIOS's prices for the next day first (stamp 13:58, seen at 14:00) and OMIE's file between 14:00 and 15:00, so ESIOS does not come two hours after OMIE. The decision stands: a hard stop would still fail for reasons that are only publication timing. See [E-016](errors.md#e-016).

<a id="d-015"></a>
## D-015. Python 3.14 (C-18, part 1)

Date: 2026-12-05 · Step: 1.1 · Status: Active

- **Decision**: Python 3.14, fixed in places that must agree: `.python-version`, `requires-python = ">=3.14,<3.15"` in `pyproject.toml` and, from step 1.2, the Docker base image `python:3.14-slim` (test T-18).
- **Alternatives**: 3.12 (used in `credit-risk-mlops`, supported until October 2028); 3.13 (the version the F0 scripts ran on, until October 2029); 3.15 (released 9 October 2026, until October 2031).
- **Why**: the rule of the open decision was "the most recent version that PyTorch CPU, LightGBM and the solver support". On 5 December 2026 uv resolved 35 candidate libraries of the project (PyTorch 2.15 CPU, LightGBM, HiGHS, cvxpy, pandas, polars, MLflow, Prefect, SHAP, numba, statsforecast, Streamlit and others; 311 packages), wheels only, on Linux: the same versions on 3.12, 3.13 and 3.14. On 3.15 cvxpy has no wheel and Prefect falls back to version 2.2.0 from 2022. 3.14 is supported until October 2030 and still receives bug fixes; 3.12 only receives security fixes since April 2025.
- **Consequences**: upgrading later is one PR that changes the places above; test T-18 fails if they disagree. A library chosen later that lags behind 3.14 would be seen when it is added to the lock.

<a id="d-016"></a>
## D-016. polars in system code; pandas or numpy only at the model input (C-18, part 2)

Date: 2026-12-05 · Step: 1.1 · Status: Active

- **Decision**: polars in all system code (`src/`). Where a modelling library needs pandas or numpy, the conversion happens in one function at the model input and nowhere else. The F0 analysis scripts (`analysis/f0`) stay in pandas: they are closed evidence, not system code.
- **Alternatives**: A, pandas everywhere; C, each module chooses freely.
- **Why**: measured on 5 December 2026 (Python 3.14, pandas 3.1.2, polars 2.2.0) on 452,833 quarter-hourly prices (2014 to 2026, the size of the project's history): converting to Madrid time, a daily summary and two example features took 91 ms in pandas and 32 ms in polars, so speed does not decide. Strictness does: reading a price file with a broken value (`n/a`), pandas turns it into a missing value without warning, while polars with a declared schema stops with an error. The daily load needs the second. It is also the choice of `credit-risk-mlops` (D-046 there), so its validation approach can be reused. This corrects the first impression of the open decision ("pandas unless performance problems").
- **Consequences**: one conversion function with its test at the model input; the Docker image grows (polars' runtime took about 170 MB in `credit-risk-mlops`; measured in step 1.2).

<a id="d-017"></a>
## D-017. What is reused from `credit-risk-mlops` in step 1.1 (C-18, part 3)

Date: 2026-12-05 · Step: 1.1 · Status: Active

- **Decision**: only the pieces of step 1.1 are copied from `credit-risk-mlops` (commit `78df326`), reviewed line by line and adapted; each copied file says so in its first lines. Docker, compose, CI, Dependabot and Trivy are reviewed in steps 1.2 and 1.3.

| Piece | What was kept | What changed |
|---|---|---|
| `pyproject.toml`: ruff rules, strict mypy, strict pytest (a warning is an error), branch coverage | All | Python 3.14; no pydantic mypy plugin until pydantic is used (expected in step 2.1, settings holding the tokens); per-file ignores only for folders that exist |
| uv: groups `dev` and `notebooks`, every command with `--frozen`, `uv lock --check` in lint | All | New: PyTorch CPU from PyTorch's own index, only for torch (test T-19) |
| `Makefile` | `help`, `install`, `lint`, `format`, `test`, `clean`, `audit` | New `check` = lint + test; the Docker, data and AWS targets come with their steps |
| `.pre-commit-config.yaml` | ruff, mypy, gitleaks, large files, YAML and TOML, end of file and trailing whitespace, no commit to `main`, nbstripout; hooks pinned by commit | nbstripout keeps the outputs of the F0 audit notebook; whitespace fixers skip `analysis/f0` |
| `.gitignore` | Data, secrets, Python and tool caches | No Terraform |
| `.env.example` | | Rewritten: `ESIOS_API_TOKEN` and `ENTSOE_API_TOKEN`, empty (test T-22) |
| Version and catalogue tests | Logic | IDs in this project's format (T-16, T-17); the catalogue allows approved rows not yet written |

- **Alternatives**: B, write everything from scratch with `credit-risk-mlops` as reference only; C, copy everything at once and prune later.
- **Why**: a small pull request that can be reviewed line by line, with no dead code (Postgres, AWS, Kaggle), reusing fixes already paid for there.
- **Consequences**: `analysis/f0` is excluded from ruff and mypy: it is kept exactly as it was run. Notebooks under `notebooks/` are linted. Steps 1.2 and 1.3 repeat this review for their pieces.
- **Correction (2026-12-29)**: `notebooks/` was never used: the notebooks are in `analysis/`, beside the evidence of their phase. The empty folder was removed.

<a id="d-018"></a>
## D-018. Data store: Parquet files queried with DuckDB, no server (C-13)

Date: 2026-12-05 · Step: 1.2 · Status: Active

- **Decision**: the system keeps its data (prices, REE forecasts, gas, the system's forecasts and battery plans, each value with the time it became known) in Parquet files in a data folder, queried with DuckDB. There is no database server, so docker compose holds none. How the files are partitioned and written safely (a new file that replaces the old one only at the end) is decided in step 2.1 with the real data.
- **Alternatives**: B, PostgreSQL, as in `credit-risk-mlops`; C, both (Parquet as the truth, PostgreSQL for the panel).
- **Why**: one process writes once a day and everything else reads for analysis; PostgreSQL shines with many concurrent writers, which this project does not have. A server always on would cost about 12 $/month in AWS (smallest RDS instance in eu-north-1, according to Bytebase and Sparecores, July 2026), or would have to be started and stopped every day; with files, the daily flow can run in GitHub Actions or a Lambda with nothing waiting for it. The volume is small: every quarter-hourly price from 2014 to 2026 is about 450,000 rows. In a toy test with 139,000 rows shaped like REE's D+1 demand forecast (1.6 MB), the query "what was known about 5 December at 10:00 on 4 December" took 6 ms and returned 0 hours (the forecast appears at 10:50), and at 11:00 returned 24 hours. SQL stays: DuckDB is queried in SQL.
- **Consequences**: no database constraints or transactions, so uniqueness and idempotent loads are guaranteed by code and by the approved tests T-02 and T-13. DuckDB exchanges tables with polars through Arrow, which needs pyarrow (166 MB in the image). To revisit if the public panel of F8 needs a live database (C-17) or more than one process writes at once. PostgreSQL is left out because of how the store is used, not only because of the volume.

<a id="d-019"></a>
## D-019. Docker image: `python:3.14-slim` in stages, and one compose service

Date: 2026-12-05 · Step: 1.2 · Status: Active

- **Decision**: base image `python:3.14.10-slim-trixie`, pinned by version and digest in its `FROM` line (test T-29), as is uv's image. A builder stage installs the locked dependencies with uv; the runtime stage copies only the environment, runs as the unprivileged user `app` (id 10001) and its command is `electricity-battery` (`version` by default, `check-store`). A test stage runs the unit tests against the installed package with no `src/` (T-30). docker compose has one service, `app`, which runs one job and exits (as the daily flow will), with a named volume on `/app/data` and only `ESIOS_API_TOKEN` and `ENTSOE_API_TOKEN` passed from `.env` (T-28). `make up` builds the image and runs the store check through compose; `make down` removes what compose started and keeps the data volume.
- **Alternatives**: distroless (no shell, minimal surface, but it ships Debian's Python, 3.13.5, checked on 5 December 2026: it would undo D-015); Alpine (smallest, but PyTorch publishes no wheels for its C library, musl: 0 of its 28 files); uv's image with Python (convenient, but leaves uv in the shipped image and is not the official Python image).
- **Why**: the only option with Python 3.14 and PyTorch without compiling or extra tools. The base weighs 180 MB against 817 MB of PyTorch, so it barely changes the size: the image is 2.08 GB (budget 2.5 GB, T-26).
- Reused from `credit-risk-mlops` (commit `78df326`), reviewed line by line: the builder and runtime stages, the optional `extra_ca` build secret for a TLS-inspecting proxy (lesson E-008 there; `DOCKER_BUILD_FLAGS` in the Makefile), the user with a fixed id, the test stage, the whitelist `.dockerignore`, `make build`, `make test-image`, `make up` and `make down`. Not copied: Postgres, dbmate, MLflow, Prefect, Grafana and the second image.
- **Consequences**: building on the cloud machine needs `DOCKER_BUILD_FLAGS="--network host --secret id=extra_ca,src=/root/.ccr/ca-bundle.crt"`. Services that come later (a panel, a tracking server) join compose in their steps.

<a id="d-020"></a>
## D-020. CI: four parallel jobs with a time budget; weekly security scans and Dependabot

Date: 2026-12-05 · Step: 1.3 · Status: Active

- **Decision**: GitHub Actions workflow `ci.yml` on every pull request and every push to `main`, four jobs in parallel, all required by the ruleset of `main`: **quality** (ruff, formatting, mypy, `uv lock --check`), **tests** (unit, repository and pre-commit hooks, with branch coverage), **secrets** (gitleaks over the full git history) and **docker** (the application and test images, the tests that need Docker). Time budget: about 5 minutes per pull request; if the median goes over 8 minutes I review it before going on; every job stops at 15 minutes (test T-34). Workflow `security.yml` every Monday and on pull requests that change what it scans: pip-audit over every locked dependency and Trivy over the image, failing on HIGH or CRITICAL. Dependabot every Monday for uv, Docker and GitHub Actions; minor and patch updates grouped, majors one by one; Python stays on 3.14 (T-35). Actions are pinned by commit hash and images by digest (T-31); every workflow only reads the repository and none uses `pull_request_target` (T-32).
- **Alternatives**: B, one job in sequence (one check, about 6 to 8 minutes, failures one at a time); C, Docker only on `main` or at night (pull requests in about 2 minutes, but a broken image is found after merging).
- **Why**: parallel jobs take as long as the slowest one and show every failure at once, and nothing reaches `main` without the image tested. In `credit-risk-mlops` the integration job grew to 35 and then 45 minutes (E-052, E-083 there), so the budget is set from the first day. Pinning by commit matters: in March 2025 the tags of the action `tj-actions/changed-files` were moved to code that dumped CI secrets into the logs. Cost: zero, GitHub Actions is free with standard runners in public repositories, also after the 2026 price changes.
- Reused from `credit-risk-mlops` (commit `78df326`), reviewed line by line: `ci.yml` (without Postgres, coverage merging, e2e and publishing), `security.yml` (Trivy builds the image instead of pulling it from a registry, since nothing is published yet), `dependabot.yml` and `.trivyignore.yaml`.
- **Consequences**: I set the ruleset of `main` once the CI has run (GitHub only lists checks that have run): pull request required, the four jobs required, branch up to date, no force push or deletion, no bypass, no required approval (a one-person project: GitHub does not let an author approve their own pull request; my merge is the review), as in D-032 of `credit-risk-mlops`.

<a id="d-021"></a>
## D-021. Base image vulnerabilities: wait for the official image, with expiring exceptions

Date: 2026-12-05 · Step: 1.3 · Status: Active

- **Decision**: a vulnerability already fixed in Debian but not yet in the official `python:3.14-slim` image gets an exception in `.trivyignore.yaml` that expires in 2 weeks, and the new image arrives through Dependabot. A vulnerability with no fix in Debian gets an exception that expires in 3 weeks. Every exception states its reason (T-33). pip is removed from the shipped image.
- **Alternatives**: B, `apt-get upgrade` in the Dockerfile (patched the same day, but the image would depend on the day of the build and need Debian's servers; on the cloud machine, the certificate trick for apt as well); C, install only the fixed packages with their version pinned (patched and reproducible, but a manual list that can break future builds when Debian drops old versions).
- **Why**: the image stays reproducible (the same commit always gives the same image) and the short expiry forces a review instead of forgetting the exception. First scan, 5 December 2026, Trivy 0.77.0, HIGH and CRITICAL: 19 distinct findings. 5 were in libraries that the base image's pip carries inside it (msgpack, setuptools, urllib3): pip is not needed to run the system, so it is removed. 11 have no fix in Debian yet (util-linux, sqlite, ncurses, systemd, acl, perl). 3 are fixed in Debian but not yet in the official image: two in OpenSSL (QUIC, which the project's HTTPS downloads do not use) and one in zstd (pyarrow and polars carry their own). Same approach as D-038 of `credit-risk-mlops`.
- **Consequences**: if an exception expires before the official image is fixed, the weekly scan fails and I review the exception again.

<a id="d-022"></a>
## D-022. Format of the decision and error logs: index plus one card per entry, with a status

Date: 2026-12-05 · Step: 1.4 · Status: Active

- **Context**: after F0 and steps 1.1 to 1.3 there are 21 decisions and 9 errors, and `credit-risk-mlops` ended with over 200 decisions. The index had no date or status, so nothing said whether a decision still held: D-004 (decision time) is likely to change after the weekday check of publication times, and its card would keep saying 10:00 with nothing to warn the reader.
- **Decision**: one file per log, `docs/decisions.md` and `docs/errors.md`: an index (ID, date, step, title, status) and one card per entry with a fixed anchor and a line `Date · Step · Status`. Decision cards have Context, Decision, Alternatives, Why and Consequences; error cards have Symptom, Cause, Fix and Prevention, where Prevention is an automatic test or check whenever possible. A decision is never deleted or rewritten: a new decision supersedes it and the old one only changes its status; typos are fixed with a dated correction line. Error cards grow with dated updates. The rules are checked by tests T-36 to T-39.
- **Alternatives**: B, one file per decision in the industry format ADR (Architecture Decision Record, for example `docs/adr/0004-decision-time.md` with the MADR template): the name a technical team knows and each change isolated in its pull request, but some 150 files plus an index to keep, and a search means opening many files. C, one table per log, as F0 started: compact, but cells of 100 words cannot be read, and `credit-risk-mlops` had to drop it in its step 1.4.
- **Why**: one file is easy to search and to read on a phone, the fixed anchors keep links working when a title changes, and the history of changes of mind stays visible, which is what the project wants to show. The same format worked in `credit-risk-mlops` (D-033 and D-034 there). Cost: zero.
- **Consequences**: D-001 to D-021 and E-001 to E-010 were converted with their text unchanged (checked by a script in the pull request of step 1.4); they keep their fields as written, without Context or Consequences where they had none, and the label "How to avoid it" became "Prevention". E-002 and E-003 gained the Prevention they lacked (tests T-10 and T-02), and E-009 its missing row in the index. Links to the old title anchors were updated. With this step, the README stays the short showcase and `docs/technical.md` becomes the manual: the tracking sheet of the playbook and one section per step, updated in every pull request.

<a id="d-023"></a>
## D-023. uv 0.13.12 everywhere, kept in step by a test

Date: 2026-12-05 · Step: 1.3 · Status: Active

- **Context**: Dependabot (D-020) opened its first two pull requests on 5 December 2026: #8 moved the uv image of the Dockerfile from 0.11.32 to 0.13.12, and #9 widened the range of the build backend `uv_build`. uv also lives in `UV_VERSION` of `ci.yml` and `security.yml` and on the local machine, which Dependabot does not touch. Merging #8 as it was would have built the image with uv 0.13 and checked it in the CI with uv 0.11.
- **Decision**: move every place to uv 0.13.12 in one pull request and close #8 and #9: the image (pinned by digest), `UV_VERSION` in both workflows, `uv_build>=0.13,<0.14`, and a new `required-version = ">=0.13.12,<0.14"` in `pyproject.toml`, so a machine with another uv series stops at `make install` with a clear message. Test T-43 checks that the five places agree; a future Dependabot update of the image alone fails it, which is the signal to move every place at once.
- **Alternatives**: B, merge #8 and #9 as they were (two clicks, but the image and the CI on different uv versions); C, stay on 0.11 and tell Dependabot to ignore uv until F2 (no risk today, a bigger jump later).
- **Why**: one tool version in the image, the CI and the machine, so that what is checked is what is built. The jump was checked before deciding: the breaking changes of uv 0.12 and 0.13 do not touch this project (0.13 defaults to Python 3.15, but `.python-version` pins 3.14), and uv 0.13.12 accepted `uv.lock` unchanged; #8 and #9 were green. Cost: zero.
- **Consequences**: `uv.lock` moves to the lock format of uv 0.13 (revision 5), which uv 0.11 does not need to read because `required-version` stops it first. `packaging` joins the dev group (T-43 compares version ranges as pip and uv do; it was already installed through pytest). Each uv update from Dependabot becomes a small pull request of its own.

<a id="d-024"></a>
## D-024. Phase F2 in one pull request per step

Date: 2026-12-06 · Step: 2.1 · Status: Active

- **Context**: the playbook asks to propose at the start of each phase how it splits into pull requests. F2 (data) has five steps: ingestion (2.1), validation (2.2), the store with knowledge time (2.3), leakage-free features (2.4) and the exploratory analysis (2.5).
- **Decision**: one pull request per step, five in all, as in F1. If step 2.1 grows too large it may split in two (common frame with prices, then forecasts and gas). ENTSO-E goes in a pull request of its own, from a new work session, once its token is in the cloud environment (a session only sees the secrets that existed when it started).
- **Alternatives**: B, two large pull requests (2.1 to 2.3, then 2.4 and 2.5); C, one pull request for the whole phase.
- **Why**: each pull request stays small enough to review calmly, and a mistake shows up early instead of at the end of the phase. D-012 already says the system does not wait for ENTSO-E.
- **Consequences**: five reviews in F2. Decision and test numbers follow the order in which pull requests merge (T-36 wants them consecutive), so branches open at the same time agree their numbers before opening a pull request.

<a id="d-025"></a>
## D-025. Raw data: the bytes as received plus a Parquet table rebuilt from them

Date: 2026-12-06 · Step: 2.1 · Status: Active

- **Context**: step 2.1 must keep each source's data "as it arrived, with the time it was obtained" (playbook; guide 4.3). Most sources can be downloaded again, but REE's rolling forecasts (460, 541, 542) are rewritten every hour: a snapshot that is not kept is lost for good. On 6 Dec 2026 one day weighed 2.7 KB in OMIE (0.6 KB compressed), 17.9 KB for ESIOS's price (1.5 KB compressed) and the cumulative MIBGAS file of the year 63 KB.
- **Decision**: two layers. The landing layer keeps every download exactly as received, compressed, one file per request, never modified, with a card beside it (source, URL without the token, download time in UTC, SHA-256 fingerprint of the original bytes, size). Raw Parquet tables are read from those bytes with fixed columns and types, plus the landing file and download time of each row; they can be deleted and rebuilt from the landing layer at any time. The unit is a request, not a day: the backfill asks ESIOS for a year at a time (about one request in three meets the anti-bot page, E-002; day by day it would be about 23,500 requests).
- **Alternatives**: B, only the Parquet table (simpler, but a reader bug means downloading again, and for rolling forecasts the data is gone); C, only the bytes, read on every query (no duplication, but slower, and every part of the system would have to know every source format).
- **Why**: it protects what cannot be downloaded again and lets a reader bug be fixed and re-read without touching the sources, for very little: the whole compressed history is about 20 MB, and hourly rolling snapshots would add about 40 MB a year. It is the usual "bronze" layer of data platforms.
- **Consequences**: a raw table holds what was received, not the truth: identical values downloaded again change nothing (the first download time stays, test T-13), and a revision keeps both versions with their own times; choosing what counted at a given hour is step 2.3. Readers normalise the format only and never fill in values (T-47). Tests T-48 and T-49.

<a id="d-026"></a>
## D-026. Data between work sessions: a copy of the landing files in the project folder

Date: 2026-12-06 · Step: 2.1 · Status: Active

- **Context**: every work session starts on a new, empty machine, and phases F3 and F4 run in other sessions that need the whole history. The data cannot go into the public repository (REE's terms, T-14) nor inside an image. Where the data lives in production is decided later (C-15 in step 5.1, C-16 in step 7.1).
- **Decision**: the landing files are copied to the private project folder in the cloud, which outlives the work sessions (`make data-push` before a session ends, `make data-pull` when one starts, which also rebuilds the raw tables). Copying only adds files: it never replaces or deletes one, and a file is taken only if it matches its fingerprint. The backfill from scratch (`make backfill`) stays available and tested.
- **Alternatives**: A, download everything again in each session (nothing to keep, but 30 to 60 minutes per session, more load on the sources, and the rolling snapshots lost); C, a private GitHub repository for data (visible to GitHub Actions later, but git is not made for growing data and it needs one more credential); D, AWS S3 now (the likely place in F7, but ahead of its money review).
- **Why**: it saves 30 to 60 minutes per session and keeps what exists nowhere else, at zero cost. Because landing files have unique names and never change, two sessions copying at the same time cannot undo each other; for the same reason each download has its own card instead of one shared table, which the last writer would overwrite. Copying 200 small files there took a fraction of a second.
- **Consequences**: the project folder is not visible to GitHub Actions or AWS, so the copy moves when the daily flow gets its home (step 5.1). Forgetting `data-push` loses that session's downloads: it is a fixed step of every session's checklist, and `data-pull` warns about local downloads that are not in the copy. The folder is a network mount, so the tables are never written there, only the landing files. Test T-54.

<a id="d-027"></a>
## D-027. Raw tables: one Parquet file per year, written safely

Date: 2026-12-06 · Step: 2.1 · Status: Active

- **Context**: D-018 chose Parquet with DuckDB and left the layout of the files and the way to write them safely for this step. A Parquet file cannot be appended to or edited (its index of columns is at the end): adding a day means writing the file again.
- **Decision**: one file per table and year of the delivery day (Madrid calendar), `raw/<table>/year=<year>/part.parquet`. Every write goes to a temporary file beside the old one, is flushed to disk and then renamed over it, so a reader sees the old file or the new one, never half of one. A lock lets one load write at a time; a second one fails at once with a clear message, and the system releases the lock if the process dies.
- **Alternatives**: A, one file per table (simplest; same speed, but every daily load rewrites the whole history); C, one file per day (thousands of small files).
- **Why**: measured on 6 Dec 2026 with a table of the real size (quarter-hourly prices 2014 to 2026, 455,520 rows): one file, 2.0 MB, 9 ms for a month's query, 25 ms to rewrite; one per year, 13 files, 2.1 MB, 9 ms, 7 ms to rewrite the current year; one per day, 4,745 files, 14.7 MB, 331 ms. One file per year is as fast as one file and a failed load can only touch the current year; one per day is 35 times slower and 7 times larger.
- **Consequences**: loading a day rewrites only its year; past years are never written again, and loading the same data twice writes nothing. Partitioning by the Madrid day keeps each market day in one file (its first hour is 23:00 UTC of the day before). Tests T-50 and T-51.

<a id="d-028"></a>
## D-028. Validation rules written with pandera

Date: 2026-12-06 · Step: 2.2 · Status: Active

- **Context**: step 2.2 needs rules that find broken data (periods per day, ranges, gaps, duplicates, agreement between sources) and stop the flow, each with its reason and threshold. The playbook left the tool open.
- **Decision**: pandera (0.36, tested on Python 3.14) with polars. Each rule builds a small table of what it checks and a pandera schema; pandera returns the rows that fail, which become the report. Rules that look at a whole day or at two sources are pandera checks on a table built for them.
- **Alternatives**: B, dataframely (built for polars and related tables, younger, about 300 GitHub stars, 28 MB); C, purpose-written code (about 150 lines of polars, no dependency, less of a standard tool); D, Great Expectations (the best known, but no native polars and its own configuration to run).
- **Why**: a standard tool recognised in job offers (about 3,800 stars), first-class polars support, failure cases as a table, and 4 MB.
- **Consequences**: new dependency `pandera[polars]`. Rules live in `src/electricity_battery/quality/rules.py` and are documented in `docs/data_validation.md` (test T-62).

<a id="d-029"></a>
## D-029. Validation: critical rules stop the day, warnings report; a backfill quarantines bad days

Date: 2026-12-06 · Step: 2.2 · Status: Active

- **Context**: a failed rule can stop the flow or only warn. Where to draw the line decides whether the system trades on broken data or stops for harmless oddities.
- **Decision**: two levels. Critical: what can mislead the model without anyone noticing (wrong number of periods, time grid, duplicates, missing values, prices outside the official limits, impossible forecasts or gas prices, a missing day, a damaged original file). Warning: odd but possible (OMIE and ESIOS differ, wind + PV is not their sum, a gas jump of more than 30 % and 5 EUR/MWh, a price or forecast outside the usual range, sun at night, an OMIE revision, a gas day without trades). The daily load stops on a critical finding; a backfill never stops: the series and day go to a quarantine table that step 2.3 leaves out, and the report lists them. Every run writes a report.
- **Alternatives**: B, everything critical (harmless oddities would stop the system until stops are ignored); C, everything a warning (the system could trade on broken data); D, three levels (critical, warning, information: the third changes no action and adds noise).
- **Why**: it stops only what can make the decision wrong, and a bad day in 2016 does not block loading thirteen years of history. Thresholds were set on that history (docs/data_validation.md).
- **Consequences**: the quarantine unit is the series and day, so a bad gas day keeps the electricity of that day. What to do when data is missing at decision time is decided after the review of the decision time (D-004). Tests T-58 to T-61.

<a id="d-030"></a>
## D-030. Gas: MIBGAS's Excel workbook for closed years, the CSV for the current year

Date: 2026-12-06 · Step: 2.2 · Status: Active

- **Context**: step 2.1 read MIBGAS's Excel workbooks up to 2020 and its yearly CSV from 2021. Exploring the data for the rules showed that the 2021 CSV has no price for 1 January to 1 February 2021, while the 2021 workbook has them all, with the reference price (weighted average) that the CSV lacks (E-015). The workbooks of 2021 to 2026 have no empty price.
- **Decision**: a closed year comes from its Excel workbook; the current year (Madrid calendar) from the CSV. A load also reads the file of the week before its first day, so the daily load fetches the workbook of the year just closed during the first week of January. When both exist for a day, the workbook wins.
- **Alternatives**: B, the workbook always, also every day (complete and uniform, but 1.3 MB compressed per daily download, about 460 MB a year of original files against 3 MB for the CSV); C, keep the CSV and patch only January 2021 from its workbook (smallest change, mixes sources for one case, and no reference price for past years).
- **Why**: it fills the gap and gives the history with both prices without inflating the daily files.
- **Consequences**: the current year has no reference price until it closes; it only matters if step 2.4 chooses that price over the closing one. The reader accepts the sheet and column names used over the years ("Trading Data", "Trading Data PVB", "Trading Data PVB&VTP"; "Last Daily Price" became "Last Price" in 2023). Test T-63.

<a id="d-031"></a>
## D-031. Decision time: official plan from 11:00 with REE's forecasts, fallback plan at 10:00

Date: 2026-12-07 · Step: 0.2 · Status: Active

- **Context**: D-004 set the decision at 10:00 Madrid and planned one review if an important REE forecast was published between 10:00 and 11:00. The publication probes of step 0.2 (Saturday 5, Sunday 6 and Monday 7 December 2026) found REE's fixed forecasts for the next day of demand, wind, solar PV and wind + PV (ESIOS 1775, 1777, 1779, 10358) stamped 10:50:20 to 10:50:28 on every day, readable through the API between 10:55 and 11:00, and not revised afterwards. At 10:00 none of them exists. They are the inputs that explain the price best: demand minus wind and solar is what is left for the plants that set the price.
- **Decision**: Supersedes D-004. Two plans are computed on each day D for D+1. The fallback plan is computed at 10:00 without REE's forecasts for D+1 and stored. The official plan starts at 11:00 with them; if any of the four is missing, it retries every 5 minutes, and if one is still missing at 11:30, the fallback plan is the one used. Each day records which plan was used and why. In the backtest, REE's forecasts for D+1 count as known at 11:00 on D, and every other input keeps the rule of D-004: only what was published before the run starts. The times are code constants shared by the backtest and the live flow.
- **Alternatives**: A, keep 10:00 without REE's forecasts (two hours of margin, but it gives up the best predictors); B, a single run at 11:30 (uses everything, but leaves 30 minutes of margin, and a late or skipped scheduled run leaves the day without a plan). Starting at 10:50, when the forecasts are stamped, is ruled out: the stamp is not the time they can be read (at 10:55 only 10358 could be read on the three days), three days are a small sample, and a run takes several minutes because ESIOS's anti-bot layer rejects about one request in three and each retry waits 30 to 60 seconds.
- **Why**: it uses the best information on almost every day without staking the day on a single run with little margin; at least 30 minutes remain before the 12:00 gate closure. The fixed forecasts are not revised after publication, so the backtest can compare both plans honestly and give a figure the project can show: how many euros per day REE's forecasts are worth.
- **Consequences**: two variants of the forecast model (with and without REE's forecasts for D+1) and a daily run with retries and a fallback, whose tests are proposed in the steps that build them. Step 2.3 (knowledge time) takes the times from [docs/data_audit.md](data_audit.md), section 4. When the ENTSO-E token arrives, its record of REE's submissions is used to check at what time the forecasts were really published on past days and how many days would have needed the fallback. The 11:30 shadow plan of D-004 is no longer needed: the 10:00 fallback plan is stored every day, so both plans can be compared in euros live, as D-004 wanted. D-029 left open what to do when data is missing at decision time: this answers it for REE's forecasts; other missing inputs are decided when the daily run is built. Scheduled runs use UTC (10:00 and 11:00 Madrid are 09:00 and 10:00 UTC in winter, 08:00 and 09:00 in summer), and GitHub can delay scheduled runs at busy times such as the start of each hour, so the schedule avoids minute 0.

<a id="d-032"></a>
## D-032. Knowledge time: the publication calendar plus a margin; revisions from the project's own download

Date: 2026-12-07 · Step: 2.3 · Status: Active

- **Context**: the backtest asks "what did I know at 11:00 on day D?" and may only receive values known before that hour; anything else is temporal leakage, and the backtest's euros would be better than the battery could earn. The sources do not say when they published each value (ESIOS's `values_updated_at` is one stamp per yearly request: 8 distinct values in 7 years of forecasts), and the whole history was downloaded on 6 December 2026. The publication probes of step 0.2 measured the hours on 5, 6 and 7 December 2026 ([docs/data_audit.md](data_audit.md), section 4).
- **Decision**: each series gets a fixed hour of the Madrid calendar, the latest hour it was seen plus a margin: REE's forecasts for delivery day X at 11:00 on X - 1 (as D-031 sets; seen 10:55 to 11:04); MIBGAS gas for delivery on X at 09:45 on X (in the file since the evening of X - 1, issued again at 09:33); ESIOS's day-ahead price of X at 14:30 on X - 1 (seen 13:00 to 14:00); OMIE's price of X at 15:30 on X - 1 (seen 14:00 to 15:00). A later, different value (an OMIE version 2, an ESIOS value that changes) counts from the project's own download, never before the calendar hour. In the live flow a value still missing after its hour raises a warning, "calendar too early?", with the minutes of delay.
- **Alternatives**: B, the project's download time for everything (exact from now on, but the history downloaded on 6 December 2026 would be unknown to every past day: no backtest); C, everything about day X known at 23:59 on X - 1 (no leakage possible, but REE's forecasts for X could not be used at 11:00, against D-031); D, ESIOS's `values_updated_at` (one stamp per request, not per value; OMIE and MIBGAS have nothing similar).
- **Why**: it is the only option that allows a backtest from 2019 without leakage and keeps REE's forecasts. The margin costs nothing: no decision is taken between 14:00 and 15:30, and REE's late cases are covered by D-031's retries until 11:30.
- **Consequences**: the hours are code constants (`clean/calendar.py`) shared by the backtest and the live flow, converted through the Madrid time zone so clock-change days get the right UTC hour. Four OMIE days of the history (7 Jan 2020, 28 May 2023, 30 Oct 2025, 27 Nov 2025) only exist as version 2 or 3: their version 1 was never seen, so the corrected price enters with the calendar hour. I chose to keep them, flagged `first_version_not_seen` and counted in each build report, rather than leave gaps in the previous-day features. Only series that the daily run can download enter the clean table: MIBGAS's reference price is only in the Excel workbook of a closed year (D-030), so a model trained on it could not get it live; it stays in the raw table. The hours were measured in December 2026; whether REE published at the same time in earlier years is checked against ENTSO-E's record of submission times when that source is loaded. Tests T-07, T-65, T-67, T-71, T-72.
- **Correction (2026-12-07)**: the last sentence of **Consequences** is wrong. ENTSO-E's API does not give the time each value was submitted: its `createdDateTime` is the time of the response (checked on 7 December 2026 with a French forecast). So REE's hours of earlier years cannot be checked that way; the margin and D-031's retries until 11:30 stay the guard. France's own hours are measured by probes before its data is used. The decision does not change.

<a id="d-033"></a>
## D-033. Clean data: one long table with the time each value became known

Date: 2026-12-07 · Step: 2.3 · Status: Active

- **Context**: the model and the backtest read the clean data, never the original files. Every value has two times: the period it is about (a quarter-hour, an hour or a gas day) and the time it became known (D-032). On top there is one query, "what was known at hour H", which returns only values known by H and, for a revised value, the last version known by H.
- **Decision**: one long table, one row per value and version: series, delivery day, start of the period (UTC), length in minutes, value, known at (UTC), revision number, source, landing file and a flag. For example `omie_price_es | 8 Dec 00:00 | 15 min | 85.30 | known 7 Dec 15:30` and `ree_wind | 8 Dec 00:00 | 60 min | 9,200 MW | known 7 Dec 11:00`. One module (`clean/query.py`) filters it by knowledge time; the backtest and the daily run both call it, at the hour of the plan (10:00 or 11:00 on D), never at the clock's hour. Series and days in quarantine (D-029) are left out.
- **Alternatives**: B, one table per kind of data (prices, forecasts, gas: closer to the original files, but the "at hour H" logic three times, three places where leakage can slip in); C, one wide table with a row per quarter-hour and a column per series (handy for the model, but each column has its own knowledge time and quarter-hours, hours and days get mixed).
- **Why**: the most delicate part of the project, not looking at the future, lives in one place with one leakage test (T-07). ENTSO-E will enter as new series without touching anything.
- **Consequences**: putting the series in columns for the model is step 2.4 (features), and it must go through the query. A test fails if any other module compares knowledge times (T-70). The table holds about 650,000 rows (4 MB) and is rebuilt in about 4 seconds after each load. Tests T-08, T-09, T-11, T-12, T-15, T-66, T-68, T-70.

<a id="d-034"></a>
## D-034. Data version: the newest day plus a fingerprint of the clean table's content

Date: 2026-12-07 · Step: 2.3 · Status: Active

- **Context**: when two models or two backtests are compared, the difference must come from the model, not from data that changed in between (a day loaded again, an OMIE revision, a reader that was fixed). Each report, and later each experiment, needs a short label of the exact data it used.
- **Decision**: `data-`, the newest delivery day in the table and the first 8 hex digits of the SHA-256 of the clean table written as CSV in a fixed order (series, period start, revision), for example `data-2026-12-07-c6a90843`: the day is for people ("data up to 7 December"), the fingerprint tells apart two versions of the same day (a day loaded again, a fixed reader). It is stored in the Parquet file's metadata, in each build report and printed by the commands that read the table.
- **Alternatives**: B, a fingerprint of the original files (catches new downloads but not a change in how they are read, the case that matters most); C, the build date and time (readable, but two builds of the same data get different labels); a sequential number such as `data-v12` (short, but the number depends on how many builds each machine did: the same data could be `data-v3` elsewhere); the fingerprint alone with a readable summary beside it in the reports (the first proposal, `data-c6a9084334e2`, unreadable when shown alone); D, DVC, the usual tool to version data next to git (it needs a separate store for the data, which cannot go in the public repository under REE's terms: S3 on AWS, with setup and possible cost, for a few MB).
- **Why**: it is the only option that answers "is this the same data?": same content, same label on any machine, even rebuilt from scratch; one changed value changes it. Free, in about a second.
- **Consequences**: the label says which data, not which model: two models trained on the same data share it, which shows the comparison is fair. Models are told apart by their training record in step 3.2 (run identifier, model and parameters, git commit and this data label). Test T-69.

<a id="d-035"></a>
## D-035. Feature table: one row per decision day, plan and period of the delivery day

Date: 2026-12-07 · Step: 2.4 · Status: Active

- **Context**: on day D the battery bids for each quarter-hour of D+1 (96 periods, 92 or 100 on clock-change days; hours before 1 October 2025), with two plans (D-031: the fallback at 10:00 and the official one at 11:00, which also has REE's forecasts for D+1). The features must be laid out so that one model forecasts every period and the backtest can replay each plan with what it knew.
- **Decision**: one row per decision day D, plan and period of D+1, with the keys `decision_day`, `plan`, `decision_at`, `delivery_day`, `delivery_start` and `resolution_min`, and every feature of every group as columns (docs/features.md). A model takes the columns of its plan and groups (`columns(plan, groups)`); the fallback never asks for the forecasts of D+1, which are empty in its rows. Lags count from the delivery day (`lag1` = D, `lag2` = D - 1, `lag7` = D - 6) and "the same period" is looked up by Madrid clock time. The target is joined apart, for training and evaluation only.
- **Alternatives**: B, one row per day with 96 price columns and a model with 96 outputs (fits a neural network that sees the whole day, but clock-change days have 92 or 100 periods and the hourly years 24, so the shape changes; and the period of the day, a strong feature, becomes the column position); C, two tables, one per plan (each simpler, but the code that builds them would be written twice, the very thing that lets a backtest and the daily run drift apart).
- **Why**: one row per period gives every model in phase 3 the same shape, from a linear baseline to a network, and clock-change days are just rows more or less. Keeping both plans in one table, built by one function, means the official plan differs from the fallback only by the columns it adds.
- **Consequences**: about 201,000 rows for 2019 to 2026 (both plans), built in about 3 seconds. A model that wants the whole day at once (B) can still pivot this table. Tests T-73 to T-78, T-81, T-83 to T-86.

<a id="d-036"></a>
## D-036. Holidays: national holiday plus the share of peninsular demand on holiday

Date: 2026-12-07 · Step: 2.4 · Status: Active

- **Context**: demand, and so the price, drops on holidays. Spain has national holidays and regional ones: on Maundy Thursday most of the country rests but Catalonia and Valencia work; 23 April is a holiday only in Aragon and Castile and León. A plain yes or no loses that.
- **Decision**: two features of the delivery day: `holiday_national` (a national holiday) and `holiday_share`, the share of the peninsular system's electricity demand that is on holiday, each of the 15 peninsular regions weighed by its 2025 electricity demand as published by REE (REData). The islands, Ceuta and Melilla are left out: they are separate electricity systems and do not bid in the peninsular auction. A national holiday has a share of 1. The dates come from the `holidays` library (MIT licence, version 0.110), which follows the official gazettes.
- **Alternatives**: A, national holidays only (simple, but Maundy Thursday, a holiday for 70 % of demand, would look like a working day); C, one column per region (15 columns that the model would have to learn to weigh, with few examples each). For the weights: population from INE (the first proposal: it measures people, not electricity, and ine.es cannot be reached from the cloud environment), or every region including the islands (they are not in the auction).
- **Why**: one number says how much of the demand that sets the price is resting, which is what moves the price; REE's regional demand adds up to the peninsular total (240.5 against 240.6 TWh in 2025), and its API is already a source of the project.
- **Consequences**: the weights are fixed from 2025 for the whole history: shares move little from year to year (Catalonia 19.2 % in 2023, 18.8 % in 2025). Holidays are set by the gazettes in the autumn of the year before, so they are known in time. The library is a new dependency. Test T-79.

<a id="d-037"></a>
## D-037. The perfect-foresight maximum lives in the package, solved with HiGHS

Date: 2026-12-07 · Step: 2.5 · Status: Active

- **Context**: step 2.5 reports how much the battery could earn with the actual prices of each day (perfect foresight): the 100 % that every forecast is measured against. It is a linear programme per day (battery.md, section 2), and step 4.1 must later reach the same maximum with its optimiser. The question was where that calculation lives.
- **Decision**: a small module of the package, `electricity_battery/battery/perfect.py`, with the programme of battery.md solved by HiGHS through `highspy` (MIT licence, 3 MB): `perfect_foresight(prices, dt)` gives the plan and its euros, `settle` the euros of any plan at given prices, `daily_maximum` one result per delivery day. The notebook of step 2.5 calls it; step 4.1 extends it (forecast prices in, plan out, settled with the actual prices).
- **Alternatives**: B, the calculation inside the notebook with scipy, as in F0 (nothing new in the package, but step 4.1 would write it again and the two could drift apart, with the hand-case test outside the CI); C, the whole optimiser of step 4.1 now (opens its debates, solver, wear and end of day, and delays the exploration).
- **Why**: one implementation, tested in the CI against the hand cases of step 0.3, that step 4.1 builds on. It only brings forward what F0 had already validated with the same solver.
- **Consequences**: the solver of C-07 is HiGHS unless step 4.1 finds a reason to change. About 2 ms per day: the whole history (3,263 days) in 5 s. It gives 209.77 EUR/day from 1 October 2025 to 4 December 2026, the 209.8 that F0 found with other code. Tests T-87 to T-89.

<a id="d-038"></a>
## D-038. Validation and test periods kept; the share of the ceiling compares them

Date: 2026-12-07 · Step: 2.5 · Status: Active

- **Context**: D-013 proposed a validation period from December 2024 to November 2025 and a test period, used once at the end, from December 2025 to November 2026 (exact dates in step 3.1). The exploration of step 2.5, looking only at market facts and no model, found them unlike each other: the perfect-foresight ceiling is 157 EUR/day in validation and 217 in test (297 in its second half, when gas rose from about 40 to 69 EUR/MWh), and validation is hourly for 304 of its 365 days while the test is all quarter-hours ([exploration.md](exploration.md), finding 6).
- **Decision**: keep D-013's periods, chosen before any model was seen. Compare them through the capture rate (euros earned / ceiling, D-005), always reported with the euros and broken down by half year and regime; the quarter-hour days of validation (1 October to 30 November 2025, 61 days) are also reported apart. No model is evaluated on the test period before the end.
- **Alternatives**: B, move both periods into the quarter-hour market (validation October 2025 to March 2026, test April to November 2026: the same market rules, but 6 and 8 months, noisier, and the test chosen after looking at it); C, alternate validation and test month by month in 2025 and 2026 (both see every season, but there is no untouched test at the end, which is the safeguard).
- **Why**: it keeps my rule against choosing with the test data, keeps the periods long (euros are noisy, C-12), and the capture rate makes a cheap year and a dear year comparable.
- **Consequences**: test euros will be higher than validation euros because the market paid more, not because the model improved; reports must say so. Step 3.1 fixes the exact dates and checks whether a model chosen on mostly hourly days loses capture rate on quarter-hour days.

<a id="d-039"></a>
## D-039. Backtest periods by delivery day; the test is locked in the code; a diagnostic run over 2020 to 2024 (C-12, part 1)

Date: 2026-12-07 · Step: 3.1 · Status: Active

- **Context**: a backtest replays the past as if it were live: for each day of a period, a recipe (features, algorithm, tuning, window and retraining frequency) is trained with what was known at the plan's hour on day D (D-031) and forecasts the prices of D + 1, which are then compared with the actual ones. D-013 and D-038 set a validation period (December 2024 to November 2025, to choose) and a test period (December 2025 to November 2026, used once at the end) and left the exact dates to this step. The backtest is not tied to the validation period: it can replay any day with history behind it; what changes is what each score is used for.
- **Decision**: periods are counted by delivery day (the day whose prices are forecast; the decision is taken the day before) and live in one module: diagnostic 1 January 2020 to 30 November 2024 (1,796 days), validation 1 December 2024 to 30 November 2025 (365 days, 304 hourly and 61 quarter-hourly) and test 1 December 2025 to 30 November 2026 (365 days, all quarter-hourly). From 1 December 2026 on, days belong to the live period (F5 and F6), not to a new test. The engine refuses any day of the test period unless it is called with `--final`, which also refuses a working tree with uncommitted changes and appends one line to `docs/test_runs.md` (date, recipe, commit, data version). Diagnostic runs are marked as such: they show how a recipe behaves in other regimes (COVID, the gas crisis, the Iberian exception, atypical days as D-013 asked) and are never used to choose.
- **Alternatives**: A, only the written rule (no work, but a range typed wrong looks at the test unnoticed); B, the lock in the code without the diagnostic run; C, the one chosen; hiding the test rows until the end was discussed and rejected (the live flow needs those same recent prices as features).
- **Why**: the lock makes the code, not memory, keep the safeguard of D-013, and leaves every use of the test in view in a pull request. The diagnostic run answers how the recipe copes with crises at little cost for cheap recipes.
- **Consequences**: each model's test is the next day: a model trained with data up to D is scored on D + 1, which it has never seen. A recipe that needs to tune something does it either outside, with fixed settings compared over the validation period, or inside, each day, with a slice of its own past (for example its last 8 weeks); which one is decided in each model's step. No day before 1 December 2024 is scored with settings chosen on the validation period (that would use its future): diagnostic runs use settings fixed in advance or tuned with each day's own past. The score of the winning recipe on the validation period is optimistic (the choice saw all of it) and is never reported as the result; only the test score is. Tests T-90, T-91, T-97.

<a id="d-040"></a>
## D-040. The training window is part of the recipe: expanding or rolling (C-12, part 2)

Date: 2026-12-07 · Step: 3.1 · Status: Active

- **Context**: the window is the part of the past a recipe trains with on each day. An expanding window has a fixed start and grows every day (from 2019: about 6 years to forecast 15 March 2025, about 7 for 15 March 2026). A rolling window has a fixed length and its start moves (2 years: 15 March 2023 to 14 March 2025, then 15 March 2024 to 14 March 2026). The three candidates of D-013 (from 2019, from 2023, from 2019 with regime flags and weights for recent data) are all expanding. The reference LEAR of the literature is recalibrated daily with rolling windows: the review by Lago et al. (2021) combines windows of 8 weeks, 12 weeks, 3 years and 4 years, and averaging several windows tends to beat picking the best one afterwards; `epftoolbox` uses 1,092 days by default.
- **Decision**: the engine supports both kinds, and the window is part of the recipe: a fixed start date or the last N delivery days. The candidates of D-013 are compared as written for every recipe; a recipe may also carry the rolling windows of its published definition (the LEAR), fixed in its step before any result is seen. No other windows are tried.
- **Alternatives**: A, expanding only (simplest and true to D-013, but the LEAR of the literature could not be reproduced); B, rolling only (adapts by itself and keeps the training cost flat, but replaces D-013's candidates, forgets rare events such as the 2022 crisis and adds the length as one more setting).
- **Why**: it keeps D-013 untouched and allows the genuine LEAR, the serious benchmark the neural network must beat (step 3.3). Limiting the windows to D-013's and the published ones keeps away the temptation to try windows until one wins.
- **Consequences**: the window is chosen with D-013's rule (most euros per day on the validation period; within the noise, the simplest), once euros exist in step 4.3; phase 3 already shows each window's forecast error. Sources: [Lago et al., review and open benchmark](https://arxiv.org/abs/2008.08004), [epftoolbox LEAR](https://epftoolbox.readthedocs.io/en/latest/modules/lear/LEAR.html). Test T-93.

<a id="d-041"></a>
## D-041. Retraining frequency is part of the recipe, on a fixed calendar and within a time budget (C-12, part 3)

Date: 2026-12-07 · Step: 3.1 · Status: Active

- **Context**: retraining fits the model's weights again with new data; between two retrainings the last model keeps forecasting with each day's fresh features (yesterday's prices, REE's forecasts for tomorrow), only its weights are older. Re-tuning (choosing settings such as the depth of the trees with the recipe's inner validation) can be spaced further apart. Retraining every day costs 365 days x 2 plans x 3 windows = 2,190 fits per period: about an hour at 2 s per fit (the order of a LEAR) but days at a few minutes per fit (the order of a network) on the cloud machine's 4 cores (estimates, measured in each model's step).
- **Decision**: each recipe declares its retraining every k days and its re-tuning every m days. Both fall on a fixed calendar (days 0, k, 2k... counted from the first day of the period), so a resumed or repeated run fits on the same days. Cheap recipes retrain every day; expensive ones take the shortest frequency that fits the budget: one validation run (365 days, both plans, one window) takes at most 2 hours on the cloud machine; if it takes longer, the frequency is lowered and the change written down. The live flow uses the same frequency as the backtest.
- **Alternatives**: A, every day for every recipe (most faithful, but days of computing for the network and LightGBM); B, one fixed frequency for all, for example weekly (all compared alike, but it handicaps the LEAR, which the literature retrains daily and is cheap).
- **Why**: it is the first impression of C-12 (the LEAR daily, the rest monthly), but measured instead of assumed, and a fixed calendar keeps runs reproducible.
- **Consequences**: the run record stores k, m and the run time, and warns (without failing) when a validation run passes 2 hours. Tests T-95, T-96.

<a id="d-042"></a>
## D-042. Every backtest run is tracked in MLflow, installed with the package, with its store in DATA_DIR (C-14, part 1)

Date: 2026-12-08 · Step: 3.2 · Status: Active

- **Context**: tracking means keeping, for every run, what defines it (recipe, settings, window, plan, period, data version, commit) next to its scores, so dozens of runs can be compared side by side and any figure traced back to the code and data that made it. The engine of step 3.1 already writes that to a folder per run; what was missing was one place to compare them. C-14 also covers the orchestrator of the daily flow, decided in step 5.1. Measured on 8 Dec 2026: MLflow 3.18 works on Python 3.14; it changes no version of the 127 locked libraries and adds 60 (among them scipy, pandas, scikit-learn and matplotlib); the image grows from 2.17 to 2.96 GB. `mlflow-skinny` (72 MB) cannot write to SQLite without a server, and MLflow's plain-file store is in maintenance mode.
- **Decision**: MLflow is a dependency of the package. Every run of `electricity-battery backtest` is logged in an SQLite store at `DATA_DIR/mlflow/mlflow.db` (artifacts beside it), never in the repository: parameters from the spec, tags (run id, data version, commit, use, leak audit), metrics overall and by segment, and `spec.json`, `summary.json` and `audit.json`. The run folders stay the source of truth: `electricity-battery track` (`make track`) rebuilds the store from them, and logging a run twice keeps one. `make mlflow-ui` shows it in the browser on the machine. The model registry of step 3.7 will use the same store. The image budget of T-26 goes from 2.5 to 3.0 GB (approved on 8 Dec 2026).
- **Alternatives**: B, only a record of the project's own: the run folders plus a command that compares them (nothing new to install, but no interface and no model registry); C, the run folders as truth plus MLflow in a separate dependency group, only on the development machine, outside the image (the recommendation at the time: MLflow to compare and show without a bigger production image). A tracking server in compose was not considered: it needs a service always on, and live it is not free.
- **Why**: I chose A as the most standard practice in the industry and the least complicated: one environment, the same everywhere.
- **Consequences**: pandas reaches the image as a dependency of MLflow; D-016 still holds, and T-111 checks that no module of `src/` imports it. MLflow imports only inside the commands that need it, so the rest of the command line does not pay its load time. pytest lets one SQLAlchemy deprecation warning from MLflow through (E-023). Tests T-109, T-110, T-26.

<a id="d-043"></a>
## D-043. Probabilistic forecasts: seven quantiles, scored with the pinball loss and interval coverage

Date: 2026-12-08 · Step: 3.2 · Status: Active

- **Context**: a quantile q of a forecast is the price that the actual one stays below with probability q (the 0.9 quantile of 120 EUR/MWh means a 90 % chance of a price under 120). The battery needs the spread of possible prices, not only one number, to judge risk (phase 4). The pinball loss scores one quantile: below the actual price it costs q per euro, above it 1 - q per euro, so the value that loses least on average is the true quantile. Coverage checks honesty: the interval from the 0.10 to the 0.90 quantile should hold the actual price 80 % of the time.
- **Decision**: every probabilistic recipe forecasts the same seven levels, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90 and 0.95, held in one constant (`backtest/probabilistic.py`). They are stored per period next to the point forecast; levels that cross, NaN or infinite values stop the run. Each run reports the pinball loss of each level, their mean, and the share of the time that the 50, 80 and 90 % central intervals held the actual price, weighted by minutes like every other score and by segment.
- **Alternatives**: A, the nine deciles 0.1 to 0.9 (cheap and an 80 % interval, but nothing about the tails); C, the 99 percentiles, close to a full distribution, as in the GEFCom2014 competition (finest, but 99 LightGBM models per retraining).
- **Why**: seven levels give the median and the 50, 80 and 90 % intervals at a cost the time budget of D-041 can take (LightGBM fits seven models per retraining); the tails (0.05 and 0.95) are what the risk of the battery depends on.
- **Consequences**: the probabilistic naive baseline (step 3.2) adds to the daily naive the empirical quantiles of its own errors over the last 56 days at the same hour; calibration in earnest is step 3.5. Tests T-104 to T-107.

<a id="d-044"></a>
## D-044. Classical models learn hours; a shared quarter-hour profile of the last 8 weeks gives the quarters back (subject to review)

Date: 2026-12-08 · Step: 3.3 · Status: Active

- **Context**: the day-ahead market has priced quarter-hours since 1 October 2025; before that, every period was an hour. Validation holds 304 hourly days and 61 quarter-hour days, the test only quarter-hour days (D-038). Measured in October and November 2025, the quarters of an hour sit 4.4 EUR/MWh from their hour's mean on average, with ramps at sunrise and sunset (at 18:00: -19, -6, +7 and +18 EUR/MWh); the October shape applied to November cut that within-hour error from 4.0 to 3.4 EUR/MWh.
- **Decision**: LEAR and LightGBM train and forecast hours. On a quarter-hour day, the target of an hour is the mean of its four quarters. The forecast of an hour goes to each of its periods plus a profile common to every model: the mean distance of each quarter from its hour's mean, by hour and quarter, over the last 56 quarter-hour days known on the decision day (at least 14 days, otherwise zero; zero before October 2025), recomputed every day. It moves the seven levels by the same amount, so they do not cross.
- **Alternatives**: A, by hour with equal quarters (each quarter takes its hour's forecast: simple, but loses the ramps inside the hour); C, native quarter-hours (LEAR with 96 models, LightGBM with the quarter as a feature: only about 9 weeks of real quarters, 4 times the time).
- **Why**: years of hourly history stay usable, and the ramps, which are regular, come back with little data.
- **Consequences**: subject to review: eight weeks impose the shape of the last two months, while the shape has a yearly pattern (sunset moves the evening ramp). Review in step 3.4 (the network can learn quarters) and live in F6 once more than a year of quarters exists (a seasonal profile: same weeks of the previous year, or the hour relative to sunset). The profile does not widen the ranges, so coverage on quarter-hour days may be a little low; calibration is step 3.5. The validation results report flat against profile on the 61 quarter-hour days. Tests T-112, T-113.
- **Correction (2026-12-22)**: the profile is fitted with each model, so it is recomputed every day only in LEAR; in LightGBM and the network it is recomputed at their weekly refit (E-096). The results reported were measured that way. That review is D-096.

<a id="d-045"></a>
## D-045. LEAR as published (Lago et al. 2021), with its default window, its ensemble and D-013's windows

Date: 2026-12-08 · Step: 3.3 · Status: Active

- **Context**: LEAR (Lasso Estimated AutoRegressive) is the open benchmark of day-ahead price forecasting: Lago, Marcjasz, De Schutter and Weron, Applied Energy 293 (2021), with its code in `epftoolbox` (Apache License 2.0). That package does not install on Python 3.14 (it pins TensorFlow), so it is written again with scikit-learn, citing the source.
- **Decision**: one LASSO per Madrid hour of day T, fed the 24 prices of T-1, T-2, T-3 and T-7, the 24 values of REE's demand and wind plus solar forecasts for T, T-1 and T-7, and 7 weekday dummies (247 inputs; 199 in the fallback plan, without the forecasts for T). Inputs and price are scaled with the invariant asinh-median transform fitted on the training days; the penalty comes from LARS with Akaike's criterion (with the noise variance of the formula `epftoolbox` used) and a LASSO is refitted with it. Recalibrated daily. Recipes: `lear_1092` (the published default window), `lear_ensemble` (mean of 56, 84, 1,092 and 1,456 days), and D-013's `lear_from_2019` and `lear_from_2023`. Three feature columns were added for it: `price_lag3`, `demand_fc_lag7` and `wind_solar_fc_lag7`.
- **Alternatives**: B, only the columns already in the feature table (no change to F2, but without T-3 and the T-7 forecasts it is no longer the LEAR of the literature); C, LEAR with more inputs (gas, holidays, Portugal: perhaps better, but no longer the published benchmark).
- **Why**: a faithful benchmark is what makes the results comparable with published ones and is the bar the network of step 3.4 has to clear.
- **Consequences**: D-013's weighted candidate does not apply (LARS takes no weights). The 24 hours are fitted in parallel (same results, about three times faster): 1.5 to 6 s per day and plan. Tests T-114 to T-117.

<a id="d-046"></a>
## D-046. LightGBM: seven quantile models over every hour, with the base features and levels put in order when they cross

Date: 2026-12-08 · Step: 3.3 · Status: Active

- **Context**: D-043 asks for seven quantiles. LightGBM fits one quantile per model (quantile loss), learns non-linear effects (sun and wind against demand, the gas price) and is fast on tens of thousands of rows.
- **Decision**: seven models, one per level, each over every hour (one row per day and hour, the hour being one more input), with the base feature groups of step 2.4 (Portugal stays out, as the exploration found it adds nothing) and D-044's profile for the quarters. Separate models can cross: each period's levels are then sorted (rearrangement, Chernozhukov, Fernandez-Val and Galichon, Econometrica 2010) and the run counts the periods that needed it. The point forecast is the median. Recipes for D-013's windows: `lightgbm_from_2019`, `lightgbm_from_2023`, `lightgbm_from_2019_weighted` (weights halving every 365 days).
- **Alternatives**: B, 168 models, one per hour and level, like LEAR (24 times the fits and less data per model); C, one model of the price plus a range from past errors (7 times cheaper, but the same range in every situation).
- **Why**: one model per level over every hour shares what hours have in common, has 24 times more rows per model, and keeps the count of models at seven.
- **Consequences**: LightGBM needs `libgomp1` in the image; seeds and LightGBM's deterministic mode make two fits identical. Tests T-118, T-119.

<a id="d-047"></a>
## D-047. LightGBM is tuned inside the recipe every 91 days on its last 8 weeks, and refitted weekly

Date: 2026-12-08 · Step: 3.3 · Status: Active

- **Context**: the settings of LightGBM (leaves, learning rate, minimum rows per leaf, share of features, L2 penalty, number of trees) change its results. Tuning them on the validation period would score the recipe on data it chose with: optimistic. Refitting every day costs about 3.5 h per validation run, over the 2 h of D-041.
- **Decision**: tuning is part of the recipe (D-041's two levels): every 91 days (13 weeks, a multiple of the weekly refit), 12 settings drawn with a fixed seed from a grid are each trained on the recipe's past without its last 56 days and scored on those 56 days with the mean pinball loss; the number of trees of each level comes from early stopping there (at most 1,000, patience 50). The best settings are stored with the run, and the weekly refits (k = 7) use them on the whole window.
- **Alternatives**: A, fixed settings from the literature (cheap and clean, but may fall short of what the model can do); B, search on the validation period (about 12 full runs, some 12 h, and LightGBM's validation score would be optimistic against LEAR's).
- **Why**: the recipe tunes itself with only its past, as it would live, so validation stays honest; 13 weeks follows that settings change slowly, and a monthly tuning came close to the time limit (about 45 min per plan).
- **Consequences**: the summary of a run lists the settings chosen at each tuning, to show how much they change between tunings. The leak audit uses fixed settings (it checks where the data comes from; tuning only sees the training rows). Test T-120.

<a id="d-048"></a>
## D-048. LEAR's quantiles come from its own out-of-sample errors of the last 56 days (historical simulation)

Date: 2026-12-08 · Step: 3.3 · Status: Active

- **Context**: LEAR forecasts one value per hour. Its errors on its own training days are too small (it has seen them), so their spread would give intervals too narrow.
- **Decision**: each fit also trains a second LEAR, the same recipe, without the last 56 days; it forecasts those 56 days, and the quantiles of those errors at each hour (at least 28 days) are added to the day's forecast. Then D-044's profile.
- **Alternatives**: A, point forecast only (LEAR compared by MAE alone); C, LASSO quantile regression (168 regressions per refit, a range that depends on the situation, hours of computing, and no longer the published LEAR).
- **Why**: out-of-sample errors are what the forecast will meet; it is the probabilistic naive's method applied to LEAR, so the two are comparable.
- **Consequences**: LEAR's time doubles (two fits per day); calibration in earnest is step 3.5. Test T-121.

<a id="d-049"></a>
## D-049. Test coverage: two floors of 90 %, the total with branches and the lines each pull request changes

Date: 2026-12-09 · Step: 3.4 · Status: Active

- **Context**: coverage is the share of the code the tests run. Counting branches is stricter than counting lines: both sides of every `if` must have run. Since step 1.1 `make test` and the CI measured it (with branches), but nothing acted on it: no floor failed the CI and nobody read the figure in the log. On 9 December 2026 the total was 93.0 % (94.7 % of the lines, 84.4 % of the branches) and the lines added by the pull request of step 3.3 were 94 % covered. I want it in every pull request, as in `credit-risk-mlops`.
- **Decision**: two floors, both 90 %, as in `credit-risk-mlops` (there 85 % total and 90 % of the changed lines). The total, branches included (`fail_under` in `pyproject.toml`), fails `make test` and the CI if it drops under 90 %. The lines each pull request changes against `origin/main`, measured by `diff-cover` (`make coverage-new`), must be 90 % covered. Both figures go to the summary of the CI's tests job and to the description of each pull request. Every `# pragma: no cover` gives its reason; interface stubs are excluded by configuration. Parallel work (joblib) runs in the test's own process during the unit tests, so it is measured. Each test suite runs once per pull request: the test image only runs the tests marked `image` (every module imports and one test per compiled or system library), not the whole unit suite again.
- **Alternatives**: A, only the total floor (one line of configuration, but a pull request of a few hundred untested lines barely moves a total over 2,700 statements); the total at 85 % as in `credit-risk-mlops` (here the unit tests alone give 93 %, so 85 % would let eight points go unnoticed); C, an external service such as Codecov (comments and a badge, but a token and write permissions that D-020 rules out). The integration coverage is not merged as in `credit-risk-mlops`, where SQL could only be tested against a real Postgres: here the Docker tests run the code inside containers, measuring them would mean instrumenting the image, and the logic (DuckDB, polars, models) is already tested by the unit tests without mocks.
- **Why**: the total protects what exists; the floor on changed lines makes each change bring its tests even when the total is comfortable. Not 100 %: it pushes towards tests that run lines without checking anything, and the defensive branches are the hardest to reach.
- **Consequences**: `diff-cover` joins the development tools; the tests job already checks out the whole history (T-38). Measuring the parallel work in the test's process found a warning that had been lost in the worker processes (E-035). Running the unit tests twice per pull request (in the tests job and in the image) is gone: the image runs about 12 s of tests instead of all of them, the same lesson as D-174 and E-070 of `credit-risk-mlops`. Lowering either floor requires my explicit approval. Tests T-125 to T-129 and T-30 (changed).

<a id="d-050"></a>
## D-050. The neural network is a multi-output MLP written by hand in PyTorch, with quantiles that cannot cross (C-10)

Date: 2026-12-09 · Step: 3.4 · Status: Active

- **Context**: step 3.4 adds a PyTorch model that competes with LEAR and LightGBM in the same backtest, periods and Diebold-Mariano comparison. PyTorch (CPU build) is in the package since step 1.1, so the image does not change. A prototype (two layers of 256, early stopping on the last 8 weeks) trained in 2 to 9 s on the machine's 4 cores; one fit for the whole validation year, official plan, LEAR's inputs, gave an hourly MAE of 13.1 to 14.6 EUR/MWh depending on the seed (12.9 for the mean of three seeds).
- **Decision**: a dense network (multilayer perceptron) that takes one vector per day and gives the 24 hourly prices of the next day with their seven quantiles at once (24 × 7 outputs), written with PyTorch's building blocks (`nn.Linear`, `nn.ReLU`, `nn.Dropout`, `AdamW`) and a training loop of its own, without a high-level library. The quantiles cannot cross by construction: the network gives the median of each hour and, separately, six distances made positive by `softplus`, added cumulatively outwards from the median. The loss is the mean pinball loss of D-043. Inputs and prices are scaled as in LEAR (asinh of the value standardised by median and MAD); asinh is monotone, so quantiles survive the inverse. Quarters come back with D-044's profile.
- **Alternatives**: B, modern time-series architectures (N-HiTS, TFT) through `neuralforecast`, which does not install on Python 3.14 (it needs `ray`, with wheels up to 3.13 only): going back from D-015 or writing N-HiTS by hand; C, A plus a temporal network written by hand (a convolution over the last week's hours), about two more days of work for a network that sees almost the same information. PyTorch Lightning installs, but hides the loop, the early stopping and the seeds, which are what this step is meant to show.
- **Why**: it is the probabilistic version of the reference network of Lago et al. (2021), the DNN of `epftoolbox`; every line can be explained; it trains in seconds on a CPU and fits the 2 h budget of D-041.
- **Consequences**: the training loop is the project's code, so its tests include the pinball loss computed by hand and overfitting a small batch (T-131, T-133). Recipes in step 3.4 are named `mlp_*`. Tests T-130 to T-138.

<a id="d-051"></a>
## D-051. Two network recipes: LEAR's inputs and LEAR's inputs extended with what LightGBM sees

Date: 2026-12-09 · Step: 3.4 · Status: Active

- **Context**: if the network wins or loses, the reason matters: whether it is because it is non-linear or because of what it sees. The rough prototype gave 13.9 EUR/MWh with extended inputs against 12.9 with LEAR's, but with a single fit for the whole year, where gas changing level hurts a network that relies on it more.
- **Decision**: two recipes, both with an expanding window from 2019 and chosen on validation results, as the windows of D-040. `mlp_lear_inputs_from_2019` uses LEAR's 247 inputs (199 in the 10:00 fallback plan): the 24 hourly prices of D-1, D-2, D-3 and D-7, REE's forecasts of demand and of wind plus solar for the delivery day, D-1 and D-7, and the weekday. `mlp_extended_from_2019` adds the gas price and its 7-day change, the national holiday and the holiday share of demand, the regime flags (Iberian exception, quarter-hour market), the month as sine and cosine and, in the official plan, the wind and solar forecasts apart (24 hours each): 303 inputs (207 in the fallback plan).
- **Alternatives**: A, LEAR's inputs only (clean comparison with LEAR, but without gas, which moves the price level most, as step 2.5 showed); B, the extended inputs only (the same information as LightGBM, more risk of overfitting with about 2,000 days of history).
- **Why**: the two recipes separate what the network adds from what the information adds, at the cost of one more run per plan.
- **Consequences**: twice the running time. Comparing LEAR with LightGBM on different inputs is fair as a comparison of recipes (same data, days and knowledge at decision time), not of algorithms. To separate the algorithm from the information, step 3.4 also runs an ablation, `lightgbm_from_2023_lear_information`: LightGBM with LEAR's information only (prices of D-1, D-2, D-3 and D-7, demand and wind plus solar with their lags, weekday) plus the hour. Tests T-130 and T-140.

<a id="d-052"></a>
## D-052. The network is trained with early stopping and a refit, five seeds averaged, tuned every 91 days and refitted weekly

Date: 2026-12-09 · Step: 3.4 · Status: Active

- **Context**: a seed fixes the initial weights and the order of the batches; the same network gave 13.1 or 14.6 EUR/MWh depending on it. An epoch is one pass over the training days. Early stopping holds out the last 8 weeks of each day's past (as in D-047) and watches their error after each epoch.
- **Decision**: each fit, for each of five seeds (2026 to 2030), trains on the window without its last 56 days, picks the epoch with the lowest pinball loss on those 56 days (the first one on ties; patience 30, at most 400 epochs), then trains again on the whole window for that number of epochs, so the most recent weeks are learnt. The forecast is the level-by-level mean of the five networks (mean of ordered levels stays ordered); each seed's median is also stored and the summary reports each seed's MAE and their spread. Every 91 days, inside the recipe, twelve candidate settings drawn with a fixed seed (2 or 3 layers; 128, 256 or 512 units; dropout 0.1, 0.2 or 0.3; learning rate 3e-4, 1e-3 or 3e-3; weight decay 0, 1e-4 or 1e-3) are scored by the mean pinball loss on the last 56 days, one seed each, and the best is kept until the next tuning. Refit weekly (k = 7). AdamW, batches of 64 days.
- **Alternatives**: A, one seed, fixed settings, the network as it leaves early stopping (cheapest, about 10 min per plan, but the variance between seeds is neither controlled nor measured and the last 8 weeks are never learnt); B, as C with fixed settings, which would have to be chosen by hand. Daily refits would take about 3 h per plan and recipe, over the 2 h budget of D-041.
- **Why**: the same conditions as LightGBM (tuned inside the recipe, D-047), the variance between seeds controlled and measured, and the validation period stays clean.
- **Consequences**: the tuning tends to pick large networks (three layers of 512 with a low learning rate), so a refit of five seeds takes 45 to 90 s instead of the 30 s measured with the prototype; a run takes about 2 h per plan and recipe (E-038). Two runs side by side with 2 threads each use the 4-core machine better than one with 4 threads (107 s per refit each against 89 s alone). Tests T-134 to T-137.

<a id="d-053"></a>
## D-053. Combinations: the simple mean of the best recipe of each family, the classical models with and without the network

Date: 2026-12-09 · Step: 3.4 · Status: Active

- **Context**: combining means averaging the forecasts of several models; it helps when they err on different days. Lago et al. (2021) found the mean of LEAR and their network beat both. The error of a mean is never larger than the mean of the errors (convexity of the absolute value), but it beats the best model only if the models err differently. It is not choosing a model per hour by how well it did that day: at decision time the price is unknown, so that would use the future.
- **Decision**: two combination recipes, read from the saved daily forecasts of their members (each made only with what was known that day, so the mean does not see the future either), level by level and period by period, with equal weights: `combination_classics` (the best LEAR and the best LightGBM of each plan on validation MAE) and `combination_with_mlp` (the same two plus the best network). A period missing in any member is missing in the combination. Members must share plan, period, days and data version, and have passed their audits. The network adds something if `combination_with_mlp` beats `combination_classics` by Diebold-Mariano (corrected in E-037).
- **Alternatives**: A, no combination in step 3.4 (the network's result would stay at win or lose, without knowing whether it adds anything when it loses); C, weights by recent accuracy (each model's pinball loss over the last 8 weeks, recomputed daily), which adapts but adds choices and risks chasing noise.
- **Why**: nothing to fit, so nothing to overfit; equal weights are hard to beat in the literature (the forecast combination puzzle); it answers what the network adds with an honest figure.
- **Consequences**: picking the members on validation MAE makes the combinations' validation figures slightly optimistic, as for any winner chosen there (D-039); only the test, once, will tell. Weighted combinations can wait for step 3.5. `electricity-battery combine` and `make combine`. Test T-139.

<a id="d-054"></a>
## D-054. Calibration: conformal recalibration of each central interval from the scores of the last days, as a step after the run

Date: 2026-12-09 · Step: 3.5 · Status: Active

- **Context**: a central interval of 80 % (P10 to P90) is honest if the actual price falls inside it 80 % of the time. On validation (official plan, periods unweighted) the 80 % interval held 67 % of the time for LightGBM, 74 % for LEAR, 78 % for the network and 81 % for the mean of the three; LightGBM held 62 % in the solar hours and 52 % on days with a price at or below 0, and every model fell short in June. The battery of phase 4 sizes its risk with these ranges, so ranges that are too narrow make it trust its forecast too much.
- **Decision**: conformalised quantile regression (Romano, Patterson and Candès, NeurIPS 2019) on a rolling window: for each delivery day and each central interval (5-95, 10-90, 25-75), the score of every period of the days before is how far the actual price fell outside the interval (negative inside), `max(low - price, price - high)`; the interval of the day is widened (or narrowed) by the score that its share of the past time does not exceed, with the finite-sample correction (the smallest score whose cumulative weight reaches the level times W + 1, W the weight of the window in hours; a quarter weighs 1/4, so every day weighs the same). One amount per day and interval, the same in every period; the median is not touched, so the MAE does not change. The window is a parameter, 56 or 182 calendar days, both measured (my reservation in D-055); a day is calibrated when its window holds at least 28 days, so the first 28 days of a run are kept as they were and reported apart. Each past price is the version known at the decision time of the day (D-032). It runs after the backtest, on the saved forecasts, like a combination (`electricity-battery calibrate`, `make calibrate`), writing a run of its own named `<recipe>_calibrated_w<window>`; a combination is calibrated after combining. A level that crosses after the shift is put back in order and counted.
- **Alternatives**: A, keep the ranges as the models give them (LightGBM would stay at 67 %); B, calibrate each model inside its recipe (each family its own way, and a change to one means rerunning hours of backtests); D, one amount per hour of the day (tried: no better than one for the whole day, and noisier with 56 values per hour).
- **Why**: on validation, days 29 to 365, every recipe ends within 2 points of 50, 80 and 90 %, with either window (LightGBM's 80 % interval: 66.7 % to 80.2 %; its pinball loss 3.48 to 3.41); it needs no refit and no tuning, runs in half a minute per run, and its guarantee (coverage at least the nominal size when the days are exchangeable) is a known result rather than an ad hoc fit.
- **Consequences**: the guarantee is on average over the window, not by segment: June and the solar hours can still fall short, so the coverage by segment is reported (test T-153). Prices drift, days are not exchangeable, and a 56-day window lags a change of regime by weeks (T-143 checks that it does catch up). The done-when of the playbook's step 3.5 becomes: on the official plan, each interval within 3 points of its size on the calibrated days (approved on 9 December 2026). Tests T-143 to T-147, T-153 and T-155.

<a id="d-055"></a>
## D-055. Scenarios of whole days: an empirical copula of the ranked PIT vectors of the last days (window subject to review)

Date: 2026-12-09 · Step: 3.5 · Status: Active

- **Context**: the battery decides when to charge and discharge over the whole day, so it needs whole days (scenarios), not one range per period: if the evening peak comes out higher than its median, the next hour usually does too. On validation the errors of two consecutive hours have a correlation of 0.81, and of any two hours of a day 0.34 on average. Drawing each hour on its own (independent scenarios) loses that; drawing every hour at the same level of its range (comonotone scenarios) overdoes it.
- **Decision**: an empirical copula (in the spirit of the Schaake shuffle, Clark et al., J. Hydrometeorology 2004): for each past day of the window, its PIT vector says where the actual price fell inside that day's calibrated quantiles, period by period (0.10 at the P10, 0.30 between the P25 and the median); within each period the pool's values are replaced by their ranks spread evenly in (0, 1), so the scenarios take how the past days moved together but not whether they came out high or low (E-043); 100 scenarios draw past days with replacement, each mapped onto tomorrow's calibrated quantiles. The quantile curve is linear between levels and goes on in a straight line beyond the P5 and the P95 to 1.5 times the last gap at 0 and 1, where it stops. Days are matched by local clock time (an hourly past day gives its hour's value to four quarters; the missing 02:00 of a spring day takes 01:00's). The seed is made from a base seed and the date, so one day can be drawn again alone. Same window as D-054 (56 or 182 days); scenarios start on the 29th day. Scored with the energy score and the variogram score (p = 0.5) against independent, comonotone and error-day scenarios.
- **Alternatives**: A, independent scenarios (no link between hours: energy 53.06 and variogram 849 on the hourly days of the prototype); B, comonotone scenarios (energy 54.22, variogram 607); D, whole past days of errors added to tomorrow's median (energy 53.04, variogram 654), which keep their shape but not tomorrow's calibrated ranges; E, a Gaussian copula (a correlation matrix to estimate, 276 numbers for 24 hours and 4,560 for 96 quarters).
- **Why**: the best of the four on the prototype (energy 51.83, variogram 628), nothing to fit, and its correlation between hours stays within 0.04 of the history's (independent 0.33, comonotone 0.59).
- **Consequences**: My reservation (9 December 2026): a window of 8 weeks is arbitrary and some patterns are yearly (summer). The window is therefore a parameter and both 56 and 182 days are run and compared (T-155); on the summer of 2025 the scores of windows of 28, 56, 112 and 182 days were close (energy 48.5 to 49.6). Drawing on the same weeks of earlier years needs forecasts for 2020 to 2024 (diagnostic runs) and is left for phase 6; the same reservation applies to D-044's 8-week quarter profile. A spike beyond the end of the tails cannot appear in a scenario (a known limit). The energy score hardly tells good from bad links between 96 quarters (on quarter-hour days the copula and independent scenarios tie); the variogram score and the correlation check of T-154 do. Tests T-148 to T-152, T-154 and T-155.

<a id="d-056"></a>
## D-056. Model tests by segment: beat the naive forecasts, at most 10 % worse than the best single model, an honest 80 % interval, in 14 segments

Date: 2026-12-09 · Step: 3.6 · Status: Active

- **Context**: the playbook's step 3.6 asks for model tests (automatic checks that a model is acceptable, run on its forecasts like unit tests on code): the model must beat the baselines by more than noise and must not get worse in key segments, because a good yearly mean can hide a broken part. Measured on validation (official plan), the calibrated mean of the three models beats the naive forecast in every segment (p < 0.001), but against LightGBM alone its MAE is 2 to 5 % worse in the segments with much solar (summer 10.44 against 9.91, +5.4 %; weekends; days with prices at or below 0; solar hours; quarter-hour days), and on the pinball loss it wins everywhere but in summer.
- **Decision**: 14 segments: every day; the four seasons (December counted in the winter that follows); working days against weekends and national holidays; days with a price at or below 0; spike days (the 10 % of days with the highest daily maximum of the period scored, relative so it holds in any period); night (00 to 06 h), solar hours (10 to 17 h) and evening (18 to 22 h), Madrid time; hourly against quarter-hour days. In each, the candidate (1) beats the naive daily forecast on the MAE and the naive quantiles on the pinball loss by Diebold-Mariano at 5 %; (2) is at most 10 % worse on the MAE and on the pinball loss than the best of the single models, which are fixed beforehand (the calibrated runs of the best recipe of each family; choosing the reference segment by segment among every recipe would favour the reference); between 5 and 10 % it only warns; (3) holds the actual price inside its 80 % interval between 70 and 90 % of the time. A segment with fewer than 30 days is reported but does not decide. Scored on the calibrated days (the 29th day on, D-054). `electricity-battery model-check` (`make model-check`) prints the result and exits with 1 if a deciding segment fails.
- **Alternatives**: A, only against the naive forecast (simple but lax: almost any decent model passes, and it would not catch a model good on average and poor in the solar hours); C, "not worse" by Diebold-Mariano against the best single model in every segment (no thresholds to choose, but the candidate would fail in four segments although it wins over the year and on the pinball loss: a combination is by construction never the best everywhere).
- **Why**: it tells "good on average but broken in a part" and "ranges that lie" apart without punishing a combination for being slightly worse than LightGBM at noon. The deliberately bad models of the playbook's check fail it: the naive forecast, LightGBM without calibration (its 80 % interval holds 61 % in the solar hours) and the candidate with the naive forecast in its solar hours.
- **Consequences**: the 10 % and the 70 to 90 % are thresholds I chose against the measured noise (a segment's MAE ratio moves by a few points between windows). The candidate passes in both plans and windows with one warning (summer, +5.4 % on the MAE against LightGBM, official plan). Tests T-156 to T-158.

<a id="d-057"></a>
## D-057. Behaviour tests: solar, wind and demand in the right direction every day; gas on average; holidays on the real days

Date: 2026-12-09 · Step: 3.6 · Status: Active

- **Context**: a behaviour test moves one input on purpose and checks that the forecast moves where the market's physics says: if REE forecasts 20 % more solar for tomorrow, the forecast price at noon must go down. It does not measure accuracy but whether the model learnt something sensible, and catches a model that is right by chance. Measured with the three members of the official combination fitted again as in their runs, on 8 working days of validation (2 per season, drawn with a seed; the prototype's figures, which weighted the quarter-hour days four times, were close): solar +20 % moves the mean of the three by -8.76 EUR/MWh in the solar hours (0 days of 8 the wrong way), wind +20 % by -6.25 (0), demand +5 % by +4.58 (0), gas +20 % by +0.77 (2 of 8 the wrong way), and in the prototype switching the holiday flag on alone moved it by -0.42 (4 of 8 the wrong way). Only LightGBM sees the gas and the holiday flag; the network with extended inputs, which sees both, moved -3.93 with the flag (0 of 8 wrong) and +0.59 with the gas (1 of 8).
- **Decision**: official plan only (the fallback plan has no REE forecast for the day to move). Each change keeps the row coherent: solar or wind times 1.2 with REE's own wind plus PV series up by the same megawatts and the residual demand (demand - wind - solar) with its daily mean and maximum computed again; demand times 1.05 with the residual again; gas times 1.2 alone. Solar (mean change of the solar hours), wind and demand (mean of the day) must go the right way on every one of the 8 days, for every member and for the mean. The gas must raise the mean forecast on average and on at least 5 of the 8 days. Holidays are tested on the real weekday national holidays of the period: the candidate's MAE there must be below that of the naive daily and naive mixed forecasts, which treat them as working days.
- **Alternatives**: A, strict on everything, the gas and the holiday flag every day as well (the candidate fails today, and a holiday flag without the lower demand that comes with a real holiday is not a possible day); C, only the playbook's two (solar at noon and "a holiday looks like a Sunday"), which does not watch wind and demand, the inputs that move the price most outside the solar hours.
- **Why**: each test measures something physical and possible; strict where the physics leaves no doubt, honest where the model does not see the input.
- **Consequences**: a finding, not a hidden failure: the gas does not raise LightGBM's forecast on every day. Trees learn steps, not slopes, and with a gas price outside what they saw they can go either way; the gas moved little in the last year, so the effect is hard to separate. LightGBM's monotone constraints (forcing the price never to fall when the gas rises) are a future option; they change the model and need the backtest again. Validation has 7 weekday national holidays (6 and 25 December 2024, 1 and 6 January, Good Friday 18 April, 1 May and 15 August 2025), 5 of them on the calibrated days, where the candidate's MAE is 12.75 against 25.71 for the naive daily forecast and 38.84 for the naive mixed one: too few days for statistics, the test checks the direction (E-047 corrects what was said before the decision). Tests T-159 to T-161 (about 16 minutes on the real data, mostly fitting the network again).

<a id="d-058"></a>
## D-058. Explanations: TreeSHAP for LightGBM, integrated gradients by hand for the network and LEAR, their mean for the combination, permutation importance

Date: 2026-12-09 · Step: 3.6 · Status: Active

- **Context**: to explain a forecast is to share its value out among the inputs: "on an average day the model expects 72 EUR/MWh; this Tuesday at 21:00 it forecasts 131; of the 59 more, so much comes from the residual demand, so much from yesterday's prices". It answers the playbook's interview question ("why did the model forecast a high price on Tuesday at 21:00?") locally (one forecast) and globally (which inputs matter). The candidate is the mean of three models of different kinds.
- **Decision**: each model with the method that suits it, with no new dependency. LightGBM: TreeSHAP, LightGBM's own (`pred_contrib=True`), exact on trees; the base is the trees' expected value over the training rows. The network and LEAR: integrated gradients written by hand in PyTorch: the path from a reference input (the mean input of the training days, so nothing after the decision is used) to the actual one is cut into 64 steps, and the mean gradient of the forecast in EUR/MWh (the asinh scaling undone inside) times each input's distance from the reference is its share; the shares add up to the forecast minus the reference's within 1 %, and on a linear model they are exactly coefficient times distance. The combination: the mean of the three explanations, family by family. The shares are added up in seven families (past prices, demand, wind and solar, residual demand, gas, calendar, regime); every input belongs to exactly one. Globally, permutation importance: a family's values are shuffled between days (each period keeps its hour and quarter, days only within their resolution), and the MAE grows by as much as the models relied on it; the mean of 5 seeded shuffles on 8 sample weeks.
- **Alternatives**: B, the `shap` library for everything (wheels exist for Python 3.14): one name and ready-made plots, but a new dependency, and for LEAR (with its asinh) and the network it would need approximate and slow explainers (KernelSHAP) or a PyTorch explainer that lags behind PyTorch's versions; C, only global importance for every model plus SHAP for LightGBM: the least work, but it cannot explain one forecast of the candidate, the question asked.
- **Why**: it explains the model that would be used, each share adds up, there is nothing to install, and the network's explanation is PyTorch by hand.
- **Consequences**: three methods with the same additive property but different theory: TreeSHAP's base is an expected value, integrated gradients' base is the forecast of a mean input. Families overlap in meaning: LightGBM sees the residual demand, LEAR and the network see wind plus solar and demand, so the same fact (little wind and sun) lands in "residual demand" for one and "wind and solar" for the others; the explanation of the mean shows both. On quarter-hour days the quarter profile (D-044) adds a fixed shift that no input explains. Permutation leaves the weekday dummies of LEAR and the network as they are (they come from the date). Tests T-162 to T-167.

<a id="d-059"></a>
## D-059. Docker image: the locked dependencies in a layer of their own, the project as a wheel in a small layer on top

Date: 2026-12-09 · Step: 3.7 · Status: Active

- **Context**: D-020 set a goal of 5 minutes for the CI and a review above 8. The Docker job of the pull request of step 3.6 took 9 min 41 s, and 15 of the last 17 successful runs took more than 7 minutes (up to 14 min 1 s). The cause: the builder installed the project into the same environment as its dependencies, and the final stages copied that whole environment (about 2 GB, mostly PyTorch) as one layer. Any change in `src/` made a new 2 GB layer in both images, which BuildKit then copied, exported to Docker (86 s per image) and wrote to the GitHub cache (about 45 s per image). The one recent run that changed only documentation (8 Dec 2026, 10:12 UTC) took 3 min 52 s.
- **Decision**: the `deps` stage installs only the locked dependencies (`uv sync --no-install-project`, with `pyproject.toml` and `uv.lock` mounted, nothing copied from the build context), and `deps-test` adds the dev group the same way. A `wheel` stage builds the project's wheel from `src/`. The `runtime` and `test` stages copy `/opt/venv` from `deps` or `deps-test`, a layer that changes only with the lock file, and then install the wheel with `uv pip install --no-deps`, with uv and the wheel mounted for that one instruction and never stored in the image.
- **Alternatives**: B, build the test image only on `main` (about 3 minutes less, but the Docker tests would run only after a merge, so a broken image would be found too late); C, raise the review threshold to 12 minutes and change nothing (no cost, but every pull request keeps waiting about 9 minutes, and the trend was rising).
- **Why**: I chose A: it removes the measured cause without dropping any test, and the shipped image keeps the same content.
- **Consequences**: one more stage and a mounted install in the Dockerfile. The 2 GB layer is rebuilt only when `pyproject.toml` or `uv.lock` change (a new or updated library), as before. The images cannot be built on the cloud machine while its network blocks the Debian mirror (E-048); the CI is where it is measured. Tests T-169, T-170.

<a id="d-060"></a>
## D-060. A registered version is the trained forecaster of one plan: its three fitted members, its signature and its calibration and scenario recipe

Date: 2026-12-09 · Step: 3.7 · Status: Active

- **Context**: step 3.7 asks for a model registry: a store that keeps every trained model with a number (its version), what it was trained on, and a label (an alias, such as "champion") that says which one is in use, so that a forecast can always be traced to the exact model that made it and an earlier model can be put back. The candidate is not one model but the mean of three (LEAR, LightGBM and the network, D-053), calibrated and turned into scenarios from the history of its own forecasts (D-054, D-055). MLflow, already used for tracking (D-042), has a registry with versions, aliases and signatures (the columns and types a model reads).
- **Decision**: a version is the trained forecaster of one plan on one decision day: the three fitted members (each with the day it was fitted and the day it was tuned), the signature (the identity columns plus the plan's features, checked before every forecast: a missing column or a column of another type is refused, naming them all) and the recipe of the calibration and the scenarios (window 56 days, 100 scenarios, seed 2026). The state of the calibration is not stored: it comes from the history of the forecasts (D-054). Two registered models, `price-forecast-official` and `price-forecast-fallback`, each version tagged with its plan, recipe, decision day, model format, member dates, data version, commit, package version and size. It is an MLflow pyfunc model (the pickled forecaster plus `signature.json`) in the same store as the tracking (a SQLite file and an artifact folder in the data folder, or the server `MLFLOW_TRACKING_URI` names). Loaded by alias or by number only, never "the latest" (T-178). `electricity-battery registry` registers, loads, promotes, rolls back and cleans up.
- **Alternatives**: B, register the recipe (what to train), and train at the moment of forecasting: nothing large to store, but the forecast of a day could not be traced to fixed weights, and a refit at 11:00 would put a network training (about 2 minutes) in the path of the decision; C, register each member on its own (three models per plan): finer, but a combination of three versions that were never tested together could be promoted, and the signature and calibration belong to the forecaster, not to a member.
- **Why**: I chose A: what is promoted is exactly what was tested, one number per forecast to trace, and the fallback plan is a separate model because it reads other columns (7 fewer).
- **Consequences**: a version weighs about 22 MB in the official plan (network 14.8, LightGBM 7.1, LEAR 0.2; the fallback's network is smaller, 7.6 MB in all), measured on real versions (E-049 corrects the "few MB" said before measuring). With LEAR refitted every day there is a version per day and plan (E-050), so the clean-up of D-061 is by age. Pickled models must be read by the same code that wrote them, so each version records a model format and code that reads another refuses it (T-179). Tests T-171, T-172, T-178 to T-182.

<a id="d-061"></a>
## D-061. Promotion fully automatic by rules in the code: technical gates for a new version, shadow evidence for a new recipe; rollback by hand; 30 days kept

Date: 2026-12-10 · Step: 3.7 · Status: Active

- **Context**: The project must run on its own once it is finished, without requiring my time. Two kinds of new model appear. (1) The same recipe refitted with newer data: LEAR every day, LightGBM and the network every week (D-047). On validation a fresh model wins by more than noise: LightGBM refitted weekly has an MAE of 11.69 against 13.05 refitted every 91 days and 13.39 never refitted; LEAR 13.65 refitted daily, 14.03 weekly, 18.22 every 91 days and 17.26 never (Diebold-Mariano p < 0.0001 for each, [backtest.md](backtest.md#refit-policies)). Comparing such a version with the champion on live days would take too long: with the measured noise (weekly MAE of the candidate from 4.6 to 19.5, standard deviation 3.6), detecting a gain of 1 EUR/MWh with 80 % power at 5 % takes 54 to 182 days, 0.5 EUR/MWh about 200 days. (2) A different recipe (new features, another member, another model format): its value is not known in advance.
- **Decision**: everything automatic, with the rules in `registry/rules.py`. A new version of the champion's recipe and model format is promoted if it passes four gates: it loads by its number; its signature is the champion's; it forecasts the next day with no missing values and with its levels in order; its forecast is on average at most 25 EUR/MWh from the champion's. If one fails, the champion stays and the version is recorded as kept with the reason (an alert). A version of another recipe or model format becomes the `challenger` and is promoted on its own when (1) it beats the champion's recipe in the backtest on days not used to choose it (Diebold-Mariano p < 0.05), (2) it passes the model tests of D-056, and (3) it has run in shadow at least 56 days with an MAE at most 10 % above the champion's on the same days. A degradation found by the monitoring of phase F6 raises an alert and does not roll back on its own. By hand, `registry rollback` puts back the previous champion and freezes the plan (new versions are registered but not promoted) until `registry unfreeze`. Every move records who, when, from which version, to which and why. The clean-up removes versions older than 30 days, except the champion, the challenger and the versions a rollback could go back to (about 0.7 GB for the official plan and 0.25 GB for the fallback plan, measured sizes).
- **Alternatives**: A, every promotion by hand (I approve each version: one a day per plan, the opposite of the goal); C, mixed: automatic for the same recipe, my approval for a new recipe (safer for a change of recipe, but it needs me after the project ends); D, an automatic rollback on degradation (it could flip between versions on noise: a bad week is common, the weekly MAE moves by 3.6 EUR/MWh).
- **Why**: I chose B (the safe automatic variant): the measured gain of a fresh model makes waiting costly, the gates catch a broken version (not loading, other columns, missing values, crossed levels, a jump far from yesterday), and a new recipe has to prove itself on days it never saw before it forecasts.
- **Consequences**: the gates do not check that a new version is better, only that it is sound; that is what the backtest of the recipe showed. The 25 EUR/MWh limit is my own: on the real days of T-182 the new versions were 0.41 and 1.08 EUR/MWh from the champion. Where the daily job runs and where the store lives in production (GitHub Actions, a bucket) is decided in C-15 (step 5.1): GitHub turns off scheduled workflows after 60 days without activity in a public repository, which matters for a project left to run on its own. A daily refit of LightGBM and the network was not measured and is left for phase F6. Tests T-173 to T-177, T-182 to T-185.
- **Correction (2026-12-10)**: the rule for a challenger (a backtest gain in MAE and 56 days in shadow with an MAE at most 10 % worse) is replaced by D-068, where euros decide (D-005). The gates, the manual rollback and the clean-up stay as decided here.

<a id="d-062"></a>
## D-062. The battery optimiser is written with HiGHS's own modelling layer; perfect foresight is the same optimiser (C-07)

Date: 2026-12-10 · Step: 4.1 · Status: Active

- **Context**: step 4.1 needs a function that turns the prices of a day (a forecast) into a battery plan, and the euros of that plan at the actual prices. D-037 already solved the programme of battery.md with HiGHS for perfect foresight, writing its matrix of coefficients by hand. C-07 asked which library writes the programme. Step 4.4 will add a programme over 100 scenarios with risk aversion (CVaR), which needs one more variable per scenario. Degradation and the state at the end of the day, also listed as debates of step 4.1, were already decided in F0 (D-009, D-010) and were not reopened.
- **Decision**: the programme is written with the modelling layer of `highspy` itself (variables, constraints and objective written as equations over arrays), in `battery/optimiser.py`. Perfect foresight is the same optimiser given the actual prices, so there is one formulation. The battery's parameters are an object (`Battery`) so that the 4 MWh scenario (D-008) and the 7 % tax scenario (D-006) need no new code.
- **Alternatives**: A, keep the hand-written matrix (fastest, 1.4 ms per day, but hard to read and easy to get wrong when CVaR is added); C, cvxpy with HiGHS (the most readable and CVaR in three lines, but 8.3 ms per day and about 165 MB more in the image, three solvers the project would not use, over T-26's 3.0 GB budget with the image at 2.96 GB); D, PuLP with HiGHS (readable and light, 3.5 ms, but its version 4 has just changed how variables are created, which broke the first test script).
- **Why**: I chose B: readable equations, no new dependency and the same solver as D-037. Measured on the same day of 96 quarter-hours, all four give the same euros (151.99); time decides nothing, since a whole backtest is minutes with any of them.
- **Consequences**: `perfect.py` keeps its functions and names but calls the optimiser; over the 3,263 real days the euros are those of the matrix on every day (209.77 EUR/day over F0's 430 days). About 3 ms per day. A plan may charge and discharge in the same period only below about -110 EUR/MWh; it is documented in battery.md, section 6, and counted in every result. Tests T-186 to T-194.

<a id="d-063"></a>
## D-063. The fixed rule: a timetable by month and hour from the December to November year before

Date: 2026-12-10 · Step: 4.2 · Status: Active

- **Context**: step 4.2 needs a decision strategy with no forecast at all, to answer "how much does a dumb strategy earn?": a model that does not beat it clearly is not worth having. The guide suggests charging in the cheapest hours of a typical profile and selling in the dearest. The question was which rule.
- **Decision**: a table of the mean price of each month and Madrid clock hour over the December to November year before the strategy's own year (OMIE's price, ESIOS's where OMIE's is missing), as known at 11:00 of the day before that year starts. Each day the optimiser of step 4.1 plans on its month's row, and the plan is settled with the actual prices. The validation period uses December 2023 to November 2024; the test period will use the validation year. Code `battery/baselines.py`.
- **Alternatives**: A, one timetable for the whole year from the year before (116 EUR/day and 74 % of the ceiling on validation; it ignores that the sun moves with the seasons and makes one cycle a day); C, a timetable rebuilt every day from the mean of the last 28 days (136 EUR/day, 86 %, but it is already a forecast, a moving average, and overlaps with D-005's 7-day mean). A hand-made timetable, charging from 03:00 to 05:00 and selling from 20:00 to 22:00, captured 16 %.
- **Why**: I chose B: the strongest rule that uses no data of its own period, fixed once a year and easy to explain. Measured on validation before choosing: 133 EUR/day and 85 % of the ceiling, the same as the naive forecast (132 EUR/day, 84 %).
- **Consequences**: the bar for a model is high: a calendar is as good as "tomorrow like today" on validation. Its table is hourly, so it captures less on quarter-hour days (78 % on the 61 of validation). Results in [strategies.md](strategies.md). Tests T-195, T-196.

<a id="d-064"></a>
## D-064. Baseline euros on validation now (diagnostic as context); on the test period only once, in step 4.5

Date: 2026-12-10 · Step: 4.2 · Status: Active

- **Context**: step 4.2 is done, according to the playbook, with "the euros per day of each strategy in the test period". D-039 locked the test period in the code: it is used once, at the end of step 4.5, with everything chosen. The baselines have no model, as the perfect-foresight ceiling that D-038 looked at on the test period, but they are the bar the promotion rules of step 4.5 will be set against.
- **Decision**: the baselines are computed and reported on the validation period, and on the diagnostic period (2020 to 2024) as context, never to choose. Their euros on the test period come out once, in the final run of step 4.5, with the models. The `baselines` command refuses the test period without `--final`. The playbook is not changed; the pull request notes that step 4.2 closes on validation.
- **Alternatives**: B, compute the baselines on the test period now (no model is involved, but knowing their test euros would pull the thresholds of step 4.5 towards those numbers, and the lock would need an exception); C, compute them on the test period and keep them sealed with a fingerprint until step 4.5 (honest, but machinery for the same result as A).
- **Why**: I chose A: the lock keeps no exceptions and nothing is lost, since the test euros arrive with the models in step 4.5.
- **Consequences**: the test-period figures of [strategies.md](strategies.md) are added in step 4.5. Test T-200.

<a id="d-065"></a>
## D-065. Results that take long to compute are kept in the project folder, pushed on their own; S3 later

Date: 2026-12-10 · Step: 4.3 · Status: Active

- **Context**: the backtest runs of F3 (forecasts of the validation year by every recipe) lived only in `DATA_DIR` of the cloud machine used for F3, which is lost when the work session ends. Step 4.3 needs them, so they had to be computed again, about 4 hours (E-057). The landing files already had a lasting copy (D-026), but the results did not. Losing results that cost this much must not happen again.
- **Decision**: the results (`backtests/` and `decision/` of `DATA_DIR`) are copied to `/mnt/project-files/datos/resultados/` (the project folder, which outlives every machine) with `make results-push`, and taken back on a new machine with `make results-pull`. The backtest, combine, calibrate and baselines commands push on their own when they finish, and a backtest also pushes its run at most every 10 minutes while it goes, so a lost machine loses at most 10 minutes and the run goes on from its first missing day. Nothing is ever deleted; a finished run (one with its `summary.json`) is never replaced in the copy; a pull never replaces a local file; `summary.json` is copied last and every file through a temporary name. The automatic push acts only where the folder exists (`RESULTS_COPY`, empty on a laptop or in CI), and a failed push makes the command fail with "computed but NOT saved". Code `results.py`.
- **Alternatives**: B, copy by hand at the end of each run (nothing to build, but it depends on remembering, which is what failed); C, Amazon S3 now (the right home for the daily flow, but it needs the account and credentials of C-15 and C-16, step 5.1, and costs a little); D, the results in the repository (never: they are data, and the weights must not go there).
- **Why**: I chose A, the project folder with an automatic push, at zero cost; S3 is the ideal home once the daily job runs on its own (F7), and will be decided with C-15 and C-16.
- **Consequences**: a new work session starts with `make data-pull results-pull`. The registry of models (about 22 MB per version, rebuilt in 6 minutes) and the MLflow store (rebuilt from the run folders with `make track`) are left out. Tests T-204 to T-209.

<a id="d-066"></a>
## D-066. The euro report is broken into D-056's day segments and thirds of the money at stake

Date: 2026-12-10 · Step: 4.3 · Status: Active

- **Context**: step 4.3 turns every forecast into euros, day by day, and the playbook leaves the period and the segments of the report open. The period was set by D-038 and D-064 (validation now, the test period once in step 4.5). The segments say where a forecast earns or loses its money. A day's euros are noisy (standard deviation about 28 EUR between two strategies), so a small segment says little.
- **Decision**: the report gives every strategy's euros per day and capture rate over all days and in these segments of days: the seasons, working days against weekends and holidays, days with a price at or below 0, spike days (the top 10 % by daily maximum), hourly days against quarter-hour days (D-056's rules, those that apply to whole days), and thirds of the days by the money at stake (the ceiling of each day; thirds by rank). A segment of fewer than 30 days is shown but does not decide. Code `battery/euros.py`.
- **Alternatives**: A, the minimum (all days, the two halves of the year, quarter-hour days apart): enough for D-038 but silent on where the money is; C, B plus every month (more detail, but a month has about 12 EUR/day of noise and almost nothing would differ from zero).
- **Why**: I chose B: it answers where the money is (the richest third of the days holds 52 % of the ceiling's euros on validation) with segments of at least 30 days, the same ones as the model tests.
- **Consequences**: the hour segments of D-056 (night, solar, evening) do not apply: a battery's euros belong to a whole day. Tests T-214 and T-219.

<a id="d-067"></a>
## D-067. The battery is planned on the point forecast; planning on the scenarios (mean and CVaR) stays a measured experiment

Date: 2026-12-10 · Step: 4.4 · Status: Active

- **Context**: C-08 of the playbook asks how to use the uncertainty of the forecast when deciding the battery. F3 gives 100 scenarios of each day (D-054, D-055) and the battery sends one plan a day. With one plan for every scenario the mean euros over the scenarios are the euros at the mean price (euros are linear in prices), so a plan on the scenarios can only differ from a plan on a single price through risk aversion (CVaR, the mean of the worst scenarios) or through bids that depend on the price. Measured on validation before deciding (official plan, window 182 days, 337 days with scenarios): the point plan 153.46 EUR/day, the plan of the mean over the scenarios 152.19 (-1.27, interval [-2.10; -0.54]), CVaR at 10 % with weight 0.3 151.68, 0.7 148.16, 1 142.67; the same pattern with 56 days and in the fallback plan.
- **Decision**: A. Production plans the battery on the point forecast (the optimiser of step 4.1). The scenario optimiser (`optimise_scenarios`: the mean over the scenarios and the CVaR at 10 % with a risk weight from 0 to 1) is built, tested and run on validation as an experiment, reported in docs/uncertainty.md, and can be run again with `make uncertainty`.
- **Alternatives**: B, A plus bids that depend on the price (the market accepts a curve of quantities by price): the plan could follow the scenarios, but it is a different problem (a price curve per period, its own tests) and the market rules for a battery's bids would need to be checked first; C, the plan of the mean over the scenarios in production: 1.27 EUR/day less than the point plan, a clear difference, and a second forecast to keep running.
- **Why**: I chose A: it answers the question of step 4.4 with numbers (the uncertainty does not pay for a battery that sends one plan a day) and keeps production simple. The full run confirmed it: no scenario plan earns clearly more than the point plan, with any window, plan or battery, and the CVaR plans do not even lift the worst real days (official, 182 days: the mean of the worst 10 % of days falls from 33.08 to 25.18 EUR at weight 1).
- **Consequences**: the scenarios stay in F3's runs for their ranges. The question is open again if the scenarios carry information on tomorrow's level (scenarios from the same weeks of earlier years, phase 6, with D-044 and D-055) or if the battery can adapt its plan to the price (option B, or the intraday market). Tests T-220 to T-230.

<a id="d-068"></a>
## D-068. A challenger replaces the champion only when it earns more euros by more than noise over a year and meets the requirements

Date: 2026-12-10 · Step: 4.5 · Status: Active

- **Context**: C-09 and D-005 say euros decide and that forecast error and calibration are requirements with a threshold set in step 4.5. D-061 had a rule for a challenger based on the MAE (Diebold-Mariano and 56 days in shadow). Euros are noisy: on validation the daily difference between two close variants (the mean with and without the network) has an effective standard deviation of 5.1 EUR (7-day blocks), and between different families (the mean against LightGBM alone) 10.4 EUR. Seeing a gain of 2 EUR/day with 80 % power takes 51 and 211 days, 1 EUR/day 203 and 842 days; 56 days of shadow only see large jumps.
- **Decision**: A. A challenger becomes the champion when, over a year (365 days) of backtest days it was not chosen on, its plans earn more euros than the champion's with the 95 % interval of the paired block bootstrap of step 4.3 above 0; its MAE is at most 5 % above the champion's on the same days; its calibrated 80 % interval holds the price 77 to 83 % of the time; it passes the model tests of D-056; and, after 56 days in shadow, it does not lose euros clearly there (the top of the interval of its euros minus the champion's is not below 0). Otherwise the champion stays. Every reason is reported at once. The rule is `registry/rules.py` (`challenger_verdict`, `requirements`). It replaces D-061's rule for a challenger; D-061's gates for a new version of the same recipe, the manual rollback and the clean-up stay.
- **Alternatives**: B, a better MAE by Diebold-Mariano and euros not clearly worse (the bottom of the interval at -1 EUR/day or above): improvements come in sooner, but the MAE decides and the euros only veto, against D-005 (the 7-day mean has a worse MAE than the naive and earns 6 EUR/day more, step 4.3); C, more euros on average without asking the difference to be clear: the champion would come and go with the noise.
- **Why**: I chose A: it is D-005 as written, and with the measured noise a system that runs on its own should not change without clear evidence. On validation the mean with the network against the mean without it is +0.34 EUR/day [-0.20; 0.78]: under A neither replaces the other; the mean against LightGBM alone, +2.48 [1.38; 3.45], is clear.
- **Consequences**: small real gains take long to prove; the evaluation year is the validation period now and the last year of live forecasts from phase F6, where the shadow evidence is gathered. Tests T-231, T-232, T-235, T-238; T-176 (D-061's rule) is replaced by T-231.

<a id="d-069"></a>
## D-069. The first champion is the calibrated mean of LEAR, LightGBM and the network (182 days) with the point plan; the test period reports it once

Date: 2026-12-10 · Step: 4.5 · Status: Active

- **Context**: D-068 compares a challenger with a champion, and there is none yet. The calibration window (56 or 182 days) was left open in step 3.5, and the test period (December 2025 to November 2026) is used once (D-039), with nothing chosen on it.
- **Decision**: A. The first champion of each plan is chosen by the rules: among the forecasts that earn more than the best baseline of step 4.2 by more than noise and meet D-068's requirements (a year of days, the 80 % interval within 77 to 83 %, the model tests of D-056), the one with the most euros. Applied on validation, it is `combination_with_mlp` in both plans (the mean of LEAR, LightGBM and the network), calibrated with a window of 182 days, with the point plan of step 4.1 (D-067). `registry/forecaster.py` (`FORECASTERS`) holds that recipe. The test period runs once for the champion, its three members, the baselines and the ceiling, in both plans: euros, MAE and the champion's calibrated coverage. If the test goes badly it is reported and nothing changes, since changing would be choosing on the test.
- **Alternatives**: B, A plus both windows and the scenario experiment of step 4.4 on the test period (about 20 minutes more, numbers nothing could be decided with); C, the mean of LEAR and LightGBM without the network as champion (simpler and faster to train; its euros are not clearly lower, but it is behind in euros and MAE, and leaves PyTorch out).
- **Why**: I chose A: it follows D-068, keeps the forecast that is best in euros and in MAE and passes every requirement, and uses the test period only for the honest figure of the champion.
- **Consequences**: the other forecasts are not eligible in the official plan because they fail D-056's model tests (each single model is more than 10 % worse than another family in some segment); in the fallback plan the mean without the network is also eligible and earns less (144.34 against 145.10 EUR/day). Results in `decision/promotion/` and `decision/final/` of the results copy (D-065), report in docs/promotion.md. Tests T-233, T-234, T-236, T-237.

<a id="d-070"></a>
## D-070. The daily flow runs on GitHub Actions and keeps its state in a private S3 bucket (C-15)

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: phase F5 runs the system every day on its own: download the data, check it, forecast, plan the battery, evaluate the past days and keep the model registry (D-060, D-061). It needs a machine on a schedule and a place for the state between runs (landing files, raw tables, the MLflow registry of about 22.6 MB per official version and 7.6 MB per fallback version, the live forecasts and plans); about 1 GB with D-061's 30-day clean-up. The cost must be zero (C-15). Measured on 11 December from a GitHub runner (ubuntu-24.04): ESIOS answered 30 of 30 requests normally, with no block of its anti-bot layer (about one in three from the cloud machine of the project, E-002); OMIE and MIBGAS answered.
- **Decision**: A. A scheduled workflow of this public repository (unlimited minutes, 4 cores and 16 GB) runs the flow; the state lives in a private S3 bucket in eu-north-1, reached by GitHub's OIDC login (no stored keys). Each run pulls only the areas it needs (`live/remote.py`: about 25 MB of landing files, the raw tables, the quality folder, the MLflow database, the live folder and the registry files of the champion, the challenger and the newest version), works on a local folder and pushes back with `aws s3 sync` (never `--delete`).
- **Alternatives**: B, GitHub Actions with the state in a private GitHub repository (0 EUR, but git keeps everything: about 11 GB a year of registry files, the registry would need rework, and a personal token to write that expires); C, AWS Lambda started by EventBridge, with S3 (punctual, but about 0.30 $ a month for the image in ECR, a limit of 15 minutes per run that the network's re-tuning does not fit in, and more pieces; it belongs to F7); D, both, one running and the other watching (the most robust and the most complex; also F7).
- **Why**: I chose A: free compute, a few cents of storage paid by credits, and no secret that expires.
- **Consequences**: GitHub turns off the crons of a public repository after 60 days without activity: a weekly job enables the workflow again through the API (the method of the widely used keepalive-workflow action; GitHub does not document that it restarts the count, so docs/daily.md says how to check it). GitHub may delay scheduled runs: minute 0 is avoided and a relief run exists (D-073). Code in `src/electricity_battery/live/`, workflow `.github/workflows/daily.yml`. Tests T-239 to T-256.

<a id="d-071"></a>
## D-071. A new AWS member account only for this project (C-16, part 1)

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: the bucket and GitHub's login need an AWS account. My organization already has accounts with credits; an AWS account holds a single OIDC provider for GitHub, and the account of another project already has one created by its own bootstrap, whose `destroy` would also cut this flow.
- **Decision**: B. A new member account of my organization, only for this project. I create it and run the bootstrap of D-075 there.
- **Alternatives**: A, the member account the other project already uses (nothing new in the organization, but this flow would depend on that project's OIDC provider, so its `destroy` would stop the flow without warning, and costs and permissions would mix).
- **Why**: I chose B: the projects stay independent, the credits of the organization still pay, and the budget of D-075 counts only this project.
- **Consequences**: one manual step before the first run (create the account, docs/daily.md); the account id goes into GitHub as the repository variable `AWS_ACCOUNT_ID`.

<a id="d-072"></a>
## D-072. A purpose-built orchestrator: the `daily` command with idempotent steps, retries and a run record (C-14, part 2)

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: the playbook asks for an orchestrated daily flow (C-14 part 2: Prefect or own code). The flow is a few steps a day on one machine. Measured: Prefect 3.9.8 on Python 3.14 adds 68 packages and about 90 MB, which would take the image (about 2.96 GB) past the 3.0 GB cap of T-26.
- **Decision**: B. A command of the package, `electricity-battery daily run`, with named steps that can run again without changing anything (idempotent: a plan, a forecast, a version or an evaluation that exists is not made again), retries where the sources publish late, a clock that can be replayed (`--now`) so tests set any hour, and a JSON record of every run (steps, times, outcome, plan used, data and model versions, commit, trigger) kept in the state. GitHub's concurrency group lets only one run touch the state at a time.
- **Alternatives**: A, Prefect in production without a server, called from GitHub Actions (a known tool with retries and logs ready-made, but 68 packages and 90 MB more to audit, T-26 raised again, and its history lost with each machine); C, Prefect in development and B in production (Prefect is shown, but two paths to keep equal); D, the steps written in the GitHub Actions file (nothing to program, but logic in YAML is not tested locally, retries are poor and the flow is tied to GitHub).
- **Why**: I chose B: no new dependency and nothing to maintain after the project (D-061), and the run record answers what a UI would.
- **Consequences**: `daily report` shows the last days (T-256); a step that fails becomes a problem and the run goes on with the next step.

<a id="d-073"></a>
## D-073. Schedule: one morning run that waits for 10:00 and 11:00, a relief run, an evening run

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: the fallback plan is made at 10:00 and the official one at 11:00 with retries until 11:30 (D-031); the day-ahead auction closes at 12:00. GitHub schedules in UTC, often late, and Madrid moves between UTC+1 and UTC+2.
- **Decision**: B. A morning run from about 09:35 Madrid waits for 10:00 (fallback plan, its inputs retried every 5 minutes until 10:55) and for 11:00 (official plan, retried until 11:30); a relief run about 10:20 does the morning if the first one never started and leaves at once if it did; an evening run about 16:05 (after OMIE's prices of tomorrow) evaluates the past days, makes the safety plan of the day after tomorrow (D-074) and fits tomorrow's versions (everything a fit of day D uses is known on the afternoon before, test T-255). Each cron names both UTC hours (`35 7,8`, `20 8,9`, `5 14,15`) and the command drops the run that falls outside its slot (09:00-12:00, from 15:45). A run's plans are made with the data as known at the plan's hour, so a late run makes the same plans as a punctual one.
- **Alternatives**: A, three separate runs about 10:05, 11:05 and 16:05 (the simplest, but a run 30 minutes late leaves the day on the fallback plan, and a lost 10:05 run leaves no fallback); C, an external punctual clock (AWS EventBridge starting the workflow), which needs a GitHub token stored in AWS that expires; it fits F7 as a watcher.
- **Why**: I chose B: the long morning run absorbs GitHub's delays and the relief covers a run that never comes.
- **Consequences**: the morning job may last 150 minutes and the evening job 60 (T-34 changed with my approval); credentials of the morning last 3 hours. Tests T-245 to T-247, T-249.

<a id="d-074"></a>
## D-074. Failures: a chain of prepared plans down to a safety plan, seven days of catch-up, one issue per problem

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: a source can publish late or wrong, a run can fail or not come, and a plan made after 12:00 is useless. Someone must hear of it without watching.
- **Decision**: C. The plan used for each delivery day is the first that exists of: official, fallback, safety (the 7-day mean of D-063's step 4.2, made the evening two days before, or the morning before if that evening failed: it uses what is known at 10:00), and otherwise the battery stays idle. A plan made at or after 12:00 the day before is never used. Data and evaluations are recovered up to 7 days back. A data day that fails a critical check goes to the quarantine (D-029) and the plans that need it are not made. Each problem opens one GitHub issue titled `[daily flow] <problem>`; a repeat adds a comment, and the issue closes on its own once the check passes; a failed run also sends GitHub's own email.
- **Alternatives**: A, no plan that day: the battery stays idle (0 EUR) and an alert is sent (the simplest, but each failure costs about 150 EUR); B, the champion with whatever is there, filling a missing input with the last known value (inputs the backtest never tried, with unknown euros).
- **Why**: I chose C: the safety plan earns 88 % of the ceiling on validation (step 4.2) with inputs known a day ahead, so a bad morning costs little.
- **Consequences**: the evaluation of every day records which plan was used and why. Tests T-241 to T-243, T-248, T-254.
- **Correction (2026-12-22)**: a failed download of a source that no model uses can wait 24 hours before it is a problem (D-092).

<a id="d-075"></a>
## D-075. The AWS side is created once with Terraform from CloudShell, with a 1 $ budget before credits (C-16, part 2)

Date: 2026-12-11 · Step: 5.1 · Status: Active

- **Context**: D-070 and D-071 need, in the new account, the bucket, GitHub's login, a role for the workflow and a budget. Official S3 prices in eu-north-1 (11 December 2026): 0.023 $ per GB and month, 0.005 $ per 1,000 writes, 0.004 $ per 10,000 reads; the flow should cost about 6 cents a month.
- **Decision**: A. A Terraform bootstrap in `infra/bootstrap`, which I run once from AWS CloudShell with `bootstrap.sh`: a private bucket (public access blocked, encrypted with SSE-S3, no versioning, incomplete uploads dropped after a day, TLS only), GitHub's OIDC provider, a role that only runs of `main` of this repository can assume (named with the numeric ids of the owner and the repository, GitHub's immutable subject claims) and that only reaches the flow's areas of the bucket (deleting only old registry files), and a monthly budget of 1 $ counted before credits with alerts at 25, 50 and 100 % of the cost and at 100 % of the forecast. Terraform's own state then moves into the bucket, out of the role's reach.
- **Alternatives**: B, by hand in the console now, written in Terraform and imported in F7 (faster today, but easy to get a permission wrong or leave the bucket public, and the work is done twice).
- **Why**: I chose A: what exists is written down, tested without touching AWS (T-250) and can be removed with one command.
- **Consequences**: I create the account, run `bootstrap.sh`, and add the variable `AWS_ACCOUNT_ID` and the secret `ESIOS_API_TOKEN` in GitHub (docs/daily.md). A CI job runs `make infra-test`; Dependabot follows the AWS provider.
- **Correction (2026-12-23)**: "about 6 cents a month" left out the reads, billed per file: about 0.43 $ a month as it was running (E-102), 0.08 $ with D-099.

<a id="d-076"></a>
## D-076. France's knowledge hours: the measured publication calendar plus a margin

Date: 2026-12-13 · Step: 2.3 · Status: Active

- **Context**: France is the only link of the Iberian market with the rest of Europe, and ENTSO-E's Transparency Platform publishes its price, demand, wind, solar and generation and the capacity of the border (D-012). The API gives no publication time per value (its `createdDateTime` is the time of the answer), so the hours were measured: a probe asked every series every few minutes around the expected hours from 7 to 14 December 2026, weekdays and a weekend (`analysis/f2/france_publication`; data audit, section 6). Regulation 543/2013 sets the deadlines: demand forecast 2 h before the day-ahead gate closure, offered capacity 1 h before it, wind, solar and generation at 18:00. Measured for delivery day X (Madrid): forecast capacity before 07:00 on X - 1; offered capacity between 10:20 and 10:55; price between 12:30 and 16:45; wind and solar between 13:15 and 17:40, generation by 18:00; realised values about an hour after each quarter-hour. None of these was revised after it appeared.
- **Decision**: A, calendar plus margin, as D-032. Known at (Madrid): forecast capacity 08:00 on X - 1; offered capacity 11:00 on X - 1 (live it can come up to 10:55: the official plan's retries of D-031 ask for it again until 11:30, and if it is still missing the forecast capacity is used with a warning); French price 18:00 on X - 1; wind, solar and generation forecasts 18:30 on X - 1; realised demand and generation two hours after the start of each quarter-hour. A revision counts from the project's own download, never before the calendar hour (D-032). Series: price, demand (forecast and realised), wind and solar forecasts, generation forecast, realised nuclear, wind (onshore and offshore) and solar generation, and the capacity of the border both ways (offered and forecast), from 2015.
- **Alternatives**: B, the latest hour seen plus a wider margin (safer but later: the offered capacity at 12:00 would be useless to the 11:00 plan); C, only the project's own downloads, with no history before them (no leakage at all, but no history to train or test on for months).
- **Why**: I chose A (13 December 2026): the same rule as Spain's sources, with hours measured on six days including a weekend, and the history usable at once.
- **Consequences**: the clean table has the French series (`clean/calendar.py`, `ingest/entsoe.py`), the validation has rules R-20 to R-28, and the daily flow downloads ENTSO-E in the morning and evening and asks again for the offered capacity at 11:00. A failure of ENTSO-E never stops Spain's plans (D-012): it is a warning. The French price of X is never an input of the plans for X: it comes from the same auction. Whether France improves the euros is measured in the next pull request (the "France" feature group and its ablation). Tests T-257 to T-268.

<a id="d-077"></a>
## D-077. France's demand forecast for D+1 only from the project's own download; its history is not used

Date: 2026-12-13 · Step: 2.3 · Status: Active

- **Context**: the probe of D-076 found that RTE revises its demand forecast for X at 11:00 on X - 1 (seen between 10:58 and 11:03 on every day measured) and again in the afternoon, and that ENTSO-E keeps only the last version. Its history is the afternoon version, which differs from the one known at 11:00 by up to 4.2 % (14 December 2026: 1,668 MW). Using it as known at 11:00 would leak.
- **Decision**: C. The demand forecast for D+1 counts only from the project's own download time: the history downloaded today is never known on a past day, so the backtest does not use it; the morning run (09:35, D-073) downloads the version before the 11:00 revision every day and keeps it. The models use France's realised demand, today's forecast (known) and the capacity instead.
- **Alternatives**: A, use the history as it is (a small but real leak, against the project's rule of no leakage); B, never use the D+1 forecast (no leak, but nothing to learn from later).
- **Why**: I chose C (13 December 2026): no leakage now, and after some months the project's own archive of the morning version can be measured in euros.
- **Consequences**: a third way of setting knowledge times in the clean table, "download only" (`Known.DOWNLOAD`). The series is late if not downloaded by 10:00 on X - 1. Tests T-265 and T-267.

<a id="d-078"></a>
## D-078. A clock in AWS starts the daily workflow at its hour; GitHub's crons stay as a spare

Date: 2026-12-21 · Step: 5.1 · Status: Active

- **Context**: the daily flow was started by GitHub's crons (D-073). Live, they were not a clock (E-074): from 12 to 21 December about 3 of the 6 or 7 crons a day arrived, between 15 minutes and more than 3 hours late, and no morning run ever arrived, so 22 December was left to the safety plan. GitHub's documentation says scheduled runs may be delayed or dropped under load, and a drop raises no error. A run asked through GitHub's API (`workflow_dispatch`) started within seconds (20 December).
- **Decision**: A. EventBridge Scheduler, in the project's AWS account and in Madrid time (`Europe/Madrid`, clock changes included), starts a small AWS Lambda function at 09:35 (morning), 10:20 (relief) and 16:05 (evening), and on Mondays at 06:17. The function (`src/electricity_battery/live/dispatch.py`, standard library only, Python 3.14) asks GitHub to run `daily.yml` on `main` with the slot and the input `trigger = clock`, or, on Mondays, enables the workflow again (in place of the keepalive cron, which never arrived either). It reads a fine-grained GitHub token, limited to this repository and to Actions (read and write), with no expiry, from SSM Parameter Store (`/electricity-battery/github-token`, SecureString); I store it by hand, so its value never passes through Terraform or its state. The function may read only that parameter and write its own log; the scheduler may only start the function. GitHub failing is tried 3 times within the function, then again by Lambda and the scheduler within 20 minutes; any failure sends an email (CloudWatch alarm, SNS) to the address of the budget. All of it is in the bootstrap (`infra/bootstrap/clock.tf`), which stops if the token is not stored yet. GitHub's crons stay as a spare: a late one is dropped by the command or finds its work done. Runs of the clock count as on schedule in the acceptance report (T-256).
- **Alternatives**: B, the same with a GitHub App instead of a personal token (no personal token to expire, but more pieces: the app, its private key and a cryptography library in the function to sign); C, a free external cron service calling GitHub (nothing to build in AWS, but the token lives with a third party with no guarantee); D, keep GitHub's crons and add more lines (no work, but with what was measured almost every day would end on the safety plan).
- **Why**: I chose A (21 December 2026): on time, free and without maintenance, with the account and the bootstrap already in place. Cost: about 95 invocations a month against 14 million free for Scheduler; the function, the SSM standard parameter, two alarms and the emails are inside AWS's free tiers; the 1 $ budget stays.
- **Consequences**: I create the token, store it in CloudShell, run the bootstrap again (docs/daily.md, section 4) and confirm AWS's email for the alarm once. The token belongs to my account: if it is revoked, the alarm says so on the next hour. The workflow gains the input `trigger` (default `manual`, so a run started from GitHub's page still counts by hand). Tests T-269 to T-271; T-250 and T-256 extended.
- **Correction (2026-12-26)**: GitHub's two morning crons are removed; the evening's stays. A spare that comes late protects nothing. Measured: of the 45 runs GitHub scheduled from 13 to 26 December, none came between 09:00 and 12:00, when a plan can be made; the evening's came on each of the 6 evenings since the start (19:13 to 22:58), in time because its slot lasts until midnight. The morning keeps the clock's two starts with their retries, the email if they fail (a run by hand is still possible before 12:00) and the safety plan. I chose this over keeping both (a protection that does not exist) and over moving the morning crons to the night, so that their delay would drop them in the morning (the delay changes from day to day). T-246 and T-249 changed.

<a id="d-079"></a>
## D-079. The public page and its read-only API are static files on GitHub Pages, rebuilt by the daily flow (C-17)

Date: 2026-12-22 · Step: 5.2 · Status: Active

- **Context**: step 5.2 asks for a read-only API (forecast, plan, history of euros) and a public page with the forecast and its band, the battery's plan and the euros against the base strategies, at no cost. The daily flow (D-070) already computes all of it once or twice a day and keeps it in the private S3 bucket; nothing needs computing when someone visits. The repository is public, so GitHub Pages is free (limits: 1 GB of site, 100 GB of traffic a month, soft).
- **Decision**: A. After its run, each slot job of the daily workflow builds a static site from the state it has just pushed (`electricity-battery site build`) and uploads it; the job `publish` deploys it to GitHub Pages (`actions/deploy-pages`, environment `github-pages`). The API is the site's JSON files under `api/v1/` (`index.json`, `latest.json`, `days/<day>.json`, `euros.json`, `test_year.json`). The site is not committed: Pages takes it as an artifact, so git does not grow.
- **Alternatives**: B, a static site in S3 behind CloudFront (shows AWS in use; CloudFront's free flat plan has 1 million requests and 100 GB a month with no overage, but AWS's own pages disagree on whether free-tier accounts can use it, and it needs more Terraform and another bootstrap); C, a live FastAPI on Lambda reading S3 (queryable, FastAPI already comes with MLflow, but a public endpoint whose abuse is not hard zero cost, cold starts, and an ECR image of about 0.30 $ a month); D, Hugging Face Spaces or Streamlit Community Cloud (quick and interactive, but asleep after 48 h without visits and AWS keys kept by a third party, against the rule on secrets).
- **Why**: I chose A (22 December 2026): the whole step at no cost, always on, with nothing of AWS exposed, no secret in the build and no upkeep after the project (D-061). B can still come in step 7.3.
- **Consequences**: I set the repository's Pages source to GitHub Actions once. The job `publish` may write `pages` and `id-token` (T-32). A failed publication loses nothing: the state is already in S3, and the next slot publishes again. Arbitrary queries (an average between any two dates) are not served; a reader can compute them from the JSON. Tests T-272 to T-283; T-32 and T-14 extended.

<a id="d-080"></a>
## D-080. The page shows the live days and, apart and marked as a simulation, the test year

Date: 2026-12-22 · Step: 5.2 · Status: Active

- **Context**: live days began on 22 December 2026. Telling two strategies apart by 2 € a day takes about 51 days of euros (step 4.5), so for weeks the live totals are mostly noise. The test year (December 2025 to November 2026) was used once to measure the champion (D-069): 203.60 € a day, 94.0 % of the maximum, +8.56 € a day over the 7-day mean.
- **Decision**: B. The page always shows tomorrow's (or the last) day: the forecast with its 80 % band, the battery's plan, the plan used and the euros it expects; the last evaluated day against the base strategies and the maximum; the euros added up since the first live day with the capture rate; one page per day; the API; how it works; the sources with their terms. Below the live results, in a section of its own marked as a simulation of the past, the test year: euros per day of the champion and the base strategies. Its file in the repository holds only euros per day and strategy, rounded to the cent (about 50 KB, no price).
- **Alternatives**: A, only the live days (the most honest and simplest, but for weeks the euros say little); C, the live days, the test year and the validation year (more context, but the models were chosen on validation, so its euros flatter them).
- **Why**: I chose B (22 December 2026): a visitor sees 365 credible days at once and then the real ones adding up, each labelled for what it is.
- **Consequences**: the page explains the difference between simulated and real. REE's terms allow non-commercial use with a citation and no redistribution of its data, so the page shows only the project's own results and OMIE's prices with their source, never REE's series (T-277, T-278). The test year's file is allowed by T-14 with its reason.

<a id="d-081"></a>
## D-081. The charts are SVG drawn by the project's own code, with a small script for the hover

Date: 2026-12-22 · Step: 5.2 · Status: Active

- **Context**: the page has three kinds of chart: the price over the day with the forecast's band and the real price, the battery's power, and euros added up over days. The site is rebuilt twice a day and must need no upkeep (D-061).
- **Decision**: A. `public/charts.py` draws each chart as SVG inside the page, with a title and a description, so it is seen without JavaScript; the values of each period or day go in data attributes, and `assets/site.js` (under 10 KB, text only) shows them as one tooltip with a crosshair, by pointer or arrow keys. Colours follow the dataviz guide's validated palette, light and dark. The day pages also give every value as a table.
- **Alternatives**: B, matplotlib images (the least code, already installed with MLflow, but no values on hover and weaker on phones); C, Vega-Lite (zoom and hover, but nothing shows without JavaScript and its copy inside the site would be updated by hand: Dependabot does not watch it); D, Plotly (interactive, but about 3.5 MB of JavaScript and the same upkeep).
- **Why**: I chose A (22 December 2026): the interaction that matters (the price of a given quarter) with no dependency to keep up and nothing loaded from another site.
- **Consequences**: about 300 lines of the project's own code, checked by tests that read the values back from the drawing (T-274). The first design, a hit area with a title per point, went over the size budgets with a year of days (E-076); the values now cost a few bytes per point.

<a id="d-082"></a>
## D-082. Each merge publishes a checked image to GHCR, and the daily flow runs inside it

Date: 2026-12-22 · Step: 5.3 · Status: Active

- **Context**: step 5.3 asks that every merge publish a verified version and that nothing be deployed by hand. Until now the CI built the application image (2.98 GB, PyTorch and MLflow) and threw it away, and the daily flow ran the code of main with `uv sync` (2 seconds with its cache). GHCR, GitHub's registry, is free for public packages; GitHub says it will give a month's notice before charging for container storage or transfer.
- **Decision**: A. After a merge, once the five jobs of the CI pass, the job `publish (image)` pushes the image as `sha-<7>`, pulls it back by its digest, scans it with Trivy, runs the smoke test on it and only then names the version and moves `main` to it (D-083). The morning and evening jobs of the daily flow pull `main` and run `daily run` and `site build` inside it, by its digest. The runner keeps the parts that are not the system: it logs in to AWS, lends the image its AWS CLI read-only (the command calls `aws s3`; inside the image the CLI would take it over the 3.0 GB of T-26) and keeps the data folder. If the image cannot be pulled, the job runs the code of the commit with uv and raises the problem `image-pull`.
- **Alternatives**: B, publish the image but keep the daily flow on uv (the least change, but what runs every day would not be the checked artifact: same libraries, other system and Python); C, as A but with the version the flow uses written in the repository and changed by an automatic pull request after each publication (every deployment in git, but two merges by hand for each change, against "nothing by hand" and D-061).
- **Why**: I chose A (22 December 2026): what runs every day is, byte for byte, what was checked; merging is deploying; every run tests the image again.
- **Consequences**: each run pulls the image (about 3 GB; the jobs have 150 and 60 minutes). The CI's docker job runs the smoke test on every pull request too, so a broken image shows before the merge. By my decision, Trivy stops the delivery only for HIGH or CRITICAL findings that have a fix; every finding is reported in the job's summary and the weekly scan is unchanged (T-289). The first publication must leave the package public (it should inherit the repository's visibility; checked after the first merge). Until the first image exists, the flow runs with uv and raises `image-pull` once. Tests T-284 to T-289; T-31, T-32 and T-34 changed.

<a id="d-083"></a>
## D-083. Image versions: `sha-<7>` and `<date>-<7>` that never move, and `main` for the last checked one

Date: 2026-12-22 · Step: 5.3 · Status: Active

- **Context**: each published image needs names to know what code it holds, to tell the daily flow which one to run and to go back to an earlier one. The package was at `0.1.0` since the first day and the repository had no git tags.
- **Decision**: A, with the date in sight, because in this project the date matters. Each merge publishes `sha-b2b4df2` and `2026-12-22-b2b4df2` (the commit's date in Madrid and its first seven characters), which never move, and moves `main` to the last checked image. The image carries the version and the commit as labels (`org.opencontainers.image.version`, `revision`, `created`) and in its environment. Every run record names its version and digest; `daily report` shows the versions of each day and the public page the last run's, linked to its commit. To go back, the repository variable `DAILY_IMAGE` names a tag, with no change to the code.
- **Alternatives**: B, semantic versions (`v0.5.0`) published when I create a git tag (clear names, but a step by hand for every deployment); C, a date version only (`2026.12.22-b2b4df2`; readable, but its own format to keep); D, A plus optional semantic tags at milestones (`v0.5.0` at the end of F5; more code, a manual command for each).
- **Why**: I chose A, with the date in the name (22 December 2026): automatic, tied to its commit, and readable at a glance. Milestone names can still come in F8 without changing this.
- **Consequences**: two merges on the same day differ by their seven characters. The date is the commit's in Madrid, not the build's, so the same commit always has the same name. GHCR keeps every version (free for public packages); the libraries' layer is shared (D-059), so while the libraries do not change each new one adds only a few megabytes.

<a id="d-084"></a>
## D-084. The morning's time limit counts only its own work; downloads have their own limit of 45 minutes

Date: 2026-12-22 · Step: 5.1 · Status: Active

- **Context**: T-252 raised the problem `compute-time` when a morning's work, waits for the plan hours left out, took more than 20 minutes. The first morning started by the clock (22 December) went over it (E-080) with both plans on time: almost all of it was waiting for ENTSO-E (about 24 s a request, with answers 599 and 527 retried). A limit that fires on a slow server says nothing about the project's code, and an issue that repeats for no fault of the project teaches to ignore issues.
- **Decision**: A. The run measures apart the time spent in the downloads of the sources (each load, its retries included) and records three times: `waited_seconds`, `download_seconds` and `compute_seconds` (the rest). `compute-time` counts only the computing (limit 20 minutes, as before). A new problem `download-time` fires when a morning spends more than 45 minutes downloading, and says how long it took and from which sources. Each issue closes on its own once a morning is back under its limit.
- **Alternatives**: B, raise the limit to 30 minutes (one line, but it mixes the project's work with the network's and fires again on a slower day); C, ask ENTSO-E only for the days still missing instead of the last 7 (fewer requests, but a revised value of an earlier day would be missed, and the limit would still count the network); D, leave it and close the issue by hand (no code, but a recurring false alarm and manual work, against D-061).
- **Why**: I chose A (22 December 2026): each limit measures one thing, so an issue names its real cause. 45 minutes leaves room for a slow morning (22 December took about 22 minutes in all, downloads included) and still fires long before a download could put the 12:00 deadline at risk.
- **Consequences**: a slow source no longer marks the run as failed unless it takes more than 45 minutes; the waits of a client's retries count as download, not as work. The record of each run shows the three times, so a source that gets slower can be followed day by day. T-252 changed and T-290 added (approved on 22 December 2026).

<a id="d-085"></a>
## D-085. Vulnerabilities with no fix in Python libraries: dated exceptions, as D-021

Date: 2026-12-22 · Step: 5.3 · Status: Active

- **Context**: D-021 says what to do with vulnerabilities of the base image (Debian), not with those of Python libraries. On 22 December 2026 two had no fixed version: LightGBM 4.7.0 (CVE-2026-92786, an out-of-bounds write when a crafted text model is parsed for SHAP contributions; Trivy and pip-audit) and Pillow 13.0.0 (CVE-2026-137940, a crash in an ImageMath divide with a crafted TIFF; pip-audit). They block neither a merge nor the delivery (T-289), but the weekly scan would stay red every Monday (E-082).
- **Decision**: A. The same rule as D-021: each one gets an exception with its reason that expires within 60 days (3 weeks here), in `.trivyignore.yaml` and in a new `.pip-audit-ignore.yaml`. `make audit` passes pip-audit only the exceptions in force, so an expired one counts again. Each exception names the library and its exact locked version; one whose version is no longer in `uv.lock` is stale and a test says so. In Trivy a library's exception is limited to that package by its purl, so the same id elsewhere still counts.
- **Alternatives**: B, leave the scans red until a fix comes (nothing to change, but a permanent red hides any new finding and teaches to ignore the e-mail, as E-082 showed); C, remove the libraries (impossible without redoing work: LightGBM is part of the champion and Pillow comes with MLflow through matplotlib).
- **Why**: I chose A (22 December 2026): the scan goes back to green, so a red means something new, and every exception is reviewed on expiry. Trivy is not blinded: the delivery's summary still lists every finding (T-289). The system loads only the models it trained itself, from its own private bucket, and never opens an image.
- **Consequences**: two lists of exceptions, both checked by T-33 (reason and expiry) and T-291 (locked version, only live ones applied, Trivy scoped by package). Cost zero.

<a id="d-086"></a>
## D-086. The model is judged against the simple strategies on the same days

Date: 2026-12-22 · Step: 6.1 · Status: Active

- **Context**: to say that the model has got worse, its scores of each day need something to be compared with. The error in €/MWh follows the price level: the champion's mean absolute error was 9.7 in November 2025 (mean price 59) and 28.6 in November 2026 (mean price 168) with the model healthy in both. Measured on the champion's two years of history (validation and test year), limits taken from the first year and read on the second, means of 28 days.
- **Decision**: D. Two scores per day. The **relative error** is the model's mean absolute error over the one of the 7-day mean (the average price of the same hour in the last seven days, D-063) on the same days: above 1 the model is worse than that average. The **gain** is the euros a day the plan earns over the plan made with the 7-day mean. A mean is out when its relative error is above the 97.5 % quantile of the champion's own history, or its gain below the 2.5 % quantile. The errors in €/MWh, the capture rate, the pinball loss and the coverage of the intervals are kept and shown, but judge nothing.
- **Alternatives**: A, a fixed limit on the error in €/MWh (simple, but 123 of 365 days out in the second year, only because prices rose); B, 1.3 times the error of the last 182 days (162 of 365 out; after a while a broken model becomes the norm); C, 1.3 times the error of the same weeks a year earlier (136 of 338 out; it follows the season but not the price level). With D, 28 days are out by the relative error, 55 by the gain and 65 by either.
- **Why**: I chose D (22 December 2026): the simple strategy suffers the same hard days, so what is left is the model's own merit, in the two units that matter (error and euros).
- **Consequences**: a day out changes nothing in the battery's plan and never moves the champion back on its own (D-061); step 6.2 decides what warns and step 6.3 measures in euros whether reacting pays. The limits come from the champion's recipe over validation and the test year: the test year was used once with everything chosen (D-069) and here only says how much a healthy champion moves; `monitoring/limits.py` is the only code that reads it, and nothing that chooses a model may import the monitoring (T-297). The limits kept are those of both years (about 5 % of days out, by construction). When another recipe becomes the champion its limits are out of date and nothing is judged until its own history is there. The plan used and the fallback plan are judged too, apart from the official forecast (T-296).

<a id="d-087"></a>
## D-087. The scores are averaged over 7 and 28 days at once

Date: 2026-12-22 · Step: 6.1 · Status: Active

- **Context**: one day says little, since the euros of a day are mostly noise. A short mean reacts early and is noisy; a long one is steady and late. Measured with limits of the first year on the second: days out with a healthy model, and days until the model is seen replaced by "tomorrow like today" or, a milder fault, by the fallback model.
- **Decision**: D. Both means every day, each with its own limits: 7 days (20 days out in a year; it sees "tomorrow like today" in 5 days and the milder fault in 12) and 28 days (65 out; 12 and 20 days). A mean is over sums (all the error over all the benchmark's error), not a mean of daily ratios. A missing day is named and never filled, and a mean is judged only with at least 75 % of its days (6 of 7, 21 of 28). Live days are never mixed with days of the backtest.
- **Alternatives**: A, only 7 days (early, but blind to a slow decline); B, only 28 days (steady, but a broken model costs nearly two weeks before it shows); C, 56 days (62 out; 23 and 46 days, too late for a daily system).
- **Why**: I chose D (22 December 2026): the short mean says "something has just broken", the long one "this has lasted".
- **Consequences**: the first 28-day mean is judged once there are 21 live days, about 11 January 2027. A slight loss (5 € a day) is hardly told from chance by any window; that is the job of the comparison with a challenger (D-068). The rule of 75 % was set while writing the code.

<a id="d-088"></a>
## D-088. Drift: the distance of each input of the champion to its most alike past stretch

Date: 2026-12-22 · Step: 6.1 · Status: Active

- **Context**: drift is a change in the inputs of the model with respect to what it learnt from. It gives the cause when the scores fall, and shows a fault in a source that passes the data rules: solar power at zero all day passes every one of them today. Prices and renewables have strong seasons, so a plain comparison with all the past calls every winter a change.
- **Decision**: C, in an improved version. For each input, the last 7 and 28 days are described by ten levels (5 % to 95 %) in each of the six four-hour blocks of the day, and compared with every earlier stretch of the same length since 2023 that does not overlap; the distance to the **most alike** is kept, in standard deviations of the input (a Wasserstein distance on a coarse grid). It is a signal when it is above the 97.5 % quantile of the distances of the two years before; that limit leaves out the last 28 days, so a fault does not raise its own (T-302).
- **What is watched**: exactly the inputs of the champion in production, read from its own signature (a firm requirement: no input may be left out by oversight). Only the calendar and the market regimes are left out, since they are known in advance: 24 inputs for the official plan and 17 for the fallback. An input that joins the model, for example one of France or Portugal, is watched from that day with no change to the code (T-299).
- **Alternatives**: A, the Kolmogorov-Smirnov test (with thousands of hours any small change is "significant"); B, the population stability index over 0.25 (a rule of thumb from credit scoring, blind to seasons); C as first proposed, the distance to all the training data (it saw 22 % of eight injected faults on average, against 73 % of the improved one, with similar false signals); D, the share of hours outside the range seen (blind to a wrong value inside the range).
- **Why**: I chose the improved C (22 December 2026): a normal January is close to another January, and the four-hour blocks also see solar power at the wrong hours.
- **Consequences**: on the real history, solar power at zero or three hours late, prices three times as high and demand flat all day are seen 87 to 100 % of the times; +10 % of demand or +30 % of wind only 33 to 47 % (T-301). The two windows take turns with a fault that lasts: the 7-day one sees it appear, and from the second week, when the week before is already faulty, the 28-day one sees it. Comparing the 7-day window only with stretches 28 days back was tried and is worse (E-087). In the last year some input of the official plan had a signal on 90 % of the days (74 % by the 7-day window, 79 % by the 28-day one; 3 and 4 inputs on average), and with reason: solar power in March and April, prices in August and the autumn, gas in March and September. So "some input has changed" cannot warn: drift explains, and what warns is for step 6.2. The limits get old as the market changes; renewing them is for step 6.3.

<a id="d-089"></a>
## D-089. Warn when the official plan's 7-day mean is out of normal three days in a row

Date: 2026-12-22 · Step: 6.2 · Status: Active

- **Context**: step 6.1 says each evening whether the 7 and 28-day means are inside what was normal (D-086, D-087). Someone must hear of it without looking, and an e-mail for each bad week of a healthy model would soon be ignored.
- **Decision**: B. A warning starts when the 7-day mean of the official plan (its relative error above the limit, or its gain below) is out **three judged days in a row**, and ends on the first judged day back inside. A day that cannot be judged neither counts nor ends anything. It opens one GitHub issue, as D-074, but without a comment for each run: one e-mail when it starts and one when it ends. A warning is not a failure of the flow: the run ends well, and neither the plan nor the champion changes.
- **Alternatives**: measured on the two years of the champion's own history (false alarms in two years / days to see a model that becomes "tomorrow like today" / days to see the fallback model in place of the official one):

  | Rule | False alarms | "Tomorrow like today" | Fallback in its place |
  |---|---|---|---|
  | A, 7-day mean, any day | 13 | 5 | 15 |
  | **B, 7-day mean, 3 days in a row** | **5** | **7** | **27** |
  | C, 28-day mean, any day | 6 | 14 | 55 |
  | D, B or the 28-day mean 7 days in a row | 7 | 7 | 22 |

- **Why**: I chose B (22 December 2026): two days later than A and less than half its false alarms, and faster than C with no more of them.
- **Consequences**: about five false alarms in two years are expected. A loss of a few euros a day is still not told from chance. The fallback plan and the plan used are shown (D-091) and warn of nothing, since the rule was measured on the official plan only. Drift warns of nothing on its own (D-088); the issue names the unusual inputs to help find the cause. Tests T-306 to T-311.

<a id="d-090"></a>
## D-090. The same rule for the 80 % interval, with its own issue

Date: 2026-12-22 · Step: 6.2 · Status: Active

- **Context**: the forecast is published with a band that should hold the price 80 % of the time (D-054). The band earns nothing (the plan uses the point forecast, D-067), but it is on the public page and must be honest. A good point forecast can carry a bad band, so D-089 does not see it.
- **Decision**: B. The share of prices inside the band, averaged over 7 days, is compared with what was normal (56.1 % to 95.4 % on the history, calibrated each day with the 182 days before, as the daily flow does). Three judged days in a row outside open its own issue, which says whether the band is too narrow or too wide.
- **Alternatives**: (false alarms in two years / days to see a band half as wide) A, no warning, only shown on the page; **B, 4 / 8** (22 days for a band 30 % narrower); C, the 28-day mean, any day, 6 / 14. A fixed limit of 75 to 85 % was discarded: 60 alarms, because seven days are few and the share moves a lot from week to week.
- **Why**: I chose B (22 December 2026): the same rule as D-089, so there is one thing to learn, with fewer false alarms and a faster answer than C.
- **Consequences**: with D-089, about nine false alarms in two years, and on the history both were never out on the same days. The limits saved by step 6.1 have none for the band, so they are made again once (T-312). Tests T-306 to T-312.

<a id="d-091"></a>
## D-091. The monitoring is shown on one more page of the public site

Date: 2026-12-22 · Step: 6.2 · Status: Active

- **Context**: the means, limits, inputs and health were readable only with a command over a copy of the private state.
- **Decision**: A. A page `monitoring.html` on the site of D-079, with its JSON (`api/v1/monitoring.json`), built by the daily flow in the style of the other pages. Of the inputs it gives only the name and whether they are unusual: never a value, since most are REE's. With too few days it says "not enough days yet", never that all is well.
- **Alternatives**: B, Grafana Cloud (free, but keeps 14 days, and these windows are 28 days long, and one more account to look after); C, the summary of each run in GitHub (one day at a time, no history); the Grafana of my credit risk project runs in Docker on my own computer, so it is there only while it is on. It could be added later, reading the page's JSON.
- **Why**: I chose A (22 December 2026): always there, at no cost, with all the history and nothing new to maintain.
- **Consequences**: the list of fields that may be published grows by those of the new file (T-277, T-314). How the whole site looks is left for the end of the project. Tests T-313 to T-315.

<a id="d-092"></a>
## D-092. A failed download warns only if it matters, and a spare run repeats no work

Date: 2026-12-22 · Step: 6.2 · Status: Active

- **Context**: on 22 December ENTSO-E answered with errors (HTTP 599) to the French prices. No model reads them yet, but the run ended in red, with an e-mail and an issue. It was a spare run: GitHub's crons arrive hours late (E-074), after the clock's run of 16:05 had done all the work. It had to be fixed: with e-mails for failures that change nothing, a serious one is easily missed.
- **Decision**: C, which changes D-074 in part. (1) A failure, or a delay, of a source that no model in production uses is written down as waiting and the run ends well; if it lasts **over 24 hours** without a good download it becomes a problem, as in D-074. A source that a model uses, or that pays the battery (OMIE), warns at once, as before. Which sources are used is read from the champions' own inputs; an input of unknown origin counts as using all of them. A missing access token warns at once too: it does not fix itself. (2) An evening run on schedule that finds an evening run of the same day ended with nothing left (no problem, no failed step, nothing waiting) stops before downloading anything. A run by hand always works.
- **Alternatives**: A, leave it as it was (every failure is known, among many that do not matter); B, only part (1) (the spare runs keep downloading everything again, each with a chance to fail).
- **Why**: I chose C (22 December 2026): it removes both causes of that day's e-mail and hides no failure that can touch a plan.
- **Consequences**: a failure of France is known up to a day later. The day a French input joins the model, ENTSO-E warns at once with no change to the code. The records of the runs keep what waits, since when, and what each run checked. Tests T-318 to T-320; T-266 and T-267 changed.

<a id="d-093"></a>
## D-093. The tests run in four processes at once

Date: 2026-12-22 · Step: 6.2 · Status: Active

- **Context**: the CI's tests job stops at 15 minutes (T-34). It took 12 before step 6.2 and was cut at 92 % of the tests with it (E-094). The tests run one after another; those of the daily flow live whole days (download, forecast, plan, evaluate) and take almost 9 minutes.
- **Decision**: A. `make test` shares the tests among four processes with `pytest-xdist`, a library for development only: it is not in the production image. A free process takes tests from a busy one (`--dist worksteal`). The number can be changed (`make test TEST_WORKERS=1`).
- **Alternatives**: B, raise the limit to 25 minutes (one number and T-34, but every pull request waits about 16 minutes, and longer with each step); C, two jobs in the CI, the daily flow apart (about 10 minutes and no library, but the coverage of both must be joined and the checks that `main` requires change). Making the tests themselves faster was looked at first: their time is spread over the real work of each step, with nothing big to remove.
- **Why**: the CI machine has four cores and used little more than one. Measured on a machine with four cores: the same tests and the same coverage in 6 min 41 s. It removes no test and touches no limit, and it costs nothing.
- **Consequences**: tests must not depend on each other's order, and none did. The lines of the output are mixed, so a failure is read in the summary at the end. One more development library for Dependabot to follow.
- **Correction (2026-12-22)**: 6 min 41 s was the time on another machine. In the CI the tests job takes 10 minutes, so C would take about as long; A was kept because it has fewer parts to look after. I merged [pull request 50](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/pull/50) with A in it on 22 December 2026, already knowing the corrected time.

<a id="d-094"></a>
## D-094. A warning does not train anything: the calendar goes on

Date: 2026-12-22 · Step: 6.3 · Status: Active

- **Context**: LEAR and the calibration are fitted every day, LightGBM and the network every 7 days, and their settings are tuned again every 91 (D-047, D-052, D-061). A warning (D-089, D-090) therefore finds a model at most 6 days old. The playbook expected a warning to start a training, and step 6.2 left the reaction for this step.
- **Decision**: A. Nothing is trained, tuned or switched because of a warning. The calendar goes on, the champion stays, and the warning asks a person to look for the cause.
- **Alternatives**: B, fit and tune LightGBM and the network as soon as a warning starts; C, use the fallback plan while it lasts; D, fit LightGBM and the network every day, warning or not.
- **Why**: measured on validation inside the champion (148.19 EUR/day), none of them earns more. B, at 8 dates and for 28 days each: -0.28 EUR/day [-0.97; 0.32]; on the one real warning that did not fall on a tuning day (10 May 2025), +0.04 [-1.64; 1.98]. C, on the 6 days with a warning: -1.60 EUR/day, and -2.55 with the 7-day mean. D, for LightGBM: -0.02 [-0.30; 0.29], with a MAE 0.09 EUR/MWh lower. With so few warnings a small gain cannot be ruled out, but there is no sign of one to pay for the extra parts.
- **Consequences**: the playbook's test "crossing the threshold starts a training" becomes the opposite (T-321). If a warning lasts, the way out is a new recipe that goes through D-068. The figures are in [retraining.md](retraining.md).

<a id="d-095"></a>
## D-095. The limits of "normal" are fixed for each recipe

Date: 2026-12-22 · Step: 6.3 · Status: Active

- **Context**: the limits that decide when the model or its band is out of normal come from the champion's two years of history (D-086, D-090). Markets change, so the limits can age. Those of the drift are already renewed every day (D-088).
- **Decision**: A. They are worked out once for each recipe and kept. Fitting or tuning the same recipe again does not move them. Another champion gets its own, from its own history of at least a year; until it has them nothing is judged.
- **Alternatives**: B, renew them by hand once a year; C, renew them every day with the last two years.
- **Why**: limits that move learn to accept a bad model. With limits from one year judged on the next, a healthy model gives 3 warnings with fixed limits and 3 with moving ones, but a model replaced by the naive forecast for a year is under warning on 199 days with fixed limits and on 63 with moving ones. The fixed limits barely age: 1.085 from the first year against 1.093 from the second for the relative error, and -2.83 against -4.05 EUR/day for the gain.
- **Consequences**: after a lasting change in the market the warnings may be too many; then I review the limits, or the recipe. Test T-323.

<a id="d-096"></a>
## D-096. The quarter-hour profile stays until a live year judges three written candidates

Date: 2026-12-22 · Step: 6.3 · Status: Active

- **Context**: D-044 left its profile of the last 56 days subject to review: eight weeks look arbitrary, and the sunset moves. In Madrid it goes from about 19:50 on 1 October to about 18:05 on 31 October, and the profile carries the evening ramp of the weeks before. Validation has only 61 quarter-hour days (October and November 2025).
- **Decision**: A. The champion's profile does not change. Three candidates are written now, before their evidence exists: the last 56 days recomputed every day in every member; the same with more weight on recent days (it halves every 7 days); and the same four weeks of the year before. They are compared on the live days, whose forecasts and prices are kept, and judged once there are 365.
- **Alternatives**: B, judge one candidate on the test year now (an answer in minutes, but the test year would be used a second time and to choose, against D-039 and D-069); C, change the profile now.
- **Why**: on the 61 days, against the champion's 159.34 EUR/day: without a profile -2.20 [-4.09; -0.67]; recomputed every day +0.38 [0.03; 0.95]; with more weight on recent days +1.15 [0.61; 1.84]. The last figure is optimistic, since it was picked among eight variants (those that look more at recent days gave +0.77 to +1.31), and all come from one autumn. D-068 asks for a year of days that were not used to choose. The candidate of the year before cannot be measured on validation: there were no quarter-hours before October 2025.
- **Consequences**: about 1 EUR/day may be left on the table until December 2027. A candidate that wins is a new recipe and goes through D-068, its shadow included. Test T-326.

<a id="d-097"></a>
## D-097. France as an input: measured in full, in euros, inside the champion

Date: 2026-12-23 · Step: 2.4 · Status: Active

- **Context**: with France's publication hours measured (D-076, D-077) and its history from 2015 loaded, France could enter the forecast. What is known before the plans is little: the French prices of D, the border capacity of the delivery day and yesterday's nuclear generation. France's own forecasts for the delivery day arrive in the afternoon. A first look with LightGBM on fixed settings changed the MAE by +0.07 to +0.15 EUR/MWh in the official plan, within noise. In the working notes this decision was called D-101 (E-097).
- **Decision**: A. A group `france` of 7 features in the catalogue, off in the base models like `portugal`; a LightGBM recipe with it for each plan, the same as the champion's member but for the inputs; the champion with that LightGBM swapped in, calibrated as the champion, and judged as a challenger by D-068 on validation (`make france`).
- **Alternatives**: B, stop at the first look and write it down (no code, but fixed settings could hide a gain); C, A plus a network with France (about 9 more hours of computing for a group that LightGBM, the best at using extra inputs, did not use).
- **Why**: only the whole measure answers in euros, and a negative answer is worth having. Result: in the official plan France costs -0.45 EUR/day [-0.72; -0.17] (MAE 11.66 against 11.54); in the fallback plan -0.15 [-0.69; 0.47], with LightGBM alone better (16.69 against 17.05 EUR/MWh) but no gain in the champion. Neither passes D-068, so the champion stays. The figures are in [france.md](france.md).
- **Consequences**: the group and the two recipes stay, never candidates, to repeat the measure. The daily flow keeps downloading France (the offered capacity is a source of the official plan, and D-077 keeps a history of the forecasts). The French history is not uploaded to the flow's storage, since no model in production uses it. Tests T-328 to T-336.

<a id="d-098"></a>
## D-098. The daily computing stays on GitHub Actions; AWS keeps the state and the clock (C-16, part 3)

Date: 2026-12-23 · Step: 7.1 · Status: Active

- **Context**: step 7.1 decides what goes to AWS at no cost. The state (D-070) and the clock (D-078) are there; the computing runs on GitHub Actions, free for a public repository. D-070 left Lambda for F7 because it stopped at 15 minutes; AWS now allows 30. Measured on 21 and 22 December 2026: an evening takes 9 to 21 minutes, a morning about 22 of work and more than an hour of waiting.
- **Decision**: A. The computing stays on GitHub Actions. F7 closes the money leaks, limits what the account can spend and proves that everything can be destroyed and created again.
- **Alternatives**: B, Lambda (the whole flow in AWS and no GitHub token in the clock; but the morning split in pieces, the longest evening at 21 of 30 minutes, about 435,000 GB-seconds a month against 400,000 free, and the week of acceptance repeated); C, Fargate (the same image and no time limit, but no free tier: between 5 and 14 $ a month with 4 cores, against the zero cost rule).
- **Why**: I chose A: the models and the euros are the same in the three, and A costs cents and adds nothing to maintain.
- **Consequences**: the clock still needs its GitHub token. The 30 minutes of Lambda were read in search results of AWS's pages, not checked in the account. Design in [aws.md](aws.md).

<a id="d-099"></a>
## D-099. One compressed snapshot of the state, so that a run does not read it file by file

Date: 2026-12-23 · Step: 7.1 · Status: Active

- **Context**: each run starts on an empty machine and copies the state from S3 one file at a time (E-102): 4,945 files on 22 December 2026, about 200 more each day, six runs a day. Reads are billed by number, not by size: 0.36 $ a month today, about 5.6 $ in a year, with about 26 minutes of download in each run.
- **Decision**: A. At its end each run also saves one compressed file with the whole state, and the next one opens it and then syncs only what differs. The loose files stay in the bucket and are the truth; the snapshot is a shortcut. A snapshot that is missing, damaged or cannot be saved changes nothing: the run copies file by file, as before.
- **Alternatives**: B, one package per closed month and the current month loose (a closed package is never touched again, but up to about 6,200 loose files, about 0.20 $ a month and a monthly task that can fail); C, copying only the recent downloads (the smallest change, but forecasts, reports and records pile up too, and the daily check that the original files are intact, R-18, would stop seeing the old ones).
- **Why**: I chose A: it is the only one that stops the reads from growing. Tried on the state of 20 December: 4,601 files fit in 23 MB, packed in 1.4 seconds and opened in 0.2, identical.
- **Consequences**: the sync after the snapshot must use `--exact-timestamps`: tried against a simulated S3, the default options kept the old version of a file that changed without changing size, as a SQLite database can. The role needs a new area of the bucket, so I run the bootstrap again. Listing the files still grows with their number (about 0.15 $ a month in a year). Nothing is merged before the live checks T-256 and T-327 pass.

<a id="d-100"></a>
## D-100. A closed list of services and one region for the project's AWS account

Date: 2026-12-23 · Step: 7.1 · Status: Active

- **Context**: the budget of D-075 warns by email with 8 to 12 hours of delay and stops nothing. If someone got into the account and started expensive machines, the email would come after the spending.
- **Decision**: B. A service control policy on the project's account, set from the management account: only the services the project uses, only in Stockholm. The budget stays.
- **Alternatives**: A, only the budget (nothing to do, and no limit at all in case of theft); C, a budget action that takes the flow's permissions away at 1 $ (automatic, but hours late, no obstacle to someone with another access, and it would stop the battery for a dollar).
- **Why**: I chose B: it is the only one that acts before the money is spent, and it asks for no upkeep.
- **Consequences**: I apply it once from the management account, right after a run of the flow and with the way back at hand. A new service means a longer list. S3 has to be allowed, so a fault of the project's own flow is watched by the limits of D-099 and T-251, not by this list.

<a id="d-101"></a>
## D-101. Destroying and creating again is rehearsed with a copy in the same account

Date: 2026-12-23 · Step: 7.2 · Status: Active

- **Context**: the playbook asks to show that one command destroys everything in AWS and another creates it. The real bucket keeps the live history and the registry of models. The recipe created everything from nothing on 20 and 21 December 2026, but nothing has ever been destroyed.
- **Decision**: A. The same recipe creates a second set in the same account with another name and the clock off; the state is copied to it, the flow reads it, and it is destroyed and swept. Destroying always saves and checks a copy of the state first and asks for the exact name typed by hand.
- **Alternatives**: B, destroying and creating the real one in a night (the most complete test, but a failure costs plans or the live history); C, a new AWS account (it tests GitHub's login too, but I would have to create it and close it, and AWS keeps it suspended for about 90 days).
- **Why**: I chose A: it shows what was asked without risking the history.
- **Consequences**: GitHub's login is not rehearsed, because an account holds only one provider for GitHub and the copy uses the real one; it was created from nothing with this recipe on 20 December. The names of the real resources must not change when the recipe learns to make a copy: Terraform would replace the bucket.

<a id="d-102"></a>
## D-102. The public demo is the page on GitHub Pages

Date: 2026-12-29 · Step: 7.3 · Status: Active

- **Context**: step 7.3 asks for a link for LinkedIn that shows the system working every day, with a maximum cost guaranteed even if it goes viral. The public page (D-079, C-17) already does most of it; D-079 left open moving it to AWS in this step. A visit weighs 29 KB as it travels.
- **Decision**: A. The demo stays on GitHub Pages. The step adds what was missing: what a pasted link shows, a proof that visits compute nothing, the maximum cost written and checked, and that a stranger cannot start any job with keys or AWS.
- **Alternatives**: B, S3 behind CloudFront (AWS serving a site; its free flat plan has no overage charges, but accounts on the free tier are left out and it was not confirmed whether the project's account qualifies, and the closed list of D-100 would have to be opened); C, a live API on Lambda (it answers questions of one's own, but every visit spends and it has to be protected from abuse).
- **Why**: I chose A: it meets the goal, cannot produce an invoice and needs no upkeep. AWS already does real work in the project: it keeps the state and starts the flow (D-098).
- **Consequences**: the page itself does not show AWS; [aws.md](aws.md) does. The look of the page and the image of the preview come at the end of the project, as decided on 22 December. T-277 allows only HTML, JSON, CSS and JS, so an image or a font of the project's own will need a change of that test.

<a id="d-103"></a>
## D-103. The public site has five pages, its own fonts and image, and reads a day only when asked

Date: 2026-12-30 · Step: 8.2 · Status: Active

- **Context**: the page of D-079 worked, but it was a long report for someone who already knew the project, and it is what I show with my CV. D-102 left its look for the end. The site has to present the project, be understood by someone who does not know the electricity market, update itself every day and keep all the days, still at 0 €.
- **Decision**: five pages in one menu (Home, How it works, Day by day, Monitoring and Beat the model) and a page for each day, in English, all built by the daily flow. Three open fonts (Fraunces, Inter and Caveat) and the image of a shared link are kept in the repository and served from the same site. The calendar and the game read the file of a day when the visitor asks for it. Charts and drawings are still SVG written by the project's code (D-081).
- **Alternatives**: for the structure, one long page (nothing to look for, but the live results were lost at the bottom) or the monitoring as a page apart outside the menu (D-091; as good as the others, it belongs with them). For the fonts, Google Fonts (nothing to keep, but every visit would be told to a third party and the page would depend on another site) or the fonts of each computer (0 KB, but another look in each one). For the days, all of them inside the page (no request, but it grows without end and the game would carry the answers). For the charts, a library (more kinds of chart, but hundreds of KB).
- **Why**: I chose the structure and the look sketch by sketch, on a canvas with real data, before a line was changed here. Everything in one site keeps what D-102 promises: files already written, nothing that can send an invoice, nothing told to anyone.
- **Consequences**: a first visit weighs 84 KB instead of 29, and its limit goes from 60 to 120 KB: GitHub's 100 GB a month allow 830,000 visits instead of 1.6 million (T-358). Only those fonts and that image may be published besides HTML, JSON, CSS and JS (T-277), and a script may read only files of the same site (T-279, T-357). Numbers written by hand grow old in silence, so each one is compared with its document (T-368). The site is tested in a real browser, with Playwright and the Chrome of the machine, as development tools only: the image of the project does not change.

<a id="d-104"></a>
## D-104. The README is made of pictures drawn from the site, and each part of the delivery has its own workflow

Date: 2026-12-30 · Step: 8.2 · Status: Active

- **Context**: the README was a long list of documents and commands, and it is the first thing someone who comes from my CV reads. GitHub gives a README neither fonts nor colours nor boxes. The delivery of the image and the recipe of AWS were jobs of the CI, and GitHub draws one badge for each workflow, so they could not be seen from outside.
- **Decision**: every title and block of the README is a picture with its text beside it for who cannot see it, a wide version and one for a phone; only commands and folded details are text. A script draws them with the style of the site (`make readme-images`) and takes from its pages the blocks both have. The picture of the day is drawn by the daily flow and published with the site, so the README changes every day without a commit. Nine numbered sections, first who made it and how. The delivery (`cd.yml`), the recipe of AWS (`infra.yml`) and a daily look at the published site (`site.yml`) are workflows of their own, each with its badge.
- **Alternatives**: for the look, plain Markdown (light and easy to change, but without any look of its own) or pictures only for the first block (the rest would not match). For the picture of the day, a copy kept in the repository (it would grow old, or need a commit of a robot every day) or a service that draws images from an address (a third party on the first thing that is seen). For the badges, only the three workflows there were (nothing to move, but the delivery stays hidden) or a service of badges for each job (a third party again).
- **Why**: I chose the look sketch by sketch, as for the site (D-103), and the same style in both makes them one thing. With the figures taken from the same pages there is one place to change them.
- **Consequences**: a change in the style or in a shared block asks for `make readme-images`, and a test says so (T-376); the pictures weigh 1.5 MB. The delivery starts when the CI ends, and GitHub gives such a workflow the permissions of `main` whoever started the CI: it asks for a CI that passed, by a push, to `main`, of this repository, and builds the commit that was checked (T-381). It no longer waits for the recipe of AWS, which does not touch the image. GitHub keeps a copy of the images of a README, so the picture of the day may arrive some minutes after the site.

<a id="d-105"></a>
## D-105. Each page of the public site tells the browser to run and ask for only its own files

Date: 2026-12-30 · Step: 8.2 · Status: Active

- **Context**: the public site is a set of files, without a server, users, forms or cookies, and a review of its security found no fault. Still, everything rested on one barrier: that the code which writes the pages never lets in anything foreign. If a script slipped into a page one day, by a mistake or by a value that is not what it seems, the browser would run it.
- **Decision**: every page carries a content rule (Content Security Policy) before it loads anything: scripts, styles, fonts, images and requests only from the same site, no script written inside a page, and no form. The site is not published if a page lacks the rule or has a script written inside.
- **Alternatives**: leave it as it was (nothing to maintain, and the risk is low, but a single barrier), or send the rule as a header of the server, which can also forbid other sites from showing the page inside theirs (GitHub Pages does not let a project send its own headers, and changing the host would undo D-102).
- **Why**: I chose the second barrier because it costs nothing and changes nothing for the visitor: before writing it, it was tried on the published site, where the pages, the diary and the game worked the same and a script added on purpose was blocked.
- **Consequences**: a video, a counter of visits or anything else from another site will need a change of the rule, which is then a decision and not an accident. Styles written inside the page are allowed, because the drawings carry their positions there; a style cannot run anything. The rule does not stop another site from showing a page inside its own, which here has nothing to gain: there is no session to use and no button that does anything outside the page.

<a id="d-106"></a>
## D-106. The project takes any later uv; the CI, the image and the scripts keep one pinned version

Date: 2026-12-30 · Step: 8.1 · Status: Active

- **Context**: D-023 closed the range of uv that the project takes (`>=0.13.12,<0.14`), so that the image, the CI and my machine used the same series. When uv 0.14 came out, nobody from outside could install the project any more (E-106).
- **Decision**: `required-version` has no upper limit. The version that builds the image and runs the CI and the scripts of `infra/` is still one, pinned, the same everywhere. This corrects D-023 only in what is asked of the machines of others.
- **Alternatives**: move everything to 0.14 and keep the limit (everyone has exactly the version that is checked, but it breaks again with 0.15 and asks for care after the project is closed).
- **Why**: I chose the one that needs no maintenance. What is delivered is still built and checked with one known version, and what is installed is fixed by `uv.lock`, not by uv. It was tried with uv 0.14.0: it installs the project and accepts the lock file as it is.
- **Consequences**: a future uv may bring a change that the project does not support; whoever finds it can install the pinned version. Dependabot, which uses the latest uv, can read the project again.

<a id="d-107"></a>
## D-107. The README has a video of one day of the system, kept by GitHub outside the repository

Date: 2027-01-01 · Step: 8.3 · Status: Active

- **Context**: the README is made of still pictures (D-104), and what the system does is a sequence: the data arrive, the prices are forecast, the battery gets its plan and hours later it is known how much it earned. Few people read nine sections to put that together.
- **Decision**: a video with sound, of three and a half minutes, right under the first block and before the first section. It follows one real day, 28 December 2026 and its plan for the 29th, and ends with how the system watches itself, how new models try to win and the result of the test year. The file is an attachment of GitHub, which plays it inside the README; its title is one more picture of `make readme-images`, without a number because it is not a section.
- **Alternatives**: the file inside the repository (every clone would carry 10 MB for ever, and GitHub shows it as a link and not as a player), a video site (a third party, with its cookies and its advertising, on the first thing that is seen) or a moving image (no sound, no pause and far heavier for the same seconds).
- **Why**: I chose the only way that plays in the page without a third party and without weight in the repository. It is the same place as in my credit risk project, so whoever comes from one knows the other.
- **Consequences**: GitHub accepts 10 MB at most, which sets how much the picture is compressed. The video does not change by itself: its figures are of dates that are over, and it says which. The attachment has an address that nobody can rewrite, so a new version is a new address in the README. GitHub starts its player without sound, and that is why the title says to turn it on.
