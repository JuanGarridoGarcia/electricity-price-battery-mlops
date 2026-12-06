"""T-62: every validation rule in the code is documented with its level, threshold and
reason in docs/data_validation.md, and every documented rule exists in the code."""

from pathlib import Path

from electricity_battery.quality.rules import RULES

DOC = Path(__file__).resolve().parents[2] / "docs" / "data_validation.md"


def documented_rules() -> dict[str, list[str]]:
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("| R-"):
            cells = [cell.strip() for cell in line.strip("|").split(" | ")]
            rows[cells[0]] = cells[1:]
    return rows


# T-62
def test_every_rule_is_documented_as_in_the_code_and_back() -> None:
    documented = documented_rules()
    assert list(documented) == [rule.id for rule in RULES]
    for rule in RULES:
        title, level, applies_to, threshold, why = documented[rule.id]
        assert level.lower() == rule.level.value, rule.id
        assert (title, applies_to, threshold, why) == (
            rule.title,
            rule.applies_to,
            rule.threshold,
            rule.why,
        ), rule.id
        assert threshold, f"{rule.id} needs a threshold"
        assert why, f"{rule.id} needs a reason"
