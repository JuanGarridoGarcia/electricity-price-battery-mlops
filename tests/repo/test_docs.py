"""The documentation keeps its format: decision and error logs, tracking sheet, links, README.

Tests T-36 to T-42 (step 1.4, format decided in D-022). Each check is a function that takes
the text of a document and returns its problems, so that every test can also be run on a
small sample that must pass and one that must fail. The checks are on the repository's
documents (not copied into the test image), so they live in ``tests/repo``; T-38 also needs
git, to compare the decision log with ``main``.
"""

import hashlib
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
DECISIONS = DOCS / "decisions.md"
ERRORS = DOCS / "errors.md"
TECHNICAL = DOCS / "technical.md"
README = ROOT / "README.md"
BASE_REF = "origin/main"  # T-38 compares with what is already merged
# The one wording review of the log (30 Dec 2026) starts from exactly this text of `main`
# (SHA-256). Once it is merged `main` holds another text, and the exception never applies again.
EDITORIAL_BASE = "ea9be2d421710e1aff559a38bb3511710d61d66bc8659b7cfaa04a476b6d157d"
EDITORIAL_FACTS = {
    "figures": r"\d+(?:[.,:]\d+)*",
    "links": r"\]\(([^)\s]+)\)",
    "references": r"\b[DET]-\d{2,3}\b",
}

# The 36 steps of the playbook (document 06 of the project context), in order.
PLAYBOOK_STEPS = (
    ["0.1", "0.2", "0.3"]
    + [f"1.{i}" for i in range(1, 5)]
    + [f"2.{i}" for i in range(1, 6)]
    + [f"3.{i}" for i in range(1, 8)]
    + [f"4.{i}" for i in range(1, 6)]
    + [f"5.{i}" for i in range(1, 4)]
    + [f"6.{i}" for i in range(1, 4)]
    + [f"7.{i}" for i in range(1, 4)]
    + [f"8.{i}" for i in range(1, 4)]
)
OTHER_STEPS = {"Before F0"}
STEP_STATUSES = {"Pending", "In progress", "Done", "Not applicable"}
DECISION_STATUS = re.compile(r"^(Active|Proposed|Superseded by D-\d{3})$")
ERROR_STATUS = re.compile(r"^(Open|Fixed|Worked around)\b")
DECISION_FIELDS = ("Decision", "Alternatives", "Why")
DECISION_FIELDS_NEW = ("Context", "Consequences")  # required from D-022 on (D-022)
FIRST_NEW_DECISION = 22
ERROR_FIELDS = ("Symptom", "Cause", "Fix", "Prevention")
CORRECTION = re.compile(r"^- \*\*Correction \(\d{4}-\d{2}-\d{2}\)\*\*: \S")
# Sources of D-012; each needs a line in the README's data section with a link.
SOURCES = ("OMIE", "REE", "ESIOS", "MIBGAS", "ENTSO-E")
AUTHOR = "Juan Garrido García"

HEADING = re.compile(r"^## ([DE]-\d{3})\. (.+)$", flags=re.MULTILINE)
CARD = re.compile(
    r'^<a id="(?P<anchor>[^"]+)"></a>\n## (?P<id>[DE]-\d{3})\. (?P<title>.+)\n\n'
    r"Date: (?P<date>\S+)(?: \([^)]*\))? · Step: (?P<step>.+?) · Status: (?P<status>.+)\n",
    flags=re.MULTILINE,
)
INDEX_ROW = re.compile(
    r"^\| \[(?P<id>[DE]-\d{3})\]\(#(?P<anchor>[^)]+)\) \| (?P<date>[^|]+?) \| "
    r"(?P<step>[^|]+?) \| (?P<title>.+?) \| (?P<status>[^|]+?) \|$",
    flags=re.MULTILINE,
)
FIELD = re.compile(r"^- \*\*([^*]+)\*\*: ", flags=re.MULTILINE)


@dataclass
class Card:
    id: str
    anchor: str
    title: str
    date: str
    step: str
    status: str
    body: str
    fields: set[str] = field(default_factory=set)


