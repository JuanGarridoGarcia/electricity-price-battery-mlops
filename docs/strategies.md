# Decision strategies and their euros

Playbook phase F4. Version 1, 10 December 2026 (step 4.2). How a forecast becomes euros is in [battery.md](battery.md) (the battery, the optimiser of step 4.1). Decisions D-005, D-063 and D-064 are in [decisions.md](decisions.md).

## 1. The baseline strategies (step 4.2)

Every strategy gives a price for each period of the delivery day; the optimiser plans on it and the plan is settled with the actual (final) prices of OMIE. The reference battery is used (1 MW, 2 MWh, battery.md, section 1). Code: `src/electricity_battery/battery/baselines.py`; command `make baselines PERIOD=validation`.

| Strategy | Prices the plan is made with | Role |
|---|---|---|
| `perfect_foresight` | The actual prices | The ceiling: the 100 % of the capture rate (D-037) |
| `fixed_rule` | The mean price of the period's month and Madrid hour over the December to November year before the strategy's own year, as known the day before that year starts (D-063) | No forecast at all: a timetable written once a year |
| `naive` | Today's price of the same period | F3's daily naive; "tomorrow will be like today" |
| `mean7` | The mean of the same period over the last 7 days | The euro baseline of D-005 |

The same period of an earlier day is looked up as in the feature table (test T-76): an hourly day gives its hour to the four quarters, 02:00 of the spring clock-change day is taken from 01:00, and the autumn day's two 02:00 are averaged. Every price used is the version known at 11:00 of the decision day (the official plan, D-031).

The fixed rule of the validation period uses the prices of December 2023 to November 2024. For example, in July it charges from 14:00 to 17:00 and sells from 21:00 to 23:00; in October it charges from 03:00 to 06:00 and from 13:00 to 16:00 and sells from 07:00 to 09:00 and from 19:00 to 21:00. For the test period it will use the validation year, never a day of its own year.

**Periods (D-064).** The baselines are reported on the validation period and, as context only, on the diagnostic period. Their euros on the test period come once, in step 4.5, with the models, so that no choice is made looking at the test (D-039). The command refuses the test period without `--final`.

## 2. Results

Euros per day (reference battery), capture rate (total euros / total of the ceiling), equivalent full cycles per day, share of days that lose money, and the worst day. Data version `data-2026-12-07-c6a90843`, official plan. Checked against the runs by test T-203.

### Validation, 1 December 2024 to 30 November 2025 (to choose)

| Strategy | Days | EUR/day | Capture | Cycles/day | Losing days | Worst day (EUR) |
|---|---|---|---|---|---|---|
| `perfect_foresight` | 365 | 157.25 | 100.0 % | 1.44 | 0.0 % | 0.00 |
| `fixed_rule` | 365 | 133.34 | 84.8 % | 1.34 | 3.0 % | -20.65 |
| `naive` | 365 | 132.27 | 84.1 % | 1.44 | 2.5 % | -63.71 |
| `mean7` | 365 | 138.42 | 88.0 % | 1.48 | 2.7 % | -47.93 |

### Diagnostic, 1 January 2020 to 30 November 2024 (never to choose)

| Strategy | Days | EUR/day | Capture | Cycles/day | Losing days | Worst day (EUR) |
|---|---|---|---|---|---|---|
| `perfect_foresight` | 1796 | 71.93 | 100.0 % | 1.02 | 0.0 % | 0.00 |
| `fixed_rule` | 1796 | 43.67 | 60.7 % | 0.75 | 7.9 % | -86.26 |
| `naive` | 1796 | 46.94 | 65.3 % | 1.02 | 17.4 % | -126.99 |
| `mean7` | 1796 | 53.01 | 73.7 % | 0.98 | 12.2 % | -77.20 |

## 3. What the baselines show

- **A timetable is as good as "tomorrow like today".** On validation the fixed rule (84.8 %) and the naive forecast (84.1 %) capture the same share. Any model has to beat both by more than noise; the 7-day mean, at 88.0 %, is the strongest baseline.
- **The fixed rule loses on quarter-hour days.** Its table is hourly. On the 61 quarter-hour days of validation (October and November 2025) it captures 78.1 %, against 79.9 % for the naive and 86.1 % for the 7-day mean.
- **Validation is an easy year for the baselines.** In the diagnostic years, with the 2022 crisis, the naive loses money on 17 % of the days and the fixed rule captures 61 %: a regular year rewards a calendar.
- **Halves of validation.** All strategies capture more from June to November (fixed rule 88.2 %, naive 87.7 %, 7-day mean 91.5 %) than from December to May (80.6 %, 79.6 %, 83.7 %), when prices move more from day to day.
- **A hand-made rule is far worse.** Charging from 03:00 to 05:00 and selling from 20:00 to 22:00 all year captured 16 % on validation (measured before choosing D-063): with this much solar, the cheap hours are now at midday.
