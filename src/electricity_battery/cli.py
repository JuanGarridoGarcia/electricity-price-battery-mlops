"""Command line of the system: `electricity-battery <command>`."""

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

from electricity_battery import __version__, release, results
from electricity_battery.backtest import (
    calibrate,
    calibration_run,
    combine,
    compare,
    model_tests,
)
from electricity_battery.backtest import engine as backtest
from electricity_battery.backtest.catalogue import RECIPES
from electricity_battery.backtest.periods import PERIODS, LockedPeriodError
from electricity_battery.battery import baselines, euros, france, promotion, uncertainty
from electricity_battery.clean import query
from electricity_battery.clean.table import CleanError, build_clean, read_clean
from electricity_battery.features.store import build_features
from electricity_battery.ingest import datacopy, pipeline
from electricity_battery.ingest.landing import LandingError
from electricity_battery.ingest.readers import ReaderError
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    SourceError,
    UrllibHttp,
)
from electricity_battery.ingest.tables import RawStore, StoreBusyError
from electricity_battery.ingest.timeutil import MADRID, days
from electricity_battery.live import commands as live_commands
from electricity_battery.live.state import LiveStore
from electricity_battery.monitoring import commands as monitor_commands
from electricity_battery.monitoring import profiles
from electricity_battery.public import commands as site_commands
from electricity_battery.quality import validate as quality
from electricity_battery.registry import forecaster as fc
from electricity_battery.store import StoreError, check_store, data_dir


def _day(text: str) -> date:
    """A day as YYYY-MM-DD, at most tomorrow (Madrid): tomorrow's prices are published today."""
    try:
        day = date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2026-12-05") from error
    tomorrow = datetime.now(MADRID).date() + timedelta(days=1)
    if day > tomorrow:
        raise argparse.ArgumentTypeError(f"{day} is in the future (the latest is {tomorrow})")
    return day


def _clients(sources: tuple[str, ...]) -> pipeline.Clients:
    http = UrllibHttp()
    return pipeline.Clients(
        omie=OmieClient(http) if "omie" in sources else None,
        esios=EsiosClient(http, os.environ.get("ESIOS_API_TOKEN", ""))
        if "esios" in sources
        else None,
        mibgas=MibgasClient(http) if "mibgas" in sources else None,
        # ENTSO-E took up to 88 s for one answer in the probes (8 Dec 2026, 09:15).
        entsoe=EntsoeClient(UrllibHttp(timeout_s=300.0), os.environ.get("ENTSOE_API_TOKEN", ""))
        if "entsoe" in pipeline.source_names(sources)
        else None,
    )


def _print_load(report: pipeline.LoadReport) -> int:
    print(f"downloads: {report.downloads}, new rows: {report.new_rows}")
    for item in report.missing:
        print(f"missing: {item}", file=sys.stderr)
    for item in report.failures:
        print(f"failed: {item}", file=sys.stderr)
    return 0 if report.ok else 1


def _print_validation(result: quality.Result, *, every_warning: bool = True) -> None:
    for finding in result.critical:
        print(finding.line(), file=sys.stderr)
    if every_warning:
        for finding in result.warnings:
            print(finding.line())
    print(
        f"validation {result.first} to {result.last}: {len(result.critical)} critical, "
        f"{len(result.warnings)} warnings; report {result.report}"
    )


def _build_clean(store: RawStore) -> None:
    build = build_clean(store)
    print(
        f"clean table {build.version}: {build.table.height} rows; "
        f"{len(build.first_version_not_seen)} OMIE days without version 1; "
        f"{build.left_out.height} series-days left out by the quarantine; report {build.report}"
    )


def _print_gaps(store: RawStore, first: date, last: date) -> None:
    """Values still missing after their calendar hour (test T-72). This compares the clock
    with the calendar to watch the sources; it never feeds a decision."""
    table = read_clean(store).table
    gaps = query.calendar_gaps(
        table, days(first, last), datetime.now(MADRID), quality.read_quarantine(store)
    )
    for gap in gaps:
        print(f"warning: {gap.line()}", file=sys.stderr)


def _print_inputs(store: RawStore, day: date, plan: str) -> int:
    """What the plan of `day` may use, as known at the plan's hour (D-031), never at the
    hour this command runs (test T-70)."""
    clean = read_clean(store)
    seen = query.inputs(clean.table, day, plan)
    hour = seen.at.astimezone(MADRID)
    print(f"data version {clean.version}; plan {plan} of {day}; known at {hour:%Y-%m-%d %H:%M %Z}")
    for series, rows in sorted(seen.known.group_by("series").len().iter_rows()):
        print(f"  {series}: {rows} periods known")
    print(f"price of {day}: {seen.price.source or 'none'}")
    if seen.price.warning:
        print(f"warning: {seen.price.warning}", file=sys.stderr)
    print(f"gas: {seen.gas.value} (delivery {seen.gas.delivery_day}, {seen.gas.age_days} days old)")
    if seen.gas.level:
        print(f"{seen.gas.level}: {seen.gas.message}", file=sys.stderr)
    for item in seen.missing:
        print(f"missing: {item}", file=sys.stderr)
    return 1 if seen.missing or seen.gas.level == "critical" else 0


def _print_copy(report: datacopy.CopyReport, verb: str) -> int:
    print(f"{verb}: {len(report.copied)} files, already there: {report.already_there}")
    for item in report.rejected:
        print(f"rejected: {item}", file=sys.stderr)
    if report.only_here:
        print(
            f"warning: {len(report.only_here)} local downloads are not in the copy yet; "
            "run `make data-push` before the machine goes",
            file=sys.stderr,
        )
    return 0 if report.ok else 1


