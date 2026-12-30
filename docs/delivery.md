# Continuous delivery (step 5.3)

Every merge into main publishes a checked image of the system, and the daily flow runs inside it: nothing is deployed by hand. Decisions D-082 (what is delivered), D-083 (the names of a version) and D-104 (a workflow of its own); tests T-284 to T-289 and T-381.

## 1. CI and CD

- **CI** (continuous integration, step 1.3) answers "is this change right?": on every pull request, lint, types, the tests, gitleaks and the image built and tested, the smoke test included (T-286). The recipe of AWS is checked beside it, in `infra.yml`.
- **CD** (continuous delivery) answers "what runs now?": after a merge, the workflow `cd.yml` turns the merged commit into the version the daily flow runs.

## 2. What happens after a merge

The job `publish (image)` (`.github/workflows/cd.yml`) starts when the CI ends, one publication at a time. GitHub gives a workflow that another one starts the permissions of `main`, whoever started the first, so the job goes on only if the CI passed, for a push, to `main`, of this repository; a stranger's pull request from a branch also called `main` delivers nothing (T-381). It checks out the commit the CI checked, not the last one of `main`. Then it:

1. Names the version (`electricity-battery release tags`): `sha-b2b4df2` and `2026-12-22-b2b4df2`, the commit's date in Madrid and its first seven characters.
2. Builds the image from the CI's cache and pushes it to GHCR as `ghcr.io/juangarridogarcia/electricity-price-battery-mlops:sha-<7>`, with the version, the commit and the commit's moment as labels and in its environment.
3. Pulls it back by its digest (`@sha256:…`): what is checked next is what was published.
4. **Trivy** (T-289): stops the delivery only for HIGH or CRITICAL vulnerabilities that already have a fix and are not excepted, with reason and expiry, in `.trivyignore.yaml`. Every HIGH or CRITICAL finding, with a fix or not, is listed in the job's summary; the weekly scan (`security.yml`) still fails on any that is not excepted, so nothing is hidden. Vulnerabilities in Python libraries with no fix yet get the same dated exceptions (D-085): in `.trivyignore.yaml`, limited to the package, and in `.pip-audit-ignore.yaml`, which `make audit` applies only while they last.
5. **Smoke test** (T-286): the published image runs the morning of a recorded day (made-up data, never real, T-14) with no network and as an unprivileged user, and must make the same forecasts and plans as the same morning outside the image, in under 5 minutes. The runner's AWS CLI must also run inside it (T-287).
6. Names it `2026-12-22-b2b4df2` and moves `main` to it, unless a newer commit is already on main (its own publication will move `main`).

If any step fails, `main` stays on the previous version and GitHub emails the failure; the daily flow goes on with the previous version.

## 3. How the daily flow uses it

The morning and evening jobs (`.github/workflows/daily.yml`) pull `main` (or the tag in the repository variable `DAILY_IMAGE`) and run `daily run` and `site build` inside that image, by its digest, through `.github/scripts/daily-command.sh`:

- as the runner's user, with the data folder at the same path (MLflow keeps absolute paths);
- with the runner's AWS CLI lent read-only (the command calls `aws s3`; inside the image it would take it over the 3.0 GB of T-26) and the temporary AWS credentials of the OIDC login;
- with each secret passed by its name only, never its value on a command line.

If the image cannot be pulled (GHCR down, or before the first publication), the job runs the code of the commit with uv and the run raises the problem `image-pull`; its issue closes on its own at the next run inside the image (T-288).

## 4. Which version ran

- Each run record has `software`: `{"version": "2026-12-22-b2b4df2", "image": "ghcr.io/…@sha256:…"}`, or `uv b2b4df2` when it ran with uv.
- `make daily-report` shows the versions that ran for each day.
- The public page names the version of the last run, linked to its commit.
- `docker image inspect` shows the labels `org.opencontainers.image.version`, `revision` and `created`.

## 5. Going back to a version

In GitHub, Settings > Secrets and variables > Actions > Variables: set `DAILY_IMAGE` to a tag that exists, for example `2026-12-21-bd23340`. The next runs use it. Delete the variable to follow `main` again. No change to the code and no new image.

## 6. Cost and limits

- GHCR is free for public packages; GitHub says it will give a month's notice before charging for container storage or transfer.
- The image weighs about 3 GB; the libraries' layer is shared between versions while `uv.lock` does not change, so each new version adds a few megabytes. Every version is kept.
- The package should take the repository's visibility (public). If the first publication left it private, the daily jobs can still pull it (they may read `packages`), and it can be made public once in the package's settings.
- Each daily run pulls about 3 GB from GHCR, which takes a minute or two of the job's time (the jobs have 150 and 60 minutes).
