"""Is one recipe better than another by more than noise (step 3.3)? The Diebold-Mariano test.

Two runs over the same days give two daily losses. Their difference d_t = loss of the
candidate minus loss of the reference has a mean; the test asks whether that mean is below
zero by more than its day-to-day spread allows. The loss of a day is the mean absolute
error of its periods, weighted by minutes (so one number per day, as in Lago et al. 2021,
section 5.1: the "multivariate" test on the 24 prices of a day), or the mean pinball loss
of the seven levels for quantile forecasts (D-043).

Statistic, for forecasts one day ahead (horizon h = 1, so no autocovariance terms):

    DM = mean(d) / sqrt(var(d) / n),  var with divisor n (Diebold and Mariano 1995)

Harvey, Leybourne and Newbold (1997) correct it for small samples and compare it with a
Student t of n - 1 degrees of freedom:

    DM* = DM * sqrt((n + 1 - 2h + h(h - 1) / n) / n) = DM * sqrt((n - 1) / n) for h = 1

The p-value is one-sided: the chance of a mean difference this negative if the two recipes
were equally good. Below 0.05 the candidate is better than the reference (test T-122).
"""

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl
from scipy import stats  # type: ignore[import-untyped]

from electricity_battery.backtest import probabilistic

LOSSES = ("mae", "pinball")
SIGNIFICANCE = 0.05
HORIZON = 1


class CompareError(ValueError):
    """The two runs cannot be compared (different plans, periods or no common days)."""


@dataclass(frozen=True)
class DmResult:
    loss: str
    days: int
    candidate_loss: float
    reference_loss: float
    mean_difference: float
    statistic: float
    p_value: float
    better: bool

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def daily_loss(predictions: pl.DataFrame, loss: str = "mae") -> pl.DataFrame:
    """One row per delivery day with its loss, weighted by the minutes of its periods. Only
    periods with an actual price and a forecast count; a day with none is left out."""
    if loss not in LOSSES:
        raise CompareError(f"unknown loss {loss!r}; known: {', '.join(LOSSES)}")
    actual = pl.col("target_price")
    if loss == "mae":
        scored = predictions.filter(actual.is_not_null(), pl.col("prediction").is_not_null())
        per_period = (pl.col("prediction") - actual).abs()
    else:
        missing = [c for c in probabilistic.COLUMNS if c not in predictions.columns]
        if missing:
            raise CompareError(f"the run has no quantile forecasts (missing {missing})")
        scored = predictions.filter(
            actual.is_not_null(), *[pl.col(c).is_not_null() for c in probabilistic.COLUMNS]
        )
        per_period = pl.sum_horizontal(
            probabilistic.pinball(pl.col(probabilistic.column(q)), actual, q)
            for q in probabilistic.QUANTILES
        ) / len(probabilistic.QUANTILES)
    w = pl.col("resolution_min").cast(pl.Float64)
    return (
        scored.group_by("delivery_day")
        .agg(loss=(w * per_period).sum() / w.sum())
        .sort("delivery_day")
    )


def diebold_mariano(
    candidate: pl.DataFrame, reference: pl.DataFrame, loss: str = "mae"
) -> DmResult:
    """Test whether `candidate` has a lower daily loss than `reference` (one-sided, with the
    Harvey-Leybourne-Newbold correction). Both are tables of daily_loss; only the days in
    both are used."""
    both = candidate.join(reference, on="delivery_day", suffix="_reference")
    n = both.height
    if n < 2:
        raise CompareError(f"the two runs share {n} scored days; the test needs at least 2")
    d = both.get_column("loss") - both.get_column("loss_reference")
    mean = float(d.mean())  # type: ignore[arg-type]
    variance = float(((d - mean) ** 2).sum()) / n
    if variance == 0:
        statistic = 0.0 if mean == 0 else math.copysign(math.inf, mean)
    else:
        dm = mean / math.sqrt(variance / n)
        h = HORIZON
        statistic = dm * math.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    p_value = float(stats.t.cdf(statistic, df=n - 1))
    return DmResult(
        loss=loss,
        days=n,
        candidate_loss=float(both.get_column("loss").mean()),  # type: ignore[arg-type]
        reference_loss=float(both.get_column("loss_reference").mean()),  # type: ignore[arg-type]
        mean_difference=mean,
        statistic=statistic,
        p_value=p_value,
        better=p_value < SIGNIFICANCE,
    )


def _spec(folder: Path) -> dict[str, object]:
    spec: dict[str, object] = json.loads((folder / "spec.json").read_text())
    return spec


def has_quantiles(folder: Path) -> bool:
    """Whether a run folder holds quantile forecasts (D-043)."""
    names = pl.read_parquet_schema(folder / "predictions.parquet")
    return all(c in names for c in probabilistic.COLUMNS)


def compare_runs(candidate: Path, reference: Path, loss: str = "mae") -> DmResult:
    """Diebold-Mariano test between two run folders of the same plan and period."""
    a, b = _spec(candidate), _spec(reference)
    for key in ("plan", "first", "last"):
        if a.get(key) != b.get(key):
            raise CompareError(f"the runs differ in {key}: {a.get(key)} and {b.get(key)}")
    return diebold_mariano(
        daily_loss(pl.read_parquet(candidate / "predictions.parquet"), loss),
        daily_loss(pl.read_parquet(reference / "predictions.parquet"), loss),
        loss,
    )


def latest_run(root: Path, recipe: str, plan: str, period: str) -> Path:
    """The newest finished run folder of a recipe, plan and period under `root`."""
    found = [
        f
        for f in root.glob(f"{recipe}-{plan}-{period}-*")
        if (f / "summary.json").exists() and _spec(f).get("recipe") == recipe
    ]
    if not found:
        raise CompareError(f"no finished run of {recipe} ({plan}, {period}) in {root}")
    return max(found, key=lambda f: (f / "summary.json").stat().st_mtime)
