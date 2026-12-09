"""Why did the model forecast this price? Explanations of forecasts (step 3.6, D-058).

To explain a forecast is to share its value out among the inputs: "on an average day the
model expects 72 EUR/MWh; this Tuesday at 21:00 it forecasts 131; of the 59 more, so much
comes from the residual demand, so much from yesterday's prices...". The shares add up to
the forecast minus the base. Each model gets the method that suits it, written here with no
new dependency:

- LightGBM: TreeSHAP, LightGBM's own (`pred_contrib=True`). Exact Shapley values of the
  trees (Lundberg et al. 2020); the base is the trees' expected value over the training
  rows.
- The network and LEAR: integrated gradients (Sundararajan, Taly and Yan 2017), by hand in
  PyTorch. The path from a reference input (the mean input of the training days) to the
  actual input is cut into 64 steps; at the middle of each, the gradient of the forecast (in
  EUR/MWh, the asinh scaling undone inside) says how much each input pushes; the mean
  gradient times the input's distance from the reference is its share. The shares add up to
  the forecast minus the forecast of the reference, up to the error of the 64 steps (below
  1 %, test T-163). On a linear model they are exactly coefficient times distance.
- The mean of the three (the candidate): the mean of the three explanations, family by
  family, because its forecast is the mean of theirs.

What is explained is each model's point forecast of an hour of the delivery day (the
median for LightGBM and the network, the LASSO forecast for LEAR), as the combination
averages them. On quarter-hour days the profile of D-044 adds a fixed shift by quarter,
which does not depend on the inputs.

The network has 247 inputs and LightGBM 32: the shares are added up in seven families (past
prices, demand, wind and solar, residual demand, gas, calendar, regime). Every input
belongs to exactly one (test T-165).

Globally, permutation importance: the values of one family are shuffled between days
(each period keeps its own hour), and the MAE grows by as much as the models relied on that
family. With a seed, the same shuffle every time.
"""

import copy
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import polars as pl
import torch

from electricity_battery.backtest import gbm, lear, mlp
from electricity_battery.backtest.probabilistic import QUANTILES

STEPS = 64
MEDIAN = QUANTILES.index(0.5)
REPEATS = 5
SEED = 2026
GROUPS: dict[str, tuple[str, ...]] = {
    "past prices": (r"^price_", r"^spread_es_pt_"),
    "demand": (r"^demand_",),
    "wind and solar": (r"^wind_", r"^solar_"),
    "residual demand": (r"^residual_",),
    "gas": (r"^gas_",),
    "calendar": (
        r"^(hour|weekday|month|weekend|holiday_national|holiday_share)$",
        r"^weekday_\d$",
        r"^month_(sin|cos)$",
    ),
    "regime": (r"^(quarter_hour_market|iberian_exception)$",),
}


class ExplainError(ValueError):
    """A forecast that cannot be explained."""


def groups_matching(name: str) -> list[str]:
    """The families whose patterns match an input's name."""
    return [g for g, patterns in GROUPS.items() if any(re.search(p, name) for p in patterns)]


def group_of(name: str) -> str:
    """The family of an input; an error unless exactly one matches."""
    found = groups_matching(name)
    if len(found) != 1:
        raise ExplainError(f"input {name!r} is in {len(found)} families: {found}")
    return found[0]


@dataclass(frozen=True)
class Explanation:
    """A forecast shared out: prediction = base + sum of the shares + gap. The gap is the
    error of the method (0 for TreeSHAP and a linear model, below 1 % of the distance from
    the base for integrated gradients)."""

    model: str
    prediction: float
    base: float
    groups: dict[str, float]
    inputs: dict[str, float] = field(default_factory=dict)

    @property
    def gap(self) -> float:
        return self.prediction - self.base - sum(self.groups.values())

    def top_inputs(self, n: int) -> list[tuple[str, float]]:
        return sorted(self.inputs.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:n]


def explanation(
    model: str, prediction: float, base: float, inputs: Mapping[str, float]
) -> Explanation:
    """An explanation with the shares of `inputs` added up by family."""
    groups = dict.fromkeys(GROUPS, 0.0)
    for name, value in inputs.items():
        groups[group_of(name)] += float(value)
    return Explanation(model, float(prediction), float(base), groups, dict(inputs))


