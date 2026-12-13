"""The validation rules (D-029): each one has an id, a level, a threshold and its reason, and
is checked with pandera (D-028) on a "subject" table built from the data.

A subject has one row per thing checked, with the columns `series`, `delivery_day` and
`detail` (what to print when the row fails). docs/data_validation.md lists every rule with
the same fields (test T-62).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

import pandera.polars as pa
import polars as pl

from electricity_battery.ingest import entsoe
from electricity_battery.ingest.landing import Landing, LandingError
from electricity_battery.ingest.tables import ENTSOE_VALUES, ESIOS_VALUES, MIBGAS_GAS, OMIE_PRICES
from electricity_battery.ingest.timeutil import (
    MADRID,
    day_end_utc,
    day_start_utc,
    days,
    market_resolution_minutes,
)
from electricity_battery.quality.limits import limits_frame
from electricity_battery.quality.views import (
    DEMAND,
    FIRST_DAY,
    FORECASTS,
    GAS_SERIES,
    OMIE_SERIES,
    PRICE,
    SOLAR,
    WIND,
    WIND_SOLAR,
    Data,
    esios_series,
)


class Level(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"


@dataclass(frozen=True)
class Context:
    data: Data
    first: date
    last: date
    landing: Landing
    # When the check runs: a day of realised French data still being published is not
    # counted as short (rule R-20). None: every day is complete.
    now: datetime | None = None

    @property
    def calendar(self) -> pl.DataFrame:
        """The days checked: their limits in UTC, length and market period length."""
        checked = days(self.first, self.last)
        return pl.DataFrame(
            {
                "delivery_day": checked,
                "day_start": [day_start_utc(d) for d in checked],
                "day_end": [day_end_utc(d) for d in checked],
                "market_res": [market_resolution_minutes(d) for d in checked],
            },
            schema_overrides={"market_res": pl.Int64},
        ).with_columns(
            minutes=(pl.col("day_end") - pl.col("day_start")).dt.total_minutes(),
            day_start=pl.col("day_start").dt.cast_time_unit("us"),
            day_end=pl.col("day_end").dt.cast_time_unit("us"),
        )


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    level: Level
    applies_to: str
    threshold: str
    why: str
    subject: Callable[[Context], pl.DataFrame]
    schema: pa.DataFrameSchema


def check(name: str, ok: pl.Expr) -> pa.DataFrameSchema:
    """A schema with one check: the rows where `ok` is false fail."""
    return pa.DataFrameSchema(checks=[pa.Check(lambda d: d.lazyframe.select(ok), name=name)])


# ---------------------------------------------------------------- the series as long tables

PRICE_SERIES = (OMIE_SERIES, esios_series(PRICE))
FORECAST_SERIES = tuple(esios_series(i) for i in FORECASTS)


def _hourly(data: Data) -> pl.DataFrame:
    """Every value of the hourly series: series, delivery_day, delivery_start, resolution."""
    columns = ["series", "delivery_day", "delivery_start", "resolution_min"]
    return pl.concat([data.omie.select(columns), data.esios.select(columns)])


def _prices(data: Data) -> pl.DataFrame:
    """Electricity prices in one column: OMIE Spain and Portugal, ESIOS Spain."""
    columns = ["series", "delivery_day", "delivery_start"]
    omie = data.omie
    esios = data.esios.filter(pl.col("indicator") == PRICE)
    return pl.concat(
        [
            omie.select(*columns, pl.lit("ES").alias("zone"), pl.col("price_es").alias("price")),
            omie.select(*columns, pl.lit("PT").alias("zone"), pl.col("price_pt").alias("price")),
            esios.select(*columns, pl.lit("ES").alias("zone"), pl.col("value").alias("price")),
        ]
    )


def _forecasts(data: Data) -> pl.DataFrame:
    return data.esios.filter(pl.col("indicator").is_in(FORECASTS))


def _with_detail(frame: pl.DataFrame, detail: pl.Expr) -> pl.DataFrame:
    return frame.with_columns(detail=detail)


# ---------------------------------------------------------------- R-01 to R-05: shape


def _period_counts(ctx: Context, series: tuple[str, ...], market: bool) -> pl.DataFrame:
    counts = (
        _hourly(ctx.data)
        .filter(pl.col("series").is_in(series))
        .group_by("series", "delivery_day")
        .agg(n=pl.len())
    )
    res = pl.col("market_res") if market else pl.lit(60)
    joined = counts.join(ctx.calendar, on="delivery_day").with_columns(
        expected=(pl.col("minutes") // res).cast(pl.UInt32)
    )
    return _with_detail(joined, pl.format("{} periods, expected {}", "n", "expected"))


def _grid(ctx: Context) -> pl.DataFrame:
    rows = _hourly(ctx.data).join(ctx.calendar, on="delivery_day")
    expected = (
        pl.when(pl.col("series").is_in(PRICE_SERIES)).then(pl.col("market_res")).otherwise(60)
    )
    offset = (pl.col("delivery_start") - pl.col("day_start")).dt.total_minutes()
    return rows.with_columns(
        ok=(pl.col("delivery_start") >= pl.col("day_start"))
        & (pl.col("delivery_start") < pl.col("day_end"))
        & (pl.col("resolution_min") == expected)
        & (offset % expected == 0),
        detail=pl.format(
            "period at {} UTC of {} min, expected {} min periods inside the day",
            pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
            "resolution_min",
            expected,
        ),
    )


def _gas_rows_per_file(ctx: Context) -> pl.DataFrame:
    counts = ctx.data.gas_raw.group_by("landing_file", "delivery_day").agg(n=pl.len())
    return counts.with_columns(
        series=pl.lit(GAS_SERIES),
        detail=pl.format("{} prices for one day in {}", "n", "landing_file"),
    )


def _duplicates(ctx: Context) -> pl.DataFrame:
    def flag(frame: pl.DataFrame, identity: list[str], series: pl.Expr) -> pl.DataFrame:
        return frame.select(
            series.alias("series"),
            "delivery_day",
            pl.struct(identity).is_duplicated().alias("duplicated"),
            pl.lit("the same fact appears twice in the raw table").alias("detail"),
        )

    data = ctx.data
    return pl.concat(
        [
            flag(data.omie_raw, OMIE_PRICES.identity, pl.lit(OMIE_SERIES)),
            flag(data.esios_raw, ESIOS_VALUES.identity, pl.format("esios_{}", "indicator")),
            flag(data.gas_raw, MIBGAS_GAS.identity, pl.lit(GAS_SERIES)),
            flag(
                data.entsoe_raw,
                ENTSOE_VALUES.identity,
                pl.format("entsoe_{}", "query"),
            ),
        ]
    )


# ---------------------------------------------------------------- R-06 to R-15: values


def _nulls(ctx: Context) -> pl.DataFrame:
    prices = _prices(ctx.data).select(
        "series", "delivery_day", pl.col("price").alias("value"), "delivery_start", "zone"
    )
    forecasts = _forecasts(ctx.data).select(
        "series", "delivery_day", "value", "delivery_start", pl.lit("ES").alias("zone")
    )
    both = pl.concat([prices, forecasts])
    return _with_detail(
        both,
        pl.format(
            "no value at {} UTC ({})",
            pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
            "zone",
        ),
    )


def _price_detail() -> pl.Expr:
    return pl.format(
        "{} {} EUR/MWh at {} UTC",
        "zone",
        "price",
        pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
    )


def _official_limits(ctx: Context) -> pl.DataFrame:
    prices = _prices(ctx.data).drop_nulls("price").sort("delivery_day")
    joined = prices.join_asof(limits_frame(), left_on="delivery_day", right_on="first_day")
    return joined.with_columns(
        detail=pl.format(
            "{} outside the official limits {} to {}", _price_detail(), "limit_min", "limit_max"
        )
    )


def _prices_with_detail(ctx: Context) -> pl.DataFrame:
    return _prices(ctx.data).drop_nulls("price").with_columns(detail=_price_detail())


def _forecast_detail() -> pl.Expr:
    return pl.format(
        "{} MW at {} UTC", "value", pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M")
    )


def _forecast_values(ctx: Context) -> pl.DataFrame:
    return _forecasts(ctx.data).drop_nulls("value").with_columns(detail=_forecast_detail())


# Usual ranges of REE's D+1 forecasts, in MW (seen 2019 to 2026: demand 14,170 to 42,399;
# wind 348 to 20,879; solar PV 0 to 33,295; wind + PV 542 to 42,320).
USUAL_MAX = {DEMAND: 50_000.0, WIND: 30_000.0, SOLAR: 45_000.0, WIND_SOLAR: 75_000.0}
USUAL_MIN = {DEMAND: 12_000.0, WIND: 0.0, SOLAR: 0.0, WIND_SOLAR: 0.0}


def _usual_forecasts(ctx: Context) -> pl.DataFrame:
    values = _forecast_values(ctx)
    return values.with_columns(
        low=pl.col("indicator").replace_strict(USUAL_MIN, return_dtype=pl.Float64),
        high=pl.col("indicator").replace_strict(USUAL_MAX, return_dtype=pl.Float64),
    ).with_columns(detail=pl.format("{}, usual range {} to {}", "detail", "low", "high"))


def _night_solar(ctx: Context) -> pl.DataFrame:
    solar = _forecast_values(ctx).filter(pl.col("indicator") == SOLAR)
    hour = pl.col("delivery_start").dt.convert_time_zone(str(MADRID)).dt.hour()
    return solar.filter(hour < 4).with_columns(
        detail=pl.format("solar PV {} (between 0:00 and 4:00 in Madrid)", "detail")
    )


def _wind_plus_solar(ctx: Context) -> pl.DataFrame:
    values = _forecasts(ctx.data).drop_nulls("value")
    wide = values.pivot(
        on="indicator", index=["delivery_day", "delivery_start"], values="value"
    ).drop_nulls()
    names = {str(i) for i in (WIND, SOLAR, WIND_SOLAR)}
    if not names <= set(wide.columns):
        return pl.DataFrame(
            schema={"series": pl.String, "delivery_day": pl.Date, "gap": pl.Float64}
        ).with_columns(detail=pl.lit(""))
    gap = pl.col(str(WIND_SOLAR)) - pl.col(str(WIND)) - pl.col(str(SOLAR))
    return wide.with_columns(
        series=pl.lit(esios_series(WIND_SOLAR)),
        gap=gap,
        detail=pl.format(
            "wind + PV {} MW, wind {} + PV {} at {} UTC",
            pl.col(str(WIND_SOLAR)),
            pl.col(str(WIND)),
            pl.col(str(SOLAR)),
            pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
        ),
    )


def _omie_vs_esios(ctx: Context) -> pl.DataFrame:
    omie = ctx.data.omie.select("delivery_day", "delivery_start", "price_es")
    esios = ctx.data.esios.filter(pl.col("indicator") == PRICE).select("delivery_start", "value")
    joined = omie.join(esios, on="delivery_start").drop_nulls(["price_es", "value"])
    return joined.with_columns(
        series=pl.lit(esios_series(PRICE)),
        gap=(pl.col("price_es") - pl.col("value")).abs(),
        detail=pl.format(
            "OMIE {} and ESIOS {} EUR/MWh at {} UTC",
            "price_es",
            "value",
            pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
        ),
    )


def _gas_prices(ctx: Context) -> pl.DataFrame:
    return (
        ctx.data.gas.drop_nulls("last_price")
        .select("series", "delivery_day", "last_price")
        .with_columns(detail=pl.format("gas {} EUR/MWh", "last_price"))
    )


def _gas_jumps(ctx: Context) -> pl.DataFrame:
    gas = ctx.data.gas.drop_nulls("last_price").sort("delivery_day")
    gas = gas.with_columns(
        before=pl.col("last_price").shift(),
        gap_days=(pl.col("delivery_day") - pl.col("delivery_day").shift()).dt.total_days(),
    ).filter(pl.col("gap_days") == 1)
    return gas.select(
        "series",
        "delivery_day",
        change=(pl.col("last_price") - pl.col("before")).abs(),
        ratio=((pl.col("last_price") / pl.col("before")) - 1).abs(),
        detail=pl.format("gas from {} to {} EUR/MWh", "before", "last_price"),
    )


def _gas_without_price(ctx: Context) -> pl.DataFrame:
    return ctx.data.gas.select(
        "series",
        "delivery_day",
        "last_price",
        detail=pl.lit("no gas price that day (no trades); the last price is carried (T-09)"),
    )


# ---------------------------------------------------------------- R-16 to R-18: history


def _coverage(ctx: Context) -> pl.DataFrame:
    present = pl.concat(
        [
            _hourly(ctx.data).select("series", "delivery_day"),
            ctx.data.gas.select("series", "delivery_day"),
            ctx.data.entsoe.select("series", "delivery_day"),
        ]
    ).unique()
    rows = []
    for series, first in FIRST_DAY.items():
        for day in days(max(ctx.first, first), ctx.last) if ctx.last >= first else []:
            rows.append((series, day))
    expected = pl.DataFrame(
        rows, schema={"series": pl.String, "delivery_day": pl.Date}, orient="row"
    )
    return expected.join(
        present.with_columns(present=pl.lit(True)), on=["series", "delivery_day"], how="left"
    ).with_columns(
        present=pl.col("present").fill_null(False),
        detail=pl.lit("no data for this day"),
    )


def _omie_revisions(ctx: Context) -> pl.DataFrame:
    raw = ctx.data.omie_raw
    versions = raw.group_by("delivery_day").agg(pl.col("file_version").unique().sort())
    revised = versions.filter(pl.col("file_version").list.len() > 1).with_columns(
        last=pl.col("file_version").list.get(-1), before=pl.col("file_version").list.get(-2)
    )
    if revised.is_empty():
        return pl.DataFrame(
            schema={"series": pl.String, "delivery_day": pl.Date, "changed": pl.Boolean}
        ).with_columns(detail=pl.lit(""))
    keys = ["delivery_day", "delivery_start"]
    last = raw.join(revised.select("delivery_day", "last"), on="delivery_day").filter(
        pl.col("file_version") == pl.col("last")
    )
    before = raw.join(revised.select("delivery_day", "before"), on="delivery_day").filter(
        pl.col("file_version") == pl.col("before")
    )
    both = last.select(*keys, "price_es", "price_pt", "last").join(
        before.select(*keys, "price_es", "price_pt", "before"), on=keys, how="full", coalesce=True
    )
    changed = (
        (pl.col("price_es") != pl.col("price_es_right"))
        | (pl.col("price_pt") != pl.col("price_pt_right"))
        | pl.col("price_es").is_null()
        | pl.col("price_es_right").is_null()
    )
    return (
        both.group_by("delivery_day")
        .agg(changed=changed.any(), last=pl.col("last").max(), before=pl.col("before").max())
        .with_columns(
            series=pl.lit(OMIE_SERIES),
            detail=pl.format("OMIE version {} changed prices of version {}", "last", "before"),
        )
    )


def _landing_files(ctx: Context) -> pl.DataFrame:
    rows = []
    for record in ctx.landing.records():
        try:
            ctx.landing.read(record)
            rows.append((record.source, record.file, True, ""))
        except LandingError as error:
            rows.append((record.source, record.file, False, str(error)))
    frame = pl.DataFrame(
        rows,
        schema={"series": pl.String, "file": pl.String, "intact": pl.Boolean, "detail": pl.String},
        orient="row",
    )
    return frame.with_columns(delivery_day=pl.lit(None, pl.Date))


# ---------------------------------------------------------------- R-20 to R-28: France

# Realised values arrive about an hour after each quarter; a day counts as complete two
# hours after it ends (the same margin as their knowledge hour, D-076).
ACTUAL_LAG = timedelta(hours=2)
FR_ACTUALS = tuple(s.checked_as for s in entsoe.SERIES if s.name.endswith("_actual"))
FR_CAPACITY = tuple(s.checked_as for s in entsoe.SERIES if s.query.startswith("capacity"))
FR_LOAD = tuple(s.checked_as for s in entsoe.SERIES if s.query.startswith("load"))
FR_GENERATION = tuple(
    s.checked_as
    for s in entsoe.SERIES
    if s.query in ("wind_solar_forecast", "generation_forecast", "generation_actual")
)
FR_SOLAR = tuple(s.checked_as for s in entsoe.SERIES if s.psr_type == "B16")
FR_PRICE = entsoe.SERIES[0].checked_as
# Possible and usual values, in MW. The French interconnection with Spain has offered up to
# about 3,300 MW; French demand peaked near 102,000 MW (February 2012).
CAPACITY_USUAL_MAX = 6_000.0
LOAD_POSSIBLE = (10_000.0, 130_000.0)
LOAD_USUAL = (28_000.0, 100_000.0)
NIGHT_SOLAR_MAX = 50.0


def _fr_detail(unit: str) -> pl.Expr:
    return pl.format(
        "{} {} at {} UTC",
        "value",
        pl.lit(unit),
        pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
    )


def _fr_values(ctx: Context, series: tuple[str, ...], unit: str = "MW") -> pl.DataFrame:
    values = ctx.data.entsoe.filter(pl.col("series").is_in(series))
    return values.with_columns(detail=_fr_detail(unit))


def _fr_period_counts(ctx: Context) -> pl.DataFrame:
    counts = ctx.data.entsoe.group_by("series", "delivery_day").agg(
        n=pl.len(), res=pl.col("resolution_min").min()
    )
    joined = counts.join(ctx.calendar, on="delivery_day")
    if ctx.now is not None:
        unfinished = pl.col("day_end") + ACTUAL_LAG > ctx.now
        joined = joined.filter(~(pl.col("series").is_in(FR_ACTUALS) & unfinished))
    joined = joined.with_columns(expected=(pl.col("minutes") // pl.col("res")).cast(pl.UInt32))
    return _with_detail(
        joined, pl.format("{} periods of {} min, expected {}", "n", "res", "expected")
    )


def _fr_grid(ctx: Context) -> pl.DataFrame:
    rows = ctx.data.entsoe.join(ctx.calendar, on="delivery_day")
    offset = (pl.col("delivery_start") - pl.col("day_start")).dt.total_minutes()
    return rows.with_columns(
        ok=(pl.col("delivery_start") >= pl.col("day_start"))
        & (pl.col("delivery_start") < pl.col("day_end"))
        & (offset % pl.col("resolution_min") == 0),
        detail=pl.format(
            "period at {} UTC of {} min, not on its grid inside the day",
            pl.col("delivery_start").dt.strftime("%Y-%m-%d %H:%M"),
            "resolution_min",
        ),
    )


def _fr_price_limits(ctx: Context) -> pl.DataFrame:
    prices = _fr_values(ctx, (FR_PRICE,), "EUR/MWh").sort("delivery_day")
    joined = prices.join_asof(limits_frame(), left_on="delivery_day", right_on="first_day")
    return joined.with_columns(
        detail=pl.format(
            "France {} outside the official limits {} to {}", "detail", "limit_min", "limit_max"
        )
    )


def _fr_night_solar(ctx: Context) -> pl.DataFrame:
    hour = pl.col("delivery_start").dt.convert_time_zone(str(MADRID)).dt.hour()
    return (
        _fr_values(ctx, FR_SOLAR)
        .filter(hour < 4)
        .with_columns(detail=pl.format("solar {} (between 0:00 and 4:00 in Madrid)", "detail"))
    )


# ---------------------------------------------------------------- the rules

C, W = Level.CRITICAL, Level.WARNING

RULES: tuple[Rule, ...] = (
    Rule(
        "R-01",
        "Periods per day",
        C,
        "OMIE price, ESIOS price (600)",
        "24, 23 or 25 hours before 1 Oct 2025; 96, 92 or 100 quarter-hours from then on, "
        "from the tz database",
        "One period too many or too few shifts the daily profile, and the battery charges "
        "at the wrong time",
        lambda ctx: _period_counts(ctx, PRICE_SERIES, market=True),
        check("R-01", pl.col("n") == pl.col("expected")),
    ),
    Rule(
        "R-02",
        "Periods per day",
        C,
        "REE D+1 forecasts (1775, 1777, 1779, 10358)",
        "24, 23 or 25 hours (the forecasts stay hourly)",
        "Same as R-01",
        lambda ctx: _period_counts(ctx, FORECAST_SERIES, market=False),
        check("R-02", pl.col("n") == pl.col("expected")),
    ),
    Rule(
        "R-03",
        "One gas price per delivery day",
        C,
        "MIBGAS gas",
        "1 day-ahead row per delivery day in each file",
        "Two prices for one day means a file was misread",
        _gas_rows_per_file,
        check("R-03", pl.col("n") == 1),
    ),
    Rule(
        "R-04",
        "Time grid",
        C,
        "OMIE price, ESIOS price and forecasts",
        "every period starts inside its Madrid day, on a multiple of its length, and has "
        "the length of the market that day (forecasts: 60 min)",
        "A time zone shift passes R-01 but moves every price by an hour",
        _grid,
        check("R-04", pl.col("ok")),
    ),
    Rule(
        "R-05",
        "No duplicates",
        C,
        "all raw tables",
        "no fact twice in a raw table (same identity columns)",
        "A doubled period weighs twice in the model and in the euros; the tables already "
        "remove duplicates, so this guards against a change in a reader",
        _duplicates,
        check("R-05", ~pl.col("duplicated")),
    ),
    Rule(
        "R-06",
        "No missing values",
        C,
        "electricity prices (Spain, Portugal) and forecasts",
        "0 empty values",
        "A gap filled with 0 by mistake is a false price",
        _nulls,
        pa.DataFrameSchema({"value": pa.Column(nullable=False)}),
    ),
    Rule(
        "R-07",
        "Official price limits",
        C,
        "electricity prices (Spain, Portugal)",
        "inside the harmonised limits of that day (quality/limits.py): -500 to +3,000 "
        "EUR/MWh, +4,000 from 11 May 2022, -600 from 29 May 2026",
        "A price outside them cannot exist: it is a reading or unit error",
        _official_limits,
        check("R-07", pl.col("price").is_between(pl.col("limit_min"), pl.col("limit_max"))),
    ),
    Rule(
        "R-08",
        "Usual price range",
        W,
        "electricity prices (Spain, Portugal)",
        "-15 to 700 EUR/MWh (the range seen 2014 to 2026)",
        "Possible, but worth a look before trusting it",
        _prices_with_detail,
        pa.DataFrameSchema({"price": pa.Column(checks=pa.Check.in_range(-15.0, 700.0))}),
    ),
    Rule(
        "R-09",
        "Possible forecast values",
        C,
        "REE D+1 forecasts",
        "0 to 100,000 MW",
        "A negative value, or one in kW instead of MW, is a unit or reading error",
        _forecast_values,
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.in_range(0.0, 100_000.0))}),
    ),
    Rule(
        "R-10",
        "Usual forecast values",
        W,
        "REE D+1 forecasts",
        "demand 12 to 50 GW; wind up to 30 GW; PV up to 45 GW; wind + PV up to 75 GW",
        "Catches a partial unit change, or a real record worth knowing about",
        _usual_forecasts,
        check("R-10", pl.col("value").is_between(pl.col("low"), pl.col("high"))),
    ),
    Rule(
        "R-11",
        "No sun at night",
        W,
        "REE D+1 solar PV forecast (1779)",
        "at most 100 MW between 0:00 and 4:00 in Madrid",
        "Solar power at night means the hours are shifted",
        _night_solar,
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.le(100.0))}),
    ),
    Rule(
        "R-12",
        "Wind + PV is their sum",
        W,
        "REE D+1 wind + PV forecast (10358)",
        "differs from wind (1777) + PV (1779) by at most 1 MW",
        "REE publishes it as their exact sum; a difference means one of them is wrong",
        _wind_plus_solar,
        check("R-12", pl.col("gap").abs() <= 1.0),
    ),
    Rule(
        "R-13",
        "OMIE equals ESIOS",
        W,
        "ESIOS price (600) against OMIE",
        "at most 0.01 EUR/MWh apart in every period present in both",
        "OMIE is the official price (D-014); ESIOS is the witness",
        _omie_vs_esios,
        check("R-13", pl.col("gap") <= 0.0101),
    ),
    Rule(
        "R-14",
        "Possible gas price",
        C,
        "MIBGAS gas",
        "0 to 1,000 EUR/MWh",
        "Outside it the price is a reading or unit error (highest ever: 240 EUR/MWh)",
        _gas_prices,
        pa.DataFrameSchema({"last_price": pa.Column(checks=pa.Check.in_range(0.0, 1_000.0))}),
    ),
    Rule(
        "R-15",
        "Gas jump",
        W,
        "MIBGAS gas",
        "more than 30 % and more than 5 EUR/MWh from the day before",
        "A session with few trades or real news: worth a look",
        _gas_jumps,
        check("R-15", ~((pl.col("ratio") > 0.30) & (pl.col("change") > 5.0))),
    ),
    Rule(
        "R-16",
        "No missing day",
        C,
        "every series, from its first day",
        "0 missing days",
        "A missing day breaks no other rule",
        _coverage,
        check("R-16", pl.col("present")),
    ),
    Rule(
        "R-17",
        "OMIE revision",
        W,
        "OMIE price",
        "a new file version changes a price of a day already loaded",
        "The euros of that day must be computed again",
        _omie_revisions,
        check("R-17", ~pl.col("changed")),
    ),
    Rule(
        "R-18",
        "Intact original files",
        C,
        "landing files",
        "every file matches the fingerprint on its card",
        "The original bytes are the only truth (D-025); a damaged one cannot rebuild the tables",
        _landing_files,
        check("R-18", pl.col("intact")),
    ),
    Rule(
        "R-19",
        "Gas day without a price",
        W,
        "MIBGAS gas",
        "a delivery day without a day-ahead price",
        "Happens on days with no trades (26 days, 2015 to 2019); the last price is carried (T-09)",
        _gas_without_price,
        pa.DataFrameSchema({"last_price": pa.Column(nullable=False)}),
    ),
    Rule(
        "R-20",
        "Periods per day (France)",
        C,
        "every French series (ENTSO-E)",
        "the day's length over the series' period length (15 or 60 min), clock changes "
        "included; a day of realised values counts from two hours after it ends",
        "A short day leaves gaps; a long one shifts the daily profile",
        _fr_period_counts,
        check("R-20", pl.col("n") == pl.col("expected")),
    ),
    Rule(
        "R-21",
        "Time grid (France)",
        C,
        "every French series (ENTSO-E)",
        "every period starts inside its Madrid day, on a multiple of its length",
        "A time zone shift moves every value by an hour",
        _fr_grid,
        check("R-21", pl.col("ok")),
    ),
    Rule(
        "R-22",
        "Official price limits (France)",
        C,
        "French day-ahead price",
        "inside the harmonised limits of that day, the same as Spain's (quality/limits.py)",
        "Both markets clear in the same European auction: a price outside them is an error",
        _fr_price_limits,
        check("R-22", pl.col("value").is_between(pl.col("limit_min"), pl.col("limit_max"))),
    ),
    Rule(
        "R-23",
        "Possible capacity",
        C,
        "capacity of the French border, both directions (offered and forecast)",
        "0 MW or more (0 is real: an outage or maintenance)",
        "A negative capacity is a reading error",
        lambda ctx: _fr_values(ctx, FR_CAPACITY),
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.ge(0.0))}),
    ),
    Rule(
        "R-24",
        "Usual capacity",
        W,
        "capacity of the French border, both directions (offered and forecast)",
        f"at most {CAPACITY_USUAL_MAX:,.0f} MW",
        "Above twice the largest seen: a unit change or a new line worth knowing about",
        lambda ctx: _fr_values(ctx, FR_CAPACITY),
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.le(CAPACITY_USUAL_MAX))}),
    ),
    Rule(
        "R-25",
        "Possible French demand",
        C,
        "French demand, forecast and realised",
        f"{LOAD_POSSIBLE[0]:,.0f} to {LOAD_POSSIBLE[1]:,.0f} MW",
        "Outside it the value is a unit or reading error (record about 102,000 MW)",
        lambda ctx: _fr_values(ctx, FR_LOAD),
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.in_range(*LOAD_POSSIBLE))}),
    ),
    Rule(
        "R-26",
        "Usual French demand",
        W,
        "French demand, forecast and realised",
        f"{LOAD_USUAL[0]:,.0f} to {LOAD_USUAL[1]:,.0f} MW",
        "Possible, but worth a look before trusting it",
        lambda ctx: _fr_values(ctx, FR_LOAD),
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.in_range(*LOAD_USUAL))}),
    ),
    Rule(
        "R-27",
        "Possible French generation",
        C,
        "French wind, solar, nuclear and total generation, forecast and realised",
        "0 MW or more",
        "Generation cannot be negative (consumption such as pumping is left out when read)",
        lambda ctx: _fr_values(ctx, FR_GENERATION),
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.ge(0.0))}),
    ),
    Rule(
        "R-28",
        "No French sun at night",
        W,
        "French solar, forecast and realised",
        f"at most {NIGHT_SOLAR_MAX:.0f} MW between 0:00 and 4:00 in Madrid",
        "Solar power at night means the hours are shifted",
        _fr_night_solar,
        pa.DataFrameSchema({"value": pa.Column(checks=pa.Check.le(NIGHT_SOLAR_MAX))}),
    ),
)
