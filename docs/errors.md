# Error log

Every error found while building the project, money-related ones included: what was seen, why it happened, how it was fixed and what stops it from happening again. Format decided in [D-022](decisions.md#d-022).

The question for each entry is not "who did it" but "what was missing in the system for this to happen". **Prevention** is, whenever possible, an automatic test or check; "be careful" does not scale. When no automatic prevention is possible yet, the entry says so.

Rules (test T-39): one card per error, in number order, with a fixed anchor (`<a id="e-004">`); under the title, `Date: YYYY-MM-DD · Step: <playbook step> · Status: <status>`, where the status starts with `Open`, `Fixed` or `Worked around` and may add a detail; fields **Symptom**, **Cause**, **Fix** and **Prevention**. Unlike decisions, an error card grows: updates are added as dated lines.

## Index

| ID | Date | Step | Error | Status |
|---|---|---|---|---|
| [E-001](#e-001) | 2026-12-03 | 0.1 | Open-Meteo returns 429 from the cloud machine | Open |
| [E-002](#e-002) | 2026-12-03 | 0.1 | ESIOS returns an Imperva 403 without a token | Worked around with retries; stays open for the daily flow |
| [E-003](#e-003) | 2026-12-03 | 0.1 | Some daily OMIE files only exist as version .2 or .3 | Fixed |
| [E-004](#e-004) | 2026-12-04 | 0.2 | The period-count check ignored clock changes | Fixed |
| [E-005](#e-005) | 2026-12-04 | 0.2 | The ESIOS download stopped on a read timeout | Fixed |
| [E-006](#e-006) | 2026-12-05 | 1.1 | PyTorch CPU wheels were blocked by the cloud network | Fixed |
| [E-007](#e-007) | 2026-12-05 | 1.1 | The ruff hooks reformatted the F0 evidence | Fixed before any commit |
| [E-008](#e-008) | 2026-12-05 | 1.1 | pip-audit could not audit PyTorch CPU | Fixed |
| [E-009](#e-009) | 2026-12-05 | 1.3 | The docker CI job took 7 minutes, over the 5-minute budget | Fixed |
| [E-010](#e-010) | 2026-12-05 | 1.3 | gitleaks missed about 1 ENTSO-E token in 12 | Fixed |
| [E-011](#e-011) | 2026-12-06 | 2.1 | A new cloud machine came with uv 0.11 and the project requires 0.13.12 | Fixed |
| [E-012](#e-012) | 2026-12-06 | 2.1 | The backfill found no OMIE daily files before 2023 | Fixed |
| [E-013](#e-013) | 2026-12-06 | 2.1 | gitleaks took an OMIE file name in a test for an API key | Fixed |
| [E-014](#e-014) | 2026-12-06 | 2.1 | A unit test read the Makefile, which the test image does not hold | Fixed |
| [E-015](#e-015) | 2026-12-06 | 2.2 | MIBGAS's 2021 CSV has no gas price for 1 January to 1 February 2021 | Fixed |
| [E-016](#e-016) | 2026-12-07 | 0.2 | D-014 stated a publication order that the probes contradict | Fixed |
| [E-017](#e-017) | 2026-12-07 | 2.3 | D-032 counted on submission times that ENTSO-E's API does not give | Fixed |
| [E-018](#e-018) | 2026-12-07 | 2.4 | An approved test said 23 April is a holiday in Catalonia | Fixed |
| [E-019](#e-019) | 2026-12-07 | 2.4 | A day without any price gave a mean of NaN instead of an empty value | Fixed before any commit |
| [E-020](#e-020) | 2026-12-07 | 3.1 | An approved test asked for a 92-quarter clock-change day, which only exists in the locked test period | Fixed |
| [E-021](#e-021) | 2026-12-07 | 3.1 | The first engine filtered knowledge times itself and imported the feature builder | Fixed before any commit |
| [E-022](#e-022) | 2026-12-07 | 3.1 | pytest tried to collect the error class `TestLockedError` as a test | Fixed before any commit |
| [E-023](#e-023) | 2026-12-08 | 3.2 | MLflow raises a SQLAlchemy 2.1 deprecation warning, which the strict test settings turned into failures | Worked around |
| [E-024](#e-024) | 2026-12-08 | 3.2 | Two new tests computed their expected values with made-up data that did not hold what they assumed | Fixed before any commit |
| [E-025](#e-025) | 2026-12-08 | 3.2 | The first MLflow logging could leave a half-logged run that was never completed | Fixed before any commit |
| [E-026](#e-026) | 2026-12-08 | 3.2 | Docker could not build on the cloud machine: Docker Hub's pull limit, then a stale daemon file after the machine slept | Worked around |
| [E-027](#e-027) | 2026-12-08 | 3.2 | The mixed naive's December 2024 error was attributed to the holidays without checking; the data shows wind spells | Fixed |
| [E-028](#e-028) | 2026-12-08 | 3.3 | The first analysis held that a day of uncertain wind might call for skipping the cycle with the same median; false for a fixed, risk-neutral plan | Fixed |
| [E-029](#e-029) | 2026-12-08 | 3.3 | The quarter-hour profile was not the same twice on the same data: polars' parallel sums added in a varying order | Fixed before any merge |
| [E-030](#e-030) | 2026-12-08 | 3.3 | Two expected values were wrong while writing the model tests: a Diebold-Mariano statistic worked out by hand, and a day count that forgot the clock change | Fixed before any commit |
| [E-031](#e-031) | 2026-12-08 | 3.3 | Five bugs found while writing LEAR and LightGBM, before any test or commit | Fixed before any commit |
| [E-032](#e-032) | 2026-12-08 | 3.3 | LightGBM imported its column list from the feature builder, which T-86 reserves for the feature store | Fixed before any merge |
| [E-033](#e-033) | 2026-12-09 | 3.3 | A resumed run reports only the time and fits of its last part: the machine restarted twice during the validation runs | Fixed |
| [E-034](#e-034) | 2026-12-09 | 3.3 | A network test of step 2.3 (T-07 on the real history) failed on an expression that polars no longer accepts | Fixed |
| [E-035](#e-035) | 2026-12-09 | 3.4 | A warning inside LEAR's parallel fits was lost, and it hid a degenerate test sample | Fixed |
| [E-036](#e-036) | 2026-12-09 | 3.4 | A trial overwrote the unit tests' `conftest.py` (the guard against the network) | Fixed |
| [E-037](#e-037) | 2026-12-09 | 3.4 | The mean of three models beating LightGBM was taken as proof that the network adds something | Fixed |
| [E-038](#e-038) | 2026-12-09 | 3.4 | The network's running time was estimated from the prototype's small network, and was about twice too low | Fixed |
| [E-039](#e-039) | 2026-12-09 | 3.4 | Four bugs of step 3.4 caught by its own tests before the commit | Fixed |
| [E-040](#e-040) | 2026-12-09 | 3.4 | The validation runs stopped when the cloud session went idle, although an end time had been set for them | Worked around |
| [E-041](#e-041) | 2026-12-09 | 3.4 | LightGBM started next to a network run oversubscribed the 4 cores and both crawled | Fixed |
| [E-042](#e-042) | 2026-12-09 | 3.4 | The network with extended inputs gave no forecast on the spring clock-change day | Fixed |
| [E-043](#e-043) | 2026-12-09 | 3.5 | The prototype's empirical copula carried the bias of the past weeks into the scenarios | Fixed |
| [E-044](#e-044) | 2026-12-09 | 3.5 | Two expected values of new step 3.5 tests were wrong on their first run | Fixed |
| [E-045](#e-045) | 2026-12-09 | 3.6 | The weeks of the permutation importance could run into the locked test period | Fixed |
| [E-046](#e-046) | 2026-12-09 | 3.6 | Four slips in the new step 3.6 unit tests, caught on their first run | Fixed |
| [E-047](#e-047) | 2026-12-09 | 3.6 | Validation was said to have 4 weekday national holidays; it has 7 | Fixed |
| [E-048](#e-048) | 2026-12-09 | 3.7 | The cloud machine can no longer build the images: its network refuses the Debian mirror | Fixed |
| [E-049](#e-049) | 2026-12-09 | 3.7 | The size of a registered version was put at a few MB before measuring it; it takes 22 MB | Fixed |
| [E-050](#e-050) | 2026-12-10 | 3.7 | The registry was designed for a new version every week; LEAR is refitted every day, so it gets one every day | Fixed |
| [E-051](#e-051) | 2026-12-10 | 3.7 | MLflow 3.18 warnings made every registration fail under the tests' warnings-as-errors | Fixed |
| [E-052](#e-052) | 2026-12-10 | 3.7 | Two slips in the new step 3.7 unit tests and code, caught on their first run | Fixed |
| [E-053](#e-053) | 2026-12-10 | 4.1 | The data copy was first rebuilt from the wrong folder | Fixed |
| [E-054](#e-054) | 2026-12-10 | 4.1 | The first tax scenario would have refunded tax at negative prices | Fixed before any code |
| [E-055](#e-055) | 2026-12-10 | 4.2 | Two slips in the new step 4.2 unit tests, caught on their first run | Fixed |
| [E-056](#e-056) | 2026-12-10 | 4.2 | T-86 refused the baselines' direct import of the feature builder | Fixed |
| [E-057](#e-057) | 2026-12-10 | 4.3 | The validation forecasts of F3 were lost with the machine used for F3 and had to be computed again | Fixed |
| [E-058](#e-058) | 2026-12-10 | 4.3 | The rank correlation of the euro report failed when two strategies tied | Fixed |
| [E-059](#e-059) | 2026-12-10 | 4.4 | Each results push read every saved file again, about ten minutes on the project folder | Fixed |
| [E-060](#e-060) | 2026-12-10 | 4.4 | The CVaR hand case of T-223 was first written with a wrong switch point, and T-222 without its limit under the tax | Fixed |
| [E-061](#e-061) | 2026-12-10 | 4.4 | Four wrong expectations in the new tests of step 4.4 | Fixed |
| [E-062](#e-062) | 2026-12-11 | 4.5 | A run on the test period could not resume: its own entry in the test log made the code look changed | Fixed |
| [E-063](#e-063) | 2026-12-11 | 4.5 | Four mistakes in the new tests of step 4.5 | Fixed |
| [E-064](#e-064) | 2026-12-12 | 5.1 | Checking some sources emptied the quarantine of the others | Fixed |
| [E-065](#e-065) | 2026-12-12 | 5.1 | Taking the results from the project folder took far too long | Worked around |
| [E-066](#e-066) | 2026-12-12 | 5.1 | The first run of the daily flow's tests took 22 minutes, and four of them were wrong | Fixed |
| [E-067](#e-067) | 2026-12-12 | 5.1 | The daily workflow ran and failed before AWS was set up | Fixed |
| [E-068](#e-068) | 2026-12-08 | 2.3 | ENTSO-E's gateway did not answer for a few minutes during the probe | Worked around |
| [E-069](#e-069) | 2026-12-11 | 2.3 | A scheduled probe of France did not run | Worked around |
| [E-070](#e-070) | 2026-12-13 | 2.3 | With France, the daily flow's tests first took more than twice as long | Fixed |
| [E-071](#e-071) | 2026-12-13 | 2.3 | Two new tests of France expected the wrong thing at first | Fixed |
| [E-072](#e-072) | 2026-12-20 | 5.1 | The AWS bootstrap failed on a tag with parentheses | Fixed |
| [E-073](#e-073) | 2026-12-20 | 5.1 | The AWS bootstrap filled CloudShell's 1 GB home | Fixed |
| [E-074](#e-074) | 2026-12-21 | 5.1 | GitHub's crons came hours late or never: no morning run of the daily flow arrived | Fixed |
| [E-075](#e-075) | 2026-12-22 | 5.2 | A test of the public page expected a line in the battery's chart, which draws bars | Fixed |
| [E-076](#e-076) | 2026-12-22 | 5.2 | The first design of the page's hover went over its size budgets with a year of days | Fixed |
| [E-077](#e-077) | 2026-12-22 | 5.2 | T-272 named the whole-day test without carrying its marker there | Fixed |
| [E-078](#e-078) | 2026-12-22 | 5.2 | A made-up AWS key in a test stopped the commit at the secrets hook | Fixed |
| [E-079](#e-079) | 2026-12-22 | 5.1 | E-074 said the morning run of 22 December was started by hand; the clock started it | Fixed |
| [E-080](#e-080) | 2026-12-22 | 5.1 | The first morning started by the clock went over the 20 minutes of T-252, mostly waiting for ENTSO-E | Fixed |
| [E-081](#e-081) | 2026-12-22 | 5.3 | A test read the build arguments of the publication wrongly | Fixed |
| [E-082](#e-082) | 2026-12-22 | 5.3 | The weekly security scan failed on 21 December and went unnoticed until the PR of step 5.3 | Fixed |
| [E-083](#e-083) | 2026-12-22 | 5.3 | Three Trivy exceptions said SQLite was not used, but MLflow's registry is a SQLite file | Fixed |
| [E-084](#e-084) | 2026-12-22 | 6.1 | The first drift method was credited with seeing faults that it does not see | Fixed |
| [E-085](#e-085) | 2026-12-22 | 6.1 | A correlation between drift and the model's results was an effect between two years | Fixed |
| [E-086](#e-086) | 2026-12-22 | 6.1 | The share of days with a drift signal was measured with limits that knew those days | Fixed |
| [E-087](#e-087) | 2026-12-22 | 6.1 | A fix of the 7-day drift window made it miss faults | Fixed |
| [E-088](#e-088) | 2026-12-22 | 6.1 | Three monitoring tests were wrong or too strict on their first run | Fixed |
| [E-089](#e-089) | 2026-12-22 | 6.2 | The first evening's results were said to include an official forecast of 22 December, which did not exist | Fixed |
| [E-090](#e-090) | 2026-12-22 | 6.2 | The calibrated history could not be put together: its first days had one column less | Fixed |
| [E-091](#e-091) | 2026-12-22 | 6.2 | Failures that change nothing marked the run as failed | Fixed |
| [E-092](#e-092) | 2026-12-22 | 6.2 | The made-up half of T-308 did not measure what the approved figures measured | Fixed |
| [E-093](#e-093) | 2026-12-22 | 6.2 | The first version of D-092 still called half-downloaded French days a problem | Fixed |
| [E-094](#e-094) | 2026-12-22 | 6.2 | The CI cut the tests at its 15 minutes, and two reported figures were wrong | Fixed |
| [E-095](#e-095) | 2026-12-22 | 6.3 | The network was measured with two years and a half of history missing | Fixed |
| [E-096](#e-096) | 2026-12-22 | 6.3 | D-044 said that every model recomputes the quarter-hour profile every day | Fixed |
| [E-097](#e-097) | 2026-12-23 | 2.4 | France's decision was first written with a number that another branch had already used | Fixed |
| [E-098](#e-098) | 2026-12-23 | 2.4 | Two LightGBM backtests at once slowed everything down, and a restart of the machine stopped them | Fixed |
| [E-099](#e-099) | 2026-12-23 | 2.4 | Two tests written before France was a group failed when it became one | Fixed |
| [E-100](#e-100) | 2026-12-23 | 6.2 | The spare evening run published the page without the real prices | Fixed |
| [E-101](#e-101) | 2026-12-26 | 5.2 | A run that came between two slots failed, because it built the page without the saved state | Fixed |
| [E-102](#e-102) | 2026-12-23 | 7.1 | The cost of AWS left out the reads, which grow every day | Open |
| [E-103](#e-103) | 2026-12-23 | 7.2 | Any failure to read the bucket was taken for "there is no set yet" | Fixed |
| [E-104](#e-104) | 2026-12-29 | 7.2 | The acceptance commands took the latest uv, which the project refuses | Fixed |
| [E-105](#e-105) | 2026-12-30 | 5.1 | A single error of OMIE marked the morning run as failed | Fixed |
| [E-106](#e-106) | 2026-12-30 | 8.1 | With the latest uv nobody could install the project | Fixed |
| [E-107](#e-107) | 2026-12-30 | 8.1 | The commands of the README asked for keys in a way it did not say | Fixed |
| [E-108](#e-108) | 2026-12-31 | 5.1 | The last day of the year marked the morning run as failed | Fixed |
| [E-109](#e-109) | 2027-01-01 | 8.2 | The wire of the first section of the README was broken | Fixed |

<a id="e-001"></a>
## E-001. Open-Meteo returns 429 from the cloud machine

Date: 2026-12-03 (23:07 UTC) · Step: 0.1 · Status: Open

- **Symptom**: `api.open-meteo.com` returns `429 Too Many Requests`, "Daily API request limit exceeded", with `X-RateLimit-Limit: 10000` and an 86,400 s window.
- **Cause**: Open-Meteo's free limit is per IP, and the cloud machine's outbound IP is shared with other users who use up the quota. `archive-api` and `historical-forecast-api` did respond.
- **Fix**: pending. Studied in the data audit (0.2) and in C-03 and C-15 (where the daily flow runs).
- **Prevention**: do not depend on `api.open-meteo.com` from shared IPs without retries and a fallback plan.

<a id="e-002"></a>
## E-002. ESIOS returns an Imperva 403 without a token

Date: 2026-12-03 (23:07 UTC) · Step: 0.1 · Status: Worked around with retries; stays open for the daily flow

- **Symptom**: `https://api.esios.ree.es/` returns 200, but `/indicators/600` returns 403 with the Imperva (Incapsula) page, REE's anti-bot protection.
- **Cause**: to be confirmed. It may be the missing token or a block on data-centre IPs. No attempt was made to get around the protection.
- Update 4 Dec 2026 (15:20 UTC): REData (`apidatos.ree.es`), which needs no token and worked the day before, also returned the Imperva page for a next-day load forecast query, after a few spaced-out requests. This suggests REE's protection watches cloud IPs, not only missing tokens.
- **Fix**: pending. Repeat the test once `ESIOS_API_TOKEN` is in the environment; in 0.2, measure whether the block is permanent or burst-based, and whether it affects GitHub Actions.
- Update 4 Dec 2026 (19:23 to 20:15 UTC, step 0.2, with the token): without the token ESIOS now answers a plain JSON 403 ("Forbidden"), so the token was the main cause. With the token, about one attempt in three still gets the Imperva page (25 of 75 logged attempts), with 15 to 30 s between requests, so it is not only a burst limit. Retrying after 30, 60 and 90 s always worked in the end. The full catalogue `/indicators` without filters is blocked every time; a text search (`?text=D+1`) returned the whole catalogue (1,461 indicators). No attempt was made to get around the protection (no browser imitation, no cookie tricks).
- **Fix for the audit**: `analysis/f0/audit/esios_client.py` retries with growing waits and logs every attempt (time, indicator, status, whether it was the Imperva page).
- **Still open**: whether GitHub Actions or AWS IPs are blocked more or less often; measured when the daily flow is built (F2, F5).
- **Prevention**: test T-10, approved for step 2.1: the ESIOS client of the daily flow retries after an Imperva page or a timeout and fails with a clear message when every attempt fails.
- Update 6 Dec 2026 (step 2.1): the ingestion's ESIOS client (`src/electricity_battery/ingest/sources.py`) retries after 30, 60 and 90 s, keeps at least 2 s between requests and logs each failed attempt without the token; T-10 is written. Still open for GitHub Actions and AWS (F5).

<a id="e-003"></a>
## E-003. Some daily OMIE files only exist as version .2 or .3

Date: 2026-12-03 · Step: 0.1 · Status: Fixed

- **Symptom**: `marginalpdbc_20251030.1` and `marginalpdbc_20251127.1` return "Página no encontrada" (page not found).
- **Cause**: OMIE republishes some days with a higher version number and version .1 stops being available (30 Oct 2025 exists as .3; 27 Nov 2025 as .2).
- **Fix**: the exploratory download tries the following versions. The F2 ingestion must look for the highest available version and record which one it used.
- **Prevention**: test T-02, approved for step 2.1: when OMIE has two versions of a day, the highest is used and recorded.
- Update 6 Dec 2026 (step 2.1): the ingestion applies it. The OMIE client tries .1 to .5 until one exists and then the next ones until one is missing, keeps every version found, and `latest_omie_prices` uses the highest and records it (T-02, T-56).

<a id="e-004"></a>
## E-004. The period-count check ignored clock changes

Date: 2026-12-04 · Step: 0.2 · Status: Fixed

- **Symptom**: the first run of `omie_quality.py` flagged all 18 clock-change days from 2018 to 2026 as having the wrong number of periods (for example 23 periods on 25 Mar 2018 where it expected 24).
- **Cause**: a bug in the check, not in the data. The expected number of hours was computed by subtracting two `datetime` objects with the same `ZoneInfo("Europe/Madrid")`; Python then subtracts wall-clock times and ignores the DST shift, so every day looked 24 hours long.
- **Fix**: convert both ends of the day to UTC before subtracting. After the fix, 0 days have an unexpected number of periods.
- **Prevention**: compute durations in UTC (the store will work in UTC inside, as planned in 4.3 of the guide). Candidate test for F2: the expected number of periods is 92, 96 and 100 on the three kinds of day after October 2025, and 23, 24 and 25 before.

<a id="e-005"></a>
## E-005. The ESIOS download stopped on a read timeout

Date: 2026-12-04 · Step: 0.2 · Status: Fixed

- **Symptom**: the yearly download of indicator 600 stopped in 2025 with `TimeoutError: The read operation timed out`.
- **Cause**: a full year of indicator 600 includes several countries in 15-minute periods and is slow to serve; the client only caught `URLError`, and a read timeout raises `TimeoutError`, which is not a `URLError`.
- **Fix**: the client treats `TimeoutError` and `ConnectionError` like a block (wait and retry), and the price is requested for Spain only (`geo_ids[]=3`), which makes the answer much smaller.
- **Prevention**: in F2, request only the geography needed and catch network errors explicitly.

<a id="e-006"></a>
## E-006. PyTorch CPU wheels were blocked by the cloud network

Date: 2026-12-05 · Step: 1.1 · Status: Fixed

- **Symptom**: resolving PyTorch from its CPU index failed with `tunnel error: unsuccessful` when fetching `https://download-r2.pytorch.org/whl/cpu/torch-2.15.0+cpu-...whl.metadata`.
- **Cause**: PyTorch's index lives at `download.pytorch.org`, already allowed in the cloud environment, but the index links point to the files on a second host, `download-r2.pytorch.org`, which was not allowed.
- **Fix**: `download-r2.pytorch.org` added to the allowed hosts of the cloud environment `electricity-battery`.
- **Prevention**: when a package comes from its own index, check where the files are served from, not only the index. CI (step 1.3) and Docker builds (step 1.2) need the same host reachable.

<a id="e-007"></a>
## E-007. The ruff hooks reformatted the F0 evidence

Date: 2026-12-05 · Step: 1.1 · Status: Fixed before any commit

- **Symptom**: the first `pre-commit run --all-files` rewrote 16 files of `analysis/f0` (formatting and lint fixes), although `pyproject.toml` excludes that folder from ruff.
- **Cause**: pre-commit passes each file to ruff by name, and ruff applies `exclude` to files it finds by itself, not to files named on the command line, unless `force-exclude = true`.
- **Fix**: the changes were undone before any commit (`git checkout -- analysis/`, restoring the committed versions) and `force-exclude = true` was added; the hooks then leave `analysis/f0` untouched.
- **Prevention**: run every new hook configuration once with `--all-files` before the first commit and check `git status` for files it should not touch.

<a id="e-008"></a>
## E-008. pip-audit could not audit PyTorch CPU

Date: 2026-12-05 · Step: 1.1 · Status: Fixed

- **Symptom**: `make audit` stopped with `torch: Dependency not found on PyPI and could not be audited: torch (2.15.0+cpu)`.
- **Cause**: the CPU build carries the local label `+cpu` of PyTorch's own index; pip-audit asks PyPI for that exact version, which PyPI does not have, and `--strict` turns the skip into a failure.
- **Fix**: `make audit` removes the `+cpu` label from the exported list before auditing, so torch is checked as 2.15.0. Security advisories are published per version, so they are the same for both builds. Result on 5 December 2026: no known vulnerabilities.
- **Prevention**: any package taken from a non-PyPI index needs the same check when it is added.

<a id="e-009"></a>
## E-009. The docker CI job took 7 minutes, over the 5-minute budget

Date: 2026-12-05 · Step: 1.3 · Status: Fixed

- **Symptom**: on the first run with a warm cache (pull request 7, commit 588248f) the jobs quality, tests and secrets took 23, 40 and 13 seconds, but docker took 7 minutes 17 seconds, over the budget of about 5 minutes set in D-020 (still under the 8-minute line that triggers a review).
- **Cause**: two parts. First, `make test-integration` built the application image a second time (43 seconds): the build actions use their own builder with the GitHub cache, and the plain `docker build` of the Makefile does not see that builder's layers; the comment in the workflow assumed it would. Second, with a 2 GB image most of the remaining time is moving layers, not building them: for each of the two images, about 60 seconds to load it into Docker and 40 to 65 seconds to save the cache.
- **Fix**: the workflow runs the integration tests directly on the two images already built, without the Makefile target. The second cause is kept for now and its time recorded; if the median goes over 8 minutes I review it, as D-020 says.
- **Prevention**: measure the first warm run of every new CI job before relying on a guess about caching, and read the step times, not only the total.

<a id="e-010"></a>
## E-010. gitleaks missed about 1 ENTSO-E token in 12

Date: 2026-12-05 (found on `main` after merging pull request 7) · Step: 1.3 · Status: Fixed

- **Symptom**: the CI run on `main` after merging pull request 7 failed in the tests job: `test_an_entsoe_shaped_token_is_blocked` (T-21) committed a random ENTSO-E-shaped token and gitleaks let it through. The same test had passed in the three runs of the pull request.
- **Cause**: no gitleaks rule knows ESIOS or ENTSO-E tokens; they were caught by the default generic rule, which only fires when the value looks random enough (an entropy threshold). A random UUID sometimes falls below it: through the pre-commit hook, 5 of 60 random tokens passed (about 8 %). The test was right to use a random token; it showed a real gap in the guard, not a flaky test.
- **Fix**: `.gitleaks.toml` keeps the default rules and adds two rules that match by shape, with no entropy threshold: `ESIOS_API_TOKEN` followed by 64 hexadecimal characters, and `ENTSOE_API_TOKEN` or the API's `securityToken` parameter followed by a UUID. The 7 tokens that had passed are now blocked, and so is a URL with `securityToken=`. The same file is used by the pre-commit hook and by the secrets job of the CI.
- **Prevention**: for every new token, a gitleaks rule by shape and a test with a random value of that shape (T-21 does this for ESIOS and ENTSO-E); never rely on the generic rule alone.

<a id="e-011"></a>
## E-011. A new cloud machine came with uv 0.11 and the project requires 0.13.12

Date: 2026-12-06 · Step: 2.1 · Status: Fixed

- **Symptom**: on the first machine used for F2, every `uv run` stopped with "Required uv version `>=0.13.12, <0.14` does not match the running version `0.11.32`".
- **Cause**: D-023 moved the project to uv 0.13.12 and its `required-version` stops any other series, as intended. During F1, uv had been updated by hand on one machine, but the cloud environment had no setup script, so each new machine still came with the uv of the base image.
- **Fix**: uv 0.13.12 installed on this machine (`pip install uv==0.13.12`, copied over the old binary in `/root/.local/bin`). The cloud environment `electricity-battery` now has a setup script that runs the same two commands on every new machine.
- **Prevention**: the setup script of the environment; `required-version` keeps stopping a machine with another series, with a clear message, as test T-43 checks. The script is proved on the next new machine; if it fails, the same message appears.

<a id="e-012"></a>
## E-012. The backfill found no OMIE daily files before 2023

Date: 2026-12-06 · Step: 2.1 · Status: Fixed

- **Symptom**: the first run of `make backfill FROM=2014-01-01` saved nothing for minutes: every OMIE daily file of 2018, from `marginalpdbc_20180101.1` to `.5`, returned 404.
- **Cause**: OMIE publishes daily `marginalpdbc` files only from 2023; 2018 to 2022 come as one zip per year (`marginalpdbc_2018.zip`), and nothing before 2018. The data audit noted the yearly zips, but the design of the client in step 2.1 assumed daily files for every year.
- **Fix**: the OMIE client downloads the yearly zip for 2018 to 2022 and the daily files from 2023 (`OMIE_ZIP_YEARS`); a reader reads every daily file inside the zip, all versions (the 2018 zip holds 4 July 2018 as .1 and .2). Checked on the real 2018 zip: 365 days, 23 and 25 hours on the clock-change days. The backfill had not saved anything and was started again.
- **Prevention**: test T-53 runs the backfill across the switch from yearly archives to daily files (30 Dec 2022 to 2 Jan 2023) and checks it equals loading day by day; T-55's network test reads the real 2018 archive, so a change in where OMIE keeps old years shows up in `make test-network`.

<a id="e-013"></a>
## E-013. gitleaks took an OMIE file name in a test for an API key

Date: 2026-12-06 · Step: 2.1 · Status: Fixed

- **Symptom**: in pull request 13 the secrets job of the CI failed: gitleaks's generic rule reported, in `tests/unit/test_ingest_landing.py`, the request key argument holding the OMIE file name marginalpdbc_20261205.1 as an API key. The pre-commit hook had not stopped it.
- **Cause**: two things. The generic rule fires on a name containing "key" followed by a value that looks random enough, and an OMIE file name passed that threshold: a false positive. And the commit was made on a new machine before `make install` had installed the git hooks, so the hook that scans staged changes never ran; running pre-commit afterwards on committed files scans nothing staged, so it passed.
- **Fix**: the literal moved to a constant (`DAY_FILE`), so the line no longer looks like a key. The commit already pushed keeps the line, and rewriting the branch history was not allowed, so `.gitleaksignore` lists that single finding by its fingerprint (commit, file, rule, line), with the reason; no file or rule is ignored as a whole.
- **Prevention**: `make install` (which installs the hooks) is the first step of every new work session, next to `make data-pull` (D-026). Before pushing, a local scan of the branch's commits with the same gitleaks as the CI. The CI's full-history scan stays the last guard, as it was here.

<a id="e-014"></a>
## E-014. A unit test read the Makefile, which the test image does not hold

Date: 2026-12-06 · Step: 2.1 · Status: Fixed

- **Symptom**: in pull request 13 the docker job of the CI failed: inside the test image (T-30) the T-55 test that checks the `network` marker and the `make test` line stopped with "No such file or directory: '/app/Makefile'". The other 82 unit tests passed there, and all of them passed on the machine.
- **Cause**: the test was written in `tests/unit`, whose tests also run against the installed package in the test image, but it reads the Makefile, a repository file that the image does not copy. Tests that need repository files belong in `tests/repo` (docs/tests.md). The local `make check` does not build the image, so only the CI saw it.
- **Fix**: that test moved to `tests/repo/test_test_markers.py`; the part of T-55 that checks unit tests cannot reach the network stays in `tests/unit`.
- **Prevention**: a test that opens a file outside the package or `tests/` goes in `tests/repo`. Before pushing a pull request that adds unit tests, run `make test-integration` (it runs the unit tests inside the test image) when Docker is available on the machine; the CI's docker job stays the guard.

<a id="e-015"></a>
## E-015. MIBGAS's 2021 CSV has no gas price for 1 January to 1 February 2021

Date: 2026-12-06 · Step: 2.2 · Status: Fixed

- **Symptom**: exploring the full backfill to set the validation thresholds, the gas table had 32 delivery days without a price in a row, 1 January to 1 February 2021. A second difference appeared later: the CSV gives 40.00 EUR/MWh for 17 July 2023, the workbook 27.01.
- **Cause**: the empty prices are in MIBGAS's own 2021 CSV; its 2021 Excel workbook has them. Step 2.1 had chosen the CSV for every year from 2021 without comparing it with the workbook.
- **Fix**: D-030: closed years come from the workbook, which wins when both exist, and the current year from the CSV. The reader learned the workbook's later sheet and column names. After the change, January 2021 is complete, the CSV and the workbook agree on 1,794 of 1,795 days (17 July 2023 is the exception), and the full history passes every critical rule.
- **Prevention**: a new source or file format is compared with another one for the same days before it is trusted, and the validation rules (R-16 no missing day, R-19 gas day without a price) report such gaps on every load.

<a id="e-016"></a>
## E-016. D-014 stated a publication order that the probes contradict

Date: 2026-12-07 · Step: 0.2 · Status: Fixed

- **Symptom**: D-014 (5 December 2026) says that ESIOS publishes the next day's prices about two hours after OMIE. The afternoon probes of the same day saw ESIOS's prices at 14:00 (stamp 13:58) and OMIE's file only between 14:00 and 15:00: ESIOS came first.
- **Cause**: the sentence was written in the morning, before the afternoon probes, from one observation on 4 December: ESIOS's stamp of 14:47 and OMIE's file first checked at 20:38, which shows when it was checked, not when it was published. A timing claim went into a decision without having been measured.
- **Fix**: a dated correction line in D-014 (the decision itself stands) and the measured times in [docs/data_audit.md](data_audit.md), section 4.
- **Prevention**: a claim about when a source publishes is written only from the probe log, naming the day it was measured. Step 2.3 turns the publication calendar into code constants with tests, so the backtest never depends on prose. No automatic check of prose is possible.

<a id="e-017"></a>
## E-017. D-032 counted on submission times that ENTSO-E's API does not give

Date: 2026-12-07 · Step: 2.3 · Status: Fixed

- **Symptom**: D-032 says that REE's publication hours of earlier years would be checked against ENTSO-E's record of submission times. When France was looked at (7 December 2026), the API's `createdDateTime` turned out to be the time of the response, not of the submission: there is no per-value submission time to check against.
- **Cause**: an assumption about what a source records went into a decision before a request had shown it. The ENTSO-E token had been checked with one request, which looked at the prices, not at the time fields.
- **Fix**: a dated correction line in D-032 (the decision stands: the margin and D-031's retries are the guard); France's hours are measured by probes of their own.
- **Prevention**: what a source records is stated only after a request has shown the field and its meaning, noted with the request. No automatic check of prose is possible.

<a id="e-018"></a>
## E-018. An approved test said 23 April is a holiday in Catalonia

Date: 2026-12-07 · Step: 2.4 · Status: Fixed

- **Symptom**: the approved list of tests of step 2.4 said that the share on holiday on 23 April is about Catalonia plus Aragon. Writing T-79 against the `holidays` library gave Aragon plus Castile and León (0.10).
- **Cause**: Sant Jordi (23 April) is a well-known day in Catalonia but not a public holiday there; Castile and León's holiday (Villalar) falls on the same day. The expected value was written from memory, not from the official calendar.
- **Fix**: T-79 checks Aragon plus Castile and León; corrected before the pull request.
- **Prevention**: expected values of holiday tests come from the library that follows the official gazettes, checked when the test list is reviewed, not written from memory.

<a id="e-019"></a>
## E-019. A day without any price gave a mean of NaN instead of an empty value

Date: 2026-12-07 · Step: 2.4 · Status: Fixed before any commit

- **Symptom**: with no price at all for day D (neither OMIE nor ESIOS), `price_lag1_mean` and `price_week_mean` came out as NaN (not a number) instead of empty. A model or a mean taken later would have spread the NaN, or a careless fill would have turned it into 0, a false price.
- **Cause**: the time-weighted mean divided a sum of nothing (0) by a total weight of nothing (0).
- **Fix**: `_time_weighted_mean` returns empty when there is no value.
- **Prevention**: T-83 (missing data) checks that every price feature is empty, never NaN or zero, when the prices are missing; T-85 checks that the real feature table has no NaN.

<a id="e-020"></a>
## E-020. An approved test asked for a 92-quarter clock-change day, which only exists in the locked test period

Date: 2026-12-07 · Step: 3.1 · Status: Fixed

- **Symptom**: T-94, as approved, computes a constant model's MAE by hand on "an hourly day, a 96-quarter day and a 92-quarter clock-change day". Writing it, the only 92-quarter day of the market (spring clock change in quarter-hours) turned out to be 29 March 2026, inside the test period that D-039 locks.
- **Cause**: the list was written from the kinds of day of D-003 without checking their dates against the periods decided minutes before.
- **Fix**: T-94 uses the autumn clock-change day of 26 October 2025 (100 quarter-hours, in validation), which tests the same thing: a day whose length is not 24 hours. The 92-quarter day is still covered by the feature tests (T-01, T-76).
- **Prevention**: none automatic; when a test needs a particular day, its date is checked against the locked test period before the list is presented.

<a id="e-021"></a>
## E-021. The first engine filtered knowledge times itself and imported the feature builder

Date: 2026-12-07 · Step: 3.1 · Status: Fixed before any commit

- **Symptom**: the first version of `backtest/engine.py` failed T-70 (only `clean/query.py` compares knowledge times) and T-86 (only the feature store imports the feature builder).
- **Cause**: the engine picked the training prices with its own `known_at <= decision time` filter, and imported two column lists from `features/build.py` to know which columns to poison.
- **Fix**: the training prices come from `clean.query.as_of` (the label history keeps the clean table's columns for that), and the poison only spares `resolution_min`, the one numeric key.
- **Prevention**: T-70 and T-86 caught it, as designed: a second place that decides what is known would let the backtest and the daily run see different things.

<a id="e-022"></a>
## E-022. pytest tried to collect the error class `TestLockedError` as a test

Date: 2026-12-07 · Step: 3.1 · Status: Fixed before any commit

- **Symptom**: importing the lock's error class into the test module stopped the collection with "cannot collect test class 'TestLockedError'" (the project turns warnings into errors).
- **Cause**: pytest collects every class whose name starts with `Test`.
- **Fix**: the class is `LockedPeriodError`.
- **Prevention**: the strict pytest configuration (`--strict-markers`, warnings as errors) is what made it visible; names of code classes avoid the `Test` prefix.

<a id="e-023"></a>
## E-023. MLflow raises a SQLAlchemy 2.1 deprecation warning, which the strict test settings turned into failures

Date: 2026-12-08 · Step: 3.2 · Status: Worked around

- **Symptom**: every test that logged a run in MLflow failed with "The ``noload`` loader strategy is deprecated" from SQLAlchemy's mapper setup.
- **Cause**: MLflow 3.18 still uses a loader strategy that SQLAlchemy 2.1 (2.1.10 in the lock) deprecates; the project turns every warning into an error in pytest.
- **Fix**: pytest lets through only that exact warning (`pyproject.toml`, with a comment pointing here). Logging works: the warning says the option may go in a future SQLAlchemy.
- **Prevention**: the filter names the message, not the whole category, so any other warning still fails. When Dependabot moves SQLAlchemy or MLflow, check whether the filter can go.

<a id="e-024"></a>
## E-024. Two new tests computed their expected values with made-up data that did not hold what they assumed

Date: 2026-12-08 · Step: 3.2 · Status: Fixed before any commit

- **Symptom**: T-104 expected 77.9 where the recipe gave 114.35; T-107 failed with a missing price a week before its first day.
- **Cause**: in T-104 the made-up lags are 24 hours of UTC earlier, so across the spring clock change (31 March 2024) the "same hour yesterday" of the made-up data was a neighbouring hour, while the hand computation assumed the same Madrid hour. In T-107 the made-up prices started one day before the run, but the weekly lag reaches seven days back. The recipe was right both times.
- **Fix**: T-104 uses summer-time days only (April to July 2024); T-107 makes prices from seven days before its first day.
- **Prevention**: made-up data for a test that computes by hand stays clear of clock changes unless the clock change is what it tests, and covers every lag the feature table holds.

<a id="e-025"></a>
## E-025. The first MLflow logging could leave a half-logged run that was never completed

Date: 2026-12-08 · Step: 3.2 · Status: Fixed before any commit

- **Symptom**: the first `electricity-battery track` on the real runs failed (the number of fits is an integer, read as a list), and the second one reported the runs as already logged.
- **Cause**: the run was created in MLflow before its metrics were computed, so the failure left a run with its tags and no metrics; the check "already logged" only looked for the tag.
- **Fix**: metrics, parameters and tags are computed before anything is written; a run already in the store is kept only if it finished, otherwise it is deleted and logged again.
- **Prevention**: T-109 checks that a logged run is finished and that its figures are those of `summary.json`.

<a id="e-026"></a>
## E-026. Docker could not build on the cloud machine: Docker Hub's pull limit, then a stale daemon file after the machine slept

Date: 2026-12-08 · Step: 3.2 · Status: Worked around

- **Symptom**: on 7 Dec 2026 at night, building the image to measure its size with MLflow failed with HTTP 429 from Docker Hub; the next morning `dockerd` would not start.
- **Cause**: Docker Hub limits anonymous pulls per address, and the cloud machine shares its address; when the machine is suspended, `dockerd` dies and leaves `/var/run/docker.pid` behind, which stops the next start.
- **Fix**: waited for the limit to reset; removed the stale pid file and started `dockerd` again. The image was then measured (2.96 GB).
- **Prevention**: on the cloud machine, remove `/var/run/docker.pid` before starting `dockerd` after a pause. The CI is not affected (GitHub's runners pull with their own limits).

<a id="e-027"></a>
## E-027. The mixed naive's December 2024 error was attributed to the holidays without checking; the data shows wind spells

Date: 2026-12-08 · Step: 3.2 · Status: Fixed

- **Symptom**: the description of pull request #20, and the first version of `docs/backtest.md`, said the mixed naive lost in December 2024 "because of the holidays".
- **Cause**: a plausible explanation written without looking at the days. Day by day, the big misses are not holidays: wind came and went in spells (REE's forecast 16.1 GW on Sunday 8 December, price 22 EUR/MWh; 1.3 GW on Sunday 29 December, 136 EUR/MWh), so last week's same weekday was often another regime.
- **Fix**: the documents give the measured cause, corrected the same day.
- **Prevention**: a cause given for a result is checked against the data first, or said to be a guess.

<a id="e-028"></a>
## E-028. The first analysis held that a day of uncertain wind might call for skipping the cycle with the same median; false for a fixed, risk-neutral plan

Date: 2026-12-08 · Step: 3.3 · Status: Fixed

- **Symptom**: the first explanation of why the models forecast quantiles (D-046) held that two days with the same median but a wide range on one of them (uncertain wind) might lead the battery to skip the cycle on that day.
- **Cause**: an example given without working it out. With a plan fixed the day before and no aversion to risk, the expected profit of a schedule depends only on the mean price of each period, so the spread alone does not change the best schedule.
- **Fix**: corrected the same evening: quantiles matter for risk (the worst days, the days with losses, the CVaR of `docs/problem.md`), for bids with a price limit (which are not linear in the price), for the tails (negative prices and spikes) and for checking coverage.
- **Prevention**: an example of how a forecast changes a decision is worked through with the battery's own rules before it is given.

<a id="e-029"></a>
## E-029. The quarter-hour profile was not the same twice on the same data: polars' parallel sums added in a varying order

Date: 2026-12-08 · Step: 3.3 · Status: Fixed before any merge

- **Symptom**: the first validation runs of `lear_1092` (official plan) and `lightgbm_from_2019` stopped in the leak audit: "gave two different forecasts for 2025-10-28 with the same data". The unit test of T-112 that compares two profiles also failed. Twenty fits of the profile on the same real training rows were not all equal.
- **Cause**: the profile of D-044 used polars' `mean().over(...)` and `group_by().agg(mean)`. Polars adds in parallel and the order of the additions can change from one call to the next, so the last bits of a mean could differ. LEAR's own fits were identical every time; only quarter-hour days (where the profile is on) were affected. The fallback run of `lear_1092` had passed its audit by chance on other days.
- **Fix**: the profile and the move from periods to hours now sum with numpy in a fixed order (`np.bincount` over rows sorted by day, hour and period), so the same data gives the same bits. The stopped runs and the one that had finished were deleted and run again with the fixed code.
- **Prevention**: the audit did its job; every new aggregation of a recipe that feeds a forecast is sorted and summed in a fixed order, and T-112 checks that two fits are identical.

<a id="e-030"></a>
## E-030. Two expected values were wrong while writing the model tests: a Diebold-Mariano statistic worked out by hand, and a day count that forgot the clock change

Date: 2026-12-08 · Step: 3.3 · Status: Fixed before any commit

- **Symptom**: T-122's hand example expected a statistic of -5.3452 and the code gave -5.3936; T-120 expected the 56 days of inner validation to hold 56 x 24 = 1,344 hours and found 1,343.
- **Cause**: an arithmetic slip in the hand calculation (the test's own step-by-step lines give -5.3936: mean -4/3, variance 0.30556, DM -5.9084, times the correction sqrt(5/6)); and the made-up period included 31 March 2024, the spring clock change, a day of 23 hours.
- **Fix**: the expected value is -5.3936; T-120 counts the hours of those 56 days and states the lost hour.
- **Prevention**: hand values are computed twice (on paper and by a short script) before they go into a test; made-up periods state whether they cross a clock change.

<a id="e-031"></a>
## E-031. Five bugs found while writing LEAR and LightGBM, before any test or commit

Date: 2026-12-08 · Step: 3.3 · Status: Fixed before any commit

- **Symptom**: trying the new recipes on real days: LEAR gave no model at all; a day with too few complete days for LEAR stopped with a polars shape error; the move to hours failed with a duplicated `hour` column; the quantile check failed with "nested object types"; LightGBM stopped with a fatal error about changing `min_data_in_leaf` on a data set built once.
- **Cause**: in order, the feature table on disk had been built before the three new columns (every LEAR row had empty inputs); a model with no fit built an empty table; the keys of the hours were also among the averaged columns; a list of expressions was passed as one argument to `select`; LightGBM filters features by `min_data_in_leaf` when a data set is built unless told not to.
- **Fix**: the features were rebuilt; a model without fits forecasts nothing (counted as missing); the keys are left out of the averaged columns; the expressions are passed one by one; the tuning data sets are built with `feature_pre_filter` off (the check set too, with the same setting, so LightGBM does not warn).
- **Prevention**: after adding a feature column, `make features` runs before any model; tests T-113, T-114 and T-118 cover the other four.

<a id="e-032"></a>
## E-032. LightGBM imported its column list from the feature builder, which T-86 reserves for the feature store

Date: 2026-12-08 · Step: 3.3 · Status: Fixed before any merge

- **Symptom**: `make check` failed T-86 ("only the feature store calls the feature builder"): `backtest/gbm.py` imported `columns` from `features/build.py`.
- **Cause**: the list of features (what they are) and the code that computes them lived in the same module, so asking for the list looked like reaching the builder.
- **Fix**: the list (`Feature`, `FEATURES`, the groups and `columns`) moved to `features/catalogue.py`; the builder and LightGBM import it from there, and T-86 holds unchanged.
- **Prevention**: `make check` runs before every commit that is pushed; work-in-progress commits are no exception.

<a id="e-033"></a>
## E-033. A resumed run reports only the time and fits of its last part: the machine restarted twice during the validation runs

Date: 2026-12-09 · Step: 3.3 · Status: Fixed

- **Symptom**: the cloud machine restarted twice while the validation runs of step 3.3 were going, stopping them. The engine resumed them where they were and gave the same forecasts (T-96), but `summary.json` of a resumed run gives the `seconds` and `fits` of the last part only (`lightgbm_from_2019`, official plan: 336 s and 13 fits, for about 1,200 s and 53 fits in all).
- **Cause**: since step 3.1 the engine measures time and counts fits within one call of `run`; nothing carries them over a stop.
- **Fix**: approved on 9 December 2026. The run folder keeps `progress.json`, the running total of time and fits, written after every day; a resumed run adds its own part to it, so its summary gives the whole cost. T-96 checks it. The validation runs of step 3.3 were made before the fix, so their times in `docs/backtest.md` are measured from the times the day files were written (gaps over 10 minutes, the stops, left out), and T-123 checks the 2 h budget of D-041 that way as well as with the summary.
- **Prevention**: T-96 checks that a resumed run reports the time and fits of every part. Long runs go on a machine that stays up when one is available.
- 2026-12-09 (step 3.4): the command line still printed the fits of the last part next to the total seconds ("46 fits in 6270.2 s" for a resumed run of 53 fits). It now prints the run's total and this part's fits; `summary.json` was already right.

<a id="e-034"></a>
## E-034. A network test of step 2.3 (T-07 on the real history) failed on an expression that polars no longer accepts

Date: 2026-12-09 · Step: 3.3 · Status: Fixed

- **Symptom**: running the network tests before the pull request of step 3.3, `test_t07_the_real_history_never_shows_a_value_before_its_hour` stopped with "replace-time-zone operation not supported for dtype duration".
- **Cause**: in `latest_plan = day.cast(Datetime) + pl.duration(hours=11).dt.replace_time_zone(...)`, the time zone was applied to the 11 hours, not to the sum (the method binds before the `+`). The network tests are not in the CI and only some of them were run in steps 3.1 and 3.2, so it went unseen.
- **Fix**: the sum is built first and the time zone set on it; the test passes on the real history (88 s). What it checks did not change.
- **Prevention**: before each pull request the whole of `make test-network` runs (the live downloads included), not only the tests of the step.

<a id="e-035"></a>
## E-035. A warning inside LEAR's parallel fits was lost, and it hid a degenerate test sample

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: measuring coverage for D-049, the function that fits each hour of LEAR showed as never run, though the tests use it. Running joblib in the test's own process to measure it, T-121 failed on a scikit-learn warning: "Regressors in active set degenerate" (LARS dropping an input).
- **Cause**: joblib ran the 24 hourly fits in separate processes, which coverage did not follow and where pytest's rule that a warning is an error does not reach, so the warning was never seen. The made-up prices of T-121 lie on a straight line, so the price lags are exact combinations of one another. On the real data (both plans, four validation days) LEAR gives no warning.
- **Fix**: during the unit tests joblib runs in threads of the test's process (`tests/unit/conftest.py`, test T-128); T-121 uses made-up prices with seeded noise.
- **Prevention**: T-128 keeps parallel work inside the test's process, so coverage and the warning rule see it; the coverage floors of D-049 make an unmeasured function visible.

<a id="e-036"></a>
## E-036. A trial overwrote the unit tests' `conftest.py` (the guard against the network)

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: after a trial for E-035, the unit tests stopped at collection: `test_offline.py` could not import `NetworkUsedError` from `tests/unit/conftest.py`.
- **Cause**: to try joblib in threads, a throwaway fixture was copied onto `tests/unit/conftest.py`, thought to be absent (only `tests/conftest.py` had been checked), and then deleted, removing the file that keeps unit tests off the network (T-55).
- **Fix**: the file was restored from git before any commit; nothing was lost. The fixture was then added to it for good.
- **Prevention**: trials go in a folder outside the repository, and `git status` is checked after each one.

<a id="e-037"></a>
## E-037. The mean of three models beating LightGBM was taken as proof that the network adds something

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: the first draft of D-053 held that if the mean of LEAR, LightGBM and the network beat LightGBM alone, the network brings information the classical models lack. My review showed that the right test is the mean of the three against the mean of the two classical models.
- **Cause**: the mean of the three can beat LightGBM only because LEAR and LightGBM already offset each other, with no help from the network. The comparison used the wrong reference.
- **Fix**: D-053 has two combinations, `combination_classics` and `combination_with_mlp`; the network adds something if the second beats the first by Diebold-Mariano (T-142).
- **Prevention**: a claim that a component adds something is tested against the same system without that component (an ablation), never against a different single model.

<a id="e-038"></a>
## E-038. The network's running time was estimated from the prototype's small network, and was about twice too low

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: the four network runs (two recipes, two plans) were expected to take about 2 h of machine time in all; they took about 4 h.
- **Cause**: the estimate used the prototype's network (two layers of 256, about 30 s per refit of five seeds). The tuning of D-052 picks larger networks (three layers of 512 with a low learning rate, so more epochs), and a refit of five seeds takes 45 to 90 s with 4 threads.
- **Fix**: measured one refit with 1, 2 and 4 threads (139, 107 and 89 s): two runs side by side with 2 threads each finish sooner than one after another with 4. The four runs went in two lanes, one per plan, and the estimate was corrected before the results.
- **Prevention**: time estimates for a tuned recipe are measured on the largest settings the tuning can pick, not on a fixed prototype; T-141 records each run's training time and warns above the 2 h budget of D-041.

<a id="e-039"></a>
## E-039. Four bugs of step 3.4 caught by its own tests before the commit

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: while writing T-130 to T-140, four tests failed on the first run.
- **Cause**: (1) the pinball loss built its quantile levels in float32 even for float64 levels (0.1 became 0.10000000149), off by 1e-7 from the hand computation (T-131); (2) the combination module imported the backtest engine, which T-101 forbids for model modules; (3) T-139's LEAR member had a 60-day window, too short to hold 40 days of training and 56 days of out-of-sample errors, so its quantiles were all missing; (4) T-133 compared predictions computed with gradients on, which PyTorch refuses to turn into numbers.
- **Fix**: (1) the levels take the dtype of the forecast; (2) the combination runs from `engine.run_combination`, and `combine.py` stays pure; (3) T-139 uses a 120-day window; (4) predictions in the test run under `torch.no_grad()`.
- **Prevention**: the tests did their job; the pinball loss is compared with the scoring metric on the same numbers (T-131) and the combination with a hand computation (T-139).

<a id="e-040"></a>
## E-040. The validation runs stopped when the cloud session went idle, although an end time had been set for them

Date: 2026-12-09 · Step: 3.4 · Status: Worked around

- **Symptom**: the network's validation runs, started in the background at 12:14 Madrid, stopped at about 12:33; an hour later the machine had just restarted (uptime 0 minutes) and the day files had not moved. They had been expected to end around 16:00.
- **Cause**: the cloud machine that runs this work is suspended when the work session goes idle, and background processes stop with it. This was known (the same happened during step 3.3, at night), and the end time was still set as if the runs would go on alone.
- **Fix**: nothing was lost: a run resumes where it stopped (the fix of E-033), in the same folder, and its time counts only the parts that ran. The runs were started again at 13:22 and the session kept active, watching them in 10-minute steps, until they ended.
- **Prevention**: a long run on the cloud machine goes with an active session that watches it to the end; any estimated end time accounts for that.
- **Update (2026-12-10, step 4.3)**: it happened again without the session being left idle: an error of the service that hosts the work session interrupted it at 13:06 Madrid, the automatic retry came about 80 minutes later, and by then the machine had restarted and both validation runs had stopped. Nothing computed was lost: the files were still on the machine and copied to the project folder (D-065), and both runs went on from their last day. A run's id includes the commit, so the network's run was resumed from a separate checkout of the commit it started with. The same happened at 16:44 Madrid (retry about 2.6 hours later), with LightGBM's fallback run at 364 of 365 days; it went on from there. Since D-065 the most such a stop can cost is 10 minutes of computing, plus the wait.
- **Update (2026-12-11, step 4.5)**: a third cut, from 23:57 to 00:21 Madrid, restarted the machine during the one run on the test period (LEAR at 223 of 365 days, the networks at 63 and 14). Nothing was lost: each run resumed from its last day once the problem of E-062 was solved.
- **Update (2026-12-12, step 5.1)**: a fourth cut: an error of the service interrupted the session at 22:34 Madrid on 11 December and the machine stayed off until 06:05. It stopped a copy of results from the project folder running in the background (E-065); nothing computed was lost, and the copy was made again in about a minute. The daily flow itself does not run on this machine (D-070).

<a id="e-041"></a>
## E-041. LightGBM started next to a network run oversubscribed the 4 cores and both crawled

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: the ablation `lightgbm_from_2023_lear_information`, started when one lane of network runs finished, spent 35 minutes in its leak audit without finishing it (15 small fits that take about a minute alone). One fit measured meanwhile took 142 s.
- **Cause**: LightGBM asks for 4 threads (`gbm.THREADS`) and the network run still going asked for 2, on a 4-core machine. OpenMP threads that wait for each other spin, so with more threads than cores both runs slowed far more than in proportion. The threads of the network had been measured alone, not next to LightGBM.
- **Fix**: the ablation was stopped (it had written nothing) and runs after the networks, alone. The network's official run with extended inputs shared the machine for those 35 minutes, so its measured time is higher than it would be alone; `docs/backtest.md` says so.
- **Prevention**: runs go side by side only when their threads add up to the cores at most (two networks at 2 threads each); LightGBM runs alone.
- **Update (2026-12-10, step 4.3)**: LightGBM was started next to two network runs again while the validation forecasts were being regenerated. It was noticed a minute later on reading this card, before its leak audit had written anything, and stopped; it runs after the networks, alone. The rule lived only in this card; the notes of the regeneration now list LightGBM last.

<a id="e-042"></a>
## E-042. The network with extended inputs gave no forecast on the spring clock-change day

Date: 2026-12-09 · Step: 3.4 · Status: Fixed

- **Symptom**: the validation run of `mlp_extended_from_2019`, official plan, scored 99.74 % of the time: the 23 hours of 30 March 2025, the spring clock-change day, had no forecast. Its fallback run and the network with LEAR's inputs had none missing.
- **Cause**: the extended inputs of the official plan add the wind and solar forecasts hour by hour. LEAR's inputs fill the missing 02:00 of that day with the mean of the hours around it (`quarters.fill_missing_hours`, step 3.3), but the extra hourly inputs were pivoted without it, so the day had an empty input: it got no forecast and the same days of earlier years were left out of training.
- **Fix**: the extra hourly inputs are filled the same way; the official run of `mlp_extended_from_2019` was made again with the fix. The other network runs, the combinations and the fallback run do not use those inputs and were not affected.
- **Prevention**: T-130 gains a 23-hour day with the extended inputs (approved on 9 December 2026); the coverage check of T-141 (at least 99.5 %) let one day through, so the per-day notes of every run are looked at, not only the share.

<a id="e-043"></a>
## E-043. The prototype's empirical copula carried the bias of the past weeks into the scenarios

Date: 2026-12-09 · Step: 3.5 · Status: Fixed

- **Symptom**: the prototype that supported D-055 was measured on the hourly days only. On the whole validation period, the first run of the code (the mean of the three models, 56 days) scored worse than independent scenarios on the energy score on the quarter-hour days (97.05 against 94.39, October and November 2025; 4.89 worse per day in November, about 2.9 standard errors). The copula had until then been considered the best of the four overall.
- **Cause**: the copula used the past days' PIT values as they were. In October 2025 the actual prices fell mostly above the median forecast and in November mostly below (60 % of the periods under the median), so November's scenarios inherited October's "high" and were shifted up and spread wider than the history (standard deviation of the scaled deviations 0.88 against 0.70). The copula should carry how the periods move together, not the level of past weeks.
- **Fix**: within each period the pool's PIT values are replaced by their ranks, spread evenly in (0, 1), the usual empirical copula: the levels come only from tomorrow's calibrated quantiles. Energy score over the 337 days: 59.37 against 59.81 for independent scenarios (60.59 error days, 62.25 comonotone); variogram 2,290, the best of the four. Corrected the same evening.
- **Prevention**: T-151 checks on made-up days that the scenarios below each quantile are its share (±3 points), and T-154 reports the copula against independent scenarios on the real data; a prototype is measured over the whole period, with its segments, before it supports a decision.

<a id="e-044"></a>
## E-044. Two expected values of new step 3.5 tests were wrong on their first run

Date: 2026-12-09 · Step: 3.5 · Status: Fixed

- **Symptom**: before the commit, two of the new unit tests failed on their first run while the code was right: T-145 expected 56 days in the window of 31 March 2024 although the two days without forecasts it had put on 20 and 21 February were inside that window, and T-148 expected more than 80 of 96 random prices inside the tails' reach where 73 were.
- **Cause**: the expected values were written without counting the window by hand (T-145) and from a guess about random data (T-148).
- **Fix**: the days without forecasts moved to 1 and 2 February, so the window of 10 March holds them (54 days) and that of 31 March does not (56); T-148 checks that both cases, inside and beyond the tails, occur.
- **Prevention**: a test's expected value is worked out by hand from its own data before it is written, as in T-144.

<a id="e-045"></a>
## E-045. The weeks of the permutation importance could run into the locked test period

Date: 2026-12-09 · Step: 3.6 · Status: Fixed

- **Symptom**: the first version of the global importance of D-058 forecast the 7 days that start at each of the 8 sample days of D-057; the last sample day is 28 November 2025, so its week reached 1 to 4 December 2025, days of the locked test period (D-039). Seen in the code on launching the real-data run, before it got there; nothing of the test period was computed.
- **Cause**: the week was counted forward from each day without a bound, and the function took its rows straight from the feature table, outside the engine's lock.
- **Fix**: the weeks stop at the last day of the period, and the function refuses, with the lock of D-039, any range that touches the test period.
- **Prevention**: a unit test asks for a week that reaches December 2025 and expects the lock's error. Any new code that reads days of the feature table on its own goes through `check_lock`.

<a id="e-046"></a>
## E-046. Four slips in the new step 3.6 unit tests, caught on their first run

Date: 2026-12-09 · Step: 3.6 · Status: Fixed

- **Symptom**: before the commit, four of the new unit tests failed on their first run: (1) T-157 expected 12 weekend days in 1 April to 10 May 2025, which has 11; (2) the made-up network of T-163 had 2 networks where the model keeps 5, and broke its own forecast; (3) with random weights the network missed T-163's 1 % of integrated gradients by up to 40 % on some hours; (4) the same explanation computed twice differed in the last digits.
- **Cause**: (1) counted by guess; (2) the test built the model by hand without reading that it averages exactly five seeds (D-052); (3) a network with random weights is far rougher than a trained one, and 64 steps do not follow it (the real network's error on the example of D-058 is 0.1 %); (4) PyTorch's multi-threaded sums are not always added in the same order.
- **Fix**: (1) 11 days; (2) five networks; (3) the made-up network is trained for 30 epochs first (its error is then at most 0.3 % over the 24 hours), the same 1 % and 64 steps as approved; (4) the shares of two runs must agree within 1e-9 EUR/MWh and the forecast exactly.
- **Prevention**: as E-044, an expected value is worked out by hand before it is written, and a model built by hand in a test copies the shapes of the real one.

<a id="e-047"></a>
## E-047. Validation was said to have 4 weekday national holidays; it has 7

Date: 2026-12-09 · Step: 3.6 · Status: Fixed

- **Symptom**: the first draft of D-057 said that validation has 4 weekday national holidays (25 December, 1 and 6 January, 1 May) and that the candidate's MAE on them is 15.5 against 45.0 for a naive forecast. The test of T-161 found 7 (also 6 December 2024, Good Friday 18 April and 15 August 2025), 5 of them on the calibrated days, with an MAE of 12.75 against 25.71 (naive daily) and 38.84 (naive mixed).
- **Cause**: the prototype picked the holidays by hand from memory instead of from the calendar of the feature table, and scored the uncalibrated run on every day.
- **Fix**: the test takes the holidays from the feature table's own flags (`behaviour.weekday_holidays`) and scores the calibrated run on its calibrated days; D-057 gives the right figures. The conclusion (the candidate knows a holiday is not a working day) does not change.
- **Prevention**: a reported figure comes from the code that the test will run, not from a prototype's hand-made list.

<a id="e-048"></a>
## E-048. The cloud machine can no longer build the images: its network refuses the Debian mirror

Date: 2026-12-09 · Step: 3.7 · Status: Fixed

- **Symptom**: building the Dockerfile of D-059 on the cloud machine stops at `apt-get install libgomp1` (the system library LightGBM needs, D-046): first "Could not resolve 'deb.debian.org'", then, through the proxy, 405 for plain HTTP and 403 for `deb.debian.org:443`, which the session's network settings do not allow.
- **Cause**: the cloud machine now reaches the internet only through a proxy that refuses plain HTTP and allows a list of hosts; the Debian mirror is not on it. The images built here until 9 December were built when that host was reachable.
- **Fix**: none here; the change of D-059 is built and tested by the CI, whose Docker job runs on GitHub's machines with open network access (T-23 to T-30, T-170). Code that does not touch the Dockerfile is not affected: `make check` needs no Docker.
- **Prevention**: a change to the Dockerfile goes to a pull request and is verified in its CI, and the pull request says so; the host is not routed around.
- **Correction (2026-12-10)**: on 9 December 2026 at 23:46 Madrid, `deb.debian.org` was added to the hosts the cloud environment allows, and the images build here again: apt goes over HTTPS through the proxy (the proxy's CA mounted readable for apt's own user), with a local copy of the Dockerfile that changes only the mirror's scheme. With the libraries' layer in the cache, a change in `src/` rebuilt in 2.6 s, which is what D-059 was for. The Dockerfile in the repository is unchanged.

<a id="e-049"></a>
## E-049. The size of a registered version was put at a few MB before measuring it; it takes 22 MB

Date: 2026-12-09 · Step: 3.7 · Status: Fixed

- **Symptom**: the first draft of D-060 said that a version would take "a few MB". Measured on the members fitted for 20 November 2025, it takes about 22 MB (network 14.8, LightGBM 7.1, LEAR 0.2), and with a version every day (E-050) the store would grow by about 8 GB a year per plan without a clean-up.
- **Cause**: a guess from LEAR's size; the network keeps five seeds and LightGBM seven models of up to 1,000 trees.
- **Fix**: measured and corrected before the decision was taken; D-060 and D-061 give the measured sizes, and T-182 checks them on real versions (22.6 MB official, 7.6 MB fallback; under 50 MB).
- **Prevention**: as E-044, a reported figure is measured first, or said to be a guess.

<a id="e-050"></a>
## E-050. The registry was designed for a new version every week; LEAR is refitted every day, so it gets one every day

Date: 2026-12-10 · Step: 3.7 · Status: Fixed

- **Symptom**: the first draft of D-061 described a weekly version and a clean-up keeping the last 12 versions (12 weeks). LEAR is refitted every day (D-045, and the refit policies of step 3.7 show it is worth it), so a new forecaster, and a new version, appears every day: 12 versions would be 12 days.
- **Cause**: LightGBM's weekly refit (D-047) was taken for the whole forecaster's.
- **Fix**: the draft was withdrawn and rewritten with daily versions and a clean-up by age (30 days plus the champion, the challenger and the versions a rollback could reach); the decision was taken on the corrected draft. T-174 checks the calendar of refits member by member.
- **Prevention**: the pace of a combination is that of its fastest member; checked against each member's recipe before it is written.

<a id="e-051"></a>
## E-051. MLflow 3.18 warnings made every registration fail under the tests' warnings-as-errors

Date: 2026-12-10 · Step: 3.7 · Status: Fixed

- **Symptom**: the first run of the registry's unit tests failed at the first registration: MLflow 3.18 writes files with `codecs.open`, which Python 3.14 deprecates, and the tests turn every warning into an error (`filterwarnings = error`). Two more warnings appeared on every save ("An input example was not provided", "Failed to infer signature from type hint"), and one on import ("Any type hint is inferred as AnyType").
- **Cause**: MLflow reads the type hints of the model's `predict` to guess a signature, cannot read a polars frame, and warns inside a filter of its own (`filter_user_warnings_once`) that a caller's filter cannot override; the other warnings come from MLflow's own code.
- **Fix**: the registry gives the signature itself, so `predict` shows MLflow no type hints to read; the input-example and `codecs.open` warnings are ignored only around the call that saves a version, and the import warning only around the import, each with a comment. Nothing is ignored for the whole test run.
- **Prevention**: a warning of a library is silenced only where it is raised, with its exact message, never globally (as E-023).

<a id="e-052"></a>
## E-052. Two slips in the new step 3.7 unit tests and code, caught on their first run

Date: 2026-12-10 · Step: 3.7 · Status: Fixed

- **Symptom**: before the commit, two of the new unit tests failed: (1) T-171 found an empty `mlflow` folder in the data folder when `MLFLOW_TRACKING_URI` pointed elsewhere; (2) T-172 expected the missing columns named as `price_lag1, hour`; the code names them `hour, price_lag1`.
- **Cause**: (1) the registry created the default folder whenever the store was a SQLite file, also when that file was somewhere else; (2) the test wrote the columns in the order it dropped them, the code in the signature's order.
- **Fix**: (1) the default folder is created only when no `MLFLOW_TRACKING_URI` is set; (2) the test expects the signature's order, which is the order a person reads in `signature.json`.
- **Prevention**: as E-046, the expected text of an error message is taken from the rule the code follows (here, the signature's order), not from how the test built its input.

<a id="e-053"></a>
## E-053. The data copy was first rebuilt from the wrong folder

Date: 2026-12-10 · Step: 4.1 · Status: Fixed

- **Symptom**: on a new cloud machine, `make data-pull DATA_COPY=/mnt/project-files/datos` rejected every landing file ("cannot be read") after 4.5 minutes, and rebuilt nothing.
- **Cause**: the folder given was the parent of the copy; the landing files are in `datos/landing`, which is already the Makefile's default. The command was typed from memory instead of using the default.
- **Fix**: `make data-pull` with the default folder rebuilt the raw tables in 4 minutes (109,515 OMIE prices, 422,763 ESIOS values, 5,836 gas prices) and `make clean-data` the clean table in 6 s. Nothing was written to the data folder by the failed run, because each card is checked before its file is used (D-026).
- **Prevention**: the Makefile's default is the right folder, so `make data-pull` takes no argument; the checks of D-026 refused the wrong folder without harm.

<a id="e-054"></a>
## E-054. The first tax scenario would have refunded tax at negative prices

Date: 2026-12-10 · Step: 4.1 · Status: Fixed before any code

- **Symptom**: the test list of step 4.1 first described the 7 % tax scenario (D-006) as all sales revenue times 0.93. On reviewing whether a plan could charge and discharge in the same period, the threshold where that pays came out at about -73 EUR/MWh with the tax, against -110 without it.
- **Cause**: revenue times 0.93 also shrinks a negative revenue: a sale at a negative price would cost less with the tax than without it, a refund that does not exist.
- **Fix**: the tax applies only to sales at a positive price (battery.md, section 6). The price is known when the plan is made, so the programme stays linear, and the threshold stays at -110 EUR/MWh with the tax. T-187 checks that a sale at a negative price costs the same with and without the tax, and that taxed plans never charge and discharge at once above -100 EUR/MWh. The tests were approved with this change.
- **Prevention**: T-187. When a rule on revenue is added, its sign is checked at negative prices, which the Spanish market has had since 2024.

<a id="e-055"></a>
## E-055. Two slips in the new step 4.2 unit tests, caught on their first run

Date: 2026-12-10 · Step: 4.2 · Status: Fixed

- **Symptom**: before the commit, two new tests failed: (1) T-195's June case expected the battery to buy only at 14:00 (1 MWh); it bought 1.14 MWh; (2) T-195's poisoning check expected the rule's prices to be identical before and after poisoning; they differed in the 15th digit (50.72850482779499 against 50.728504827794985).
- **Cause**: (1) the expected plan forgot the losses: selling 1 MWh at 21:00 takes 1 / 0.938 MWh out of the battery, so 1 / 0.88 MWh must be bought; the extra 0.14 MWh is bought at 50 EUR/MWh in another hour, which still pays with a sale at 150. The code was right. (2) polars adds up a group's prices in an order that depends on how the rows lie in the table, and the poisoned table has an extra version and its rows in another order, so a mean can move in its last digit.
- **Fix**: (1) the test checks that the battery charges at full power at 14:00 and sells only at 21:00; (2) the poisoning check compares with a tolerance of 1e-9 EUR/MWh.
- **Prevention**: as E-046 and E-052, the expected values of a new test are worked out from the rules of battery.md (losses included), and floating-point results are compared with a tolerance unless the test is about bit-for-bit equality (T-191).

<a id="e-056"></a>
## E-056. T-86 refused the baselines' direct import of the feature builder

Date: 2026-12-10 · Step: 4.2 · Status: Fixed

- **Symptom**: before the commit, `make test` failed T-86 (one implementation of the features): `battery/baselines.py` imported `recent_prices` from `features/build.py`, and T-86 allows only the feature store to import the builder.
- **Cause**: the new function was placed in the right module (the lag logic stays in one place, as T-86 wants), but it was imported past the store, the single door to the builder that T-86 keeps.
- **Fix**: the feature store exposes `recent_prices` and the baselines import it from there. The test did not change.
- **Prevention**: T-86 itself, which caught it.

<a id="e-057"></a>
## E-057. The validation forecasts of F3 were lost with the machine used for F3 and had to be computed again

Date: 2026-12-10 · Step: 4.3 · Status: Fixed

- **Symptom**: step 4.3 needs the validation forecasts of the candidate recipes (network, LEAR, LightGBM, their mean, calibrated). The machine used for F4 had none: the one used for F3, where they were computed, was gone. They had to be computed again, about 4 hours of the official plan alone.
- **Cause**: results were kept only in `DATA_DIR` of the machine that computed them. D-026 gave the landing files a lasting copy in the project folder, but no rule did the same for results, and nothing served as a reminder to copy them before a work session ended.
- **Fix**: D-065: `make results-push` / `make results-pull`, and an automatic push when a run finishes and every 10 minutes while a backtest goes. The partial runs being recomputed were copied by hand as soon as the loss was found.
- **Prevention**: T-204 to T-209 (the copy never loses a file, follows a run that is still going, and a run resumed after a pull gives the same forecasts), and the automatic push itself, which needs no one to remember.

<a id="e-058"></a>
## E-058. The rank correlation of the euro report failed when two strategies tied

Date: 2026-12-10 · Step: 4.3 · Status: Fixed

- **Symptom**: before the commit, T-211 failed: saving a euro run stopped with numpy's "invalid value encountered in divide" while computing the rank correlation between MAE and euros.
- **Cause**: the correlation was computed with `numpy.corrcoef` on ranks. In the test a forecast shifted by a constant gave the same plans as the naive, so with so few strategies a column of ranks could have no spread and the correlation divided by zero, which the tests treat as an error.
- **Fix**: the correlation is polars' Spearman correlation, which gives an empty value instead of failing; the report writes it as missing.
- **Prevention**: T-211 itself, which caught it.

<a id="e-059"></a>
## E-059. Each results push read every saved file again, about ten minutes on the project folder

Date: 2026-12-10 · Step: 4.4 · Status: Fixed

- **Symptom**: after step 4.3 a `make results-push` with nothing new to copy took about ten minutes, and the automatic push at the end of each calibration held the command for as long.
- **Cause**: to decide whether a file was already in the copy, `results.push` compared both files byte by byte. The copy lives on the project folder, a network disk, so every push read back the whole copy (about 1 GB of finished runs) even when nothing had changed.
- **Fix**: a finished run (one whose `summary.json` is already in the copy) is never written again, so for its files the push compares sizes only: same size counts as already there, a different size is kept and reported, as before. Runs still going are compared byte by byte as before. A push with nothing new now takes about 11 seconds.
- **Prevention**: T-204 extended (extension approved): a push reads no file of a finished run that is already in the copy.

<a id="e-060"></a>
## E-060. The CVaR hand case of T-223 was first written with a wrong switch point, and T-222 without its limit under the tax

Date: 2026-12-10 · Step: 4.4 · Status: Fixed

- **Symptom**: the first list of tests of step 4.4 said in T-223 that with two scenarios of three hours ([0, 50, 150] and [0, 50, 10] EUR/MWh, alpha 0.5) the risky plan holds up to a weight of about 0.39 and then the safe plan takes over. Writing the test, the solver gave another plan at weight 0.3: 118.80 and -4.40 EUR, not the risky plan's 128.18 and -11.82.
- **Cause**: the hand calculation compared only two plans. A third one exists: charge only in the free hour and sell all of it in hour 3, without the extra MWh bought at 50. Each plan's objective is a line in the weight (mean - weight x (mean - worst)); the three lines cross at 0.98 / 8.4 = 0.117 and 26.4 / 61.6 = 0.429. Also, T-222 ("with weight 0 the plan is the plan of the mean price") was written for every battery, but it holds only without the tax: the tax applies only to sales at a positive price, which breaks the linearity in prices.
- **Fix**: corrected the same evening. T-223 uses the three plans and checks the two switch points (weights 0.11, 0.125, 0.42, 0.44); T-222 is exact for the batteries without tax and, with the tax, checks that the plan of weight 0 earns at least as much over the scenarios as the plan of the mean price.
- **Prevention**: a hand case of a linear programme is checked with the solver over a fine grid of its parameter (here the weight every 0.005) before it is approved.

<a id="e-061"></a>
## E-061. Four wrong expectations in the new tests of step 4.4

Date: 2026-12-10 · Step: 4.4 · Status: Fixed

- **Symptom**: on their first run, before the commit, four new tests failed: T-226 could not stack a copied scenario (a column of 32-bit integers against 64-bit); T-227 twice expected the period of a short run to be called `validation` or `test` where the code calls it `custom`; and T-227's run of the command on validation (added for the coverage of new code, D-049) gave it a table of three months, where the command needs the whole period.
- **Cause**: slips in the tests, not in the code: polars gives a literal 9 the type Int32, and `baselines.period_use` names a run by its period only when it covers the whole period.
- **Fix**: the copied scenario keeps the column's type; T-227 takes the period name from the run, checks the test-period run by its days and gives the command a table of the whole validation year.
- **Prevention**: the tests themselves, which caught them.

<a id="e-062"></a>
## E-062. A run on the test period could not resume: its own entry in the test log made the code look changed

Date: 2026-12-11 · Step: 4.5 · Status: Fixed

- **Symptom**: after the cut of E-040 (third update) the three runs on the test period were started again from the same commit to resume, and all three stopped at once: "a final run needs committed code ... (commit: 4550fba...-dirty)".
- **Cause**: a run with `--final` appends a line to `docs/test_runs.md` (the log of every use of the test period, D-039), in the working copy it runs from. That line is a change the commit does not have, so the next run with `--final` from the same copy, including the same run resumed, finds the code "dirty" and refuses, as the lock asks.
- **Fix**: the lines were kept aside (they go into this pull request's `docs/test_runs.md`), the file was put back as committed and the runs were started again, together; the same before each later run on the test period. Each run resumed from its last finished day.
- **Prevention**: noted for phase F6, where runs on new periods are routine: the test log should leave the working copy clean (for example by ignoring `docs/test_runs.md` in the dirty check, or by writing the log outside the repository and copying it in). Not changed now, so the code that ran the test is the code that was committed.

<a id="e-063"></a>
## E-063. Four mistakes in the new tests of step 4.5

Date: 2026-12-11 · Step: 4.5 · Status: Fixed

- **Symptom**: on their first run, before the commit, two new unit tests failed: T-238 looked for the reason of a promotion under the key `reason` in the registry's record of moves; T-232 failed with "twin: no MAE, coverage, model tests". On the first run over the real test results, before the commit, two checks of T-237 were wrong: one expected the MAE table to hold only the forecasts, and failed; the other skipped the MAE check on every run.
- **Cause**: slips in the tests, not in the code. The record of moves keeps the reason under `why` (step 3.7). T-232 built its days with an extra candidate, `twin`, and then cut those same days to half a year to check the common days, without giving `twin`'s evidence the second time; the code refused it, as T-232 itself asks. The euro run's MAE table also lists the baselines (step 4.3), and T-237 tested the record of days left out, a dictionary of empty lists, as true when no day was left out.
- **Fix**: T-238 reads `why`; T-232 cuts the days without `twin`; T-237 keeps the forecasts' rows of the MAE table and skips only when a day is listed.
- **Prevention**: the tests themselves caught three; the fourth was caught because a test that should run was reported as skipped, so a skip in the real-data tests is read, not passed over.

<a id="e-064"></a>
## E-064. Checking some sources emptied the quarantine of the others

Date: 2026-12-12 · Step: 5.1 · Status: Fixed

- **Symptom**: in the made-up world of the daily flow's tests, a gas price that fails a critical check (T-241) was quarantined by the morning's data step, yet the official plan at 11:00 was made with it, where the safety plan was expected.
- **Cause**: `quality.validate` writes the quarantine of the days it checks (step 2.2, D-029). It filtered its findings by the sources asked for, but replaced the quarantine rows of the whole range, whatever their source. The official plan's retries check only ESIOS (REE's forecasts), so each retry removed the gas day from the quarantine and the clean table took it back. It was there since step 2.2; until now every check covered all the sources.
- **Fix**: the result of a check records its sources, and the quarantine keeps the rows of the sources it did not check.
- **Prevention**: T-241 (bad data leads to the safety plan) runs the morning's real sequence of checks.

<a id="e-065"></a>
## E-065. Taking the results from the project folder took far too long

Date: 2026-12-12 · Step: 5.1 · Status: Worked around

- **Symptom**: `make results-pull`, run to have the validation runs on a new machine, had copied only part of them after a long time, and was stopped by the cut of E-040.
- **Cause**: the project folder is a network mount where each file costs a round trip, and `results-pull` goes file by file, one at a time, and reads the folders of unfinished runs too. The runs hold thousands of small day files.
- **Fix**: only the runs needed were copied, with 32 copies at a time (7,805 files in about a minute).
- **Prevention**: none automatic yet. From phase 5 the daily flow keeps its state in S3 (D-070), not in the project folder; if `results-pull` is needed again it should copy in parallel.
- **Update (2026-12-12)**: a copy does not keep the files' times, and "the newest run" of a recipe is chosen by time (`compare.latest_run`). After the copy, the oldest run of the fallback mean (with LEAR and LightGBM of the official plan, replaced on 10 December) looked the newest, and the first run of T-244 took it. `daily seed` and the tests of step 5.1 choose the run whose members are the champion's; the other commands still go by time, so after a copy their run is checked by its members.

<a id="e-066"></a>
## E-066. The first run of the daily flow's tests took 22 minutes, and four of them were wrong

Date: 2026-12-12 · Step: 5.1 · Status: Fixed

- **Symptom**: the first run of `tests/unit/test_daily.py` took 22 minutes (the CI's test job stops at 15) and four tests failed: T-239 put `pytest.approx` in a set, T-241 gave the made-up settings an argument they did not take, T-251 wrote the bucket's key twice in its fake answer, and T-253 counted the numbers of the whole run record as one line.
- **Cause**: the made-up ESIOS client was built without waits between retries but with the real pause of 2 s between requests, so every download in every test slept for real; and the official plan's retries rebuilt the clean and feature tables every 5 minutes of the replayed clock even when nothing new had come. The four failures were slips in the tests (one of them, T-241's, hid the real error E-064).
- **Fix**: the made-up client has no pause; a retry that downloads nothing new does not check or rebuild again (also faster in production). The tests were corrected. The file now takes about 4 minutes.
- **Prevention**: the duration of the slowest tests is looked at before a pull request (`--durations`); a test file of the flow over 5 minutes is reviewed.

<a id="e-067"></a>
## E-067. The daily workflow ran and failed before AWS was set up

Date: 2026-12-12 · Step: 5.1 · Status: Fixed

- **Symptom**: once PR 34 was merged, the first scheduled run of the daily flow failed on `main` (12 December, 23:19 UTC; GitHub sent its failure email): "Could not assume role with OIDC: Request ARN is invalid", after 12 retries.
- **Cause**: the workflow ran as soon as it was on `main`, but the AWS account, the bootstrap and the variable `AWS_ACCOUNT_ID` come later (docs/daily.md, section 4). With the variable empty the role is `arn:aws:iam:::role/...`, which AWS refuses. The documentation said that nothing would run before the variable existed, but the code did not enforce it. The run also came at 00:19 Madrid, hours away from any of the flow's crons (GitHub delays scheduled runs, most of all the first ones); the command would have dropped it as in no slot.
- **Fix**: the morning and evening jobs run only when `AWS_ACCOUNT_ID` is set; until then GitHub shows them as skipped, not failed.
- **Prevention**: T-249 checks that both slot jobs carry that condition (extension approved).

<a id="e-068"></a>
## E-068. ENTSO-E's gateway did not answer for a few minutes during the probe

Date: 2026-12-08 · Step: 2.3 · Status: Worked around

- **Symptom**: at 16:30 Madrid on 8 December 2026, 8 of the probe's 24 requests got HTTP 599 (a gateway timeout) from ENTSO-E, even after 4 retries over about 3 minutes; at 16:36 everything answered again. The first summary of the probe counted those requests as "not published yet".
- **Cause**: an outage of ENTSO-E's gateway; the summary did not tell an error from an answer without data.
- **Fix**: the summary only reads "not published" from answers that came (HTTP 200), and the probe was run again a few minutes later.
- **Prevention**: the client of the load retries 429, every 5xx and the 599 after 30, 60 and 90 s, tells "no data" from an error, and a failure of ENTSO-E is a warning that never stops Spain's plans (T-257, T-267).

<a id="e-069"></a>
## E-069. A scheduled probe of France did not run

Date: 2026-12-11 · Step: 2.3 · Status: Worked around

- **Symptom**: the probe scheduled for 23:00 Madrid on 11 December 2026 did not run.
- **Cause**: a failure of the platform that starts the probe at the scheduled time (outside the project).
- **Fix**: the probe was run at 06:01 on 12 December, which still measured the first demand forecast of the 13th.
- **Prevention**: none automatic: the probe was a one-off measurement. The daily flow does not depend on this scheduler (it runs on GitHub Actions, D-070).

<a id="e-070"></a>
## E-070. With France, the daily flow's tests first took more than twice as long

Date: 2026-12-13 · Step: 2.3 · Status: Fixed

- **Symptom**: after adding ENTSO-E, `tests/unit/test_daily.py` did not finish in 10 minutes (it took about 4 before); one test went from 13 s to 36 s.
- **Cause**: each of ENTSO-E's dozen downloads rewrote the year's raw table on its own, the calendar of knowledge hours was built in a Python loop, and the made-up world served France in quarter-hours: four times the rows of Spain's series.
- **Fix**: the downloads of ENTSO-E are added to the raw table together, one write per year (`RawStore.add_many`, the same result); the calendar is built with polars; the made-up world serves France hourly (a resolution the reader and the rules handle). The file takes about 5 minutes and the example test 16 s.
- **Prevention**: as E-066, the duration of the flow's tests is looked at before the pull request; the CI stops the test job at 15 minutes.

<a id="e-071"></a>
## E-071. Two new tests of France expected the wrong thing at first

Date: 2026-12-13 · Step: 2.3 · Status: Fixed

- **Symptom**: before the commit, two of the new tests failed: T-262 expected a French price of -550 EUR/MWh in March 2026 to pass, and T-263 found the wrong versions in its revision case.
- **Cause**: slips in the tests, not in the code: in March 2026 the lower limit was still -500 EUR/MWh (it is -600 from 29 May 2026), and the made-up first version of T-263 kept the download time of the other samples (6 December 2026), later than the revisions, so the versions came in another order.
- **Fix**: T-262 uses -450 to pass and -550 to fail; T-263 gives the first version its own earlier download time.
- **Prevention**: the tests ran before the commit, which is how they were found.

<a id="e-072"></a>
## E-072. The AWS bootstrap failed on a tag with parentheses

Date: 2026-12-20 · Step: 5.1 · Status: Fixed

- **Symptom**: I ran `bootstrap.sh` in the new member account (20 December, 15:32 Madrid). The plan showed the 11 expected resources, but applying it failed on the bucket ("InvalidTag: The TagValue you have provided is invalid"), the OIDC provider and the budget (tags may hold only letters, numbers, spaces and `_ . : / = + - @`).
- **Cause**: the default tag `managed-by` was `terraform (infra/bootstrap)`, with parentheses. The Terraform tests use a mock provider (D-075, T-250), which accepts any tag; only AWS checks the characters.
- **Fix**: the tag is now `terraform infra/bootstrap`. I made the same change in CloudShell and ran the bootstrap again; nothing created by the failed run needed undoing. Meanwhile the variable `AWS_ACCOUNT_ID` was already set, so the delayed scheduled evening run (14:38 UTC) failed at the login, "The web identity token provided could not be validated", because GitHub's login did not exist in the account yet; it stopped before touching anything.
- **Prevention**: T-250 also checks that every tag key and value of the bootstrap uses only the characters AWS accepts, with the tag of this error as a sample that must fail (extension approved).

<a id="e-073"></a>
## E-073. The AWS bootstrap filled CloudShell's 1 GB home

Date: 2026-12-20 · Step: 5.1 · Status: Fixed

- **Symptom**: running `bootstrap.sh` again after E-072, Terraform stopped before planning: "Error acquiring the state lock ... no space left on device".
- **Cause**: CloudShell keeps only 1 GB in the home folder. The AWS provider 6.75 is a 178 MB download and about 800 MB unpacked in `.terraform`, next to Terraform itself (about 100 MB) and the clone. The bootstrap had been tried on a machine with plenty of disk, never in CloudShell.
- **Fix**: `bootstrap.sh` sets `TF_DATA_DIR` to a folder in `/tmp`, which CloudShell gives more room and `terraform init` fills again on each run; the state file stays in the bootstrap folder until it moves into the bucket. I moved `.terraform` to `/tmp` by hand and ran it again.
- **Prevention**: the comment in `bootstrap.sh` says why the folder lives in `/tmp`; docs/daily.md tells what to do if CloudShell's home fills.

<a id="e-074"></a>
## E-074. GitHub's crons came hours late or never: no morning run of the daily flow arrived

Date: 2026-12-21 · Step: 5.1 · Status: Fixed

- **Symptom**: on the first morning after the start (21 December), no run of the daily flow began: none of the morning crons (09:35 and 10:20, two UTC hours each) came, so no forecast plan was made for 22 December and the safety plan is used. The run history showed it was not new: since 12 December only about 3 of the 6 or 7 crons a day arrived, between 15 minutes and more than 3 hours late (the 16:05 run of 20 December came at 19:13), no morning cron ever arrived and neither did the Monday keepalive.
- **Cause**: GitHub runs scheduled workflows on a best-effort basis: its documentation says they may be delayed or dropped under load, and a dropped run fails silently. D-073 relied on them with margins of minutes, and the checks covered only that late runs were dropped or did no harm, not that runs came at all. The week of skipped runs before AWS was set up (E-067) already showed the pattern, but the hours were not examined.
- **Fix**: D-078: a clock in AWS (EventBridge Scheduler and a Lambda function) starts the workflow through GitHub's API at its minute; the crons stay as a spare. Until it was in place, the morning run of 22 December was started by hand.
- **Prevention**: an alarm sends an email if the clock fails; T-270 checks the clock's hours against the slots; and the run records say who started each run (`clock`, `schedule` or by hand), so the daily report shows when the clock did not do its job.
- **Update 2026-12-22**: correction (E-079). The morning run of 22 December was not started by hand: the stand-by start planned for 09:33 was cancelled once the clock was in place, and the clock started that run at 09:35:17 (GitHub run 51012163624, started by `clock`).

<a id="e-075"></a>
## E-075. A test of the public page expected a line in the battery's chart, which draws bars

Date: 2026-12-22 · Step: 5.2 · Status: Fixed

- **Symptom**: on its first run, T-279's test failed: it asked every chart to contain an SVG `<path>`, and the battery's chart has none.
- **Cause**: the expectation, not the code: the battery's power is drawn as bars (`<rect>`), as designed; the check was written with only the line charts in mind.
- **Fix**: the check asks for the chart's own marks, a path or bars. Found before any commit.
- **Prevention**: the same as E-055: write an expectation against the form each chart was given, and run each new test once before trusting it.

<a id="e-076"></a>
## E-076. The first design of the page's hover went over its size budgets with a year of days

Date: 2026-12-22 · Step: 5.2 · Status: Fixed

- **Symptom**: measuring the site with a year of made-up live days, before writing T-283's test, the index weighed 345 KB (budget 300 KB, T-283) and the whole site 26 MB a year, so it would have passed the 50 MB of T-277 in under two years; from then on the build would refuse to publish and the page would stop updating.
- **Cause**: each period or day of each chart had its own transparent hit area with a `<title>` sentence (about 250 bytes a point), and each day's API file held one object per period with every field name repeated.
- **Fix**: the hover values became data attributes of each chart (a few bytes a point, the script formats them), long charts are thinned to at most 400 points, the day files of the API hold their periods as columns and the tables of rows are written compactly. With a year of days: index 156 KB, a day's page 29 KB, a day's JSON 7 KB, 13 MB in all, so the 50 MB budget lasts about three and a half years (docs/public_page.md says what to do then).
- **Prevention**: T-283 builds a year of days and checks the budgets; T-277 checks the total at every publication.

<a id="e-077"></a>
## E-077. T-272 named the whole-day test without carrying its marker there

Date: 2026-12-22 · Step: 5.2 · Status: Fixed

- **Symptom**: in the full run before the commit, T-17 (the catalogue and the code agree) failed: "T-272: marker missing or in another file".
- **Cause**: T-272's row names two functions, one in `test_site.py` and the end-to-end test of `test_daily.py`, which now also builds the page; the check was added to that test but only its old marker, `# T-239`, was above it.
- **Fix**: the line `# T-272` above the end-to-end test as well. Found before any commit.
- **Prevention**: when a test of another step gains a check, add the marker of the new test beside the old one; T-17 is quick (3 s), so run it with the new tests, not only in the full run.

<a id="e-078"></a>
## E-078. A made-up AWS key in a test stopped the commit at the secrets hook

Date: 2026-12-22 · Step: 5.2 · Status: Fixed

- **Symptom**: the first commit of step 5.2 was refused by the pre-commit hook gitleaks: "aws-access-token" in `tests/unit/test_site.py`.
- **Cause**: T-277's test writes a made-up AWS key into a bad site to see the check refuse it, and the key was written whole in the source; the hook cannot tell it from a real one. `test_hooks.py` already builds its fake key at run time for this reason.
- **Fix**: the key is joined at run time (`'AKIA' + ...`), with a comment saying why. Nothing was committed.
- **Prevention**: a made-up secret in a test is always built at run time, as in `test_hooks.py`.

<a id="e-079"></a>
## E-079. E-074 said the morning run of 22 December was started by hand; the clock started it

Date: 2026-12-22 · Step: 5.1 · Status: Fixed

- **Symptom**: E-074's fix, merged on 21 December, says "the morning run of 22 December was started by hand". It was not: the run began at 09:35:17 Madrid with the trigger `clock` (GitHub run 51012163624).
- **Cause**: E-074 was written while a start by hand was planned for 09:33 as a stand-by; once the clock was in place that start was cancelled, so as not to precede the clock, and the text was not corrected: it described the plan as if it had happened.
- **Fix**: a dated correction in E-074 (22 December 2026). Found when checking that morning's run, as planned.
- **Prevention**: a statement about something that has not happened yet is written in the future or left out until it is checked; the checks after a change of plan include the texts that described the old plan.

<a id="e-080"></a>
## E-080. The first morning started by the clock went over the 20 minutes of T-252, mostly waiting for ENTSO-E

Date: 2026-12-22 · Step: 5.1 · Status: Fixed

- **Symptom**: the morning of 22 December made both plans on time (fallback at 10:07, official at 11:03, the official used for 23 December) but ended with the problem `compute-time`: its own work, waits left out, took about 22 minutes against the 20 of T-252, so the run was marked failed and an issue opened. The data step took 571 s and the fallback step 459 s.
- **Cause**: almost all of it was downloads from ENTSO-E (France, added in PR 37 after T-252 was measured): about 24 s a request, the morning asks again for the last 7 days of each French series, and several requests answered HTTP 599 or 527 and were retried. T-252 counts that waiting for the network as work.
- **Fix**: D-084 (22 December 2026): the run measures the downloads apart, `compute-time` counts only the computing, and a new problem `download-time` fires after 45 minutes of downloads (T-252 changed, T-290).
- **Prevention**: a budget measured before a new source is added is measured again with it; the first real run after such a change is read step by step.

<a id="e-081"></a>
## E-081. A test read the build arguments of the publication wrongly

Date: 2026-12-22 · Step: 5.3 · Status: Fixed

- **Symptom**: on its first run, T-285's test of the image labels failed with "dictionary update sequence element #1 has length 1".
- **Cause**: the test split the build arguments of the job `publish (image)` on any blank, and the values hold blanks (`${{ github.sha }}`); the workflow was right.
- **Fix**: the test splits them by line, as the action reads them. Found before any commit.
- **Prevention**: the same as E-055: parse a value the way its reader does, and run each new test once before trusting it.

<a id="e-082"></a>
## E-082. The weekly security scan failed on 21 December and went unnoticed until the PR of step 5.3

Date: 2026-12-22 · Step: 5.3 · Status: Fixed

- **Symptom**: the scans of the PR of step 5.3 failed (Trivy and pip-audit). The scheduled scan of Monday 21 December had already failed, and GitHub's e-mail went unread for a day.
- **Cause**: three exceptions of D-021 expired on 19 December (OpenSSL twice, zstd), with the fixed official image already out that day (Python 3.14.11, Debian 13.8). The Dependabot PR that should have brought it had not. New findings had come too: five in the base image with no fix in Debian (SQLite three times, glibc, dpkg) and two in Python libraries with no fix (LightGBM, Pillow). With the old base image, the new job `publish (image)` would have stopped the first delivery, since its Trivy stops for findings with a fix (T-289).
- **Fix**: the base image moves to `python:3.14.11-slim-trixie` (pinned by digest), which fixes the four findings that waited for it; their exceptions are gone. The five new findings in the base image get exceptions that expire in 3 weeks (D-021), each with its reason. The image scanned as the delivery does passes; the smoke test passes on it. The two library findings are left to a separate decision (they block neither the merge nor the delivery).
- **Prevention**: a red scheduled scan is read the same day; the Security workflow is checked together with the daily runs.
- **Update 2026-12-28**: the scan of Monday 28 December failed again. The 11 exceptions of D-021 for findings with no fix in Debian had expired on 26 December and had not been reviewed before that date. Nothing new was found: the 47 findings all belong to those 11, and Debian 13 and the latest official Python image still have no fix. The daily flow, the delivery and the public page were not affected (T-289). It was read the same day, as the prevention says. I chose to renew them for three weeks, until 18 January 2027 (the rule of D-021); the other exceptions expire on 12 January, so the scan of Monday 18 January fails unless all of them are reviewed before.

<a id="e-083"></a>
## E-083. Three Trivy exceptions said SQLite was not used, but MLflow's registry is a SQLite file

Date: 2026-12-22 · Step: 5.3 · Status: Fixed

- **Symptom**: reviewing the exceptions for E-082: three SQLite entries of `.trivyignore.yaml` said "SQLite is not used" or "the system stores data in Parquet with DuckDB, not SQLite".
- **Cause**: true when written (5 December, step 1.3); false since step 3.2 (D-042), when MLflow's registry came, kept in a SQLite file (`mlflow.db`). Nobody read the exceptions again when a new library came.
- **Fix**: the reasons now say what holds: SQLite opens only MLflow's own registry, a file the system writes itself, with no FTS5 table and no outside SQL, which is what those findings need. The exceptions stay; their dates do not change.
- **Prevention**: a decision that adds a library or a store reads `.trivyignore.yaml` again.

<a id="e-084"></a>
## E-084. The first drift method was credited with seeing faults that it does not see

Date: 2026-12-22 · Step: 6.1 · Status: Fixed

- **Symptom**: the first draft of D-088 said that the first version of option C (distance to all the training data) saw solar power at zero and gas at twice its price 100 % of the times. With the limits it would really use, it sees them 0 % and 47 %.
- **Cause**: the detection had been measured with limits taken from one year, and the false signals with limits from two; both figures were put together as if they were of the same method.
- **Fix**: every variant measured again with the same two-year limits; the figures were corrected before the decision, and the improved C was compared with them (D-088).
- **Prevention**: detection and false signals of a method always come from the same run, with the same limits; the measuring scripts print both together.

<a id="e-085"></a>
## E-085. A correlation between drift and the model's results was an effect between two years

Date: 2026-12-22 · Step: 6.1 · Status: Fixed

- **Symptom**: the first analysis held that the drift of the inputs went with the model losing its edge over the 7-day mean (Spearman correlation 0.46). Inside each year it is 0.25 and 0.03.
- **Cause**: the second year had both more drift and a different relative error than the first; joining the two years made a correlation out of one difference between them.
- **Fix**: corrected before the decision. Drift is presented as an explanation to look at, not as a predictor of losses.
- **Prevention**: a correlation over time is also computed inside each year before it is reported.

<a id="e-086"></a>
## E-086. The share of days with a drift signal was measured with limits that knew those days

Date: 2026-12-22 · Step: 6.1 · Status: Fixed

- **Symptom**: the first estimates said that 16 %, and then 28 %, of the days would have a drift signal in some input. As it works every day, it was 90 % of the days in the last year (74 % by the 7-day window, 79 % by the 28-day one).
- **Cause**: first, only six inputs were measured instead of the champion's 24. Then the limits were the 97.5 % quantile of the same two years they were judged on, so they already knew the days being counted. The real limits of each day know only the past, and the market kept changing.
- **Fix**: measured with the final code, each day with the limits it would have had; corrected the same day. The signals are real changes (solar power in spring, prices, gas), so the method stays, but "some input has changed" is not a reason to warn (D-088; step 6.2 decides).
- **Prevention**: a rate of false signals is reported only from a replay in which each day uses what was known before it, like the backtest.

<a id="e-087"></a>
## E-087. A fix of the 7-day drift window made it miss faults

Date: 2026-12-22 · Step: 6.1 · Status: Fixed

- **Symptom**: with a fault lasting four weeks, the 7-day drift window stopped seeing it after the first week, and four fault tests on made-up data failed (50 to 67 % seen). The last 28 days were then left out of the comparison for both windows; the made-up tests passed, but on real data solar power at zero was seen on 40 % of the days instead of 100 %.
- **Cause**: the week before a lasting fault is faulty too, so the 7-day window finds a stretch just like itself. That is the 28-day window's turn, and the test asked it of the wrong one. The stretch 28 days back is also less alike in season, which raises every limit.
- **Fix**: back to comparing with any earlier stretch that does not overlap; only the limits leave out the last 28 days. T-301 now injects faults as long as the window, and also faults of 1 to 4 weeks that one window or the other must see. Found by the real-data part of T-301, before any commit.
- **Prevention**: a change to a detector is measured on real data, detection and false signals, before it is kept; passing on made-up data is not enough.

<a id="e-088"></a>
## E-088. Three monitoring tests were wrong or too strict on their first run

Date: 2026-12-22 · Step: 6.1 · Status: Fixed

- **Symptom**: on their first runs, T-294 (nothing after a day changes it) failed by 1 in the 15th digit; the first case of T-302 on limits failed because the scale it divided by included the faulty days; and T-302 expected a larger distance of a faulty week whose week before was faulty too.
- **Cause**: T-294 asked for equality to the last bit, but a mean over groups in polars sums in an order that is not fixed. The scale was a real bug of the code: it was taken from days up to the window. The third was a wrong expectation.
- **Fix**: the scores are summed in a fixed order and T-294 compares to 1e-9; the scale leaves out the last 28 days, like the limits; the expectation removed. All before any commit.
- **Prevention**: comparisons of computed floating-point values carry a tolerance, as the approved list already said for the other tests (E-044, E-055).

<a id="e-089"></a>
## E-089. The first evening's results were said to include an official forecast of 22 December, which did not exist

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: the first summary of the monitoring's first evening said that it had compared the official forecast of 22 and 23 December with the simple strategies. For the 22nd there was no official forecast: the morning run never came and the battery used the safety plan (E-074).
- **Cause**: the summary described what the step does on a normal day without checking which plans each day had.
- **Fix**: corrected the same afternoon, with the plan and the euros of each day.
- **Prevention**: what is said of a live day is read from its record. The page of D-091 shows the plan used and whether the official one was made, next to the scores.

<a id="e-090"></a>
## E-090. The calibrated history could not be put together: its first days had one column less

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: T-312 failed on its first run with "unable to append to a DataFrame of width 12 with a DataFrame of width 13".
- **Cause**: the calibration adds a column that says which rows had their levels reordered, and leaves it out on the first days, which have too few days behind them to be calibrated.
- **Fix**: only the columns of the forecast are kept. Found by the test, before any commit; without it, the limits of the band could not have been made if the history came without that column.
- **Prevention**: T-312 runs over days with and without enough history behind them.

<a id="e-091"></a>
## E-091. Failures that change nothing marked the run as failed

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: the run of 16:57 of 22 December ended in red and sent an e-mail because ENTSO-E did not give the French prices, which no model reads.
- **Cause**: since D-074 every failed download was a problem, whoever used it. The French data joined the flow later (step 2.1 to 2.3 for France) with the same rule. The run itself was a spare one that had nothing to do.
- **Fix**: D-092. No plan nor evaluation was lost: the clock's run of 16:05 had done the work.
- **Prevention**: T-318 to T-320. The issue then open ([49](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/issues/49)) closes on the next good download.

<a id="e-092"></a>
## E-092. The made-up half of T-308 did not measure what the approved figures measured

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: on its first run the made-up healthy history gave 6 warnings of the band against 5 allowed.
- **Cause**: the figures of D-089 and D-090 come from judging two years with the limits taken from those same years. The test took the limits from another made-up history, which adds error of its own, and looked at a single one: histories that differ only in their random draws give from 3 to 7 warnings.
- **Fix**: each history is judged with its own limits, as on the real data, and the median of five is compared. The approved figures did not change. The real half gave 5 warnings of the model and 3 of the band in two years.
- **Prevention**: a rate of rare events is tested on several histories, not on one.

<a id="e-093"></a>
## E-093. The first version of D-092 still called half-downloaded French days a problem

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: before the commit, T-318, T-267 and T-320 failed: with ENTSO-E down, the flow raised "data late" and "critical findings" for the French days, and an issue already open would have been closed while its source was still failing.
- **Cause**: only the failed download was made to wait. The same missing data comes back through two other doors: the rules for a missing or an incomplete day (R-16 and R-20). The drafts of the tests also started from the first evening, before any champion exists, when every source counts as used; and the list of tests approved to change had left out T-240, T-272 and T-278, which were approved afterwards.
- **Fix**: missing and incomplete days of a source that no model uses wait too, and an issue is closed only by a check that was made and passed. The tests start from a day already lived, with its champions.
- **Prevention**: T-318 has the three cases (failed, late or incomplete, issue already open).

<a id="e-094"></a>
## E-094. The CI cut the tests at its 15 minutes, and two reported figures were wrong

Date: 2026-12-22 · Step: 6.2 · Status: Fixed

- **Symptom**: the tests job of [pull request 50](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/pull/50) was cancelled at 15 minutes with 92 % of the tests done and none failed. The pull request was considered ready to merge once it was green.
- **Cause**: step 6.2 added about 20 tests that live whole days of the flow. The job already took 12 minutes, an estimate said that it could pass the limit, and the pull request was opened without acting on it. Its summary also said that 890 tests pass: 890 is the total, of which 888 pass and 2 are skipped without Terraform (four parts that repeated two tests had been added up). The first draft of D-093 also gave under 7 minutes for the CI, which was the time on another machine: the CI took 10.
- **Fix**: D-093. Each figure was corrected the same day, the time before the pull request was merged.
- **Prevention**: a job that uses over 80 % of its limit is reviewed before adding more to it. The number of tests is read from one whole run, and the time of the CI from the CI.

<a id="e-095"></a>
## E-095. The network was measured with two years and a half of history missing

Date: 2026-12-22 · Step: 6.3 · Status: Fixed

- **Symptom**: the first measurement of "train when a warning starts" said that the network got much worse: 0.54 EUR/MWh more MAE in the champion and 2.28 EUR/day less for the network alone. A run started on a day when the calendar tunes anyway should have repeated the original forecast, and did not.
- **Cause**: the feature table of the machine used had been built from June 2021, enough for steps 6.1 and 6.2, and the network trains from 2019. `training_rows` keeps the rows that exist inside the window and says nothing about those that do not, so the network was trained with fewer years in silence. Two end times estimated for these runs (22:10 and 23:00) were also wrong: four trainings of the network at once on this machine are about five times slower than two.
- **Fix**: the table was built again from 2019 and the runs repeated; on the tuning day the difference is now exactly 0. No figure of the first runs was used in a decision. The daily flow builds its table from 2019.
- **Prevention**: the training refuses a table that starts later than the recipe asks (T-322). An experiment has a control that must give a known answer before its other figures are read.

<a id="e-096"></a>
## E-096. D-044 said that every model recomputes the quarter-hour profile every day

Date: 2026-12-22 · Step: 6.3 · Status: Fixed

- **Symptom**: found in step 6.3, although it comes from step 3.3: a separate copy of the profile of the last 56 days did not give the forecasts saved. The two were equal only on one day a week.
- **Cause**: the profile is fitted with the model. LEAR is fitted every day, but LightGBM and the network every 7, so two of the three members carry a profile up to 6 days old. D-044 was written before the weekly refit was decided (D-047) and its text was not updated.
- **Fix**: a correction in D-044. The published results are right, because the runs and the daily flow both work this way. Recomputing it every day in all of them is one of the candidates of D-096.
- **Prevention**: T-326 holds the comparison between the champion's profile and one recomputed every day, so the difference is written down and measured.

<a id="e-097"></a>
## E-097. France's decision was first written with a number that another branch had already used

Date: 2026-12-23 · Step: 2.4 · Status: Fixed

- **Symptom**: the draft of the decision on how far to take France (this log's D-097) called it D-097, but the open branch of phase F7, which merges after 29 December, already used D-097 to D-100.
- **Cause**: the next number was taken from main without looking at the numbers in use on other open branches.
- **Fix**: corrected at once: the decision was called D-101 in the working notes until a PR merged. In this log the numbers follow main, as the rule of numbering by merge order asks (T-36): the branch that merges later renumbers.
- **Prevention**: before a decision is numbered, the numbers in use on open branches are checked, not only those in main.

<a id="e-098"></a>
## E-098. Two LightGBM backtests at once slowed everything down, and a restart of the machine stopped them

Date: 2026-12-23 · Step: 2.4 · Status: Fixed

- **Symptom**: the two LightGBM runs of the official plan (with and without France), started together with LEAR and the new tests, spent 50 minutes on a leak audit that takes about one; the new tests ran out of time twice. The cloud machine then restarted and stopped them all, so about an hour of computing was lost.
- **Cause**: each LightGBM run uses the four cores of the machine (`THREADS = 4`). Two of them, plus the rest, asked for far more threads than there are cores, and they slowed each other down.
- **Fix**: the runs went again, one LightGBM at a time (13 minutes each), and the networks two at a time, which step 6.3 had found to be the most that fits. Every run saves its days as it goes, so a restart costs at most the day in progress.
- **Prevention**: long runs go through a script that runs them in order, kept with the results in the project folder.

<a id="e-099"></a>
## E-099. Two tests written before France was a group failed when it became one

Date: 2026-12-23 · Step: 2.4 · Status: Fixed

- **Symptom**: the whole suite, run before the commit, failed in two tests: T-84 expected the base groups to be all but Portugal, and used `france` as the example of a group that does not exist; T-319 found a group, `france`, with no sources in `live/needs.py`, and used a French input as the example of an input of unknown origin.
- **Then**: the next run failed once more, in the catalogue check: two French tests added to raise the coverage of the new command were not listed in docs/tests.md. Listed.
- **Cause**: both tests were right when written and named France as what did not exist yet. The group was added without looking for the places that relied on its absence; only the French tests had been run.
- **Fix**: `GROUP_SOURCES` says that France comes from ENTSO-E and OMIE, so a French input in a champion would make a failure of ENTSO-E warn at once, as D-092 planned. T-84 leaves France out of the base model and tests the unknown group with a made-up name; T-319 checks the French input and the unknown origin with a made-up input. The approved meaning of both tests is the same.
- **Prevention**: before adding to the catalogue, search the tests and the code for the name being added (here `france`), not only for the code being changed.

<a id="e-100"></a>
## E-100. The spare evening run published the page without the real prices

Date: 2026-12-23 · Step: 6.2 · Status: Fixed

- **Symptom**: the public page and its API showed no real price of any live day (`price` empty in `days/2026-12-23.json` and `days/2026-12-24.json`). The euros, the plans and the forecasts were right. The clock's evening run published the prices at 16:15 and GitHub's spare run replaced the page three minutes later. Found by hand, while answering why 24 December had earned so little.
- **Cause**: since D-092 a spare evening run stops before downloading when the work is done, but it still publishes. The real prices come from the clean table, which each run builds again and never saves in S3, so that run had none; the page took a missing table as "no prices" and said nothing.
- **Why it was not seen**: the tests of step 6.2 checked what the spare run repeats, not the page that comes after. The check of the first whole evening (T-317) looked at the monitoring page and the warnings, and passed with the prices missing.
- **Fix**: when there is no clean table, the site builds it from the raw tables, which every run pulls (3 seconds). If it cannot, the rest of the page is published and the run's log says so (T-337, T-338). A first idea, that the spare run publishes nothing, was dropped: the page must be updated in every run, and a spare run also repairs a publication that failed.
- **Then**: the first CI run of the fix failed in T-17. T-317 had been marked as passed after a check by hand, and T-17 asks every written row to name its test function. Only the tests of the page and of `tests/repo` had been run, and T-17 is in `tests/unit`. T-317 is now a network test that reads the published page. Its first version looked for the names of the warnings on the page, which only says "not enough days yet" until something can be judged; the test was corrected.
- **Prevention**: a run that skips work is tested by what it leaves published, not only by what it does not do. After any change to docs/tests.md, T-17 is run before the commit.

<a id="e-101"></a>
## E-101. A run that came between two slots failed, because it built the page without the saved state

Date: 2026-12-26 · Step: 5.2 · Status: Fixed

- **Symptom**: the daily flow ended in red, with an email alert, at 15:25 Madrid on 26 December (GitHub run 51960862426). Nothing was lost: the clock had started the morning at 09:35 and both plans of 27 December were made in time; the published page stayed as it was.
- **Cause**: one of GitHub's morning crons came hours late, after the morning (until 12:00) and before the evening (from 15:45). The command dropped the run without pulling the state, as designed in step 5.1; the workflow, since step 5.2, builds the page after every run, and the page refuses to be built without a state.
- **Why it was not seen**: since the page exists, every late cron had come after 15:45, inside the evening. The tests checked that a run in no slot does nothing (T-242, T-246) and that every slot job builds the page (T-280), but not both together.
- **Fix**: a run in no slot pulls the state and changes nothing, so its page is the same as the last one and the run ends well; it also repairs a publication that failed (T-339). If the state cannot be pulled, the run fails and no page is built (T-340). GitHub's morning crons, which never came in time, are removed (D-078).
- **Prevention**: a spare is judged by whether it would have come in time, measured on its real runs, and a step added after a command is tested with every way that command can end.

<a id="e-102"></a>
## E-102. The cost of AWS left out the reads, which grow every day

Date: 2026-12-23 · Step: 7.1 · Status: Open

- **Symptom**: found in the review of money leaks of step 7.1, although it comes from step 5.1: each run copies the whole state from S3 file by file, 4,945 files on the evening of 22 December 2026 against 4,601 two days before. At six runs a day that is about 0.36 $ a month, not the 6 cents in total that D-075 gives, and it grows: about 5.6 $ a month and 26 minutes of download in each run after a year.
- **Cause**: the estimate of D-075 counted the size of the data and not the number of files, and S3 bills each read. The limit of T-251 looks at megabytes too, so nothing would have warned.
- **Fix**: one compressed snapshot of the state (D-099), written and tested (T-341 to T-344); in a simulated S3 with the real AWS command line, 2 files copied one by one instead of 4,601. Not applied yet: it closes when the live runs show it (T-345).
- **Prevention**: a limit on the number of files a run copies (problem `pull-files`, T-344), and the cost measured in the account after a week with everything applied ([aws.md](aws.md#4-cost-a-month)).

<a id="e-103"></a>
## E-103. Any failure to read the bucket was taken for "there is no set yet"

Date: 2026-12-23 · Step: 7.2 · Status: Fixed

- **Symptom**: found on review while writing the scripts of D-101: with no network or no permission, `bootstrap.sh` would have gone on as in a first run, with an empty Terraform state, and tried to create the whole set again over the one that exists.
- **Cause**: the check "is Terraform's state in the bucket?" read any error of `aws s3api head-object` as a no.
- **Fix**: only a clear 404 is a no; anything else stops, saying what AWS answered.
- **Prevention**: a case of T-350 for both scripts, and the same rule in the sweep, where a search that fails is not "nothing left" (T-351).

<a id="e-104"></a>
## E-104. The acceptance commands took the latest uv, which the project refuses

Date: 2026-12-29 · Step: 7.2 · Status: Fixed

- **Symptom**: in the first rehearsal on the real account (T-352), step 3 stopped with "Required uv version `>=0.13.12, <0.14` does not match the running version `0.14.0`". The copy was not read; `rehearse.sh` went on to destroy it and named the failure, as designed. The real set was not involved.
- **Cause**: `accept.sh` installed uv without a version, and uv 0.14 had come out. D-023 had pinned uv in every other place, but T-43, which keeps them in step, did not look at the scripts of `infra/`. Nor did any test run the real `accept.sh`: the test of the rehearsal puts a stand-in in its place, and the machines where it was tried already had the right uv.
- **Fix**: `accept.sh` always brings the project's version, 0.13.15, whatever the machine has. Found while fixing it: a preparation cut half-way was never completed, and a `git pull` did not change the code already installed; both fixed.
- **Prevention**: T-43 reads the scripts of `infra/` too, and T-355 runs the real `accept.sh` from nothing in the CI.

<a id="e-105"></a>
## E-105. A single error of OMIE marked the morning run as failed

Date: 2026-12-30 · Step: 5.1 · Status: Fixed

- **Symptom**: the morning run of 30 December ended in red with the problem `download-omie`. At 09:37 (Madrid) OMIE had answered 503 to version 2 of the prices of 27 December, a day loaded long before. Nothing was lost: the fallback and official plans of 31 December were made on time, the files asked for right after came well, and the second run of the morning ended without problems at 11:07 and closed the issue on its own.
- **Cause**: the client of OMIE asked for each file only once. The clients of ESIOS (E-002) and ENTSO-E had their retries since they were written, because both had been seen failing; OMIE and MIBGAS had not, and nobody asked what a passing error of theirs would do. OMIE pays the battery, so its failures are a problem at once (D-092).
- **Fix**: OMIE and MIBGAS retry a 429, any 5xx and a cut after 30, 60 and 90 s, like the others. A 404 is not retried: it means that there is no such file. Once a file has failed every attempt, the next ones of that download are asked for only once, so a real outage costs about three minutes and not three per file.
- **Prevention**: T-361 (OMIE) and T-362 (MIBGAS) for the retries; T-363 repeats this morning; T-364 checks that with OMIE down the plans are still made on time and the warning still comes. An outage longer than the retries is still a problem at once, as D-092 says.

<a id="e-106"></a>
## E-106. With the latest uv nobody could install the project

Date: 2026-12-30 · Step: 8.1 · Status: Fixed

- **Symptom**: following the README on an empty folder with the uv that anyone gets today (0.14.0), the first command, `make install`, stopped with "Required uv version `>=0.13.12, <0.14` does not match the running version `0.14.0`". Dependabot, which also uses the latest uv, had been failing for the same reason since 12 December.
- **Cause**: D-023 closed the range of uv so that every place would use the same series, and it was written for the machines of the project. Nobody asked what it would do to someone from outside when the next series came out. It is the same limit that broke `accept.sh` (E-104): there the script was corrected, and not the limit.
- **Fix**: the project takes uv 0.13.12 or any later one (D-106). The CI, the image and the scripts keep their pinned version.
- **Prevention**: T-43 asks for a range without an upper limit, and still for one single version in the CI, the image and the scripts.

<a id="e-107"></a>
## E-107. The commands of the README asked for keys in a way it did not say

Date: 2026-12-30 · Step: 8.1 · Status: Fixed

- **Symptom**: with REE's key written in `.env`, as the README says, `make backfill` answered "ESIOS_API_TOKEN is not set". With the key in the shell it answered the same about `ENTSOE_API_TOKEN`, which the README does not mention.
- **Cause**: only Docker Compose read `.env`. On the machines of the project the keys were always in the environment, so the file that `make install` creates was never used. The key of ENTSO-E became necessary when the data of France were added to the default sources, and the README was not looked at again. In both cases nobody had followed the README with nothing but what it says.
- **Fix**: the Makefile gives `.env` to every command, and a variable of the shell wins. The README asks only for the three sources that its example needs, says how to get the key, and says that `make check` needs Chrome.
- **Prevention**: T-387 writes a key in `.env` and looks for it in the command. T-388 compares the keys that the README's commands need with those it names.

<a id="e-108"></a>
## E-108. The last day of the year marked the morning run as failed

Date: 2026-12-31 · Step: 5.1 · Status: Fixed

- **Symptom**: the morning run of 31 December ended in red with two problems. `download-esios`: "no values for Spain" in the price of 1 January 2027. `download-mibgas`: MIBGAS has no gas file for 2027 (HTTP 404). Nothing was lost: the fallback and official plans of 1 January were made on time.
- **Cause**: downloads are cut at each new year, a rule made for loading the history, and the morning asks for the days up to tomorrow. On any other day the price of tomorrow, which comes out between 13:00 and 14:00, is asked for together with the days before, and nobody notices that it is missing; on 31 December it is asked for alone and the answer comes empty. MIBGAS has one file per year, and the one of 2027 did not exist yet. Both cases are normal, and the code took them for failures. T-53 loads a change of year, but with every file already published.
- **Fix**: a price that is not out yet is written down as missing until its hour in the calendar (14:30 on the eve, D-032), and the gas file of a new year until the hour of the first price that only it has (09:45 on 2 January). From then on both are failures, as before. An empty answer of the price is no longer kept: the one of that morning would have stopped a rebuild of the raw tables, which now passes over it.
- **Prevention**: T-389 and T-390 for the two sources with their exact hours, T-391 for the daily flow from 31 December to 2 January, T-392 for the rebuild. While writing T-391, one expectation was wrong: if the gas file never comes, on 2 January the plan used is the safety one (D-074) and not the official one.

<a id="e-109"></a>
## E-109. The wire of the first section of the README was broken

Date: 2027-01-01 · Step: 8.2 · Status: Fixed

- **Symptom**: in the first section of the README, the white wire that joins the switch, the coil and the resistor made a small step at each side of each piece, and in the phone's version it had a gap. The same fault was seen first in the video of the README, while it was being made.
- **Cause**: the wire is half drawing and half a line that fills the rest of the width. The README draws the pieces smaller than the site, and the place and the thickness of the line were set by eye, a pixel away from those of the drawing once reduced. On the phone the drawing did not fill its box. The site uses the original size and was right.
- **Fix**: the pieces are reduced to exactly three quarters, and the line takes the place and the thickness that gives; on the phone they keep the original size.
- **Prevention**: both versions were looked at enlarged, where the join can be seen. There is no test: it is a matter of one pixel in a drawing made by hand that rarely changes.
