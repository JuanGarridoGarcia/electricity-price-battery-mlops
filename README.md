# electricity-price-battery-mlops

[![CI](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml)

Forecast the Spanish day-ahead electricity price and decide with a battery, measuring the result in euros.

Every day, before the day-ahead auction, the system forecasts the 96 fifteen-minute prices of the next day with their uncertainty and, with that forecast, decides when a battery charges and discharges. Value is not measured by forecast error but by the euros the battery earns against simple strategies and against the maximum possible with perfect foresight.

```
 public data  --->  forecast of tomorrow's       --->  battery plan  --->  euros with the
 (before            96 prices, with uncertainty        for tomorrow        actual prices
  10:00)
```

## Status

Work in progress. Phase F0 (framing) is done: problem, metrics, data audit and reference battery. Phase F1 (foundations): repository and code quality (step 1.1) and Docker (step 1.2) done; CI (step 1.3) in review.

| Document | Content |
|---|---|
| [docs/problem.md](docs/problem.md) | The problem, assumptions, metrics and baselines |
| [docs/battery.md](docs/battery.md) | The reference battery, how euros are computed and cases calculated by hand |
| [docs/data_audit.md](docs/data_audit.md) | Data sources, terms of use, when each value is known, quality checks and market regimes |
| [docs/decisions.md](docs/decisions.md) | Every design decision and why |
| [docs/errors.md](docs/errors.md) | Every error found and how it was resolved |
| [docs/tests.md](docs/tests.md) | Test catalogue |
| [analysis/f0/](analysis/f0/) | Exploration with real prices backing the first decisions; the data audit scripts and notebook are in `analysis/f0/audit/` |

## Getting started

You need [uv](https://docs.astral.sh/uv/) and `make`; uv installs Python 3.14 by itself.

```
make install   # environment from uv.lock (PyTorch CPU), git hooks, and .env from .env.example
make check     # lint (ruff, formatting, mypy, lock in sync) and tests
make help      # every command
```

With Docker: `make up` builds the image and checks the data store in a container, `make test-integration` runs the tests that need Docker, `make down` stops everything. Behind a TLS-inspecting proxy, pass its certificate to the build through `DOCKER_BUILD_FLAGS` (see the `Makefile`).

| Folder | Content |
|---|---|
| `src/electricity_battery/` | The package (system code) |
| `tests/` | Tests, catalogued in [docs/tests.md](docs/tests.md) |
| `config/` | Configuration, never secrets |
| `data/` | The data store (Parquet files), never committed |
| `notebooks/` | Exploration; useful code moves to `src/` with tests |
| `docs/` | Decisions, errors, tests and the design documents |
| `analysis/f0/` | Phase F0 evidence, kept as it was run (outside lint and type checks) |

Tokens (ESIOS, ENTSO-E) go in `.env`, which git ignores, or in the secrets of the environment; never in the repository.

## Authorship

Design and decisions by Juan Garrido García. Implementation done with AI agents.

## Data

- Day-ahead prices: OMIE (Operador del Mercado Ibérico de Energía), public files.
- Day-ahead forecasts of demand, wind and solar, and a copy of the prices: REE (Red Eléctrica), ESIOS API.
- Iberian gas price: MIBGAS, public files.
- France and interconnections: ENTSO-E Transparency Platform (planned).

Source: OMIE, REE (ESIOS) and MIBGAS; every derived figure states the date of the data it uses. Data is not included in the repository: REE does not allow redistributing it, and the code downloads it again.

## License

Code under the MIT license. Data from each source has its own terms of use.
