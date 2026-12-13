"""Coverage sees everything that runs (D-049): parallel work stays in the test's process
(T-128), and every module of the package imports, here and inside the image (T-129)."""

import importlib
import os
import pkgutil
import warnings

import joblib  # type: ignore[import-untyped]
import pytest

import electricity_battery


def _pid() -> int:
    return os.getpid()


def _warns() -> None:
    warnings.warn("inside a parallel task", UserWarning, stacklevel=1)


# T-128
def test_t128_parallel_work_runs_in_the_tests_own_process() -> None:
    pids = joblib.Parallel(n_jobs=4)(joblib.delayed(_pid)() for _ in range(8))
    assert set(pids) == {os.getpid()}


# T-128
def test_t128_a_warning_inside_parallel_work_fails_like_any_other() -> None:
    with pytest.raises(UserWarning, match="inside a parallel task"):
        joblib.Parallel(n_jobs=2)(joblib.delayed(_warns)() for _ in range(2))


def modules() -> list[str]:
    """Every module of the package but `__main__`, which runs the command line on import."""
    found = pkgutil.walk_packages(electricity_battery.__path__, f"{electricity_battery.__name__}.")
    return sorted(m.name for m in found if not m.name.endswith(".__main__"))


# T-129
@pytest.mark.image
def test_t129_every_module_of_the_package_imports() -> None:
    names = modules()
    assert len(names) >= 35  # the whole package, not an empty walk
    for name in names:
        importlib.import_module(name)
