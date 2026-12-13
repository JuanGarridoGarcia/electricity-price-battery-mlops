"""T-29: every base image of the Dockerfile is pinned by version and digest in a FROM line.

Dependabot reads only FROM lines (lesson E-085 of credit-risk-mlops); without a digest a
republished tag could change the image without anyone seeing it.
"""

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"
PINNED = re.compile(r"^[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}$")


def unpinned_images(dockerfile: str) -> list[str]:
    """Base images of FROM lines that are not pinned; stage names do not count."""
    stages: set[str] = set()
    problems = []
    for line in dockerfile.splitlines():
        parts = line.split()
        if not parts or parts[0].upper() != "FROM":
            continue
        image = next(p for p in parts[1:] if not p.startswith("--"))
        if image not in stages and not PINNED.match(image):
            problems.append(image)
        if len(parts) >= 4 and parts[-2].upper() == "AS":
            stages.add(parts[-1])
    return problems


# T-29
def test_base_images_are_pinned_by_digest() -> None:
    text = DOCKERFILE.read_text()

    assert "FROM" in text
    assert unpinned_images(text) == []


def test_unpinned_images_are_detected() -> None:
    sample = (
        "ARG BASE=python:3.14-slim\n"
        f"FROM python:3.14.10-slim@sha256:{'a' * 64} AS base\n"
        "FROM base AS builder\n"
        "FROM python:3.14-slim AS loose\n"
        "FROM ${BASE}\n"
    )

    assert unpinned_images(sample) == ["python:3.14-slim", "${BASE}"]


# ---------------------------------------------------------------- T-169 (D-059)

FINAL_STAGES = ("runtime", "test")
LOCK_FILES = {"pyproject.toml", "uv.lock"}


def instructions(dockerfile: str) -> list[str]:
    """The instructions of a Dockerfile, continuation lines joined, comments dropped."""
    out: list[str] = []
    current = ""
    for raw in dockerfile.splitlines():
        line = raw.strip()
        if not current and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            current += line[:-1] + " "
            continue
        out.append(current + line)
        current = ""
    if current:
        out.append(current)
    return out


def stages(dockerfile: str) -> dict[str, tuple[str, list[str]]]:
    """Each named stage: the image or stage it starts from and its instructions."""
    out: dict[str, tuple[str, list[str]]] = {}
    body: list[str] = []
    for line in instructions(dockerfile):
        parts = line.split()
        if parts[0].upper() == "FROM":
            body = []
            base = next(p for p in parts[1:] if not p.startswith("--"))
            if len(parts) >= 4 and parts[-2].upper() == "AS":
                out[parts[-1]] = (base, body)
        else:
            body.append(line)
    return out


def _option(line: str, name: str) -> str | None:
    found = re.search(rf"--{name}=(\S+)", line)
    return found.group(1) if found else None


def _context_files(line: str) -> list[str]:
    """What an instruction takes from the build context: COPY/ADD without --from, and the
    sources of bind mounts without from=."""
    word = line.split()[0].upper()
    if word in ("COPY", "ADD") and _option(line, "from") is None:
        return [p for p in line.split()[1:-1] if not p.startswith("--")]
    files = []
    for mount in re.findall(r"--mount=(\S+)", line):
        fields = dict(f.split("=", 1) for f in mount.split(",") if "=" in f)
        if fields.get("type", "bind") == "bind" and "from" not in fields:
            files.append(fields.get("source", "."))
    return files


def _chain(all_stages: dict[str, tuple[str, list[str]]], name: str) -> list[str]:
    """The stage and the stages it starts from, nearest first."""
    out = []
    while name in all_stages:
        out.append(name)
        name = all_stages[name][0]
    return out


def layer_problems(dockerfile: str) -> list[str]:
    """Why the locked dependencies would not stay in a layer of their own (D-059)."""
    all_stages = stages(dockerfile)
    problems = []
    for final in FINAL_STAGES:
        if final not in all_stages:
            problems.append(f"no stage {final}")
            continue
        body = all_stages[final][1]
        copies = [
            (i, line)
            for i, line in enumerate(body)
            if line.split()[0].upper() == "COPY" and line.split()[-1] == "/opt/venv"
        ]
        if len(copies) != 1:
            problems.append(f"{final}: {len(copies)} copies of /opt/venv")
            continue
        at, copy = copies[0]
        source = _option(copy, "from") or ""
        for stage in _chain(all_stages, source):
            for line in all_stages[stage][1]:
                extra = set(_context_files(line)) - LOCK_FILES
                if extra:
                    reads = f"which reads {sorted(extra)}"
                    problems.append(f"{final}: /opt/venv comes from {stage}, {reads}")
                if "uv sync" in line and "--no-install-project" not in line:
                    problems.append(f"{final}: {stage} installs the project with the dependencies")
        users = [i for i, line in enumerate(body) if line.split()[0].upper() == "USER"]
        installs = [
            i
            for i, line in enumerate(body)
            if i > at and line.startswith("RUN") and "--no-deps" in line and ".whl" in line
        ]
        if not installs:
            problems.append(f"{final}: the wheel is not installed with --no-deps after /opt/venv")
        elif users and min(users) < installs[0]:
            problems.append(f"{final}: the wheel is installed after USER")
    return problems


# T-169
def test_the_dependencies_stay_in_a_layer_of_their_own() -> None:
    assert layer_problems(DOCKERFILE.read_text()) == []


# T-169
def test_the_old_single_layer_dockerfile_is_caught() -> None:
    """The structure before D-059: the project installed in the same environment as its
    dependencies, and that environment copied whole into the final stages."""
    old = (
        f"FROM python:3.14.10-slim@sha256:{'a' * 64} AS python-base\n"
        "FROM python-base AS builder\n"
        "RUN --mount=type=bind,source=uv.lock,target=uv.lock \\\n"
        "    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \\\n"
        "    uv sync --frozen --no-install-project\n"
        "COPY src ./src\n"
        "RUN uv sync --frozen --no-editable\n"
        "FROM builder AS builder-test\n"
        "RUN uv sync --frozen --group dev --no-editable\n"
        "FROM python-base AS runtime\n"
        "COPY --from=builder /opt/venv /opt/venv\n"
        "USER app\n"
        "FROM python-base AS test\n"
        "COPY --from=builder-test /opt/venv /opt/venv\n"
    )

    problems = layer_problems(old)

    assert "runtime: /opt/venv comes from builder, which reads ['src']" in problems
    assert "runtime: builder installs the project with the dependencies" in problems
    assert "runtime: the wheel is not installed with --no-deps after /opt/venv" in problems
    assert "test: /opt/venv comes from builder, which reads ['src']" in problems


# T-169
def test_a_copy_of_the_context_into_the_dependencies_is_caught() -> None:
    sample = DOCKERFILE.read_text().replace(
        "FROM deps AS deps-test\n", "FROM deps AS deps-test\nCOPY . .\n", 1
    )
    late_user = DOCKERFILE.read_text().replace(
        "WORKDIR /app\nCOPY --from=deps /opt/venv /opt/venv\n",
        "WORKDIR /app\nCOPY --from=deps /opt/venv /opt/venv\nUSER app\n",
        1,
    )

    assert sample != DOCKERFILE.read_text()
    assert layer_problems(sample) == ["test: /opt/venv comes from deps-test, which reads ['.']"]
    assert layer_problems(late_user) == ["runtime: the wheel is installed after USER"]
