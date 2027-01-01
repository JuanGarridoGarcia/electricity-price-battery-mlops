# Technical document

The full detail of the project, one section per step of the playbook: what was built, which decisions and errors came up, which tests cover it and how the step was checked. The [README](../README.md) is the short version; this is the manual. Format decided in [D-022](decisions.md#d-022).

Related documents: [problem and metrics](problem.md), [reference battery](battery.md), [decision strategies](strategies.md), [euros of every forecast](euros.md), [data audit](data_audit.md), [decision log](decisions.md), [error log](errors.md), [test catalogue](tests.md).

## Contents

1. [Tracking sheet](#1-tracking-sheet)
2. [F0 Framing](#2-f0-framing) (steps 0.1 to 0.3)
3. [F1 Foundations](#3-f1-foundations) (steps 1.1 to 1.4)
4. [F2 Data](#4-f2-data) (steps 2.1 to 2.5)
5. [F3 Forecasting](#5-f3-forecasting) (steps 3.1 to 3.7)
6. [F4 Decision](#6-f4-decision) (steps 4.1 to 4.5)
7. [F5 Production](#7-f5-production) (steps 5.1 to 5.3, done)
8. [F6 Monitoring](#8-f6-monitoring) (steps 6.1 to 6.3)
9. [F7 AWS](#9-f7-aws) (steps 7.1 to 7.3, in progress)
10. [F8 Closing](#10-f8-closing) (steps 8.1 to 8.3, done)

---

## 1. Tracking sheet

Status of every step of the playbook, updated in every pull request (test T-40). Statuses: Pending, In progress, Done, Not applicable (with its reason).

| Step | Status | PR | Notes |
|---|---|---|---|
| 0.1 Problem, decision and metrics in euros | Done | #1, #2 | D-003 to D-006; #2 translated the repository into English |
| 0.2 Data audit and "what is known when" | Done | #4, #15 | D-012 to D-014, D-031; E-004, E-005, E-016; T-01 to T-15 approved. #15 added the publication calendar of three days and D-031 (decision time), which supersedes D-004 |
| 0.3 Reference battery and the rules of the game | Done | #3 | D-007 to D-011. Done before 0.2, while the ESIOS token was on its way |
| 1.1 Repository, environment and code quality | Done | #5 | D-015 to D-017; E-006 to E-008; T-14, T-16 to T-22 |
| 1.2 Docker and docker compose | Done | #6 | D-018, D-019; T-23 to T-30 |
| 1.3 CI and supply chain security | Done | #7, #10, #12 | D-020, D-021, D-023; E-009, E-010; T-31 to T-35, T-43. Ruleset of `main` set on 5 Dec 2026; #12 moved uv to 0.13.12 everywhere |
| 1.4 Documentation skeleton | Done | #11 | D-022; T-36 to T-42 |
| 2.1 Idempotent daily ingestion | Done | #13 | D-024 to D-027; E-011 to E-014; T-44 to T-56 with T-02, T-05, T-10, T-13 and parts of T-09, T-12 |
| 2.2 Data validation | Done | #14 | D-028 to D-030; E-015; T-58 to T-64 with T-01, T-03, T-04, T-06 and part of T-11 |
| 2.3 Store with knowledge time | Done | #16, #18 | D-032 to D-034; E-017 (logged in #18); T-65 to T-72 with T-07, T-08, T-15 and the decision-time parts of T-09, T-11, T-12. France from ENTSO-E (extension of 2.1 to 2.3, after measuring its publication hours): D-076, D-077; E-068 to E-071; T-257 to T-268 |
| 2.4 Features without leakage | Done | #17, #18 | D-035, D-036; E-018, E-019 (logged in #18); T-73 to T-86. France as an input (after loading its history from 2015): D-097; E-097, E-098; T-328 to T-336, T-85 extended. Result in [france.md](france.md) |
| 2.5 Exploration guided by the decision | Done | #18 | D-037, D-038; T-87 to T-89. Conclusions in [exploration.md](exploration.md) |
| 3.1 Rolling-origin backtest | Done | #19 | D-039 to D-041; E-020 to E-022; T-90 to T-102. Engine, naive baseline and [backtest.md](backtest.md) |
| 3.2 Baselines and tracking | Done | #20 | D-042, D-043; E-023 to E-027; T-103 to T-111 and the new T-26 budget. Weekly, mixed and probabilistic naive baselines, quantile scores, MLflow |
| 3.3 Strong classical models | Done | #21 | D-044 to D-048; E-028 to E-034; T-112 to T-124 and T-96 extended. LEAR, quantile LightGBM, quarter-hour profile, Diebold-Mariano |
| 3.4 PyTorch model | Done | #22, #23 | Test coverage first, in its own pull request (#22: D-049; E-035, E-036; T-125 to T-129 and T-30 changed). The network: D-050 to D-053; E-037 to E-042; T-130 to T-142. Quantile MLP in PyTorch, LightGBM ablation, combinations |
| 3.5 Probabilistic calibration and scenarios | Done | #24 | D-054, D-055; E-043, E-044; T-143 to T-155. Conformal recalibration of the intervals, empirical-copula scenarios of whole days, windows of 56 and 182 days |
| 3.6 Model tests and explainability | Done | #25 | D-056 to D-058; E-045 to E-047; T-156 to T-168. Model tests by segment, behaviour tests, explanations (TreeSHAP, integrated gradients by hand), [model card](model_card.md) |
| 3.7 Forecast model registry | Done | #26, #27 | Faster Docker job first, in its own pull request (#26: D-059; E-048; T-169, T-170). Registry (#27): D-060, D-061; E-049 to E-052; T-171 to T-185. [registry.md](registry.md) |
| 4.1 Battery model and optimiser | Done | #28 | D-062; E-053, E-054; T-186 to T-194 (T-87 to T-89 kept). One formulation for forecasts and perfect foresight, battery scenarios, [battery.md](battery.md#6-the-daily-optimiser-step-41) |
| 4.2 Baseline decision strategies | Done | #29 | D-063, D-064; E-055, E-056; T-195 to T-203. Fixed rule, naive and 7-day mean on validation and diagnostic; test period in step 4.5 (D-064). [strategies.md](strategies.md) |
| 4.3 Decision backtest in euros | Done | #30, #31 | D-065, D-066; E-057, E-058; T-204 to T-219. Results kept in the project folder (#30); every forecast in euros on validation, both plans: the mean of LEAR, LightGBM and the network makes 148.19 EUR/day (94.2 % of the ceiling, official). [euros.md](euros.md) |
| 4.4 Deciding with uncertainty | Done | #32 | D-067; E-059 to E-061; T-220 to T-230. Planning on the scenarios (mean or CVaR) earns no more than the point forecast on validation: production keeps the point plan. [uncertainty.md](uncertainty.md) |
| 4.5 Promotion rules for forecast and strategy | Done | #33 | D-068, D-069; E-062, E-063; T-231 to T-238 (T-176 replaced by T-231). The challenger's rule in euros, the first champion (the mean of LEAR, LightGBM and the network, calibrated on 182 days) and its one run on the test period. [promotion.md](promotion.md) |
| 5.1 Orchestrated daily flow | Done | #34, #36, #39, #43, #47, #63, #70 | D-070 to D-075, D-078, D-084; E-064 to E-067, E-072 to E-074, E-079, E-080, E-101, E-105, E-108; T-239 to T-256, T-269 to T-271, T-290, T-339, T-340, T-361 to T-364, T-389 to T-392 (T-32, T-34, T-246, T-249, T-250, T-252, T-256 changed). The `daily` command on GitHub Actions with its state in S3, the AWS bootstrap, a clock in AWS that starts it on time, a week live. [daily.md](daily.md) |
| 5.2 API and public dashboard | Done | #44 | D-079 to D-081; E-075 to E-078; T-272 to T-283 (T-14, T-32 changed). A static page and read-only JSON API on GitHub Pages, rebuilt by the daily flow after each slot; first published on 22 Dec 2026. [public_page.md](public_page.md) |
| 5.3 Published image and CD | Done | #46, #47 | D-082, D-083, D-085; E-081 to E-083; T-284 to T-289, T-291 (T-31, T-32, T-33, T-34 changed). Each merge publishes a checked image to GHCR (`sha-<7>`, `<date>-<7>`, `main`) and the daily flow runs inside it. [delivery.md](delivery.md) |
| 6.1 Daily metrics and drift | Done | #48 | D-086 to D-088; E-084 to E-088; T-292 to T-305. Every evening the live days are scored against the simple strategies over 7 and 28 days, the champion's inputs are watched for drift and the flow for its health. [monitoring.md](monitoring.md) |
| 6.2 Dashboards and alerts | Done | #50 | D-089 to D-093; E-089 to E-094, E-100; T-306 to T-320, T-337, T-338 (T-240, T-248, T-266, T-267, T-272, T-277, T-278, T-297 changed). An issue when the model or its band is out of normal three days in a row, a monitoring page on the public site, and failed downloads that warn only if they matter. [monitoring.md](monitoring.md) |
| 6.3 Recalibration and retraining | Done | #51, #57 | D-094 to D-096; E-095, E-096; T-321 to T-327. The calendar trains the models and a warning does not; fixed limits for each recipe; three candidates to the quarter-hour profile, written before the live year that will judge them; a training with years missing is refused. The first weekly training of the live flow, on 28 December 2026, is written down. [retraining.md](retraining.md) |
| 7.1 AWS design and review of money leaks | In progress | #58 | D-098 to D-100; E-102. What runs where, every resource, the money leaks and the cost a month. [aws.md](aws.md) |
| 7.2 Infrastructure as code | In progress | #58, #59 | D-101. One command creates, another destroys and sweeps, and a copy to rehearse with. [aws.md](aws.md#6-destroying-and-creating-again-d-101) |
| 7.3 Live public demo | In progress | #60 | D-102. The public page is the demo: what a pasted link shows, and a maximum cost of 0 € by design. [public_page.md](public_page.md#5-if-the-link-goes-viral-step-73-d-102) |
| 8.1 End to end and reproducibility | Done | #67 | D-106; E-106, E-107; T-387, T-388. The README followed on an empty folder, up to the figures of a published backtest |
| 8.2 Final documentation | Done | #61, #64, #65, #66 | D-103 to D-105; T-365 to T-386. Every document revised in wording and links (#61); the public site with its five pages (#64); the README, its picture of the day and a workflow for each badge (#65); the content rule of the site (#66) |
| 8.3 Video, CV and profile | Done | #71, #72 | D-107; E-109; T-393, T-394. The video of the README: one real day of the system, in three and a half minutes. The short video for LinkedIn and the notes for the CV are kept outside the repository |

---

## 2. F0 Framing

The question of the phase: which problem, measured how, with which data and which battery.

### Step 0.1 Problem, decision and metrics in euros

- [problem.md](problem.md): the problem in one sentence, who decides what and when, assumptions, metrics, baselines, constraints and risks.
- Decisions: 96 quarter-hours (D-003), decision at 10:00 Madrid with a shadow forecast at 11:30 (D-004, superseded by D-031 in step 0.2), euros decide (D-005), market prices without network charges or taxes, plus a 7 % tax scenario (D-006).
- Evidence: `analysis/f0/`, exploration with real OMIE prices (for example, deciding per quarter-hour earns 5.3 % more than per hour with perfect foresight).
- Errors found while exploring: E-001 (Open-Meteo limit per shared IP), E-002 (ESIOS anti-bot layer), E-003 (OMIE files republished as a higher version).
- Check: my review of pull request #1; #2 translated every document into English.

### Step 0.2 Data audit and "what is known when"

- [data_audit.md](data_audit.md): sources, terms of use, when each value is known, quality checks, publication calendar and market regimes. Scripts and notebook in `analysis/f0/audit/`.
- Decisions: OMIE, ESIOS, MIBGAS gas and ENTSO-E as sources, without Open-Meteo (D-012); keep all history and choose the window on a validation period (D-013); ESIOS cross-checks OMIE and is the fallback price (D-014); fallback plan at 10:00 and official plan from 11:00 with REE's forecasts (D-031, supersedes D-004).
- Errors: E-004 (period count ignored clock changes), E-005 (read timeout on long ESIOS downloads), E-016 (D-014 stated a publication order that the probes contradict).
- Tests: T-01 to T-15 approved for F2; T-14 (no raw data in the repository) written in step 1.1.
- Publication calendar: REE's next-day forecasts are stamped 10:50 Madrid every day (Saturday 5 to Monday 7 December 2026) and can be read by 11:00, after the 10:00 decision time of D-004, so D-031 superseded it (pull request #15).

### Step 0.3 Reference battery and the rules of the game

- [battery.md](battery.md): the asset, how the euros of a day are computed, seven cases calculated by hand (candidates for the tests of step 4.1) and the simplifications.
- Decisions: a stand-alone battery (D-007) of 1 MW and 2 MWh with a 4-hour scenario (D-008), 15 €/MWh degradation and 88 % efficiency (D-009), empty at midnight (D-010), at most 2 cycles a day (D-011).

---

## 3. F1 Foundations

The question of the phase: on which technical base. Every later step relies on it: one command installs everything, one command checks everything, and the CI repeats it on every pull request.

### Step 1.1 Repository, environment and code quality

- uv with a lock file and Python 3.14 (D-015); package `electricity_battery` in `src/`; PyTorch CPU from its own index. polars in system code (D-016). What was reused from `credit-risk-mlops` and how (D-017).
- Quality: ruff, strict mypy, strict pytest (a warning is an error), branch coverage with two floors of 90 % (the total, and the lines each pull request changes, by `diff-cover`; D-049); pre-commit with gitleaks, nbstripout and no commits to `main`. `analysis/f0` stays as it was run, outside lint and type checks.
- Errors: E-006 (PyTorch files on a second host), E-007 (the ruff hooks rewrote the F0 evidence), E-008 (pip-audit and the `+cpu` label).
- Tests: T-14, T-16 to T-22.
- Check on a clean clone: `make install` 11 s, `make check` 39 s.

### Step 1.2 Docker and docker compose

- Data store: Parquet files queried with DuckDB, no server (D-018).
- Image: `python:3.14-slim` pinned by digest, built in stages, non-root user; one compose service that runs a job and ends; only the two tokens are passed in (D-019). Command line `electricity-battery version | check-store`.
- Tests: T-23 to T-30 (non-root, no `.env` in the build, size under 2.5 GB, the store works in a container, compose, the unit tests inside the test image).
- Check on a clean clone: image 2.08 GB; `make up` 83 s; `make test-integration` 83 s.

### Step 1.3 CI and supply chain security

- `ci.yml` (since step 8.2 the delivery and the recipe of AWS are in `cd.yml` and `infra.yml`, D-104): four parallel jobs on every pull request and every push to `main` (quality, tests, secrets, docker), budget about 5 minutes, each job stopped at 15 (D-020). `security.yml`: pip-audit and Trivy every Monday and when what they scan changes. Dependabot weekly. Actions pinned by commit, images by digest.
- Base image vulnerabilities: wait for the official image, with exceptions that expire (D-021); pip removed from the runtime image.
- Errors: E-009 (the docker job built the image twice and went over budget); E-010 (gitleaks let about 1 random ENTSO-E token in 12 through; found on `main` after merging #7 and fixed in #10 with rules by shape in `.gitleaks.toml`).
- Tests: T-31 to T-35.
- Check (pull request #7): with a deliberate lint error the quality job failed; without it every job passed. The first warm run of the docker job took 7 min 17 s (E-009); after the fix the whole CI took about 2.5 minutes.
- First Dependabot updates (#8, #9): uv 0.13.12 moved into every place at once instead (D-023, #12), with test T-43 keeping the image, the workflows, `uv_build` and `required-version` in step.
- Dependabot #35 (14 Dec 2026) moved only the uv image, to 0.13.14, so T-43 would stop it; uv moved to 0.13.15, the newest patch, in the image and in `UV_VERSION` of the three workflows (`ci.yml`, `security.yml`, `daily.yml`) instead. `uv.lock` did not change and `required-version` keeps accepting the whole 0.13 series.
- Ruleset of `main`, set on 5 Dec 2026: changes only through a pull request (no approval required: GitHub does not let an author approve their own), the four CI jobs required with the branch up to date with `main`, no deletion, no force push, nobody can bypass it.

### Step 1.4 Documentation skeleton

- `README.md`: the showcase (what it is, how to run it, status, authorship, data sources with their terms, the earlier project).
- `docs/technical.md`: this document.
- `docs/decisions.md` and `docs/errors.md`: index plus one card per entry, with a status (D-022). D-001 to D-021 and E-001 to E-010 were converted with their text unchanged, checked by a one-off script in the pull request.
- `docs/tests.md`: the catalogue, kept in step with the code by T-17.
- Tests: T-36 to T-42 (the logs are well formed, supersessions agree both ways, a merged decision is never rewritten, the tracking sheet is complete, internal links work, the README has its minimum).
- Check: my review of the pull request.

---

## 4. F2 Data

The question of the phase: do the data arrive right every day, and is it recorded what was known when? One pull request per step (D-024); ENTSO-E joins in a pull request of its own once its token is in the environment.

### Step 2.1 Idempotent daily ingestion

```
 OMIE, ESIOS, MIBGAS  --(clients: retries, spacing, token only in a header)-->
   data/landing/<source>/<year>/<request>__<download time>.<format>.gz   bytes as received, never modified
   ...and a .card.json beside each: source, URL, UTC download time, SHA-256, size
     --(readers: format only, never guessing)-->
   data/raw/<table>/year=<year>/part.parquet                             omie_prices, esios_values, mibgas_gas
     --(make data-push / data-pull)-->  private project folder in the cloud (landing files only)
```

- Code: `src/electricity_battery/ingest/` (`sources.py` clients, `readers.py`, `landing.py`, `tables.py`, `pipeline.py`, `datacopy.py`); commands `make ingest DATE=...`, `make backfill FROM=... TO=...`, `make raw`, `make data-pull`, `make data-push`, and `electricity-battery delete-day --date ...`.
- What is loaded: OMIE day-ahead prices of Spain and Portugal (yearly zips for 2018 to 2022, daily files from 2023, E-012); ESIOS price for Spain (600, from 2014) and REE's fixed D+1 forecasts of demand, wind, solar PV and wind + PV (1775, 1777, 1779, 10358, from 2019), asked a year at a time; MIBGAS day-ahead gas `GDAES_D+1` (Excel 2015 to 2020, CSV from 2021; changed in step 2.2 by D-030: Excel for every closed year). REE's rolling forecasts are not loaded: they only make sense as hourly snapshots, which depend on the review of the decision time (D-004).
- Decisions: raw data as bytes plus a Parquet table rebuilt from them (D-025); a copy of the landing files in the project folder between work sessions (D-026); one Parquet file per year, written safely under a lock (D-027).
- Results (D-065): the backtest runs and the decision results (`backtests/` and `decision/` of `DATA_DIR`) are kept in the project folder (`datos/resultados/`) with `make results-push`; the commands that compute them push on their own, a backtest also every 10 minutes while it goes. A new machine starts with `make data-pull results-pull`. Code `src/electricity_battery/results.py`.
- A raw table keeps what was received: identical values downloaded again change nothing, so loading twice is a no-op (T-13); a revision keeps both versions with their download times, and step 2.3 chooses what counted at each hour. For OMIE, `latest_omie_prices` uses the highest file version of each day and records it (T-02).
- Finding on MIBGAS: the price of the yearly CSV files is the closing price of the day ("Last Daily Price" in the Excel files, equal to the cent on every day of 2021); the Excel files also give the weighted average ("Daily Reference Price"), which differs by up to 16 €/MWh. Both are kept (`last_price`, `reference_price`); which one the model uses is decided with the features (step 2.4). The disclaimer sheet of the Excel files states that public and free information may be used freely if its original content is respected.
- Errors: E-011 (a new cloud machine with uv 0.11; fixed with a setup script for the environment), E-012 (no OMIE daily files before 2023), E-013 (gitleaks took an OMIE file name in a test for a key), E-014 (a unit test read the Makefile, absent from the test image). E-002 and E-003 got their update: the ingestion retries ESIOS and handles OMIE versions.
- Tests: T-44 to T-56, plus T-02, T-05, T-10, T-13 and the reader parts of T-09 and T-12; T-15 moved to step 2.3. Unit tests use made-up files and cannot open a network connection (T-55); `make test-network` downloads one real day from each source.
- Full backfill (6 Dec 2026, about 50 minutes, mostly OMIE's daily files at 1.3 s each): OMIE 2018 to 7 Dec 2026, 109,491 prices; ESIOS 422,763 values (price from 2014, the four forecasts from 2019, hourly); MIBGAS December 2015 to 7 Dec 2026. No missing day and no day with the wrong number of periods; rebuilding the raw tables from the landing files gives byte-identical files (34 files, 5 s). Landing files: 1,500, 20 MB; raw tables 3.3 MB. Copied to the project folder with `make data-push`. Along the way OMIE answered 503 or reset the connection on 3 days and ESIOS's anti-bot page appeared a few times: the retries and a second run of those days loaded them all. The background process stopped once with the machine's session, halfway through ESIOS; since loads are idempotent, the rest was run again by source.

### Step 2.2 Data validation

```
 raw tables --(views: OMIE highest version, ESIOS latest download, gas workbook over CSV)-->
   19 rules (pandera) --> findings: rule, level, series, day, rows, first example
     --> data/quality/reports/validation_<UTC time>.json   every run
     --> data/quality/quarantine.parquet                   critical findings by series and day
     --> exit code 1 for the daily load if anything is critical
```

- Code: `src/electricity_battery/quality/` (`rules.py`, `views.py`, `limits.py`, `validate.py`); commands `make validate FROM=... TO=...`; `make ingest` and `make backfill` validate what they loaded.
- Decisions: pandera (D-028); critical rules stop the day, warnings report, a backfill quarantines by series and day (D-029); gas from MIBGAS's workbook for closed years and the CSV for the current year (D-030).
- Rules, thresholds and reasons: [data_validation.md](data_validation.md). The thresholds were set on the full history: it validates in 2.5 s with no critical finding and 41 warnings (15 gas jumps, 26 gas days without trades).
- Error: E-015 (MIBGAS's 2021 CSV had no price for 1 January to 1 February 2021; fixed by D-030).
- Two changes from the approved list, both found while running the rules on the real history: a gas day without a price is a warning (rule R-19) and not a critical missing value, because those are days without trades (26 in 2015 to 2019) and approved test T-09 already says that the last price is carried; and R-06 (missing values) covers electricity prices and forecasts.
- Tests: T-58 to T-64, plus T-01, T-03, T-04, T-06 and the "no missing day" part of T-11; the part of T-11 at decision time waits for the decision on missing data at decision time, after the review of D-004.

### Step 2.3 Store with knowledge time

```
 raw tables + quarantine
   --(first value of a period: calendar hour of D-032; a later, different value: its download)-->
   data/clean/observations.parquet     one long table (D-033), version label in its metadata (D-034)
   data/clean/reports/clean_<UTC time>.json   rows per series, revisions, flagged and left-out days
     --(clean/query.py: as_of, price_at, gas_at, missing_at, inputs)-->  backtest and daily run
```

- Code: `src/electricity_battery/clean/` (`calendar.py` series and hours, `table.py` build and version label, `query.py` the only reader); commands `make clean-data` (`electricity-battery build-clean`) and `make inputs DATE=... PLAN=official|fallback` (what a plan may use, as known at its hour). `make ingest` and `make backfill` rebuild the clean table after validating; the daily load also reports values still missing after their calendar hour.
- Knowledge hours (D-032, Madrid time): REE's forecasts for delivery day X at 11:00 on X - 1; ESIOS's price of X at 14:30 on X - 1; OMIE's price of X at 15:30 on X - 1; gas for delivery on X at 09:45 on X. A revision counts from the project's own download (read from the landing card), never before the calendar hour, and knowledge never goes back within a period.
- The query (D-033) returns, for each series and period, the last value known at hour H (inclusive). It refuses an hour without a time zone. Plans: fallback 10:00 and official 11:00 on decision day D (D-031). At 11:00 on D a plan sees the prices of D and earlier, the gas of D and REE's forecasts for D+1; never a price of D+1, which is the target. OMIE's price falls back to ESIOS only when OMIE is still missing after its 15:30 hour (T-15); gas older than 3 days warns, older than 7 is critical (T-09).
- Real history (7 Dec 2026): 645,728 rows in 4 MB, built in about 4 s, version `data-2026-12-07-c6a90843` at that date (it changes with each new day). No revision in the history: it was all downloaded on 6 December 2026, so every value is a first version. Four OMIE days only exist as version 2 or 3 (7 Jan 2020, 28 May 2023, 30 Oct 2025, 27 Nov 2025): flagged `first_version_not_seen` and kept (my choice). The network test T-07 checks the whole history: no value before its calendar hour, no price of X known at 11:00 on X - 1, and every 29th day through the daily query for both plans (45 s).
- Not in the clean table: MIBGAS's reference price (only in the workbook of a closed year, so it cannot be had live: it stays in the raw table, D-032) and REE's rolling forecasts (refused, T-08).
- Limit: the hours were measured in December 2026. ENTSO-E's API does not give submission times (see the correction to D-032), so REE's hours of earlier years cannot be checked; the margin and D-031's retries until 11:30 are the guard.
- Tests: T-65 to T-72, plus T-07, T-08, T-15 and the decision-time parts of T-09, T-11 and T-12. The test list had two review passes; the second looked for every way leakage could slip in. Five faults were planted in the code (a query one minute too generous, revisions with the calendar hour, no wait for OMIE's hour before the fallback, knowledge going back in time, hours read as UTC): each one made tests fail.

### France (ENTSO-E): an extension of steps 2.1 to 2.3

```
 ENTSO-E REST API (token in the URL, never stored: T-258)
   --(EntsoeClient: a year per request, retries 30/60/90 s, "no data" is a missing day)-->
   landing/entsoe/<year>/<query>[_<type or direction>]_<first>_<last>__<time>.xml.gz
   --(read_entsoe: curves A01 and A03, 15 or 60 min, day-ahead contract, production only)-->
   raw/entsoe_values   one row per query, generation type, direction and period
   --(rules R-20 to R-28, R-05, R-16; quarantine per French series)--> clean table, series fr_* and capacity_*
```

- Code: `ingest/entsoe.py` (the queries and series), `EntsoeClient` in `ingest/sources.py`, `read_entsoe` in `ingest/readers.py`; source `entsoe` of `make ingest` and `make backfill` (needs `ENTSOE_API_TOKEN`). A source can name some queries only (`entsoe:capacity_offered`): the official plan's retries ask only for that.
- Series (D-076): the French price, demand (forecast and realised), wind and solar forecasts, the generation forecast, realised nuclear, wind (onshore, offshore) and solar generation, and the capacity of the border both ways (offered A31 and forecast A61). From January 2015; offshore wind from June 2023 (realised) and August 2023 (forecast).
- Knowledge (`calendar.Known`): a calendar hour for most series (D-076: forecast capacity 08:00, offered capacity 11:00, price 18:00, wind, solar and generation 18:30 on the eve); realised values two hours after the start of each quarter-hour; the demand forecast for D+1 only from the project's own download (D-077), because ENTSO-E keeps only RTE's last version, revised at 11:00 and in the afternoon.
- The daily flow downloads ENTSO-E in the morning (keeping the version of the demand forecast from before 11:00) and the evening; the official step asks again for the offered capacity and records which capacity the plan saw (`border_capacity`: the forecast one, with a warning, when the offered one is late). A failure of ENTSO-E, or a missing token, is a problem `download-entsoe` and never stops Spain's plans.
- Equal answers: ENTSO-E stamps each answer with its own time and id, so the daily flow compares a fingerprint without them (`content_sha256` on the landing card) and does not land the same data twice. Downloads of one load are written to the raw table together, once per year (E-070).
- History: loaded from 1 January 2015 (156 downloads, 2.6 million rows, data `data-2026-12-22-620341e8`); 249 series-days in the quarantine. The French features and their ablation in euros are in step 2.4 below: France does not enter the models (D-097).

### Step 2.4 Features without leakage

```
 clean table --(clean/query.py: as_of_many, at the plan's hour)--> features/build.py
   one row per decision day D, plan (10:00 or 11:00) and period of D+1 (D-035)
   --> data/features/features.parquet   with the data version (D-034) in its metadata
 features/labels.py: OMIE's final price of each period, joined for training and evaluation only
```

- Code: `src/electricity_battery/features/` (`build.py` the features and their groups, `holidays_es.py` holidays, `labels.py` the target, `store.py` the stored table); command `make features FROM=... TO=...` (`electricity-battery features`). Every feature, with its group, plans, formula and knowledge time: [features.md](features.md).
- Groups (D-012): calendar (with holidays, D-036), prices of Spain, REE's forecasts, gas, regimes, and Portugal and France, off in the base model and kept for the ablation.
- France (D-097): 7 features (prices of D, border capacity of D+1, nuclear of D-1); recipes `lightgbm_from_2023_france` and `lightgbm_from_2019_weighted_france`, never candidates; `make france PLAN=...` combines, calibrates and judges the champion with France by D-068 (`battery/france.py`), saving `decision/france/validation_<plan>/`. Measured on validation: -0.45 EUR/day [-0.72; -0.17] in the official plan, -0.15 [-0.69; 0.47] in the fallback ([france.md](france.md)).
- The fallback plan differs from the official one only by REE's forecasts for D+1, empty in its rows. Not features: the price of the delivery day (same auction), the gas crisis and the blackout (dated after the fact; evaluation only), MIBGAS's reference price and REE's rolling forecasts (not known live).
- Real history (7 Dec 2026, data `data-2026-12-07-c6a90843`): decision days 1 Jan 2019 to 5 Dec 2026, 201,222 rows in 2.7 s. Empty values only where expected: the D+1 forecasts in the 100,611 fallback rows and `gas_change_7d` in 48 rows (gas missing a week before). Every price of D came from OMIE. The network test T-85 checks the whole history and poisons the future on 20 real days (25 s).
- Tests: T-73 to T-86. T-73 replaces everything known after the plan's hour with nonsense, plus a made-up later version of every period, on 50 days (clock changes and the move to quarter-hours included), and no feature may change. The made-up prices say where they come from (day, hour and quarter), so every lookup is checked by hand. Faults planted in the code to check the tests: reading one hour after the plan's hour (T-73, T-75, T-78 fail), no spring clock-change rule (T-76), a week mean that counts periods instead of time (T-77). Writing the tests found one fault: a day without any price gave a mean of NaN instead of empty; fixed.

### Step 2.5 Exploration guided by the decision

- Code: `src/electricity_battery/battery/perfect.py` (D-037): the programme of [battery.md](battery.md) solved with HiGHS (`highspy`); `perfect_foresight` gives a day's best plan with the actual prices, `settle` the euros of any plan, `daily_maximum` one result per delivery day (about 2 ms per day, 5 s for the history). Step 4.1 builds the optimiser on it.
- Notebook: `analysis/f2/exploration.ipynb` (`make exploration`, uses the `notebooks` dependency group), kept with its outputs (aggregates only, T-14). Conclusions: [exploration.md](exploration.md).
- Main facts: the ceiling went from 3 to 4 EUR/day (2018 to 2020) to 227 (2026); the spread is solar against gas; negative prices since 2024 (8.6 % of periods in 2026); Portugal adds nothing to a linear forecast on validation; the planned test period has a ceiling 38 % higher than validation and is all quarter-hours (D-038).
- Tests: T-87 to T-89. The maximum matches the hand cases of step 0.3 to the cent and the 209.8 EUR/day that F0 found with other code.

---

## 5. F3 Forecasting

The forecast of the price of every period of the next day, with its uncertainty, evaluated the way it will be used live. The method and the results are in [backtest.md](backtest.md).

### Step 3.1 Rolling-origin backtest

- Code: `src/electricity_battery/backtest/` (`periods.py`, `recipes.py`, `engine.py`, `metrics.py`); command `electricity-battery backtest` and `make backtest`.
- Periods by delivery day (D-039): diagnostic 2020 to November 2024 (never to choose), validation December 2024 to November 2025, test December 2025 to November 2026, locked in the code (`--final`, committed code, a line in [test_runs.md](test_runs.md)). Window (D-040) and retraining calendar (D-041) are part of each recipe; budget 2 hours per validation run.
- Leakage: training rows only up to the decision day with the target as known at the plan's hour; a leak audit in every run that poisons the future on 5 days.
- Errors: E-020 to E-022. Tests: T-90 to T-102.
- Check: the naive baseline on the real data, validation MAE 20.29 EUR/MWh in about 15 s per plan.

### Step 3.2 Baselines and tracking

- Code: `recipes.py` (`naive_weekly`, `naive_mixed`, `naive_quantiles`), `probabilistic.py` (the seven levels of D-043, the pinball loss, the checks), quantile scores in `metrics.py`, `tracking.py` (MLflow, D-042); commands `electricity-battery track`, `make track`, `make mlflow-ui`.
- MLflow 3.18 is a dependency of the package with an SQLite store in `DATA_DIR/mlflow` (D-042); the image went from 2.17 to 2.96 GB and T-26's budget from 2.5 to 3.0 GB. pandas arrives as a dependency of MLflow; T-111 keeps it out of the project's code (D-016).
- Results on validation: daily naive MAE 20.29, weekly 30.62, mixed 23.90 EUR/MWh; the probabilistic naive's 80 % interval held 77.7 % of the time (pinball 6.67). Details in [backtest.md](backtest.md#8-results).
- Errors: E-023 (a SQLAlchemy warning from MLflow), E-024 (made-up data of two tests), E-025 (a half-logged MLflow run), E-026 (Docker on the cloud machine), E-027 (a cause reported without checking it). Tests: T-103 to T-111, T-26.

### Step 3.3 Strong classical models

- Code: `features/catalogue.py` (the list of features, moved out of `build.py` so that LightGBM can ask for its columns without reaching the builder, T-86), `backtest/quarters.py` (periods to hours and back, the quarter-hour profile of D-044), `backtest/lear.py` (D-045, D-048), `backtest/gbm.py` (D-046, D-047), `backtest/compare.py` (Diebold-Mariano), `backtest/catalogue.py` (every recipe); commands `electricity-battery compare`, `make compare`. Three feature columns for LEAR: `price_lag3`, `demand_fc_lag7`, `wind_solar_fc_lag7`.
- New dependencies: scikit-learn, LightGBM (with `libgomp1` in the image), joblib and SciPy.
- The test period stays locked (D-039): the playbook's "results on test" are given on validation; the test is run once at the end of the phase.
- Results on validation: every recipe beats the naive forecasts by more than noise (Diebold-Mariano, p below 0.0001). Official plan: LightGBM 11.69 to 11.86 EUR/MWh, LEAR 13.65 to 14.85 (daily naive 20.29); fallback plan: all between 16.69 and 17.36. LightGBM's ranges are too narrow (80 % interval held 66 to 69 %), LEAR's close (74 to 77 %): calibration in 3.5. Details in [backtest.md](backtest.md#8-results).
- Errors: E-028 (a wrong example of how uncertainty changes a decision), E-029 (a quarter profile that was not the same twice, caught by the leak audit), E-030 (two expected values in tests), E-031 (bugs found while writing), E-032 (an import that T-86 forbids), E-033 (time and fits of a resumed run, fixed with T-96 extended), E-034 (a network test of step 2.3). Tests: T-112 to T-124.

### Step 3.4 PyTorch model

- Before the network, in its own pull request (#22): test coverage in every pull request (D-049), with two floors of 90 % (the total with branches, and the lines each pull request changes, with `diff-cover`); the test image only runs the tests marked `image`. Errors E-035, E-036; tests T-125 to T-129 and T-30 changed.
- Code: `backtest/mlp.py` (the network of D-050 to D-052: inputs, scaling, `QuantileMLP`, the pinball loss, the training loop with early stopping and refit, tuning, five seeds), `backtest/combine.py` (the combinations of D-053, pure) run by `engine.run_combination`; the ablation `lightgbm_from_2023_lear_information` in `backtest/gbm.py`; per-seed scores (`members`) in `metrics.py`; commands `electricity-battery combine`, `make combine`. No new dependency: PyTorch (CPU) is in the package since step 1.1.
- The network trains with 2 threads per run (`mlp.THREADS`): one refit of five seeds took 139, 107 and 89 s with 1, 2 and 4 threads, so two runs side by side use the 4-core machine best.
- Results on validation (details in [backtest.md](backtest.md#what-the-network-adds-step-34)): the network adds information the classical models lack: the mean of LEAR, LightGBM and the network beats the mean of LEAR and LightGBM in both plans and on both losses (official MAE 11.54 against 12.02, pinball 3.39 against 3.70; Diebold-Mariano p below 0.0001). Alone, the network with LEAR's inputs gives 12.26 in the official plan (LEAR 13.65, LightGBM 11.69) with honest ranges (80 % interval held 79.8 %) and the best single pinball loss (3.50); in the fallback plan it is the best family (16.30 with extended inputs). The ablation puts most of LightGBM's lead over LEAR on the algorithm (official: 12.13 with LEAR's information against 14.10 for LEAR from 2023). Seeds: 12.52 to 12.79 alone, 12.26 averaged. Each network run took 60 to 105 minutes.
- Errors: E-037 (the wrong reference for "the network adds something"), E-038 (the running time estimated from the prototype), E-039 (four bugs caught by the tests before the commit), E-040 (runs stopped when the session went idle), E-041 (LightGBM next to a network run oversubscribed the cores), E-042 (no forecast on the spring clock-change day with extended inputs). Tests: T-130 to T-142.

### Step 3.5 Probabilistic calibration and scenarios

- Code: `backtest/calibrate.py` (the conformal recalibration of D-054, pure), `backtest/scenarios.py` (PIT, the quantile curve with its tails, matching days by local clock time, the draws and the energy and variogram scores of D-055), `backtest/calibration_run.py` (a calibrated run as a folder of its own, with its audit by poisoning the future, and the correlation check of T-154); `electricity-battery calibrate` and `make calibrate`. Nothing is fitted: half a minute per run with a 56-day window, a minute with 182.
- Results on validation (details in [backtest.md](backtest.md#what-calibration-and-scenarios-show-step-35)): on the 337 calibrated days every run's 50, 80 and 90 % intervals held within 3 points of their size (LightGBM's 80 % interval from 67 % to 80 %); the pinball loss improves by more than noise only for LightGBM; the mean of LEAR, LightGBM and the network stays the best recipe. The copula's scenarios keep the correlation between hours of the history (within 0.09) and beat independent scenarios on the energy score by more than noise in 19 of 20 runs; 182 days gave slightly better scenarios than 56 in all 10 pairs and no better calibration. Honest on average, not in every month (June 61 %): my reservation about windows that ignore the season stays open for phase 6.
- Errors: E-043 (the prototype's copula carried the bias of past weeks; ranks fix it), E-044 (two wrong expected values in new tests).
- Decisions D-054, D-055; tests T-143 to T-155 (approved on 9 December 2026, with the done-when tolerance of 3 points).

### Step 3.6 Model tests and explainability

- Code: `backtest/model_tests.py` (the 14 segments and the rule of D-056, on run folders), `backtest/behaviour.py` (the coherent changes of D-057, their verdicts and the holiday check), `backtest/explain.py` (TreeSHAP for LightGBM, integrated gradients written in PyTorch for the network and LEAR, the mean for the combination, the seven families and the permutation importance of D-058); in the engine, `fitted_members` fits a combination's members again as in their runs, and `explain_forecast`, `behaviour_changes` and `importance` use them. `electricity-battery model-check` and `make model-check` print the model tests and exit with 1 on a failure. The [model card](model_card.md) sums up the candidate.
- Results on validation (details in [backtest.md](backtest.md#what-the-model-tests-and-explanations-show-step-36)): the calibrated mean of LEAR, LightGBM and the network passes the model tests in both plans and with both windows (one warning: summer, 5.4 % above LightGBM's MAE), and the deliberately bad models fail (the naive forecast, LightGBM without calibration, the candidate with the naive in its solar hours). Solar, wind and demand move the forecast the right way on every sample day for every member; the gas only on average (only LightGBM sees it and trees are not monotonic). The forecast of Tuesday 16 September 2025 at 21:00 (134.9 against an actual 198.95) is explained by the residual demand and little wind and sun in the evening, and the past prices; overall, the past prices matter most.
- Errors: E-045 (the importance's weeks could reach the test period; bounded and locked), E-046 (four slips in new unit tests), E-047 (a wrong count of holidays).
- Decisions D-056 to D-058; tests T-156 to T-168 (approved on 9 December 2026).

### Step 3.7 Forecast model registry

- Docker first (#26, D-059): the locked libraries in a layer of their own and the project as a wheel on top, so a change in `src/` no longer makes a new 2 GB layer (a code change rebuilt in 2.6 s on the cloud machine with the libraries cached).
- Code: `registry/forecaster.py` (the forecaster of a plan: its fitted members, signature and calibration recipe, `fit` on each member's own calendar, refused on the locked test period without `--final`), `registry/rules.py` (the gates, the challenger's rule, rollback targets and the clean-up rule of D-061, pure), `registry/store.py` (MLflow pyfunc versions, aliases `champion` and `challenger`, the record of moves, freeze, rollback, clean-up and `auto_promote`); `electricity-battery registry` and `make registry`. How to use it and the rollback procedure: [registry.md](registry.md). In the backtest, `refit_policies` adds the same recipes refitted every 7, 91 or 365 days.
- Results: on the real data, versions registered for three days of validation forecast exactly what the backtest forecast (largest difference 0), weigh 22.6 MB (official) and 7.6 MB (fallback), and pass the gates (0.41 and 1.08 EUR/MWh from the champion). A fresh model wins by more than noise ([backtest.md](backtest.md#refit-policies)): LightGBM 11.69 refitted weekly against 13.39 never refitted, LEAR 13.65 daily against 17.26 never.
- Errors: E-049 (a version's size stated before measuring it), E-050 (weekly versions assumed; they are daily), E-051 (MLflow's warnings under the tests), E-052 (two slips in new tests and code).
- Decisions D-060, D-061; tests T-171 to T-185 (approved on 10 December 2026). Where the daily job runs and where the store lives in production was decided in step 5.1 (D-070).

---

## 6. F4 Decision

Phase F4 turns the forecasts of F3 into battery plans and measures them in euros with the actual prices: the optimiser (4.1), the baseline strategies (4.2), the euro backtest (4.3), deciding with the scenarios (4.4) and the promotion rules of the pair forecast and strategy (4.5). One pull request per step, as in F3.

### Step 4.1 Battery model and optimiser

- Code: `battery/model.py` (the `Battery` parameters in one place, `REFERENCE`, `FOUR_HOURS` of D-008 and `TAXED` of D-006), `battery/optimiser.py` (the programme of [battery.md](battery.md) written with HiGHS's modelling layer, D-062: `optimise`, `settle`, `daily_maximum`, `plan_days`), `battery/perfect.py` (perfect foresight is now the optimiser given the actual prices). The hand-written matrix of D-037 is gone; the solver is the same.
- Debates of the playbook already closed in F0: degradation (D-009) and the state at the end of the day (D-010). The only new decision is how the programme is written (C-07, D-062): four ways were measured on the same day (matrix 1.4 ms, HiGHS's layer 3.3 ms, cvxpy 8.3 ms and about 165 MB more in the image, over T-26's 3.0 GB budget; PuLP 3.5 ms with an API that changed in its version 4), all with the same euros.
- Results: on the 3,263 real days, the same euros as D-037 on every day (largest difference 0.0), 209.77 EUR/day over F0's 430 days, about 6 s in all. No real day charges and discharges in the same period: it only pays below about -110 EUR/MWh and the lowest real price is -15 ([battery.md](battery.md#6-the-daily-optimiser-step-41)).
- A finding for step 4.4: with one plan for all scenarios, maximising the mean euros over the scenarios gives the plan of the mean price, because the euros are linear in the price (checked: 153.59 EUR both ways on a test day). The value of uncertainty can only come from risk aversion (CVaR) or from bids that depend on the price.
- Errors: E-053 (a data copy rebuilt from the wrong folder), E-054 (the first tax scenario refunded tax at negative prices).
- Decision D-062; tests T-186 to T-194 (approved on 10 December 2026), with T-87 to T-89 kept unchanged as a check of the rewrite.

### Step 4.2 Baseline decision strategies

- Code: `battery/baselines.py` (the fixed rule of D-063, the naive and the 7-day mean from the prices known at the decision time, the actual prices, `run_baselines` with the lock of the test period, `save` and `resettle`), `features/build.py` gains `recent_prices` (the last seven days of each period, looked up as the feature table's lags; the feature table itself does not change), reached through the feature store (T-86), `optimiser.plan_days` keeps each period's length in the plans. Command `electricity-battery baselines`, `make baselines PERIOD=validation`: about 11 s for validation, 34 s for the diagnostic period.
- Results ([strategies.md](strategies.md)): on validation the ceiling is 157.25 EUR/day, the 7-day mean 138.42 (88.0 %), the fixed rule 133.34 (84.8 %) and the naive 132.27 (84.1 %). A timetable by month is as good as "tomorrow like today"; the fixed rule falls to 78 % on the quarter-hour days.
- Step 4.2 closes on validation: the playbook asks for the test period, which D-064 leaves for the final run of step 4.5.
- Errors: E-055 (two wrong expectations in new tests), E-056 (an import past the feature store, caught by T-86).
- Decisions D-063, D-064; tests T-195 to T-203 (approved on 10 December 2026).

### Step 4.3 Decision backtest in euros

- Results kept (D-065, #30): `results.py`, `make results-push` / `make results-pull`; backtest, combine, calibrate, baselines and euros push to the project folder on their own, a backtest also every 10 minutes while it goes. A new machine starts with `make data-pull results-pull`.
- Code: `battery/euros.py` (the point forecast of each F3 run planned by the optimiser of step 4.1 and settled with the actual prices, next to the baselines of step 4.2, for the reference, 4 MWh and taxed batteries; days a forecast misses are left out for everyone and counted; paired differences with a 7-day moving-block bootstrap; the segments of D-066; MAE against euros; `resettle`). Command `electricity-battery euros`, `make euros PLAN=official`: about a minute per plan. Results in `DATA_DIR/decision/euros/validation_<plan>/`.
- The forecasts are the best recipe of each family in each plan and the two means of D-053 built from them. The validation runs of F3 were lost with its machine (E-057) and computed again; every MAE is F3's to 0.01 (T-218).
- Results ([euros.md](euros.md)), validation, reference battery: official plan, `combination_with_mlp` 148.19 EUR/day (94.2 %), `combination_classics` 147.85, the single models 145.06 to 145.90, against 138.42 for the 7-day mean and 132.27 for the naive; fallback plan, 145.10 (92.3 %). Lower MAE goes with more euros across strategies (rank correlation -0.81 official) but not one for one: the 7-day mean has a worse MAE than the naive and earns 6.14 EUR/day more; day by day the MAE explains little of the euros lost.
- Errors: E-057 (results lost with a machine), E-058 (a rank correlation that failed on ties, caught by T-211); updates of E-040 (two turns cut by service errors stopped the runs; nothing lost) and E-041 (LightGBM started next to the networks again, stopped within a minute).
- Decisions D-065, D-066; tests T-204 to T-219 (approved on 10 December 2026). Step 4.3 closed with the approval of the report.

### Step 4.4 Deciding with uncertainty

- Code: `battery/optimiser.py` gains `optimise_scenarios` (one plan over equally likely scenarios: the mean, the CVaR at 10 % written as a linear programme, and a risk weight between them) and `tail_mean`; both optimisers build the battery's constraints with the same functions (`_programme`, `_earnings`, `_solved`). `battery/uncertainty.py` runs the point plan and the scenario plans for weights 0, 0.1, 0.3, 0.5, 0.7 and 1 over a period, settles them with the actual prices and pairs each with the point plan. Command `electricity-battery uncertainty`, `make uncertainty PLAN=official`: about 3.5 minutes per plan for both windows. Results in `DATA_DIR/decision/uncertainty/validation_<plan>_w<window>/`, pushed to the project folder (D-065).
- Results ([uncertainty.md](uncertainty.md)), validation, 337 days with scenarios: official plan, the point plan 153.46 EUR/day, the plan of the mean over the scenarios -1.27 (clear), more weight on the worst scenarios costs more (-10.79 at weight 1) and lowers the worst real days too; fallback plan, -0.66 (not clear). Windows of 56 and 182 days agree.
- Results push (E-059): a push reads no file of a finished run already in the copy, 11 s instead of about 10 minutes.
- Errors: E-059 (the slow results push), E-060 (the hand case of T-223 presented with a wrong switch point, T-222 without its limit under the tax), E-061 (four wrong expectations in new tests).
- Decision D-067; tests T-220 to T-230 and the extension of T-204 (approved on 10 December 2026). Step 4.4 closed with the approval of the report.

### Step 4.5 Promotion rules for forecast and strategy

- Code: `registry/rules.py` holds the challenger's rule of D-068 (`ChallengerEvidence`, `requirements`, `challenger_verdict`: clear euros over 365 backtest days, MAE at most 5 % worse, 80 % interval held 77 to 83 %, the model tests of D-056, 56 shadow days without a clear loss), replacing the MAE rule of D-061; the registry's automatic promotion uses it. `battery/promotion.py` builds the evidence from saved runs (`candidates`, `challenger_evidence`), picks the first champion (`first_champion`, D-069) and writes the one run on the test period (`final_target`, `final_report`, `save_final`). `registry/forecaster.py`: `FORECASTERS` calibrates with 182 days. Commands `electricity-battery promotion` (`make promotion PLAN=official`, about 30 s) and `electricity-battery final --plan <plan> --final` (about 80 s per plan, refuses a second run). Results in `DATA_DIR/decision/promotion/validation_<plan>/` and `DATA_DIR/decision/final/test_<plan>/`, pushed to the project folder (D-065).
- Results ([promotion.md](promotion.md)): on validation the rules pick `combination_with_mlp` (the mean of LEAR, LightGBM and the network, calibrated with 182 days) in both plans; every other forecast as a challenger is kept out. On the test period, used once: 203.60 EUR/day, 94.0 % of perfect foresight (94.2 % on validation), +8.56 EUR/day over the 7-day mean with its interval above 0, official plan; fallback 198.40 (91.6 %); calibrated 80 % interval 78.8 % and 77.5 %. The MAE rises from 11.54 to 15.14 EUR/MWh and the share of the ceiling does not move.
- The test run: the six member backtests with `--final` (about 4 hours, watched; a cut of the service in the middle, E-040), the means and their calibration, then the euros of the champion. Every backtest is logged in [test_runs.md](test_runs.md).
- Errors: E-062 (a run on the test period could not resume because its own log line made the code look changed), E-063 (four mistakes in the new tests); update of E-040 (a third cut, nothing lost).
- Decisions D-068, D-069; tests T-231 to T-238 (approved on 11 December 2026), T-176 replaced by T-231. Step 4.5 closed with the approval of the report.

## 7. F5 Production

Phase F5 puts the system to work every day on its own (5.1), shows it through an API and a public dashboard (5.2) and publishes its image with continuous delivery (5.3). One pull request per step.

### Step 5.1 Orchestrated daily flow

- Code: `live/` (`daily.py` the orchestrator of D-072: the morning and evening slots, their steps, retries and the run record; `slots.py` the Madrid hours of D-073; `state.py` the live forecasts, plans, choices, evaluations and run records in `DATA_DIR/live`; `remote.py` the copy of the state, a folder or S3 through `aws s3 sync`; `alerts.py` one GitHub issue per problem, D-074; `clock.py` the real clock and the replayed one of `--now`; `commands.py` the command `electricity-battery daily run | report | seed`). `quality/validate.py` keeps the quarantine of the sources it does not check (E-064); `ingest/pipeline.py` skips a download whose content has not changed; `registry/forecaster.fit` takes the rows of an earlier day as the signature, so the evening fits tomorrow's version (T-255). Workflow `.github/workflows/daily.yml`; AWS bootstrap in `infra/bootstrap/` (Terraform, `bootstrap.sh` for CloudShell, D-075), checked by a new CI job `infra (terraform)`. Commands `make daily`, `make daily-report`, `make infra-test`.
- How it runs ([daily.md](daily.md)): the morning run from about 09:35 Madrid waits for the 10:00 fallback plan and the 11:00 official plan (retries until 11:30); a relief run about 10:20; the evening run about 16:05 evaluates the past days, makes the safety plan of the day after tomorrow and fits tomorrow's versions. The plan used is the first of official, fallback, safety (7-day mean) made before 12:00 the day before; otherwise the battery stays idle.
- Before the first run I created the AWS member account (D-071), ran the bootstrap and added the variable `AWS_ACCOUNT_ID` and the secret `ESIOS_API_TOKEN`; the state was seeded once from the backtest results.
- Errors: E-064 (checking some sources emptied the quarantine of the others, since step 2.2), E-065 (taking results from the project folder took far too long), E-066 (the daily tests took 22 minutes at first, four were wrong); update of E-040 (a fourth cut, nothing lost); E-079 (E-074 said the morning of 22 December was started by hand; the clock started it), E-080 (the first morning started by the clock went over the 20 minutes of T-252, mostly waiting for ENTSO-E; fixed by D-084).
- Decisions D-070 to D-075; tests T-239 to T-256 (approved on 11 December 2026), with the exceptions of T-32 and T-34 for the daily workflow. Step 5.1 is done after seven days in a row live without intervention (T-256).
- Start (20 December 2026): the member account, the bootstrap after E-072 (a tag with parentheses) and E-073 (CloudShell's 1 GB home), the state seeded from an archive of 23 MB, and a first evening run by hand: 21 minutes, no problem, both forecasters fitted and registered (7 minutes each).
- The clock (D-078, 21 December 2026): GitHub's crons came hours late or never, and no morning run arrived (E-074). EventBridge Scheduler in Madrid time starts a Lambda function (`live/dispatch.py`, standard library) that asks GitHub to run the workflow at 09:35, 10:20 and 16:05 and enables it on Mondays, with a fine-grained token stored by hand in SSM; an email alarm if it fails (`infra/bootstrap/clock.tf`). The workflow's input `trigger` tells the clock's runs from runs by hand. Since 26 December GitHub keeps only the evening's cron as a spare, and a run that comes between two slots only publishes the page again (E-101). Tests T-269 to T-271, T-339 and T-340; T-250 and T-256 extended.
- The week live (T-256), done on 28 December 2026: the delivery days 23 to 29 December each had an official plan made in time, evaluated the evening before delivery (95.54, 110.04, 127.21, 105.02, 156.91, 162.69 and 347.60 euros), and no run was started by hand: the 21 runs started on request since 22 December were all the clock's (`trigger` clock). Three runs failed and needed no one: the morning of 22 December (`compute-time`, E-080, before D-084), an evening run that GitHub's cron repeated at 16:58 that day (ENTSO-E answered 599; its issue closed on its own) and a late cron between two slots on 26 December (E-101).
- Retries in every source (E-105, 30 December 2026): `ingest/sources.py` asks OMIE and MIBGAS again when they are busy or cut, as it did with ESIOS and ENTSO-E. Tests T-361 to T-364.
- The change of year (E-108, 31 December 2026): `ingest/pipeline.py` takes the price of tomorrow and the gas file of the new year as missing, and not as failures, until the hour each must be out. Tests T-389 to T-392.

### Step 5.2 API and public dashboard

- As built in this step; the site has been five pages since step 8.2 (D-103, [section 10](#step-82-final-documentation)).
- Code: `public/` (`content.py` reads the live state and OMIE's prices into days and totals, and gives the API's JSON; `charts.py` draws the SVG charts; `build.py` writes the pages, the JSON, the assets and refuses an unsafe site; `test_year.py` the test year's euros kept in the package; `commands.py` the `site` commands; `templates/` and `assets/`).
- What it shows ([public_page.md](public_page.md)): tomorrow's forecast with its 80 % band and the battery's plan, the last evaluated day against the base strategies and the maximum, the euros added up since the first live day, one page per day, and apart, marked as a simulation, the test year (D-080). The API is the same values as JSON files under `api/v1/` (D-079); the charts are SVG with a small purpose-written script for the values on hover (D-081).
- Publication: each slot job of the daily workflow builds the site after its run and the job `publish` deploys it to GitHub Pages; nothing is committed, and a failed publication loses nothing. The build refuses secrets, AWS identifiers, unknown fields, outside resources and pages over their size (T-277, T-283). I set Pages' source to GitHub Actions on 22 December 2026.
- Errors: E-075 (a test expected a line in the bars chart, before commit), E-076 (the first hover went over the size budgets with a year of days), E-077 (a test's marker missing, before commit), E-078 (a made-up AWS key written whole in a test, stopped by the secrets hook).
- Decisions D-079 to D-081; tests T-272 to T-283 (approved on 22 December 2026), with T-32 (the job `publish` writes `pages` and `id-token`) and T-14 (the test year's euros file) changed.

### Step 5.3 Published image and CD

- Code: `release.py` (the names of a version, D-083, and the command `release tags`), the job `publish (image)` of the CI, `.github/scripts/daily-command.sh` (a command of the daily flow inside the image), the version in the run records, the report and the page; the smoke test `tests/integration/test_smoke.py` with its recorded day `tests/integration/smoke_day.py`.
- How it works ([delivery.md](delivery.md)): after a merge, once the CI passes, the image is pushed as `sha-<7>`, pulled back by its digest, scanned by Trivy (stops only for findings with a fix, T-289) and smoke-tested, then named `<date>-<7>` and `main`. The morning and evening runs pull `main` and run inside it; if they cannot, they run the commit with uv and raise `image-pull`.
- Errors: E-081 (a test read the build arguments wrongly, before commit), E-082 (the weekly security scan failed on 21 December unseen; base image moved to Python 3.14.11 and new exceptions), E-083 (three Trivy exceptions said SQLite was not used; MLflow's registry is SQLite).
- Decisions D-082, D-083; tests T-284 to T-289 (approved on 22 December 2026, T-289 at my request), with T-31, T-32 and T-34 changed. Done when nothing is deployed by hand: after the first merge, the first publication and a daily run inside the image.
- Live since 22 December 2026: the first image was published by the CD after PR 46, with no step by hand, and the evening run of that day was the first inside it (`2026-12-22-cb01786`, no fallback to uv, 0 problems); since then every run of the daily flow pulls the image `main` names, and the public page names the version of the last run.

---
## 8. F6 Monitoring

Phase F6 watches the system while it runs: the scores of the model, its inputs and the flow itself (6.1), what is shown and what warns (6.2), and when to calibrate or train again (6.3). One pull request per step.

### Step 6.1 Daily metrics and drift

- Code: `monitoring/` (`metrics.py` the scores of a live day, their means over 7 and 28 days and the judgement; `limits.py` the champion's own history and the limits from it; `drift.py` the distance of each input to its most alike past stretch; `health.py` one row per day from the run records; `store.py` the files under `live/monitoring/`; `run.py` the two steps of the evening and the acceptance check; `commands.py` the command `electricity-battery monitor report`). `live/daily.py` runs the steps `metrics` and `drift` at the end of the evening, after everything the plans need. Command `make monitor-report`.
- What it says ([monitoring.md](monitoring.md)): whether the model still beats the 7-day mean in error and in euros as it did in its two years of history (D-086, D-087), and which of its inputs are unlike anything seen since 2023 (D-088). It changes no plan and moves no champion.
- Checked on real data: the reference gives F4's figures to the cent (T-293); with the model replaced by "tomorrow like today" the 7-day mean is out in 5 days (T-298); gross faults in an input are seen 87 to 100 % of the times (T-301).
- Errors: E-084 to E-086 (three wrong figures about drift, corrected the same day), E-087 (a fix that made the 7-day window miss faults, undone), E-088 (three tests wrong at first).
- Decisions D-086 to D-088; tests T-292 to T-305 (approved on 22 December 2026). The first real evening, 22 December 2026, measured both live days in 69 seconds and warned of nothing. The acceptance check, which the flow makes itself since step 6.2 (T-316), passed on the evenings of 22 and 23 December 2026.

### Step 6.2 Dashboards and alerts

- Code: `monitoring/notices.py` (when a warning starts and ends, its text), `monitoring/limits.py` (now also the limits of the 80 % band, on the history calibrated as in the daily flow), `live/alerts.py` (a warning is one issue without a comment per run), `live/needs.py` (the sources behind the champions' inputs), `live/daily.py` (the steps `warnings`, `watched` and `waiting`, and the spare evening that stops), `public/watch.py` and `templates/monitoring.html.j2` (the page and `monitoring.json`), `charts.limits_chart`.
- What warns ([monitoring.md](monitoring.md)): the official plan's 7-day mean out of normal three judged days in a row, by error or gain (D-089) or by its band (D-090). A warning changes no plan and does not fail the run.
- What is shown ([public_page.md](public_page.md)): a page of its own on the public site (D-091), with the names of the unusual inputs and none of their values.
- The daily flow after its first false alarm of a source (D-092): a failed download that no model uses waits 24 hours, and a spare evening with the work done stops at once.
- Checked on the real two years: 5 warnings of the model and 3 of the band with nothing wrong; "tomorrow like today" seen in 8 days and a band half as wide in 7 (T-308); the band's limits equal those of the calibrated backtest (T-312).
- Errors: E-089 (a day without an official forecast reported as if it had one), E-090 (the calibrated history could not be put together, before commit), E-091 (failures that change nothing marked the run as failed), E-092 (the made-up half of T-308, before commit), E-093 (the first version of D-092, before commit), E-094 (the CI cut the tests at its limit).
- `make test` shares the tests among four processes (D-093): 10 minutes in the CI against more than 15 one after another.
- Decisions D-089 to D-093; tests T-306 to T-320 (approved on 22 December 2026). The first whole evening with it, 23 December 2026, passed T-317: the three live days watched, the page published and no warning.

### Step 6.3 Recalibration and retraining

- Policy ([retraining.md](retraining.md)): the calendar of D-047, D-052 and D-061 goes on; a warning trains, tunes and switches nothing (D-094); the limits of "normal" are fixed for each recipe (D-095); every new version passes the gates of D-061 and a new recipe the rule of D-068.
- Code: `backtest/engine.py` (`training_rows` refuses a feature table that starts after the recipe's window; `BacktestData.begins` is the first day a whole table holds), `monitoring/profiles.py` (the candidates to the quarter-hour profile and their euros), command `electricity-battery profiles [--live]` (`make profiles`), `analysis/f6/retraining.py` (the measurements of D-094 and D-095), `analysis/f6/first_cycle.py` and `first_day.py` (the first weekly training, from the flow's log, and its first day with and without it).
- Results on validation, inside the champion: LightGBM and the network trained and tuned again outside the calendar, -0.28 EUR/day [-0.97; 0.32]; LightGBM trained every day, -0.02 [-0.30; 0.29]; the fallback plan while a warning lasts, -1.60 on 6 days. A quarter-hour profile with more weight on recent days, +1.15 [0.61; 1.84] on 61 days, which are too few to choose (D-096).
- Errors: E-095 (the network measured with years of history missing), E-096 (D-044 said that every model recomputes the profile every day).
- Decisions D-094 to D-096; tests T-321 to T-327 (approved on 22 December 2026). Done: the first weekly training of the live flow, of 28 and 29 December 2026, followed the calendar and passed the gates ([retraining.md](retraining.md#6-a-cycle-in-the-live-system), T-327).

## 9. F7 AWS

### Steps 7.1 and 7.2 Design, money leaks and infrastructure as code

- Design, resources, leaks and cost: [aws.md](aws.md). AWS keeps the state and the clock; the computing stays on GitHub Actions (D-098).
- Snapshot of the state (D-099): `live/snapshot.py` packs the flow's areas in one compressed file, all or nothing, and refuses anything outside them; `live/daily.py` opens it before pulling and saves it after pushing. The pull compares exact dates, because a file that changes without changing its size (the registry's database) was left old with the usual options.
- Closed list of services (D-100): `infra/fence`, a service control policy and the command that sets and removes it from the management account.
- Creating and destroying (D-101): `infra/bootstrap` with `bootstrap.sh`, `destroy.sh` and `sweep.sh`; the variable `copy` gives every name of a rehearsal copy.
- Checked against a simulated AWS with the real programs (AWS command line, Terraform): 4,601 files copied one by one become 2; the set in use is updated without replacing anything; a copy is created, destroyed and swept without a trace.
- Acceptance: `live/acceptance.py`, only with Python's own library so that it runs in CloudShell (`accept.sh`), and `rehearse.sh` for the rehearsal of D-101.
- Applied on 29 December 2026 (#58): the bootstrap changed one resource, the closed list was set at 18:12 (Madrid) and the rehearsal (T-352) passed at the second attempt; the first could not read the copy because of the version of uv (E-104).
- Errors: E-102 (the reads were left out of the cost), E-103 (a failed read taken for "no set yet", before commit), E-104 (the latest uv in `accept.sh`).
- Decisions D-098 to D-101; tests T-341 to T-354 (approved on 23 December 2026) and T-355 (29 December). Still to run on the account: T-348 after the first run with the list, T-345 after three days and T-354 from 9 January 2027 ([aws.md](aws.md#7-accepting-phase-f7)).

### Step 7.3 Live public demo

- The demo is the page of step 5.2 on GitHub Pages (D-102): [public_page.md](public_page.md#5-if-the-link-goes-viral-step-73-d-102).
- Added: the tags that LinkedIn and others read when a link is pasted, without an image until the final design (D-103); the visits, the weight and the workflows checked by tests.
- Decision D-102; tests T-356 to T-360 (approved on 29 December 2026).

## 10. F8 Closing

### Step 8.1 End to end and reproducibility

- On 30 December 2026 the README was followed on an empty folder, with an empty cache and nothing but what it says: installation, every check, the download of the history and the backtest of its example.
- **The result is the published one.** From the original files that the project keeps, the clean table gets the same version label (`data-2026-12-07-c6a90843`), and `lear_1092` on validation the figures of [backtest.md](backtest.md): MAE 14.13 and RMSE 18.76 €/MWh with the official plan, 16.98 and 22.93 with the fallback plan. Built from a new download instead of those files, the clean table has the same 645,343 rows up to 6 December 2026, with the same values and the same times.
- **It took** 15 minutes for every check, about an hour for the download, with two years of REE asked for again because its website had refused them, and half an hour for the backtest, on 4 processors.
- Errors: E-106 (with the latest uv nobody could install the project; D-106 lifts the limit) and E-107 (the commands asked for keys in a way the README did not say).
- The playbook also asked for a test from the download to the euros with recorded data and for a guide of reproduction. The first is T-239 (a whole day of the flow, from the download to the euros), with T-272 up to the page; the second is section 8 of the README.
- Tests T-387 and T-388 (approved on 30 December 2026), with T-43 changed.

### Step 8.2 Final documentation

- Every document of the repository was revised on 30 December 2026: one formal voice, in the first person where I explain a choice of mine, and every link to a document, decision, error or test read against its destination. No decision, date or figure of the two logs changed; test T-38 compares each decision with the version merged before the revision.
- Statements that later steps had left out of date were corrected in [problem.md](problem.md) (the decision times of D-031 and the questions already closed), [registry.md](registry.md) and [data_validation.md](data_validation.md) (where the state lives, D-070, and the plans of D-074) and [model_card.md](model_card.md) (the champion and its result on the test period, D-069).
- The public site was written again (D-103): five pages (Home, How it works, Day by day, Monitoring, Beat the model) and one for each day, on the same content and API. Code in `public/`: `pages.py` (what each page says, from the content of the site), `facts.py` (the figures that do not change, each with its document), `charts.py` (the charts), `build.py` (writes, checks and refuses the site), `templates/` with its drawings and `assets/` (style sheet, `site.js`, `game.js`, fonts and the image of a shared link). What it shows and how it is checked: [public_page.md](public_page.md).
- Tests T-365 to T-373 (approved on 30 December 2026), with T-277, T-279, T-356, T-357 and T-358 changed. T-369 to T-372 open the site in a real browser (`tests/browser/`).
- The README was written again (D-104): nine numbered sections, first who made it and how, made of pictures in the style of the site. `docs/images/source/readme_images.py` draws them (`make readme-images`, Chrome needed) and keeps in `docs/images/sources.txt` what each one was drawn from. `public/today.py` draws the picture of the day, which the daily flow publishes with the site. What the README had before and is not in it now: every command is in `make help`, the terms of each source in [data_audit.md](data_audit.md#1-inventory-of-sources), and every document in the list at the top of this one.
- Three workflows more, each with its badge: `cd.yml` (the delivery of the image, which was a job of the CI), `infra.yml` (the recipe of AWS, which was another) and `site.yml` (a look at the published site once a day). The weekly keepalive covers every workflow with crons.
- Security of the public site, reviewed on 30 December 2026 once it was published: no secret, address or account number in it, nothing loaded from another site, no cookie and nothing kept of a visitor. Each page now carries a content rule that lets the browser run and ask for only files of the same site (D-105; `POLICY` in `public/build.py`, tests T-385 and T-386, with T-277, T-283, T-356, T-357, T-360 and T-371 changed or adapted).
- `.gitattributes` keeps the two notebooks out of GitHub's count of languages: they weigh for their saved results.
- Tests T-374 to T-384 (approved on 30 December 2026), with T-32, T-34, T-41, T-42, T-249, T-277, T-284, T-289, T-359 and T-360 changed.

### Step 8.3 Video, CV and profile

- The README has a video with sound under its first block (D-107): 28 December 2026 hour by hour, from the data to the money, and then how the system watches itself, how new models try to win and the result of the test year. The file is an attachment of GitHub and not part of the repository; `make readme-images` draws its title.
- The wire of the first section of the README, which was broken by a pixel, was corrected (E-109).
- The profile: a shorter vertical video for LinkedIn, with the text that goes with it, and the notes for the CV, with every figure taken from these documents. They are not part of the repository.
- Tests T-393 and T-394 (approved on 1 January 2027).
