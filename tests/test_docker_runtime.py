"""Container build contract: use the same supported interpreter and frozen lock in both stages."""

import re
import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet

ROOT = Path(__file__).resolve().parents[1]


def _dockerfile() -> str:
    return (ROOT / "Dockerfile").read_text()


def test_builder_and_runtime_share_supported_python() -> None:
    dockerfile = _dockerfile()
    configured = re.search(
        r"^ARG PYTHON_IMAGE=python:([0-9.]+)-slim@sha256:[0-9a-f]{64}$",
        dockerfile,
        re.M,
    )
    direct_images = re.findall(r"^FROM python:([0-9.]+)-slim(?: AS \w+)?$", dockerfile, re.M)
    if configured:
        versions = [configured.group(1)] * len(
            re.findall(r"^FROM \$\{PYTHON_IMAGE\}(?: AS \w+)?$", dockerfile, re.M)
        )
    else:
        versions = direct_images
    assert len(versions) == 2, "builder and runtime must both declare the Python image"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    for version in versions:
        assert SpecifierSet(project["requires-python"]).contains(version), (
            f"Python {version} is outside pyproject's supported runtime"
        )
        assert SpecifierSet(lock["requires-python"]).contains(version), (
            f"Python {version} is outside the frozen lock's supported runtime"
        )
    assert versions[0] == versions[1], "the venv must use the same interpreter in both stages"
    assert configured is not None, "share one base-image pin across both stages"


def test_image_dependency_layers_use_frozen_production_lock() -> None:
    dockerfile = _dockerfile()
    commands = re.findall(r"^RUN uv sync ([^\n]+)$", dockerfile, re.M)
    assert len(commands) == 2
    for command in commands:
        assert "--frozen" in command.split()
        assert "--no-dev" in command.split()
    assert "--no-install-project" in commands[0].split()
    assert "--no-install-project" not in commands[1].split()
    assert dockerfile.index("RUN uv sync") < dockerfile.index("COPY src ./src")
    assert re.search(
        r"^COPY --from=ghcr.io/astral-sh/uv:\d+\.\d+\.\d+@sha256:[0-9a-f]{64} /uv ",
        dockerfile,
        re.M,
    )


def test_runtime_uv_does_not_sync_on_read_only_root() -> None:
    dockerfile = _dockerfile()
    runtime = dockerfile.split("FROM ", 2)[-1]
    assert "ENV UV_NO_SYNC=1" in runtime
    assert "ENV UV_CACHE_DIR=/tmp/uv-cache" in runtime
    assert "USER kater" in runtime
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "read_only: true" in compose
    assert "tmpfs:\n      - /tmp" in compose
