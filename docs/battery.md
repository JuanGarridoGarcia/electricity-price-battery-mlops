# Reference battery and the rules of the game

Playbook step 0.3. Version 2, 10 December 2026 (section 6 added in step 4.1). Decisions D-007 to D-011 and D-062 are in [decisions.md](decisions.md). Step 0.3 was done before step 0.2 this time because the ESIOS token had not arrived yet; the playbook order does not change.

## 1. The asset

A battery connected to the grid that buys and sells energy in the OMIE day-ahead market (arbitrage). It is simulated: prices are real, the battery and its euros are not. A solar plant with a battery is an optional extension after F8 (D-007).

| Parameter | Value | Decision | Source or reason |
|---|---|---|---|
| Power | 1 MW (charge and discharge, grid side) | D-008 | Unit of scale: with a price-taker battery euros scale with power, so results read as euros per MW |
| Usable energy | 2 MWh (2 hours at full power) | D-008 | Spanish grid batteries in operation average 2.3 h (REE, 2026). Scenario with 4 MWh in the F4 euro backtest |
| Round-trip efficiency | 88 %, split as the square root (93.8 %) on charge and on discharge | D-009 | Middle of the typical 85 % to 90 % for a complete utility-scale lithium-ion system |
| Degradation cost | 15 € per MWh delivered to the grid | D-009 | Battery cost / lifetime energy: about 125 $/kWh all-in (Ember, Oct 2025) and 6,000 to 12,000 warranted cycles (DNV) give about 8 to 23 $/MWh |
| State of charge at 00:00 | Empty (0 % of usable energy) at the start and end of each day | D-010 | 99.5 % of the euros of chaining days, while keeping days independent |
| Cycle cap | At most 2 equivalent full cycles per day: 4 MWh discharged from the battery, about 3.75 MWh delivered to the grid | D-011 | Free guardrail against noisy forecasts; warranties limit use |
| Minimum and maximum state of charge | 0 and 2 MWh of usable energy | D-010 | The manufacturer's safety margins are already excluded from the 2 MWh |

Definitions used everywhere in the project:

- **Equivalent full cycles** are counted on the battery side: energy discharged from the battery divided by 2 MWh.
- **Degradation** is charged per MWh delivered to the grid (after discharge losses).
- **Price taker**: the battery does not move the auction price (D-006).

## 2. How the euros of a day are computed

For each quarter-hour `t` of day D+1 (96 periods, or 92 / 100 on clock-change days), with `dt = 0.25 h`:

```
 variables      c_t >= 0   power bought from the grid (MW)
                d_t >= 0   power delivered to the grid (MW)
                s_t        energy stored at the end of period t (MWh)

 limits         c_t <= 1,  d_t <= 1,  0 <= s_t <= 2
 dynamics       s_t = s_{t-1} + 0.938 * c_t * dt - d_t * dt / 0.938      (s_0 = 0)
 end of day     s_last = 0
 cycle cap      sum_t d_t * dt / 0.938 <= 4

 euros of the day = sum_t [ price_t * (d_t - c_t) - 15 * d_t ] * dt
```

The plan (`c_t`, `d_t`) is chosen with the forecast prices and maximises the euros above. The euros reported are always computed with the **actual** prices of each quarter-hour. With perfect foresight the plan is chosen with the actual prices: that is the 100 % of the capture rate.

A useful consequence: buying at `p_buy` and selling at `p_sell` only pays if

```
 p_sell > p_buy / 0.88 + 15
```

because 1 MWh delivered needs 1 / 0.88 MWh bought, and each MWh delivered costs 15 € of degradation. Buying at 10 €/MWh needs a selling price above 26.4 €/MWh.

## 3. Cases calculated by hand

Each day below is made of equal blocks of quarter-hours. The numbers come from the formulas above, worked by hand, and were checked against the optimiser. They will become optimiser tests in step 4.1, after Juan approves them.

Two quantities repeat:

