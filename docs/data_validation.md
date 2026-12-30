# Data validation

Step 2.2 of the playbook. The rules that check the data after every load: a **critical** rule stops the daily load for that day, and in a backfill puts the series and day in quarantine; a **warning** goes to the report and the flow goes on (D-029). Rules are written with pandera (D-028) in `src/electricity_battery/quality/rules.py`; this table and the code hold the same fields (test T-62).

How it runs:

- `make validate FROM=... TO=...` (or `electricity-battery validate`) checks a range; `make ingest` and `make backfill` validate what they loaded.
- The daily load (`ingest`) ends with exit code 1 and one line per critical finding, for example `CRITICAL R-01 omie_prices/omie_price 2026-03-10: 95 periods, expected 96`.
- A backfill never stops: each critical finding tied to a day goes to `data/quality/quarantine.parquet` (series, table, day, rule), which the clean tables of step 2.3 leave out. The unit is the series and day: a bad gas day does not set aside the electricity of that day. Validating a range again replaces its quarantine rows, so a day loaded again correctly leaves the quarantine.
- Every run writes `data/quality/reports/validation_<UTC time>.json`: the range, the counts and every finding (rule, level, series, day, rows that failed and the first of them).
- Each rule checks what the data says now: OMIE's highest file version of each day, ESIOS's latest download, and for gas the Excel workbook of a closed year over the CSV (D-030), then the latest download.

What to do when data is missing at decision time: for REE's D+1 forecasts, D-031 (which reviewed the decision time of D-004) falls back to the 10:00 plan; other missing inputs follow the chain of prepared plans of the daily flow (D-074).

## Rules

| ID | Rule | Level | Applies to | Threshold | Why |
|---|---|---|---|---|---|
| R-01 | Periods per day | Critical | OMIE price, ESIOS price (600) | 24, 23 or 25 hours before 1 Oct 2025; 96, 92 or 100 quarter-hours from then on, from the tz database | One period too many or too few shifts the daily profile, and the battery charges at the wrong time |
| R-02 | Periods per day | Critical | REE D+1 forecasts (1775, 1777, 1779, 10358) | 24, 23 or 25 hours (the forecasts stay hourly) | Same as R-01 |
| R-03 | One gas price per delivery day | Critical | MIBGAS gas | 1 day-ahead row per delivery day in each file | Two prices for one day means a file was misread |
| R-04 | Time grid | Critical | OMIE price, ESIOS price and forecasts | every period starts inside its Madrid day, on a multiple of its length, and has the length of the market that day (forecasts: 60 min) | A time zone shift passes R-01 but moves every price by an hour |
| R-05 | No duplicates | Critical | all raw tables | no fact twice in a raw table (same identity columns) | A doubled period weighs twice in the model and in the euros; the tables already remove duplicates, so this guards against a change in a reader |
| R-06 | No missing values | Critical | electricity prices (Spain, Portugal) and forecasts | 0 empty values | A gap filled with 0 by mistake is a false price |
| R-07 | Official price limits | Critical | electricity prices (Spain, Portugal) | inside the harmonised limits of that day (quality/limits.py): -500 to +3,000 EUR/MWh, +4,000 from 11 May 2022, -600 from 29 May 2026 | A price outside them cannot exist: it is a reading or unit error |
| R-08 | Usual price range | Warning | electricity prices (Spain, Portugal) | -15 to 700 EUR/MWh (the range seen 2014 to 2026) | Possible, but worth a look before trusting it |
| R-09 | Possible forecast values | Critical | REE D+1 forecasts | 0 to 100,000 MW | A negative value, or one in kW instead of MW, is a unit or reading error |
| R-10 | Usual forecast values | Warning | REE D+1 forecasts | demand 12 to 50 GW; wind up to 30 GW; PV up to 45 GW; wind + PV up to 75 GW | Catches a partial unit change, or a real record worth knowing about |
| R-11 | No sun at night | Warning | REE D+1 solar PV forecast (1779) | at most 100 MW between 0:00 and 4:00 in Madrid | Solar power at night means the hours are shifted |
| R-12 | Wind + PV is their sum | Warning | REE D+1 wind + PV forecast (10358) | differs from wind (1777) + PV (1779) by at most 1 MW | REE publishes it as their exact sum; a difference means one of them is wrong |
| R-13 | OMIE equals ESIOS | Warning | ESIOS price (600) against OMIE | at most 0.01 EUR/MWh apart in every period present in both | OMIE is the official price (D-014); ESIOS is the witness |
| R-14 | Possible gas price | Critical | MIBGAS gas | 0 to 1,000 EUR/MWh | Outside it the price is a reading or unit error (highest ever: 240 EUR/MWh) |
| R-15 | Gas jump | Warning | MIBGAS gas | more than 30 % and more than 5 EUR/MWh from the day before | A session with few trades or real news: worth a look |
| R-16 | No missing day | Critical | every series, from its first day | 0 missing days | A missing day breaks no other rule |
| R-17 | OMIE revision | Warning | OMIE price | a new file version changes a price of a day already loaded | The euros of that day must be computed again |
| R-18 | Intact original files | Critical | landing files | every file matches the fingerprint on its card | The original bytes are the only truth (D-025); a damaged one cannot rebuild the tables |
| R-19 | Gas day without a price | Warning | MIBGAS gas | a delivery day without a day-ahead price | Happens on days with no trades (26 days, 2015 to 2019); the last price is carried (T-09) |
| R-20 | Periods per day (France) | Critical | every French series (ENTSO-E) | the day's length over the series' period length (15 or 60 min), clock changes included; a day of realised values counts from two hours after it ends | A short day leaves gaps; a long one shifts the daily profile |
| R-21 | Time grid (France) | Critical | every French series (ENTSO-E) | every period starts inside its Madrid day, on a multiple of its length | A time zone shift moves every value by an hour |
| R-22 | Official price limits (France) | Critical | French day-ahead price | inside the harmonised limits of that day, the same as Spain's (quality/limits.py) | Both markets clear in the same European auction: a price outside them is an error |
| R-23 | Possible capacity | Critical | capacity of the French border, both directions (offered and forecast) | 0 MW or more (0 is real: an outage or maintenance) | A negative capacity is a reading error |
| R-24 | Usual capacity | Warning | capacity of the French border, both directions (offered and forecast) | at most 6,000 MW | Above twice the largest seen: a unit change or a new line worth knowing about |
| R-25 | Possible French demand | Critical | French demand, forecast and realised | 10,000 to 130,000 MW | Outside it the value is a unit or reading error (record about 102,000 MW) |
| R-26 | Usual French demand | Warning | French demand, forecast and realised | 28,000 to 100,000 MW | Possible, but worth a look before trusting it |
| R-27 | Possible French generation | Critical | French wind, solar, nuclear and total generation, forecast and realised | 0 MW or more | Generation cannot be negative (consumption such as pumping is left out when read) |
| R-28 | No French sun at night | Warning | French solar, forecast and realised | at most 50 MW between 0:00 and 4:00 in Madrid | Solar power at night means the hours are shifted |

