"""A quantile neural network written in PyTorch (step 3.4, D-050 to D-052).

The network is a multilayer perceptron (MLP): one vector per delivery day goes in, and the
24 hourly prices of that day come out at the seven levels of D-043 (24 x 7 numbers), so it
learns the shape of the whole day at once. It is written with PyTorch's building blocks
only (layers, automatic gradients, the optimiser): the network, the pinball loss, the
training loop, early stopping and the seeds are ours, nothing comes from a higher-level
library (D-050).

Crossing levels are impossible by construction: the network gives the median of each hour
and six distances to the other levels, made positive by a softplus, and the levels are the
median minus or plus their running sums (test T-132).

Inputs (D-051): LEAR's (prices of D-1, D-2, D-3 and D-7, REE's demand and wind plus solar
forecasts for the delivery day, D-1 and D-7, the weekday), or those plus what LightGBM sees
(gas, holidays, wind and solar apart, the month and the regimes). They are scaled like
LEAR's (asinh-median, fitted on the training days only); the prices of each hour too, and
since that scaling is increasing, a quantile of the scaled price is the scaled quantile.

Training (D-052): every 91 days the recipe tries 12 settings drawn with a fixed seed, each
trained with one seed on its past without the last 56 days and scored with the mean pinball
loss on those 56 days. On every weekly refit, each of five seeds first finds its number of
epochs by early stopping on the last 56 days, then trains again on the whole window for that
many epochs. The forecast is the mean of the five networks, level by level; the median of
each one is kept so the spread between seeds is measured (test T-137). On a quarter-hour day
the profile of D-044 gives the quarters back.
"""

import itertools
import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl
import torch
from torch import nn

from electricity_battery.backtest import lear, quarters
from electricity_battery.backtest.lear import InvariantScaler
from electricity_battery.backtest.probabilistic import COLUMNS, MEMBER_PREFIX, QUANTILES
from electricity_battery.backtest.quarters import HOURS, QuarterProfile
from electricity_battery.backtest.recipes import FIRST_FEATURE_DAY, Expanding, Window

SEED = 2026
SEEDS = tuple(SEED + i for i in range(5))  # the five networks averaged (D-052)
THREADS = 2  # two runs side by side use the 4 cores best (measured 9 Dec 2026)
INNER_DAYS = 56
MIN_FIT_DAYS = 28  # days left to train on once the 56 inner days are set aside
PATIENCE = 30
MAX_EPOCHS = 400
BATCH = 64
CANDIDATES = 12
REFIT_EVERY = 7
RETUNE_EVERY = 91
GRID: dict[str, list[Any]] = {
    "layers": [2, 3],
    "width": [128, 256, 512],
    "dropout": [0.1, 0.2, 0.3],
    "learning_rate": [3e-4, 1e-3, 3e-3],
    "weight_decay": [0.0, 1e-4, 1e-3],
}
# Settings and a short training for the leak audit, which checks where the data comes from,
# not the tuning or the number of epochs.
AUDIT_SETTINGS = {
    "layers": 2,
    "width": 128,
    "dropout": 0.1,
    "learning_rate": 1e-3,
    "weight_decay": 1e-4,
}
AUDIT_MAX_EPOCHS = 15
# Per-seed medians stored next to the forecast (test T-137).
MEMBERS = tuple(f"{MEMBER_PREFIX}seed_{i}" for i in range(len(SEEDS)))
MEDIAN = QUANTILES.index(0.5)

# ---------------------------------------------------------------- inputs (D-051)

DAILY_EXTRAS = (
    "gas_price",
    "gas_change_7d",
    "holiday_national",
    "holiday_share",
    "iberian_exception",
    "quarter_hour_market",
)
HOURLY_EXTRAS = ("wind_fc", "solar_fc")  # the delivery day's forecasts, official plan only
MONTH = ("month_sin", "month_cos")
# Inputs that are already on a small scale (0 or 1, or between -1 and 1): not scaled.
UNSCALED_EXTRAS = ("holiday_national", "holiday_share", "iberian_exception",
                   "quarter_hour_market", *MONTH)  # fmt: skip


