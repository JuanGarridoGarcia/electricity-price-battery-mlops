"""The numbers of the site that no run changes, with the document each comes from (D-103).

They describe the test year and the choice of the model, both finished, so they are written
here once and the pages read them. Test T-368 compares each with its document, with the
decimals the page shows. What a run can change is never here: it comes from the saved
results (`content.py`, `watch.py`).
"""

import math
from dataclasses import dataclass, field

from electricity_battery.battery.model import Battery


@dataclass(frozen=True)
class Model:
    """A forecast on the test year, official plan (docs/promotion.md, section 3)."""

    error: float  # €/MWh
    euros: float  # € a day
    worst: float  # €
    held: float | None = None  # % of the real prices inside its 80 % range


LEAR = Model(17.08, 202.93, -55.12, 73.5)
LIGHTGBM = Model(14.52, 198.42, -46.26, 58.0)
NETWORK = Model(16.99, 199.76, -48.99, 76.6)
SYSTEM = Model(15.14, 203.60, -39.90, 78.8)
NAIVE = Model(22.93, 186.41, -69.66)
MEAN7 = Model(26.07, 195.04, -59.18)

# The lead over the best simple rule: its 95 % interval and its size over a year.
LEAD_FROM, LEAD_TO = 5.85, 11.28
LEAD_A_YEAR = 3_100

# What each kind of data is worth: the error when it is scrambled (docs/backtest.md,
# "Permutation importance", the mean of the three models on 8 weeks of validation).
USUAL_ERROR = 12.57
WITHOUT = {
    "past prices": 18.16,
    "wind and solar": 5.07,
    "residual demand": 3.41,
    "demand": 1.75,
    "calendar": 0.27,
    "gas": 0.12,
}

# How the warning of the model behaves on two years of history (docs/monitoring.md): the
# days it takes with a model that only repeats yesterday, and how often it came with none
# broken.
WARNING_DAYS = 8
WARNINGS_IN_TWO_YEARS = 5


@dataclass(frozen=True)
class Charge:
    """One full charge, bought at a price and sold at another (docs/battery.md)."""

    buy: float
    sell: float
    battery: Battery = field(default_factory=Battery)

    @property
    def _side(self) -> float:
        """The share that is left on each way, in or out."""
        return math.sqrt(self.battery.round_trip)

    @property
    def bought(self) -> float:
        return self.battery.energy_mwh / self._side

    @property
    def sold(self) -> float:
        return self.battery.energy_mwh * self._side

    @property
    def paid(self) -> float:
        return self.bought * self.buy

    @property
    def wear(self) -> float:
        return self.sold * self.battery.degradation_eur_per_mwh

    @property
    def income(self) -> float:
        return self.sold * self.sell

    @property
    def earned(self) -> float:
        return self.income - self.wear - self.paid

    @property
    def worth_it_from(self) -> float:
        """The price from which selling what was bought at `buy` is not a loss."""
        return self.buy / self.battery.round_trip + self.battery.degradation_eur_per_mwh


EXAMPLE = Charge(buy=10.0, sell=100.0)
CLUE = Charge(buy=40.0, sell=60.0)  # "What you buy at 40 € has to be sold above 60 €"
