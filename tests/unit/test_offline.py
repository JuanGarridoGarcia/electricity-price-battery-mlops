"""T-55: unit tests cannot use the network (the markers and make targets: tests/repo)."""

import urllib.request

import pytest

from tests.unit.conftest import NetworkUsedError


# T-55
def test_unit_tests_cannot_reach_the_network() -> None:
    with pytest.raises(NetworkUsedError, match="must not use the network"):
        urllib.request.urlopen("https://www.omie.es/", timeout=5)
