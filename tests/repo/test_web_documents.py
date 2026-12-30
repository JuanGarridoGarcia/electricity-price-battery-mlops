"""T-368: the figures written by hand in the public site are those of the documents (D-103)."""

import re
from pathlib import Path

import pytest

from electricity_battery.public import facts, pages
from electricity_battery.public import test_year as years
from tests.unit.test_site import make_site
from tests.unit.test_web_pages import read, words

DOCS = Path(__file__).resolve().parents[2] / "docs"


def table_row(name: str, first: str, section: str = "") -> list[str]:
    """The cells of the first row of a document that starts with `first`."""
    text = (DOCS / name).read_text()
    text = text[text.index(section) :]
    line = next(row for row in text.splitlines() if row.startswith(f"| {first} |"))
    return [cell.strip() for cell in line.strip("|").split("|")]


# T-368
def test_t368_the_fixed_numbers_are_those_of_the_documents(tmp_path: Path) -> None:
    # The models on the test year: docs/promotion.md, section 3.
    for recipe, model in {
        "naive": facts.NAIVE,
        "mean7": facts.MEAN7,
        "lear_ensemble": facts.LEAR,
        "lightgbm_from_2023": facts.LIGHTGBM,
        "mlp_lear_inputs_from_2019": facts.NETWORK,
        "combination_with_mlp": facts.SYSTEM,
    }.items():
        row = table_row("promotion.md", f"`{recipe}`", "## 3.")
        assert (float(row[1]), float(row[3]), float(row[5])) == (
            model.euros, model.error, model.worst,
        ), recipe  # fmt: skip
        if model.held is not None:
            held = table_row("promotion.md", f"`{recipe}`", "| Forecast | Held by its 80 % range")
            assert held[1] == f"{model.held} %", recipe
    lead = table_row("promotion.md", "`mean7`", "<!-- final paired official -->")
    assert lead[2] == f"[{facts.LEAD_FROM}; {facts.LEAD_TO}]"
    summary = years.summary(years.load())
    assert summary["gain_over_mean7"] * 365 == pytest.approx(facts.LEAD_A_YEAR, abs=50)
    # Against someone who guessed the best simple rule every day.
    year = pages.test_year(years.load())
    said = (
        f"{year['euros_per_day'][years.CHAMPION]:.2f} against "
        f"{year['best_rule_each_day']:.2f} EUR a day"
    )
    assert said in (DOCS / "promotion.md").read_text()
    # What each kind of data is worth.
    backtest = (DOCS / "backtest.md").read_text()
    section = backtest[backtest.index("Permutation importance (step 3.6)") :]
    assert f"{facts.USUAL_ERROR}" in section
    for value in facts.WITHOUT.values():
        assert re.search(rf"(?<![\d.]){value:.2f}(?!\d)", section), value
    # The warning on two years of history.
    watch = (DOCS / "monitoring.md").read_text()
    assert f"the model's warning started {facts.WARNINGS_IN_TWO_YEARS} times" in watch
    assert f'"tomorrow like today" was seen in {facts.WARNING_DAYS} days' in watch
    # The example of the battery: worked out here by hand from docs/battery.md, 1 MW, 2 MWh,
    # 88 % kept over the two ways and 15 € of its life for each MWh sold.
    folder, _ = make_site(tmp_path)
    how = words(read(folder, "how-it-works.html"))
    kept = 0.88**0.5
    bought, sold = 2 / kept, 2 * kept
    earned = sold * 100 - sold * 15 - bought * 10
    for said in (
        f"It buys {bought:.2f} MWh at 10 €",
        f"12% lost That energy leaks on the way in and out: {sold:.2f} MWh are left to sell",
        f"-{bought * 10:.1f} €",
        f"-{sold * 15:.1f} €",
        f"+{sold * 100:.1f} €",
        f"{earned:.2f} € earned",
        f"it must sell above {10 / 0.88 + 15:.1f} €",
    ):
        assert said in how, said
    game = words(read(folder, "beat-the-model.html"))
    assert f"What you buy at 40 € has to be sold above {40 / 0.88 + 15:.0f} €" in game
    # And the pages show those of the documents, with the decimals they have there.
    for model in (facts.LEAR, facts.LIGHTGBM, facts.NETWORK, facts.SYSTEM):
        for text in (
            f"{model.error:.2f}",
            f"{model.euros:.2f}",
            f"{model.worst:.2f}",
            f"{model.held}%",
        ):
            assert text in how, text
