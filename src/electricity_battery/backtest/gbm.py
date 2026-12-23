"""LightGBM with the quantile loss (D-046), tuned inside the recipe (D-047).

Seven models, one per level of D-043, each over every hour (one row per delivery day and
Madrid hour, the hour being one more input) with the base feature groups of step 2.4
(Portugal stays out). On a quarter-hour day the target of an hour is the mean of its four
quarters, and the profile of D-044 gives the quarters back. The point forecast is the 0.5
quantile, the median. Seven separate models can cross; each period's levels are then put in
order (rearrangement, Chernozhukov, Fernández-Val and Galichon, Econometrica 2010), and the
run counts how many periods needed it (test T-119).

Tuning (D-047): on its re-tuning days (every 91 days) the recipe tries 12 settings drawn
with a fixed seed, each trained on its past without the last 56 days and scored with the
mean pinball loss on those 56 days; the number of trees of each level comes from early
stopping there. Weekly refits use the chosen settings on the whole window. Fixed seeds and
LightGBM's deterministic mode make two fits identical (test T-118).
"""

import itertools
import random
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import lightgbm as lgb
import numpy as np
import polars as pl

from electricity_battery.backtest import quarters
from electricity_battery.backtest.probabilistic import COLUMNS, QUANTILES, REORDERED, column
from electricity_battery.backtest.quarters import TARGET, QuarterProfile
from electricity_battery.backtest.recipes import FIRST_FEATURE_DAY, Expanding, Window
from electricity_battery.features.catalogue import BASE_GROUPS
from electricity_battery.features.catalogue import columns as feature_columns

SEED = 2026
THREADS = 4
INNER_DAYS = 56
CANDIDATES = 12
MAX_TREES = 1000
EARLY_STOPPING = 50
REFIT_EVERY = 7
RETUNE_EVERY = 91
GRID: dict[str, list[float]] = {
    "num_leaves": [15, 31, 63],
    "learning_rate": [0.03, 0.05, 0.1],
    "min_data_in_leaf": [20, 50, 100],
    "feature_fraction": [0.7, 0.9, 1.0],
    "lambda_l2": [0.0, 1.0, 10.0],
}
# Settings used by the leak audit, which checks where the data comes from, not the tuning
# (tuning only sees the training rows the engine gives).
AUDIT_SETTINGS = {
    "num_leaves": 31,
    "learning_rate": 0.05,
    "min_data_in_leaf": 50,
    "feature_fraction": 0.9,
    "lambda_l2": 1.0,
}
HALF_LIFE_DAYS = 365  # D-013's candidate C: weights that halve every year back
NOT_INPUTS = ("quarter",)  # hourly rows: the quarter comes from the profile


# The ablation of step 3.4: only the information LEAR sees (D-045), each value at its hour,
# plus the hour. Wind plus solar for D-1 is the sum of its parts, as in LEAR.
WIND_SOLAR_LAG1 = "wind_solar_fc_lag1"
LEAR_INFORMATION = (
    "hour",
    "weekday",
    "price_lag1",
    "price_lag2",
    "price_lag3",
    "price_lag7",
    "demand_fc",
    "demand_fc_lag1",
    "demand_fc_lag7",
    "wind_solar_fc",
    WIND_SOLAR_LAG1,
    "wind_solar_fc_lag7",
)
FORECASTS_FOR_THE_DAY = ("demand_fc", "wind_solar_fc")  # official plan only (D-031)


def _official(train: pl.DataFrame) -> bool:
    return "demand_fc" in train.columns and train.get_column("demand_fc").drop_nulls().len() > 0


def inputs_of(
    train: pl.DataFrame, lear_information: bool = False, extra_groups: tuple[str, ...] = ()
) -> list[str]:
    """The base features of the plan of `train`: the official plan has REE's forecasts for
    the delivery day, the fallback plan does not (D-031). With `lear_information`, only
    LEAR's information (test T-140); with `extra_groups`, the base features and theirs."""
    official = _official(train)
    if lear_information:
        return [c for c in LEAR_INFORMATION if official or c not in FORECASTS_FOR_THE_DAY]
    plan = "official" if official else "fallback"
    groups = (*BASE_GROUPS, *extra_groups)
    return [c for c in feature_columns(plan, groups) if c not in NOT_INPUTS]


