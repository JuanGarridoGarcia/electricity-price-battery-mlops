"""Tests that need Docker: the application image, the store in a container and compose.

Run with `make test-integration`, which builds the image first; the image name comes from
APP_IMAGE. Adapted in part from credit-risk-mlops (commit 78df326),
tests/integration/test_image.py (B5 there).
"""

import json
import os
import re
import secrets
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP_IMAGE = os.environ.get("APP_IMAGE", "electricity-battery:latest")
SIZE_BUDGET_BYTES = 3_000_000_000  # T-26: 2.5 GB on 5 Dec 2026 (2.08 GB measured); 3.0 GB from
# 8 Dec 2026, approved by Juan when MLflow (D-042) took the image to 2.96 GB
SECRET_WORDS = ("TOKEN", "SECRET", "PASSWORD", "KEY")
TOKENS = ("ESIOS_API_TOKEN", "ENTSOE_API_TOKEN")

pytestmark = pytest.mark.integration


def run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args), cwd=ROOT, capture_output=True, text=True, check=False, env=env
    )


def docker(*args: str) -> subprocess.CompletedProcess[str]:
    return run("docker", *args)


def inspect(image: str) -> dict[str, object]:
    result = docker("image", "inspect", image)
    assert result.returncode == 0, result.stderr
    data: list[dict[str, object]] = json.loads(result.stdout)
    return data[0]


def contains(text: str, value: str) -> bool:
    """Whether a secret value appears in a text; never echo either in an assertion."""
    return bool(value) and value in text


# T-23
def test_image_runs_as_non_root() -> None:
    result = docker("run", "--rm", "--entrypoint", "id", APP_IMAGE, "-u")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "10001"


# T-24
def test_env_files_never_enter_the_build_context() -> None:
    canary = ROOT / ".env.t24-canary"  # ignored by git (.env.*)
    value = secrets.token_hex(16)
    canary.write_text(f"ESIOS_API_TOKEN={value}\n")
    probe = "FROM python-base\nCOPY . /context\n"
    base = next(
        line.split()[1]
        for line in (ROOT / "Dockerfile").read_text().splitlines()
        if line.startswith("FROM python:")
    )
    try:
        build = subprocess.run(
            ["docker", "build", "-q", "-t", "electricity-battery:t24-context", "-f", "-", "."],
            input=probe.replace("python-base", base),
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert build.returncode == 0, build.stderr
        listing = docker(
            "run", "--rm", "electricity-battery:t24-context", "find", "/context", "-name", ".env*"
        )
    finally:
        canary.unlink()
        docker("image", "rm", "-f", "electricity-battery:t24-context")

    assert listing.returncode == 0, listing.stderr
    assert listing.stdout.split() == ["/context/.env.example"]


def test_image_carries_no_secrets() -> None:
    # As root, so that no folder is skipped for lack of permission.
    files = docker(
        "run",
        "--rm",
        "--user",
        "0",
        "--entrypoint",
        "find",
        APP_IMAGE,
        "/",
        "-xdev",
        "-name",
        ".env*",
    )
    assert files.returncode == 0, files.stderr
    assert files.stdout.split() == []

    config = inspect(APP_IMAGE)["Config"]
    assert isinstance(config, dict)
    filled = [
        entry.split("=", 1)[0]
        for entry in config.get("Env") or []
        if any(word in entry.split("=", 1)[0] for word in SECRET_WORDS) and entry.split("=", 1)[1]
    ]
    assert filled == []

    history = docker("history", "--no-trunc", "--format", "{{.CreatedBy}}", APP_IMAGE)
    assert history.returncode == 0, history.stderr
    assert "BEGIN CERTIFICATE" not in history.stdout
    for name in TOKENS:  # the real tokens of this machine, if any, never in the image
        found = contains(history.stdout + json.dumps(config), os.environ.get(name, ""))
        assert not found, f"the value of {name} is in the image"


# T-25
def test_image_default_command_prints_the_version() -> None:
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]

    result = docker("run", "--rm", APP_IMAGE)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == declared


# T-26
def test_image_size_within_budget() -> None:
    size = inspect(APP_IMAGE)["Size"]

    assert isinstance(size, int)
    assert size <= SIZE_BUDGET_BYTES, f"image is {size / 1e9:.2f} GB, budget 3.0 GB"


# T-27
def test_store_works_in_the_container_as_the_app_user() -> None:
    # A fresh anonymous volume on the data folder takes its owner from the image.
    result = docker("run", "--rm", "--mount", "type=volume,dst=/app/data", APP_IMAGE, "check-store")

    assert result.returncode == 0, result.stderr
    assert "store ok: 2 rows" in result.stdout


def test_store_in_a_read_only_container_fails_naming_the_folder() -> None:
    result = docker("run", "--rm", "--read-only", APP_IMAGE, "check-store")

    assert result.returncode == 1
    assert "/app/data" in result.stderr


# T-28
def test_compose_up_runs_the_store_check_and_down_cleans_up() -> None:
    env = {**os.environ, "APP_IMAGE": APP_IMAGE}
    try:
        up = run("make", "up", env=env)
        assert up.returncode == 0, up.stdout + up.stderr
        assert "store ok: 2 rows" in up.stdout
    finally:
        down = run("make", "down", env=env)
    assert down.returncode == 0, down.stderr
    left = docker(
        "ps", "--all", "--quiet", "--filter", "label=com.docker.compose.project=electricity-battery"
    )
    assert left.stdout.split() == []


def test_compose_gives_the_app_only_its_tokens() -> None:
    fake = {name: secrets.token_hex(8) for name in TOKENS}
    env = {**os.environ, **fake, "APP_IMAGE": APP_IMAGE, "AWS_SECRET_ACCESS_KEY": "decoy"}

    config = run("docker", "compose", "config", "--format", "json", env=env)
    assert config.returncode == 0, config.stderr
    environment = json.loads(config.stdout)["services"]["app"]["environment"]
    assert environment == fake

    inside = run("docker", "compose", "run", "--rm", "--entrypoint", "env", "app", env=env)
    assert inside.returncode == 0, inside.stderr
    names = {line.split("=", 1)[0] for line in inside.stdout.splitlines()}
    assert {f"{k}={v}" for k, v in fake.items()} <= set(inside.stdout.splitlines())
    assert not [n for n in names - set(TOKENS) if any(w in n for w in SECRET_WORDS)]


# T-170
def test_the_shipped_image_has_no_uv_and_no_project_wheel() -> None:
    """uv and the project's wheel are mounted only while the wheel is installed (D-059);
    a COPY in their place would leave them in the shipped image."""
    probe = (
        "command -v uv; find / -xdev -name 'electricity_battery*.whl' 2>/dev/null; "
        "ls -d /dist 2>/dev/null; true"
    )
    result = docker("run", "--rm", "--entrypoint", "sh", APP_IMAGE, "-c", probe)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


# T-30
def test_installed_package_passes_the_image_tests_in_the_test_image() -> None:
    """Only the tests marked `image` run inside the image (D-049): every module imports
    (T-129) and one test per compiled or system library; the rest run once, in the tests
    job. Under two minutes."""
    result = run("make", "test-image")

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    found = re.search(r"(\d+) passed, (\d+) deselected in ([\d.]+)s", result.stdout)
    assert found, result.stdout[-3000:]
    assert int(found.group(1)) >= 10
    assert int(found.group(2)) > 0
    assert float(found.group(3)) < 120