```
 to fill the battery from empty:   2 / 0.938 = 2.132 MWh bought from the grid
 to empty it completely:           2 * 0.938 = 1.876 MWh delivered to the grid
```

| No. | Day | Expected plan | Euros by hand |
|---|---|---|---|
| 1 | 50 €/MWh all day | Do nothing (no spread) | 0 |
| 2 | 10 €/MWh until 12:00, 100 €/MWh after | Fill in the morning, empty in the afternoon | 1.876 x 100 - 2.132 x 10 - 15 x 1.876 = **138.15** |
| 3 | 50 until 12:00, 60 after | Do nothing: 60 is below 50 / 0.88 + 15 = 71.8 | 0 |
| 4 | -10 until 12:00, 30 after (negative prices) | Fill while being paid to buy, empty later | 1.876 x 30 + 2.132 x 10 - 15 x 1.876 = **49.46** |
| 5 | 10 until 12:00, 26 after | Do nothing: 26 is below the 26.4 threshold | 0 |
| 6 | 10 until 12:00, 27 after | Trade, just above the threshold | 1.876 x 27 - 2.132 x 10 - 15 x 1.876 = **1.19** |
| 7 | Six 4-hour blocks: 10, 100, 10, 100, 10, 100 | Without a cap it would do 3 full cycles; the cap allows 2 | 2 x 138.15 = **276.30** |

The optimiser gives the same results to the cent (case 7: 276.31, a rounding difference).

Properties these cases check: the battery never trades when the spread does not cover losses and degradation (1, 3, 5); it trades as soon as it does (6); it buys at negative prices (4); the cycle cap binds (7); it always ends the day empty (all).

## 4. Earlier F0 conclusions with the final battery

The analyses behind D-003 and D-005 used the provisional example battery (50 % at midnight, no degradation, no cap). Re-run with the reference battery above:

| Check | Example battery | Reference battery | Conclusion still holds? |
|---|---|---|---|
| D-003: deciding per quarter-hour versus per hour (perfect foresight, 430 days) | +5.3 % | +3.8 % (209.8 versus 202.1 €/day) | Yes, smaller but positive |
| D-005: "yesterday" (MAE 22.6) versus "7-day mean" (MAE 25.9) | 205.6 versus 219.1 €/day | 179.0 versus 188.7 €/day | Yes: lower error, fewer euros |
| D-005: "yesterday" versus "last week" (MAE 32.8) | 205.6 versus 207.0 €/day | 179.0 versus 182.4 €/day | Yes, and stronger: 10 €/MWh more error, more euros |
| Capture of "7-day mean" | 91 % | 90.1 % (188.7 of 209.5 €/day) | Similar |

With the reference battery and perfect foresight, it does 1.40 equivalent full cycles per day on average (about 510 per year): 8,000 cycles would last about 16 years, in line with calendar life.

## 5. Simplifications

| Simplification | Reality |
|---|---|
| Linear degradation cost per MWh | Wear also depends on depth of discharge, temperature and charging speed |
| No calendar ageing in the optimiser | The battery also ages unused, but that does not depend on our decisions |
| Constant efficiency | Efficiency changes a little with power and state of charge |
| Price taker | A large battery moves the price |
| No grid tolls or taxes | See D-006: a 7 % tax scenario is run in F4 |
| Each day independent, empty at midnight | Real operators can carry energy across days (D-010 measured the cost: 0.5 %) |
| A plan may charge and discharge in the same period | A real battery cannot. The linear programme only does it when it pays, below about -110 EUR/MWh (section 6); counted in every result |
| The plan is a fixed schedule, settled at the actual prices | Real bids can depend on the price; step 4.4 looks at uncertainty |

Evidence: [analysis/f0/](../analysis/f0/).

## 6. The daily optimiser (step 4.1)

The programme of section 2 is written with HiGHS's own modelling layer (`highspy`, D-062) in `src/electricity_battery/battery/optimiser.py`. The battery's figures live only in `battery/model.py` (D-009, test T-194).

