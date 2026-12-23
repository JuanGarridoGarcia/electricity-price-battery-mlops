"""Which sources the models need (D-092): a failed download only matters at once if a model in
production, or the euros of the battery, are made with that source.

It is taken from the champion's own inputs, never from a list kept by hand: the day a French
input joins the model, a failure of ENTSO-E warns at once (test T-319). When in doubt, a
source counts as needed.
"""

from collections.abc import Iterable

from electricity_battery.features.catalogue import FEATURES
from electricity_battery.ingest.pipeline import SOURCES
from electricity_battery.registry.forecaster import IDENTITY

# The sources behind each group of features (`features/catalogue.py`).
GROUP_SOURCES: dict[str, tuple[str, ...]] = {
    "calendar": (),
    "regime": (),
    "prices_es": ("omie", "esios"),
    "ree_forecasts": ("esios",),
    "gas": ("mibgas",),
    "portugal": ("omie",),
    "france": ("entsoe", "omie"),  # off in the base models (D-097)
}
ALWAYS = frozenset({"omie"})  # the prices that pay the battery, whatever the model reads
GROUPS = {f.name: f.group for f in FEATURES}


def sources_of(inputs: Iterable[str]) -> frozenset[str]:
    """The sources behind the inputs of a model; all of them if one is of an unknown origin."""
    found = set(ALWAYS)
    for name in inputs:
        if name in IDENTITY:
            continue
        group = GROUP_SOURCES.get(GROUPS.get(name, ""))
        if group is None:
            return frozenset(SOURCES)
        found.update(group)
    return frozenset(found)
