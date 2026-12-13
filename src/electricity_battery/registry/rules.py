"""The rules of D-061 and D-068 as code, with no MLflow: gates, challenger, rollback and clean-up.

- **Gates** (test T-173): a new version of the champion's recipe becomes champion on its own
  only if it loads by its number, has the champion's signature, forecasts the next day with
  no gaps and levels in order, and stays within `DISTANCE_LIMIT` EUR/MWh of the champion's
  forecast on average. They catch a broken refit; quality is judged by the backtest of the
  recipe (fresh models beat old ones by more than noise: step 3.7, `docs/backtest.md`).
- **Challenger** (D-068, test T-231): a new recipe becomes champion when, over a year of
  backtest days not used to choose it, it earns more euros than the champion by more than
  noise, errs at most 5 % more, holds its 80 % interval 77 to 83 % of the time and passes the
  model tests of D-056, and then does not lose euros clearly in `SHADOW_DAYS` days of shadow.
  It replaces D-061's rule on the MAE: euros decide (D-005).
- **Rollback** (test T-175): back to the champion before the current one, never to a version
  that was not champion; two rollbacks go back two champions.
- **Clean-up** (test T-177): versions older than `KEEP_DAYS` go, except the champion, the
  challenger and the versions a rollback went back to.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import polars as pl

from electricity_battery.backtest import probabilistic
from electricity_battery.registry.forecaster import Forecaster

DISTANCE_LIMIT = 25.0  # EUR/MWh, mean absolute gap to the champion's forecast
SHADOW_DAYS = 56  # 8 weeks
EVALUATION_DAYS = 365  # D-068: a year of backtest days the challenger was not chosen on
MAE_MARGIN = 0.05  # D-068: at most 5 % above the champion's MAE
COVERAGE_80 = (0.77, 0.83)  # D-068: the calibrated 80 % interval holds 77 to 83 %
KEEP_DAYS = 30

PROMOTE, ROLLBACK, CHALLENGER, KEPT, FREEZE, UNFREEZE, REMOVED = (
    "promote",
    "rollback",
    "challenger",
    "kept",
    "freeze",
    "unfreeze",
    "removed",
)


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    detail: str


def gates(
    load: Callable[[], Forecaster], champion: Forecaster | None, rows: pl.DataFrame
) -> list[Gate]:
    """The gates of a new version on the rows of the next day (D-061). `load` loads it by
    its number; with no champion (the first day) only the first three apply."""
    try:
        candidate = load()
    except Exception as error:  # noqa: BLE001 (any failure to load is the gate's answer)
        return [Gate("loads", False, f"{type(error).__name__}: {error}")]
    out = [Gate("loads", True, f"recipe {candidate.recipe.name}, {len(candidate.parts)} parts")]
    if champion is not None:
        same = dict(candidate.schema) == dict(champion.schema)
        out.append(Gate("signature", same, "same as the champion's" if same else
                        "differs from the champion's"))  # fmt: skip
    try:
        forecast = candidate.predict(rows)
    except Exception as error:  # noqa: BLE001
        out.append(Gate("forecast", False, f"{type(error).__name__}: {error}"))
        return out
    values = forecast.select("prediction", *probabilistic.COLUMNS)
    gaps = values.null_count().sum_horizontal().item()
    problem = None if gaps else probabilistic.check(values)
    if gaps:
        out.append(Gate("forecast", False, f"{gaps} missing values"))
    elif problem:
        out.append(Gate("forecast", False, problem))
    else:
        out.append(Gate("forecast", True, f"{forecast.height} periods, levels in order"))
    if champion is not None and not gaps:
        gap = (forecast["prediction"] - champion.predict(rows)["prediction"]).abs().mean()
        distance = float(gap) if isinstance(gap, int | float) else float("inf")
        detail = f"{distance:.2f} EUR/MWh from the champion (limit {DISTANCE_LIMIT})"
        out.append(Gate("distance", distance <= DISTANCE_LIMIT, detail))
    return out


def passed(results: Sequence[Gate]) -> bool:
    return all(g.passed for g in results)


def same_recipe(a: Mapping[str, str], b: Mapping[str, str]) -> bool:
    """Whether two versions' tags are the same recipe with the same model format."""
    keys = ("plan", "recipe_spec", "model_format")
    return all(a.get(k) == b.get(k) for k in keys)