| Function | What it does |
|---|---|
| `Battery` | The parameters: power, energy, round trip, degradation, cycle cap, sales tax. `REFERENCE` is the battery of section 1 |
| `optimise(prices, dt, battery)` | The best plan of one day for the prices given (a forecast, or the actual prices) |
| `settle(prices, charge, discharge, dt, battery)` | The euros of a plan at the given prices |
| `perfect_foresight(prices, dt)` | `optimise` with the actual prices: the 100 % of the capture rate (D-037) |
| `daily_maximum(prices)` | Perfect foresight for every day of a price table |
| `plan_days(forecast, actual, battery)` | Each day planned with the forecast and settled with the actual prices; per day the euros, the maximum, the capture rate, the planned euros, MWh, cycles and the periods that charge and discharge at once; per period the plan |

Since step 4.1 there is one formulation: perfect foresight is the optimiser given the actual prices. Over the 3,263 days of history it gives the same euros as D-037's hand-written matrix on every day (largest difference 0.0), 209.77 EUR/day from 1 October 2025 to 4 December 2026, in about 6 s (about 2 ms per day).

**Scenarios of the euro backtest.**

| Name | Change | Decision |
|---|---|---|
| `REFERENCE` | 1 MW, 2 MWh, 88 %, 15 EUR/MWh, 2 cycles | D-008 to D-011 |
| `FOUR_HOURS` | 4 MWh; the cycle cap moves with it (8 MWh may leave the battery in a day) | D-008 |
| `TAXED` | 7 % tax (IVPEE) on the revenue of sales at a positive price | D-006 |

The tax only applies to sales at a positive price: a sale at a negative price already costs money, and the tax gives nothing back. In the objective the sale price of period `t` is `price_t * (1 - tax)` when `price_t > 0` and `price_t` otherwise. The price is known when the plan is made, so the programme stays linear. With the tax, the trading threshold of section 2 becomes `p_sell * 0.93 > p_buy / 0.88 + 15`.

**Cases calculated by hand for step 4.1** (blocks of 12 hours, as in section 3; tests T-186 and T-187):

| Case | Euros by hand |
|---|---|
| Forecast 10 then 100, actual 100 then 10: it buys at 100 and sells at 10 | 1.876 x 10 - 2.132 x 100 - 15 x 1.876 = **-222.58** |
| `FOUR_HOURS`, 10 then 100 | 3.752 x 100 - 4.264 x 10 - 15 x 3.752 = **276.31** |
| `FOUR_HOURS`, case 7 (six 4-hour blocks) | the cap of 8 MWh binds: **552.62** |
| `TAXED`, 10 then 100 | 1.876 x 93 - 2.132 x 10 - 15 x 1.876 = **125.02** |
| `TAXED`, -10 then 30 | 1.876 x 27.9 + 2.132 x 10 - 15 x 1.876 = **45.52** |
| `TAXED`, 10 then 27 | 27 x 0.93 = 25.11 is below 26.4: **0**, it no longer trades |

**Charging and discharging in the same period.** The linear programme does not forbid it. Doing both in a period while keeping the stored energy means buying 1 MWh and delivering 0.88 MWh. Per MWh bought that earns

```
 -price x (1 - 0.88) - 15 x 0.88
```

which is below zero for every price above -15 x 0.88 / 0.12 = **-110 EUR/MWh**. The optimiser maximises, so above that price it never does it. Below it, it is paid enough for buying to waste energy as losses. The lowest Spanish price in the history is -15 EUR/MWh, and none of the 3,263 days does it (test T-193). A forecast could go that low, so every result counts the periods where it happens (`simultaneous_periods`). Forbidding it would need integer variables, a slower and harder problem, for a case that has not happened.

**Speed.** About 3 ms per day of 100 quarter-hours on the cloud machine (test T-192 allows 50 ms).
