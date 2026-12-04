# Error log

Each error with its symptom, cause, fix and how to avoid it. Money-related errors go here too.

| No. | Error | Status |
|---|---|---|
| [E-001](#e-001-open-meteo-returns-429-from-the-cloud-machine) | Open-Meteo returns 429 from the cloud machine | Open |
| [E-002](#e-002-esios-returns-an-imperva-403-without-a-token) | ESIOS returns an Imperva 403 without a token | Worked around with retries; stays open for the daily flow |
| [E-003](#e-003-some-daily-omie-files-only-exist-as-version-2-or-3) | Some daily OMIE files only exist as version .2 or .3 | Fixed in the exploration; the F2 ingestion applies it |
| [E-004](#e-004-the-period-count-check-ignored-clock-changes) | The period-count check ignored clock changes | Fixed |
| [E-005](#e-005-the-esios-download-stopped-on-a-read-timeout) | The ESIOS download stopped on a read timeout | Fixed |

## E-001. Open-Meteo returns 429 from the cloud machine

- Date: 3 December 2026 (23:07 UTC).
- Symptom: `api.open-meteo.com` returns `429 Too Many Requests`, "Daily API request limit exceeded", with `X-RateLimit-Limit: 10000` and an 86,400 s window.
- Cause: Open-Meteo's free limit is per IP, and the cloud machine's outbound IP is shared with other users who use up the quota. `archive-api` and `historical-forecast-api` did respond.
- Fix: pending. Studied in the data audit (0.2) and in C-03 and C-15 (where the daily flow runs).
- How to avoid it: do not depend on `api.open-meteo.com` from shared IPs without retries and a fallback plan.

## E-002. ESIOS returns an Imperva 403 without a token

- Date: 3 December 2026 (23:07 UTC).
- Symptom: `https://api.esios.ree.es/` returns 200, but `/indicators/600` returns 403 with the Imperva (Incapsula) page, REE's anti-bot protection.
- Cause: to be confirmed. It may be the missing token or a block on data-centre IPs. No attempt was made to get around the protection.
- Update 4 Dec 2026 (15:20 UTC): REData (`apidatos.ree.es`), which needs no token and worked the day before, also returned the Imperva page for a next-day load forecast query, after a few spaced-out requests. This suggests REE's protection watches cloud IPs, not only missing tokens.
- Fix: pending. Repeat the test once `ESIOS_API_TOKEN` is in the environment; in 0.2, measure whether the block is permanent or burst-based, and whether it affects GitHub Actions.
- Update 4 Dec 2026 (19:23 to 20:15 UTC, step 0.2, with the token): without the token ESIOS now answers a plain JSON 403 ("Forbidden"), so the token was the main cause. With the token, about one attempt in three still gets the Imperva page (25 of 75 logged attempts), with 15 to 30 s between requests, so it is not only a burst limit. Retrying after 30, 60 and 90 s always worked in the end. The full catalogue `/indicators` without filters is blocked every time; a text search (`?text=D+1`) returned the whole catalogue (1,461 indicators). No attempt was made to get around the protection (no browser imitation, no cookie tricks).
- Fix for the audit: `analysis/f0/audit/esios_client.py` retries with growing waits and logs every attempt (time, indicator, status, whether it was the Imperva page).
- Still open: whether GitHub Actions or AWS IPs are blocked more or less often; measured when the daily flow is built (F2, F5).

## E-003. Some daily OMIE files only exist as version .2 or .3

- Date: 3 December 2026.
- Symptom: `marginalpdbc_20251030.1` and `marginalpdbc_20251127.1` return "Página no encontrada" (page not found).
- Cause: OMIE republishes some days with a higher version number and version .1 stops being available (30 Oct 2025 exists as .3; 27 Nov 2025 as .2).
- Fix: the exploratory download tries the following versions. The F2 ingestion must look for the highest available version and record which one it used.

## E-004. The period-count check ignored clock changes

- Date: 4 December 2026 (step 0.2).
- Symptom: the first run of `omie_quality.py` flagged all 18 clock-change days from 2018 to 2026 as having the wrong number of periods (for example 23 periods on 25 Mar 2018 where it expected 24).
- Cause: a bug in the check, not in the data. The expected number of hours was computed by subtracting two `datetime` objects with the same `ZoneInfo("Europe/Madrid")`; Python then subtracts wall-clock times and ignores the DST shift, so every day looked 24 hours long.
- Fix: convert both ends of the day to UTC before subtracting. After the fix, 0 days have an unexpected number of periods.
- How to avoid it: compute durations in UTC (the store will work in UTC inside, as planned in 4.3 of the guide). Candidate test for F2: the expected number of periods is 92, 96 and 100 on the three kinds of day after October 2025, and 23, 24 and 25 before.

## E-005. The ESIOS download stopped on a read timeout

- Date: 4 December 2026 (step 0.2).
- Symptom: the yearly download of indicator 600 stopped in 2025 with `TimeoutError: The read operation timed out`.
- Cause: a full year of indicator 600 includes several countries in 15-minute periods and is slow to serve; the client only caught `URLError`, and a read timeout raises `TimeoutError`, which is not a `URLError`.
- Fix: the client treats `TimeoutError` and `ConnectionError` like a block (wait and retry), and the price is requested for Spain only (`geo_ids[]=3`), which makes the answer much smaller.
- How to avoid it: in F2, request only the geography needed and catch network errors explicitly.