def cards(text: str) -> list[Card]:
    """The cards of a log, in file order; a card runs until the next card's anchor."""
    found = list(CARD.finditer(text))
    result = []
    for i, match in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        body = text[match.start() : end]
        result.append(
            Card(
                id=match["id"],
                anchor=match["anchor"],
                title=match["title"],
                date=match["date"],
                step=match["step"],
                status=match["status"],
                body=body,
                fields=set(FIELD.findall(body)),
            )
        )
    return result


def log_problems(
    text: str,
    *,
    prefix: str,
    steps: set[str],
    status: re.Pattern[str],
    required: dict[int, tuple[str, ...]],
    today: date,
) -> list[str]:
    """Problems of a log: index and cards agree, numbers in sequence, valid header lines.

    ``required`` maps a first number to the fields every card from that number on must have.
    """
    found: list[str] = []
    parsed = cards(text)
    headings = [h for h, _ in HEADING.findall(text) if h.startswith(prefix)]
    if len(headings) != len(parsed):
        found.append(
            f"{len(headings)} {prefix} headings but {len(parsed)} well-formed cards "
            "(anchor, title, blank line, Date · Step · Status)"
        )
    ids = [card.id for card in parsed]
    expected = [f"{prefix}-{n:03d}" for n in range(1, len(parsed) + 1)]
    if ids != expected:
        found.append(f"{prefix} cards are not numbered 1 to {len(parsed)} in order: {ids}")
    rows = {match["id"]: match for match in INDEX_ROW.finditer(text)}
    if len(rows) != len(INDEX_ROW.findall(text)):
        found.append("an ID has two rows in the index")
    for card in parsed:
        number = int(card.id[2:])
        if card.anchor != card.id.lower():
            found.append(f"{card.id}: anchor is {card.anchor!r}, not {card.id.lower()!r}")
        try:
            if date.fromisoformat(card.date) > today:
                found.append(f"{card.id}: date {card.date} is in the future")
        except ValueError:
            found.append(f"{card.id}: date {card.date!r} is not YYYY-MM-DD")
        if card.step not in steps:
            found.append(f"{card.id}: step {card.step!r} is not a step of the tracking sheet")
        if not status.match(card.status):
            found.append(f"{card.id}: status {card.status!r} is not allowed")
        for first, names in required.items():
            if number >= first:
                for name in names:
                    if name not in card.fields:
                        found.append(f"{card.id}: missing field {name}")
        row = rows.get(card.id)
        if row is None:
            found.append(f"{card.id} has no row in the index")
            continue
        for key in ("anchor", "date", "step", "title", "status"):
            if row[key] != getattr(card, key):
                found.append(f"{card.id}: index {key} {row[key]!r} differs from the card")
    for row_id in sorted(set(rows) - set(ids)):
        found.append(f"{row_id} is in the index but has no card")
    return found


def tracking_steps(technical: str) -> dict[str, tuple[str, str, str]]:
    """Step ID -> (status, PR, notes), from the rows of the tracking sheet."""
    rows: dict[str, tuple[str, str, str]] = {}
    for match in re.finditer(
        r"^\| (\d\.\d) [^|]+\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$",
        technical,
        re.MULTILINE,
    ):
        rows.setdefault(match[1], (match[2], match[3], match[4]))
    return rows


def decision_problems(text: str, steps: set[str], today: date) -> list[str]:
    return log_problems(
        text,
        prefix="D",
        steps=steps,
        status=DECISION_STATUS,
        required={1: DECISION_FIELDS, FIRST_NEW_DECISION: DECISION_FIELDS_NEW},
        today=today,
    )


def error_problems(text: str, steps: set[str], today: date) -> list[str]:
    return log_problems(
        text, prefix="E", steps=steps, status=ERROR_STATUS, required={1: ERROR_FIELDS}, today=today
    )


def supersession_problems(text: str) -> list[str]:
    """Superseded by X <-> X supersedes: both ends exist, agree, and X is newer."""
    found: list[str] = []
    by_id = {card.id: card for card in cards(text)}
    for card in by_id.values():
        old = re.match(r"Superseded by (D-\d{3})$", card.status)
        if old:
            new = by_id.get(old[1])
            if new is None:
                found.append(f"{card.id} is superseded by {old[1]}, which does not exist")
            elif new.id <= card.id:
                found.append(f"{card.id} is superseded by an older decision, {new.id}")
            elif f"Supersedes {card.id}" not in new.body:
                found.append(f"{new.id} does not say 'Supersedes {card.id}'")
        for target in re.findall(r"Supersedes (D-\d{3})", card.body):
            other = by_id.get(target)
            if other is None:
                found.append(f"{card.id} supersedes {target}, which does not exist")
            elif other.status != f"Superseded by {card.id}":
                found.append(f"{card.id} supersedes {target}, but {target} is {other.status!r}")
    return found


