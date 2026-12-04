# Error log

Each error with its symptom, cause, fix and how to avoid it. Money-related errors go here too.

| No. | Error | Status |
|---|---|---|
| [E-001](#e-001-open-meteo-returns-429-from-the-cloud-machine) | Open-Meteo returns 429 from the cloud machine | Open |
| [E-002](#e-002-esios-returns-an-imperva-403-without-a-token) | ESIOS returns an Imperva 403 without a token | Open |
| [E-003](#e-003-some-daily-omie-files-only-exist-as-version-2-or-3) | Some daily OMIE files only exist as version .2 or .3 | Fixed in the exploration; the F2 ingestion applies it |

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

## E-003. Some daily OMIE files only exist as version .2 or .3

- Date: 3 December 2026.
- Symptom: `marginalpdbc_20251030.1` and `marginalpdbc_20251127.1` return "Página no encontrada" (page not found).
- Cause: OMIE republishes some days with a higher version number and version .1 stops being available (30 Oct 2025 exists as .3; 27 Nov 2025 as .2).
- Fix: the exploratory download tries the following versions. The F2 ingestion must look for the highest available version and record which one it used.