def combine(parts: Sequence[Explanation], model: str = "combination") -> Explanation:
    """The explanation of the mean of some forecasts: the mean of their explanations."""
    if not parts:
        raise ExplainError("nothing to combine")
    n = len(parts)
    groups = {g: sum(p.groups[g] for p in parts) / n for g in GROUPS}
    return Explanation(
        model,
        sum(p.prediction for p in parts) / n,
        sum(p.base for p in parts) / n,
        groups,
    )


# ---------------------------------------------------------------- integrated gradients


def integrated_gradients(
    function: Callable[[torch.Tensor], torch.Tensor],
    x: np.ndarray,
    reference: np.ndarray,
    steps: int = STEPS,
) -> tuple[np.ndarray, float, float]:
    """The shares of the inputs of `x` (one row) in `function(x) - function(reference)`,
    by the midpoint rule with `steps` steps. `function` maps a batch (rows x inputs, 64
    bits) to one number per row. Returns the shares, the forecast of the reference and that
    of `x`."""
    if x.shape != reference.shape or x.ndim != 1:
        raise ExplainError("x and the reference must be two rows of the same inputs")
    start = torch.tensor(reference, dtype=torch.float64)
    end = torch.tensor(x, dtype=torch.float64)
    alphas = (torch.arange(steps, dtype=torch.float64) + 0.5) / steps
    path = (start + alphas[:, None] * (end - start)).requires_grad_(True)
    (gradients,) = torch.autograd.grad(function(path).sum(), path)
    shares = ((end - start) * gradients.mean(dim=0)).detach().numpy()
    with torch.no_grad():
        ends = function(torch.stack([start, end])).numpy()
    return shares, float(ends[0]), float(ends[1])


def reference_input(matrix: pl.DataFrame, inputs: list[str]) -> np.ndarray:
    """The mean input of the complete days of `matrix` (the training days)."""
    complete = matrix.drop_nulls(inputs)
    if complete.is_empty():
        raise ExplainError("no complete training day to take the reference from")
    out: np.ndarray = complete.select(inputs).to_numpy().astype(float).mean(axis=0)
    return out


def _row(matrix: pl.DataFrame, inputs: list[str]) -> np.ndarray:
    if matrix.height != 1:
        raise ExplainError(f"expected the inputs of one day, got {matrix.height}")
    x: np.ndarray = matrix.select(inputs).to_numpy().astype(float)[0]
    if np.isnan(x).any():
        raise ExplainError("an input of the day is missing: no forecast to explain")
    return x


def _invariant(x: torch.Tensor, scaler: lear.InvariantScaler) -> torch.Tensor:
    median = torch.tensor(scaler.median, dtype=torch.float64)
    mad = torch.tensor(scaler.mad, dtype=torch.float64)
    return torch.asinh((x - median) / mad)


def lear_function(model: lear.LearModel, hour: int) -> Callable[[torch.Tensor], torch.Tensor]:
    """LEAR's forecast of `hour` in EUR/MWh as a function of its inputs, in PyTorch: the
    mean of its fits, each scaling the inputs, applying the LASSO of the hour and undoing
    the price's scaling (as `lear.LearFit.predict`)."""
    if not model.fits:
        raise ExplainError("LEAR had too few days to fit: no forecast to explain")

    def forecast(x: torch.Tensor) -> torch.Tensor:
        outs = []
        for fit in model.fits:
            scaled = torch.cat([_invariant(x[:, :-7], fit.x_scaler), x[:, -7:]], dim=1)
            coefficients = torch.tensor(fit.coefficients[hour], dtype=torch.float64)
            y = scaled @ coefficients + float(fit.intercepts[hour])
            scaler = fit.y_scalers[hour]
            outs.append(torch.sinh(y) * float(scaler.mad[0]) + float(scaler.median[0]))
        return torch.stack(outs).mean(dim=0)

    return forecast


