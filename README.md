<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/"><picture><source media="(max-width: 600px)" srcset="docs/images/cover-phone.png"><img src="docs/images/cover.png" alt="Electricity Price and Battery, by Juan Garrido García. A battery that trades electricity on its own. Every morning it bets on tomorrow's 96 prices. In Spain electricity changes price every quarter of an hour. This system downloads the data, forecasts the 96 prices of the next day and decides when a battery should buy and when it should sell. It is judged by the euros it earns, not by the size of its error. Built with Python, PyTorch, LightGBM, MLflow, Docker, GitHub Actions, Terraform and AWS."></picture></a>

<p align="center">
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/cd.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/cd.yml/badge.svg?branch=main" alt="CD"></a>
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/infra.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/infra.yml/badge.svg?branch=main" alt="Infrastructure"></a>
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/daily.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/daily.yml/badge.svg?branch=main" alt="Daily flow"></a>
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/site.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/site.yml/badge.svg?branch=main" alt="Website"></a>
<a href="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/security.yml"><img src="https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows/security.yml/badge.svg?branch=main" alt="Security"></a>
</p>

<p align="center">
<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/"><img src="docs/images/button-site.png" height="46" alt="Open the website"></a>&nbsp;
<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/beat-the-model.html"><img src="docs/images/button-game.png" height="46" alt="Beat the model"></a>&nbsp;
<a href="https://www.linkedin.com/in/juan-garrido-garc%C3%ADa-phd/"><img src="docs/images/button-contact.png" height="46" alt="Contact me"></a>
</p>

<p align="center">
<a href="#today"><img src="docs/images/button-today.png" height="40" alt="Live today"></a>&nbsp;
<a href="#system"><img src="docs/images/button-system.png" height="40" alt="Architecture"></a>&nbsp;
<a href="#result"><img src="docs/images/button-result.png" height="40" alt="Results"></a>&nbsp;
<a href="#try"><img src="docs/images/button-try.png" height="40" alt="Try it"></a>&nbsp;
<a href="#more"><img src="docs/images/button-more.png" height="40" alt="Documents"></a>
</p>

<a name="video"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/video-phone.png"><img src="docs/images/video.png" alt="Video, with sound. One of its days, in three and a half minutes. From the data of the morning to the money it earned. And then how it watches itself, how new models try to win, and how a whole year went."></picture>

https://github.com/user-attachments/assets/1dca0316-5379-43d7-b61d-8c7b08ccd907

<a id="author"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/author-phone.png"><img src="docs/images/author.png" alt="1. I made the decisions. I orchestrated the AI agents that wrote the code. Nothing taken on trust. I decide: every design choice, every test and every merge. AI agents build: they write the code, under review at every step. Tests guard: if a single one fails, nothing gets through. Juan Garrido García, Data Scientist, PhD."></picture>

<a id="today"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/today-phone.png"><img src="docs/images/today.png" alt="2. What it is doing today, live. Every morning it makes its bet, and every afternoon it finds out what it earned. This panel draws itself again after every run."></picture>

<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/day-by-day.html"><picture><source media="(max-width: 600px)" srcset="https://juangarridogarcia.github.io/electricity-price-battery-mlops/assets/today-phone.svg"><img src="https://juangarridogarcia.github.io/electricity-price-battery-mlops/assets/today.svg" alt="What it is doing today: the battery's plan for tomorrow, over the forecast prices, and the last five days, with what each one earned and its share of the maximum."></picture></a>
<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/day-by-day.html"><picture><source media="(max-width: 600px)" srcset="docs/images/row-diary-phone.png"><img src="docs/images/row-diary.png" alt="Every day since the first one, good or bad, stays in the diary."></picture></a>

<a id="day"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/day-phone.png"><img src="docs/images/day.png" alt="3. From the data to the money, every day, on its own. 09:35, the data arrive. 11:00, three models forecast. Before 12:00, the battery gets its plan. 16:05, the plan is paid. Right after, challengers compete."></picture>

<a href="https://juangarridogarcia.github.io/electricity-price-battery-mlops/how-it-works.html"><picture><source media="(max-width: 600px)" srcset="docs/images/row-steps-phone.png"><img src="docs/images/row-steps.png" alt="See every step, without a line of code."></picture></a>

<a id="system"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/system-phone.png"><img src="docs/images/system.png" alt="4. What is behind it, piece by piece. Public data from OMIE, REE and MIBGAS enter the morning run on GitHub Actions: check, prepare, forecast, measure the doubt and decide. GitHub Pages shows the result. AWS, written in Terraform, starts each run and keeps the data. Every evening the system pays the plan, watches itself and trains again. Every change is tested and published as an image."></picture>

<a id="result"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/result-phone.png"><img src="docs/images/result.png" alt="5. It earned 94% of all there was to earn. Euros a day on the test year. The maximum, knowing every price: 216.59. This system: 203.60, 94%. The best simple rule: 195.04, 90%. The same hours every day: 188.35, 87%. 8.56 € a day more than the best simple rule, with a 95% interval of 5.85 to 11.28."></picture>

<picture><source media="(max-width: 600px)" srcset="docs/images/models-phone.png"><img src="docs/images/models.png" alt="Does the smallest error win? Not for a battery. LightGBM alone misses by less than this system, 14.52 against 15.14 €/MWh, and earns 5.18 € a day less."></picture>

<details>
<summary>The exact numbers, model by model</summary>
<br>

| Forecast | Average error (€/MWh) | Euros a day | Worst day | Prices inside its 80% range |
|---|---|---|---|---|
| Linear model (LEAR) | 17.08 | 202.93 € | -55.12 € | 73.5% |
| Decision trees (LightGBM) | **14.52** | 198.42 € | -46.26 € | 58.0% |
| Neural network (PyTorch) | 16.99 | 199.76 € | -48.99 € | 76.6% |
| **Their mean, the one it uses** | 15.14 | **203.60 €** | **-39.90 €** | **78.8%** |

