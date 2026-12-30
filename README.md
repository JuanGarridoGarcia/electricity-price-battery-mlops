# electricity-price-battery-mlops

[![CI](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml)

Forecast the Spanish day-ahead electricity price and decide with a battery, measuring the result in euros.

Every day, before the day-ahead auction, the system forecasts the 96 fifteen-minute prices of the next day with their uncertainty and, with that forecast, decides when a battery charges and discharges. Value is not measured by forecast error but by the euros the battery earns against simple strategies and against the maximum possible with perfect foresight.

```
 public data  --->  forecast of tomorrow's       --->  battery plan  --->  euros with the
 (before            96 prices, with uncertainty        for tomorrow        actual prices
  11:00)
```

## Status

Work in progress. Phases F0 (framing), F1 (foundations), F2 (data), F3 (forecasting: backtest, classical models, a neural network, calibration, model tests and the [registry](docs/registry.md)) and F4 (decision: the battery optimiser, baseline strategies, every forecast in euros and the promotion rules, with the first champion measured once on the test period at 94.0 % of perfect foresight) are done. Phase F5 (production) is done: the [daily flow](docs/daily.md) runs on GitHub Actions with its state in a private S3 bucket, started by a clock in AWS, and passed its week of acceptance live (23 to 29 December 2026, an official plan in time every day and no run by hand). Step 5.2 publishes what it does on a [public page](https://juangarridogarcia.github.io/electricity-price-battery-mlops/) with a read-only JSON API ([docs/public_page.md](docs/public_page.md)); with step 5.3 every merge publishes a checked image that the daily flow runs ([docs/delivery.md](docs/delivery.md)). Phase F6 (monitoring) is done: each evening the live days are scored against the simple strategies and the model's inputs are watched for drift, an issue warns when the model or its band stops being as good as usual, and a [public page](https://juangarridogarcia.github.io/electricity-price-battery-mlops/monitoring.html) shows it ([docs/monitoring.md](docs/monitoring.md)). The models train again every week on their own, and a new version enters only if it passes its gates ([docs/retraining.md](docs/retraining.md)). Phase F7 (AWS at minimum cost) is in progress: what AWS keeps and costs, a closed list of services, and one command that creates everything and another that destroys it ([docs/aws.md](docs/aws.md)). Step by step status in the [tracking sheet](docs/technical.md#1-tracking-sheet).

| Document | Content |
|---|---|
| [docs/technical.md](docs/technical.md) | The manual: tracking sheet and what was built in each step |
| [docs/problem.md](docs/problem.md) | The problem, assumptions, metrics and baselines |
| [docs/battery.md](docs/battery.md) | The reference battery, how euros are computed, the daily optimiser and cases calculated by hand |
| [docs/strategies.md](docs/strategies.md) | The decision strategies (fixed rule, naive, 7-day mean, perfect foresight) and their euros |
| [docs/euros.md](docs/euros.md) | Every forecast in euros: capture of the ceiling, paired comparisons, segments, MAE against euros (step 4.3) |
| [docs/uncertainty.md](docs/uncertainty.md) | Deciding with the scenarios: the mean and the CVaR against the point forecast, in euros (step 4.4) |
| [docs/promotion.md](docs/promotion.md) | The promotion rule in euros, the first champion and its one run on the test period (step 4.5) |
| [docs/daily.md](docs/daily.md) | The daily flow: schedule, state, failures, alerts and how to start it (step 5.1) |
| [docs/public_page.md](docs/public_page.md) | The public page and its JSON API: content, fields, how it is built and published (step 5.2) |
| [docs/delivery.md](docs/delivery.md) | Continuous delivery: the published image, its versions, Trivy and the smoke test, and how to go back (step 5.3) |
| [docs/monitoring.md](docs/monitoring.md) | Monitoring: the scores of the live days, what is normal, the drift of the inputs, the health of the flow and what warns (steps 6.1 and 6.2) |
| [docs/retraining.md](docs/retraining.md) | Calibrating and training again: the calendar, the cycle of a version, why a warning trains nothing, and what was measured (step 6.3) |
| [docs/france.md](docs/france.md) | France as an input: what is known before the plans, how it was measured in euros inside the champion, and why it stays out (D-097) |
| [docs/aws.md](docs/aws.md) | AWS: what runs where, every resource, the money leaks and what stops them, the cost a month (step 7.1) |
| [docs/data_audit.md](docs/data_audit.md) | Data sources, terms of use, when each value is known, quality checks and market regimes |
| [docs/decisions.md](docs/decisions.md) | Every design decision and why |
| [docs/errors.md](docs/errors.md) | Every error found and how it was resolved |
| [docs/tests.md](docs/tests.md) | Test catalogue |
| [analysis/f0/](analysis/f0/) | Exploration with real prices backing the first decisions; the data audit scripts and notebook are in `analysis/f0/audit/` |

## Getting started

You need [uv](https://docs.astral.sh/uv/) and `make`; uv installs Python 3.14 by itself.

```
make install   # environment from uv.lock (PyTorch CPU), git hooks, and .env from .env.example
make check     # lint (ruff, formatting, mypy, lock in sync), tests and both coverage floors (D-049)
make help      # every command
```

Data (needs `ESIOS_API_TOKEN` for ESIOS; the data stays in `data/`, outside git):

```
make backfill FROM=2014-01-01 TO=2026-12-06   # the whole history, about an hour the first time
make ingest DATE=2026-12-06                   # one day, every source (same code as the backfill)
make validate FROM=2014-01-01 TO=2026-12-06   # check a range against the rules (seconds)
make clean-data                               # clean table with knowledge times and data version
make inputs DATE=2026-12-07                   # what the 11:00 plan may use, as known at 11:00
make features FROM=2019-01-01 TO=2026-12-06   # feature table, both plans (step 2.4)
make exploration                              # run the step 2.5 notebook on DATA_DIR
make backtest RECIPE=naive_daily PERIOD=validation   # replay a recipe day by day (step 3.1)
make mlflow-ui                                       # compare the logged runs (step 3.2)
make compare RECIPE=lear_1092                        # better than the naive by more than noise? (step 3.3)
make combine NAME=combination_classics MEMBERS="lear_ensemble lightgbm_from_2023" PLAN=official  # mean of runs (step 3.4)
make calibrate RECIPE=combination_with_mlp PLAN=official   # honest ranges and 100 scenarios a day (step 3.5)
make model-check PLAN=official   # model tests by segment of the candidate (step 3.6)
make registry ARGS="status"      # champion, challenger and last moves of each plan (step 3.7)
make raw                                      # rebuild the tables from the downloaded files
```

With Docker: `make up` builds the image and checks the data store in a container, `make test-integration` runs the tests that need Docker, `make down` stops everything. Behind a TLS-inspecting proxy, pass its certificate to the build through `DOCKER_BUILD_FLAGS` (see the `Makefile`).

| Folder | Content |
|---|---|
| `src/electricity_battery/` | The package (system code) |
| `tests/` | Tests, catalogued in [docs/tests.md](docs/tests.md) |
| `config/` | Configuration, never secrets |
| `data/` | The data store (Parquet files), never committed |
| `docs/` | Decisions, errors, tests and the design documents |
| `infra/` | The recipe of AWS (Terraform) and the scripts that create, check and destroy it ([docs/aws.md](docs/aws.md)) |
| `analysis/` | The evidence behind the decisions, by phase, notebooks included: the [data audit](analysis/f0/audit/data_audit.ipynb) and the [exploration of prices](analysis/f2/exploration.ipynb). `analysis/f0/` is kept as it was run (outside lint and type checks) |

Tokens (ESIOS, ENTSO-E) go in `.env`, which git ignores, or in the secrets of the environment; never in the repository.

## Authorship

I am Juan Garrido García, and the design and the decisions of this project are mine; each decision is recorded with its alternatives in [docs/decisions.md](docs/decisions.md). The implementation was done with AI agents, which propose and write the code and documents for my review.

This is the second project of a pair. The first, [credit-risk-mlops](https://github.com/JuanGarridoGarcia/credit-risk-mlops), predicts credit risk and decides which loans to buy; its foundations (tooling, Docker, CI) were reused here after a line-by-line review ([D-017](docs/decisions.md#d-017)).

## Data

Sources chosen in [D-012](docs/decisions.md#d-012); terms checked on 4 December 2026 ([data audit](docs/data_audit.md#1-inventory-of-sources)).

| Source | What | Terms of use |
|---|---|---|
| OMIE (Operador del Mercado Ibérico de Energía) | Day-ahead prices, public daily files | [Legal notice](https://www.omie.es/es/aviso-legal): free use citing OMIE, content unaltered |
| REE (Red Eléctrica), ESIOS API | Day-ahead forecasts of demand, wind and solar, and a copy of the prices | [Legal notice](https://www.ree.es/es/aviso-legal): non-commercial and academic use citing REE and the date of the last update; no redistribution |
| MIBGAS | Iberian gas price, public yearly files | [Website](https://www.mibgas.es/): the disclaimer sheet of its yearly files says public and free information may be used freely if its original content is respected; cited as the source |
| ENTSO-E Transparency Platform | France: price, demand, generation and the capacity of the border with Spain ([D-076](docs/decisions.md#d-076)) | [Website](https://transparency.entsoe.eu/): ENTSO-E announced in 2019 that TSOs publish there under an open-data licence; cited as the source, no data in the repository |

Source: OMIE, REE (ESIOS), MIBGAS and ENTSO-E; every derived figure states the date of the data it uses. Data is not included in the repository: REE does not allow redistributing it, and the code downloads it again (test T-14).

## License

Code under the MIT license. Data from each source has its own terms of use.
