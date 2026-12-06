"""Unit tests never use the network (test T-55): any attempt to open a connection fails.
Tests that need the network live in tests/network and run with `make test-network`."""

import socket
from typing import Any

import pytest


class NetworkUsedError(RuntimeError):
    """A unit test tried to use the network."""


def _refuse(*args: Any, **kwargs: Any) -> Any:
    raise NetworkUsedError("unit tests must not use the network; mark the test `network`")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)
    monkeypatch.setattr(socket, "getaddrinfo", _refuse)
