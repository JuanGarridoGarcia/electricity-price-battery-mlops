"""The battery's parameters, in one place (D-009): the reference battery of step 0.3
(docs/battery.md, section 1) and the scenarios of the euro backtest (D-006, D-008)."""

import math
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Battery:
    """A grid battery that buys and sells in the day-ahead market (docs/battery.md).

    power_mw: charge and discharge limit, grid side. energy_mwh: usable energy.
    round_trip: share of the energy bought that comes back to the grid, split as the square
    root on charge and on discharge. degradation_eur_per_mwh: wear per MWh delivered to the
    grid. cycles_per_day: cap of equivalent full cycles, counted on the battery side.
    sales_tax: share of the revenue of sales at a positive price paid as tax (D-006); a
    sale at a negative price pays no tax and gets no refund.
    """

    power_mw: float = 1.0  # D-008
    energy_mwh: float = 2.0  # D-008
    round_trip: float = 0.88  # D-009
    degradation_eur_per_mwh: float = 15.0  # D-009
    cycles_per_day: float = 2.0  # D-011
    sales_tax: float = 0.0  # D-006: 0.07 in the tax scenario

    def __post_init__(self) -> None:
        checks = {
            "power_mw must be above 0": self.power_mw > 0,
            "energy_mwh must be above 0": self.energy_mwh > 0,
            "round_trip must be above 0 and at most 1": 0 < self.round_trip <= 1,
            "degradation_eur_per_mwh must be 0 or more": self.degradation_eur_per_mwh >= 0,
            "cycles_per_day must be above 0": self.cycles_per_day > 0,
            "sales_tax must be 0 or more and below 1": 0 <= self.sales_tax < 1,
        }
        values = (
            self.power_mw,
            self.energy_mwh,
            self.round_trip,
            self.degradation_eur_per_mwh,
            self.cycles_per_day,
            self.sales_tax,
        )
        if not all(math.isfinite(v) for v in values):
            raise ValueError("battery parameters must be finite numbers")
        for message, ok in checks.items():
            if not ok:
                raise ValueError(message)

    @property
    def eta(self) -> float:
        """One-way efficiency, on charge and on discharge."""
        return math.sqrt(self.round_trip)

    @property
    def max_discharge_mwh(self) -> float:
        """Energy that may leave the battery in a day (battery side): the cycle cap."""
        return self.cycles_per_day * self.energy_mwh


REFERENCE = Battery()  # step 0.3: 1 MW, 2 MWh, 88 %, 15 EUR/MWh, 2 cycles
FOUR_HOURS = replace(REFERENCE, energy_mwh=4.0)  # D-008's scenario
TAXED = replace(REFERENCE, sales_tax=0.07)  # D-006's scenario (IVPEE on sales)
