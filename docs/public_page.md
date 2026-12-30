# The public page and its API (step 5.2)

Anyone can see what the system does at **https://juangarridogarcia.github.io/electricity-price-battery-mlops/**: tomorrow's forecast with its band, the battery's plan, and the euros earned day after day against simpler strategies. The same values are a read-only API of JSON files. Decisions D-079 (static files on GitHub Pages), D-080 (live days and the test year) and D-081 (SVG charts drawn by the project's code); tests T-272 to T-283.

## 1. What a visitor sees

| Section | What it shows |
|---|---|
| Plan for tomorrow (or the last day) | The forecast of each quarter-hour with its 80 % band (D-054), the real price once known, the battery's power (discharging above zero, charging below), the plan used (official, fallback, safety or idle, D-074), when it was made and what it expects to earn |
| Live results | Days paid at real prices, euros earned by the system's plans, share of the maximum (capture rate), the gain over the 7-day mean, and the euros added up per strategy since the first live day (22 December 2026). A note says that a few days of euros are mostly noise (about 51 days to tell 2 € a day, step 4.5) |
| The test year | Apart, marked as a simulation of the past (D-080): the champion and the base strategies on the year used once in step 4.5 (203.60 € a day, 94.0 % of the maximum, +8.56 over the 7-day mean) |
| Every live day | A table with a page per day: the two charts and every period as a table (the charts' values without hovering) |
| Monitoring (its own page, step 6.2, D-091) | Whether the model and its band are as good as usual, with their limits; the last means of every plan; which inputs are unusual (only their names, never a value); and the health of each day of the flow. With too few days it says so. What it means: [monitoring.md](monitoring.md) |
| How it works, API, sources | Five lines on the flow, the endpoints, the sources with their terms, and the software version of the last run, linked to its commit (step 5.3, D-083) |

Hovering a chart (or moving with the arrow keys once it has focus) shows the values of the period or day under the pointer. Times are Madrid times; on clock-change days the labels carry the offset (02:00 (UTC+2) and 02:00 (UTC+1) in October).

## 2. The API (v1)

Read-only files under `api/v1/`, rebuilt with the page. Prices in €/MWh, power in MW, energy in MWh, euros in €, times in ISO 8601 with Madrid's offset. Every file starts with `"version": "v1"`; a change that breaks a reader would be `v2`, beside it.

| File | Fields |
|---|---|
| `index.json` | `updated_at` (end of the flow's last run), `first_live_day`, `latest`, `days` (each: `delivery_day`, `plan_used`, `evaluated`, `euros` of the plan used, `api`, `page`), `endpoints` |
| `latest.json` | The same as the last day's file |
| `days/<YYYY-MM-DD>.json` | `plan_used`, `reason`, `made_at`, `plans_made` (official, fallback, safety), `planned_euros`, `evaluated`, `euros` (per strategy, once evaluated), `max_euros`, `capture_rate`, `resolution_min`, and `periods` as columns: `start`, `forecast`, `low` and `high` (the 80 % band; null for the safety plan), `price` (OMIE's, null until evaluated), `charge_mw`, `discharge_mw`, `stored_mwh` |
| `euros.json` | `strategies`, `evaluated_days`, `pending_days`, `totals` per strategy, `capture_rate`, and `days` (euros per strategy and capture rate of each evaluated day) |
| `monitoring.json` | `days_needed`, `last_paid_day`, `warnings` (each: `warning`, `active`, null while nothing could be judged, `streak`, `since`, `judged_days`, `last_judged`), `means` per plan and window (`window_7`, `window_28`) as columns: `delivery_day`, `days_counted`, `relative_error`, `gain`, `margin_held` (the share of prices inside the band) with their limits, `outside`, `margin` (ok, narrow or wide); `inputs` per plan (`input`, `unusual_7`, `unusual_28`) and `health` per day |
| `test_year.json` | `simulated: true`, `summary` (source, battery, champion, first and last day, euros per day per strategy, capture rate, gain over the 7-day mean) and the euros of each day of the test year per strategy |

The strategies: `used` (the plan the battery used), `mean7`, `fixed_rule`, `naive` and `perfect_foresight` (the maximum, D-037); a day's file also has `official`, `fallback` and `safety` when those plans existed. No other field may be published (T-277): adding one is a decision.

## 3. How it is built and published

- `electricity-battery site build --out _site` reads `DATA_DIR/live/` (forecasts, plans, the plan used, evaluations, run records), OMIE's prices from the clean table and the test year kept in the package (`src/electricity_battery/public/test_year.json`), and writes the pages, the JSON files and two assets (`site.css`, `site.js`). It downloads nothing and computes no forecast. Two builds of the same results give the same bytes.
- Before anything is published, a check refuses the site if it holds a secret of the environment, an AWS account number, an ARN, the bucket, an AWS key or a GitHub token, a field not on the list, a file other than HTML, JSON, CSS or JS, a resource loaded from another site, or a page over its size; the folder is then removed (T-277, T-279, T-283).
- It refuses a state without any run of the flow (a state that was never pulled), so an empty page never replaces the published one; `--allow-empty` builds anyway, for a local preview.
- In the daily workflow, each slot job builds and uploads the site after its run, also after a run with problems; the job `publish` deploys it to GitHub Pages (T-280). The state is already in S3 by then, so a failed publication loses nothing and the next slot publishes again.
- A run that had nothing left to do (D-092) has no clean table: the site then builds it from the raw tables, in seconds, so the real prices stay on the page. If they cannot be read, the rest is published and the run's log says so (T-337, T-338, E-100).
- To preview locally: `DATA_DIR=... uv run electricity-battery site build --out _site` and open `_site/index.html`.
- The test year's file is made once from step 4.5's results: `electricity-battery site test-year --days DATA_DIR/decision/final/test_official/days.parquet`.

## 4. Sources, terms and limits

- **Terms**: OMIE's prices may be used citing the source. REE (ESIOS) allows non-commercial use citing REE and the date of the last update, without redistributing its data: the page shows only the project's own results computed from them, never REE's series (T-277). MIBGAS and ENTSO-E are cited too. Every page says the battery is simulated and is not investment advice (T-278).
- **Size**: with a year of live days the index weighs about 156 KB (budget 300 KB), a day's page 29 KB (budget 150 KB) and its JSON 7 KB; the site grows about 13 MB a year, so the 50 MB budget of T-277 lasts about three and a half years (GitHub Pages allows 1 GB). When it is near, the build refuses and the job fails with GitHub's email; the way out is to keep only the last years' day pages and JSON (the totals and charts keep every day), as a new decision.
- **Traffic**: section 5.

## 5. If the link goes viral (step 7.3, D-102)

The page is the public demo of the project, with an address made to be shared. **Maximum cost: 0 €**, by design and not by a budget that warns late:

- **A visit computes nothing.** GitHub Pages sends files that are already written. No page has a form, calls a server or loads anything from another site, and nothing of AWS is reachable from it. T-357 serves a year of live days from a plain file server, without the project's code, to 5,000 visits, 50 at a time: every reader gets the exact file.
- **GitHub does not bill Pages.** Its [soft limit](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) is 100 GB a month; past it GitHub may stop serving the page or write asking to lighten it. The worst case is a page that is down, not an invoice.
- **It takes a lot of visits.** A visit to the first page, compressed as it travels, weighs 47 KB with a year of live days (29 KB on 29 December 2026) and is kept under 60 KB (T-358): the limit allows 1.6 million visits a month.
- **A stranger cannot start anything that costs or has keys.** The jobs with keys, AWS or write access start only with the clock, by hand by someone who may write to the repository, or after a merge to `main`; never with a pull request, an issue or a comment (T-359).

What a pasted link shows (title, description and address of each page) is in the page's head (T-356); the image will come with the final design. T-360 checks the published link: secure, updated in the last 30 hours, with its preview and light.

## 6. Checked in a real browser (T-279)

On 22 December 2026 (before the first publication), Chromium 158.0.8127.88 through Playwright opened a site built from the made-up state of the tests (6 live days, 4 evaluated, one on the safety plan and one idle), in light and dark mode: the index, an evaluated day and the idle day. No console error, no request outside the site, and hovering each of the 6 charts showed its values (4 on the index, 2 on the day's page).