def _results_copy() -> Path | None:
    """The folder that keeps the results (D-066): `RESULTS_COPY`, or None to keep them here."""
    folder = os.environ.get("RESULTS_COPY", "")
    return Path(folder) if folder else None


def _print_results(report: results.ResultsReport, verb: str) -> int:
    print(
        f"{verb}: {len(report.copied)} new files, {len(report.updated)} updated (runs still "
        f"going), already there: {report.already_there}"
    )
    for item in report.kept:
        print(f"kept: {item} differs; the existing file stays", file=sys.stderr)
    for item in report.failed:
        print(f"failed: {item}", file=sys.stderr)
    return 0 if report.ok else 1


def _save_results(store: RawStore, status: int, saver: results.RunSaver | None = None) -> int:
    """Push the results to `RESULTS_COPY` after a command that computed them (D-066)."""
    copy = _results_copy()
    if copy is None:
        return status
    problems = list(saver.problems) if saver is not None else []
    try:
        report = results.push(store.data_dir, copy)
        _print_results(report, "results saved")
        problems += report.failed
    except results.ResultsCopyError as error:
        problems.append(str(error))
    if problems:
        print(f"results computed but NOT saved to {copy}: {problems[0]}", file=sys.stderr)
        return 1
    return status


def _run_saver(store: RawStore) -> results.RunSaver | None:
    copy = _results_copy()
    return None if copy is None else results.RunSaver(store.data_dir, copy, time.monotonic)


def _print_baselines(store: RawStore, period: str, plan: str, final: bool) -> int:
    """The baseline strategies of step 4.2 over a period: euros, capture and cycles."""
    chosen = PERIODS[period]
    clean = read_clean(store)
    run = baselines.run_baselines(clean.table, chosen.first, chosen.last, plan, final=final)
    folder = baselines.save(run, store.data_dir / "decision" / "baselines", plan, clean.version)
    print(f"{chosen.name} ({chosen.use}), plan {plan}, {run.days['delivery_day'].n_unique()} days")
    for row in run.summary.iter_rows(named=True):
        print(
            f"  {row['strategy']:<18} {row['euros_per_day']:8.2f} EUR/day  capture "
            f"{row['capture_rate']:6.1%}  cycles {row['cycles_per_day']:.2f}  losing days "
            f"{row['losing_days']:5.1%}  worst day {row['worst_day']:8.2f}"
        )
    print(f"results in {folder}")
    return _save_results(store, 0)


def _print_euros(store: RawStore, period: str, plan: str, final: bool) -> int:
    """Step 4.3: every forecast run of F3 and every baseline in euros (docs/euros.md)."""
    chosen = PERIODS[period]
    clean = read_clean(store)
    root = store.data_dir / "backtests"
    folders = {name: compare.latest_run(root, name, plan, period) for name in euros.FORECASTS[plan]}
    forecasts = {name: euros.forecast_prices(folder) for name, folder in folders.items()}
    run = euros.run_euros(
        clean.table,
        chosen.first,
        chosen.last,
        forecasts,
        plan,
        sources={name: folder.name for name, folder in folders.items()},
        final=final,
    )
    reference = run.days.filter(
        (pl.col("battery") == "reference") & (pl.col("strategy") == "perfect_foresight")
    )
    actual = baselines.actual_prices(clean.table, chosen.first, chosen.last)
    tags = euros.day_tags(
        actual.filter(pl.col("delivery_day").is_in(reference["delivery_day"].implode())),
        backtest.calendar(backtest.load_data(store), plan),
        reference.select("delivery_day", "max_euros"),
    )
    folder = euros.save(run, tags, store.data_dir / "decision" / "euros", plan, clean.version)
    left_out = sorted({d for days in run.excluded.values() for d in days})
    print(
        f"{chosen.name} ({chosen.use}), plan {plan}, {reference.height} days "
        f"({len(left_out)} left out: a forecast missed them)"
    )
    for row in euros.summarise(run.days).iter_rows(named=True):
        print(
            f"  {row['battery']:<10} {row['strategy']:<26} {row['euros_per_day']:8.2f} EUR/day"
            f"  capture {row['capture_rate']:6.1%}  cycles {row['cycles_per_day']:.2f}"
        )
    print(f"results in {folder}")
    return _save_results(store, 0)


def _print_uncertainty(
    store: RawStore, period: str, plan: str, windows: list[int], final: bool
) -> int:
    """Step 4.4: plans on the price scenarios against the point plan, in euros (D-067)."""
    chosen = PERIODS[period]
    clean = read_clean(store)
    root = store.data_dir / "backtests"
    for window in windows:
        name = calibration_run.name_of(uncertainty.SOURCE, window)
        folder = compare.latest_run(root, name, plan, period)
        spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
        source = root / str(spec["params"]["source"])
        run = uncertainty.run_uncertainty(
            clean.table,
            chosen.first,
            chosen.last,
            euros.forecast_prices(source),
            uncertainty.scenario_tables(folder),
            sources={"scenarios": folder.name, "point": source.name},
            final=final,
        )
        target = uncertainty.save(
            run, store.data_dir / "decision" / "uncertainty", plan, window, clean.version
        )
        left_out = sum(len(v) for v in run.excluded.values())
        days = run.days["delivery_day"].n_unique()
        print(f"{chosen.name}, plan {plan}, window {window}: {days} days ({left_out} left out)")
        for row in uncertainty.summarise(run).iter_rows(named=True):
            print(
                f"  {row['battery']:<10} {row['strategy']:<9} {row['euros_per_day']:8.2f} EUR/day"
                f"  capture {row['capture_rate']:6.1%}"
                f"  worst 10 % days {row['worst_tenth_days']:7.2f}"
            )
        print(f"results in {target}")
    return _save_results(store, 0)


