# Test catalogue

Each test is approved before it is written. This file records its ID, what it checks, its family (code, data, forecast or decision), the playbook step, its status and, once written, the test functions that implement it (`file::function`). Test T-17 keeps this file and the code in step: in the code, a comment `# T-NN` marks the first function of each test.

Run them with `make test`. Tests marked `hooks` (T-20, T-21) run pre-commit in a throwaway copy of the repository; the first run on a machine takes about 30 s.

How tests are designed (Juan's rule for the whole project, 5 Dec 2026): always in two passes. First a list of tests is proposed; then it is reviewed in depth, test by test, to improve each one and to add what is missing, and the reviewed version is what Juan approves. Tests must not be so rigid that they cannot be passed: each one states its tolerance and its severity. **Critical**: the flow stops and no plan is published that day. **Warning**: logged and the flow goes on. Every test has at least one case that passes and one that fails.

| No. | What it checks | Family | Step | Status | Functions |
|---|---|---|---|---|---|
| T-01 | Periods per day: 23, 24 or 25 hours before 1 Oct 2025; 92, 96 or 100 quarter-hours from then on, derived from the official clock-change calendar (tz database), not a hard-coded list. Critical | Data | 2.2 | Approved 5 Dec 2026, to write | |
| T-02 | No duplicate periods; when OMIE has two versions of a day, the highest is used and recorded. Critical | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-03 | OMIE equals ESIOS (±0.01 €/MWh) in the periods present in both sources (ESIOS publishes later; missing periods are not a failure). Warning: OMIE is the official price | Data | 2.2 | Approved 5 Dec 2026, to write | |
| T-04 | Price outside the official harmonised limits valid that day (a dated table; today −600 and +4,000 €/MWh): critical. Outside the range seen in history (−15 and 700 €/MWh): warning | Data | 2.2 | Approved 5 Dec 2026, to write | |
| T-05 | The price downloaded from ESIOS is for Spain only (geo 3). Critical | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-06 | REE D+1 forecasts: one value per hour with no gaps (23 or 25 on clock-change days) and no negatives: critical. Solar clearly above zero at night: warning | Data | 2.2 | Approved 5 Dec 2026, to write | |
| T-07 | Temporal leakage: the query "what was known at 10:00 on D" never returns anything known later, and a planted canary value known at 10:01 never reaches the model's features. Critical | Data | 2.3, 2.4 | Approved 5 Dec 2026, to write | |
| T-08 | REE's rolling forecasts (460, 541, 542) are only used from our own snapshots with their download time, never from ESIOS's history. Critical | Data | 2.3 | Approved 5 Dec 2026, to write | |
| T-09 | Gas: the last trading day with a price (usually D-1) is used; rows without a price are ignored. Last price older than 3 days: warning; older than 7 days: critical | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-10 | ESIOS client: retries after an Imperva page or a timeout, fails with a clear message when every attempt fails, and the token never appears in logs. Critical | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-11 | No day is missing, and at decision time the data that the publication calendar says should exist is there. Critical | Data | 2.2 | Approved 5 Dec 2026, to write | |
| T-12 | Everything is stored in UTC; known clock-change cases match (for example 26 Oct 2025 has 100 quarter-hours and starts at 22:00 UTC on 25 Oct). Critical | Data | 2.3 | Approved 5 Dec 2026, to write | |
| T-13 | Loading the same day twice gives the same result (same rows, same hash). Critical | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-14 | No raw REE or OMIE data file is in the repository (terms of use): no `data/` folder, no OMIE daily file, no file in a data format (CSV, Parquet, JSON, spreadsheets, archives) unless listed with its reason. Also checks the rule on a sample list. Critical | Code | 1.1, 2.1 | Written 5 Dec 2026 (step 1.1) | `tests/unit/test_repository.py::test_no_raw_data_file_is_in_the_repository`<br>`tests/unit/test_repository.py::test_raw_data_files_are_recognised` |
| T-15 | Price fallback (D-014): with OMIE available, OMIE is used; without OMIE, the price comes from ESIOS (Spain only, native resolution), the source is recorded and a warning is raised; when OMIE arrives later, that day's euros are recomputed with OMIE. Both sources missing is T-11. Critical if the fallback path fails | Data | 2.1 | Approved 5 Dec 2026, to write | |
| T-16 | The package imports and its version comes from one place, `pyproject.toml` | Code | 1.1 | Written 5 Dec 2026 | `tests/unit/test_version.py::test_package_version_matches_pyproject` |
| T-17 | The catalogue (this file) and the code agree: every written row names functions that exist, carrying its marker; rows to write have no marker; every test function is catalogued. Also checks the rule on a sample catalogue | Code | 1.1 | Written 5 Dec 2026 | `tests/unit/test_catalogue.py::test_catalogue_and_code_agree`<br>`tests/unit/test_catalogue.py::test_disagreements_are_detected` |
| T-18 | Python 3.14 in every place it is fixed: the running interpreter, `.python-version` and `requires-python` (the Docker image joins in step 1.2). Also checks that a mismatch is detected | Code | 1.1 | Written 5 Dec 2026 | `tests/unit/test_python.py::test_python_version_is_the_same_everywhere`<br>`tests/unit/test_python.py::test_python_version_mismatch_is_detected` |
| T-19 | PyTorch is the CPU build: it imports, multiplies two small matrices, has no CUDA, and `uv.lock` holds no `nvidia-*`, `cuda-*` or `triton` package | Code | 1.1 | Written 5 Dec 2026 | `tests/unit/test_torch.py::test_torch_is_the_cpu_build`<br>`tests/unit/test_torch.py::test_no_cuda_package_is_locked` |
| T-20 | pre-commit blocks bad code, in a throwaway copy of the repository: a badly formatted file, a lint error (unused import), a type error in `src/` and a file over 1 MB. A clean file passes | Code | 1.1 | Written 5 Dec 2026 | `tests/hooks/test_hooks.py::test_a_clean_file_passes`<br>`tests/hooks/test_hooks.py::test_a_badly_formatted_file_is_blocked`<br>`tests/hooks/test_hooks.py::test_a_lint_error_is_blocked`<br>`tests/hooks/test_hooks.py::test_a_type_error_is_blocked`<br>`tests/hooks/test_hooks.py::test_a_file_over_1_mb_is_blocked` |
| T-21 | pre-commit blocks secrets: a fake token shaped like ESIOS's (64 hexadecimal characters), one shaped like ENTSO-E's (UUID) and a fake AWS key, all made when the test runs. An `.env.example` with empty values passes | Code | 1.1 | Written 5 Dec 2026 | `tests/hooks/test_hooks.py::test_an_env_example_with_empty_values_passes`<br>`tests/hooks/test_hooks.py::test_an_esios_shaped_token_is_blocked`<br>`tests/hooks/test_hooks.py::test_an_entsoe_shaped_token_is_blocked`<br>`tests/hooks/test_hooks.py::test_an_aws_key_is_blocked` |
| T-22 | Secrets files stay out of git: `.env` and `.env.local` are ignored; `.env.example` is tracked and every variable in it is empty. Also checks that a value is detected | Code | 1.1 | Written 5 Dec 2026 | `tests/unit/test_repository.py::test_secrets_files_stay_out_of_git`<br>`tests/unit/test_repository.py::test_a_value_in_the_env_example_is_detected` |

Phase F0 checks (review, not automated tests): Juan reviews `docs/problem.md` (step 0.1) and checks that every metric can be computed with the planned data.

## Change history

| Date | Change | PR |
|---|---|---|
| 4 Dec 2026 | Catalogue created, empty | PR 1 (F0, step 0.1) |
| 4 Dec 2026 | Translated to English | PR 2 |
| 5 Dec 2026 | Test design rule added; data tests T-01 to T-14 approved after a review pass (step 0.2, origin in docs/data_audit.md) | PR 4 (F0, step 0.2) |
| 5 Dec 2026 | T-15 (price fallback, D-014) approved after a review pass | PR 4 (F0, step 0.2) |
| 5 Dec 2026 | Functions column added. Code tests T-16 to T-22 approved after a review pass and written; T-14 written | PR 5 (F1, step 1.1) |