December 2025 to November 2026, a year that no model had seen. The rules were frozen before looking and the test was run once ([promotion.md](docs/promotion.md)).

</details>

<a id="alone"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/alone-phone.png"><img src="docs/images/alone.png" alt="6. It runs without me, every day of the year. Models get old, sources fail and servers cost money. The system deals with the three on its own, and tells me when something needs a look."></picture>

<a href="docs/daily.md"><picture><source media="(max-width: 600px)" srcset="docs/images/row-plans-phone.png"><img src="docs/images/row-plans.png" alt="If something fails, there is a plan B, and a plan C."></picture></a>
<a href="docs/monitoring.md"><picture><source media="(max-width: 600px)" srcset="docs/images/row-watch-phone.png"><img src="docs/images/row-watch.png" alt="It watches itself: every evening it measures its error, its range and its inputs."></picture></a>
<a href="docs/retraining.md"><picture><source media="(max-width: 600px)" srcset="docs/images/row-train-phone.png"><img src="docs/images/row-train.png" alt="It trains itself: a new model replaces the old one only if it passes every check."></picture></a>
<a href="docs/delivery.md"><picture><source media="(max-width: 600px)" srcset="docs/images/row-deliver-phone.png"><img src="docs/images/row-deliver.png" alt="It delivers itself: what passes the tests is published as a Docker image."></picture></a>
<a href="docs/aws.md"><picture><source media="(max-width: 600px)" srcset="docs/images/row-cost-phone.png"><img src="docs/images/row-cost.png" alt="It costs next to nothing: no server is ever left on."></picture></a>

<a id="limits"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/limits-phone.png"><img src="docs/images/limits.png" alt="7. What it does not prove, to be fair. No real money: the prices are real, the battery is simulated. Few days live: the evidence is the test year. The network improves the error and the range, but its gain in euros cannot be told from chance."></picture>

<a id="try"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/try-phone.png"><img src="docs/images/try.png" alt="8. Try it yourself, with nothing to install. Ask it for tomorrow's plan: the numbers of the website are open, as JSON."></picture>

```bash
curl https://juangarridogarcia.github.io/electricity-price-battery-mlops/api/v1/latest.json
```

### <picture><source media="(max-width: 600px)" srcset="docs/images/run-phone.png"><img src="docs/images/run.png" alt="Run the code on your own computer. You need uv and make."></picture>

```bash
make install   # Python 3.14 and every library
make check     # every check a change must pass, about 15 minutes (Chrome needed)
make help      # every command
```

<details>
<summary>With real data, from the download to a backtest</summary>
<br>

It needs a free token of REE's API (`ESIOS_API_TOKEN`), written in the file `.env` that `make install` creates. REE sends it by email: ask for it at `consultasios@ree.es`.

```bash
# the whole history, about an hour
make backfill FROM=2014-01-01 TO=2026-12-06 SOURCE="omie esios mibgas"
make clean-data                                      # the clean table
make features FROM=2019-01-01 TO=2026-12-06          # what each plan could know
make backtest RECIPE=lear_1092 PERIOD=validation     # replay a model day by day
make mlflow-ui                                       # compare the runs
```

REE's website refuses some requests, more often from a cloud machine. The download tries again on its own and names at the end the years that are missing; the same command with those dates and `SOURCE=esios` completes them.

</details>

<a id="more"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/more-phone.png"><img src="docs/images/more.png" alt="9. Read more, everything is written down."></picture>

<a href="docs/decisions.md"><img src="docs/images/tile-decisions.png" width="410" alt="Decisions, each with the options I turned down"></a>
<a href="docs/errors.md"><img src="docs/images/tile-errors.png" width="410" alt="Errors, their cause and what stops them now"></a>
<a href="docs/tests.md"><img src="docs/images/tile-tests.png" width="410" alt="Tests, what each one proves"></a>
<a href="docs/technical.md"><img src="docs/images/tile-manual.png" width="410" alt="The manual, what was built, step by step"></a>
<a href="docs/battery.md"><img src="docs/images/tile-battery.png" width="410" alt="The battery, its rules and how euros are counted"></a>
<a href="docs/backtest.md"><img src="docs/images/tile-models.png" width="410" alt="The models, how they were chosen and compared"></a>
<a href="docs/promotion.md"><img src="docs/images/tile-year.png" width="410" alt="The test year, the only time the result was measured"></a>
<a href="docs/data_audit.md"><img src="docs/images/tile-data.png" width="410" alt="The data, where they come from and when they are known"></a>

### <picture><source media="(max-width: 600px)" srcset="docs/images/data-phone.png"><img src="docs/images/data.png" alt="Where the data come from, all public. No data is kept in the repository."></picture>

<a href="https://www.omie.es/es/aviso-legal"><img src="docs/images/source-omie.png" width="410" alt="OMIE, market prices: free use citing it"></a>
<a href="https://www.ree.es/es/aviso-legal"><img src="docs/images/source-ree.png" width="410" alt="REE (ESIOS), demand, wind and sun: non-commercial use citing it, without redistribution"></a>
<a href="https://www.mibgas.es/"><img src="docs/images/source-mibgas.png" width="410" alt="MIBGAS, gas price: free use citing it"></a>
<a href="https://transparency.entsoe.eu/"><img src="docs/images/source-entsoe.png" width="410" alt="ENTSO-E, prices of France, measured but not used: open data"></a>

<p align="center"><sub>Sources: OMIE, REE (ESIOS), MIBGAS and ENTSO-E. Code under the MIT license. A personal project, not investment advice.</sub></p>