def mlp_function(model: mlp.MlpModel, hour: int) -> Callable[[torch.Tensor], torch.Tensor]:
    """The network's median of `hour` in EUR/MWh as a function of its inputs: the mean of
    its five networks, each with the inputs scaled and the price's scaling undone (as
    `mlp.MlpModel.levels`), in 64 bits."""
    scaling = model.scaling
    if scaling is None or not model.nets:
        raise ExplainError("the network had too few days to train: no forecast to explain")
    mask = torch.tensor(scaling.scaled)
    nets = [copy.deepcopy(net).double().eval() for net in model.nets]
    y_mad, y_median = float(scaling.y.mad[hour]), float(scaling.y.median[hour])

    def forecast(x: torch.Tensor) -> torch.Tensor:
        scaled = torch.where(mask, _invariant_masked(x, scaling.x, mask), x)
        outs = [torch.sinh(net(scaled)[:, hour, MEDIAN]) * y_mad + y_median for net in nets]
        return torch.stack(outs).mean(dim=0)

    return forecast


def _invariant_masked(
    x: torch.Tensor, scaler: lear.InvariantScaler, mask: torch.Tensor
) -> torch.Tensor:
    """The invariant scaling of the masked inputs, in place in a full-width tensor (the
    others get 0 and are taken back by `torch.where`)."""
    median = torch.zeros(x.shape[1], dtype=torch.float64)
    mad = torch.ones(x.shape[1], dtype=torch.float64)
    median[mask] = torch.tensor(scaler.median, dtype=torch.float64)
    mad[mask] = torch.tensor(scaler.mad, dtype=torch.float64)
    return torch.asinh((x - median) / mad)


def explain_lear(
    model: lear.LearModel, train: pl.DataFrame, rows: pl.DataFrame, hour: int, name: str = "lear"
) -> Explanation:
    """LEAR's forecast of `hour` of the day of `rows`, by integrated gradients from the
    mean input of the training rows `train`."""
    inputs = lear.input_names(model.plan_has_forecasts)
    x = _row(lear.daily_matrix(rows, model.plan_has_forecasts), inputs)
    reference = reference_input(lear.daily_matrix(train, model.plan_has_forecasts), inputs)
    shares, base, prediction = integrated_gradients(lear_function(model, hour), x, reference)
    return explanation(name, prediction, base, dict(zip(inputs, shares, strict=True)))


def explain_mlp(
    model: mlp.MlpModel, train: pl.DataFrame, rows: pl.DataFrame, hour: int, name: str = "mlp"
) -> Explanation:
    """The network's median of `hour`, by integrated gradients from the mean input of the
    training rows."""
    frame = mlp.input_frame(rows, model.plan_has_forecasts, model.extended)
    x = _row(frame, model.inputs)
    train_frame = mlp.input_frame(train, model.plan_has_forecasts, model.extended)
    reference = reference_input(train_frame, model.inputs)
    shares, base, prediction = integrated_gradients(mlp_function(model, hour), x, reference)
    return explanation(name, prediction, base, dict(zip(model.inputs, shares, strict=True)))


def explain_gbm(
    model: gbm.GbmModel, rows: pl.DataFrame, hour: int, name: str = "lightgbm"
) -> Explanation:
    """LightGBM's median of `hour` by TreeSHAP (LightGBM's own `pred_contrib`). The median
    explained is the median model's own; when the seven levels crossed and were put in
    order (test T-119, rare), the forecast may differ from it by the reordering."""
    hourly = gbm.hourly_rows(rows, model.inputs)
    picked = hourly.with_row_index("_i").filter(pl.col("hour") == hour)
    if picked.height != 1:
        raise ExplainError(f"the day has {picked.height} rows for hour {hour}")
    x = gbm.matrix(picked, model.inputs)
    booster = model.boosters[MEDIAN]
    contributions = booster.predict(x, pred_contrib=True)[0]
    prediction = float(booster.predict(x)[0])
    shares = dict(zip(model.inputs, contributions[:-1], strict=True))
    return explanation(name, prediction, float(contributions[-1]), shares)