@dataclass(frozen=True)
class ChallengerEvidence:
    """What the challenger's rule of D-068 reads. The euros compare the challenger's plans
    with the champion's on the same days of an evaluation period it was not chosen on (a
    year of backtest), paired, with the 95 % interval of the block bootstrap of step 4.3;
    the MAE is over the same days; the coverage is that of the challenger's calibrated 80 %
    interval; the shadow is the live comparison of phase F6 (`shadow_euros_high` is the top
    of the interval of the challenger's euros minus the champion's in shadow)."""

    days: int
    euros_gain: float
    euros_low: float
    euros_high: float
    challenger_mae: float
    champion_mae: float
    coverage_80: float
    model_tests_passed: bool
    shadow_days: int
    shadow_euros_high: float


def requirements(days: int, coverage_80: float, model_tests_passed: bool) -> list[str]:
    """The reasons a forecast fails the requirements every champion meets (D-068): a year
    of evaluation days, an honest 80 % interval and the model tests of D-056."""
    reasons = []
    if days < EVALUATION_DAYS:
        reasons.append(f"{days} of {EVALUATION_DAYS} evaluation days")
    if not COVERAGE_80[0] - 1e-9 <= coverage_80 <= COVERAGE_80[1] + 1e-9:
        low, high = COVERAGE_80
        reasons.append(f"80 % interval held {coverage_80:.1%}, outside {low:.0%} to {high:.0%}")
    if not model_tests_passed:
        reasons.append("the model tests of D-056 failed")
    return reasons


def challenger_verdict(e: ChallengerEvidence) -> tuple[str, list[str]]:
    """`promote`, `wait` (too few days in shadow) or `keep` (the champion stays), with every
    reason at once (D-068, test T-231). The challenger must earn more euros than the
    champion by more than noise, err at most `MAE_MARGIN` more, meet the requirements and,
    after `SHADOW_DAYS` days in shadow, not lose euros clearly there."""
    reasons = requirements(e.days, e.coverage_80, e.model_tests_passed)
    if not e.euros_low > 0:
        reasons.insert(
            0,
            f"euros {e.euros_gain:+.2f} EUR/day, interval [{e.euros_low:.2f}; "
            f"{e.euros_high:.2f}] not above 0",
        )
    if e.challenger_mae > (1 + MAE_MARGIN) * e.champion_mae + 1e-9:
        reasons.append(f"MAE {e.challenger_mae:.2f} against the champion's {e.champion_mae:.2f}")
    if e.shadow_days >= SHADOW_DAYS and e.shadow_euros_high < 0:
        reasons.append(
            f"in shadow it loses euros clearly (top of the interval {e.shadow_euros_high:.2f})"
        )
    if reasons:
        return "keep", reasons
    if e.shadow_days < SHADOW_DAYS:
        return "wait", [f"{e.shadow_days} of {SHADOW_DAYS} days in shadow"]
    return "promote", []


def champion_stack(moves: Iterable[Mapping[str, Any]]) -> list[int]:
    """The champions in the order they took over, without the ones a rollback left."""
    stack: list[int] = []
    for move in moves:
        if move["action"] == PROMOTE:
            stack.append(int(move["to"]))
        elif move["action"] == ROLLBACK:
            stack = stack[: stack.index(int(move["to"])) + 1]
    return stack


def rollback_target(moves: Iterable[Mapping[str, Any]], existing: set[int]) -> int | None:
    """The champion before the current one that still exists; None if there is none."""
    stack = champion_stack(moves)
    earlier = [v for v in stack[:-1] if v in existing]
    return earlier[-1] if earlier else None


def pinned(moves: Iterable[Mapping[str, Any]]) -> set[int]:
    """The versions a rollback went back to: the clean-up keeps them."""
    return {int(m["to"]) for m in moves if m["action"] == ROLLBACK}


def to_remove(
    versions: Mapping[int, date], today: date, protected: set[int], keep_days: int = KEEP_DAYS
) -> list[int]:
    """The versions whose decision day is more than `keep_days` before `today`, except the
    protected ones (champion, challenger, pinned)."""
    limit = today - timedelta(days=keep_days)
    return sorted(v for v, day in versions.items() if day < limit and v not in protected)
