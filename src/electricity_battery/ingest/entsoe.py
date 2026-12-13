"""The French series downloaded from the ENTSO-E Transparency Platform (D-076, D-077).

France is the only interconnection of the Iberian market with the rest of Europe, so its
price, demand, generation and the capacity of the border say something about Spain's price.
Each query is one kind of document of the platform's REST API; a query that is asked per
generation type or per direction of the border becomes several requests.

The hour each series becomes known was measured with the probe of
analysis/f2/france_publication (7 to 14 December 2026, weekdays and a weekend) and is in
`clean/calendar.py`.
"""

from dataclasses import dataclass
from datetime import date

import polars as pl

FRANCE = "10YFR-RTE------C"
SPAIN = "10YES-REE------0"
# Empty text in psr_type or direction: the series has no generation type or no direction.
NONE = ""
# Direction of the border -> (out_Domain, in_Domain) of the request.
DIRECTIONS = {"FR>ES": (FRANCE, SPAIN), "ES>FR": (SPAIN, FRANCE)}
# Generation types kept (ENTSO-E psrType codes).
GENERATION_TYPES = {
    "B14": "nuclear",
    "B16": "solar",
    "B18": "wind_offshore",
    "B19": "wind_onshore",
}
FIRST_DAY = date(2015, 1, 1)  # the platform starts in January 2015


@dataclass(frozen=True)
class Query:
    """One kind of document. `params` are the fixed parameters of the request, apart from
    the period, the token and what `psr_types` or `directions` add."""

    name: str
    document: str  # the documentType, also checked in the answer
    params: tuple[tuple[str, str], ...]
    unit: str  # MAW (megawatt) or EUR per MWH
    psr_types: tuple[str, ...] = ()  # one request per generation type
    directions: tuple[str, ...] = ()  # one request per direction of the border
    by_type: bool = False  # the answer has one time series per generation type
    production_only: bool = False  # drop time series of consumption (outBiddingZone)


QUERIES = {
    q.name: q
    for q in (
        Query(
            "price",
            "A44",
            (
                ("in_Domain", FRANCE),
                ("out_Domain", FRANCE),
                ("contract_MarketAgreement.type", "A01"),
            ),
            "EUR/MWH",
        ),
        Query(
            "load_forecast",
            "A65",
            (("processType", "A01"), ("outBiddingZone_Domain", FRANCE)),
            "MAW",
        ),
        Query(
            "load_actual",
            "A65",
            (("processType", "A16"), ("outBiddingZone_Domain", FRANCE)),
            "MAW",
        ),
        Query(
            "wind_solar_forecast",
            "A69",
            (("processType", "A01"), ("in_Domain", FRANCE)),
            "MAW",
            by_type=True,
            production_only=True,
        ),
        Query(
            "generation_forecast",
            "A71",
            (("processType", "A01"), ("in_Domain", FRANCE)),
            "MAW",
            production_only=True,
        ),
        Query(
            "generation_actual",
            "A75",
            (("processType", "A16"), ("in_Domain", FRANCE)),
            "MAW",
            psr_types=tuple(GENERATION_TYPES),
            by_type=True,
            production_only=True,
        ),
        Query(
            "capacity_offered",
            "A31",
            (("auction.Type", "A01"), ("contract_MarketAgreement.Type", "A01")),
            "MAW",
            directions=tuple(DIRECTIONS),
        ),
        Query(
            "capacity_forecast",
            "A61",
            (("contract_MarketAgreement.Type", "A01"),),
            "MAW",
            directions=tuple(DIRECTIONS),
        ),
    )
}
# First day with data of requests that start later than the platform (measured on
# 13 December 2026: France's first offshore wind farm reports from June 2023).
REQUEST_FIRST_DAY: dict[tuple[str, str], date] = {
    ("generation_actual", "B18"): date(2023, 6, 1),
}


@dataclass(frozen=True)
class Series:
    """A French series of the clean table (`clean_name`) and the rows of the raw table it
    is made of. The validation names it ``entsoe_<name>``."""

    name: str
    query: str
    psr_type: str = NONE
    direction: str = NONE
    first_day: date = FIRST_DAY  # from when a missing day is an error (rule R-16)

    @property
    def checked_as(self) -> str:
        return f"entsoe_{self.name}"


SERIES = (
    Series("fr_price", "price"),
    Series("fr_load_forecast", "load_forecast"),
    Series("fr_load_actual", "load_actual"),
    Series("fr_solar_forecast", "wind_solar_forecast", psr_type="B16"),
    Series("fr_wind_onshore_forecast", "wind_solar_forecast", psr_type="B19"),
    # RTE forecasts its offshore wind from 7 August 2023 (measured 13 Dec 2026).
    Series(
        "fr_wind_offshore_forecast",
        "wind_solar_forecast",
        psr_type="B18",
        first_day=date(2023, 8, 7),
    ),
    Series("fr_generation_forecast", "generation_forecast"),
    Series("fr_nuclear_actual", "generation_actual", psr_type="B14"),
    Series("fr_solar_actual", "generation_actual", psr_type="B16"),
    Series("fr_wind_onshore_actual", "generation_actual", psr_type="B19"),
    Series(
        "fr_wind_offshore_actual", "generation_actual", psr_type="B18", first_day=date(2023, 6, 1)
    ),
    Series("capacity_offered_fr_es", "capacity_offered", direction="FR>ES"),
    Series("capacity_offered_es_fr", "capacity_offered", direction="ES>FR"),
    Series("capacity_forecast_fr_es", "capacity_forecast", direction="FR>ES"),
    Series("capacity_forecast_es_fr", "capacity_forecast", direction="ES>FR"),
)


def series_frame() -> pl.DataFrame:
    """The series as a table: query, psr_type, direction -> name, checked_as."""
    return pl.DataFrame(
        [(s.query, s.psr_type, s.direction, s.name, s.checked_as) for s in SERIES],
        schema=["query", "psr_type", "direction", "name", "checked_as"],
        orient="row",
    )


@dataclass(frozen=True)
class Request:
    """One request of a query: a generation type or a direction, or neither."""

    query: Query
    psr_type: str = NONE
    direction: str = NONE

    @property
    def stem(self) -> str:
        """The start of the request key, for example ``capacity_offered_FR-ES``."""
        parts = [self.query.name]
        if self.psr_type:
            parts.append(self.psr_type)
        if self.direction:
            parts.append(self.direction.replace(">", "-"))
        return "_".join(parts)

    @property
    def first_day(self) -> date:
        return REQUEST_FIRST_DAY.get((self.query.name, self.psr_type), FIRST_DAY)

    def params(self) -> dict[str, str]:
        params = {"documentType": self.query.document, **dict(self.query.params)}
        if self.psr_type:
            params["psrType"] = self.psr_type
        if self.direction:
            params["out_Domain"], params["in_Domain"] = DIRECTIONS[self.direction]
        return params


def requests(names: tuple[str, ...] | None = None) -> list[Request]:
    """Every request of the queries `names` (all of them by default), in a fixed order."""
    chosen = [QUERIES[n] for n in (names or tuple(QUERIES))]
    found = []
    for query in chosen:
        if query.psr_types:
            found += [Request(query, psr_type=p) for p in query.psr_types]
        elif query.directions:
            found += [Request(query, direction=d) for d in query.directions]
        else:
            found.append(Request(query))
    return found


def request_of_key(key: str) -> Request:
    """The request a landing key was made by (``<stem>_<first>_<last>``)."""
    stem = key.rsplit("_", 2)[0]
    for request in requests():
        if request.stem == stem:
            return request
    raise KeyError(f"no ENTSO-E request makes the key {key!r}")