def explain_model(
    model: object, train: pl.DataFrame, rows: pl.DataFrame, hour: int, name: str
) -> Explanation:
    """The explanation of a fitted model of step 3.3 or 3.4 with its own method."""
    if isinstance(model, gbm.GbmModel):
        return explain_gbm(model, rows, hour, name)
    if isinstance(model, lear.LearModel):
        return explain_lear(model, train, rows, hour, name)
    if isinstance(model, mlp.MlpModel):
        return explain_mlp(model, train, rows, hour, name)
    raise ExplainError(f"no explanation method for {type(model).__name__}")


# ---------------------------------------------------------------- permutation importance


def family_columns(columns: Sequence[str], family: str) -> list[str]:
    """The columns of the feature rows that belong to `family` (the other columns, such as
    the keys of a period, match no family)."""
    return [c for c in columns if groups_matching(c) == [family]]


def permute(rows: pl.DataFrame, columns: list[str], seed: int) -> pl.DataFrame:
    """`rows` (periods of several days) with `columns` shuffled between days: a period of
    day d gets the values of the same Madrid hour and quarter of another day, the same
    shuffle for every column. Days are shuffled within their resolution, so each period
    finds its match; a day without its match (a clock change) keeps its own values."""
    local = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid")
    # The repeated hour of the autumn clock change is told apart by its occurrence.
    keyed = rows.with_columns(_h=local.dt.hour(), _m=local.dt.minute()).with_columns(
        _k=pl.col("_h").cum_count().over("delivery_day", "_h", "_m")
    )
    days = keyed.select("delivery_day", "resolution_min").unique().sort("delivery_day")
    rng = np.random.default_rng(seed)
    pairs = []
    for (_,), part in sorted(days.partition_by("resolution_min", as_dict=True).items()):
        own = part.get_column("delivery_day").to_list()
        pairs += list(zip(own, [own[i] for i in rng.permutation(len(own))], strict=True))
    mapping = pl.DataFrame(
        {"delivery_day": [a for a, _ in pairs], "_from": [b for _, b in pairs]},
        schema={"delivery_day": pl.Date, "_from": pl.Date},
    )
    donors = keyed.select(pl.col("delivery_day").alias("_from"), "_h", "_m", "_k", *columns)
    moved = (
        keyed.join(mapping, on="delivery_day", how="left")
        .join(donors, on=["_from", "_h", "_m", "_k"], how="left", suffix="_donor")
        .with_columns([pl.coalesce(f"{c}_donor", c).alias(c) for c in columns])
    )
    return moved.select(rows.columns)


def _mae(prediction: pl.Series, actual: pl.Series, minutes: pl.Series) -> float:
    ok = prediction.is_not_null() & actual.is_not_null()
    w = minutes.filter(ok).cast(pl.Float64)
    error = (prediction.filter(ok) - actual.filter(ok)).abs()
    return float((w * error).sum()) / float(w.sum())


def permutation_importance(
    rows: pl.DataFrame,
    actual: pl.Series,
    predict: Callable[[pl.DataFrame], Mapping[str, pl.Series]],
    families: Sequence[str] = tuple(GROUPS),
    repeats: int = REPEATS,
    seed: int = SEED,
) -> pl.DataFrame:
    """How much the MAE grows when each family is shuffled between days, for each model
    `predict` gives (a forecast per row of `rows`, by model name), the mean of `repeats`
    shuffles. Columns: model, family, mae, shuffled_mae, increase."""
    minutes = rows.get_column("resolution_min")
    base = {m: _mae(p, actual, minutes) for m, p in predict(rows).items()}
    out = []
    for k, family in enumerate(families):
        columns = family_columns(rows.columns, family)
        totals = dict.fromkeys(base, 0.0)
        for r in range(repeats):
            shuffled = permute(rows, columns, seed + 1000 * k + r) if columns else rows
            for m, p in predict(shuffled).items():
                totals[m] += _mae(p, actual, minutes) / repeats
        out += [
            {
                "model": m,
                "family": family,
                "mae": base[m],
                "shuffled_mae": totals[m],
                "increase": totals[m] - base[m],
            }
            for m in base
        ]
    return pl.DataFrame(out)
