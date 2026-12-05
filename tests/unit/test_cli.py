"""T-25 (local part): the default command prints the package version.
The image part is in tests/integration/test_image.py."""

import pytest

import electricity_battery
from electricity_battery.cli import main


# T-25
def test_default_command_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert main(["version"]) == 0

    assert capsys.readouterr().out.split() == [electricity_battery.__version__] * 2