def hourly_rows(rows: pl.DataFrame, inputs: list[str]) -> pl.DataFrame:
    """One row per delivery day and hour; booleans as numbers."""
    if WIND_SOLAR_LAG1 in inputs and WIND_SOLAR_LAG1 not in rows.columns:
        total = pl.col("wind_fc_lag1") + pl.col("solar_fc_lag1")
        rows = rows.with_columns(total.alias(WIND_SOLAR_LAG1))
    wanted = [c for c in [*inputs, TARGET] if c in rows.columns]
    hourly = quarters.to_hours(rows, wanted)
    return hourly.with_columns(
        [pl.col(c).cast(pl.Float64) for c in inputs if c in hourly.columns and c != "hour"]
    )


def matrix(hourly: pl.DataFrame, inputs: list[str]) -> np.ndarray:
    """The inputs of hourly rows as numbers (the order of `inputs`), as the trees see them."""
    out: np.ndarray = hourly.select(inputs).to_numpy().astype(float)
    return out


def _params(settings: Mapping[str, Any], level: float) -> dict[str, Any]:
    return {
        "objective": "quantile",
        "alpha": level,
        "metric": "quantile",
        "seed": SEED,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": THREADS,
        "verbosity": -1,
        **settings,
    }


def candidates(n: int = CANDIDATES, seed: int = SEED) -> list[dict[str, Any]]:
    """`n` settings drawn without repetition from the grid, always the same for a seed."""
    names = sorted(GRID)
    every = list(itertools.product(*(GRID[name] for name in names)))
    chosen = random.Random(seed).sample(every, n)  # noqa: S311 (a fixed draw, not a secret)
    return [dict(zip(names, values, strict=True)) for values in chosen]


def _weights(hourly: pl.DataFrame, last: date, half_life: int | None) -> np.ndarray | None:
    if half_life is None:
        return None
    age = (pl.lit(last) - pl.col("delivery_day")).dt.total_days().cast(pl.Float64)
    out: np.ndarray = hourly.select(0.5 ** (age / half_life)).to_series().to_numpy()
    return out


def tune(hourly: pl.DataFrame, inputs: list[str], half_life: int | None) -> dict[str, Any]:
    """D-047: the settings with the lowest mean pinball loss on the last 56 days, trained on
    the days before them, and each level's number of trees by early stopping."""
    last: date = hourly.get_column("delivery_day").max()  # type: ignore[assignment]
    cut = last - timedelta(days=INNER_DAYS)
    fit_part = hourly.filter(pl.col("delivery_day") <= cut)
    check_part = hourly.filter(pl.col("delivery_day") > cut)
    train_set = lgb.Dataset(
        matrix(fit_part, inputs),
        fit_part.get_column(TARGET).to_numpy(),
        weight=_weights(fit_part, cut, half_life),
        feature_name=inputs,
        free_raw_data=False,
        # The candidates change min_data_in_leaf on the same data set.
        params={"feature_pre_filter": False},
    )
    check_set = lgb.Dataset(
        matrix(check_part, inputs),
        check_part.get_column(TARGET).to_numpy(),
        reference=train_set,
        free_raw_data=False,
        params={"feature_pre_filter": False},  # as its reference, or LightGBM warns
    )
    tried: list[tuple[float, dict[str, Any], dict[str, int]]] = []
    for settings in candidates():
        trees, losses = {}, []
        for level in QUANTILES:
            booster = lgb.train(
                _params(settings, level),
                train_set,
                num_boost_round=MAX_TREES,
                valid_sets=[check_set],
                callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False)],
            )
            trees[column(level)] = int(booster.best_iteration or MAX_TREES)
            losses.append(float(booster.best_score["valid_0"]["quantile"]))
        tried.append((sum(losses) / len(losses), settings, trees))
    pinball, settings, trees = min(tried, key=lambda t: (t[0], sorted(t[1].items())))
    return {
        "settings": settings,
        "trees": trees,
        "inner_pinball": round(pinball, 6),
        "inner_days": INNER_DAYS,
        "candidates": len(tried),
    }


