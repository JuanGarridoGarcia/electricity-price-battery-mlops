"""T-55 (network part): one real download from each source, read by its reader, and T-268:
a whole real day of every French series from ENTSO-E. Catches a change of format at the
source. Not run in the CI; run with `make test-network`.

Nothing downloaded here is written to the repository: it stays in memory (T-14).
"""

import gzip
import os
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from electricity_battery.ingest import entsoe, pipeline
from electricity_battery.ingest.pipeline import ESIOS_PRICE
from electricity_battery.ingest.readers import (
    keep_spain,
    read_esios,
    read_mibgas_csv,
    read_mibgas_excel,
    read_omie,
    read_omie_zip,
)
from electricity_battery.ingest.sources import (
    EntsoeClient,
    EsiosClient,
    MibgasClient,
    OmieClient,
    UrllibHttp,
)
from electricity_battery.ingest.tables import ENTSOE_VALUES, RawStore
from electricity_battery.ingest.timeutil import MADRID, day_end_utc, day_start_utc
from electricity_battery.quality.views import Data

pytestmark = pytest.mark.network
TWO_DAYS_AGO = datetime.now(MADRID).date() - timedelta(days=2)


# T-55
def test_live_omie_day_and_yearly_archive() -> None:
    client = OmieClient(UrllibHttp())
    (day, *_) = client.day(TWO_DAYS_AGO)
    assert read_omie(day.body, day.request_key).height in (92, 96, 100)

    archive = client.year_archive(2018)
    assert archive is not None
    assert read_omie_zip(archive.body, archive.request_key)["delivery_day"].n_unique() == 365


@pytest.mark.skipif(not os.environ.get("ESIOS_API_TOKEN"), reason="ESIOS_API_TOKEN is not set")
def test_live_esios_price_and_forecast() -> None:
    client = EsiosClient(UrllibHttp(), os.environ["ESIOS_API_TOKEN"])
    price = client.indicator(ESIOS_PRICE, TWO_DAYS_AGO, TWO_DAYS_AGO, geo_id=3)
    assert keep_spain(read_esios(price.body, price.request_key), "600").height in (92, 96, 100)
    forecast = client.indicator(1775, TWO_DAYS_AGO, TWO_DAYS_AGO)
    assert read_esios(forecast.body, forecast.request_key).height in (23, 24, 25)


def test_live_mibgas_csv_and_excel() -> None:
    client = MibgasClient(UrllibHttp())
    csv = client.year(TWO_DAYS_AGO.year, closed=False)
    assert read_mibgas_csv(csv.body, csv.request_key).height > 0
    excel = client.year(2019, closed=True)
    assert read_mibgas_excel(excel.body, excel.request_key).height >= 360


def _every_file_text(folder: Path) -> str:
    texts = []
    for path in folder.rglob("*"):
        if path.is_file():
            body = path.read_bytes()
            texts.append(
                (gzip.decompress(body) if path.suffix == ".gz" else body).decode("latin-1")
            )
    return "\n".join(texts)


# T-268
@pytest.mark.skipif(not os.environ.get("ENTSOE_API_TOKEN"), reason="ENTSOE_API_TOKEN is not set")
def test_t268_live_entsoe_every_french_series_covers_a_whole_day(tmp_path: Path) -> None:
    token = os.environ["ENTSOE_API_TOKEN"]
    store = RawStore(tmp_path / "data")
    clients = pipeline.Clients(entsoe=EntsoeClient(UrllibHttp(timeout_s=300.0), token))
    report = pipeline.load(store, clients, TWO_DAYS_AGO, TWO_DAYS_AGO, ("entsoe",))
    assert report.ok, report
    empty = pl.DataFrame()
    view = Data(empty, empty, empty, store.read(ENTSOE_VALUES)).entsoe
    minutes = (day_end_utc(TWO_DAYS_AGO) - day_start_utc(TWO_DAYS_AGO)).total_seconds() / 60
    for series in entsoe.SERIES:
        rows = view.filter(pl.col("name") == series.name)
        assert rows.height > 0, series.name
        assert rows["resolution_min"].n_unique() == 1, series.name
        assert rows.height == minutes / rows["resolution_min"][0], series.name
    assert token not in _every_file_text(tmp_path)
