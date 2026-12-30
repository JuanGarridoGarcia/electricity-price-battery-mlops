# The public page and its API (step 5.2)

Anyone can see what the system does at **https://juangarridogarcia.github.io/electricity-price-battery-mlops/**: tomorrow's forecast with its range, the battery's plan, and the euros earned day after day against simpler strategies. The same values are a read-only API of JSON files. Decisions D-079 (static files on GitHub Pages), D-080 (live days and the test year), D-081 (SVG charts drawn by the project's code), D-091 (the monitoring), D-102 (it is the public demo), D-103 (its five pages and their look), D-104 (the picture of the day of the README) and D-105 (the content rule); tests T-272 to T-283, T-313 to T-315, T-356 to T-360, T-365 to T-373, T-379, T-380, T-385 and T-386.

## 1. What a visitor sees

Five pages, the same menu on all of them, and one more page for each live day.

| Page | What it answers |
|---|---|
| **Home** (`index.html`) | What the project is, who made it and how. The last day with real prices, with what the battery did; my part and that of the AI agents; the way from the data to the money; what it earned on the test year against someone who already knew the prices (D-080); and what it has earned live |
| **How it works** (`how-it-works.html`) | The path of a day, drawn as a wiring diagram, and seven questions with a short answer and their numbers: how a battery earns money, what the models look at, why there are three, how sure the forecast is, whether the smallest error wins, why the result can be trusted, and what happens when something fails (D-074) |
| **Day by day** (`day-by-day.html`) | The live results. The next bet and what it expects; every live day in a calendar, a month at a time, drawn as a battery filled with its share of the maximum; the chart of the chosen day and who won it; the lead over each simple rule; the 365 days of the test year; and whether it still works well |
| **Monitoring** (`monitoring.html`) | The three needles (error, range and gain, step 6.2) evening after evening with their limits; when a warning is raised; which inputs are unusual, only by their names; how the last runs of the flow went; and the fallback plan. What it means: [monitoring.md](monitoring.md) |
| **Beat the model** (`beat-the-model.html`) | A game: the visitor sees the forecast of a day already paid, chooses the hours in which the battery buys and sells, and turns on a switch that brings the real prices. The page then compares the visitor's euros with those of the system and with the maximum |
| **Each day** (`days/<date>.html`) | The day's chart, who won it, and every quarter-hour as a table |

- **It keeps itself up to date.** Every page is built again after each slot of the daily flow, with no step by hand (T-365), and no day is ever dropped: each month stays in the calendar with its days (T-366).
- **What changes and what does not.** The live figures come from the saved results and are those of the API, to the cent (T-367). The fixed ones (the models on the test year, what each kind of data is worth, the example of the battery) are kept in `public/facts.py`, and T-368 compares each of them with the document it comes from.
- **Reading a chart.** The pointer, or the arrow keys once the chart has the focus, shows the values of each quarter-hour. Times are Madrid times; on clock-change days the labels carry the offset (02:00 (UTC+2) and 02:00 (UTC+1) in October).
- **Without JavaScript** the pages say the same: every month is shown and each battery is a link to the page of its day. Only the game needs it.

### The picture of the day

`assets/today.svg` and `assets/today-phone.svg` are what the README shows as live: the next bet, what it expects to earn, when it buys and sells, and the last five days paid. The code is `public/today.py`. Each file carries its fonts inside, asks for nothing, weighs about 92 KB (budget 150 KB) and says the same as the API (T-379, T-380).

### The game

- The battery is the one of [battery.md](battery.md), and its rules are read from the system's code when the page is built: 1 MW, 2 MWh, 12 % lost on the way in and out, 15 € of battery life for each MWh sold and at most two uses a day.
- The visitor chooses whole hours; the system decides by quarter-hours. If the game is given the system's own plan it gives the system's own euros, to 0.05 € (T-369).
- It offers only days that are already paid, with their range and all their prices, and leaves out the two days of the year that do not have 24 hours. The real price is not read until the switch, and only the first try of each day counts for the score, which lives in the open page and is not saved anywhere (T-370).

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

