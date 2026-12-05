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
