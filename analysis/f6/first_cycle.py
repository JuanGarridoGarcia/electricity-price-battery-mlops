"""The first weekly training in the live flow (T-327, docs/retraining.md section 6).

The registry and the plans of the live flow are private, so the cycle is read from what the
flow itself writes: the lines of its steps in GitHub's log (versions, what each member was
fitted on, the version that made each plan) and the public page's API (when each plan was
made and what it earned). GitHub deletes the logs after 90 days, so the lines are kept with
the other results, in `decision/retraining/first_cycle/steps.json`:

    python analysis/f6/first_cycle.py save DATA_DIR evening=RUN next_morning=RUN   # needs gh
    python analysis/f6/first_cycle.py tables DATA_DIR

`before` is the evening whose version the new one replaced.
"""

import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

from electricity_battery.ingest.sources import UrllibHttp

REPOSITORY = "juangarridogarcia/electricity-price-battery-mlops"
SITE = "https://juangarridogarcia.github.io/electricity-price-battery-mlops"
FILE = Path("decision") / "retraining" / "first_cycle" / "steps.json"
PLANS = ("official", "fallback")
STEP = re.compile(r"Z (done|failed|skipped) +(\S+) +([\d.]+) s  (.*)$")
VERSION = re.compile(r"version (\d+) of ([\d-]+) \((.*)\)")
PART = re.compile(r"(\S+) fitted ([\d-]+) tuned ([\d-]+)")


def save(data_dir: Path, runs: dict[str, str]) -> Path:
    """Keep the step lines of `runs` (a name for each run and its number in GitHub)."""

    def ask(path: str) -> str:
        call = ["gh", "api", f"repos/{REPOSITORY}/actions/{path}"]
        return subprocess.run(call, check=True, capture_output=True, text=True).stdout  # noqa: S603

    kept: dict[str, Any] = {}
    for name, run in runs.items():
        jobs = json.loads(ask(f"runs/{run}/jobs"))["jobs"]
        job = next(j for j in jobs if j["name"].startswith(("morning", "evening")) and j["steps"])
        found = [m.groups() for line in ask(f"jobs/{job['id']}/logs").splitlines()
                 if (m := STEP.search(line))]  # fmt: skip
        kept[name] = {
            "run": int(run),
            "steps": {step: [outcome, float(s), text] for outcome, step, s, text in found},
        }
    path = data_dir / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept, indent=1) + "\n")
    return path


def day(text: str) -> str:
    found = date.fromisoformat(text)
    return f"{found.day} {found:%b}"


def registered(steps: dict[str, Any], plan: str) -> tuple[int, str, dict[str, tuple[str, str]]]:
    """The version an evening registered: number, its day, and each member's dates."""
    match = VERSION.search(steps[f"register-{plan}"][2])
    if match is None:
        raise ValueError(f"that evening registered no {plan} version")
    parts = {name: (fitted, tuned) for name, fitted, tuned in PART.findall(match[3])}
    return int(match[1]), match[2], parts


def training(data_dir: Path) -> list[list[str]]:
    """Each member of the version before and of the new one."""
    kept = json.loads((data_dir / FILE).read_text())
    rows = []
    for plan in PLANS:
        old, _, was = registered(kept["before"]["steps"], plan)
        new, _, now = registered(kept["evening"]["steps"], plan)
        rows += [
            [plan.capitalize(), f"`{name}`", f"{old}: {day(was[name][0])}",
             f"{new}: {day(fitted)}", day(tuned)]
            for name, (fitted, tuned) in now.items()
        ]  # fmt: skip
    return rows


def first_day(data_dir: Path) -> list[list[str]]:
    """The first plan of each new version: when it was made and what it earned."""
    kept = json.loads((data_dir / FILE).read_text())
    rows = []
    for plan in PLANS:
        match = re.search(r"plan of ([\d-]+) made with version (\d+)",
                          kept["next_morning"]["steps"][plan][2])  # fmt: skip
        if match is None:
            raise ValueError(f"that morning made no {plan} plan")
        delivery, version = match[1], match[2]
        answer = UrllibHttp().get(f"{SITE}/api/v1/days/{delivery}.json", {})
        found = json.loads(answer.body)
        euros, most = found["euros"][plan], found["max_euros"]
        rows.append([plan.capitalize(), version, day(delivery), found["plans_made"][plan][11:16],
                     f"{euros:.2f}", f"{100 * euros / most:.1f} %"])  # fmt: skip
    return rows


if __name__ == "__main__":
    action, folder, *pairs = sys.argv[1:]
    if action == "save":
        print(save(Path(folder), dict(pair.split("=") for pair in pairs)))
    else:
        for table in (training, first_day):
            print("\n".join("| " + " | ".join(row) + " |" for row in table(Path(folder))), "\n")