- `electricity-battery site build --out _site` reads `DATA_DIR/live/` (forecasts, plans, the plan used, evaluations, run records), OMIE's prices from the clean table and the test year kept in the package (`src/electricity_battery/public/test_year.json`), and writes the pages, the JSON files and what they need: a style sheet, two scripts (`site.js` for every page and `game.js` for the game), three fonts with their licences, the image of a shared link and the two pictures of the day. It downloads nothing and computes no forecast. Two builds of the same results give the same bytes.
- Before anything is published, a check refuses the site if it holds a secret of the environment, an AWS account number, an ARN, the bucket, an AWS key or a GitHub token, a field not on the list, a file other than HTML, JSON, CSS or JS, except the three fonts and the image, which must be those of the repository byte for byte, and the two pictures of the day, which must be only a drawing; a resource loaded from another site, a page or script over its size, or a page without the content rule or with a script written inside; the folder is then removed (T-277, T-279, T-283, T-385).
- **The content rule** (D-105). The head of every page tells the browser (Content Security Policy) to run, show and ask for only files of the same site. If a foreign script slipped into a page, the browser would not run it, nor let it send anything out (T-386). To add something from another site one day, such as a video, the rule is `POLICY` in `public/build.py`, and it is a decision.
- It refuses a state without any run of the flow (a state that was never pulled), so an empty page never replaces the published one; `--allow-empty` builds anyway, for a local preview.
- In the daily workflow, each slot job builds and uploads the site after its run, also after a run with problems; the job `publish` deploys it to GitHub Pages (T-280). The state is already in S3 by then, so a failed publication loses nothing and the next slot publishes again.
- A run that had nothing left to do (D-092) has no clean table: the site then builds it from the raw tables, in seconds, so the real prices stay on the page. If they cannot be read, the rest is published and the run's log says so (T-337, T-338, E-100).
- Once a day, away from both publications, the workflow `site.yml` looks at the published site from outside (`make test-site`: T-317 and T-360), and once more ten minutes later before it warns (T-382). It has no key and writes nothing.
- To preview locally: `DATA_DIR=... uv run electricity-battery site build --out _site` and open `_site/index.html`.
- The test year's file is made once from step 4.5's results: `electricity-battery site test-year --days DATA_DIR/decision/final/test_official/days.parquet`.

## 4. Sources, terms and limits

- **Terms**: OMIE's prices may be used citing the source. REE (ESIOS) allows non-commercial use citing REE and the date of the last update, without redistributing its data: the page shows only the project's own results computed from them, never REE's series (T-277). MIBGAS and ENTSO-E are cited too. Every page says the battery is simulated and is not investment advice (T-278).
- **Size**: with a year of live days the heaviest page, Day by day, weighs 177 KB (budget 300 KB for each page of the menu), a day's page 30 KB (budget 150 KB) and its JSON 7 KB; the site grows about 13 MB a year, and Day by day about 60 KB, so both budgets last about three years (GitHub Pages allows 1 GB). When one is near, the build refuses and the job fails with GitHub's email; the way out is a page of the calendar for each year, as a new decision.
- **Fonts and image**: Fraunces, Inter and Caveat, under the SIL Open Font License, whose text is published beside them. Each file keeps only the signs of Western European languages, 64 KB the three together; T-373 checks that no sign of the pages is missing. `card.png` (1200 × 630) is what a shared link shows; its curve is made up and it holds no figure, so it does not grow old.
- **Traffic**: section 5.

## 5. If the link goes viral (step 7.3, D-102)

The page is the public demo of the project, with an address made to be shared. **Maximum cost: 0 €**, by design and not by a budget that warns late:

- **A visit computes nothing.** GitHub Pages sends files that are already written. No page has a form or loads anything from another site, and nothing of AWS is reachable from it. A page asks for more only when the visitor opens a day or plays one, and what it asks for is one more file of the same site, already written. T-357 serves a year of live days from a plain file server, without the project's code, to 5,000 visits, 50 at a time: every reader gets the exact file.
- **GitHub does not bill Pages.** Its [soft limit](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) is 100 GB a month; past it GitHub may stop serving the page or write asking to lighten it. The worst case is a page that is down, not an invoice.
- **It takes a lot of visits.** A visit to the first page, compressed as it travels, weighs 84 KB with a year of live days, 64 of them the fonts, and is kept under 120 KB (T-358): the limit allows 830,000 visits a month.
- **A stranger cannot start anything that costs or has keys.** The jobs with keys, AWS or write access start only with the clock, by hand by someone who may write to the repository, or after a merge to `main`; never with a pull request, an issue or a comment (T-359).

What a pasted link shows (title, description, address and image of each page) is in the page's head (T-356). T-360 checks the published link: secure, updated in the last 30 hours, with its preview, light and with the content rule on every page.

## 6. Checked in a real browser (T-369 to T-372, T-386)

`tests/browser/` builds a site with made-up days, serves it on the same computer and opens it in Chrome, at the size of a computer and of a phone. It is part of `make test`, so it runs on every pull request with the Chrome that GitHub's machines already have; elsewhere, the variable `BROWSER_PATH` names the browser. It checks that:

- the five pages and three kinds of day open without an error, do not overflow sideways and ask nothing of another site;
- a day opens, the month changes and the values appear with the pointer, with touch and with the keyboard;
- the same game, played with the mouse, with touch and with the keyboard, ends with the same euros;
- the content rule blocks nothing of the site, and blocks a script slipped into a page;
- every text stands out enough from what is behind it (4.5 to 1, or 3 to 1 for large text, as the WCAG accessibility guidelines ask at level AA).
