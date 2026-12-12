"""What a registered version holds and how it forecasts (D-060). No MLflow here.

A forecaster is the fitted members of one plan's combination (D-053), each with the day it
was fitted and the day it was last tuned, plus the signature: the name and type of every
column of the rows it reads. Its forecast is the mean of the members' day files, exactly as
the backtest combined them (test T-182). Calibration and scenarios are not fitted: they come
from the forecasts of the days before, so the version keeps only their settings.

New versions follow each member's own calendar (D-041, D-047): a member is fitted again when
`refit_every` days have passed since its fit and tuned again when `retune_every` days have
passed since its tuning; otherwise the previous version's fit is kept as it is.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

import polars as pl

from electricity_battery.backtest import combine, engine
from electricity_battery.backtest.periods import check_lock
from electricity_battery.backtest.recipes import Model, Recipe
from electricity_battery.features.catalogue import columns

# Bumped when the classes a version pickles change in a way old versions cannot be read
# with: a version of another format refuses to load and is never promoted on its own
# (test T-179).
MODEL_FORMAT = 1


class RegistryError(RuntimeError):
    """A version that cannot be registered, loaded, promoted or rolled back."""


class SignatureError(RegistryError):
    """Rows that do not match a version's signature (test T-172)."""


@dataclass(frozen=True)
class ForecasterRecipe:
    """What defines a forecaster besides its data: its members and the settings of the
    calibration and scenarios that follow it (D-054, D-055). Two versions with the same
    recipe and model format are the same recipe for the promotion rules (D-061)."""

    name: str
    plan: str
    members: tuple[str, ...]
    calibration_window: int = 56
    scenarios: int = 100
    scenario_seed: int = 2026

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["members"] = list(self.members)
        return out

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> ForecasterRecipe:
        return cls(**{**values, "members": tuple(values["members"])})


# The champion of each plan (D-069, chosen by the rules of D-068 in step 4.5): the mean of
# LEAR, LightGBM and the network, calibrated with a window of 182 days (T-234).
FORECASTERS = {
    "official": ForecasterRecipe(
        "combination_with_mlp",
        "official",
        ("lear_ensemble", "lightgbm_from_2023", "mlp_lear_inputs_from_2019"),
        calibration_window=182,
    ),
    "fallback": ForecasterRecipe(
        "combination_with_mlp",
        "fallback",
        ("lear_from_2023", "lightgbm_from_2019_weighted", "mlp_extended_from_2019"),
        calibration_window=182,
    ),
}


@dataclass(frozen=True)
class FittedPart:
    """One member as a version holds it."""

    name: str
    model: Model
    fitted_on: date  # decision day of the fit
    tuned_on: date  # decision day of the tuning it uses


# The columns that say which period a row is; the features follow (`columns(plan)`).
IDENTITY = ("decision_day", "plan", "decision_at", "delivery_day", "delivery_start",
            "resolution_min")  # fmt: skip


def signature_columns(plan: str) -> list[str]:
    """The columns a forecaster of `plan` reads: the identity of each period and the base
    features of the plan (D-035; the fallback plan has no forecasts for the delivery day)."""
    return list(dict.fromkeys([*IDENTITY, *columns(plan)]))


def schema_of(rows: pl.DataFrame, plan: str) -> dict[str, str]:
    """The signature: the name and type of each column of `signature_columns(plan)`."""
    missing = [c for c in signature_columns(plan) if c not in rows.columns]
    if missing:
        raise RegistryError(f"the rows lack the {plan} plan's columns {missing}")
    return {name: str(rows.schema[name]) for name in signature_columns(plan)}


