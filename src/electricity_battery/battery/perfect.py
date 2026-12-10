"""The most a battery could earn in a day: its plan chosen with the actual prices
(perfect foresight, D-037). It is the 100 % that any forecast is measured against.

Since step 4.1 it is the daily optimiser (`optimiser.optimise`, D-062) given the actual
prices: one formulation of the problem for perfect foresight and for forecasts.
"""

import numpy as np

from electricity_battery.battery.model import REFERENCE, Battery
from electricity_battery.battery.optimiser import Plan, daily_maximum, optimise, settle

# The reference battery's figures under the names step 2.5 used (T-87, T-88).
POWER = REFERENCE.power_mw
ENERGY = REFERENCE.energy_mwh
ROUND_TRIP = REFERENCE.round_trip
ETA = REFERENCE.eta
DEGRADATION = REFERENCE.degradation_eur_per_mwh
CYCLES = REFERENCE.cycles_per_day

__all__ = [
    "CYCLES",
    "DEGRADATION",
    "ENERGY",
    "ETA",
    "POWER",
    "ROUND_TRIP",
    "Plan",
    "daily_maximum",
    "perfect_foresight",
    "settle",
]


def perfect_foresight(
    prices: np.ndarray | list[float], dt: float, battery: Battery = REFERENCE
) -> Plan:
    """The best plan of one day with its actual `prices`, each period `dt` hours long
    (0.25 from 1 October 2025, 1.0 before)."""
    return optimise(prices, dt, battery)