def _coverage_80(folder: Path) -> float:
    """The share of the time a calibrated run's 80 % interval held the price, on its
    calibrated days."""
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    return float(summary["calibrated_days"]["overall"]["interval_80"])


def _print_france(store: RawStore, plan: str) -> int:
    """D-097: the champion of `plan` against the same combination with the French group in
    its LightGBM member, in euros on the validation year, judged by D-068 (docs/france.md)."""
    period = france.PERIOD
    chosen = PERIODS[period]
    root = store.data_dir / "backtests"
    clean = read_clean(store)
    data = backtest.load_data(store)
    names = (france.champion(plan), france.COMBINATION)

    def newest(recipe: str) -> Path:
        return compare.latest_run(root, recipe, plan, period)

    points = {n: newest(n) for n in names}
    run = euros.run_euros(
        clean.table,
        chosen.first,
        chosen.last,
        {n: euros.forecast_prices(f) for n, f in points.items()},
        plan,
        sources={n: f.name for n, f in points.items()},
    )
    table = euros.mae_and_euros(run.plans, run.days)
    mae = {row["strategy"]: row["mae"] for row in table.iter_rows(named=True)}
    calibrated = {n: newest(calibration_run.name_of(n, promotion.WINDOW)) for n in names}
    references = [
        newest(calibration_run.name_of(model_tests.best_recipe(root, list(RECIPES), f, plan,
                                                                 period), promotion.WINDOW))
        for f in model_tests.FAMILIES
    ]  # fmt: skip
    naive, naive_q = newest(model_tests.NAIVE), newest(model_tests.NAIVE_QUANTILES)
    calendar = backtest.calendar(data, plan)
    tests = {
        n: model_tests.passed(model_tests.check_runs(f, references, naive, naive_q, calendar))
        for n, f in calibrated.items()
    }
    coverage = {n: _coverage_80(f) for n, f in calibrated.items()}
    summary = france.judge(run.days, mae, coverage, tests, plan)
    lightgbm = {}
    for member in france.members(plan):
        if member.endswith(france.SUFFIX):
            for name in (member.removesuffix(france.SUFFIX), member):
                done = json.loads((newest(name) / "summary.json").read_text(encoding="utf-8"))
                lightgbm[name] = float(done["overall"]["mae"])
    summary |= {
        "data_version": clean.version,
        "days": run.days.filter(pl.col("strategy") == names[0])["delivery_day"].n_unique(),
        "lightgbm_mae": lightgbm,
        "sources": {
            **{n: f.name for n, f in points.items()},
            **{f"{n} calibrated": f.name for n, f in calibrated.items()},
            "references": [f.name for f in references],
        },
    }
    target = store.data_dir / "decision" / "france" / f"{period}_{plan}"
    folder = promotion.save_json(summary, target)
    evidence = summary["evidence"]
    print(
        f"{plan}: {france.COMBINATION} against {names[0]}: {evidence['euros_gain']:+.2f} EUR/day "
        f"[{evidence['euros_low']:.2f}; {evidence['euros_high']:.2f}], MAE "
        f"{evidence['challenger_mae']:.2f} against {evidence['champion_mae']:.2f}: "
        f"{summary['verdict']}"
    )
    for reason in summary["reasons"]:
        print(f"  {reason}")
    print(f"results in {folder}")
    return _save_results(store, 0)


def _print_promotion(store: RawStore, plan: str) -> int:
    """Step 4.5: the first champion of a plan by the rules of D-068 and D-069, on the euro
    run of step 4.3 (validation), and every other forecast judged as a challenger."""
    period = "validation"
    root = store.data_dir / "backtests"
    saved = store.data_dir / "decision" / "euros" / f"{period}_{plan}"
    if not (saved / "summary.json").exists():
        raise promotion.PromotionError(f"no euro run in {saved}: make euros PLAN={plan}")
    days = pl.read_parquet(saved / "days.parquet")
    table = json.loads((saved / "summary.json").read_text(encoding="utf-8"))["mae_and_euros"]
    mae = {row["strategy"]: row["mae"] for row in table}
    names = [n for n in mae if n not in baselines.STRATEGIES]
    data = backtest.load_data(store)

    def newest(recipe: str) -> Path:
        return compare.latest_run(root, recipe, plan, period)

    calibrated = {n: newest(calibration_run.name_of(n, promotion.WINDOW)) for n in names}
    references = [
        newest(calibration_run.name_of(model_tests.best_recipe(root, list(RECIPES), f, plan,
                                                                 period), promotion.WINDOW))
        for f in model_tests.FAMILIES
    ]  # fmt: skip
    naive, naive_q = newest(model_tests.NAIVE), newest(model_tests.NAIVE_QUANTILES)
    calendar = backtest.calendar(data, plan)
    tests = {
        n: model_tests.passed(model_tests.check_runs(f, references, naive, naive_q, calendar))
        for n, f in calibrated.items()
    }
    coverage = {n: _coverage_80(f) for n, f in calibrated.items()}
    summary = promotion.judge(days, mae, coverage, tests)
    summary |= {
        "plan": plan,
        "period": period,
        "sources": {n: f.name for n, f in calibrated.items()},
    }
    folder = promotion.save_json(
        summary, store.data_dir / "decision" / "promotion" / f"{period}_{plan}"
    )
    print(f"{plan}: champion {summary['champion']} (best baseline {summary['best_baseline']})")
    for row in summary["candidates"]:  # type: ignore[attr-defined]
        verdict = "eligible" if row["eligible"] else "not eligible: " + "; ".join(row["reasons"])
        print(f"  {row['name']:<28} {row['euros_per_day']:8.2f} EUR/day  {verdict}")
    for row in summary["challengers"]:  # type: ignore[attr-defined]
        print(
            f"  as challenger {row['challenger']:<28} {row['verdict']}: {'; '.join(row['reasons'])}"
        )
    print(f"results in {folder}")
    return _save_results(store, 0)