@dataclass(frozen=True)
class GbmModel:
    tuning: Mapping[str, Any]
    boosters: tuple[Any, ...]  # one per level, in the order of QUANTILES
    inputs: list[str]
    profile: QuarterProfile

    def _hourly(self, rows: pl.DataFrame) -> pl.DataFrame:
        hourly = hourly_rows(rows, self.inputs)
        x = matrix(hourly, self.inputs)
        raw = np.column_stack([b.predict(x) for b in self.boosters])
        ordered = np.sort(raw, axis=1)
        reordered = (ordered != raw).any(axis=1)
        return hourly.select("delivery_day", "hour").with_columns(
            *[pl.Series(c, ordered[:, i]) for i, c in enumerate(COLUMNS)],
            pl.Series(REORDERED, reordered),
            prediction=pl.Series(ordered[:, QUANTILES.index(0.5)]),
        )

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        point, _ = quarters.back_to_periods(rows, self._hourly(rows), self.profile)
        return point

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        hourly = self._hourly(rows)
        _, levels = quarters.back_to_periods(rows, hourly, self.profile)
        if levels is None:  # pragma: no cover (the hourly table always has the levels)
            raise ValueError("LightGBM lost its quantile columns")
        flags = quarters.to_periods(rows, hourly, [REORDERED])
        return levels.with_columns(flags.get_column(REORDERED))


@dataclass(frozen=True)
class Gbm:
    """Quantile LightGBM (D-046, D-047) with one of D-013's windows."""

    name: str
    window: Window
    half_life: int | None = None
    lear_information: bool = False  # the ablation of step 3.4 (test T-140)
    extra_groups: tuple[str, ...] = ()  # groups added to the base ones, for an ablation
    refit_every: int = REFIT_EVERY
    retune_every: int = RETUNE_EVERY

    def params(self) -> dict[str, Any]:
        features = (
            "LEAR's information only: " + ", ".join(LEAR_INFORMATION)
            if self.lear_information
            else "base groups of step 2.4 (calendar, prices, REE forecasts, gas, regime)"
        )
        if self.extra_groups:  # only then: the run ids of the other recipes do not change
            features += " and " + ", ".join(self.extra_groups)
        return {
            "model": "LightGBM, quantile loss, one model per level over every hour",
            "features": features,
            "grid": GRID,
            "candidates": CANDIDATES,
            "inner_days": INNER_DAYS,
            "max_trees": MAX_TREES,
            "early_stopping": EARLY_STOPPING,
            "seed": SEED,
            "weights_half_life_days": self.half_life,
            "crossing": "levels put in order (rearrangement)",
            "quarter_profile": f"{quarters.PROFILE_DAYS} days, at least "
            f"{quarters.PROFILE_MIN_DAYS} (D-044)",
        }

    def audit_tuning(self) -> dict[str, Any]:
        """Fixed settings for the leak audit, so it does not tune 15 times."""
        return {"settings": AUDIT_SETTINGS, "trees": dict.fromkeys(COLUMNS, 200)}

    def fit(self, train: pl.DataFrame, tuning: Mapping[str, Any] | None) -> GbmModel:
        inputs = inputs_of(train, self.lear_information, self.extra_groups)
        hourly = hourly_rows(train, inputs).drop_nulls(TARGET)
        chosen = dict(tuning) if tuning is not None else tune(hourly, inputs, self.half_life)
        last: date = hourly.get_column("delivery_day").max()  # type: ignore[assignment]
        dataset = lgb.Dataset(
            matrix(hourly, inputs),
            hourly.get_column(TARGET).to_numpy(),
            weight=_weights(hourly, last, self.half_life),
            feature_name=inputs,
            free_raw_data=False,
        )
        boosters = tuple(
            lgb.train(
                _params(chosen["settings"], level),
                dataset,
                num_boost_round=int(chosen["trees"][column(level)]),
            )
            for level in QUANTILES
        )
        profile = QuarterProfile.fit(train)
        return GbmModel({**chosen, **profile.describe()}, boosters, inputs, profile)


def gbm_recipes() -> list[Gbm]:
    """D-013's three windows."""
    start = Expanding(FIRST_FEATURE_DAY)
    return [
        Gbm("lightgbm_from_2019", start),
        Gbm("lightgbm_from_2023", Expanding(date(2023, 1, 1))),
        Gbm("lightgbm_from_2019_weighted", start, half_life=HALF_LIFE_DAYS),
        # Step 3.4: the same as lightgbm_from_2023 with only LEAR's information, to tell how
        # much of LightGBM's lead over LEAR is the model and how much the information.
        Gbm(
            "lightgbm_from_2023_lear_information",
            Expanding(date(2023, 1, 1)),
            lear_information=True,
        ),
        # France: the LightGBM members of the champion (official: from 2023; fallback: from
        # 2019, weighted) with the French group, for its ablation (extension of step 2.4).
        Gbm("lightgbm_from_2023_france", Expanding(date(2023, 1, 1)), extra_groups=("france",)),
        Gbm(
            "lightgbm_from_2019_weighted_france",
            start,
            half_life=HALF_LIFE_DAYS,
            extra_groups=("france",),
        ),
    ]
