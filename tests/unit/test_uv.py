"""T-43: one uv version in the whole system (D-023), and any later one for the others (D-106).

uv lives in six places: the image (``FROM astral/uv:X``), every workflow that sets
``UV_VERSION``, the scripts of ``infra/`` that install it (E-104), the range of the build
backend ``uv_build`` and ``required-version`` in ``pyproject.toml`` (which stops a machine
with an older uv, and never one with a later one: E-106). Dependabot updates only the image,
so a partial update fails here and is the signal to move every place at once.
"""

import re
import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
IMAGE = re.compile(r"^FROM astral/uv:(\d+\.\d+\.\d+)@", flags=re.MULTILINE)
WORKFLOW = re.compile(r"""^\s+UV_VERSION:\s*["']?([^"'\s]+)""", flags=re.MULTILINE)
# "install uv", with or without options, quotes and version; not "uv pip install something".
SCRIPT = re.compile(r"""\binstall\b[^\n#]*?[\s"'](uv(?![\w./-])[^\s"']*)""")


def uv_problems(
    dockerfile: str, workflows: dict[str, str], pyproject: str, scripts: dict[str, str]
) -> list[str]:
    found: list[str] = []
    images = IMAGE.findall(dockerfile)
    if len(images) != 1:
        return [f"the Dockerfile should take uv from one pinned image, found {images}"]
    version = images[0]
    for name, text in sorted(workflows.items()):
        for value in WORKFLOW.findall(text):
            if value != version:
                found.append(f"{name}: UV_VERSION {value}, the image has {version}")
    for name, text in sorted(scripts.items()):
        for value in SCRIPT.findall(text):
            if value != f"uv=={version}":
                found.append(f"{name}: installs {value}, the image has {version}")
    config = tomllib.loads(pyproject)
    backend = [r for r in config["build-system"]["requires"] if re.match(r"uv[_-]build\b", r)]
    if len(backend) != 1:
        found.append(f"build-system should require uv_build once, found {backend}")
    elif version not in SpecifierSet(backend[0][len("uv_build") :]):
        found.append(f"{backend[0]} does not include uv {version}")
    required = config.get("tool", {}).get("uv", {}).get("required-version")
    if required is None:
        found.append("tool.uv.required-version is missing")
    elif version not in SpecifierSet(required):
        found.append(f"required-version {required} does not include uv {version}")
    else:
        major, minor, patch = Version(version).release
        later = (f"{major}.{minor}.{patch + 1}", f"{major}.{minor + 1}.0", f"{major + 1}.0.0")
        refused = [v for v in later if v not in SpecifierSet(required)]
        if refused:
            found.append(f"required-version {required} refuses later versions, as {refused[0]}")
    return found


def _workflows() -> dict[str, str]:
    folder = ROOT / ".github" / "workflows"
    return {path.name: path.read_text() for path in sorted(folder.glob("*.yml"))}


def _scripts() -> dict[str, str]:
    return {path.name: path.read_text() for path in sorted((ROOT / "infra").rglob("*.sh"))}


# T-43
def test_one_uv_version_everywhere() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    pyproject = (ROOT / "pyproject.toml").read_text()

    scripts = _scripts()
    assert SCRIPT.findall(scripts["accept.sh"])  # it is found, not only never wrong
    assert uv_problems(dockerfile, _workflows(), pyproject, scripts) == []


def test_uv_version_drift_is_detected() -> None:
    dockerfile = "FROM astral/uv:0.13.12@sha256:abc AS uv\n"
    ci = 'env:\n  UV_VERSION: "0.13.12"\n'
    security = 'env:\n  UV_VERSION: "0.13.12"\n'
    pyproject = (
        '[build-system]\nrequires = ["uv_build>=0.13,<0.14"]\n'
        '[tool.uv]\nrequired-version = ">=0.13.12"\n'
    )
    scripts = {"accept.sh": 'pip install --quiet "uv==0.13.12"\nuv pip install --no-deps .\n'}
    workflows = {"ci.yml": ci, "security.yml": security}

    assert uv_problems(dockerfile, workflows, pyproject, scripts) == []
    newer_image = dockerfile.replace("0.13.12", "0.14.1")
    assert uv_problems(newer_image, workflows, pyproject, scripts)  # Dependabot's partial update
    one_behind = {"ci.yml": ci, "security.yml": security.replace("0.13.12", "0.11.32")}
    assert uv_problems(dockerfile, one_behind, pyproject, scripts)
    old_backend = pyproject.replace("uv_build>=0.13,<0.14", "uv_build>=0.11,<0.12")
    assert uv_problems(dockerfile, workflows, old_backend, scripts)
    no_required = pyproject.replace('required-version = ">=0.13.12"\n', "")
    assert uv_problems(dockerfile, workflows, no_required, scripts)
    # Whoever installs the project with the latest uv must be able to (E-106).
    for closed in (">=0.13.12,<0.14", "==0.13.12", "~=0.13.12", ">=0.13.12,<1"):
        limited = pyproject.replace(">=0.13.12", closed)
        assert uv_problems(dockerfile, workflows, limited, scripts), closed
    for wrong in (
        "pip install uv",
        "pip install --quiet uv\n",
        'pip install "uv>=0.13"',
        "uv==0.14.0",
    ):
        text = wrong if "install" in wrong else f"pip install {wrong}"
        assert uv_problems(dockerfile, workflows, pyproject, {"accept.sh": text}), wrong  # E-104
