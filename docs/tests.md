# Test catalogue

Each test is approved before it is written. This file records its ID, what it checks, its family (code, data, forecast or decision), the playbook step and its status.

How tests are designed (Juan's rule for the whole project, 5 Dec 2026): always in two passes. First a list of tests is proposed; then it is reviewed in depth, test by test, to improve each one and to add what is missing, and the reviewed version is what Juan approves. Tests must not be so rigid that they cannot be passed: each one states its tolerance and its severity. **Critical**: the flow stops and no plan is published that day. **Warning**: logged and the flow goes on. Every test has at least one case that passes and one that fails.

| No. | What it checks | Family | Step | Status |
|---|---|---|---|---|
| T-01 | Periods per day: 23, 24 or 25 hours before 1 Oct 2025; 92, 96 or 100 quarter-hours from then on, derived from the official clock-change calendar (tz database), not a hard-coded list. Critical | Data | 2.2 | Approved 5 Dec 2026, to write |
| T-02 | No duplicate periods; when OMIE has two versions of a day, the highest is used and recorded. Critical | Data | 2.1 | Approved 5 Dec 2026, to write |
| T-03 | OMIE equals ESIOS (±0.01 €/MWh) in the periods present in both sources (ESIOS publishes later; missing periods are not a failure). Warning: OMIE is the official price | Data | 2.2 | Approved 5 Dec 2026, to write |
| T-04 | Price outside the official harmonised limits valid that day (a dated table; today −600 and +4,000 €/MWh): critical. Outside the range seen in history (−15 and 700 €/MWh): warning | Data | 2.2 | Approved 5 Dec 2026, to write |
| T-05 | The price downloaded from ESIOS is for Spain only (geo 3). Critical | Data | 2.1 | Approved 5 Dec 2026, to write |
| T-06 | REE D+1 forecasts: one value per hour with no gaps (23 or 25 on clock-change days) and no negatives: critical. Solar clearly above zero at night: warning | Data | 2.2 | Approved 5 Dec 2026, to write |
| T-07 | Temporal leakage: the query "what was known at 10:00 on D" never returns anything known later, and a planted canary value known at 10:01 never reaches the model's features. Critical | Data | 2.3, 2.4 | Approved 5 Dec 2026, to write |
| T-08 | REE's rolling forecasts (460, 541, 542) are only used from our own snapshots with their download time, never from ESIOS's history. Critical | Data | 2.3 | Approved 5 Dec 2026, to write |
| T-09 | Gas: the last trading day with a price (usually D-1) is used; rows without a price are ignored. Last price older than 3 days: warning; older than 7 days: critical | Data | 2.1 | Approved 5 Dec 2026, to write |
| T-10 | ESIOS client: retries after an Imperva page or a timeout, fails with a clear message when every attempt fails, and the token never appears in logs. Critical | Data | 2.1 | Approved 5 Dec 2026, to write |
| T-11 | No day is missing, and at decision time the data that the publication calendar says should exist is there. Critical | Data | 2.2 | Approved 5 Dec 2026, to write |
| T-12 | Everything is stored in UTC; known clock-change cases match (for example 26 Oct 2025 has 100 quarter-hours and starts at 22:00 UTC on 25 Oct). Critical | Data | 2.3 | Approved 5 Dec 2026, to write |
| T-13 | Loading the same day twice gives the same result (same rows, same hash). Critical | Data | 2.1 | Approved 5 Dec 2026, to write |
| T-14 | No raw REE or OMIE data file is committed to the repository (terms of use). Critical | Code | 1.1, 2.1 | Approved 5 Dec 2026, to write |
| T-15 | Price fallback (D-014): with OMIE available, OMIE is used; without OMIE, the price comes from ESIOS (Spain only, native resolution), the source is recorded and a warning is raised; when OMIE arrives later, that day's euros are recomputed with OMIE. Both sources missing is T-11. Critical if the fallback path fails | Data | 2.1 | Approved 5 Dec 2026, to write |

Phase F0 checks (review, not automated tests): Juan reviews `docs/problem.md` (step 0.1) and checks that every metric can be computed with the planned data.

## Change history

| Date | Change | PR |
|---|---|---|
| 4 Dec 2026 | Catalogue created, empty | PR 1 (F0, step 0.1) |
| 4 Dec 2026 | Translated to English | PR 2 |
| 5 Dec 2026 | Test design rule added; data tests T-01 to T-14 approved after a review pass (step 0.2, origin in docs/data_audit.md) | PR 4 (F0, step 0.2) |
| 5 Dec 2026 | T-15 (price fallback, D-014) approved after a review pass | PR 4 (F0, step 0.2) |
