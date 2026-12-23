"""Model tests by segment (step 3.6, D-056): is a candidate acceptable in every key part of
the period, not only on average?

A good yearly mean can hide a broken part (the summer, the solar hours, the days with
negative prices). The test cuts the scored periods into 14 segments and asks three things
of the candidate in each:

1. It beats the naive forecasts by more than noise: Diebold-Mariano at 5 % (`compare`), on
   the MAE against the naive daily forecast and on the pinball loss against the naive
   quantiles.
2. It is at most 10 % worse than the best single model in that segment, on the MAE and on
   the pinball loss; between 5 and 10 % worse it only warns. The single models are fixed
   before looking (the calibrated runs of the best recipe of each family): picking the
   reference segment by segment among every recipe would favour the reference.
3. Its 80 % central interval holds the actual price between 70 and 90 % of the time.

A segment with fewer than 30 days is reported but does not decide: its noise is too large.
Everything is weighted by minutes, like the metrics of step 3.1.

The segments:
- the seasons, December counted in the winter that follows (winter 2024-25 is December
  2024 to February 2025);
- working days against weekends and national holidays;
- days with a price at or below 0;
- spike days: the 10 % of the days with the highest daily maximum of the period scored
  (relative, so the same rule holds in the test period);
- night (00:00 to 06:59), solar hours (10:00 to 17:59) and evening (18:00 to 22:59), Madrid
  time;
- hourly days against quarter-hour days;
- and every day.
"""

import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl

from electricity_battery.backtest import compare, metrics, probabilistic

MIN_DAYS = 30
FAIL_MARGIN = 0.10
WARN_MARGIN = 0.05
INTERVAL_80 = (0.70, 0.90)
SPIKE_SHARE = 0.10
NIGHT = (0, 6)
SOLAR = (10, 17)
EVENING = (18, 22)
SEASONS = dict.fromkeys((12, 1, 2), "winter") | dict.fromkeys((3, 4, 5), "spring")
SEASONS |= dict.fromkeys((6, 7, 8), "summer") | dict.fromkeys((9, 10, 11), "autumn")
ALL = "all days"
FAMILIES = ("lear", "lightgbm", "mlp")
NAIVE = "naive_daily"
NAIVE_QUANTILES = "naive_quantiles"
# The ablations (step 3.4 and France, D-097), calibrated copies and the refit policies of
# step 3.7 (a pace, not a model).
NOT_A_CANDIDATE = ("_lear_information", "_france", "_calibrated_", "_refit")
CALENDAR = ("delivery_start", "weekend", "holiday_national")


class ModelTestError(ValueError):
    """Frames that cannot be tested together."""


def season(day_column: str = "delivery_day") -> pl.Expr:
    """The season of a day with its years: winter 2024-25, spring 2025..."""
    day = pl.col(day_column)
    month, year = day.dt.month(), day.dt.year()
    winter_year = pl.when(month == 12).then(year + 1).otherwise(year)
    name = month.replace_strict(SEASONS, return_dtype=pl.String)
    short = (winter_year % 100).cast(pl.String).str.zfill(2)
    winter = pl.format("winter {}-{}", (winter_year - 1).cast(pl.String), short)
    return pl.when(name == "winter").then(winter).otherwise(pl.format("{} {}", name, year))


def tag(predictions: pl.DataFrame, calendar: pl.DataFrame) -> pl.DataFrame:
    """`predictions` with what the segments need: the season, the Madrid hour, whether the
    day is a working day, has a price at or below 0, or is a spike day. `calendar` gives
    weekend and holiday_national of each period (from the feature table)."""
    tagged = predictions.join(calendar.select(CALENDAR), on="delivery_start", how="left")
    if tagged.get_column("weekend").null_count():
        raise ModelTestError("the calendar misses some periods of the predictions")
    days = tagged.group_by("delivery_day").agg(
        day_max=pl.col("target_price").max(), day_min=pl.col("target_price").min()
    )
    n_spikes = math.ceil(SPIKE_SHARE * days.height)
    spikes = days.sort(["day_max", "delivery_day"], descending=[True, False], nulls_last=True)
    spike_days = spikes.head(n_spikes).get_column("delivery_day")
    local_hour = pl.col("delivery_start").dt.convert_time_zone("Europe/Madrid").dt.hour()
    return tagged.join(days, on="delivery_day", how="left").with_columns(
        season=season(),
        local_hour=local_hour,
        working=~(pl.col("weekend") | pl.col("holiday_national")),
        price_at_or_below_0=pl.col("day_min") <= 0,
        spike=pl.col("delivery_day").is_in(spike_days.implode()),
    )


