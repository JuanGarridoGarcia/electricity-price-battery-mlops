# The daily flow (step 5.1)

Every day, unattended, the system downloads the data, checks it, forecasts tomorrow's prices, plans the battery before the day-ahead auction closes at 12:00, and later scores its plans in euros. This page says how it runs, where it keeps its state, how it fails and what has to be done once to start it. Decisions D-070 to D-075; tests T-239 to T-256.

## 1. What runs when (Madrid time, D-073, D-078)

A clock in AWS starts each run at its minute (D-078): EventBridge Scheduler, in Madrid time, starts a small Lambda function that asks GitHub to run the workflow (`workflow_dispatch` with the input `trigger = clock`). GitHub's own crons come hours late or not at all (E-074), so only the evening keeps one as a spare: it has until midnight. The morning had two until 26 December 2026 and none ever came between 09:00 and 12:00.

| Run | Clock (Madrid) | Spare cron (UTC, both hours) | What it does |
|---|---|---|---|
| Morning, from 09:35 | 09:35 | none | Pulls the state; recovers the last 7 days of data; makes the safety plan of tomorrow if the evening failed; waits for 10:00 and makes the **fallback plan** (its inputs retried every 5 minutes until 10:55); waits for 11:00 and makes the **official plan** (REE's forecasts retried every 5 minutes until 11:30); chooses the plan used for tomorrow; pushes the state. |
| Morning relief, 10:20 | 10:20 | none | Leaves at once if the morning ran; does the morning if it never came. |
| Evening, 16:05 | 16:05 | `5 14,15 * * *` | After OMIE's prices of tomorrow: recovers data; evaluates the last days in euros (the plan used, every plan made, the baselines and the ceiling); makes the **safety plan** of the day after tomorrow; fits and registers tomorrow's versions of both forecasters (LEAR every day, LightGBM and the network on their weekly day, their tuning every 91 and 28 days); cleans the registry (30 days, D-061); scores the evaluated days and measures the drift of the inputs ([monitoring.md](monitoring.md)). |
| Keepalive, Mondays | 06:17 | `17 4 * * 1` | Enables again the workflows with crons (section 5). |

GitHub reads crons in UTC and Spain moves its clocks, so the evening's cron names both UTC hours; the command looks at the Madrid clock, and a run that falls outside the slots (morning 09:00 to 12:00, evening from 15:45) only pulls the state and publishes the page again (T-246, T-339, E-101), and a run whose work is done does nothing either: a late cron after the clock's run changes nothing. The clock's schedules are in `Europe/Madrid` and follow the clock changes themselves. Two runs never touch the state at once: a run waits for the one before it (concurrency group `daily-state`), none is cancelled.

A plan uses only what was known at its hour (D-032), so a run that starts late makes the same plan as a punctual one (T-245). A morning that starts after 12:00 makes no plan: a plan made then would miss the auction.

## 2. Where the state lives (D-070)

In the private bucket `electricity-battery-state-<account id>` (eu-north-1). Each run pulls only what it needs into `/home/runner/data`, works there and pushes back:

| Area | What |
|---|---|
| `landing/`, `raw/` | Every file downloaded (as received) and the raw tables (REE and OMIE data: never in the repository, T-14) |
| `quality/` | Validation reports and the quarantine (D-029) |
| `mlflow/mlflow.db`, `mlflow/artifacts/` | The model registry (D-060); a run pulls only the champion's, the challenger's and the newest version's files |
| `snapshot/state.tar.gz` | The rest of the areas in one compressed file, made at the end of each run and opened at the start of the next (D-099). The loose files are the truth: whatever changed after the snapshot is pulled on top of it |
| `live/` | Forecasts, plans, the plan used each day and why, the evaluations, the monitoring (`live/monitoring/`), and one JSON record per run |
| `terraform/` | The bootstrap's own state (the workflow cannot reach it) |

The clean and feature tables are rebuilt in each run. Nothing is ever deleted except old registry files. A run that pulls more than 300 MB raises a problem (S3 egress is free up to 100 GB a month; a run pulls about 100 MB), and one that copies more than 1,000 files one by one, having the snapshot, raises `pull-files`. A snapshot that is missing or broken stops nothing: the run copies the files one by one, as before, and over 24 hours without one it is a problem. Cost, about 8 cents a month inside a budget of 1 $ with email alerts (D-075): [aws.md](aws.md#4-cost-a-month).

Since step 5.3 (D-082) each job runs the commands inside the image published by the CI (`main` in GHCR, or the variable `DAILY_IMAGE`), with the runner's AWS CLI lent read-only; if the image cannot be pulled it runs the code with uv and raises `image-pull` ([delivery.md](delivery.md)).

## 3. When something fails (D-074)

- **The plan used** for each delivery day is the first that exists of: official, fallback, safety (the 7-day mean of step 4.2, which earned 88 % of the ceiling on validation, made the evening two days before), all made before 12:00 the day before. With none, the battery stays idle that day and earns 0 EUR. `live/choices/<day>.json` records which plan and why.
- **Missing input**: the plan that needs it is retried until its last try and then not made; the next plan of the chain is used.
- **A busy source** (E-105): every source is asked again after 30, 60 and 90 s when it answers with an error of its own or the connection is cut, and only then is the download a failure. If OMIE or MIBGAS fail every attempt, the rest of their files are asked for once.
- **The change of year** (E-108): on 31 December the price of tomorrow may be missing until 14:30, and the gas file of the new year until 09:45 on 2 January. Later than that, they are failures like any other.
- **Bad data**: a day that fails a critical check goes to the quarantine and the plans that need it are not made (E-064).
- **A failed refit** leaves the champion forecasting (T-241).
- **Lost runs**: data and evaluations are recovered up to 7 days back; a plan is never made late.
- **Time limits** (D-084): each run records its time split into waits (for the plan hours), downloads (retries included) and computing. A morning that computes for more than 20 minutes raises `compute-time`; one that spends more than 45 minutes downloading raises `download-time`, naming the sources.
- **What can wait** (D-092): a failed or late download of a source that no champion uses (today, ENTSO-E) is written in the run's record as `pending`, with since when, and the run ends well. Over 24 hours without a good download it is a problem like the others. A source that a champion uses, or OMIE, which pays the battery, is a problem at once.
- **Spare evening runs** (D-092): GitHub's crons arrive hours after the clock's run. If an evening run of the day ended with nothing left, a later one on schedule stops before downloading, and still publishes the page with the real prices (E-100); a run by hand always works.
- **Alerts**: each problem opens one GitHub issue titled `[daily flow] <problem>`, a repeat adds a comment, and the issue closes on its own when the check passes. A failed run also sends GitHub's own email. Messages never carry tokens or data tables (T-253).

## 4. Starting it (once)

1. **Create the AWS member account** (D-071) in AWS Organizations, for example named `electricity-battery`, with an email alias such as `your.address+electricity@gmail.com`. Sign in to it: from the access portal if your user is assigned to it, otherwise by switching role from the management account to `OrganizationAccountAccessRole` (with multi-session on, the menu hides *Switch role*: open `https://signin.aws.amazon.com/switchrole?roleName=OrganizationAccountAccessRole&account=<account id>`). Check the account id at the top right before going on.
2. **Run the bootstrap** in AWS CloudShell of that account (region eu-north-1):

   First store the clock's GitHub token (D-078). In GitHub: Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate new token; name `electricity-battery-clock`, expiration *No expiration*, only the repository `electricity-price-battery-mlops`, repository permission *Actions: Read and write* (GitHub adds *Metadata: Read-only*). Then in CloudShell, pasting the token at the silent prompt of `read`:

   ```bash
   read -rs GH_TOKEN
   aws ssm put-parameter --region eu-north-1 --name /electricity-battery/github-token --type SecureString --value "$GH_TOKEN"
   unset GH_TOKEN
   ```

   Then:

   ```bash
   git clone https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops
   cd electricity-price-battery-mlops/infra/bootstrap
   ./bootstrap.sh you@example.com   # the address of the budget alerts and the clock's alarm
   ```

   It shows the account, asks you to confirm it, installs Terraform if needed, shows the plan, waits for `yes`, creates everything and moves its state into the bucket. It stops before changing anything if the token is not stored. Running it again changes nothing; after a change of `infra/bootstrap`, run it again from an up-to-date clone (`git pull`). AWS then emails the address once to confirm the clock's alarm: confirm it. Terraform's working folder goes to `/tmp`, because CloudShell's home holds only 1 GB and the AWS provider takes about 800 MB (E-073); if a run still stops with "no space left on device", remove `.terraform` from the bootstrap folder and run it again.
3. **In GitHub** (Settings > Secrets and variables > Actions): the variable `AWS_ACCOUNT_ID` (printed by the bootstrap) and the secrets `ESIOS_API_TOKEN` and `ENTSOE_API_TOKEN`. A token is never pasted anywhere else. Without the ENTSO-E token the flow runs for Spain as usual and reports a problem `download-entsoe` (D-076).
4. **Seed the state** once: the data history and the calibration history (the champion's backtest forecasts, `electricity-battery daily seed --runs DATA_DIR/backtests`) are prepared as an archive in the project folder; in CloudShell, upload it (Actions > Upload file) and run `tar -xzf state-seed.tar.gz && aws s3 sync state-seed/ s3://electricity-battery-state-<account id>/`. The flow recovers only 7 days, so the archive must be recent.
5. **Start**: run the workflow by hand once with the slot `evening` (Actions > Daily flow > Run workflow). The first evening fits both forecasters from scratch with their tuning (measured: about 6.5 minutes for the official one and 5 for the fallback on 4 cores, inside the 60 minutes of the evening job). From then on the clock starts the runs on its own.
6. **The public page** (step 5.2, D-079): in GitHub, Settings > Pages > Build and deployment > Source: **GitHub Actions** (done on 22 December 2026). Each slot job then builds the page from the state it has just pushed and the job `publish` puts it on GitHub Pages ([docs/public_page.md](public_page.md)).

## 5. Watching it

- `make daily-report` (or `electricity-battery daily report --days 7` on a copy of `live/`) lists the last days: plan used, euros, capture rate, and runs not started by the schedule. Step 5.1 is done when it accepts seven days in a row (T-256).
- The public page, https://juangarridogarcia.github.io/electricity-price-battery-mlops/, shows the same days to anyone; it is rebuilt after every slot (docs/public_page.md).
- Open issues titled `[daily flow]` are the problems of now; the run records are in `live/runs/`, each with who started it (`clock`, `schedule`, or by hand).
- **The clock**: if its function fails (a revoked or expired token, GitHub refusing) or the scheduler gives up, AWS emails the address of the budget (alarms `electricity-battery-clock-failed` and `-dropped`); the function's log is `/aws/lambda/electricity-battery-clock` in CloudWatch (eu-north-1). A new token goes into the same parameter with `aws ssm put-parameter ... --overwrite`.
- **If the clock misses a morning**: its two starts (09:35 and 10:20) are tried again for up to 20 minutes and an email says if they fail. Before 12:00, run the workflow by hand with the slot `morning`; after that, the battery uses the safety plan made on an earlier evening (D-074).
- **The 60-day rule**: GitHub turns off scheduled workflows of a public repository after 60 days without activity. The clock enables the workflow through the API every Monday (the keepalive cron is a spare, and also enables the weekly scan and the daily look at the site, `security.yml` and `site.yml`), the method the widely used keepalive-workflow action uses by default; GitHub's documentation does not say that this restarts the count, so it is checked once: about 60 days after the last commit, the Actions page should not show "This scheduled workflow is disabled". If it ever does, enabling it there (one click) restarts it.

## 6. Running it elsewhere

The command runs on any machine with the package: `DATA_DIR=... electricity-battery daily run --slot morning --state s3://<bucket>` (or a folder as the copy, `--state /path`), `--now 2026-12-16T09:35:00+01:00` to replay an hour, `--no-download` to use the data already there, `--issues` to write issues (needs `GITHUB_REPOSITORY` and `GITHUB_TOKEN`).
