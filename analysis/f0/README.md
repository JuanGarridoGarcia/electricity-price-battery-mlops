# Phase F0 exploration

Scripts backing decisions D-003, D-005 and D-006 with real OMIE day-ahead prices (Spanish zone, 15-minute periods since 1 October 2025). This is exploration, not part of the system. The project code, with its tests and quality checks, starts in phase F1.

Data source: OMIE, public `marginalpdbc` files (day-ahead marginal price). Data is not committed to the repository.

| Script | Purpose | Saved result |
|---|---|---|
| `download_omie.py` | Downloads the daily files for a date range; tries versions .1 to .5 because OMIE republishes some days (E-003) | |
| `c02_analysis.py` | Intra-hour price movement and perfect-foresight euros deciding per quarter-hour or per hour (D-003) | `c02_results.txt` |
| `c09_example.py` | Forecast error versus euros for three naive forecasts (D-005) | `c09_results.txt` |
| `assumptions_example.py` | Effect of the degradation cost and a 7 % tax on euros; check of D-003 with degradation (D-006) | `assumptions_results.txt` |

Example battery in all calculations: 1 MW, 2 MWh, 88 % round-trip efficiency, 50 % state of charge at the start and end of each day. The reference battery is decided in step 0.3.

## How to reproduce

With Python 3.12 or later, `numpy`, `pandas` and `scipy`:

```
python download_omie.py /tmp/omie 2025-10-01 2026-12-04
python c02_analysis.py /tmp/omie
python c09_example.py /tmp/omie
python assumptions_example.py /tmp/omie
```

The download takes about 10 minutes (one request every half second). Checked on 4 December 2026: a download from scratch reproduces the three result files exactly.