def has_forecasts(rows: pl.DataFrame) -> bool:
    """Whether the rows carry REE's forecasts for the delivery day (official plan, D-031)."""
    return "demand_fc" in rows.columns and rows.get_column("demand_fc").drop_nulls().len() > 0


def input_names(plan_has_forecasts: bool, extended: bool) -> list[str]:
    """The network's inputs in order (test T-130): LEAR's, then the extras of D-051."""
    names = lear.input_names(plan_has_forecasts)
    if not extended:
        return names
    names = [*names, *DAILY_EXTRAS, *MONTH]
    if plan_has_forecasts:
        names += [f"{s}_h{h:02d}" for s in HOURLY_EXTRAS for h in range(HOURS)]
    return names


def input_frame(rows: pl.DataFrame, plan_has_forecasts: bool, extended: bool) -> pl.DataFrame:
    """One row per delivery day: delivery_day, the inputs of `input_names` and, when the
    rows have the price, `target_h00` to `target_h23`."""
    matrix = lear.daily_matrix(rows, plan_has_forecasts)
    if not extended:
        return matrix
    daily = rows.group_by("delivery_day").agg(
        [pl.col(c).cast(pl.Float64).mean() for c in DAILY_EXTRAS]
    )
    angle = pl.col("delivery_day").dt.month().cast(pl.Float64) * (2 * np.pi / 12)
    matrix = matrix.join(daily, on="delivery_day", how="left").with_columns(
        month_sin=angle.sin(), month_cos=angle.cos()
    )
    if plan_has_forecasts:
        # The spring clock-change day misses 02:00: filled like LEAR's inputs (E-042).
        hourly = quarters.fill_missing_hours(
            quarters.to_hours(rows, list(HOURLY_EXTRAS)), list(HOURLY_EXTRAS)
        )
        for series in HOURLY_EXTRAS:
            matrix = matrix.join(lear.pivot(hourly, series, series), on="delivery_day",
                                 how="left")  # fmt: skip
    return matrix


TARGETS = [f"target_h{h:02d}" for h in range(HOURS)]


@dataclass(frozen=True)
class Scaling:
    """asinh-median scaling of the inputs (those on a large scale) and of each hour's price,
    fitted on the training days only."""

    scaled: np.ndarray  # mask of the inputs that are scaled
    x: InvariantScaler
    y: InvariantScaler

    @classmethod
    def fit(cls, inputs: list[str], x: np.ndarray, y: np.ndarray) -> Scaling:
        unscaled = {*UNSCALED_EXTRAS, *(n for n in inputs if n.startswith("weekday_"))}
        mask = np.array([n not in unscaled for n in inputs])
        return cls(mask, InvariantScaler.fit(x[:, mask]), InvariantScaler.fit(y))

    def inputs(self, x: np.ndarray) -> np.ndarray:
        out = x.copy()
        out[:, self.scaled] = self.x.transform(x[:, self.scaled])
        return out

    def prices(self, y: np.ndarray) -> np.ndarray:
        return self.y.transform(y)

    def back(self, levels: np.ndarray) -> np.ndarray:
        """Days x 24 x levels, scaled, back to EUR/MWh (hour by hour)."""
        out: np.ndarray = np.sinh(levels) * self.y.mad[None, :, None] + self.y.median[None, :, None]
        return out


# ---------------------------------------------------------------- the network


