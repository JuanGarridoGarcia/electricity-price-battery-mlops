"""T-380: the picture of the day of the README as GitHub shows it, in a real browser (D-104)."""

from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser

from electricity_battery.public import today
from tests.browser.test_web import browser  # noqa: F401 (the fixture)
from tests.unit import site_samples as ss
from tests.unit.test_site import make_site
from tests.unit.test_today import edge_cases

pytestmark = pytest.mark.browser

# Every text inside the picture, with a margin, and none on top of another one.
CROWDED = """() => {
  const [wide, high] = ["width", "height"].map(k => +document.documentElement.getAttribute(k));
  const boxes = [...document.querySelectorAll("text")].map(e => ({
    words: e.textContent, box: e.getBBox() }));
  const found = [];
  for (const [i, { words, box }] of boxes.entries()) {
    if (box.x < 8 || box.y < 8 || box.x + box.width > wide - 8 || box.y + box.height > high - 8)
      found.push(`${words} leaves the picture`);
    for (const { words: other, box: b } of boxes.slice(i + 1)) {
      const across = Math.min(box.x + box.width, b.x + b.width) - Math.max(box.x, b.x);
      const down = Math.min(box.y + box.height, b.y + b.height) - Math.max(box.y, b.y);
      if (across > 0 && down > 6) found.push(`${words} is over ${other}`);
    }
  }
  return found;
}"""
LETTERS = """async () => {
  await document.fonts.ready;
  return [...document.fonts].map(f => `${f.family.replaceAll('"', "")} ${f.status}`).sort();
}"""


# T-380
def test_t380_no_word_leaves_the_picture_nor_covers_another(
    tmp_path: Path,
    browser: Browser,  # noqa: F811
) -> None:
    _, site = make_site(tmp_path, ss.Layout(days=9, evaluated=8))
    cases = {"a usual week": site, **edge_cases(site)}
    cases["none paid yet"] = make_site(tmp_path / "first", ss.Layout(days=1, evaluated=0))[1]
    for case, made in cases.items():
        for name, svg in today.pictures(made).items():
            page = browser.new_page()
            file = tmp_path / Path(name).name
            file.write_text(svg)
            page.goto(file.as_uri())
            # The handwriting is only in the marks of a day that trades.
            used = [f for f in sorted(today.FONTS) if f != "Caveat" or 'class="h' in svg]
            loaded = [f for f in page.evaluate(LETTERS) if f.endswith(" loaded")]
            assert loaded == [f"{f} loaded" for f in used], (case, name)
            assert page.evaluate(CROWDED) == [], (case, name)
            page.close()
    # The rule can fail.
    page = browser.new_page()
    file = tmp_path / "bad.svg"
    lines = "".join(f'<text x="{x}" y="50">some words</text>' for x in (20, 40, 190))
    file.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">{lines}</svg>'
    )
    page.goto(file.as_uri())
    assert page.evaluate(CROWDED) == [
        "some words is over some words",
        "some words leaves the picture",
    ]


# T-380
@pytest.mark.parametrize(("width", "shape"), [(896, today.COMPUTER), (390, today.PHONE)])
def test_t380_it_loads_as_an_image_and_asks_for_nothing(
    tmp_path: Path,
    browser: Browser,  # noqa: F811
    width: int,
    shape: Any,
) -> None:
    """GitHub shows it with <img>, where a file may load nothing else, and by the width."""
    folder, _ = make_site(tmp_path)
    computer, phone = ((folder / name).as_uri() for name in today.FILES)
    html = tmp_path / "readme.html"
    html.write_text(
        '<meta name="viewport" content="width=device-width"><picture><source '
        f'media="(max-width: 600px)" srcset="{phone}"><img src="{computer}" '
        'style="max-width:100%"></picture>'
    )
    context = browser.new_context(viewport={"width": width, "height": 800})
    page = context.new_page()
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(html.as_uri(), wait_until="load")
    size = page.evaluate("[document.images[0].naturalWidth, document.images[0].naturalHeight]")
    assert size == [shape.width, shape.height]
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    fetched = [url for url in asked if not url.startswith("data:")]
    assert fetched == [html.as_uri(), phone if width == 390 else computer]
    context.close()
