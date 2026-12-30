# Model registry

The registry keeps every forecaster the system has trained, says which one forecasts
(the champion) and moves that choice on its own, by rules written in the code, so that the
project needs no one to look after it once it runs every day (D-061). This page says what a
version is, how a version becomes the champion, and what a person can do by hand: go back to
an earlier champion, and let the rules work again afterwards.

Decisions: [D-060](decisions.md#d-060) (what is registered) and
[D-061](decisions.md#d-061) (promotion, rollback and clean-up). Tests: T-171 to T-185
([tests.md](tests.md)).

## What a version is

A **version** is the trained forecaster of one plan on one decision day (D-060):

- the three fitted members of the recipe (LEAR, LightGBM and the network), each with the
  day it was fitted and the day its settings were tuned;
- the signature: the columns and types the forecaster reads (`signature.json`);
- the recipe of the calibration and the scenarios (56 days, 100 scenarios, seed 2026).

There are two registered models, one per plan: `price-forecast-official` (11:00) and
`price-forecast-fallback` (10:00). LEAR is refitted every day and LightGBM and the network
every week (D-047, measured in [backtest.md](backtest.md#refit-policies)), so a new
version is registered every day for each plan. A version takes 22.6 MB in the official plan and 7.6 MB in the fallback plan (measured in T-182).

Each version carries tags: plan, recipe, recipe spec, decision day, model format, the
fitting and tuning day of each member, data version, commit, package version and size.

## Aliases: champion and challenger

Code never loads "the latest version" or a version by stage (test T-178). It loads by
alias or by number:

- `champion`: the version that forecasts;
- `challenger`: a version of a **different** recipe (new features, new member, another
  model format) that runs in shadow until the rules promote it or not.

## Automatic promotion of a new version (same recipe)

Each day the new version goes through four gates. If all of them pass, it becomes the
champion; if one fails, the champion stays as it was and the failure is recorded as
`kept`, with the reason.

| Gate | Passes when |
|---|---|
| loads | the version loads from the store by its number |
| signature | its columns and types are those of the champion |
| forecast | it forecasts the next day with no missing values and its levels in order |
| distance | its forecast is at most 25 EUR/MWh from the champion's, on average |

A version of another recipe or model format is never promoted by the gates: it becomes the
`challenger`.

## Promotion of a challenger

A challenger becomes the champion on its own when all of these hold (D-068, which replaces
the rule on the MAE of D-061: euros decide, D-005):

1. over a year (365 days) of backtest days it was not chosen on, its plans earn more euros
   than the champion's, with the 95 % interval of the paired block bootstrap of step 4.3
   above 0;
2. its MAE on the same days is at most 5 % above the champion's;
3. its calibrated 80 % interval holds the price 77 to 83 % of the time;
4. it passes the model tests of step 3.6 (D-056);
5. after at least 56 days in shadow, it does not lose euros clearly there.

Euros are noisy, so the proof comes from the year of backtest; the shadow is a check. The
shadow evidence is gathered by the monitoring of phase F6. The rule itself is in
`registry/rules.py` (`challenger_verdict`, test T-231); the first champion and how every
other forecast fares as a challenger are in [promotion.md](promotion.md).

## What a person can do

Every move (automatic or by hand) is recorded with who made it, when, from which version to
which, and why. `status` shows them.

See the state of both plans:

```bash
electricity-battery registry status
```

### Rollback procedure

When the champion forecasts badly (for example the monitoring of F6 raises an alert, or a
look at `status` shows a version that should not have passed):

1. Look at the state and the last moves:

   ```bash
   electricity-battery registry status --plan official
   ```

2. Go back to the previous champion. This also **freezes** the plan: new versions are
   still registered every day, but none is promoted on its own.

   ```bash
   electricity-battery registry rollback --plan official --reason "version 41 forecasts 40 EUR/MWh too high"
   ```

3. Check what the champion forecasts now for a day:

   ```bash
   electricity-battery registry predict --plan official --day 2025-11-20 --alias champion
   ```

4. Once the cause is fixed, let the rules work again:

   ```bash
   electricity-battery registry unfreeze --plan official --reason "data of 18 November fixed"
   ```

To make a given version the champion by hand (it is recorded as a manual move):

```bash
electricity-battery registry promote --plan official --version 40 --reason "back to the version before the data fault"
```

To run the gates again on a version already registered:

```bash
electricity-battery registry auto --plan official --version 42
```

### Daily run and clean-up

The daily job registers the new version and applies the gates:

```bash
electricity-battery registry register --plan official --auto
```

Versions older than 30 days are removed, except the champion, the challenger and the
versions a rollback could go back to (about 0.7 GB for the official plan, whose versions weigh 22.6 MB, and 0.25 GB for the fallback plan, 7.6 MB):

```bash
electricity-battery registry cleanup --plan official --keep-days 30
```

In production the daily job runs on GitHub Actions and the store lives in a private S3 bucket
([D-070](decisions.md#d-070), [daily.md](daily.md#2-where-the-state-lives-d-070)). On any
machine the store is the SQLite file and the artifact folder next to it in the data folder, or
the MLflow server `MLFLOW_TRACKING_URI` names.
Model weights never go into the repository.

## When the code changes the stored format

Each version records `model_format`. Code that reads another format refuses to load it and
asks for a new version to be registered (test T-179); it never guesses.

MLflow telemetry is off (`MLFLOW_DISABLE_TELEMETRY`, test T-181).
