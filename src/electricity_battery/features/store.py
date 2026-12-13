"""The stored feature table: written with the data version of the clean table it came from
(D-034), so a model can record exactly which data it was trained on."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl

from electricity_battery.clean.table import VERSION_KEY, read_clean
from electricity_battery.features.build import features, recent_prices

__all__ = ["FeatureBuild", "build_features", "features_path", "recent_prices"]
from electricity_battery.ingest.tables import RawStore


@dataclass(frozen=True)
class FeatureBuild:
    table: pl.DataFrame
    version: str
    path: Path


def features_path(store: RawStore) -> Path:
    return store.data_dir / "features" / "features.parquet"


def build_features(store: RawStore, first: date, last: date) -> FeatureBuild:
    """Features of decision days `first` to `last`, both plans, from the stored clean
    table; written to `data/features/features.parquet`."""
    clean = read_clean(store)
    table = features(clean.table, first, last)
    path = features_path(store)
    with store.lock():
        RawStore.write_safely(table, path, metadata={VERSION_KEY: clean.version})
    return FeatureBuild(table, clean.version, path)