def _print_profiles(store: RawStore, live: bool) -> int:
    """Step 6.3: the candidates to the quarter-hour profile against the champion's (D-096), on
    the live days or, as a reference, on the quarter-hour days of validation."""
    if live:
        forecast = profiles.live_forecasts(LiveStore(store.data_dir))
    else:
        recipe = fc.FORECASTERS["official"].name
        folder = compare.latest_run(store.data_dir / "backtests", recipe, "official", "validation")
        forecast = pl.read_parquet(folder / "predictions.parquet").select(
            *profiles.KEYS, price="prediction"
        )
    quarters = forecast.filter(pl.col("resolution_min") == 15)["delivery_day"]
    table = read_clean(store).table
    last: date = min(quarters.max(), table["delivery_day"].max())  # type: ignore[type-var, assignment]
    first = profiles.past_from(quarters.min())  # type: ignore[arg-type]
    print(profiles.report(profiles.compare(forecast, baselines.actual_prices(table, first, last))))
    return 0


def _print_final(store: RawStore, plan: str, final: bool) -> int:
    """Step 4.5: the one run of the champion on the test period (D-039, D-069)."""
    chosen = PERIODS["test"]
    decided = store.data_dir / "decision" / "promotion" / f"validation_{plan}" / "summary.json"
    if not decided.exists():
        raise promotion.PromotionError(f"no champion chosen yet: make promotion PLAN={plan}")
    champion = json.loads(decided.read_text(encoding="utf-8"))["champion"]
    recipe = fc.FORECASTERS[plan]
    if champion != recipe.name or recipe.calibration_window != promotion.WINDOW:
        raise promotion.PromotionError(
            f"the champion chosen ({champion}) is not the registry's recipe ({recipe.name}, "
            f"window {recipe.calibration_window})"
        )
    target = promotion.final_target(store.data_dir / "decision" / "final", plan)
    clean = read_clean(store)
    root = store.data_dir / "backtests"
    names = [*recipe.members, champion]
    folders = {n: compare.latest_run(root, n, plan, chosen.name) for n in names}
    calibrated = compare.latest_run(
        root, calibration_run.name_of(champion, promotion.WINDOW), plan, chosen.name
    )
    run = euros.run_euros(
        clean.table,
        chosen.first,
        chosen.last,
        {n: euros.forecast_prices(f) for n, f in folders.items()},
        plan,
        sources={n: f.name for n, f in folders.items()} | {"calibrated": calibrated.name},
        final=final,
    )
    summary = promotion.final_report(run, champion, _coverage_80(calibrated), recipe.members)
    summary |= {"plan": plan, "data_version": clean.version}
    folder = promotion.save_final(run, summary, target)
    print(f"{chosen.name} ({chosen.use}), plan {plan}, {summary['days']} days")
    for row in (
        euros.summarise(run.days).filter(pl.col("battery") == "reference").iter_rows(named=True)
    ):
        print(
            f"  {row['strategy']:<28} {row['euros_per_day']:8.2f} EUR/day"
            f"  capture {row['capture_rate']:6.1%}"
        )
    print(f"  80 % interval of the calibrated champion held {summary['coverage_80']:.1%}")
    print(f"results in {folder}")
    return _save_results(store, 0)


def _print_backtest(
    store: RawStore, recipe: str, period: str, plans: list[str], final: bool
) -> int:
    """Backtest a recipe over a period (step 3.1) and print the errors of each plan."""
    chosen = PERIODS[period]
    data = backtest.load_data(store)
    saver = _run_saver(store)
    for plan in plans:
        result = backtest.run(
            RECIPES[recipe],
            data,
            plan,
            chosen.first,
            chosen.last,
            store.data_dir / "backtests",
            final=final,
            after_day=saver,
        )
        overall = result.summary["overall"]
        print(
            f"{result.run_id}: {chosen.name} ({chosen.use}), MAE {overall['mae']:.2f} EUR/MWh, "
            f"RMSE {overall['rmse']:.2f}, coverage {overall['coverage']:.2%}, "
            f"{result.summary['fits']} fits in {result.summary['seconds']} s (this part: "
            f"{result.fits} fits); results in {result.folder}"
        )
        if "pinball" in overall:
            print(
                f"  quantiles: pinball {overall['pinball']:.2f}, 80 % interval held "
                f"{overall['interval_80']:.1%} of the time"
            )
        for key in ("warning", "coverage_warning"):
            if key in result.summary:
                print(f"warning: {result.summary[key]}", file=sys.stderr)
        _track(result.folder, store.data_dir)
    return _save_results(store, 0, saver)


def _print_compare(
    store: RawStore, recipe: str, against: str, period: str, plans: list[str], losses: list[str]
) -> int:
    """Diebold-Mariano test of the newest runs of two recipes (test T-122)."""
    root = store.data_dir / "backtests"
    for plan in plans:
        candidate = compare.latest_run(root, recipe, plan, period)
        reference = compare.latest_run(root, against, plan, period)
        print(f"{plan}: {candidate.name} against {reference.name}")
        for loss in losses:
            if loss == "pinball" and not (
                compare.has_quantiles(candidate) and compare.has_quantiles(reference)
            ):
                print("  pinball: skipped, a run has no quantile forecasts")
                continue
            result = compare.compare_runs(candidate, reference, loss)
            verdict = "better" if result.better else "not shown better"
            print(
                f"  {loss}: {result.candidate_loss:.2f} vs {result.reference_loss:.2f} over "
                f"{result.days} days, DM {result.statistic:.2f}, p {result.p_value:.4f}: "
                f"{verdict} at {compare.SIGNIFICANCE:.0%}"
            )
    return 0


