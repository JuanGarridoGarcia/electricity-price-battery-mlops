"""What the features are (D-035, D-036): name, group, formula, when each is known and which
plans have it, and the columns a model of a plan uses. Kept apart from `build.py`, which
computes them, so a model can ask for its columns without reaching the builder (test T-86).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    """A feature, its group (D-012: groups are switched on and off for ablations), the plans
    that have it, how it is computed and from when it is known (D-032)."""

    name: str
    group: str
    formula: str
    known: str
    plans: tuple[str, ...] = ("fallback", "official")


_BOTH = ("fallback", "official")
FEATURES = (
    # calendar: known in advance
    Feature("hour", "calendar", "Madrid hour of the period (0-23)", "always"),
    Feature("quarter", "calendar", "quarter within the hour (0-3; 0 for hourly days)", "always"),
    Feature("weekday", "calendar", "weekday of the delivery day (1 Monday to 7 Sunday)", "always"),
    Feature("month", "calendar", "month of the delivery day", "always"),
    Feature("weekend", "calendar", "delivery day is Saturday or Sunday", "always"),
    Feature(
        "holiday_national",
        "calendar",
        "delivery day is a national holiday (D-036)",
        "official gazette, autumn of the year before",
    ),
    Feature(
        "holiday_share",
        "calendar",
        "share of peninsular demand on holiday on the delivery day, REE 2025 weights (D-036)",
        "official gazettes, autumn of the year before",
    ),
    # prices of Spain: OMIE, ESIOS when OMIE is missing (D-014)
    Feature("price_lag1", "prices_es", "price of the same period on D", "15:30 on D - 1"),
    Feature("price_lag2", "prices_es", "price of the same period on D - 1", "15:30 on D - 2"),
    Feature("price_lag3", "prices_es", "price of the same period on D - 2", "15:30 on D - 3"),
    Feature("price_lag7", "prices_es", "price of the same period on D - 6", "15:30 on D - 7"),
    Feature("price_lag1_mean", "prices_es", "time-weighted mean price of D", "15:30 on D - 1"),
    Feature("price_lag1_min", "prices_es", "lowest price of D", "15:30 on D - 1"),
    Feature("price_lag1_max", "prices_es", "highest price of D", "15:30 on D - 1"),
    Feature(
        "price_lag1_std", "prices_es", "standard deviation of the prices of D", "15:30 on D - 1"
    ),
    Feature(
        "price_week_mean", "prices_es", "time-weighted mean price of D - 6 to D", "15:30 on D - 1"
    ),
    # REE's forecasts for the delivery day: the official plan only (D-031)
    Feature(
        "demand_fc",
        "ree_forecasts",
        "REE demand forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "wind_fc",
        "ree_forecasts",
        "REE wind forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "solar_fc",
        "ree_forecasts",
        "REE solar PV forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "wind_solar_fc",
        "ree_forecasts",
        "REE wind + PV forecast, hour of the period",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc",
        "ree_forecasts",
        "demand_fc - wind_fc - solar_fc",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc_mean",
        "ree_forecasts",
        "mean residual demand forecast of the delivery day",
        "11:00 on D",
        ("official",),
    ),
    Feature(
        "residual_fc_max",
        "ree_forecasts",
        "highest residual demand forecast of the delivery day",
        "11:00 on D",
        ("official",),
    ),
    # REE's forecasts for D, both plans
    Feature(
        "demand_fc_lag1",
        "ree_forecasts",
        "REE demand forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    Feature(
        "wind_fc_lag1",
        "ree_forecasts",
        "REE wind forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    Feature(
        "solar_fc_lag1",
        "ree_forecasts",
        "REE solar PV forecast for D, same clock hour",
        "11:00 on D - 1",
    ),
    # REE's forecasts for D - 6, the same weekday as the delivery day a week earlier: inputs
    # of LEAR as published (D-045)
    Feature(
        "demand_fc_lag7",
        "ree_forecasts",
        "REE demand forecast for D - 6, same clock hour",
        "11:00 on D - 7",
    ),
    Feature(
        "wind_solar_fc_lag7",
        "ree_forecasts",
        "REE wind + PV forecast for D - 6, same clock hour",
        "11:00 on D - 7",
    ),
    # gas (D-030, D-032)
    Feature(
        "gas_price",
        "gas",
        "last MIBGAS closing price known (delivery day <= D)",
        "09:45 on its delivery day",
    ),
    Feature(
        "gas_age_days", "gas", "D minus the delivery day of that price", "09:45 on its delivery day"
    ),
    Feature(
        "gas_change_7d",
        "gas",
        "that price minus the one 7 delivery days before it",
        "09:45 on its delivery day",
    ),
    # regimes known in advance (the gas crisis and the blackout are not features: their
    # dates were set after the fact; they are for evaluation and weights only, test T-82)
    Feature("quarter_hour_market", "regime", "delivery day from 1 Oct 2025", "always"),
    Feature(
        "iberian_exception",
        "regime",
        "delivery day from 15 Jun 2022 to 31 Dec 2023",
        "Royal Decree-law 10/2022, before it started",
    ),
    # Portugal: off in the base model, for the ablation (D-012)
    Feature(
        "price_pt_lag1", "portugal", "Portuguese price of the same period on D", "15:30 on D - 1"
    ),
    Feature(
        "spread_es_pt_lag1_mean",
        "portugal",
        "mean of Spain minus Portugal over D",
        "15:30 on D - 1",
    ),
    Feature(
        "spread_es_pt_lag1_periods",
        "portugal",
        "periods of D where Spain and Portugal differ",
        "15:30 on D - 1",
    ),
    # France (ENTSO-E): off in the base model, for the ablation. Only what is known at the
    # plan's hour (D-076): the French forecasts for the delivery day come in the afternoon
    # and the French demand forecast has no history (D-077), so neither is here.
    Feature(
        "fr_price_lag1",
        "france",
        "French price of the same period on D",
        "18:00 on D - 1 (D-076)",
    ),
    Feature(
        "fr_price_lag1_mean",
        "france",
        "time-weighted mean French price of D",
        "18:00 on D - 1 (D-076)",
    ),
    Feature(
        "spread_es_fr_lag1_mean",
        "france",
        "mean of Spain minus France over the periods of D",
        "18:00 on D - 1 (D-076)",
    ),
    Feature(
        "coupled_es_fr_lag1",
        "france",
        "share of the periods of D where Spain and France had the same price",
        "18:00 on D - 1 (D-076)",
    ),
    Feature(
        "capacity_fr_es",
        "france",
        "capacity offered from France to Spain, hour of the period (the forecast capacity "
        "when the offered one is not known yet)",
        "offered 11:00 on D, forecast 08:00 on D (D-076)",
    ),
    Feature(
        "capacity_es_fr",
        "france",
        "capacity offered from Spain to France, hour of the period (the forecast capacity "
        "when the offered one is not known yet)",
        "offered 11:00 on D, forecast 08:00 on D (D-076)",
    ),
    Feature(
        "fr_nuclear_lag2_mean",
        "france",
        "mean French nuclear generation of D - 1 (MW)",
        "two hours after each period (D-076)",
    ),
)
GROUPS = ("calendar", "prices_es", "ree_forecasts", "gas", "regime", "portugal", "france")
BASE_GROUPS = ("calendar", "prices_es", "ree_forecasts", "gas", "regime")
KEYS = ("decision_day", "plan", "decision_at", "delivery_day", "delivery_start", "resolution_min")
CONTROLS = ("price_source_lag1",)  # omie, esios (the fallback) or null: not a feature


def columns(plan: str, groups: tuple[str, ...] = BASE_GROUPS) -> list[str]:
    """The feature columns a model of `plan` uses, for the given groups (test T-84)."""
    unknown = set(groups) - set(GROUPS)
    if unknown:
        raise ValueError(f"unknown feature groups {sorted(unknown)}")
    return [f.name for f in FEATURES if f.group in groups and plan in f.plans]