French series (ENTSO-E, D-076): rules R-20 to R-28 check them, and R-05 and R-16 cover them as well. Each French series is checked as `entsoe_<series>` (for example `entsoe_fr_price`), so a bad French day goes to the quarantine alone and never sets aside Spain's data (D-029); a failure of ENTSO-E never stops Spain's plans (D-012).

## What the full history gives

The backfill of 6 Dec 2026 (OMIE 2018 to 2026, ESIOS 2014 to 2026, MIBGAS December 2015 to 2026) validated in 2.5 s: **no critical finding** and 41 warnings.

- R-15, gas jump: 15 days (2 in 2016, 2 in January 2021, 1 in December 2021, 10 in the 2022 crisis). The 30 % and 5 EUR/MWh threshold was set on this history: 20 % would give about 60 warnings, 40 % only 4.
- R-19, gas day without a price: 26 days, all from December 2015 to July 2019 (the first weeks of the market and a few holidays).
- Never seen: OMIE and ESIOS differ (0 of 109,491 periods), wind + PV differs from their sum (0 of 69,552 hours), solar PV at night, a price outside -15 to 700 EUR/MWh, a missing day or a day with the wrong number of periods.
- Before D-030 the gas CSV had no price for 1 January to 1 February 2021 and a closing price of 40.00 EUR/MWh for 17 July 2023, where the workbook has 27.01 (E-015).

## Price limits

The official limits of the European day-ahead market, by delivery day (`quality/limits.py`):

| From delivery day | Minimum (EUR/MWh) | Maximum (EUR/MWh) | Source |
|---|---|---|---|
| 1 Jan 2014 | -500 | +3,000 | SDAC harmonised limits before May 2022 |
| 11 May 2022 | -500 | +4,000 | Maximum raised from trading day 10 May 2022 ([EPEX SPOT](https://www.epexspot.com/en/news/harmonised-maximum-clearing-price-sdac-be-set-4000-eurmwh-10th-may-2022)); the step to +5,000 announced for September 2022 was suspended ([BSP SouthPool](https://bsp-southpool.com/2022/09/13/no-changes-harmonised-maximum-clearing-price-sdac-delivery-day-21st-september)) |
| 29 May 2026 | -600 | +4,000 | Minimum lowered from trading day 28 May 2026 ([NEMO Committee](https://www.nemo-committee.eu/assets/files/harmonised-minimum-clearing-price-for-sdac-to-be-set-to-600-eur-per-mwh-starting-from-the-28th-may-2026-(trading-date).pdf)) |

The Iberian market used narrower limits in its early years (0 and 180.30 EUR/MWh); they are not checked, so for those years the bound is looser than the market's own.
