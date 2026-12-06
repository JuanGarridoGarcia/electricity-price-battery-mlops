"""T-55 (network part): one real download from each source, read by its reader. Catches a
change of format at the source. Not run in the CI; run with `make test-network`.

Nothing downloaded here is written to the repository: it stays in memory (T-14).
"""

import os
from datetime import datetime, timedelta

import pytest

from electricity_battery.ingest.pipeline import ESIOS_PRICE
from electricity_battery.ingest.readers import (
    keep_spain,
    read_esios,
    read_mibgas_csv,
    read_mibgas_excel,
    read_omie,
    read_omie_zip,
)
from electricity_battery.ingest.sources import EsiosClient, MibgasClient, OmieClient, UrllibHttp
from electricity_battery.ingest.timeutil import MADRID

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
