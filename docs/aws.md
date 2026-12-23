# AWS: design, money leaks and cost (step 7.1)

What the project keeps in AWS, what could make it cost money, what stops each leak and what it costs a month. Decisions D-070, D-071, D-075, D-078 (phase F5) and D-098 to D-101 (phase F7). How to start it is in [daily.md](daily.md#4-starting-it-once-juan).

Status on 23 December 2026: the design is decided. The parts marked **new** are written and tested without touching AWS, and not applied yet: nothing in AWS changes until the week of acceptance of the daily flow (T-256) and the first weekly refit in the live flow (T-327) have passed.

## 1. What runs where (D-098)

| Piece | Where | Why there |
|---|---|---|
| Forecasts, plans, evaluations, training | GitHub Actions, in the published image | Free without a limit of minutes for a public repository, 4 cores and 16 GB |
| Data, models and results | A private S3 bucket in Stockholm (`eu-north-1`) | Cheap, private, reached without stored keys |
| The clock | EventBridge Scheduler and a small Lambda function | On time, which GitHub's crons are not (E-074) |
| Public page and its JSON API | GitHub Pages | Free and static; reviewed in step 7.3 |

Everything in AWS lives in one member account that holds nothing else (D-071).

## 2. Every resource

Written in Terraform in `infra/bootstrap`; the last column says what it costs with this project's use, at the official prices of `eu-north-1` read on 23 December 2026.

| Resource | What for | Cost |
|---|---|---|
| `aws_s3_bucket.state` | The state of the flow | See section 4 |
| `aws_s3_bucket_public_access_block.state`, `aws_s3_bucket_ownership_controls.state`, `aws_s3_bucket_policy.state` | Nobody outside, encrypted transport only | 0 |
| `aws_s3_bucket_server_side_encryption_configuration.state` | Encrypted at rest with SSE-S3 (a KMS key of our own would cost 1 $ a month) | 0 |
| `aws_s3_bucket_versioning.state` | Off: every run rewrites files and old copies would be billed | 0 |
| `aws_s3_bucket_lifecycle_configuration.state` | Drops uploads cut half-way after a day | 0 |
| `aws_iam_openid_connect_provider.github` (an account holds only one: a rehearsal copy reads it), `aws_iam_role.daily`, `aws_iam_role_policy.daily` | GitHub's login without keys, only for `main` of this repository and only to the flow's areas | 0 |
| `aws_budgets_budget.monthly` | 1 $ a month before credits, emails at 25, 50 and 100 % | 0 |
| `aws_scheduler_schedule_group.clock`, `aws_scheduler_schedule.clock` | The hours of the clock, about 95 calls a month | 0 (14 million free) |
| `aws_lambda_function.clock`, `aws_lambda_function_event_invoke_config.clock` | Asks GitHub to run the flow; 128 MB, at most 30 s and 3 tries | 0 (inside the free tier) |
| `aws_iam_role.clock`, `aws_iam_role_policy.clock`, `aws_iam_role.scheduler`, `aws_iam_role_policy.scheduler` | What the clock may do: read its token, write its log, start the function | 0 |
| `aws_cloudwatch_log_group.clock` | The function's log, kept 30 days | 0 (5 GB free) |
| `aws_cloudwatch_metric_alarm.clock_failed`, `aws_cloudwatch_metric_alarm.clock_dropped` | An email if the clock fails | 0 (10 alarms free) |
| `aws_sns_topic.alerts`, `aws_sns_topic_subscription.alerts` | Sends that email | 0 |

One thing is put by hand on purpose: the clock's GitHub token, in SSM Parameter Store (a standard parameter, free), so that its value never passes through Terraform (D-078).

## 3. Money leaks and what stops them

| Leak | Could it happen? | What stops it |
|---|---|---|
| **Reading the state file by file** | **It was happening** (E-100): a read per file, in every run, of a history that grows by about 200 files a day | **New**: one compressed snapshot of the state (D-099); a run that reads more than 1,000 files raises a problem |
| Someone gets into the account and starts expensive machines | Possible in any account; a budget warns 8 to 12 hours late | **New**: a closed list of services and one region, set from the management account (D-100) |
| Storage that only grows | Slowly: old registry versions are deleted after 30 days (D-061), the rest adds about 0.3 MB a day | The clean-up; no versioning; cut uploads dropped after a day |
| Data out to the internet | A run pulls about 115 MB, about 20 GB a month against 100 GB free | A problem over 300 MB in a run (T-251) |
| A loop of retries | The function tries 3 times, Lambda 2 more, the scheduler 3, all within 20 minutes | Those limits (T-270) |
| Logs kept for ever | No | 30 days |
| Images piling up in a registry | No: the images are in GHCR, free for public packages | Nothing in ECR |
| Things always on (NAT, load balancers, databases, servers) | None exists | The closed list forbids them |
| Something left behind after destroying | Possible | **New**: a sweep by tag and by name after destroying (D-101) |

What is left: the closed list has to allow S3, so a fault of our own flow could still store or read too much there. The limits on size and on number of files, and the budget, are what warn of it.

## 4. Cost a month

In dollars, before credits. Measured from 20 to 22 December 2026: about 6 runs a day (3 of the clock and about 3 late spare crons), 4,945 files in the state, about 165 written a day.

| Part | Price | Before the snapshot | With it | With it, a year later |
|---|---|---|---|---|
| Storage, 0.95 GB (its ceiling, D-061) | 0.023 per GB | 0.02 | 0.02 | 0.02 |
| Reading files | 0.0004 per 1,000 | 0.36 | 0.01 | 0.01 |
| Writing files, the snapshot included | 0.005 per 1,000 | 0.03 | 0.03 | 0.03 |
| Listing files, to know what changed | 0.005 per 1,000 calls | 0.02 | 0.02 | 0.15 |
| Everything else | | 0 | 0 | 0 |
| **Total** | | **0.43** | **0.08** | **0.21** |

The last column assumes 200 new files a day for a year (about 78,000). Without the snapshot that year would end at about 5.8 $ a month and with about 26 minutes of download in each run. Listing keeps growing with the number of files, a thousand per call; if it ever matters, old files can be packed by month.

## 5. The closed list of services (D-100, new)

A service control policy (SCP) of AWS Organizations, attached from the management account to the project's account. It denies every service that is not on the list and every region that is not Stockholm, except for the services that AWS runs from a single global place (permissions, billing, support). It binds everyone in the account, its root user included, and grants nothing by itself. It does not bind the management account. It is applied right after a run, so that a mistake has hours to be seen and undone before the next one.

The list is `infra/fence/policy.json` (T-342 checks that it lets through every service that Terraform and the flow name, T-343 that it never locks the owner out). In AWS CloudShell **of the management account**, from a clone of the repository:

```bash
cd electricity-price-battery-mlops/infra/fence
./fence.sh on <project account id>       # set it, or update it after a change
./fence.sh status <project account id>
./fence.sh off <project account id>      # the way back, in seconds
```

To check it (T-344), in CloudShell **of the project's account**: asking for a server as a dry run, which creates nothing, must be refused by the policy, and the next run of the flow must end well.

```bash
aws ec2 run-instances --dry-run --region eu-north-1 --instance-type t3.nano --image-id resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64
```

The answer must say `UnauthorizedOperation`; without the list it says `DryRunOperation`.

## 6. Destroying and creating again (D-101, new)

One command creates everything and another destroys it. Destroying first saves a copy of the state and checks it, asks for the exact name typed by hand, and ends with a sweep that must find nothing. It is rehearsed with a second set of resources in the same account, with another name, the clock off and a copy of the state; GitHub's login is the one that already exists, because an account holds only one.

Everything is in `infra/bootstrap` and is run in AWS CloudShell of the project's account:

| Command | What it does |
|---|---|
| `./bootstrap.sh <address>` | Creates the real set, or updates it. Its names have not changed since the first day: Terraform would replace a bucket whose name changes (T-345) |
| `./bootstrap.sh <address> rehearsal` | Creates a copy named `electricity-battery-rehearsal`, clock off, without the GitHub token |
| `./destroy.sh electricity-battery-rehearsal <address>` | Saves a copy of the bucket in the home of CloudShell and checks it file by file and byte by byte, asks for the name, destroys and sweeps. With a bad copy, a wrong name or a plan that fails, nothing is deleted (T-346) |
| `./destroy.sh electricity-battery <address> --real` | The same with the live system |
| `./sweep.sh <name>` | Names what is left of a set and fails; a search that cannot be made is a failure too (T-347). Of the real set it also names the clock's token, which is deleted by hand |

If a destruction stops half-way, what is left stays written in a file of that folder and the message gives the command to go on. CloudShell's home holds 1 GB: if the saved copy does not fit, `BACKUP_DIR=/tmp` puts it where there is room, and it must be downloaded before leaving.

The rehearsal (T-348), with the real set untouched before and after (`terraform plan` proposes nothing):

1. `./bootstrap.sh <address> rehearsal`.
2. `aws s3 sync s3://electricity-battery-state-<account id>/ s3://electricity-battery-rehearsal-state-<account id>/ --exclude "terraform/*"`.
3. Read the copy as the flow does, without running a slot: the state it opens must be the real one.
4. `./destroy.sh electricity-battery-rehearsal <address>`: it must end with "Nothing left".

On 23 December 2026 the whole cycle was run against a simulated AWS (moto) with the real programs: updating today's set to this version adds and destroys nothing, the copy creates 26 resources, destroying it leaves none, and the real set stays as it was.
