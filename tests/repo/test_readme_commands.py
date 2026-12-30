"""The commands of the README for someone who has only what it says (step 8.1): T-387 and
T-388. Both come from following it on an empty folder (E-107)."""

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from electricity_battery import cli
from electricity_battery.ingest import pipeline
from electricity_battery.ingest.sources import SourceError

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text()
MAKEFILE = (ROOT / "Makefile").read_text()
KEY = re.compile(r"\b[A-Z]+_API_TOKEN\b")


# T-387
def test_t387_the_key_written_in_the_env_file_reaches_the_command(tmp_path: Path) -> None:
    """The real Makefile and the real uv, with a stand-in for the program: it says whether the
    key it got is the expected one, never the key."""
    shutil.copy(ROOT / "Makefile", tmp_path)
    program = tmp_path / "bin" / "electricity-battery"
    program.parent.mkdir()
    program.write_text(
        "#!/bin/sh\n"
        'case "$ESIOS_API_TOKEN" in\n'
        '  made-up-in-the-file) echo "key: file" ;;\n'
        '  made-up-in-the-shell) echo "key: shell" ;;\n'
        '  *) echo "key: none" ;;\n'
        "esac\n"
    )
    program.chmod(0o755)
    # VIRTUAL_ENV would put the real program before the stand-in.
    # MAKELEVEL, set inside `make check`, would add lines of make to the output.
    leave = {"MAKEFLAGS", "MAKELEVEL", "VIRTUAL_ENV"}
    clean = {k: v for k, v in os.environ.items() if not KEY.fullmatch(k) and k not in leave}
    clean["PATH"] = f"{program.parent}:{clean['PATH']}"

    def said(shell: dict[str, str]) -> str:
        done = subprocess.run(
            ["make", "backfill", "FROM=2014-01-01", "TO=2014-01-02"],
            cwd=tmp_path, env={**clean, **shell}, capture_output=True, text=True, timeout=60,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr
        assert "made-up" not in done.stdout + done.stderr  # the key is never shown
        return done.stdout.splitlines()[-1]

    assert said({}) == "key: none"  # without the file everything works as before
    (tmp_path / ".env").write_text("ESIOS_API_TOKEN=made-up-in-the-file\nENTSOE_API_TOKEN=\n")
    assert said({}) == "key: file"
    assert said({"ESIOS_API_TOKEN": "made-up-in-the-shell"}) == "key: shell"


# ---------------------------------------------------------------- T-388


def commands_of(readme: str) -> list[str]:
    """The `make` commands of its blocks of code, without their comments."""
    blocks = re.findall(r"```bash\n(.*?)```", readme, re.DOTALL)
    lines = [line.partition("#")[0].strip() for block in blocks for line in block.splitlines()]
    return [line for line in lines if line.startswith("make ")]


def recipe_of(makefile: str, target: str) -> str | None:
    found = re.search(rf"^{re.escape(target)}:[^\n]*\n((?:\t[^\n]*\n)*)", makefile, re.MULTILINE)
    return found[1] if found else None


def program_lines(command: str) -> list[list[str]]:
    """What `make` would run of the project's program, without running it."""
    done = subprocess.run(
        ["make", "-n", *shlex.split(command)[1:], "UV="],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
    lines = [shlex.split(line) for line in done.stdout.splitlines()]
    name = "electricity-battery"
    return [line[line.index(name) + 1 :] for line in lines if name in line]


def readme_problems(readme: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    found = []
    named = set(KEY.findall(readme))
    for command in commands_of(readme):
        target, *settings = shlex.split(command)[1:]
        recipe = recipe_of(MAKEFILE, target)
        if recipe is None:
            found.append(f"{command}: there is no such command")
            continue
        for setting in settings:
            # SOURCE reaches the recipe through SOURCE_FLAGS.
            name = setting.partition("=")[0]
            if f"$({name}" not in recipe and f"$({name}_" not in recipe:
                found.append(f"{command}: {name} does nothing")
        for arguments in program_lines(command):
            try:
                args = cli._parser().parse_args(arguments)
            except SystemExit:
                found.append(f"{command}: the program refuses {arguments}")
                continue
            if args.command != "backfill":
                continue
            with monkeypatch.context() as shell:
                for key in ("ESIOS_API_TOKEN", "ENTSOE_API_TOKEN"):
                    shell.setenv(key, "made-up" if key in named else "")
                try:
                    cli._clients(tuple(args.source or pipeline.SOURCES))
                except SourceError as error:
                    found.append(f"{command}: {error}")
    return found


# T-388
def test_t388_the_commands_of_the_readme_exist_and_ask_only_for_the_keys_it_names(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = commands_of(README)
    assert {"make install", "make check"} <= set(commands)
    assert any(command.startswith("make backfill ") for command in commands)
    assert readme_problems(README, monkeypatch) == []
    # The rule can fail: as it was (E-107), and with a command, an option or a value that is not.
    backfill = "make backfill FROM=2014-01-01 TO=2014-01-02"
    for wrong, said in (
        (f"ESIOS_API_TOKEN\n```bash\n{backfill}\n```", "ENTSOE_API_TOKEN is not set"),
        (f'```bash\n{backfill} SOURCE="omie esios"\n```', "ESIOS_API_TOKEN is not set"),
        ("```bash\nmake everything\n```", "there is no such command"),
        ("```bash\nmake clean-data YEAR=2020\n```", "YEAR does nothing"),
        ("```bash\nmake backtest RECIPE=magic PERIOD=validation\n```", "the program refuses"),
    ):
        problems = readme_problems(wrong, monkeypatch)
        assert len(problems) == 1, problems
        assert said in problems[0]
    capsys.readouterr()  # what the program says of the wrong ones
