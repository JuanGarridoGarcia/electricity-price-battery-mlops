"""Would 30 December have gone better without the first weekly training? (docs/retraining.md 6)

`python analysis/f6/first_day.py DATA_DIR` trains the official plan's models again as the live
flow did: LEAR of 29 December, and LightGBM and the network of 22 December (as if the weekly
training had not been made) and of 29 December (as it was). It prints what each forecast of
30 December gets wrong and earns. It needs the clean table and the features up to 29 December
(`make backfill clean-data features`) and takes about 13 minutes; each fit is kept in
DATA_DIR/first_day, so a second try does not repeat it.
"""

import json
import pickle
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from electricity_battery.backtest import combine, engine
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.battery.optimiser import optimise, settle
from electricity_battery.ingest.sources import UrllibHttp
from electricity_battery.ingest.tables import RawStore
from electricity_battery.registry.forecaster import FORECASTERS

PLAN = "official"
BEFORE, TRAINED = date(2026, 12, 22), date(2026, 12, 29)
DAY = ("https://juangarridogarcia.github.io/electricity-price-battery-mlops"
       "/api/v1/days/2026-12-30.json")  # fmt: skip
HOURS = 0.25


def main(data_dir: Path) -> None:
    kept = data_dir / "first_day"
    kept.mkdir(exist_ok=True)
    data = engine.load_data(RawStore(data_dir))
    rows = engine.prediction_rows(data, TRAINED, PLAN)

    def fit(name: str, day: date, tuning: Any) -> Any:
        path = kept / f"{name}_{day}.pkl"
        if not path.exists():
            train = engine.training_rows(data, RECIPES[name], day, PLAN)
            path.write_bytes(pickle.dumps(RECIPES[name].fit(train, tuning)))
        return pickle.loads(path.read_bytes())  # noqa: S301 (written just above)

    lear, *weekly = FORECASTERS[PLAN].members
    first = engine.member_day(fit(lear, TRAINED, None), rows)
    without, trained = [first], [first]
    for name in weekly:
        old = fit(name, BEFORE, None)
        without.append(engine.member_day(old, rows))
        trained.append(engine.member_day(fit(name, TRAINED, old.tuning), rows))

    periods = json.loads(UrllibHttp().get(DAY, {}).body)["periods"]
    real = np.array(periods["price"])
    forecasts = {"published": np.array(periods["forecast"])}
    for label, frames in (("with the weekly training", trained), ("without it", without)):
        mean = combine.combine_day(frames, engine.DAY_COLUMNS)
        forecasts[label] = mean["prediction"].to_numpy()
    for label, forecast in forecasts.items():
        plan = optimise(list(forecast), HOURS)
        euros = settle(real, plan.charge, plan.discharge, HOURS)
        off = np.abs(forecast - forecasts["published"]).mean()
        print(f"{label:25s} MAE {np.abs(forecast - real).mean():.2f} EUR/MWh, "
              f"{euros:.2f} EUR, {off:.2f} EUR/MWh from the published one")  # fmt: skip


if __name__ == "__main__":
    main(Path(sys.argv[1]))
