"""T-19: PyTorch is the CPU build, and nothing of CUDA is locked.

The CUDA build of PyTorch pulls `nvidia-*` packages of several GB. The CPU build comes
from PyTorch's own index (`[tool.uv.sources]` in `pyproject.toml`).
"""

import tomllib
from pathlib import Path

import pytest
import torch

LOCK = Path(__file__).resolve().parents[2] / "uv.lock"
CUDA_PREFIXES = ("nvidia-", "cuda-", "triton")


def cuda_packages(names: list[str]) -> list[str]:
    """Locked package names that belong to the CUDA build of PyTorch."""
    return sorted(name for name in names if name.startswith(CUDA_PREFIXES))


# T-19
@pytest.mark.image
def test_torch_is_the_cpu_build() -> None:
    a = torch.tensor([[1.0, 2.0], [3.0, 4.0]])
    b = torch.tensor([[0.0, 1.0], [1.0, 0.0]])

    assert torch.equal(a @ b, torch.tensor([[2.0, 1.0], [4.0, 3.0]]))
    assert torch.version.cuda is None
    assert not torch.backends.cuda.is_built()  # type: ignore[no-untyped-call]


def test_no_cuda_package_is_locked() -> None:
    names = [package["name"] for package in tomllib.loads(LOCK.read_text())["package"]]

    assert "torch" in names
    assert cuda_packages(names) == []
    assert cuda_packages(["torch", "nvidia-cublas-cu12", "numpy"]) == ["nvidia-cublas-cu12"]
