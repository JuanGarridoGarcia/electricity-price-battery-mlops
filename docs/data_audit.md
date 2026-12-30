# Data audit (F0, step 0.2)

What each data source gives, since when, under which terms, when each value becomes known, and what is wrong or tricky in it. Written before building anything, so that phase F2 (data) and the backtest do not come across it later.

Status: complete. The publication calendar (section 4) was measured on Saturday 5, Sunday 6 and Monday 7 December 2026. Decisions taken in this step: [D-012](decisions.md#d-012) (sources), [D-013](decisions.md#d-013) (history window), [D-014](decisions.md#d-014) (cross-check and fallback) and [D-031](decisions.md#d-031) (decision time, which supersedes D-004).

Evidence: every figure comes from a script in [analysis/f0/audit/](../analysis/f0/audit/) and its `*_results.txt`. Raw data is not stored in the repository (see the terms of use below); the scripts download it again.

## Key findings

1. **The data is clean and complete.** OMIE prices from 2018 to today: 3,261 days, none missing, every day with the right number of periods, clock-change days included. REE's D+1 forecasts: one value per hour since 2019, no gaps. Gas: one daily price since 2015.
2. **OMIE and ESIOS give the same price to the cent** in all 109,299 periods since 2018, the 18 clock-change days included. ESIOS can cross-check OMIE every day and covers 2014 to 2017, which OMIE does not publish as daily files.
3. **The market changed in favour of a battery.** The mean daily spread (most expensive hour minus cheapest) was 17 to 29 €/MWh up to 2020 and 71 to 136 €/MWh since 2023. Negative prices started on 1 April 2024 and appeared on 121 days of 2026 so far: in those hours the battery is paid to charge.
4. **Solar drives the change.** Solar PV output in 2026 is about 50 % higher than in 2025, in REE's forecast and in the real production alike, so it is a change in the system, not a data error. It sinks midday prices and lifts evening ones.
5. **Regimes to flag:** gas crisis (2021 to 2022, up to 700 €/MWh), Iberian exception (15 Jun 2022 to 31 Dec 2023), first negative prices (April 2024), blackout (28 Apr 2025), 15-minute market (1 Oct 2025), solar jump (2026).
6. **What is known at decision time is the delicate part.** REE's D+1 forecasts are stamped 10:50 every day (4 to 7 December, weekend and weekday alike) and can be read by 11:00, after the 10:00 decision time of D-004. So the decision time was reviewed: D-031 computes a fallback plan at 10:00 without them and the official plan from 11:00 with them. REE's rolling forecasts are rewritten every hour and their history keeps only the last version, so using them from ESIOS's history would be temporal leakage. The gas price traded the day before is available at 10:00.
7. **Traps found:** some OMIE days only exist as a corrected version (.2 or .3) and 4 July 2018 comes twice; ESIOS without a geography filter returned no Spanish prices for 2020; ESIOS serves 2025 hours before October as four identical quarter-hours, which looks like 15-minute prices that did not exist yet. Each one is covered by an approved test (T-01 to T-14).
8. **Terms and access.** REE does not allow redistributing its data, so no raw data goes into this public repository. ESIOS's anti-bot layer rejects about one request in three from the cloud; retries always got through.

## 1. Inventory of sources

| Source | What is used | Format and access | History checked | Terms of use (checked 4 Dec 2026) | Limits |
|---|---|---|---|---|---|
| OMIE | Day-ahead marginal price for Spain and Portugal (`marginalpdbc`) | One text file per day (`;` separated), public download, no key. Yearly zip files only for 2018 to 2022 | 1 Jan 2018 to today, no missing day. Earlier years are not published under this name | [Legal notice](https://www.omie.es/es/aviso-legal): public information may be used freely, keeping its original content and citing OMIE as the source. Information purposes only | None published. The project sends about 1 request per second |
| ESIOS (REE) | Day-ahead price (indicator 600, copy of OMIE), D+1 forecasts of demand (1775), wind (1777), solar PV (1779), wind + PV (10358). Real generation for checks (1295 PV) | JSON REST API, personal token (`ESIOS_API_TOKEN`) | Price from 2014; D+1 forecasts from 1 Jan 2019, hourly, no gaps | [REE legal notice](https://www.ree.es/es/aviso-legal) (ESIOS links to it): copies for personal use and academic or informative material with no commercial purpose are allowed if REE is cited as the source, the meaning of the data is not altered and the date of the last update is given. Any other reproduction, extraction or redistribution needs written permission | No published quota, but an anti-bot layer (Imperva) rejects about one request in three from the cloud machine (E-002) |
| MIBGAS | Daily Iberian gas price, product `GDAES_D+1` (delivery next day, Spanish virtual point PVB) | Yearly files: CSV from 2021, Excel (xlsx) from 2015 | CSV 2021 to today: one D+1 price per trading day. Excel files back to 2015 listed, not yet parsed | The website's legal notice only covers its mobile app: information purposes, cite the source when used in its original format. No general reuse licence found | None published |
| ENTSO-E Transparency | France: day-ahead price, load and renewable forecasts; cross-border capacities | XML REST API, personal token (in the environment since 7 Dec 2026; the token goes in the URL, so it is struck out of every stored URL and log, T-258) | Checked 7 Dec 2026: answers in 3 to 90 s; a few minutes of gateway timeouts on 8 Dec (E-068) | ENTSO-E announced in February 2019 that TSOs release their data on the platform under an open-data licence, with no permission needed for reuse; the text of the current terms could not be read from the project's environment (its site is blocked there): to check by hand. No data enters the repository and the source is cited | From January 2015 (offshore wind from June 2023) |
| Open-Meteo | Not used (D-012) | | | [Terms](https://open-meteo.com/en/terms): non-commercial only, CC BY 4.0 | 10,000 calls a day, 5,000 an hour, 600 a minute, 300,000 a month, per IP |
| CO2 (EUA) | Not used (D-012) | | | No free source with a daily history and a clear licence was found; EEX sells it from 60 € a month | |

**Consequence of the terms for this repository.** The repository is public. REE does not allow redistributing its data and OMIE asks to keep it unaltered, so raw and cleaned data stay out of git (local cache or private storage). The repository holds the code that downloads them, and only derived results (metrics, aggregates, charts) with the source and the date cited, for example "Source: REE (ESIOS) and OMIE, data as of 4 Dec 2026".

## 2. Variables and when they are known

On day D two plans are computed for the 96 quarter-hours of D+1 ([D-031](decisions.md#d-031), which supersedes D-004): a fallback plan at 10:00 Madrid and the official plan from 11:00. A variable can only be used by a plan if it is known before that plan's run starts, and the backtest must use the value as it was known at that time, not a later revision. The column below gives the 10:00 answer; the only input that changes at 11:00 is REE's D+1 forecasts.

| Variable | Source | Resolution | Known at 10:00 on D? | Notes |
|---|---|---|---|---|
| Day-ahead prices of D and earlier days | OMIE (and ESIOS 600) | 15 min since 1 Oct 2025, hourly before | Yes. The auction for D closes at 12:00 on D-1; ESIOS had the prices between 13:00 and 14:00 on D-1 and OMIE's file between 14:00 and 15:00 (section 4) | Never revised in the data checked |
| D+1 demand, wind, PV forecasts (1775, 1777, 1779, 10358) | ESIOS | Hourly (still hourly after the move to 15 min) | **No** at 10:00. Stamped 10:50 and readable by 11:00 on the three days measured, so the 11:00 official plan uses them (D-031) | Fixed: one value per hour of D+1, not rewritten later. Directly affects D-004 (section 4) |
| Rolling forecasts of demand (460), wind (541), PV (542) | ESIOS | 15 min | Partly: they exist before 10:00, but REE rewrites them all day | **Leakage risk.** Their history holds only the last version, not the one known at 10:00. Usable only if the project archives them from now on |
| Gas price, delivery D (traded on D-1) | MIBGAS | Daily | Yes (in the file since the evening of D-1) | Gas traded on D only gets its price in the evening of D; its row appears empty at 09:33 (test T-09) |
| France prices and forecasts | ENTSO-E | Hourly or 15 min | Prices of D: yes. Capacity of the border for D+1: yes. Demand forecast for D+1: only the project's own morning download (D-077). Wind, solar, generation and price of D+1: no (out after 13:00) | Section 4, France; D-076 |
| Calendar (hour, weekday, month, national holidays, clock changes) | Code | | Yes | Holiday list from an official calendar, to choose in F2 |
| Real generation and demand of D | ESIOS (1295, 551, 1293...) | 5 to 15 min | Only until about 10:00 on D | Optional; possibly useful for the first hours |

## 3. Quality checks

### OMIE day-ahead prices, 2018 to 5 Dec 2026 (`omie_quality.py`)

- 3,261 days present, none missing.
- Periods per day are always as expected: 24 (23 on the March clock change, 25 in October) until 30 Sep 2025; 96 (92 and 100) from 1 Oct 2025. The October 2025 clock change was already a 100-period day.
- Versions: 3,256 days exist only as version `.1`; 5 days only as `.2` or `.3` (E-003). The 2018 yearly zip contains both `.1` and `.2` for 4 July 2018: the ingestion keeps the highest version.
- Range: minimum −15 €/MWh (2025), maximum 700 €/MWh (2022). First negative price on 1 April 2024.
- Spain and Portugal differ in 2.6 % to 11.2 % of periods depending on the year (see below): the price columns are not interchangeable.

### OMIE versus ESIOS (`regimes_and_consistency.py`)

ESIOS indicator 600 (geo "España") equals OMIE's Spanish price in all 109,299 periods from 2018 to today (largest difference 0.00 €/MWh). So ESIOS can be used as a cross-check in the daily validation (step 2.2) and as the source for 2014 to 2017, which OMIE does not publish as daily files. Note: requesting a full year of indicator 600 without filtering returned no Spanish values for 2020; filtering with `geo_ids[]=3` fixes it, and the ingestion must always filter by geography.

**Clock changes.** The 18 clock-change days from 2018 to 2026 (651 periods) also match to the cent, including the October hour that happens twice (02:00 local time at +02:00 and again at +01:00). The comparison works because both series are put on UTC before joining: in UTC there are no repeated or missing hours. Joining on Madrid local time would have mixed up those hours.

**Repeated quarter-hours.** When the request for 2025 covers the move to 15-minute periods, ESIOS returns January to September 2025 in quarter-hours too, but each hourly price is just repeated four times (6,551 hours checked, all four values identical). They are not real 15-minute prices. The ingestion keeps the native resolution of each period: hourly before 1 Oct 2025 (T-01 counts the periods per day).

**Spain and Portugal.** Both countries share one market (MIBEL) but split when the interconnection is full. Share of periods with different prices: 5.2 % (2018), 5.2 % (2019), 4.1 % (2020), 2.6 % (2021), 2.9 % (2022), 5.3 % (2023), 6.2 % (2024), 7.7 % (2025), 11.2 % (2026). The project uses the Spanish price.

**Use of the cross-check** ([D-014](decisions.md#d-014)). OMIE stays the official price used to settle euros. ESIOS is compared with it every day (a difference is a warning, T-03) and is the fallback when OMIE's file is missing, recording which source was used.

### ESIOS D+1 forecasts, 2019 to 5 Dec 2026 (`esios_quality.py`)

- 1775, 1777 and 1779: one value per hour, no duplicates, no gaps of more than one hour.
- Solar: the PV forecast for 2026 is about 50 % higher than for 2025 from February 2026 onwards. The real PV generation (1295) jumps in the same way, and the monthly ratio forecast / real stays between 0.91 and 1.17 in every month of 2024 to 2026 (`pv_forecast_vs_actual.py`). So it is a real change in the system, not a change in how REE forecasts.

### ESIOS access (E-002)

With the token, every request eventually succeeds, but about one attempt in three gets the Imperva anti-bot page instead of data (25 of 75 logged attempts on 4 Dec, with 15 to 30 s between requests). Retrying after 30, 60 and 90 s always worked. The catalogue endpoint `/indicators` without filters is blocked every time. The daily flow must retry with growing waits and must not depend on a single request.

## 4. Publication calendar

Measured with `publication_probe.py`, which on a given morning records, for each source, whether the values for D+1 are already there, the source's own update stamp, and a hash of the values (a changed hash means a revision). The full log holds REE values, so it stays out of the repository (terms of use, test T-14); this section summarises it.

Probes on Saturday 5 December 2026 (08:30 to 15:00 Madrid), Sunday 6 December (10:00 and 10:55) and Monday 7 December, a weekday (09:30 to 11:30, plus a check at 10:59). D is the day of the probe; the values are for D+1.

| Source | At 10:00 on D | First seen | Revised after? | Source stamp |
|---|---|---|---|---|
| ESIOS D+1 forecasts 1775 (demand), 1777 (wind), 1779 (PV), 10358 (wind + PV) | **Not published** on any of the three days | 10358 at 10:55 on all three days; the other three were not readable yet at 10:55 and were complete at 11:04 on Saturday and at 10:59 on Monday | No: the hashes did not change in any later probe | 10:50:20 (Sat), 10:50:21 (Sun), 10:50:20 (Mon); 10:50:28 on Fri 4 Dec |
| ESIOS rolling forecasts 460, 541, 542 | Present (since before 08:30) | Before 08:30 | **Yes, every hour** (new hash in almost every probe) | About 20 and 40 minutes past each hour |
| MIBGAS gas, delivery D (traded on D-1) | Present on the three days | Evening of D-1 (file issued at 18:53 and 23:10 on 4 Dec, 23:04 on 6 Dec) | No | The file is issued again at 09:33 or 09:34 every morning |
| MIBGAS gas, traded on D | Not available | A row with an empty price appears at 09:33 on D; the price comes in the evening | | |
| ESIOS 600 prices of D+1 | Not available (the auction closes at 12:00) | Between 13:00 and 14:00 (Sat) | No | 13:58 (Sat); a second stamp, 14:36, with the same values |
| OMIE prices of D+1 (`marginalpdbc` file) | Not available | Between 14:00 and 15:00 (Sat), version .1 | No change seen | |

**Decision.** With the decision at 10:00, REE's D+1 forecasts for the day being planned could not be used, and they are the variables that explain the price best. D-004 planned exactly this check ("if an important REE forecast is published between 10:00 and 11:00, the time is reviewed once before F2"). After the three days, I chose [D-031](decisions.md#d-031): a fallback plan at 10:00 without those forecasts, and the official plan from 11:00 with them, retrying every 5 minutes until 11:30 and falling back to the 10:00 plan if they are still missing. In the backtest they count as known at 11:00 on D.

**Margins** (time between a source's typical publication and the run that uses it): REE's D+1 forecasts, about 10 minutes before the 11:00 official run, with retries until 11:30; MIBGAS gas of D-1, about 11 hours before the 10:00 run (and refreshed at 09:33); OMIE and ESIOS prices of D, about 20 hours (published between 13:00 and 15:00 on D-1).

### France (ENTSO-E), 7 to 14 December 2026

Measured with `analysis/f2/france_publication/entsoe_probe.py`: every series asked for D, D+1 and D+2 every few minutes around the expected hours, on four weekdays and a weekend; the coverage of the day and a hash of the values (a new hash is a revision). The log holds the data, so it stays out of the repository. Times in Madrid, for delivery day X.

| Series (ENTSO-E document) | Regulation 543/2013 deadline | First seen | Revised after? | Known at (D-076) |
|---|---|---|---|---|
| Forecast capacity of the border, both ways (A61) | before the auction | between 18:00 on X - 2 and 07:00 on X - 1 | No | 08:00 on X - 1 |
| Demand forecast for X (A65, A01), first version | 10:00 on X - 1 | between 18:00 on X - 2 and 07:00 on X - 1 | **Yes**: at 11:00 on X - 1 every day (10:58 to 11:03) and again in the afternoon on most days; the final version differed from the one known at 11:00 by up to 4.2 % | Only from the project's own download (D-077) |
| Offered capacity of the border (A31) | 11:00 on X - 1 | 10:20 to 10:55 on X - 1 (Sunday 10:23) | No | 11:00 on X - 1, retried until 11:30 (D-031); the forecast capacity if late (T-266) |
| French day-ahead price (A44) | about 13:00 on X - 1 | 12:30 to 16:45 on X - 1 | No | 18:00 on X - 1 |
| Wind and solar forecasts (A69) | 18:00 on X - 1 | 13:15 to 17:40 on X - 1 | No | 18:30 on X - 1 |
| Generation forecast (A71) | 18:00 on X - 1 | 16:37 to 18:00 on X - 1 | No | 18:30 on X - 1 |
| Realised demand and generation (A65 and A75, A16) | 1 h after each period | about 25 minutes to an hour after each quarter-hour | No revision of a past day seen | 2 h after the start of each quarter-hour |

Weekends behaved as weekdays. ENTSO-E keeps only the last version of a value and gives no publication time per value (its `createdDateTime` is the time of the answer): hours can only be measured. Incidents: a gateway outage of a few minutes (E-068) and a probe that did not run (E-069).

## 5. Market regimes

Yearly summary of the Spanish day-ahead price (ESIOS 600, quarter-hours averaged to hours). The daily spread is the most expensive hour minus the cheapest one, which is what a battery lives on.

| Year | Mean price (€/MWh) | Mean daily spread | Spread, 90th percentile | Days with a price below 0 |
|---|---|---|---|---|
| 2014 | 42.1 | 28.9 | 49.4 | 0 |
| 2015 | 50.3 | 25.0 | 37.9 | 0 |
| 2016 | 39.7 | 19.2 | 30.2 | 0 |
| 2017 | 52.2 | 19.5 | 32.3 | 0 |
| 2018 | 57.3 | 18.4 | 28.8 | 0 |
| 2019 | 47.7 | 16.9 | 26.4 | 0 |
| 2020 | 34.0 | 16.9 | 26.0 | 0 |
| 2021 | 111.9 | 49.6 | 91.0 | 0 |
| 2022 | 167.5 | 94.4 | 148.7 | 0 |
| 2023 | 87.1 | 73.3 | 119.5 | 0 |
| 2024 | 63.0 | 71.3 | 117.1 | 46 |
| 2025 | 65.3 | 98.4 | 142.6 | 89 |
| 2026 (to 5 Dec) | 93.1 | 135.5 | 220.4 | 121 |

Breaks to mark in the data:

| Date | Change | Effect on the project |
|---|---|---|
| 2021 to 2022 | Gas crisis | Prices of 100 to 700 €/MWh; spreads triple |
| 15 Jun 2022 to 31 Dec 2023 | Iberian exception (cap on the gas price used by power plants) | OMIE prices are lower than they would have been without the cap; flag these days |
| 1 Apr 2024 | First negative prices | Price floor below zero; the battery can be paid to charge |
| 28 Apr 2025 | Iberian blackout | Atypical day; evaluate apart |
| 1 Oct 2025 | Day-ahead market in 15-minute periods | 96 periods per day; hourly history before |
| Feb 2026 | Solar PV about 50 % higher than in 2025 | Deeper midday price dips; spreads keep growing |
| Every March and October | Clock changes | 23 or 25 hours (92 or 100 quarter-hours) |

Up to 2020 the day was almost flat for a battery (spread under 20 €/MWh). Since 2023 the spread has been four to seven times larger. This is why D-013 keeps all the history and chooses the training window on a validation period, not by eye.

## 6. Risks found

| Risk | Where | Mitigation |
|---|---|---|
| Using a forecast revised after 10:00 | ESIOS rolling forecasts (460, 541, 542) | Use only the fixed D+1 indicators, or archive the rolling ones from day one |
| D+1 forecasts published after 10:00 | ESIOS 1775 to 10358 | Confirmed on three days, weekday included (stamped 10:50). D-031: official plan from 11:00 with retries until 11:30 and a 10:00 fallback plan |
| Imperva blocks | ESIOS | Retries with growing waits; log every attempt; alert if all attempts fail |
| File versions | OMIE | Read the directory listing or try versions .1 to .5; keep the highest; record which |
| Wrong geography | ESIOS 600 returns several countries | Always filter by `geo_ids[]=3` (Spain) |
| Fake quarter-hours | ESIOS returns hourly 2025 prices as four equal quarter-hours | Keep each period's native resolution; T-01 counts periods per day |
| Local-time joins | Clock-change days repeat or skip an hour | Store and join in UTC (T-12) |
| Redistribution | REE terms | No raw data in git |
| Missing source on the day | Any | Decided in step 2.2 (validation): fallback or no plan |
| A forecast revised after 11:00 whose history shows the last version | ENTSO-E's French demand forecast for D+1 | D-077: known only from the project's own download; the morning run keeps the early version |
| The token in the URL | ENTSO-E | The stored URL is built without it and every message strikes it out (T-258) |
