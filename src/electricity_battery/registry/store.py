"""The forecasters' versions, aliases and history in MLflow's model registry (D-060, D-061).

One registered model per plan (`price-forecast-official`, `price-forecast-fallback`). Each
version is an MLflow pyfunc model folder: the pickled forecaster, its signature
(`signature.json`, the columns and types it reads) and the tags of `Forecaster.describe`
plus the data version, the commit and the package version. The store is the one of D-042
(`MLFLOW_TRACKING_URI`, by default SQLite in `DATA_DIR/mlflow`), so moving it elsewhere is a
matter of configuration (test T-171).

Versions are loaded only by alias or by number (test T-178). Every move of an alias, freeze,
unfreeze, kept version or removal is written to the registered model's tags (`move.000001`,
...) with who, when, why, from and to, so the history lives in the store and survives a
restart (test T-175). The pickles are read only from this store, which only this system
writes.
"""

import getpass
import json
import os
import pickle
import tempfile
import warnings
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from electricity_battery import __version__
from electricity_battery.backtest import probabilistic, tracking  # tracking: telemetry off
from electricity_battery.registry import rules
from electricity_battery.registry.forecaster import (
    MODEL_FORMAT,
    Forecaster,
    RegistryError,
)

with warnings.catch_warnings():
    # On import, MLflow 3.18 warns about the type hints of its own chat classes; nothing
    # here uses them (E-051). Imported after `tracking`, which turns the telemetry off.
    warnings.filterwarnings("ignore", message=".*inferred as AnyType.*", category=UserWarning)
    import mlflow.pyfunc
from mlflow.artifacts import download_artifacts
from mlflow.exceptions import MlflowException
from mlflow.models import ModelSignature
from mlflow.pyfunc.model import PythonModel, PythonModelContext
from mlflow.store.artifact.artifact_repository_registry import get_artifact_repository
from mlflow.tracking import MlflowClient
from mlflow.types import ColSpec, DataType, Schema

EXPERIMENT = "registry"
CHAMPION, CHALLENGER = "champion", "challenger"
ALIASES = (CHAMPION, CHALLENGER)
ARTIFACT = "forecaster"
PICKLE = "forecaster.pkl"
SIGNATURE = "signature.json"
FROZEN = "frozen"
MOVE = "move."


def model_name(plan: str) -> str:
    return f"price-forecast-{plan}"


def _mlflow_type(kind: str) -> DataType:
    """The MLflow type of a polars type, for the signature shown in MLflow's interface."""
    if kind.startswith(("Date", "Datetime")):
        return DataType.datetime
    named = {
        "Float64": DataType.double,
        "Float32": DataType.float,
        "Boolean": DataType.boolean,
        "String": DataType.string,
        "Int64": DataType.long,
        "UInt32": DataType.long,
    }
    other = DataType.integer if kind.startswith(("Int", "UInt")) else DataType.string
    return named.get(kind, other)


def mlflow_signature(forecaster: Forecaster) -> ModelSignature:
    """The signature in MLflow's terms (the registry's interface shows it). The check the
    system runs is `Forecaster.check`, on the exact polars types (test T-172)."""
    inputs = Schema([ColSpec(_mlflow_type(k), n, required=False)
                     for n, k in forecaster.schema.items()])  # fmt: skip
    outputs = Schema([ColSpec(DataType.double, c) for c in ("prediction", *probabilistic.COLUMNS)])
    return ModelSignature(inputs=inputs, outputs=outputs)


class ForecasterModel(PythonModel):
    """The MLflow face of a forecaster: `predict` takes the rows of the feature table of
    one plan (polars) and gives the forecast of every period."""

    forecaster: Forecaster
    # MLflow reads the type hints of `predict` to check inputs against them; it cannot read
    # a polars table, so that check is off and `Forecaster.check` does it (test T-172).
    _skip_type_hint_validation = True

    def load_context(self, context: PythonModelContext) -> None:
        with Path(context.artifacts["forecaster"]).open("rb") as handle:
            self.forecaster = pickle.load(handle)  # noqa: S301 (the project's own store only)

    def predict(
        self, context: PythonModelContext, model_input: Any, params: dict[str, Any] | None = None
    ) -> pl.DataFrame:
        if not isinstance(model_input, pl.DataFrame):
            raise RegistryError("a forecaster reads the rows of the feature table (polars)")
        return self.forecaster.predict(model_input)


