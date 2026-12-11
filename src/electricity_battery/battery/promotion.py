"""Step 4.5: the promotion rules of the pair forecast and strategy (D-068), the first champion
(D-069) and the one run on the test period (docs/promotion.md).

The strategy is the point plan of step 4.1 (D-067); a forecast is judged by the euros its
plans earn. Evidence comes from what earlier steps computed and saved, never typed in: the
euro run of step 4.3 (paired days, MAE), each forecast's calibrated run with the window of
D-069 (the share of the time its 80 % interval held the price) and the model tests of D-056.

- **First champion** (T-233, T-234): with no champion yet, a forecast is eligible when it
  earns more than the best baseline by more than noise and meets the requirements of
  D-068; the eligible forecast with the most euros becomes champion. None eligible: no
  champion, with the reasons.
- **Challenger** (T-231, T-235): `registry.rules.challenger_verdict` on evidence built here.
- **Final run** (T-236, T-237): the champion, its members, the baselines and the ceiling on
  the test period, once; a second run refuses to write over the first.
"""

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl

from electricity_battery.battery import baselines, euros
from electricity_battery.registry import rules

WINDOW = 182  # D-069: the calibration window of the champion
BATTERY = "reference"
BASELINES = ("fixed_rule", "naive", "mean7")  # step 4.2, without the ceiling


class PromotionError(RuntimeError):
    """The promotion cannot be judged with what is at hand, or the test was already used."""


@dataclass(frozen=True)
class Candidate:
    """What the first champion's rule reads about one forecast."""

    name: str
    days: int
    euros_per_day: float
    best_baseline: str
    baseline_gain: float
    baseline_low: float
    baseline_high: float
    mae: float
    coverage_80: float
    model_tests_passed: bool


def best_baseline(days: pl.DataFrame, battery: str = BATTERY) -> str:
    """The baseline strategy of step 4.2 with the most euros per day in a euro run."""
    mine = days.filter((pl.col("battery") == battery) & pl.col("strategy").is_in(BASELINES))
    if mine.is_empty():
        raise PromotionError("the euro run has no baseline strategy")
    means = mine.group_by("strategy").agg(pl.col("euros").mean()).sort("euros", descending=True)
    return str(means["strategy"][0])


def candidates(
    days: pl.DataFrame,
    mae: Mapping[str, float],
    coverage: Mapping[str, float],
    model_tests: Mapping[str, bool],
    battery: str = BATTERY,
) -> list[Candidate]:
    """The evidence of every forecast of a euro run (`days`, one row per battery, strategy
    and day), with its MAE, calibrated 80 % coverage and model-test verdict by name."""
    baseline = best_baseline(days, battery)
    names = [s for s in days["strategy"].unique(maintain_order=True).to_list()
             if s not in baselines.STRATEGIES]  # fmt: skip
    if not names:
        raise PromotionError("the euro run has no forecast")
    out = []
    for name in names:
        missing = [what for what, table in (("MAE", mae), ("coverage", coverage),
                   ("model tests", model_tests)) if name not in table]  # fmt: skip
        if missing:
            raise PromotionError(f"{name}: no {', '.join(missing)}")
        pair = euros.paired(days, name, baseline, battery)
        mine = days.filter((pl.col("battery") == battery) & (pl.col("strategy") == name))
        out.append(
            Candidate(
                name=name,
                days=pair.days,
                euros_per_day=float(mine["euros"].to_numpy().mean()),
                best_baseline=baseline,
                baseline_gain=pair.mean,
                baseline_low=pair.low,
                baseline_high=pair.high,
                mae=float(mae[name]),
                coverage_80=float(coverage[name]),
                model_tests_passed=bool(model_tests[name]),
            )
        )
    return out


def first_champion(found: Sequence[Candidate]) -> tuple[str | None, list[dict[str, object]]]:
    """The first champion (D-069): among the forecasts that beat the best baseline by more
    than noise and meet D-068's requirements, the one with the most euros; `None` when no
    forecast is eligible. Each forecast's row says why it is or is not eligible."""
    rows = []
    for c in found:
        reasons = rules.requirements(c.days, c.coverage_80, c.model_tests_passed)
        if not c.baseline_low > 0:
            reasons.insert(
                0,
                f"against {c.best_baseline} {c.baseline_gain:+.2f} EUR/day, interval "
                f"[{c.baseline_low:.2f}; {c.baseline_high:.2f}] not above 0",
            )
        rows.append({**asdict(c), "eligible": not reasons, "reasons": reasons})
    eligible = [r for r in rows if r["eligible"]]
    if not eligible:
        return None, rows
    best = max(eligible, key=lambda r: float(r["euros_per_day"]))
    return str(best["name"]), rows


