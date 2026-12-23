"""What the repository may hold: no raw data (T-14) and no secrets file (T-22)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# REE and OMIE terms of use do not allow redistributing their raw data (docs/data_audit.md).
RAW_DATA = re.compile(
    r"(^|/)data/"  # the local data folder
    r"|(^|/)marginalpdbc_\d{8}\.\d+$"  # OMIE daily price files
    r"|\.(csv|parquet|feather|json|jsonl|xlsx|xls|zip|gz|bz2|xz|7z)$",  # data formats
    flags=re.IGNORECASE,
)
# Files in a data format that hold no source data, each with its reason (approved by Juan).
ALLOWED: dict[str, str] = {
    # 22 Dec 2026, step 5.2 (D-080, T-276): euros per day and strategy of the test year,
    # derived and rounded to the cent; no price and nothing of REE or OMIE.
    "src/electricity_battery/public/test_year.json": "euros of the test year, no prices",
    # 23 Dec 2026, step 7.2 (D-100, T-344): the text of a policy that AWS reads.
    "infra/fence/policy.json": "the closed list of AWS services, no data",
}


def tracked_files(*, include_untracked: bool = True) -> list[str]:
    """Files in git; by default also new files not yet added (and not ignored)."""
    extra = ["--others", "--exclude-standard"] if include_untracked else []
    result = subprocess.run(
        ["git", "ls-files", "--cached", *extra],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.splitlines()


def raw_data_files(paths: list[str]) -> list[str]:
    return sorted(p for p in paths if RAW_DATA.search(p) and p not in ALLOWED)


def filled_variables(env_example: str) -> list[str]:
    """Names of the variables of an env file that carry a value."""
    filled = []
    for line in env_example.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, _, value = stripped.partition("=")
        if value.strip():
            filled.append(name.strip())
    return filled


def is_ignored(path: str) -> bool:
    result = subprocess.run(["git", "check-ignore", "--quiet", path], cwd=ROOT, check=False)
    return result.returncode == 0


# T-14
def test_no_raw_data_file_is_in_the_repository() -> None:
    assert raw_data_files(tracked_files()) == []


def test_raw_data_files_are_recognised() -> None:
    paths = [
        "analysis/f0/c02_results.txt",
        "src/electricity_battery/__init__.py",
        "marginalpdbc_20260101.1",
        "analysis/omie/marginalpdbc_20181231.2",
        "data/raw/esios_600.json",
        "notes/prices.CSV",
    ]

    assert raw_data_files(paths) == [
        "analysis/omie/marginalpdbc_20181231.2",
        "data/raw/esios_600.json",
        "marginalpdbc_20260101.1",
        "notes/prices.CSV",
    ]


# T-22
def test_secrets_files_stay_out_of_git() -> None:
    assert is_ignored(".env")
    assert is_ignored(".env.local")
    assert not is_ignored(".env.example")
    assert ".env.example" in tracked_files(include_untracked=False)
    assert filled_variables((ROOT / ".env.example").read_text()) == []


def test_a_value_in_the_env_example_is_detected() -> None:
    sample = "# a comment\nESIOS_API_TOKEN=\nENTSOE_API_TOKEN = abc123\n\n"

    assert filled_variables(sample) == ["ENTSOE_API_TOKEN"]
