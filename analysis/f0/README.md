# Phase F0 exploration

Scripts backing decisions D-003 to D-011 with real OMIE day-ahead prices (Spanish zone, 15-minute periods since 1 October 2025). This is exploration, not part of the system. The project code, with its tests and quality checks, starts in phase F1.

Data source: OMIE, public `marginalpdbc` files (day-ahead marginal price). Data is not committed to the repository.

| Script | Purpose | Saved result |
|---|---|---|
| `download_omie.py` | Downloads the daily files for a date range; tries versions .1 to .5 because OMIE republishes some days (E-003) | |
| `c02_analysis.py` | Intra-hour price movement and perfect-foresight euros deciding per quarter-hour or per hour (D-003) | `c02_results.txt` |
| `c09_example.py` | Forecast error versus euros for three naive forecasts (D-005) | `c09_results.txt` |
| `assumptions_example.py` | Effect of the degradation cost and a 7 % tax on euros; check of D-003 with degradation (D-006) | `assumptions_results.txt` |
| `size_example.py` | Battery duration: 1, 2 and 4 hours (D-008) | `size_results.txt` |
| `deg_example.py` | Degradation cost from 5 to 25 €/MWh, 2-hour battery (D-009); run with `DEG=<value>` | `degradation_results.txt` |
| `soc_example.py` | State of charge at midnight: 0 %, 25 %, 50 %, 75 %, 100 % and chained days (D-010) | `soc_results.txt` |
| `cycles_battery_side.py` | Daily cycle cap, cycles counted on the battery side (D-011) | `cycles_results.txt` |
| `cases.py` | The hand-calculated cases of docs/battery.md, solved with the optimiser | `cases_results.txt` |
| `reference_battery_check.py` | D-003 and D-005 re-checked with the final reference battery | `reference_battery_results.txt` |

The first scripts (D-003 to D-006) use a provisional example battery: 1 MW, 2 MWh, 88 % round-trip efficiency, 50 % state of charge at the start and end of each day, no degradation unless stated. The step 0.3 scripts move towards the reference battery of [docs/battery.md](../../docs/battery.md), and `reference_battery_check.py` uses it in full.

## How to reproduce

With Python 3.12 or later, `numpy`, `pandas` and `scipy`:

```
python download_omie.py /tmp/omie 2025-10-01 2026-12-04
python c02_analysis.py /tmp/omie
python c09_example.py /tmp/omie
python assumptions_example.py /tmp/omie
python size_example.py /tmp/omie
for d in 5 10 15 20 25; do DEG=$d python deg_example.py /tmp/omie; done
python soc_example.py /tmp/omie
python cycles_battery_side.py /tmp/omie
python cases.py
python reference_battery_check.py /tmp/omie
```

The download takes about 10 minutes (one request every half second). Checked on 4 December 2026: a download from scratch reproduces the first three result files exactly; the later ones were produced from the same downloaded files.
