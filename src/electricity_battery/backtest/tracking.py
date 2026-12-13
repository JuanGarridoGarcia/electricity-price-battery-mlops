"""Every backtest run in MLflow (D-042): one place to compare runs side by side.

The run folders of the engine (`DATA_DIR/backtests/<run id>`) stay the source of truth;
MLflow is an index of them. Each run is logged with its parameters (the spec), tags (run id,
data version, commit, use and leak audit), metrics (the summary, overall and by segment)
and the files spec.json, summary.json and audit.json (test T-109). Logging the same run
twice keeps one, and `rebuild` remakes the whole store from the folders (test T-110).

The store is SQLite inside `DATA_DIR/mlflow`, never in the repository: `make mlflow-ui`
shows it in the browser. `MLFLOW_TRACKING_URI` points elsewhere if needed.
"""

import json
import os
import re
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

# MLflow prints a hint for coding assistants on import; it means nothing to a person here.
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
# MLflow 3 sends usage data to its makers by default; this system shares nothing (T-181).
os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"

from mlflow.entities import Metric, Param
from mlflow.tracking import MlflowClient

EXPERIMENT = "backtest"
RUN_ID_TAG = "backtest_run_id"
ARTIFACTS = ("spec.json", "summary.json", "audit.json")
SEGMENTS = ("by_half", "by_resolution", "by_regime")
# Numbers of the summary that are not errors but still worth comparing.
RUN_NUMBERS = ("seconds", "fits", "days_without_training")


def mlflow_dir(data_dir: Path) -> Path:
    return data_dir / "mlflow"


def tracking_uri(data_dir: Path) -> str:
    """`MLFLOW_TRACKING_URI`, or the SQLite file in the store folder."""
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if uri:
        return uri
    return f"sqlite:///{(mlflow_dir(data_dir) / 'mlflow.db').resolve()}"


def _key(text: str) -> str:
    """A metric name MLflow accepts and a person can read: spaces become underscores."""
    return re.sub(r"[^0-9A-Za-z_\-./]", "_", text)


def _numbers(prefix: str, values: Mapping[str, Any]) -> Iterator[tuple[str, float]]:
    for name, value in sorted(values.items()):
        if isinstance(value, bool) or not isinstance(value, int | float):
            continue
        yield _key(f"{prefix}{name}"), float(value)


def metrics_of(summary: Mapping[str, Any]) -> dict[str, float]:
    """The numbers of a summary as MLflow metrics: `mae`, `interval_80`, ... for the whole
    run and `by_half.2025-H1.mae`, ... for each segment. Empty values are left out."""
    out = dict(_numbers("", summary["overall"]))
    for segment in SEGMENTS:
        for key, values in sorted(summary.get(segment, {}).items()):
            out.update(_numbers(f"{segment}.{key}.", values))
    for name in RUN_NUMBERS:
        if isinstance(summary.get(name), int | float):
            out[name] = float(summary[name])
    return out


def params_of(spec: Mapping[str, Any]) -> dict[str, str]:
    """The spec as MLflow parameters; the recipe's own settings go as `params.<name>`."""
    out = {k: str(v) for k, v in spec.items() if k != "params"}
    for name, value in sorted(spec.get("params", {}).items()):
        out[f"params.{name}"] = json.dumps(value) if not isinstance(value, str) else value
    return out


def tags_of(summary: Mapping[str, Any]) -> dict[str, str]:
    spec = summary["spec"]
    audit = summary.get("leak_audit") or {}
    return {
        RUN_ID_TAG: str(summary["run_id"]),
        "mlflow.runName": str(summary["run_id"]),
        "recipe": str(spec["recipe"]),
        "plan": str(spec["plan"]),
        "period": str(spec["period"]),
        "data_version": str(spec["data_version"]),
        "commit": str(spec["commit"]),
        "use": str(summary.get("use", "")),
        "leak_audit": str(audit.get("result", "not run")),
    }


def _experiment(client: MlflowClient, data_dir: Path) -> str:
    found = client.get_experiment_by_name(EXPERIMENT)
    if found is not None:
        return str(found.experiment_id)
    artifacts = (mlflow_dir(data_dir) / "artifacts").resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    return str(client.create_experiment(EXPERIMENT, artifact_location=artifacts.as_uri()))


def _client(data_dir: Path) -> MlflowClient:
    mlflow_dir(data_dir).mkdir(parents=True, exist_ok=True)
    return MlflowClient(tracking_uri=tracking_uri(data_dir))


def find(client: MlflowClient, experiment: str, run_id: str) -> list[Any]:
    """The MLflow runs logged for a backtest run id."""
    return list(client.search_runs([experiment], filter_string=f"tags.{RUN_ID_TAG} = '{run_id}'"))


def log_run(folder: Path, data_dir: Path) -> str:
    """Log the run in `folder` (its summary.json must exist) and give its MLflow run id.
    A run already logged in full is left as it is; one cut half way is logged again
    (test T-109)."""
    summary = json.loads((folder / "summary.json").read_text())
    tags = tags_of(summary)
    metrics = metrics_of(summary)
    params = params_of(summary["spec"])
    client = _client(data_dir)
    experiment = _experiment(client, data_dir)
    for found in find(client, experiment, str(summary["run_id"])):
        if found.info.status == "FINISHED":
            return str(found.info.run_id)
        client.delete_run(found.info.run_id)
    run = client.create_run(experiment, tags=tags, run_name=tags["mlflow.runName"])
    mlflow_id = str(run.info.run_id)
    now = int(time.time() * 1000)
    client.log_batch(
        mlflow_id,
        metrics=[Metric(k, v, now, 0) for k, v in metrics.items()],
        params=[Param(k, v) for k, v in params.items()],
    )
    for name in ARTIFACTS:
        if (folder / name).exists():
            client.log_artifact(mlflow_id, str(folder / name))
    client.set_terminated(mlflow_id)
    return mlflow_id


def rebuild(runs_root: Path, data_dir: Path) -> list[str]:
    """Log every finished run folder under `runs_root` (test T-110); runs already in the
    store are kept. Gives the backtest run ids it holds."""
    done = []
    for folder in sorted(p for p in runs_root.iterdir() if (p / "summary.json").exists()):
        log_run(folder, data_dir)
        done.append(folder.name)
    return done
