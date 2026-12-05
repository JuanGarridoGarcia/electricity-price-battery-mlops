"""Forecast the Spanish day-ahead electricity price and decide with a battery."""

from importlib.metadata import version

# Single source of truth for the version is pyproject.toml (test T-16).
__version__: str = version("electricity-battery")

__all__ = ["__version__"]