def segments(tagged: pl.DataFrame) -> dict[str, pl.Expr]:
    """The 14 segments of D-056 as filters of a tagged frame (four seasons in a year)."""
    hour = pl.col("local_hour")
    out: dict[str, pl.Expr] = {ALL: pl.lit(True)}
    for name in tagged.sort("delivery_day").get_column("season").unique(maintain_order=True):
        out[name] = pl.col("season") == name
    out |= {
        "working days": pl.col("working"),
        "weekends and holidays": ~pl.col("working"),
        "days with a price at or below 0": pl.col("price_at_or_below_0"),
        f"spike days (top {SPIKE_SHARE:.0%})": pl.col("spike"),
        f"night ({NIGHT[0]:02d}-{NIGHT[1]:02d} h)": hour.is_between(*NIGHT),
        f"solar hours ({SOLAR[0]}-{SOLAR[1]} h)": hour.is_between(*SOLAR),
        f"evening ({EVENING[0]}-{EVENING[1]} h)": hour.is_between(*EVENING),
        "hourly days": pl.col("resolution_min") == 60,
        "quarter-hour days": pl.col("resolution_min") == 15,
    }
    return out


@dataclass(frozen=True)
class SegmentResult:
    segment: str
    days: int
    decides: bool
    mae: float | None
    pinball: float | None
    interval_80: float | None
    naive_mae: float | None
    naive_pinball: float | None
    p_mae: float | None  # Diebold-Mariano against the naive daily forecast
    p_pinball: float | None  # against the naive quantiles
    reference_mae: float | None  # the best single model of the segment
    reference_mae_name: str | None
    reference_pinball: float | None
    reference_pinball_name: str | None
    verdict: str  # pass, warn or fail
    reasons: tuple[str, ...]

    @property
    def mae_ratio(self) -> float | None:
        return _ratio(self.mae, self.reference_mae)

    @property
    def pinball_ratio(self) -> float | None:
        return _ratio(self.pinball, self.reference_pinball)

    def as_dict(self) -> dict[str, object]:
        return {**asdict(self), "mae_ratio": self.mae_ratio, "pinball_ratio": self.pinball_ratio}


def _ratio(value: float | None, reference: float | None) -> float | None:
    if value is None or reference is None or reference == 0:
        return None
    return value / reference - 1


def _scores(frame: pl.DataFrame) -> dict[str, float | None]:
    overall = metrics.summary(frame)["overall"]
    if not isinstance(overall, dict):  # pragma: no cover (summary always gives a dict)
        raise ModelTestError("no overall scores")
    return {k: overall.get(k) for k in ("mae", "pinball", "interval_80", "days")}


def _p_value(candidate: pl.DataFrame, reference: pl.DataFrame, loss: str) -> float | None:
    try:
        a, b = compare.daily_loss(candidate, loss), compare.daily_loss(reference, loss)
        return compare.diebold_mariano(a, b, loss).p_value
    except compare.CompareError:
        return None


def _best(references: Mapping[str, dict[str, float | None]], key: str) -> tuple[str, float] | None:
    found = [(name, s[key]) for name, s in references.items() if s.get(key) is not None]
    if not found:
        return None
    name, value = min(found, key=lambda t: (t[1], t[0]))
    return name, float(value)  # type: ignore[arg-type]


def judge(
    candidate: Mapping[str, float | None],
    references: Mapping[str, Mapping[str, float | None]],
    p_mae: float | None,
    p_pinball: float | None,
) -> tuple[str, tuple[str, ...]]:
    """The verdict of one segment from its scores (the rule of D-056)."""
    fails: list[str] = []
    warns: list[str] = []
    for loss, p in (("MAE", p_mae), ("pinball", p_pinball)):
        if p is None or not p < compare.SIGNIFICANCE:
            fails.append(f"does not beat the naive {loss} (p = {_show(p)})")
    for key, label in (("mae", "MAE"), ("pinball", "pinball")):
        value = candidate.get(key)
        best = _best(references, key)  # type: ignore[arg-type]
        if value is None:
            fails.append(f"no {label}")
            continue
        if best is None:
            continue
        ratio = _ratio(value, best[1])
        if ratio is not None and ratio > FAIL_MARGIN:
            fails.append(f"{label} {ratio:+.1%} against {best[0]}")
        elif ratio is not None and ratio > WARN_MARGIN:
            warns.append(f"{label} {ratio:+.1%} against {best[0]}")
    held = candidate.get("interval_80")
    if held is None or not INTERVAL_80[0] <= held <= INTERVAL_80[1]:
        fails.append(f"80 % interval held {_show(held, percent=True)}")
    if fails:
        return "fail", tuple(fails + warns)
    return ("warn", tuple(warns)) if warns else ("pass", ())


def _show(value: float | None, percent: bool = False) -> str:
    if value is None:
        return "none"
    return f"{100 * value:.1f} %" if percent else f"{value:.4f}"


