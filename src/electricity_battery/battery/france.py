"""The France ablation (D-097): is the champion better with the French group of features?

The challenger is the champion of each plan (`registry.forecaster.FORECASTERS`) with its
LightGBM member swapped for the same recipe with the French group (`*_france`), combined,
calibrated and turned into plans exactly as the champion. It is judged as a challenger by
the rule of D-068 on the validation year, before any shadow: the euros of the two paired on
the same days, the MAE, the 80 % coverage of the calibrated run and the model tests of
D-056 (test T-334, T-336). Nothing here changes the champion: a challenger that passes
still needs its shadow days (D-068) and the live registry is not touched.
"""

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

import polars as pl

from electricity_battery.battery import promotion
from electricity_battery.registry import rules
from electricity_battery.registry.forecaster import FORECASTERS

SUFFIX = "_france"
COMBINATION = "combination_with_mlp_france"
PERIOD = "validation"  # D-039: the test year chooses nothing


class FranceError(RuntimeError):
    """The ablation cannot be judged with the runs at hand."""


def champion(plan: str) -> str:
    """The champion's combination of `plan`."""
    return FORECASTERS[plan].name


def members(plan: str) -> tuple[str, ...]:
    """The champion's members of `plan` with LightGBM swapped for its French version."""
    out = tuple(m + SUFFIX if m.startswith("lightgbm_") else m for m in FORECASTERS[plan].members)
    if out == FORECASTERS[plan].members:
        raise FranceError(f"the champion of {plan} has no LightGBM member to swap")
    return out


def judge(
    days: pl.DataFrame,
    mae: Mapping[str, float],
    coverage: Mapping[str, float],
    model_tests: Mapping[str, bool],
    plan: str,
) -> dict[str, Any]:
    """D-068's verdict on the French combination against the champion of `plan`, from a
    euro run with the two (`days`) and their MAE, coverage and model-test verdicts."""
    names = {champion(plan), COMBINATION}
    if not names <= set(days["strategy"].unique().to_list()):
        raise FranceError(f"the euro run lacks {sorted(names)}")
    found = {c.name: c for c in promotion.candidates(days, mae, coverage, model_tests)}
    evidence = promotion.challenger_evidence(days, found[COMBINATION], found[champion(plan)])
    verdict, reasons = rules.challenger_verdict(evidence)
    return {
        "plan": plan,
        "period": PERIOD,
        "champion": champion(plan),
        "challenger": COMBINATION,
        "members": {"champion": list(FORECASTERS[plan].members), "challenger": list(members(plan))},
        "candidates": {n: asdict(c) for n, c in found.items() if n in names},
        "evidence": asdict(evidence),
        "verdict": verdict,
        "reasons": reasons,
    }


def _percent(share: float) -> str:
    return f"{100 * share:.1f} %"


def cells(summary: Mapping[str, Any]) -> list[list[str]]:
    """The table of docs/france.md for one plan, from the saved summary (test T-336): euros
    per day, MAE, 80 % coverage and model tests without and with France, and the difference
    with its interval and D-068's verdict."""
    without = summary["candidates"][summary["champion"]]
    with_france = summary["candidates"][summary["challenger"]]
    evidence = summary["evidence"]

    def row(label: str, c: Mapping[str, Any]) -> list[str]:
        tests = "passed" if c["model_tests_passed"] else "failed"
        return [label, f"{c['euros_per_day']:.2f}", f"{c['mae']:.2f}",
                _percent(c["coverage_80"]), tests]  # fmt: skip

    return [
        row("without France (champion)", without),
        row("with France", with_france),
        [
            "difference",
            f"{evidence['euros_gain']:+.2f} [{evidence['euros_low']:.2f}; "
            f"{evidence['euros_high']:.2f}]",
            f"{with_france['mae'] - without['mae']:+.2f}",
            "",
            str(summary["verdict"]),
        ],
    ]


def lightgbm_cells(summary: Mapping[str, Any]) -> list[str]:
    """The MAE of the LightGBM member alone without and with France, for docs/france.md."""
    (without, a), (with_france, b) = summary["lightgbm_mae"].items()
    return [f"`{without}`", f"{a:.2f}", f"`{with_france}`", f"{b:.2f}", f"{b - a:+.2f}"]