@dataclass(frozen=True)
class Forecaster:
    recipe: ForecasterRecipe
    decision_day: date
    parts: tuple[FittedPart, ...]
    schema: Mapping[str, str]
    model_format: int = field(default=MODEL_FORMAT)

    def part(self, name: str) -> FittedPart | None:
        return next((p for p in self.parts if p.name == name), None)

    def check(self, rows: pl.DataFrame) -> pl.DataFrame:
        """The rows in the signature's columns and order; an error naming every missing
        column and every column of another type (test T-172). Extra columns are dropped."""
        missing = [name for name in self.schema if name not in rows.columns]
        wrong = [
            f"{name} ({rows.schema[name]} instead of {kind})"
            for name, kind in self.schema.items()
            if name in rows.columns and str(rows.schema[name]) != kind
        ]
        if missing or wrong:
            parts = []
            if missing:
                parts.append("missing " + ", ".join(missing))
            if wrong:
                parts.append("wrong type " + ", ".join(wrong))
            raise SignatureError("the rows do not match the signature: " + "; ".join(parts))
        return rows.select(list(self.schema))

    def predict(self, rows: pl.DataFrame) -> pl.DataFrame:
        """The forecast of every period of `rows`: point and levels, the mean of the
        members' day files as the backtest's combination (D-053)."""
        rows = self.check(rows)
        frames = [engine.member_day(p.model, rows) for p in self.parts]
        return combine.combine_day(frames, engine.DAY_COLUMNS)

    def describe(self) -> dict[str, Any]:
        """What the registry keeps as tags of the version (strings only)."""
        return {
            "plan": self.recipe.plan,
            "recipe": self.recipe.name,
            "recipe_spec": json.dumps(self.recipe.as_dict(), sort_keys=True),
            "decision_day": self.decision_day.isoformat(),
            "model_format": str(self.model_format),
            "parts": ", ".join(
                f"{p.name} fitted {p.fitted_on.isoformat()} tuned {p.tuned_on.isoformat()}"
                for p in self.parts
            ),
        }


def from_members(
    recipe: ForecasterRecipe, decision_day: date, members: list[engine.FittedMember],
    rows: pl.DataFrame,
) -> Forecaster:  # fmt: skip
    """A forecaster from members fitted as in a backtest run (`engine.fitted_members`): the
    version that forecasts what the run forecast (test T-182)."""
    names = tuple(m.name for m in members)
    if names != recipe.members:
        raise RegistryError(f"the members {names} are not the recipe's {recipe.members}")
    parts = tuple(FittedPart(m.name, m.model, m.fitted_on, m.fitted_on) for m in members)
    return Forecaster(recipe, decision_day, parts, schema_of(rows, recipe.plan))


def fit(
    data: engine.BacktestData,
    recipe: ForecasterRecipe,
    decision_day: date,
    recipes: Mapping[str, Recipe],
    previous: Forecaster | None = None,
    *,
    final: bool = False,
    schema_rows: pl.DataFrame | None = None,
) -> Forecaster:
    """The forecaster of `recipe` on `decision_day`, for the next delivery day. Each member
    is fitted again only when its calendar says so; otherwise it is the previous version's
    fit. Refused on a day of the locked test period unless `final` (D-039, test T-174).

    The daily flow fits the version of day D in the evening before (step 5.1): everything a
    fit uses is known once D's prices are published, but D's own rows to forecast are not
    built yet, so `schema_rows` (rows of an earlier day of the plan) give the signature
    (test T-255)."""
    check_lock(decision_day, decision_day + timedelta(days=1), final=final)
    same = previous is not None and previous.recipe == recipe
    parts = []
    for name in recipe.members:
        member = recipes[name]
        old = previous.part(name) if same and previous is not None else None
        if old is not None and (decision_day - old.fitted_on).days < member.refit_every:
            parts.append(old)
            continue
        retune = old is None or (decision_day - old.tuned_on).days >= member.retune_every
        tuning = None if retune or old is None else old.model.tuning
        train = engine.training_rows(data, member, decision_day, recipe.plan)
        if train.is_empty():
            raise RegistryError(f"{name} has no rows to train on {decision_day}")
        model = member.fit(train, tuning)
        tuned_on = decision_day if retune or old is None else old.tuned_on
        parts.append(FittedPart(name, model, decision_day, tuned_on))
    rows = (engine.prediction_rows(data, decision_day, recipe.plan)
            if schema_rows is None else schema_rows)  # fmt: skip
    if rows.is_empty():
        raise RegistryError(f"no rows to forecast on {decision_day} ({recipe.plan})")
    return Forecaster(recipe, decision_day, tuple(parts), schema_of(rows, recipe.plan))