def challenger_evidence(
    days: pl.DataFrame,
    challenger: Candidate,
    champion: Candidate,
    *,
    shadow_days: int = 0,
    shadow_euros_high: float = math.inf,
    battery: str = BATTERY,
) -> rules.ChallengerEvidence:
    """D-068's evidence for `challenger` against `champion` from a euro run: their euros
    paired on the same days, their MAE, the challenger's coverage and model tests, and the
    shadow (none before phase F6)."""
    pair = euros.paired(days, challenger.name, champion.name, battery)
    return rules.ChallengerEvidence(
        days=pair.days,
        euros_gain=pair.mean,
        euros_low=pair.low,
        euros_high=pair.high,
        challenger_mae=challenger.mae,
        champion_mae=champion.mae,
        coverage_80=challenger.coverage_80,
        model_tests_passed=challenger.model_tests_passed,
        shadow_days=shadow_days,
        shadow_euros_high=shadow_euros_high,
    )


def judge(
    days: pl.DataFrame,
    mae: Mapping[str, float],
    coverage: Mapping[str, float],
    model_tests: Mapping[str, bool],
) -> dict[str, object]:
    """The first champion of a euro run and, against it, the verdict of every other forecast
    as a challenger (before any shadow): everything docs/promotion.md shows for a plan."""
    found = candidates(days, mae, coverage, model_tests)
    champion, rows = first_champion(found)
    verdicts = []
    if champion is not None:
        by_name = {c.name: c for c in found}
        for c in found:
            if c.name == champion:
                continue
            evidence = challenger_evidence(days, c, by_name[champion])
            verdict, reasons = rules.challenger_verdict(evidence)
            verdicts.append({**asdict(evidence), "challenger": c.name, "verdict": verdict,
                             "reasons": reasons})  # fmt: skip
    return {
        "champion": champion,
        "best_baseline": found[0].best_baseline,
        "candidates": rows,
        "challengers": verdicts,
        "rules": {
            "evaluation_days": rules.EVALUATION_DAYS,
            "mae_margin": rules.MAE_MARGIN,
            "coverage_80": list(rules.COVERAGE_80),
            "shadow_days": rules.SHADOW_DAYS,
            "window": WINDOW,
        },
    }


def save_json(summary: Mapping[str, object], target: Path) -> Path:
    """Write `summary.json` in `target` (last, as every saved run, D-065)."""
    target.mkdir(parents=True, exist_ok=True)
    text = json.dumps(summary, indent=2, default=str) + "\n"
    (target / "summary.json").write_text(text, encoding="utf-8")
    return target


# ---------------------------------------------------------------- the one run on the test period


def final_target(folder: Path, plan: str) -> Path:
    """Where the one run on the test period is kept; it must not exist yet (T-236)."""
    target = folder / f"test_{plan}"
    if (target / "summary.json").exists():
        raise PromotionError(
            f"the test period was already used for the {plan} plan ({target}): it is used "
            "once (D-039); to run it again the folder has to be removed by hand"
        )
    return target


def final_report(
    run: euros.EuroRun, champion: str, coverage_80: float, members: Sequence[str]
) -> dict[str, object]:
    """What the one run on the test period says: euros of every strategy, the MAE of the
    champion and its members, the champion's calibrated coverage, and the champion against
    each baseline, paired."""
    table = euros.mae_and_euros(run.plans, run.days)
    pairs = [euros.paired(run.days, champion, b) for b in BASELINES]
    return {
        "period": run.period,
        "first": str(run.days["delivery_day"].min()),
        "last": str(run.days["delivery_day"].max()),
        "days": run.days["delivery_day"].n_unique(),
        "excluded_days": run.excluded,
        "sources": run.sources,
        "champion": champion,
        "members": list(members),
        "coverage_80": coverage_80,
        "strategies": euros.summarise(run.days).to_dicts(),
        "mae_and_euros": table.to_dicts(),
        "paired": [{**p.__dict__, "clear": p.clear} for p in pairs],
    }


def save_final(run: euros.EuroRun, summary: Mapping[str, object], target: Path) -> Path:
    """Write the final run: days.parquet, plans.parquet, then summary.json."""
    target.mkdir(parents=True, exist_ok=True)
    run.days.write_parquet(target / "days.parquet")
    run.plans.write_parquet(target / "plans.parquet")
    return save_json(summary, target)