def _print_combine(
    store: RawStore, name: str, members: list[str], period: str, plans: list[str]
) -> int:
    """Combine the newest runs of `members` (D-053) and print the errors of each plan."""
    root = store.data_dir / "backtests"
    data = backtest.load_data(store)
    for plan in plans:
        folders = [compare.latest_run(root, recipe, plan, period) for recipe in members]
        result = backtest.run_combination(name, folders, data, root)
        overall = result.summary["overall"]
        print(
            f"{result.run_id}: mean of {', '.join(f.name for f in folders)}: MAE "
            f"{overall['mae']:.2f} EUR/MWh, coverage {overall['coverage']:.2%}"
        )
        if "pinball" in overall:
            print(f"  quantiles: pinball {overall['pinball']:.2f}")
        _track(result.folder, store.data_dir)
    return _save_results(store, 0)


def _print_calibrate(
    store: RawStore, recipe: str, window: int, period: str, plans: list[str], final: bool
) -> int:
    """Calibrate the newest run of `recipe` and draw its scenarios (step 3.5, D-054 and
    D-055); print the share each interval held on the calibrated days."""
    root = store.data_dir / "backtests"
    data = backtest.load_data(store)
    for plan in plans:
        folder = compare.latest_run(root, recipe, plan, period)
        result = backtest.run_calibration(folder, data, root, window, final=final)
        calibration = result.summary["calibration"]
        held = result.summary["calibrated_days"].get("overall", {})
        shares = (
            ", ".join(
                f"{size} % held {100 * held[f'interval_{size}']:.1f} %" for size in (50, 80, 90)
            )
            if held
            else "no calibrated day"
        )
        print(
            f"{result.run_id}: from {folder.name}, {calibration['days_calibrated']} days "
            f"calibrated ({calibration['days_not_calibrated']} not) in "
            f"{result.summary['seconds']} s; {shares}"
        )
        scenario_scores = result.summary.get("scenarios", {})
        if scenario_scores:
            print(
                "  scenarios, energy score: "
                + ", ".join(f"{m} {v['energy']:.2f}" for m, v in sorted(scenario_scores.items()))
            )
        _track(result.folder, store.data_dir)
    return _save_results(store, 0)


def _print_model_check(
    store: RawStore, candidate: str, window: int, period: str, plans: list[str]
) -> int:
    """The model tests by segment of D-056 for the calibrated `candidate`, against the
    calibrated best recipe of each family and the naive runs; 1 if a deciding segment
    fails."""
    root = store.data_dir / "backtests"
    data = backtest.load_data(store)
    failed = False
    for plan in plans:

        def newest(recipe: str, plan: str = plan) -> Path:
            return compare.latest_run(root, recipe, plan, period)

        references = [
            newest(calibration_run.name_of(model_tests.best_recipe(root, list(RECIPES), f, plan,
                                                                     period), window))
            for f in model_tests.FAMILIES
        ]  # fmt: skip
        results = model_tests.check_runs(
            newest(calibration_run.name_of(candidate, window)),
            references,
            newest(model_tests.NAIVE),
            newest(model_tests.NAIVE_QUANTILES),
            backtest.calendar(data, plan),
        )
        verdict = "passed" if model_tests.passed(results) else "FAILED"
        print(f"{calibration_run.name_of(candidate, window)} ({plan}): {verdict}")
        for r in results:
            print("  " + model_tests.describe(r))
        failed = failed or verdict == "FAILED"
    return 1 if failed else 0


def _track(folder: Path, data: Path) -> None:
    """Log a finished run in MLflow (D-042). Imported here: MLflow takes seconds to load
    and every other command does without it."""
    from electricity_battery.backtest import tracking

    mlflow_id = tracking.log_run(folder, data)
    print(f"  logged in MLflow as {mlflow_id} ({tracking.tracking_uri(data)})")


def _print_track(store: RawStore) -> int:
    """Rebuild the MLflow store from the run folders (test T-110)."""
    from electricity_battery.backtest import tracking

    runs = store.data_dir / "backtests"
    if not runs.is_dir():
        print(f"no backtest runs in {runs}", file=sys.stderr)
        return 1
    logged = tracking.rebuild(runs, store.data_dir)
    print(f"{len(logged)} runs in MLflow ({tracking.tracking_uri(store.data_dir)})")
    return 0


