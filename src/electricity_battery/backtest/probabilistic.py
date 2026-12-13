"""Quantile forecasts (D-043): the seven levels every probabilistic recipe forecasts, and
how they are scored.

A quantile q is the price the actual one stays below with probability q. The pinball loss
of a level punishes being short by q per euro and being over by 1 - q per euro, so the
value that loses least on average is the true quantile. Coverage checks honesty: the 10 %
to 90 % interval should hold the actual price 80 % of the time.
"""

from itertools import pairwise

import polars as pl

QUANTILES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
INTERVALS = {50: (0.25, 0.75), 80: (0.10, 0.90), 90: (0.05, 0.95)}


def column(level: float) -> str:
    """The column of a level: q05, q10, q25, q50, q75, q90, q95."""
    return f"q{round(level * 100):02d}"


COLUMNS = tuple(column(q) for q in QUANTILES)
# Optional flag a model may add: its levels crossed and were put in order (test T-119).
REORDERED = "quantiles_reordered"
# Point forecasts of the members of an ensemble (one per seed of the network, D-052), kept
# next to the forecast so the spread between members is measured (test T-137).
MEMBER_PREFIX = "member_"


def pinball(forecast: pl.Expr, actual: pl.Expr, level: float) -> pl.Expr:
    """Pinball loss of one level, per row."""
    diff = actual - forecast
    return pl.when(diff >= 0).then(level * diff).otherwise((level - 1) * diff)


def check(frame: pl.DataFrame) -> str | None:
    """Why a table of quantile forecasts is not acceptable, or None: NaN or infinite values,
    or levels that cross (a lower level above a higher one)."""
    values = frame.select(COLUMNS)
    finite = values.select(pl.all().is_finite() | pl.all().is_null()).to_numpy().all()
    if not finite:
        return "quantile forecasts that are NaN or infinite"
    for low, high in pairwise(COLUMNS):
        crossing = frame.filter(pl.col(low) > pl.col(high))
        if crossing.height:
            return f"{crossing.height} periods where {low} is above {high} (crossing quantiles)"
    return None