def _without_status(card: Card) -> list[str]:
    lines = card.body.rstrip("\n").split("\n")
    return [re.sub(r" · Status: .+$", "", line) for line in lines if not CORRECTION.match(line)]


def rewrite_problems(merged: str, current: str) -> list[str]:
    """A merged card may only change its status or gain a dated correction line."""
    found: list[str] = []
    now = {card.id: card for card in cards(current)}
    for old in cards(merged):
        new = now.get(old.id)
        if new is None:
            found.append(f"{old.id} was deleted")
        elif _without_status(old) != _without_status(new):
            found.append(f"{old.id} was rewritten: only its status or a correction may change")
    return found


def editorial_problems(merged: str, current: str) -> list[str]:
    """What the one wording review of the log may not touch: no card is lost, and each keeps
    its header line, its figures, its links and its references to decisions, errors and tests."""
    found: list[str] = []
    now = {card.id: card for card in cards(current)}
    for old in cards(merged):
        new = now.get(old.id)
        if new is None:
            found.append(f"{old.id} was deleted")
            continue
        if (old.date, old.step, old.status) != (new.date, new.step, new.status):
            found.append(f"{old.id}: its date, step or status changed")
        for name, pattern in EDITORIAL_FACTS.items():
            before, after = (Counter(re.findall(pattern, card.body)) for card in (old, new))
            if before != after:
                lost, added = sorted(before - after), sorted(after - before)
                found.append(f"{old.id}: its {name} changed: lost {lost}, added {added}")
    return found


def tracking_problems(technical: str, decisions: str) -> list[str]:
    found: list[str] = []
    listed = re.findall(r"^\| (\d\.\d) ", technical, flags=re.MULTILINE)
    if listed != PLAYBOOK_STEPS:
        found.append(f"the tracking sheet does not list the 36 steps once, in order: {listed}")
    rows = tracking_steps(technical)
    for step in sorted(set(listed) - set(rows)):
        found.append(f"step {step}: the row does not have the columns Step, Status, PR, Notes")
    for step, (status, pr, notes) in rows.items():
        if status not in STEP_STATUSES:
            found.append(f"step {step}: status {status!r} is not allowed")
        if status == "Done" and not re.search(r"#\d+", pr):
            found.append(f"step {step} is Done without a pull request")
        if status == "Not applicable" and not notes.strip():
            found.append(f"step {step} is Not applicable without a reason")
    for card in cards(decisions):
        if card.step in rows and rows[card.step][0] == "Pending":
            found.append(f"step {card.step} is Pending but has decision {card.id}")
    return found


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    text = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return text.replace(" ", "-")


def anchors(markdown: str) -> set[str]:
    found = set(re.findall(r'<a id="([^"]+)">', markdown))
    seen: dict[str, int] = {}
    for heading in re.findall(r"^#{1,6} (.+)$", _without_code(markdown), flags=re.MULTILINE):
        slug = _slug(heading)
        count = seen.get(slug, 0)
        found.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return found


