"""T-80: every feature in the code is documented in docs/features.md with its group, the
plans that have it, its formula and the time it is known from (D-032), and every
documented feature exists in the code, in the same order."""

from pathlib import Path

from electricity_battery.features.catalogue import FEATURES

DOC = Path(__file__).resolve().parents[2] / "docs" / "features.md"


def documented_features() -> list[list[str]]:
    rows = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("| `"):
            rows.append([cell.strip() for cell in line.strip().strip("|").split(" | ")])
    return rows


# T-80
def test_t80_every_feature_is_documented_as_in_the_code_and_back() -> None:
    documented = documented_features()
    assert [row[0].strip("`") for row in documented] == [f.name for f in FEATURES]
    for row, feature in zip(documented, FEATURES, strict=True):
        _name, group, plans, formula, known = row
        assert group == feature.group, feature.name
        assert plans == ", ".join(feature.plans), feature.name
        assert formula == feature.formula, feature.name
        assert known == feature.known, feature.name
        assert formula, f"{feature.name} needs a formula"
        assert known, f"{feature.name} needs a knowledge time"
