"""Scenarios of the whole next day from calibrated quantiles (step 3.5, D-055).

The battery (phase 4) needs whole days, not one range per period: whether the price of
21:00 is high depends on whether 20:00 was. A scenario keeps that link with an empirical
copula. For each past day of the window, its PIT vector says where the actual price fell
inside that day's quantiles, period by period (0.10 at the P10, 0.30 between the P25 and the
median). Within each period the pool's values are replaced by their ranks, spread evenly
between 0 and 1 ((rank - 0.5) / days): the scenarios keep how the past days moved together,
not whether they fell high or low (a pool of days above their medians would otherwise push
every scenario up; seen in November 2025, E-043). Applying a past day's ranked vector to
tomorrow's quantiles gives a day shaped like that one, on tomorrow's levels. 100 scenarios
draw past days with replacement, with a seed made from the base seed and the date, so one
day can be generated again alone (test T-150).

Between levels the quantile curve is linear. Beyond the P5 and the P95 it goes on in a
straight line that reaches 1.5 times the last gap at 0 and 1 (from the P5 down to
P5 - 1.5 * (P10 - P5)); a past price beyond that end gets 0 or 1, so a scenario never goes
past it (test T-148: a known limit, extreme spikes are cut).

Days are matched by local clock time (test T-149): a period of tomorrow takes the mean of
the PIT values of the past day's periods that overlap it (an hourly past day gives its hour's
value to the four quarters); the second 02:00 of an October day matches the second one, or
the only one; a period the past day lacks (the 02:00 of a spring day) takes the value of the
last period before it.

The energy score and the variogram score (p = 0.5) rate a day's scenarios against what
happened; both are 0 when every scenario is the actual day (test T-152).
"""

from collections.abc import Sequence
from datetime import date

import numpy as np
import polars as pl
from scipy import stats  # type: ignore[import-untyped]

from electricity_battery.backtest import probabilistic

N_SCENARIOS = 100
SEED = 2026
TAIL = 1.5
VARIOGRAM_P = 0.5
LEVELS = np.array(probabilistic.QUANTILES)
METHODS = ("empirical_copula", "independent", "comonotone", "error_days")
MADRID = "Europe/Madrid"


def curve(quantiles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The probabilities and prices of the quantile curve of each period, tails included:
    arrays of shape (periods, 9), probabilities 0, the 7 levels, 1."""
    q = np.asarray(quantiles, dtype=float)
    low = q[:, 0] - TAIL * (q[:, 1] - q[:, 0])
    high = q[:, -1] + TAIL * (q[:, -1] - q[:, -2])
    prices = np.column_stack([low, q, high])
    probs = np.concatenate([[0.0], LEVELS, [1.0]])
    return np.broadcast_to(probs, prices.shape), prices


def _interp_rows(x: np.ndarray, xp: np.ndarray, fp: np.ndarray) -> np.ndarray:
    """np.interp row by row, vectorised: `x` (k, rows), `xp` and `fp` (rows, points), `xp`
    non-decreasing; values beyond the ends take the end values."""
    rows = x.shape[1]
    points = xp.shape[1]
    # index of the segment: how many points are at or below x, kept inside 1..points-1
    idx = (xp[None, :, :] <= x[:, :, None]).sum(axis=2)
    idx = np.clip(idx, 1, points - 1)
    r = np.arange(rows)[None, :]
    x0, x1 = xp[r, idx - 1], xp[r, idx]
    f0, f1 = fp[r, idx - 1], fp[r, idx]
    span = x1 - x0
    safe = np.where(span > 0, span, 1.0)
    t = np.where(span > 0, (x - x0) / safe, 0.0)
    out = f0 + np.clip(t, 0.0, 1.0) * (f1 - f0)
    out = np.where(x <= xp[r, 0], fp[r, 0], out)
    return np.asarray(np.where(x >= xp[r, -1], fp[r, -1], out), dtype=float)


def pit(quantiles: np.ndarray, actual: np.ndarray) -> np.ndarray:
    """Where each actual price fell inside its period's curve, between 0 and 1 (0 or 1
    beyond the ends of the tails)."""
    probs, prices = curve(quantiles)
    y = np.asarray(actual, dtype=float)[None, :]
    return np.asarray(_interp_rows(y, prices, np.ascontiguousarray(probs))[0], dtype=float)


def inverse(quantiles: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Prices for PIT values `u` (scenarios x periods) on the curve of each period."""
    probs, prices = curve(quantiles)
    u = np.atleast_2d(np.asarray(u, dtype=float))
    return _interp_rows(u, np.ascontiguousarray(probs), prices)


# ---------------------------------------------------------------- matching by local time


def clock(starts: pl.Series, minutes: pl.Series) -> np.ndarray:
    """Each period as (local start in minutes since midnight, local end, fold), where fold
    is 1 for the second occurrence of a local time on an October day."""
    local = starts.dt.convert_time_zone(MADRID)
    start = (local.dt.hour().cast(pl.Int64) * 60 + local.dt.minute().cast(pl.Int64)).to_numpy()
    length = minutes.cast(pl.Int64).to_numpy()
    fold = np.zeros(len(start), dtype=np.int64)
    seen: set[int] = set()
    for i, s in enumerate(start):
        fold[i] = 1 if int(s) in seen else 0
        seen.add(int(s))
    return np.column_stack([start, start + length, fold])


