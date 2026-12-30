"""T-285: the names of the published image (step 5.3, D-083), and the version a process
says it runs (part of T-288)."""

import re
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from electricity_battery import release
from electricity_battery.backtest.engine import git_commit
from electricity_battery.cli import main

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "b2b4df24e89df36379ca697d7eeb24ca43fb62c2"
MADRID = ZoneInfo("Europe/Madrid")
DOCKER_TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")


# ---------------------------------------------------------------- T-285


# T-285
@pytest.mark.parametrize(
    ("moment", "dated"),
    [
        # 03:22 Madrid in winter (UTC+1).
        (datetime(2026, 12, 22, 2, 22, tzinfo=UTC), "2026-12-22-b2b4df2"),
        # 00:30 Madrid on the 23rd is still the 22nd in UTC: Madrid's date wins.
        (datetime(2026, 12, 22, 23, 30, tzinfo=UTC), "2026-12-23-b2b4df2"),
        # Summer (UTC+2): 22:30 UTC is 00:30 the next day in Madrid.
        (datetime(2027, 7, 1, 22, 30, tzinfo=UTC), "2027-07-02-b2b4df2"),
        # Clock-change days: the last Sunday of March and of October 2027.
        (datetime(2027, 3, 28, 0, 30, tzinfo=UTC), "2027-03-28-b2b4df2"),
        (datetime(2027, 3, 27, 23, 30, tzinfo=UTC), "2027-03-28-b2b4df2"),
        (datetime(2027, 10, 30, 22, 30, tzinfo=UTC), "2027-10-31-b2b4df2"),
        (datetime(2027, 10, 31, 22, 59, tzinfo=UTC), "2027-10-31-b2b4df2"),
        # A moment given in Madrid's own offset, as git prints it.
        (datetime(2026, 12, 23, 0, 30, tzinfo=MADRID), "2026-12-23-b2b4df2"),
    ],
)
def test_the_names_carry_the_commit_and_its_date_in_madrid(moment: datetime, dated: str) -> None:
    tags = release.tags(COMMIT, moment)

    assert tags.sha == "sha-b2b4df2"
    assert tags.dated == tags.version == dated
    assert tags.created == moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    for name in (tags.sha, tags.dated, release.MOVING):
        assert DOCKER_TAG.fullmatch(name), name
    assert release.commit_of(tags.version) == "b2b4df2"


# T-285
def test_bad_commits_and_moments_are_refused() -> None:
    with pytest.raises(ValueError, match="full commit"):
        release.tags("b2b4df2", datetime(2026, 12, 22, tzinfo=UTC))
    with pytest.raises(ValueError, match="full commit"):
        release.tags(COMMIT.upper(), datetime(2026, 12, 22, tzinfo=UTC))
    with pytest.raises(ValueError, match="time zone"):
        release.tags(COMMIT, datetime(2026, 12, 22))


# T-285
def test_the_command_prints_the_names_for_the_workflow(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["release", "tags", "--commit", COMMIT, "--committed", "2026-12-23T00:30:00+01:00"])

    lines = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert code == 0
    assert lines == {
        "image": release.IMAGE,
        "sha_tag": "sha-b2b4df2",
        "dated_tag": "2026-12-23-b2b4df2",
        "version": "2026-12-23-b2b4df2",
        "created": "2026-12-22T23:30:00Z",
    }
    # GHCR wants the name in lower case.
    assert release.IMAGE.lower() == release.IMAGE


# T-285
def test_the_image_labels_are_those_of_the_publication() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    runtime = dockerfile.split("AS runtime", 1)[1].split("\nFROM ", 1)[0]
    assert 'ARG REVISION="" VERSION="" CREATED=""' in runtime
    for label, arg in (("revision", "REVISION"), ("version", "VERSION"), ("created", "CREATED")):
        assert f'org.opencontainers.image.{label}="${{{arg}}}"' in runtime
    assert 'ELECTRICITY_BATTERY_REVISION="${REVISION}"' in runtime
    assert 'ELECTRICITY_BATTERY_VERSION="${VERSION}"' in runtime
    # The source links the package to the repository (its visibility comes from it).
    assert "org.opencontainers.image.source=" + '"https://github.com/' in runtime
    # The metadata comes last, so a new commit changes no layer of the libraries (D-059).
    assert runtime.index("ARG REVISION") > runtime.index("COPY --from=deps /opt/venv")
    cd = yaml.safe_load((ROOT / ".github" / "workflows" / "cd.yml").read_text())
    build = next(
        s for s in cd["jobs"]["publish"]["steps"] if "build-push-action" in str(s.get("uses"))
    )
    args = dict(line.split("=", 1) for line in build["with"]["build-args"].splitlines())
    assert args == {
        "REVISION": "${{ env.CHECKED }}",
        "VERSION": "${{ steps.names.outputs.version }}",
        "CREATED": "${{ steps.names.outputs.created }}",
    }


# ---------------------------------------------------------------- T-288


# T-288
def test_a_process_says_which_version_it_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(release.VERSION_ENV, raising=False)
    assert release.running_version(COMMIT) == "uv b2b4df2"
    assert release.running_version(f"{COMMIT}-dirty") == "uv b2b4df2"
    assert release.running_version("unknown") == "uv unknown"
    assert release.commit_of("uv b2b4df2") == "b2b4df2"
    assert release.commit_of("uv unknown") is None
    # Inside the image, the build wrote both.
    monkeypatch.setenv(release.VERSION_ENV, "2026-12-22-b2b4df2")
    assert release.running_version("unknown") == "2026-12-22-b2b4df2"
    monkeypatch.setenv(release.REVISION_ENV, COMMIT)
    assert git_commit(tmp_path / "not-a-checkout") == COMMIT
    monkeypatch.setenv(release.REVISION_ENV, "")
    assert git_commit(tmp_path / "not-a-checkout") == "unknown"
