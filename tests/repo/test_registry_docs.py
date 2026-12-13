"""T-184: docs/registry.md explains the rollback procedure, and every command it shows is a
command the CLI accepts, so that the page cannot drift from the code. Every action of the
`registry` command is shown at least once."""

import argparse
import shlex
from pathlib import Path

import pytest

from electricity_battery import cli

DOC = Path(__file__).resolve().parents[2] / "docs" / "registry.md"
PROGRAM = "electricity-battery"


def shown_commands() -> list[list[str]]:
    """Every command line of the page's bash blocks, without the program name."""
    lines, inside = [], False
    for line in DOC.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text.startswith("```"):
            inside = text == "```bash"
            continue
        if inside and text.startswith(PROGRAM):
            lines.append(shlex.split(text)[1:])
    return lines


def registry_actions() -> set[str]:
    parser = cli._parser()
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    registry = commands.choices["registry"]
    actions = next(a for a in registry._actions if isinstance(a, argparse._SubParsersAction))
    return set(actions.choices)


# T-184
def test_t184_every_command_on_the_page_is_accepted_by_the_cli() -> None:
    commands = shown_commands()
    assert len(commands) >= 8
    parser = cli._parser()
    for command in commands:
        try:
            parser.parse_args(command)
        except SystemExit:
            pytest.fail(f"the CLI refuses: {' '.join(command)}")


# T-184
def test_t184_the_page_shows_every_registry_action_and_the_rollback_procedure() -> None:
    shown = {c[1] for c in shown_commands() if c[0] == "registry"}
    assert shown == registry_actions()
    text = DOC.read_text(encoding="utf-8")
    procedure = text.split("### Rollback procedure", 1)[1].split("\n### ", 1)[0]
    order = [procedure.index(f"registry {step}") for step in ("status", "rollback", "unfreeze")]
    assert order == sorted(order), "status, then rollback, then unfreeze"
    assert "freezes" in procedure