_ALIGNMENTS: dict[tuple[bytes, bytes], np.ndarray] = {}


def alignment(past_clock: np.ndarray, today_clock: np.ndarray) -> np.ndarray:
    """The matrix (today's periods x the past day's periods) that carries a past day's
    values to today's periods (see the module notes); kept, as most days share a layout."""
    key = (past_clock.tobytes(), today_clock.tobytes())
    cached = _ALIGNMENTS.get(key)
    if cached is not None:
        return cached
    matrix = np.zeros((len(today_clock), len(past_clock)))
    for i, (start, end, fold) in enumerate(today_clock):
        overlap = (past_clock[:, 0] < end) & (past_clock[:, 1] > start)
        same_fold = overlap & (past_clock[:, 2] == fold)
        chosen = same_fold if same_fold.any() else overlap & (past_clock[:, 2] == 0)
        if not chosen.any():
            chosen = overlap
        if not chosen.any():
            before = np.flatnonzero(past_clock[:, 0] < start)
            chosen = np.zeros(len(past_clock), dtype=bool)
            chosen[before[-1] if before.size else 0] = True
        matrix[i, chosen] = 1.0 / chosen.sum()
    _ALIGNMENTS[key] = matrix
    return matrix


def align(past: np.ndarray, past_clock: np.ndarray, today_clock: np.ndarray) -> np.ndarray:
    """The past day's values carried to today's periods (see the module notes)."""
    return np.asarray(alignment(past_clock, today_clock) @ np.asarray(past, dtype=float))


# ---------------------------------------------------------------- generation


def ranked(pool: Sequence[np.ndarray]) -> list[np.ndarray]:
    """The pool's PIT values replaced, period by period, by their ranks among the pool's
    days, spread evenly in (0, 1): ties share the mean rank."""
    if not pool:
        return []
    values = np.vstack(pool)
    ranks = stats.rankdata(values, axis=0, method="average")
    return list((ranks - 0.5) / values.shape[0])


def rng_for(day: date, seed: int = SEED) -> np.random.Generator:
    return np.random.default_rng([seed, day.toordinal()])


def draw(
    day: date,
    quantiles: np.ndarray,
    pool: Sequence[np.ndarray],
    n: int = N_SCENARIOS,
    seed: int = SEED,
    method: str = "empirical_copula",
    median_errors: Sequence[np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """`n` scenarios (n x periods) for `day` and the index in `pool` each one came from.
    `pool`: the aligned PIT vectors of the past days; `median_errors`: their aligned errors
    against the median, for the `error_days` comparison only."""
    rng = rng_for(day, seed)
    periods = quantiles.shape[0]
    picks = rng.integers(0, len(pool), n) if pool else np.zeros(n, dtype=np.int64)
    if method == "empirical_copula":
        spread = ranked(pool)
        u = np.vstack([spread[k] for k in picks])
        return inverse(quantiles, u), picks
    if method == "independent":
        return inverse(quantiles, rng.uniform(size=(n, periods))), picks
    if method == "comonotone":
        return inverse(quantiles, np.repeat(rng.uniform(size=(n, 1)), periods, axis=1)), picks
    if method == "error_days":
        if median_errors is None:
            raise ValueError("error_days needs the past errors")
        median = quantiles[:, probabilistic.QUANTILES.index(0.5)]
        return median + np.vstack([median_errors[k] for k in picks]), picks
    raise ValueError(f"unknown method {method!r}; the methods are {METHODS}")


# ---------------------------------------------------------------- scores


def energy_score(scenarios: np.ndarray, actual: np.ndarray) -> float:
    """Mean distance from the scenarios to the actual day minus half the mean distance
    between two scenarios (all pairs): lower is better."""
    s = np.asarray(scenarios, dtype=float)
    y = np.asarray(actual, dtype=float)
    to_actual = np.linalg.norm(s - y, axis=1).mean()
    between = np.linalg.norm(s[:, None, :] - s[None, :, :], axis=2).mean()
    return float(to_actual - 0.5 * between)


def variogram_score(scenarios: np.ndarray, actual: np.ndarray, p: float = VARIOGRAM_P) -> float:
    """Sum over pairs of periods of (|y_i - y_j|^p - mean over scenarios |s_i - s_j|^p)^2:
    whether the scenarios move between periods like the actual day. Lower is better."""
    s = np.asarray(scenarios, dtype=float)
    y = np.asarray(actual, dtype=float)
    i, j = np.triu_indices(len(y), 1)
    actual_part = np.abs(y[i] - y[j]) ** p
    scenario_part = (np.abs(s[:, i] - s[:, j]) ** p).mean(axis=0)
    return float(((actual_part - scenario_part) ** 2).sum())