class QuantileMLP(nn.Module):
    """A dense network: `layers` hidden layers of `width` units (ReLU, dropout), then a
    median per hour and six positive distances per hour to the other levels."""

    def __init__(self, n_inputs: int, layers: int, width: int, dropout: float) -> None:
        super().__init__()
        blocks: list[nn.Module] = []
        size = n_inputs
        for _ in range(layers):
            blocks += [nn.Linear(size, width), nn.ReLU(), nn.Dropout(dropout)]
            size = width
        self.body = nn.Sequential(*blocks)
        self.median = nn.Linear(size, HOURS)
        self.gaps = nn.Linear(size, HOURS * (len(QUANTILES) - 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Days x 24 x 7 levels, in the order of QUANTILES, never crossing."""
        hidden = self.body(x)
        median = self.median(hidden).unsqueeze(-1)
        gaps = nn.functional.softplus(self.gaps(hidden)).view(-1, HOURS, len(QUANTILES) - 1)
        below = median - torch.cumsum(gaps[..., :MEDIAN], dim=-1)  # 0.25, 0.10, 0.05
        above = median + torch.cumsum(gaps[..., MEDIAN:], dim=-1)  # 0.75, 0.90, 0.95
        return torch.cat([below.flip(-1), median, above], dim=-1)


def pinball_loss(levels: torch.Tensor, actual: torch.Tensor) -> torch.Tensor:
    """The mean pinball loss over days, hours and the seven levels (D-043), the loss the
    network is trained with (test T-131). `levels`: days x 24 x 7; `actual`: days x 24."""
    q = torch.tensor(QUANTILES, dtype=levels.dtype)  # in the levels' precision, not float32
    diff = actual.unsqueeze(-1) - levels
    return torch.maximum(q * diff, (q - 1) * diff).mean()


@dataclass(frozen=True)
class Trained:
    net: QuantileMLP
    epochs: int
    curve: tuple[float, ...]  # inner pinball after each epoch (empty for a final fit)


def _batches(n: int, generator: torch.Generator) -> list[torch.Tensor]:
    order = torch.randperm(n, generator=generator)
    return [order[i : i + BATCH] for i in range(0, n, BATCH)]


def train(
    x: np.ndarray,
    y: np.ndarray,
    settings: Mapping[str, Any],
    seed: int,
    *,
    epochs: int | None = None,
    inner_days: int = INNER_DAYS,
    max_epochs: int = MAX_EPOCHS,
    patience: int = PATIENCE,
) -> Trained:
    """One network on scaled days `x` (days x inputs) and prices `y` (days x 24), rows in
    date order. Without `epochs`: early stopping, training on all but the last `inner_days`
    rows and keeping the epoch with the lowest pinball loss on them (the first one on a tie,
    test T-135). With `epochs`: that many epochs on every row. Same seed, same network
    (test T-134)."""
    torch.set_num_threads(THREADS)
    torch.manual_seed(seed)
    generator = torch.Generator().manual_seed(seed)
    net = QuantileMLP(
        x.shape[1], int(settings["layers"]), int(settings["width"]), float(settings["dropout"])
    )
    optimiser = torch.optim.AdamW(
        net.parameters(),
        lr=float(settings["learning_rate"]),
        weight_decay=float(settings["weight_decay"]),
    )
    tx = torch.tensor(x, dtype=torch.float32)
    ty = torch.tensor(y, dtype=torch.float32)
    if epochs is not None:
        fit_x, fit_y, check = tx, ty, None
        rounds = epochs
    else:
        cut = x.shape[0] - inner_days
        fit_x, fit_y, check = tx[:cut], ty[:cut], (tx[cut:], ty[cut:])
        rounds = max_epochs
    best, best_epoch, best_state = float("inf"), 0, None
    curve: list[float] = []
    for epoch in range(1, rounds + 1):
        net.train()
        for batch in _batches(fit_x.shape[0], generator):
            optimiser.zero_grad()
            loss = pinball_loss(net(fit_x[batch]), fit_y[batch])
            loss.backward()  # type: ignore[no-untyped-call]
            optimiser.step()
        if check is None:
            continue
        net.eval()
        with torch.no_grad():
            score = float(pinball_loss(net(check[0]), check[1]))
        curve.append(score)
        if score < best:
            best, best_epoch = score, epoch
            best_state = {k: v.clone() for k, v in net.state_dict().items()}
        elif epoch - best_epoch >= patience:
            break
    if check is not None and best_state is not None:
        net.load_state_dict(best_state)
        rounds = best_epoch
    net.eval()
    return Trained(net, rounds, tuple(curve))


def candidates(n: int = CANDIDATES, seed: int = SEED) -> list[dict[str, Any]]:
    """`n` settings drawn without repetition from the grid, always the same for a seed."""
    names = sorted(GRID)
    every = list(itertools.product(*(GRID[name] for name in names)))
    chosen = random.Random(seed).sample(every, n)  # noqa: S311 (a fixed draw, not a secret)
    return [dict(zip(names, values, strict=True)) for values in chosen]


def tune(x: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    """D-052: the settings with the lowest mean pinball loss on the last 56 days, each
    candidate trained once (first seed) on the days before them, with early stopping."""
    tried = []
    for settings in candidates(CANDIDATES):
        trained = train(x, y, settings, SEEDS[0], max_epochs=MAX_EPOCHS, patience=PATIENCE)
        tried.append((min(trained.curve), settings))
    pinball, settings = min(tried, key=lambda t: (t[0], sorted(t[1].items())))
    return {
        "settings": settings,
        "inner_pinball": round(pinball, 6),
        "inner_days": INNER_DAYS,
        "candidates": len(tried),
    }


# ---------------------------------------------------------------- the recipe


@dataclass(frozen=True)
class MlpModel:
    tuning: Mapping[str, Any]
    nets: tuple[QuantileMLP, ...]
    scaling: Scaling | None
    inputs: list[str]
    profile: QuarterProfile
    plan_has_forecasts: bool
    extended: bool

    def levels(self, matrix: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """For the days of `matrix`: the mean of the networks (days x 24 x 7, EUR/MWh) and
        the median of each network (days x 24 x seeds); NaN where an input is missing."""
        n = matrix.height
        if self.scaling is None or not self.nets:
            return np.full((n, HOURS, len(QUANTILES)), np.nan), np.full(
                (n, HOURS, len(MEMBERS)), np.nan
            )
        x = matrix.select(self.inputs).to_numpy().astype(float)
        missing = np.isnan(x).any(axis=1)
        scaled = torch.tensor(self.scaling.inputs(np.nan_to_num(x)), dtype=torch.float32)
        outputs = []
        with torch.no_grad():
            for net in self.nets:
                net.eval()  # dropout off when forecasting (test T-134)
                raw = net(scaled).numpy().astype(float)
                outputs.append(self.scaling.back(raw))
        stacked = np.stack(outputs)  # seeds x days x 24 x 7
        mean = stacked.mean(axis=0)
        members = np.moveaxis(stacked[..., MEDIAN], 0, -1)
        mean[missing] = np.nan
        members[missing] = np.nan
        return mean, members

    def _hourly(self, rows: pl.DataFrame) -> pl.DataFrame:
        matrix = input_frame(rows, self.plan_has_forecasts, self.extended)
        mean, members = self.levels(matrix)
        days = matrix.get_column("delivery_day").to_list()
        out = pl.DataFrame(
            {
                "delivery_day": [d for d in days for _ in range(HOURS)],
                "hour": [h for _ in days for h in range(HOURS)],
            },
            schema={"delivery_day": pl.Date, "hour": pl.Int8},
        )
        flat = mean.reshape(-1, len(QUANTILES))
        seeds = members.reshape(-1, len(MEMBERS))
        return out.with_columns(
            *[pl.Series(c, flat[:, i]) for i, c in enumerate(COLUMNS)],
            *[pl.Series(m, seeds[:, i]) for i, m in enumerate(MEMBERS)],
            prediction=pl.Series(flat[:, MEDIAN]),
        ).with_columns(pl.col([*COLUMNS, *MEMBERS, "prediction"]).fill_nan(None))

    def predict(self, rows: pl.DataFrame) -> pl.Series:
        point, _ = quarters.back_to_periods(rows, self._hourly(rows), self.profile)
        return point

    def predict_quantiles(self, rows: pl.DataFrame) -> pl.DataFrame:
        hourly = self._hourly(rows)
        _, levels = quarters.back_to_periods(rows, hourly, self.profile)
        if levels is None:  # pragma: no cover (the hourly table always has the levels)
            raise ValueError("the network lost its quantile columns")
        offset = self.profile.shift(rows)
        members = quarters.to_periods(rows, hourly, list(MEMBERS))
        return levels.with_columns(*[(members.get_column(m) + offset).alias(m) for m in MEMBERS])


@dataclass(frozen=True)
class Mlp:
    """The quantile network of D-050 with the inputs of D-051, trained as D-052 says."""

    name: str
    window: Window
    extended: bool
    refit_every: int = REFIT_EVERY
    retune_every: int = RETUNE_EVERY

    def params(self) -> dict[str, Any]:
        return {
            "model": "quantile MLP written in PyTorch (24 hours x 7 levels per day)",
            "inputs": "LEAR's plus gas, holidays, wind and solar apart, month and regimes"
            if self.extended
            else "LEAR's: prices T-1, T-2, T-3, T-7; demand and wind+solar forecasts T, T-1, "
            "T-7; weekday",
            "crossing": "impossible: median plus positive distances",
            "loss": "mean pinball over the seven levels",
            "optimiser": "AdamW",
            "batch": BATCH,
            "grid": GRID,
            "candidates": CANDIDATES,
            "inner_days": INNER_DAYS,
            "patience": PATIENCE,
            "max_epochs": MAX_EPOCHS,
            "seeds": list(SEEDS),
            "torch": torch.__version__,
            "quarter_profile": f"{quarters.PROFILE_DAYS} days, at least "
            f"{quarters.PROFILE_MIN_DAYS} (D-044)",
        }

    def audit_tuning(self) -> dict[str, Any]:
        """Fixed settings and a short training for the leak audit."""
        return {"settings": AUDIT_SETTINGS, "max_epochs": AUDIT_MAX_EPOCHS}

    def fit(self, train_rows: pl.DataFrame, tuning: Mapping[str, Any] | None) -> MlpModel:
        plan = has_forecasts(train_rows)
        inputs = input_names(plan, self.extended)
        complete = input_frame(train_rows, plan, self.extended).drop_nulls([*inputs, *TARGETS])
        complete = complete.sort("delivery_day")
        profile = QuarterProfile.fit(train_rows)
        if complete.height < INNER_DAYS + MIN_FIT_DAYS:
            kept = dict(tuning) if tuning is not None else {"settings": None}
            described = {**kept, **profile.describe()}
            return MlpModel(described, (), None, inputs, profile, plan, self.extended)
        x = complete.select(inputs).to_numpy().astype(float)
        y = complete.select(TARGETS).to_numpy().astype(float)
        scaling = Scaling.fit(inputs, x, y)
        sx, sy = scaling.inputs(x), scaling.prices(y)
        has_settings = tuning is not None and tuning.get("settings") is not None
        chosen: dict[str, Any] = (
            dict(tuning) if tuning is not None and has_settings else tune(sx, sy)
        )
        settings: Mapping[str, Any] = chosen["settings"]
        max_epochs = int(chosen.get("max_epochs", MAX_EPOCHS))
        nets, epochs = [], []
        for seed in SEEDS:
            stopped = train(sx, sy, settings, seed, max_epochs=max_epochs, patience=PATIENCE)
            final = train(sx, sy, settings, seed, epochs=stopped.epochs)
            nets.append(final.net)
            epochs.append(stopped.epochs)
        described = {**chosen, "epochs": epochs, **profile.describe()}
        return MlpModel(described, tuple(nets), scaling, inputs, profile, plan, self.extended)


def mlp_recipes() -> list[Mlp]:
    """D-051's two sets of inputs, on the longest window (the network needs days)."""
    start = Expanding(FIRST_FEATURE_DAY)
    return [
        Mlp("mlp_lear_inputs_from_2019", start, extended=False),
        Mlp("mlp_extended_from_2019", start, extended=True),
    ]