def _without_code(markdown: str) -> str:
    text = re.sub(r"^```.*?^```", "", markdown, flags=re.MULTILINE | re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", text)


def link_problems(files: dict[str, str], exists: set[str]) -> list[str]:
    """Relative links between documents point to files and anchors that exist.

    ``files`` maps a document's repository path to its text; ``exists`` holds every path
    in the repository (files and folders).
    """
    found: list[str] = []
    for path, text in files.items():
        folder = Path(path).parent
        written = _without_code(text)
        # Also the links and pictures written in HTML: almost all of the README's (D-104).
        html = re.findall(r'<(?:a|img|source)\b[^>]*?\b(?:href|src|srcset)="([^"]+)"', written)
        for target in re.findall(r"\]\(([^)\s]+)\)", written) + html:
            if re.match(r"^[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            resolved = path if not file_part else (folder / file_part).as_posix().rstrip("/")
            resolved = Path(resolved).as_posix()
            parts: list[str] = []
            for part in resolved.split("/"):
                if part == "..":
                    if parts:
                        parts.pop()
                elif part not in ("", "."):
                    parts.append(part)
            resolved = "/".join(parts)
            if resolved not in exists:
                found.append(f"{path}: link to {target}, which does not exist")
            elif anchor:
                if resolved not in files:
                    found.append(f"{path}: anchor in {target}, which is not a checked document")
                elif anchor not in anchors(files[resolved]):
                    found.append(f"{path}: link to {target}, whose anchor does not exist")
    return found


def readme_problems(readme: str) -> list[str]:
    """T-42: the first section says who made it, and the last one names every source with a
    link. The words are in the text of the pictures (D-104)."""
    found: list[str] = []
    first = re.search(r'<a id="([^"]+)"></a>(.*?)(?=<a id=|\Z)', readme, re.S)
    if first is None or first[1] != "author" or AUTHOR not in first[2]:
        found.append("the first section does not say who made it")
    data = readme.partition("docs/images/data.png")[2]
    if not data:
        found.append("no section with the data")
    linked = re.findall(r'<a href="https://[^"]+"><img [^>]*alt="([^"]+)"', data)
    for source in SOURCES if data else ():
        if not any(re.search(rf"(?<![\w-]){re.escape(source)}(?![\w-])", alt) for alt in linked):
            found.append(f"no picture with {source} and a link")
    return found


def _repo_paths() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    paths: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split("/")
        paths.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    return paths


def _steps() -> set[str]:
    return set(tracking_steps(TECHNICAL.read_text())) | OTHER_STEPS


# Samples for the passing and failing cases.
GOOD_LOG = """# Decision log

## Index

| ID | Date | Step | Decision | Status |
|---|---|---|---|---|
| [D-001](#d-001) | 2026-12-03 | 0.1 | First | Superseded by D-002 |
| [D-002](#d-002) | 2026-12-04 | 0.2 | Second | Active |

<a id="d-001"></a>
## D-001. First

Date: 2026-12-03 · Step: 0.1 · Status: Superseded by D-002

- **Decision**: ten o'clock.
- **Alternatives**: eleven.
- **Why**: earlier.

<a id="d-002"></a>
## D-002. Second

Date: 2026-12-04 · Step: 0.2 · Status: Active

- **Context**: data arrive later.
- **Decision**: Supersedes D-001. Half past eleven.
- **Alternatives**: ten.
- **Why**: the forecasts are published at 10:50.
- **Consequences**: F2 waits.
"""
TODAY = date(2026, 12, 5)
SAMPLE_STEPS = {"0.1", "0.2"}


def _sample_decisions(text: str) -> list[str]:
    return log_problems(
        text,
        prefix="D",
        steps=SAMPLE_STEPS,
        status=DECISION_STATUS,
        required={1: DECISION_FIELDS, 2: DECISION_FIELDS_NEW},
        today=TODAY,
    )


# T-36
def test_decision_log_is_well_formed() -> None:
    assert decision_problems(DECISIONS.read_text(), _steps(), date.today()) == []


def test_decision_log_check_accepts_a_good_log() -> None:
    assert _sample_decisions(GOOD_LOG) == []


def test_decision_log_check_finds_broken_logs() -> None:
    broken = {
        "gap": GOOD_LOG.replace("D-002", "D-003").replace("d-002", "d-003"),
        "index title": GOOD_LOG.replace("| Second |", "| Segundo |"),
        "missing row": GOOD_LOG.replace(
            "| [D-002](#d-002) | 2026-12-04 | 0.2 | Second | Active |\n", ""
        ),
        "bad date": GOOD_LOG.replace("2026-12-04", "4 Dec 2026"),
        "future date": GOOD_LOG.replace("2026-12-04", "2026-12-31"),
        "unknown step": GOOD_LOG.replace("0.2", "9.9"),
        "bad status": GOOD_LOG.replace("Active", "Done"),
        "missing field": GOOD_LOG.replace("- **Why**: earlier.\n", ""),
        "new card without context": GOOD_LOG.replace("- **Context**: data arrive later.\n", ""),
        "wrong anchor": GOOD_LOG.replace('<a id="d-002">', '<a id="second">'),
        "no header line": GOOD_LOG.replace("Date: 2026-12-04 · Step: 0.2 · Status: Active\n", ""),
    }
    for name, text in broken.items():
        assert _sample_decisions(text), name


# T-37
def test_supersessions_agree() -> None:
    assert supersession_problems(DECISIONS.read_text()) == []


def test_supersession_check_finds_one_sided_links() -> None:
    assert supersession_problems(GOOD_LOG) == []
    assert supersession_problems(GOOD_LOG.replace("Supersedes D-001. ", ""))
    assert supersession_problems(GOOD_LOG.replace("Superseded by D-002", "Active"))
    assert supersession_problems(GOOD_LOG.replace("Supersedes D-001", "Supersedes D-007"))


# T-38
def test_merged_decisions_are_never_rewritten() -> None:
    base = subprocess.run(
        ["git", "merge-base", "HEAD", BASE_REF], cwd=ROOT, capture_output=True, text=True
    )
    assert base.returncode == 0, f"{BASE_REF} is needed to compare with main: {base.stderr}"
    merged = subprocess.run(
        ["git", "show", f"{base.stdout.strip()}:docs/decisions.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    reviewing = hashlib.sha256(merged.encode()).hexdigest() == EDITORIAL_BASE
    check = editorial_problems if reviewing else rewrite_problems
    assert check(merged, DECISIONS.read_text()) == []


def test_rewrite_check_allows_status_and_corrections_only() -> None:
    corrected = GOOD_LOG.replace(
        "- **Why**: earlier.\n",
        "- **Why**: earlier.\n- **Correction (2026-12-06)**: typo in the title fixed.\n",
    )
    assert (
        rewrite_problems(
            GOOD_LOG, GOOD_LOG.replace("Status: Active", "Status: Superseded by D-003")
        )
        == []
    )
    assert rewrite_problems(GOOD_LOG, corrected) == []
    assert rewrite_problems(GOOD_LOG, GOOD_LOG.replace("ten o'clock", "nine o'clock"))
    assert rewrite_problems(GOOD_LOG, GOOD_LOG.split('<a id="d-002">')[0])


def test_wording_review_keeps_every_fact() -> None:
    log = GOOD_LOG.replace("F2 waits.", "F2 waits for [the audit](audit.md) (T-07).")
    reworded = log.replace("the forecasts are published at", "I waited for the forecasts of")
    assert editorial_problems(log, log) == []
    assert editorial_problems(log, reworded) == []
    broken = {
        "a figure": reworded.replace("10:50", "10:55"),
        "a link": reworded.replace("[the audit](audit.md)", "the audit"),
        "a reference": reworded.replace("T-07", "T-08"),
        "the date": log.replace("Date: 2026-12-04", "Date: 2026-12-05"),
        "the status": log.replace("Status: Active", "Status: Proposed"),
        "a card": log.split('<a id="d-002">')[0],
    }
    for name, text in broken.items():
        assert editorial_problems(log, text), name


# T-39
def test_error_log_is_well_formed() -> None:
    assert error_problems(ERRORS.read_text(), _steps(), date.today()) == []


def test_error_log_check_finds_broken_logs() -> None:
    good = """| [E-001](#e-001) | 2026-12-03 | 0.1 | Blocked | Worked around with retries |

<a id="e-001"></a>
## E-001. Blocked

Date: 2026-12-03 (23:07 UTC) · Step: 0.1 · Status: Worked around with retries

- **Symptom**: 403.
- **Cause**: anti-bot layer.
- **Fix**: retries.
- **Prevention**: test T-10.
"""

    def check(text: str) -> list[str]:
        return error_problems(text, SAMPLE_STEPS, TODAY)

    row = "| [E-001](#e-001) | 2026-12-03 | 0.1 | Blocked | Worked around with retries |\n"
    assert check(good) == []
    assert check(good.replace("- **Prevention**: test T-10.\n", ""))
    assert check(good.replace("Worked around", "Sorted"))
    assert check(good.replace(row, ""))


# T-40
def test_tracking_sheet_is_complete() -> None:
    assert tracking_problems(TECHNICAL.read_text(), DECISIONS.read_text()) == []


def test_tracking_check_finds_broken_sheets() -> None:
    def sheet(rows: dict[str, str]) -> str:
        lines = [f"| {step} Step | {rows.get(step, 'Pending |  | ')} |" for step in PLAYBOOK_STEPS]
        return "\n".join(lines) + "\n"

    good = sheet({"0.1": "Done | #1 | D-001", "0.2": "In progress |  | D-002"})
    assert tracking_problems(good, GOOD_LOG) == []
    assert tracking_problems(good.replace("| 8.3 Step |", "| 8.4 Step |"), GOOD_LOG)
    assert tracking_problems(sheet({"0.1": "Done |  | D-001", "0.2": "Done | #2 | "}), GOOD_LOG)
    assert tracking_problems(
        sheet({"0.1": "Not applicable |  | ", "0.2": "Done | #2 | "}), GOOD_LOG
    )
    assert tracking_problems(sheet({"0.1": "Done | #1 | ", "0.2": "Finished | #2 | "}), GOOD_LOG)
    assert tracking_problems(sheet({"0.1": "Done | #1 | "}), GOOD_LOG)  # 0.2 Pending with D-002
    assert tracking_problems(
        good.replace("| 0.3 Step | Pending |  |  |", "| 0.3 Step | Pending |"), GOOD_LOG
    )


# T-41
def test_internal_links_resolve() -> None:
    documents = [README, *sorted(DOCS.glob("*.md"))]
    files = {path.relative_to(ROOT).as_posix(): path.read_text() for path in documents}

    assert link_problems(files, _repo_paths()) == []


def test_link_check_finds_broken_links() -> None:
    files = {
        "README.md": "See [log](docs/decisions.md#d-002), [audit](docs/audit.md), [x](#nowhere).",
        "docs/decisions.md": GOOD_LOG + "\nBack to the [README](../README.md#start).\n",
    }
    exists = {"README.md", "docs", "docs/decisions.md"}
    problems = link_problems(files, exists)

    assert len(problems) == 3, problems  # missing file, missing anchor here, missing anchor there
    fixed = {
        "README.md": (
            "## Start\n\nSee [log](docs/decisions.md#d-002), [index](docs/decisions.md#index)."
        ),
        "docs/decisions.md": GOOD_LOG + "\nBack to the [README](../README.md#start).\n",
    }
    assert link_problems(fixed, exists) == []
    # Written in HTML: a link, a picture and its phone version.
    html = (
        '<a id="top"></a><a href="#top"><picture><source media="x" srcset="docs/b-phone.png">'
        '<img alt="B" src="docs/b.png"></picture></a><a href="docs/c.md">C</a>'
        '<img src="https://example.org/badge.svg">'
    )
    assert len(link_problems({"README.md": html}, exists)) == 3
    pictures = {"docs/b.png", "docs/b-phone.png", "docs/c.md"}
    assert link_problems({"README.md": html}, exists | pictures) == []
    assert len(link_problems({"README.md": '<a href="#end">x</a>'}, exists)) == 1


# T-42
def test_readme_has_its_author_and_its_sources() -> None:
    assert readme_problems(README.read_text()) == []


def test_readme_check_finds_missing_parts() -> None:
    good = (
        f'<a id="author"></a>\n<img alt="{AUTHOR}">\n<a id="more"></a>\n'
        '<img src="docs/images/data.png">\n'
        + "".join(
            f'<a href="https://example.org/{s}"><img src="{s}.png" alt="{s}, prices"></a>\n'
            for s in SOURCES
        )
    )
    assert readme_problems(good) == []
    assert readme_problems(good.replace(AUTHOR, "Someone"))
    assert readme_problems(good.replace('<a id="author"></a>', '<a id="day"></a>'))
    assert readme_problems(good.replace("data.png", "other.png")) == ["no section with the data"]
    unlinked = good.replace('<a href="https://example.org/MIBGAS">', "<a>")
    assert readme_problems(unlinked) == ["no picture with MIBGAS and a link"]
    # ENTSO-E does not count as a line about another source.
    assert readme_problems(good.replace('alt="REE, prices"', 'alt="FREE, prices"'))