def _print_registry(store: RawStore, args: argparse.Namespace) -> int:
    """The `registry` commands (D-060, D-061). Imported here: MLflow takes seconds to load."""
    from electricity_battery.registry import store as registry

    reg = registry.Registry(store.data_dir)
    today = datetime.now(MADRID).date()
    try:
        if args.action == "status":
            for plan in args.plan or sorted(query.PLANS):
                state = reg.status(plan)
                print(f"{state['model']}: champion {state['champion']}, challenger "
                      f"{state['challenger']}, frozen {state['frozen']}, versions "
                      f"{state['versions']}")  # fmt: skip
                for move in state["moves"]:
                    print(f"  {move['at']} {move['action']} {move['from']} -> {move['to']} "
                          f"by {move['by']}: {move['why']}")  # fmt: skip
            return 0
        if args.action == "rollback":
            version = reg.rollback(args.plan, args.reason)
            print(f"{registry.model_name(args.plan)}: champion back to version {version}; "
                  "automatic promotion frozen until `registry unfreeze`")  # fmt: skip
            return 0
        if args.action == "unfreeze":
            reg.unfreeze(args.plan, args.reason)
            print(f"{registry.model_name(args.plan)}: automatic promotion on again")
            return 0
        if args.action == "promote":
            reg.promote(args.plan, args.version, args.reason)
            print(f"{registry.model_name(args.plan)}: champion is version {args.version}")
            return 0
        if args.action == "cleanup":
            removed = reg.cleanup(args.plan, args.today or today, args.keep_days)
            print(f"{registry.model_name(args.plan)}: removed versions {removed}")
            return 0
        data = backtest.load_data(store)
        if args.action == "predict":
            rows = backtest.prediction_rows(data, args.day, args.plan)
            alias = None if args.version is not None else (args.alias or "champion")
            forecast = reg.load(args.plan, alias=alias, version=args.version).predict(rows)
            print(forecast.select("delivery_start", "prediction", "q05", "q50", "q95"))
            return 0
        if args.action == "register":
            day = args.day or today
            previous = (reg.load(args.plan, alias="champion")
                        if reg.alias(args.plan, "champion") is not None else None)  # fmt: skip
            made = fc.fit(data, fc.FORECASTERS[args.plan], day, RECIPES, previous,
                          final=args.final)  # fmt: skip
            version = reg.register(made, data_version=data.version, commit=backtest.git_commit())
            print(f"{registry.model_name(args.plan)}: registered version {version} "
                  f"({made.describe()['parts']})")  # fmt: skip
            if not args.auto:
                return 0
        else:
            version = args.version
        tags = reg.tags(args.plan, version)
        rows = backtest.prediction_rows(data, date.fromisoformat(tags["decision_day"]), args.plan)
        result = registry.auto_promote(reg, args.plan, version, rows)
        for gate in result.gates:
            print(f"  {'ok  ' if gate.passed else 'FAIL'} {gate.name}: {gate.detail}")
        print(f"{registry.model_name(args.plan)} version {version}: {result.action}"
              + (f" ({'; '.join(result.reasons)})" if result.reasons else ""))  # fmt: skip
        return 1 if result.action == "kept" else 0
    except fc.RegistryError as error:
        print(f"registry {args.action} failed: {error}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="electricity-battery")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("version", help="print the package version")
    commands.add_parser("check-store", help="write and read back a table in the data store")
    source_help = "sources to load (default: all)"

    ingest = commands.add_parser("ingest", help="load one day from every source")
    ingest.add_argument("--date", type=_day, required=True, help="the day, YYYY-MM-DD")
    ingest.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    backfill = commands.add_parser("backfill", help="load a range of days (same code as ingest)")
    backfill.add_argument("--from", dest="first", type=_day, required=True)
    backfill.add_argument("--to", dest="last", type=_day, required=True)
    backfill.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    delete = commands.add_parser("delete-day", help="remove a day from the raw tables")
    delete.add_argument("--date", type=_day, required=True)

    commands.add_parser("rebuild-raw", help="regenerate the raw tables from the landing files")
    commands.add_parser("build-clean", help="build the clean table with its knowledge times")

    feats = commands.add_parser("features", help="build the feature table (both plans)")
    feats.add_argument("--from", dest="first", type=_day, required=True, help="first decision day")
    feats.add_argument("--to", dest="last", type=_day, required=True, help="last decision day")

    plan = commands.add_parser("inputs", help="what a plan may use, as known at its hour")
    plan.add_argument("--date", type=_day, required=True, help="the decision day, YYYY-MM-DD")
    plan.add_argument("--plan", choices=sorted(query.PLANS), default="official")

    check = commands.add_parser("validate", help="check a range of days against the rules")
    check.add_argument("--from", dest="first", type=_day, required=True)
    check.add_argument("--to", dest="last", type=_day, required=True)
    check.add_argument("--source", choices=pipeline.SOURCES, action="append", help=source_help)

    test = commands.add_parser("backtest", help="replay a recipe day by day over a period")
    test.add_argument("--recipe", choices=sorted(RECIPES), required=True)
    test.add_argument("--period", choices=list(PERIODS), required=True)
    test.add_argument("--plan", choices=sorted(query.PLANS), action="append", help="default: both")
    test.add_argument("--final", action="store_true", help="the one run on the test period (D-039)")

    base = commands.add_parser(
        "baselines", help="euros of the baseline decision strategies over a period (step 4.2)"
    )
    base.add_argument("--period", choices=list(PERIODS), default="validation")
    base.add_argument("--plan", choices=sorted(query.PLANS), default="official")
    base.add_argument("--final", action="store_true", help="the test period (D-039, D-064)")

    money = commands.add_parser(
        "euros", help="every forecast of F3 and every baseline in euros (step 4.3, D-066)"
    )
    money.add_argument("--period", choices=list(PERIODS), default="validation")
    money.add_argument("--plan", choices=sorted(query.PLANS), default="official")
    money.add_argument("--final", action="store_true", help="the test period (D-039, D-064)")

    promote_cmd = commands.add_parser(
        "promotion", help="the first champion by the rules of D-068 and D-069 (step 4.5)"
    )
    promote_cmd.add_argument("--plan", choices=sorted(query.PLANS), default="official")
    final_cmd = commands.add_parser(
        "final", help="the one run of the champion on the test period (step 4.5, D-039)"
    )
    final_cmd.add_argument("--plan", choices=sorted(query.PLANS), default="official")
    final_cmd.add_argument("--final", action="store_true", help="the test period (D-039)")

    shapes = commands.add_parser(
        "profiles", help="candidates to the quarter-hour profile, in euros (step 6.3, D-096)"
    )
    shapes.add_argument(
        "--live", action="store_true", help="the live days (default: validation, a reference)"
    )

    risk = commands.add_parser(
        "uncertainty", help="plans on the price scenarios against the point plan (step 4.4)"
    )
    risk.add_argument("--period", choices=list(PERIODS), default="validation")
    risk.add_argument("--plan", choices=sorted(query.PLANS), default="official")
    risk.add_argument(
        "--window", type=int, choices=calibrate.WINDOWS, action="append", help="default: both"
    )
    risk.add_argument("--final", action="store_true", help="the test period (D-039)")

    ablation = commands.add_parser(
        "france", help="the champion with and without the French group, in euros (D-097)"
    )
    ablation.add_argument("--plan", choices=sorted(query.PLANS), default="official")

    versus = commands.add_parser(
        "compare", help="Diebold-Mariano test of a recipe against another (step 3.3)"
    )
    sources = sorted([*RECIPES, *combine.COMBINATIONS, france.COMBINATION])
    runs = sorted(
        [
            *sources,
            *(calibration_run.name_of(r, w) for r in sources for w in calibrate.WINDOWS),
        ]
    )
    versus.add_argument("--recipe", choices=runs, required=True)
    versus.add_argument("--against", choices=runs, default="naive_daily")
    versus.add_argument("--period", choices=list(PERIODS), default="validation")
    versus.add_argument(
        "--plan", choices=sorted(query.PLANS), action="append", help="default: both"
    )
    versus.add_argument("--loss", choices=compare.LOSSES, action="append", help="default: mae")

    mean = commands.add_parser(
        "combine", help="mean of the newest runs of some recipes, level by level (D-053)"
    )
    mean.add_argument("--name", choices=[*combine.COMBINATIONS, france.COMBINATION], required=True)
    mean.add_argument("--members", choices=sorted(RECIPES), nargs="+", required=True)
    mean.add_argument("--period", choices=list(PERIODS), default="validation")
    mean.add_argument("--plan", choices=sorted(query.PLANS), action="append", help="default: both")

    calib = commands.add_parser(
        "calibrate",
        help="conformal recalibration and scenarios of the newest run of a recipe (D-054, D-055)",
    )
    calib.add_argument("--recipe", choices=sources, required=True)
    calib.add_argument("--window", type=int, choices=calibrate.WINDOWS, default=56)
    calib.add_argument("--period", choices=list(PERIODS), default="validation")
    calib.add_argument("--plan", choices=sorted(query.PLANS), action="append", help="default: both")
    calib.add_argument("--final", action="store_true", help="the test period (D-039)")

    check = commands.add_parser(
        "model-check", help="model tests by segment of a calibrated candidate (D-056)"
    )
    check.add_argument("--candidate", choices=sources, default="combination_with_mlp")
    check.add_argument("--window", type=int, choices=calibrate.WINDOWS, default=56)
    check.add_argument("--period", choices=["validation"], default="validation")
    check.add_argument("--plan", choices=sorted(query.PLANS), action="append", help="default: both")

    commands.add_parser("track", help="log every backtest run folder in MLflow (D-042)")

    reg = commands.add_parser("registry", help="the registry of the forecasters (D-060, D-061)")
    actions = reg.add_subparsers(dest="action", required=True)
    plans = sorted(query.PLANS)
    register = actions.add_parser("register", help="fit a plan's forecaster and register it")
    register.add_argument("--plan", choices=plans, required=True)
    register.add_argument("--day", type=_day, help="decision day (default: today, Madrid)")
    register.add_argument("--final", action="store_true", help="a day of the test period (D-039)")
    register.add_argument("--auto", action="store_true", help="then apply the automatic promotion")
    auto = actions.add_parser("auto", help="the automatic promotion of a version (D-061)")
    auto.add_argument("--plan", choices=plans, required=True)
    auto.add_argument("--version", type=int, required=True)
    promote = actions.add_parser("promote", help="make a version the champion by hand")
    promote.add_argument("--plan", choices=plans, required=True)
    promote.add_argument("--version", type=int, required=True)
    promote.add_argument("--reason", required=True)
    back = actions.add_parser("rollback", help="back to the previous champion, and freeze")
    back.add_argument("--plan", choices=plans, required=True)
    back.add_argument("--reason", required=True)
    thaw = actions.add_parser("unfreeze", help="let new versions be promoted on their own again")
    thaw.add_argument("--plan", choices=plans, required=True)
    thaw.add_argument("--reason", required=True)
    status = actions.add_parser("status", help="champion, challenger, frozen and last moves")
    status.add_argument("--plan", choices=plans, action="append", help="default: both")
    clean = actions.add_parser("cleanup", help="remove versions older than the days kept")
    clean.add_argument("--plan", choices=plans, required=True)
    clean.add_argument("--today", type=_day, help="default: today, Madrid")
    clean.add_argument("--keep-days", type=int, default=30)
    show = actions.add_parser("predict", help="forecast a decision day with a version")
    show.add_argument("--plan", choices=plans, required=True)
    show.add_argument("--day", type=_day, required=True, help="decision day")
    which = show.add_mutually_exclusive_group()
    which.add_argument("--alias", choices=["champion", "challenger"])
    which.add_argument("--version", type=int)

    live_commands.add_parser(commands)
    site_commands.add_parser(commands)
    monitor_commands.add_parser(commands)
    release.add_parser(commands)

    push = commands.add_parser("data-push", help="copy new landing files to a lasting folder")
    push.add_argument("--to", dest="copy", type=Path, required=True)
    pull = commands.add_parser("data-pull", help="take the landing files of a lasting folder")
    pull.add_argument("--from", dest="copy", type=Path, required=True)
    keep = commands.add_parser(
        "results-push", help="copy the results (backtests, decision) to a lasting folder (D-066)"
    )
    keep.add_argument("--to", dest="copy", type=Path, required=True)
    take = commands.add_parser("results-pull", help="take the results of a lasting folder")
    take.add_argument("--from", dest="copy", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.command == "check-store":
        folder = data_dir()
        try:
            rows = check_store(folder)
        except StoreError as error:
            print(f"store check failed: {error}", file=sys.stderr)
            return 1
        print(f"store ok: {rows} rows written and read back in {folder}")
        return 0
    if args.command is None or args.command == "version":
        print(__version__)
        return 0

    store = RawStore(data_dir())
    try:
        if args.command in ("ingest", "backfill"):
            first, last = (
                (args.date, args.date) if args.command == "ingest" else (args.first, args.last)
            )
            if first > last:
                parser.error(f"--from {first} is after --to {last}")
            sources = tuple(args.source or pipeline.SOURCES)
            loaded = _print_load(pipeline.load(store, _clients(sources), first, last, sources))
            result = quality.validate(store, first, last, sources)
            _print_validation(result)
            _build_clean(store)
            if args.command == "ingest":
                _print_gaps(store, first, last)
            # The daily load stops on a critical finding; a backfill puts the day in
            # quarantine and goes on (D-029).
            if args.command == "ingest" and not result.ok:
                return 1
            return loaded
        if args.command == "validate":
            if args.first > args.last:
                parser.error(f"--from {args.first} is after --to {args.last}")
            sources = tuple(args.source or pipeline.SOURCES)
            result = quality.validate(store, args.first, args.last, sources)
            _print_validation(result)
            return 0 if result.ok else 1
        if args.command == "delete-day":
            with store.lock():
                print(f"rows removed: {store.delete_day(args.date)}")
            return 0
        if args.command == "rebuild-raw":
            for name, rows in pipeline.rebuild(store).items():
                print(f"{name}: {rows} rows")
            return 0
        if args.command == "build-clean":
            _build_clean(store)
            return 0
        if args.command == "features":
            if args.first > args.last:
                parser.error(f"--from {args.first} is after --to {args.last}")
            built = build_features(store, args.first, args.last)
            print(f"features {built.version}: {built.table.height} rows in {built.path}")
            return 0
        if args.command == "inputs":
            return _print_inputs(store, args.date, args.plan)
        if args.command == "backtest":
            plans = args.plan or sorted(query.PLANS)
            return _print_backtest(store, args.recipe, args.period, plans, args.final)
        if args.command == "baselines":
            return _print_baselines(store, args.period, args.plan, args.final)
        if args.command == "euros":
            return _print_euros(store, args.period, args.plan, args.final)
        if args.command == "france":
            return _print_france(store, args.plan)
        if args.command == "promotion":
            return _print_promotion(store, args.plan)
        if args.command == "profiles":
            return _print_profiles(store, args.live)
        if args.command == "final":
            return _print_final(store, args.plan, args.final)
        if args.command == "uncertainty":
            windows = args.window or list(calibrate.WINDOWS)
            return _print_uncertainty(store, args.period, args.plan, windows, args.final)
        if args.command == "compare":
            plans = args.plan or sorted(query.PLANS)
            losses = args.loss or ["mae"]
            return _print_compare(store, args.recipe, args.against, args.period, plans, losses)
        if args.command == "combine":
            plans = args.plan or sorted(query.PLANS)
            return _print_combine(store, args.name, args.members, args.period, plans)
        if args.command == "calibrate":
            plans = args.plan or sorted(query.PLANS)
            return _print_calibrate(store, args.recipe, args.window, args.period, plans, args.final)
        if args.command == "model-check":
            plans = args.plan or sorted(query.PLANS)
            return _print_model_check(store, args.candidate, args.window, args.period, plans)
        if args.command == "track":
            return _print_track(store)
        if args.command == "registry":
            return _print_registry(store, args)
        if args.command == "daily":
            return live_commands.main(args, data_dir(), backtest.git_commit())
        if args.command == "site":
            return site_commands.main(args, data_dir())
        if args.command == "monitor":
            return monitor_commands.main(args, data_dir())
        if args.command == "release":
            return release.main(args)
        if args.command == "data-push":
            return _print_copy(datacopy.push(store.landing.root, args.copy), "pushed")
        if args.command == "data-pull":
            return _print_copy(datacopy.pull(args.copy, store.landing.root), "pulled")
        if args.command == "results-push":
            return _print_results(results.push(store.data_dir, args.copy), "pushed")
        if args.command == "results-pull":
            return _print_results(results.pull(args.copy, store.data_dir), "pulled")
    except (
        StoreBusyError,
        SourceError,
        ReaderError,
        LandingError,
        CleanError,
        LockedPeriodError,
        baselines.BaselineError,
        euros.EuroError,
        uncertainty.UncertaintyError,
        promotion.PromotionError,
        profiles.ProfileError,
        backtest.BacktestError,
        compare.CompareError,
        combine.CombineError,
        calibrate.CalibrationError,
        model_tests.ModelTestError,
        results.ResultsCopyError,
    ) as error:
        print(f"{args.command} failed: {error}", file=sys.stderr)
        return 1
    parser.error(f"unknown command {args.command}")  # pragma: no cover (argparse rejects first)


if __name__ == "__main__":
    sys.exit(main())
