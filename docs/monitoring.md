# Monitoring (steps 6.1 and 6.2)

Every evening, after the plans are safe, the daily flow asks three questions: is the model still as good as it was, do its inputs look like anything it has seen, and did the flow itself work. This page says how each is answered and how to read the answers. Decisions D-086 (what the model is compared with), D-087 (windows), D-088 (drift), D-089 and D-090 (what warns) and D-091 (the page); tests T-292 to T-317.

Nothing here changes a plan or a champion. The results are on the page Monitoring of the public site ([monitoring.html](https://juangarridogarcia.github.io/electricity-price-battery-mlops/monitoring.html)). When the models are calibrated and trained again, and why a warning does not do it, is in [retraining.md](retraining.md).

## 1. Is the model still good?

Each live day is scored once OMIE has published all its prices; until then it is pending, never 0. The errors are weighted by the length of each period.

| Score of a day | What it says | Judges? |
|---|---|---|
| Mean absolute error and bias (€/MWh) | How far the forecast was, and to which side | No: they rise and fall with the price |
| Pinball loss, coverage of the 50, 80 and 90 % intervals | Whether the uncertainty was honest | No |
| Euros and capture rate | What the plan earned, and the share of the maximum | No |
| **Relative error** | The model's error over the error of the 7-day mean on the same days. Above 1, the average of the last week would have been better | Yes |
| **Gain** (€/day) | What the plan earns over the plan made with the 7-day mean | Yes |

The two that judge are averaged over the last 7 and 28 days, as sums over sums. A missing day is named and left out; under 75 % of the days nothing is judged. A mean is out when it leaves what was normal for the champion in its own two years of history (December 2024 to November 2026):

| Plan | Window | Relative error above | Gain below (€/day) | 80 % band outside (D-090) |
|---|---|---|---|---|
| Official | 7 days | 1.092 | −3.07 | 56.1 % to 95.4 % |
| Official | 28 days | 0.888 | −1.39 | 64.0 % to 92.3 % |
| Fallback | 7 days | 1.282 | −6.45 | 55.5 % to 96.4 % |
| Fallback | 28 days | 0.990 | −1.90 | 62.5 % to 91.8 % |

The last column is how often the real price fell inside the band that should hold it 80 % of the time, with the history calibrated each day as the daily flow does. It is judged apart from the model: too narrow, too wide or normal.

By construction a healthy model is out on about 5 % of days (5.5 % at 7 days, 4.7 % at 28). A model that turned into "tomorrow like today" is seen by the 7-day mean in 5 days (median) and by the 28-day one 88 % of the time (T-298). A loss of a few euros a day is not told from chance.

Three things are judged apart: the `official` forecast, the `fallback` forecast and the plan the battery `used`, which may be the safety plan. When the safety plan was used, the battery's relative error is 1 and its gain 0, and the model keeps its own scores.

The limits belong to a recipe and stay fixed while it is the champion, however many live days are added and however often it is trained (D-095, T-323). If another recipe becomes the champion, the report says that they are out of date and judges nothing until that recipe has its own history of at least a year in `live/forecasts/`.

## 2. Do the inputs look like the past?

For each input of the champion, the last 7 and 28 days are compared with every earlier stretch of the same length since 2023, and the distance to the most alike is kept. A stretch is described by ten levels (5 % to 95 %) in each of the six four-hour blocks of the day; the distance is in standard deviations of the input. It is a signal when it is above the 97.5 % quantile of the two years before, the last 28 days left out.

What is watched is the champion's own list of inputs, less the calendar and the market regimes: 24 for the official plan and 17 for the fallback. An input that joins the model is watched from that day.

How often a fault is seen on 15 dates of the last year of real history (T-301), when the fault is as long as the window, and while it lasts two or three weeks (by either window):

| Fault | 7 days | 28 days | Lasting |
|---|---|---|---|
| Solar power at zero | 100 % | 100 % | 93 % |
| Solar power three hours late | 100 % | 100 % | 87 % |
| Prices three times as high | 87 % | 100 % | 90 % |
| Demand flat all day | 100 % | 100 % | 87 % |
| Demand 10 % higher | 33 % | 33 % | 33 % |
| Wind 30 % higher | 40 % | 47 % | 37 % |

**A signal is not a fault.** In the last year some input of the official plan had one on 90 % of the days, about 3 inputs at a time by the 7-day window and 4 by the 28-day one. They were real changes: solar power in March and April, prices in August and the autumn, gas in March and September. Drift is read after a mean goes out, to look for its cause. The report names the past stretch each input is most like, with the size of the gap.

An input with over 20 % of its hours missing, or with under a year of history, is "not measurable", never "no drift".

## 3. Did the flow work?

One row per delivery day from the records of its runs: the plan used, whether the official plan was in time and at what hour it was made, the runs of the morning and the evening, the minutes of downloads and computing, and the problems. A day with no record says `no run`.

## 4. How it runs

- Four steps at the end of the evening run: `metrics` and `drift`, for the evaluated days of the last seven that have none yet; `warnings` (section 5); and `watched`, which fails if one of those days is still not measured (T-316). They take under two minutes together. If one fails, the plans, evaluations and refits are already done; an issue opens and the next evening catches up (T-304).
- The results are files in `live/monitoring/` of the private bucket: `metrics/<day>.parquet`, `means/<day>.parquet`, `drift/<day>.parquet`, and the champion's history and limits in `reference/<plan>.parquet` and `limits/<plan>.json`, made once per recipe. A day is written once and nothing later changes it.
- To read them: `electricity-battery monitor report [--days 7] [--last 2026-12-31]`, or `make monitor-report`, over a copy of the state in `DATA_DIR`. It ends with an error if an evaluated day has not been watched (T-305). It shows scores, distances and signals, never the values of an input.

## 5. When it warns (step 6.2)

Two things open an issue in the repository, and so an e-mail:

| Issue | When it starts | When it ends |
|---|---|---|
| `[daily flow] the model does worse than usual` (D-089) | The official plan's 7-day mean is outside its limits, by error or by gain, on three judged days in a row | The first judged day back inside |
| `[daily flow] the margin of the forecast is not reliable` (D-090) | The same with its 80 % band, too narrow or too wide | The same |

- One e-mail at the start and one at the end, with nothing in between. The text says what is out, by how much, since when, and which inputs are unusual.
- A warning is not a failure: the run ends well, and the plan and the model stay the same. It asks someone to look.
- With under 6 of the last 7 days with an official forecast nothing is judged; such a day neither starts nor ends a warning.
- On the two years of history, with nothing wrong, the model's warning started 5 times and the band's 3 (T-308; 5 and 4 when measured for the decisions, on slightly different days). A model that turned into "tomorrow like today" was seen in 8 days and a band half as wide in 7 (medians). The fallback model in place of the official one takes about four weeks.
- The fallback plan, the plan used, the 28-day means and the drift are shown and warn of nothing.

The state is worked out each time from the means saved since the first live day, so running an evening again or recovering a day gives the same answer.

What to do with a warning: open the page, see whether the error, the gain or the band is out, read the unusual inputs, and compare with the fallback plan in the table of the last means. If both plans are bad, the market has changed; if only the official one is, look at its own inputs.

## 6. The test year

The limits read the champion's forecasts of the test year (December 2025 to November 2026). That year was used once, on 11 December 2026, with everything chosen (D-069). Here it only says how much the scores of a healthy champion move. `monitoring/limits.py` is the only code outside that final run that opens it, and the code that chooses models may not import the monitoring (T-297).