# MLflow guesses a signature from the type hints of `predict`, cannot read a polars frame and
# warns under a filter of its own that no caller can turn off. The signature is given, so
# it gets no hints to read (E-051).
vars(ForecasterModel)["predict"].__annotations__ = {}


@dataclass(frozen=True)
class AutoResult:
    action: str  # promote, kept or challenger
    version: int
    gates: list[rules.Gate]
    reasons: list[str]


class Registry:
    """The registry of the store of `data_dir` (or `MLFLOW_TRACKING_URI`)."""

    def __init__(self, data_dir: Path, actor: str | None = None) -> None:
        self.data_dir = data_dir
        self.uri = tracking.tracking_uri(data_dir)
        if not os.environ.get("MLFLOW_TRACKING_URI"):
            # The default store is a SQLite file in the data folder (the folder of step 3.2).
            tracking.mlflow_dir(data_dir).mkdir(parents=True, exist_ok=True)
        self.client = MlflowClient(
            tracking_uri=self.uri, registry_uri=os.environ.get("MLFLOW_REGISTRY_URI", self.uri)
        )
        self.actor = actor or _user()

    # ------------------------------------------------------------ versions

    def _experiment(self) -> str:
        found = self.client.get_experiment_by_name(EXPERIMENT)
        if found is not None:
            return str(found.experiment_id)
        location = None  # a tracking server keeps the files where it is configured to
        if self.uri.startswith("sqlite:///"):  # files beside the database file
            artifacts = (Path(self.uri.removeprefix("sqlite:///")).parent / "artifacts").resolve()
            artifacts.mkdir(parents=True, exist_ok=True)
            location = artifacts.as_uri()
        return str(self.client.create_experiment(EXPERIMENT, artifact_location=location))

    def _ensure_model(self, plan: str) -> str:
        name = model_name(plan)
        try:
            self.client.get_registered_model(name)
        except MlflowException:
            self.client.create_registered_model(
                name, description=f"Price forecaster of the {plan} plan (D-060)"
            )
        return name

    def register(self, forecaster: Forecaster, *, data_version: str, commit: str) -> int:
        """Save `forecaster` as a new version of its plan's model and give its number. It
        is not promoted: that is `auto_promote` or `promote`."""
        name = self._ensure_model(forecaster.recipe.plan)
        run = self.client.create_run(
            self._experiment(),
            run_name=f"{name}-{forecaster.decision_day.isoformat()}",
            tags={"plan": forecaster.recipe.plan},
        )
        run_id = run.info.run_id
        with tempfile.TemporaryDirectory() as tmp:
            stored = Path(tmp) / PICKLE
            stored.write_bytes(pickle.dumps(forecaster, protocol=5))
            folder = Path(tmp) / ARTIFACT
            with warnings.catch_warnings():
                # MLflow asks for an input example and type hints it can read; the
                # signature is given and checked by `Forecaster.check` (E-051).
                # MLflow 3.18 still writes with `codecs.open`, which Python 3.14 deprecates.
                warnings.filterwarnings(
                    "ignore", message=".*input example was not provided.*", category=UserWarning
                )
                warnings.filterwarnings(
                    "ignore", message="codecs.open", category=DeprecationWarning
                )
                mlflow.pyfunc.save_model(
                    str(folder),
                    python_model=ForecasterModel(),
                    artifacts={"forecaster": str(stored)},
                    pip_requirements=[f"electricity-battery=={__version__}"],
                    signature=mlflow_signature(forecaster),
                )
            (folder / SIGNATURE).write_text(json.dumps(dict(forecaster.schema), indent=1))
            size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
            self.client.log_artifacts(run_id, str(folder), ARTIFACT)
        self.client.set_terminated(run_id)
        tags = {
            **forecaster.describe(),
            "data_version": data_version,
            "commit": commit,
            "package": __version__,
            "size_bytes": str(size),
        }
        version = self.client.create_model_version(
            name, f"{run.info.artifact_uri}/{ARTIFACT}", run_id=run_id, tags=tags
        )
        return int(version.version)

    def versions(self, plan: str) -> dict[int, Any]:
        """Every version of the plan's model by number (none is "the latest")."""
        try:
            found = self.client.search_model_versions(f"name = '{model_name(plan)}'")
        except MlflowException:  # pragma: no cover (an empty store answers with no rows)
            return {}
        return {int(v.version): v for v in found}

    def tags(self, plan: str, version: int) -> dict[str, str]:
        found = self.client.get_model_version(model_name(plan), str(version))
        return dict(found.tags)

    def alias(self, plan: str, alias: str) -> int | None:
        try:
            found = self.client.get_model_version_by_alias(model_name(plan), alias)
        except MlflowException:
            return None
        return int(found.version)

    def load(
        self, plan: str, *, alias: str | None = None, version: int | None = None
    ) -> Forecaster:
        """The forecaster of a version named by alias or number: the only way the system
        loads one (test T-178). A version of another model format is refused (T-179)."""
        name = model_name(plan)
        if (alias is None) == (version is None):
            raise RegistryError("name a version by alias or by number, not both and not none")
        try:
            if alias is not None:
                if alias not in ALIASES:
                    raise RegistryError(f"unknown alias {alias!r}; the aliases are {ALIASES}")
                found = self.client.get_model_version_by_alias(name, alias)
            else:
                found = self.client.get_model_version(name, str(version))
        except MlflowException as error:
            raise RegistryError(f"{name} has no version {alias or version}") from error
        fmt = found.tags.get("model_format")
        if fmt != str(MODEL_FORMAT):
            raise RegistryError(
                f"{name} version {found.version} was saved in model format {fmt}; this code "
                f"reads format {MODEL_FORMAT}: register a new version"
            )
        with tempfile.TemporaryDirectory() as tmp:
            local = download_artifacts(artifact_uri=found.source, dst_path=tmp,
                                       tracking_uri=self.uri)  # fmt: skip
            model = mlflow.pyfunc.load_model(local)
            wrapper = model.unwrap_python_model()
        forecaster: Forecaster = wrapper.forecaster
        return forecaster

    # ------------------------------------------------------------ history and aliases

    def moves(self, plan: str) -> list[dict[str, Any]]:
        """The history of the plan's model, oldest first."""
        try:
            found = self.client.get_registered_model(model_name(plan))
        except MlflowException:
            return []
        keys = sorted(k for k in found.tags if k.startswith(MOVE))
        return [json.loads(found.tags[k]) for k in keys]

    def record(self, plan: str, action: str, to: int | None, came_from: int | None,
                why: str) -> None:  # fmt: skip
        name = self._ensure_model(plan)
        number = len(self.moves(plan)) + 1
        entry = {
            "action": action,
            "to": to,
            "from": came_from,
            "why": why,
            "by": self.actor,
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        self.client.set_registered_model_tag(name, f"{MOVE}{number:06d}", json.dumps(entry))

    def frozen(self, plan: str) -> bool:
        try:
            found = self.client.get_registered_model(model_name(plan))
        except MlflowException:
            return False
        return bool(found.tags.get(FROZEN) == "true")

    def _set_frozen(self, plan: str, value: bool, why: str) -> None:
        name = self._ensure_model(plan)
        self.client.set_registered_model_tag(name, FROZEN, "true" if value else "false")
        self.record(plan, rules.FREEZE if value else rules.UNFREEZE, None, None, why)

    def unfreeze(self, plan: str, why: str) -> None:
        """Let new versions be promoted on their own again (after a rollback)."""
        self._set_frozen(plan, False, why)

    def promote(self, plan: str, version: int, why: str) -> None:
        """Make `version` the champion (by the rules, or by hand)."""
        if version not in self.versions(plan):
            raise RegistryError(f"{model_name(plan)} has no version {version}")
        before = self.alias(plan, CHAMPION)
        self.client.set_registered_model_alias(model_name(plan), CHAMPION, str(version))
        if self.alias(plan, CHALLENGER) == version:
            self.client.delete_registered_model_alias(model_name(plan), CHALLENGER)
        self.record(plan, rules.PROMOTE, version, before, why)

    def set_challenger(self, plan: str, version: int, why: str) -> None:
        before = self.alias(plan, CHALLENGER)
        self.client.set_registered_model_alias(model_name(plan), CHALLENGER, str(version))
        self.record(plan, rules.CHALLENGER, version, before, why)

    def rollback(self, plan: str, why: str) -> int:
        """Back to the champion before the current one, and freeze the plan's automatic
        promotion until `unfreeze` (D-061, test T-175)."""
        current = self.alias(plan, CHAMPION)
        target = rules.rollback_target(self.moves(plan), set(self.versions(plan)))
        if current is None or target is None:
            raise RegistryError(f"{model_name(plan)} has no earlier champion to go back to")
        self.client.set_registered_model_alias(model_name(plan), CHAMPION, str(target))
        self.record(plan, rules.ROLLBACK, target, current, why)
        self._set_frozen(plan, True, f"rollback: {why}")
        return target

    # ------------------------------------------------------------ clean-up

    def remove(self, plan: str, version: int, why: str) -> None:
        """Delete a version and its files (never the champion or the challenger)."""
        if version in (self.alias(plan, CHAMPION), self.alias(plan, CHALLENGER)):
            raise RegistryError(f"version {version} holds an alias: it cannot be removed")
        found = self.client.get_model_version(model_name(plan), str(version))
        run = self.client.get_run(str(found.run_id))
        repository = get_artifact_repository(run.info.artifact_uri)
        repository.delete_artifacts(ARTIFACT)  # type: ignore[no-untyped-call]
        self.client.delete_model_version(model_name(plan), str(version))
        self.client.delete_run(str(found.run_id))
        self.record(plan, rules.REMOVED, version, None, why)

    def cleanup(self, plan: str, today: date, keep_days: int = rules.KEEP_DAYS) -> list[int]:
        """Remove the versions older than `keep_days` but the champion, the challenger and
        the versions a rollback went back to (test T-177)."""
        found = self.versions(plan)
        days = {v: date.fromisoformat(m.tags["decision_day"]) for v, m in found.items()}
        protected = {self.alias(plan, CHAMPION), self.alias(plan, CHALLENGER)} - {None}
        keep = {v for v in protected if v is not None} | rules.pinned(self.moves(plan))
        removed = rules.to_remove(days, today, keep, keep_days)
        for version in removed:
            self.remove(plan, version, f"clean-up: older than {keep_days} days")
        return removed

    def status(self, plan: str) -> dict[str, Any]:
        return {
            "model": model_name(plan),
            CHAMPION: self.alias(plan, CHAMPION),
            CHALLENGER: self.alias(plan, CHALLENGER),
            FROZEN: self.frozen(plan),
            "versions": sorted(self.versions(plan)),
            "moves": self.moves(plan)[-5:],
        }


def auto_promote(registry: Registry, plan: str, version: int, rows: pl.DataFrame) -> AutoResult:
    """The automatic promotion of D-061 for a newly registered `version`, checked on the
    rows of its next day (test T-174)."""
    new = registry.tags(plan, version)
    champion_version = registry.alias(plan, CHAMPION)
    if registry.frozen(plan):
        why = "the plan is frozen since a rollback: `registry unfreeze` lets it move again"
        registry.record(plan, rules.KEPT, version, champion_version, why)
        return AutoResult(rules.KEPT, version, [], [why])
    if champion_version is not None and not rules.same_recipe(
        new, registry.tags(plan, champion_version)
    ):
        why = "another recipe or model format than the champion's: waits as challenger"
        registry.set_challenger(plan, version, why)
        return AutoResult(rules.CHALLENGER, version, [], [why])
    champion = registry.load(plan, alias=CHAMPION) if champion_version is not None else None
    results = rules.gates(lambda: registry.load(plan, version=version), champion, rows)
    if rules.passed(results):
        registry.promote(plan, version, "automatic: every gate passed")
        return AutoResult(rules.PROMOTE, version, results, [])
    reasons = [f"{g.name}: {g.detail}" for g in results if not g.passed]
    registry.record(plan, rules.KEPT, version, champion_version, "; ".join(reasons))
    return AutoResult(rules.KEPT, version, results, reasons)


def promote_challenger(
    registry: Registry, plan: str, evidence: rules.ChallengerEvidence
) -> tuple[str, list[str]]:
    """Apply the challenger's rule (D-068): promote it when the evidence says so."""
    challenger = registry.alias(plan, CHALLENGER)
    if challenger is None:
        return "keep", ["there is no challenger"]
    verdict, reasons = rules.challenger_verdict(evidence)
    if verdict == "promote":
        registry.promote(plan, challenger, "automatic: the challenger met the rules of D-068")
    return verdict, reasons


def _user() -> str:
    try:
        return getpass.getuser()
    except KeyError, OSError:  # pragma: no cover (a container user with no name)
        return "unknown"
