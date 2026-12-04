# Data audit scripts (F0, step 0.2)

Evidence for [docs/data_audit.md](../../../docs/data_audit.md). Raw data is not committed (REE and OMIE terms, see the audit); the scripts download it into a local cache.

| Order | Script | What it does | Results |
|---|---|---|---|
| 1 | `../download_omie.py CACHE/omie 2018-01-01 2026-12-05` | OMIE daily price files (tries versions .1 to .5, E-003) | files in the cache |
| 2 | `download_esios_history.py CACHE/esios` | ESIOS price 2014+, D+1 forecasts 2019+, real PV (needs `ESIOS_API_TOKEN`) | files in the cache |
| 3 | `omie_quality.py CACHE/omie CACHE/omie_prices.csv` | Days, periods per day, versions, ranges, Spain vs Portugal | `omie_quality_results.txt` |
| 4 | `esios_quality.py CACHE/esios` | Coverage and gaps of the ESIOS series | `esios_quality_results.txt` |
| 5 | `regimes_and_consistency.py CACHE/omie_prices.csv CACHE/esios` | OMIE equals ESIOS; yearly price, spread, negative days | `regimes_results.txt` |
| 6 | `pv_forecast_vs_actual.py CACHE/esios` | Is the 2026 solar jump real or a forecast change? | `pv_forecast_vs_actual_results.txt` |
| 7 | `publication_probe.py OUT` | Run several times in a morning: when D+1 data appears and whether it is revised | `publication_log.csv` (copied here when the step closes) |

`esios_client.py` is the shared, polite ESIOS client: token from the environment (never printed), retries with growing waits, and a CSV log of every attempt (E-002). `data_audit.ipynb` runs steps 3 to 6 on the cache and shows the outputs and charts in one place.
