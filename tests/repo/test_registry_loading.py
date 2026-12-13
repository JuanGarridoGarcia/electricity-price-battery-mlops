"""T-178: nothing in the package picks a model as "the latest" or by a stage, and only the
registry's store loads a stored forecaster: the code names a version by its alias or its
number (D-061). A made-up bad sample shows the scan catches each way."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "electricity_battery"
STORE = PACKAGE / "registry" / "store.py"

# Ways to pick a model that are banned everywhere, the store included.
BANNED = {
    "latest version": re.compile(r"get_latest_versions|@latest\b|models:/[^\"'\s]*/latest"),
    "stage": re.compile(r"transition_model_version_stage|models:/[^\"'\s]*/(Production|Staging)"),
}
# Ways to load a stored model that only the store may use.
STORE_ONLY = {
    "load_model": re.compile(r"\bload_model\("),
    "models URI": re.compile(r"models:/"),
    "stored pickle": re.compile(r"forecaster\.pkl|\bPICKLE\b"),
    "artifact download": re.compile(r"download_artifacts"),
}


def problems(text: str, *, in_store: bool) -> list[str]:
    found = [name for name, pattern in BANNED.items() if pattern.search(text)]
    if not in_store:
        found += [name for name, pattern in STORE_ONLY.items() if pattern.search(text)]
    return found


# T-178
def test_t178_no_code_loads_the_latest_model_or_one_outside_the_store() -> None:
    found = {
        str(path.relative_to(PACKAGE)): problems(text, in_store=path == STORE)
        for path in sorted(PACKAGE.rglob("*.py"))
        if (text := path.read_text(encoding="utf-8"))
    }
    assert {path: names for path, names in found.items() if names} == {}


# T-178
def test_t178_the_scan_catches_each_banned_way() -> None:
    bad = {
        "latest version": 'client.get_latest_versions("price-forecast-official")',
        "stage": 'mlflow.pyfunc.load_model("models:/price-forecast-official/Production")',
        "load_model": "model = mlflow.pyfunc.load_model(uri)",
        "models URI": 'uri = f"models:/{name}@champion"',
        "stored pickle": 'pickle.load(open("forecaster.pkl", "rb"))',
        "artifact download": "download_artifacts(artifact_uri=uri)",
    }
    for name, sample in bad.items():
        assert name in problems(sample, in_store=False), name
    assert problems(bad["latest version"], in_store=True) == ["latest version"]
    assert problems(bad["load_model"], in_store=True) == []
    assert problems("compare.latest_run(root, recipe, plan, period)", in_store=False) == []