def check_segments(
    candidate: pl.DataFrame,
    references: Mapping[str, pl.DataFrame],
    naive: pl.DataFrame,
    naive_quantiles: pl.DataFrame,
    calendar: pl.DataFrame,
) -> list[SegmentResult]:
    """D-056 on the scored periods of `candidate` (a run's predictions with target_price),
    against the single models `references` and the two naive runs, segment by segment.
    Every frame is cut to the candidate's days."""
    days = candidate.get_column("delivery_day").unique().implode()
    frames = {
        name: tag(frame.filter(pl.col("delivery_day").is_in(days)), calendar)
        for name, frame in {
            "candidate": candidate,
            "naive": naive,
            "naive_quantiles": naive_quantiles,
            **references,
        }.items()
    }
    # The spike days are the candidate's: the same days for every run.
    spikes = frames["candidate"].select("delivery_day", "spike").unique()
    frames = {
        name: frame.drop("spike").join(spikes, on="delivery_day", how="left")
        for name, frame in frames.items()
    }
    out = []
    for name, mask in segments(frames["candidate"]).items():
        part = {k: v.filter(mask) for k, v in frames.items()}
        scores = _scores(part["candidate"])
        refs = {k: _scores(part[k]) for k in references}
        p_mae = _p_value(part["candidate"], part["naive"], "mae")
        p_pinball = (
            _p_value(part["candidate"], part["naive_quantiles"], "pinball")
            if _has_quantiles(part["candidate"])
            else None
        )
        verdict, reasons = judge(scores, refs, p_mae, p_pinball)
        n_days = int(scores["days"] or 0)
        best_mae, best_pinball = _best(refs, "mae"), _best(refs, "pinball")
        out.append(
            SegmentResult(
                segment=name,
                days=n_days,
                decides=n_days >= MIN_DAYS,
                mae=scores["mae"],
                pinball=scores["pinball"],
                interval_80=scores["interval_80"],
                naive_mae=_scores(part["naive"])["mae"],
                naive_pinball=_scores(part["naive_quantiles"])["pinball"],
                p_mae=p_mae,
                p_pinball=p_pinball,
                reference_mae=None if best_mae is None else best_mae[1],
                reference_mae_name=None if best_mae is None else best_mae[0],
                reference_pinball=None if best_pinball is None else best_pinball[1],
                reference_pinball_name=None if best_pinball is None else best_pinball[0],
                verdict=verdict,
                reasons=reasons,
            )
        )
    return out


def _has_quantiles(frame: pl.DataFrame) -> bool:
    return all(c in frame.columns for c in probabilistic.COLUMNS)


def passed(results: list[SegmentResult]) -> bool:
    """Whether the candidate passes: no deciding segment fails."""
    return all(r.verdict != "fail" for r in results if r.decides)


# ---------------------------------------------------------------- reading run folders


def predictions_of(folder: Path) -> pl.DataFrame:
    """The scored predictions of a run folder, cut to its calibrated days when it is a
    calibrated run (D-054: the first 28 days are not calibrated)."""
    frame = pl.read_parquet(folder / "predictions.parquet")
    adjustments = folder / "adjustments.parquet"
    if adjustments.exists():
        calibrated = pl.read_parquet(adjustments).filter(pl.col("calibrated"))
        frame = frame.filter(
            pl.col("delivery_day").is_in(calibrated.get_column("delivery_day").implode())
        )
    return frame


def check_runs(
    candidate: Path,
    references: list[Path],
    naive: Path,
    naive_quantiles: Path,
    calendar: pl.DataFrame,
) -> list[SegmentResult]:
    """`check_segments` on run folders of the same plan and period."""
    specs = [json.loads((f / "spec.json").read_text()) for f in [candidate, *references]]
    for key in ("plan", "first", "last"):
        if len({s.get(key) for s in specs}) > 1:
            raise ModelTestError(f"the runs differ in {key}")
    names = [s["recipe"] for s in specs[1:]]
    return check_segments(
        predictions_of(candidate),
        {n: predictions_of(f) for n, f in zip(names, references, strict=True)},
        predictions_of(naive),
        predictions_of(naive_quantiles),
        calendar,
    )


def best_recipe(root: Path, names: list[str], family: str, plan: str, period: str) -> str:
    """The recipe of `family` among `names` with the lowest MAE of its newest run in `plan`
    and `period` (the reference of D-056 and the member of D-053), the ablation of step 3.4
    left out."""
    found = []
    for name in names:
        if not name.startswith(f"{family}_") or any(s in name for s in NOT_A_CANDIDATE):
            continue
        try:
            folder = compare.latest_run(root, name, plan, period)
        except compare.CompareError:
            continue
        summary = json.loads((folder / "summary.json").read_text())
        found.append((float(summary["overall"]["mae"]), name))
    if not found:
        raise ModelTestError(f"no finished run of the family {family} ({plan}, {period})")
    return min(found)[1]


def describe(r: SegmentResult) -> str:
    """One line of a segment's result."""

    def ratio(value: float | None) -> str:
        return "none" if value is None else f"{value:+.1%}"

    note = "" if r.decides else f" (fewer than {MIN_DAYS} days: does not decide)"
    reasons = f": {'; '.join(r.reasons)}" if r.reasons else ""
    return (
        f"{r.segment}: {r.days} days, MAE {_show(r.mae)} ({ratio(r.mae_ratio)} against the "
        f"best single model), pinball {ratio(r.pinball_ratio)}, 80 % interval held "
        f"{_show(r.interval_80, percent=True)}: {r.verdict}{reasons}{note}"
    )
