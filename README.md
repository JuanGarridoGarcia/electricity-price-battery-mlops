# electricity-price-battery-mlops

Forecast the Spanish day-ahead electricity price and decide with a battery, measuring the result in euros.

Every day, before the day-ahead auction, the system forecasts the 96 fifteen-minute prices of the next day with their uncertainty and, with that forecast, decides when a battery charges and discharges. Value is not measured by forecast error but by the euros the battery earns against simple strategies and against the maximum possible with perfect foresight.

```
 public data  --->  forecast of tomorrow's       --->  battery plan  --->  euros with the
 (before            96 prices, with uncertainty        for tomorrow        actual prices
  10:00)
```

## Status

Work in progress. Phase F0 (framing): problem, metrics and reference battery defined (steps 0.1 and 0.3); data audit (step 0.2) pending.

| Document | Content |
|---|---|
| [docs/problem.md](docs/problem.md) | The problem, assumptions, metrics and baselines |
| [docs/battery.md](docs/battery.md) | The reference battery, how euros are computed and cases calculated by hand |
| [docs/decisions.md](docs/decisions.md) | Every design decision and why |
| [docs/errors.md](docs/errors.md) | Every error found and how it was resolved |
| [docs/tests.md](docs/tests.md) | Test catalogue |
| [analysis/f0/](analysis/f0/) | Exploration with real prices backing the first decisions |

## Authorship

Design and decisions by Juan Garrido García. Implementation done with AI agents.

## Data

Day-ahead prices: OMIE (Operador del Mercado Ibérico de Energía), public files. Data is not included in the repository.

## License

Code under the MIT license. Data from each source has its own terms of use.
