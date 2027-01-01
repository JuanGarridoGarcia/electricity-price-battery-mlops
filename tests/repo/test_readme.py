"""The README (D-104, D-107): T-374 to T-378, T-383, T-384 and T-393.

Almost all of it is made of pictures, so these tests read three things together: README.md,
the alternative text of each picture and the page each picture is drawn from
(docs/images/source/readme_images.py). Its links are T-41 and T-42, in test_docs.py.
"""

import hashlib
import html
import importlib.util
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from electricity_battery.public import facts
from electricity_battery.public import test_year as years
from tests.repo.test_web_documents import table_row

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text()
IMAGES = ROOT / "docs" / "images"
WORKFLOWS = ROOT / ".github" / "workflows"
KIB = 1024


def _generator() -> Any:
    path = IMAGES / "source" / "readme_images.py"
    spec = importlib.util.spec_from_file_location("readme_images", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def generator() -> Any:
    return _generator()


@pytest.fixture(scope="module")
def drawn(generator: Any) -> dict[str, Any]:
    """Each picture before it is drawn, by file."""
    return {picture.file: picture for picture in generator.pictures()}


def words(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def alts(readme: str) -> dict[str, str]:
    """The alternative text of each picture of the repository, by file."""
    found = re.findall(r'<img src="docs/images/([^"]+)"[^>]*? alt="([^"]*)"', readme)
    return {name: html.unescape(alt) for name, alt in found}


def sections(readme: str) -> dict[str, str]:
    """The text of each numbered section, by its anchor."""
    parts = re.split(r'<a id="([^"]+)"></a>', readme)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


# ---------------------------------------------------------------- T-374


def order_problems(readme: str, generator: Any, drawn: dict[str, Any]) -> list[str]:
    found = []
    names = list(sections(readme))
    if names != list(generator.SECTIONS):
        found.append(f"the sections are {names}")
    if len(names) != 9 or names[0] != "author":
        found.append("it does not start with who made it, or there are not nine sections")
    texts = alts(readme)
    for n, name in enumerate(names, 1):
        title = f"{name}.png"
        if not sections(readme)[name].lstrip().startswith("### <picture>") or not texts.get(
            title, ""
        ).startswith(f"{n}. "):
            found.append(f"section {n} does not start with its title")
        if f">{n}</text></svg>" not in drawn[title].body:
            found.append(f"the picture of section {n} has another number")
    # Each button goes to the section it says, with its number.
    links = re.findall(r'<a href="#([^"]+)"><img src="docs/images/button-([\w-]+)\.png"', readme)
    if links != [(name, name) for name in generator.BUTTONS]:
        found.append(f"the buttons lead to {links}")
    for name, said in generator.BUTTONS.items():
        if words(drawn[f"button-{name}.png"].body) != f"{names.index(name) + 1} {said}":
            found.append(f"the button of {name} has another number")
    return found


# T-374
def test_t374_the_readme_keeps_its_order_and_its_buttons_lead_where_they_say(
    generator: Any, drawn: dict[str, Any]
) -> None:
    assert order_problems(README, generator, drawn) == []
    assert "I made the decisions" in alts(README)["author.png"]
    assert "Juan Garrido García" in alts(README)["author.png"]
    # The rule can fail: two sections the other way round, and a button that leads elsewhere.
    turned = README.replace('id="today"', 'id="x"').replace('id="day"', 'id="today"')
    turned = turned.replace('id="x"', 'id="day"').replace('href="#try"', 'href="#more"')
    problems = " ".join(order_problems(turned, generator, drawn))
    assert "the sections are" in problems
    assert "section 2 does not start with its title" in problems
    assert "the buttons lead to" in problems


# ---------------------------------------------------------------- T-375


def headline(picture: Any) -> str:
    """The largest words of a picture: what its alternative text has to say."""
    for tag in ("h1", "h2", "strong"):
        if found := re.search(rf"<{tag}\b.*?</{tag}>", picture.body, re.DOTALL):
            return words(found[0])
    return words(re.sub(r"<b>\d</b>", "", picture.body))


# T-375
def test_t375_every_picture_exists_is_light_and_says_what_it_shows(drawn: dict[str, Any]) -> None:
    used = set(re.findall(r'"docs/images/([^"]+)"', README))
    kept = {path.name for path in IMAGES.glob("*.png")}
    assert used == kept == set(drawn)
    texts = alts(README)
    for name, picture in drawn.items():
        if name.endswith("-phone.png"):
            continue
        assert headline(picture).lower() in texts[name].lower(), name
        # The ones as wide as the page have a narrow version for a phone.
        phone = name.replace(".png", "-phone.png")
        assert (picture.width == 880) == (phone in kept), name
        if phone in kept:
            assert (
                f'<source media="(max-width: 600px)" srcset="docs/images/{phone}">'
                f'<img src="docs/images/{name}"' in README
            ), name
    sizes = {path.name: path.stat().st_size for path in IMAGES.glob("*.png")}
    assert {name for name, size in sizes.items() if size > 200 * KIB} == set()
    assert sum(sizes.values()) < 3 * KIB**2
    # No picture without words, not even the badges and the picture of the day.
    assert not re.search(r"<img (?![^>]*\balt=\"[^\"]{2,}\")", README)


# ---------------------------------------------------------------- T-376


def stale(written: dict[str, list[str]], digests: dict[str, str], folder: Path) -> list[str]:
    """The pictures that are not the ones the generator draws today."""
    found = [name for name in digests if written.get(name, [""])[0] != digests[name]]
    for name, (_, kept) in written.items():
        data = (folder / name).read_bytes() if (folder / name).exists() else b""
        if name not in digests or hashlib.sha256(data).hexdigest()[:16] != kept:
            found.append(name)
    return sorted(set(found))


# T-376
def test_t376_the_pictures_are_the_ones_their_source_draws(
    generator: Any, drawn: dict[str, Any], tmp_path: Path
) -> None:
    lines = (IMAGES / generator.SOURCES).read_text().splitlines()
    written = {line.split()[0]: line.split()[1:] for line in lines}
    digests = generator.digests(list(drawn.values()))
    assert stale(written, digests, IMAGES) == [], "run `make readme-images`"
    # It finds a source that changed, a picture changed by hand and one that is gone.
    other = {**digests, "cover.png": "0" * 16}
    assert stale(written, other, IMAGES) == ["cover.png"]
    assert stale(written, digests, tmp_path) == sorted(digests)


# ---------------------------------------------------------------- T-377

NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def document_numbers() -> set[str]:
    """The figures of section 5 as docs/promotion.md and the site have them."""
    allowed = {"5", "80", "95", "1", "2", "7", "2025", "2026"}  # section, ranges, battery, dates
    section = "## 3."
    system = float(table_row("promotion.md", "`combination_with_mlp`", section)[1])
    for name in ("perfect_foresight", "fixed_rule", "naive", "mean7", "lightgbm_from_2023",
                 "combination_with_mlp"):  # fmt: skip
        row = table_row("promotion.md", f"`{name}`", section)
        allowed |= {row[1], row[3], f"{float(row[2].rstrip(' %')):.0f}"}
    lead = table_row("promotion.md", "`mean7`", "<!-- final paired official -->")
    allowed |= {lead[1], *lead[2].strip("[]").split("; ")}
    single = float(table_row("promotion.md", "`lightgbm_from_2023`", section)[1])
    allowed |= {f"{system - single:.2f}", f"{facts.LEAD_A_YEAR:,}"}
    return allowed


# T-377
def test_t377_the_figures_of_the_readme_are_those_of_the_documents(drawn: dict[str, Any]) -> None:
    allowed = document_numbers()
    texts = alts(README)
    seen: set[str] = set()
    for name in ("result.png", "models.png", "result-phone.png", "models-phone.png"):
        shown = re.sub(r"<svg class=\"number\".*?</svg>", " ", drawn[name].body, flags=re.DOTALL)
        numbers = set(NUMBER.findall(words(shown).replace("\u2212", "-")))
        assert numbers - allowed == set(), name
        seen |= numbers
        if name in texts:
            assert set(NUMBER.findall(texts[name])) - allowed == set(), name
    # The ones that matter are there, seen and heard.
    for value in ("216.59", "203.60", "195.04", "188.35", "94", "8.56", "5.85", "11.28"):
        assert value in seen, value
        assert value in texts["result.png"], value
    for value in ("14.52", "15.14", "5.18"):
        assert value in texts["models.png"], value
    # The folded table, model by model.
    for first, recipe in {
        "Linear model (LEAR)": "lear_ensemble",
        "Decision trees (LightGBM)": "lightgbm_from_2023",
        "Neural network (PyTorch)": "mlp_lear_inputs_from_2019",
        "**Their mean, the one it uses**": "combination_with_mlp",
    }.items():
        line = next(row for row in README.splitlines() if row.startswith(f"| {first} |"))
        cells = [c.strip().strip("*") for c in line.strip("|").split("|")]
        row = table_row("promotion.md", f"`{recipe}`", "## 3.")
        held = table_row("promotion.md", f"`{recipe}`", "| Forecast | Held by its 80 % range")
        assert cells[1:] == [
            row[3], f"{row[1]} €", f"{row[5]} €", held[1].replace(" ", ""),
        ], first  # fmt: skip
    # The day's hours and the number of prices are said the same way everywhere.
    assert years.summary(years.load())["gain_over_mean7"] == pytest.approx(8.56, abs=0.005)


# ---------------------------------------------------------------- T-378

COUNTS = re.compile(
    r"\b(\d[\d,.]*\+?|hundreds?|thousands?|dozens?)( \w+){0,2} (tests?|decisions?|errors?)\b", re.I
)
SPANISH = re.compile(
    r"\b(el|los|las|una|que|por|para|con|del|precio|precios|bater[ií]a|datos|cada|d[ií]a|hoy)\b",
    re.I,
)


def rule_problems(text: str) -> list[str]:
    found = [f"a count: {m[0]}" for m in COUNTS.finditer(text)]
    found += [f"not in English: {m[0]}" for m in SPANISH.finditer(text)]
    if "\u2014" in text:
        found.append("a long dash")
    return found


# T-378
def test_t378_the_readme_keeps_my_rules(drawn: dict[str, Any]) -> None:
    said = [words(picture.body) for picture in drawn.values()] + list(alts(README).values())
    text = words(re.sub(r"```.*?```", "", README, flags=re.DOTALL))
    assert rule_problems("\n".join([*said, text])) == []
    for limits in (words(drawn["limits.png"].body), alts(README)["limits.png"]):
        assert "What it does not prove" in limits
        assert "the battery is simulated" in limits
        assert "from chance" in limits
    assert "I orchestrated the AI agents that wrote the code" in alts(README)["author.png"]
    # The rules can fail.
    assert rule_problems("guarded by 1,063 tests and 104 design decisions") == [
        "a count: 1,063 tests",
        "a count: 104 design decisions",
    ]
    assert rule_problems("el precio \u2014") == [
        "not in English: el", "not in English: precio", "a long dash",
    ]  # fmt: skip


# ---------------------------------------------------------------- T-383

ACTIONS = "https://github.com/JuanGarridoGarcia/electricity-price-battery-mlops/actions/workflows"
BADGE = re.compile(r'<a href="([^"]+)"><img src="([^"]+/badge\.svg[^"]*)" alt="([^"]+)"></a>')


def badge_problems(readme: str, workflows: dict[str, dict[Any, Any]]) -> list[str]:
    found = []
    for link, picture, name in BADGE.findall(readme):
        file = link.rpartition("/")[2]
        if link != f"{ACTIONS}/{file}" or picture != f"{link}/badge.svg?branch=main":
            found.append(f"{name} does not lead to its own runs on main")
        workflow = workflows.get(file, {})
        if workflow.get("name") != name:
            found.append(f"{name} is not the name of {file}")
        # Without a run on main GitHub shows "no status": by a merge, a clock or another run.
        on = workflow.get(True, {})
        pushed = (on.get("push") or {}).get("branches") == ["main"]
        if not pushed and not {"schedule", "workflow_run"} & set(on):
            found.append(f"{name} never runs on main")
    return found


# T-383
def test_t383_every_badge_is_true() -> None:
    workflows = {path.name: yaml.safe_load(path.read_text()) for path in WORKFLOWS.glob("*.yml")}
    names = [name for _, _, name in BADGE.findall(README)]
    assert names == ["CI", "CD", "Infrastructure", "Daily flow", "Website", "Security"]
    assert len(names) == README.count("badge.svg")
    assert badge_problems(README, workflows) == []
    # The rule can fail.
    broken = {
        **workflows,
        "cd.yml": {"name": "Delivery", True: {"pull_request": None}},
    }
    assert badge_problems(README.replace("infra.yml/badge", "ci.yml/badge"), broken) == [
        "CD is not the name of cd.yml",
        "CD never runs on main",
        "Infrastructure does not lead to its own runs on main",
    ]


# ---------------------------------------------------------------- T-384


# T-384
def test_t384_the_notebooks_do_not_count_as_a_language() -> None:
    def git(*args: str) -> list[str]:
        done = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
        return done.stdout.splitlines()

    notebooks = git("ls-files", "*.ipynb")
    assert notebooks
    marks = git("check-attr", "linguist-detectable", "--", *notebooks, "src/x.py")
    assert [line.rpartition(": ")[2] for line in marks] == ["false"] * len(notebooks) + [
        "unspecified"
    ]


# ---------------------------------------------------------------- T-393

VIDEO = re.compile(r"https://github\.com/user-attachments/assets/[\w-]+")


def video_problems(readme: str) -> list[str]:
    found = []
    links = VIDEO.findall(readme)
    if len(links) != 1:
        return [f"{len(links)} videos"]
    # GitHub draws a player only for an address alone in its paragraph.
    blocks = [block.strip() for block in readme.split("\n\n")]
    if links[0] not in blocks:
        return ["the address is not alone in its line"]
    place = blocks.index(links[0])
    if 'src="docs/images/video.png"' not in blocks[place - 1]:
        found.append("the video is not under its title")
    above = "\n\n".join(blocks[:place])
    if "docs/images/button-more.png" not in above or '<a id="author"></a>' in above:
        found.append("the video is not between the buttons and section 1")
    return found


# T-393
def test_t393_the_video_is_in_its_place_and_github_can_play_it() -> None:
    assert video_problems(README) == []
    title = alts(README)["video.png"]
    assert title.startswith("Video, with sound. ")
    assert not re.match(r"\d", title)
    # The rule can fail: the address inside a sentence, two videos, and the video further down.
    link = VIDEO.findall(README)[0]
    assert video_problems(README.replace(link, f"Watch it: {link}")) == [
        "the address is not alone in its line"
    ]
    assert video_problems(f"{README}\n\n{link}\n") == ["2 videos"]
    start, end = README.index('### <picture><source media="(max-width: 600px)" srcset="docs/images/'
                              'video-phone.png">'), README.index(link) + len(link)  # fmt: skip
    moved = README[:start] + README[end:].replace(
        '<a id="today"></a>', f'{README[start:end]}\n\n<a id="today"></a>'
    )
    assert video_problems(moved) == ["the video is not between the buttons and section 1"]
