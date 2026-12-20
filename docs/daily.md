# The daily flow (step 5.1)

Every day, with nobody watching, the system downloads the data, checks it, forecasts tomorrow's prices, plans the battery before the day-ahead auction closes at 12:00, and later scores its plans in euros. This page says how it runs, where it keeps its state, how it fails and what Juan does once to start it. Decisions D-070 to D-075; tests T-239 to T-256.

## 1. What runs when (Madrid time, D-073)

| Run | Cron (UTC, both hours) | What it does |
|---|---|---|
| Morning, from about 09:35 | `35 7,8 * * *` | Pulls the state; recovers the last 7 days of data; makes the safety plan of tomorrow if the evening failed; waits for 10:00 and makes the **fallback plan** (its inputs retried every 5 minutes until 10:55); waits for 11:00 and makes the **official plan** (REE's forecasts retried every 5 minutes until 11:30); chooses the plan used for tomorrow; pushes the state. |
| Morning relief, about 10:20 | `20 8,9 * * *` | Leaves at once if the morning ran; does the morning if it never came. |
| Evening, about 16:05 | `5 14,15 * * *` | After OMIE's prices of tomorrow: recovers data; evaluates the last days in euros (the plan used, every plan made, the baselines and the ceiling); makes the **safety plan** of the day after tomorrow; fits and registers tomorrow's versions of both forecasters (LEAR every day, LightGBM and the network on their weekly day, their tuning every 91 and 28 days); cleans the registry (30 days, D-061). |
| Keepalive, Mondays | `17 4 * * 1` | Enables the workflow again (section 5). |

GitHub reads crons in UTC and Spain moves its clocks, so each cron names both UTC hours; the command looks at the Madrid clock and the run that falls outside its slot (morning 09:00 to 12:00, evening from 15:45) does nothing (T-246). Runs are often a few minutes late; minute 0 is avoided because GitHub delays it most. Two runs never touch the state at once: a run waits for the one before it (concurrency group `daily-state`), none is cancelled.

A plan uses only what was known at its hour (D-032), so a run that starts late makes the same plan as a punctual one (T-245). A morning that starts after 12:00 makes no plan: a plan made then would miss the auction.

## 2. Where the state lives (D-070)

In the private bucket `electricity-battery-state-<account id>` (eu-north-1). Each run pulls only what it needs into `/home/runner/data`, works there and pushes back:

| Area | What |
|---|---|
| `landing/`, `raw/` | Every file downloaded (as received) and the raw tables (REE and OMIE data: never in the repository, T-14) |
| `quality/` | Validation reports and the quarantine (D-029) |
| `mlflow/mlflow.db`, `mlflow/artifacts/` | The model registry (D-060); a run pulls only the champion's, the challenger's and the newest version's files |
| `live/` | Forecasts, plans, the plan used each day and why, the evaluations, and one JSON record per run |
| `terraform/` | The bootstrap's own state (the workflow cannot reach it) |

The clean and feature tables are rebuilt in each run. Nothing is ever deleted except old registry files. A run that pulls more than 300 MB raises a problem (S3 egress is free up to 100 GB a month; a run pulls about 100 MB). Expected cost: about 6 cents a month, inside a budget of 1 $ with email alerts (D-075).

## 3. When something fails (D-074)

- **The plan used** for each delivery day is the first that exists of: official, fallback, safety (the 7-day mean of step 4.2, which earned 88 % of the ceiling on validation, made the evening two days before), all made before 12:00 the day before. With none, the battery stays idle that day and earns 0 EUR. `live/choices/<day>.json` records which plan and why.
- **Missing input**: the plan that needs it is retried until its last try and then not made; the next plan of the chain is used.
- **Bad data**: a day that fails a critical check goes to the quarantine and the plans that need it are not made (E-064).
- **A failed refit** leaves the champion forecasting (T-241).
- **Lost runs**: data and evaluations are recovered up to 7 days back; a plan is never made late.
- **Alerts**: each problem opens one GitHub issue titled `[daily flow] <problem>`, a repeat adds a comment, and the issue closes on its own when the check passes. A failed run also sends GitHub's own email. Messages never carry tokens or data tables (T-253).

## 4. Starting it (once, Juan)

1. **Create the AWS member account** (D-071) in AWS Organizations, for example named `electricity-battery`, with an email alias such as `your.address+electricity@gmail.com`. Sign in to it: from the access portal if your user is assigned to it, otherwise by switching role from the management account to `OrganizationAccountAccessRole` (with multi-session on, the menu hides *Switch role*: open `https://signin.aws.amazon.com/switchrole?roleName=OrganizationAccountAccessRole&account=<account id>`). Check the account id at the top right before going on.
2. **Run the bootstrap** in AWS CloudShell of that account (region eu-north-1):

   ```bash
   git clone https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops
   cd electricity-price-battery-mlops/infra/bootstrap
   ./bootstrap.sh you@example.com   # the address of the budget alerts
   ```

   It shows the account, asks you to confirm it, installs Terraform if needed, shows the plan, waits for `yes`, creates everything and moves its state into the bucket. Running it again changes nothing. Terraform's working folder goes to `/tmp`, because CloudShell's home holds only 1 GB and the AWS provider takes about 800 MB (E-073); if a run still stops with "no space left on device", remove `.terraform` from the bootstrap folder and run it again.
3. **In GitHub** (Settings > Secrets and variables > Actions): the variable `AWS_ACCOUNT_ID` (printed by the bootstrap) and the secrets `ESIOS_API_TOKEN` and `ENTSOE_API_TOKEN`. Never paste a token in a chat. Without the ENTSO-E token the flow runs for Spain as usual and reports a problem `download-entsoe` (D-076).
4. **Seed the state** once: the data history and the calibration history (the champion's backtest forecasts, `electricity-battery daily seed --runs DATA_DIR/backtests`) are prepared as an archive in the project folder; in CloudShell, upload it (Actions > Upload file) and run `tar -xzf state-seed.tar.gz && aws s3 sync state-seed/ s3://electricity-battery-state-<account id>/`. The flow recovers only 7 days, so the archive must be recent.
5. **Start**: run the workflow by hand once with the slot `evening` (Actions > Daily flow > Run workflow). The first evening fits both forecasters from scratch with their tuning (measured: about 6.5 minutes for the official one and 5 for the fallback on 4 cores, inside the 60 minutes of the evening job). From then on the crons run on their own.

## 5. Watching it

- `make daily-report` (or `electricity-battery daily report --days 7` on a copy of `live/`) lists the last days: plan used, euros, capture rate, and runs not started by the schedule. Step 5.1 is done when it accepts seven days in a row (T-256).
- Open issues titled `[daily flow]` are the problems of now; the run records are in `live/runs/`.
- **The 60-day rule**: GitHub turns off scheduled workflows of a public repository after 60 days without activity. The weekly keepalive enables the workflow through the API, the method the widely used keepalive-workflow action uses by default; GitHub's documentation does not say that this restarts the count, so it is checked once: about 60 days after the last commit, the Actions page should not show "This scheduled workflow is disabled". If it ever does, enabling it there (one click) restarts it.

## 6. Running it elsewhere

The command runs on any machine with the package: `DATA_DIR=... electricity-battery daily run --slot morning --state s3://<bucket>` (or a folder as the copy, `--state /path`), `--now 2026-12-16T09:35:00+01:00` to replay an hour, `--no-download` to use the data already there, `--issues` to write issues (needs `GITHUB_REPOSITORY` and `GITHUB_TOKEN`).
