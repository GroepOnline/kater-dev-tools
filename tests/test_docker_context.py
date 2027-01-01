"""Production build context permits declared COPY inputs, not local operator state."""

import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _patterns() -> list[str]:
    return [
        line.strip()
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]


def _local_copy_inputs() -> set[str]:
    sources = set()
    for line in (ROOT / "Dockerfile").read_text().splitlines():
        if not line.startswith("COPY "):
            continue
        args = shlex.split(line)[1:]
        if any(arg.startswith("--from=") for arg in args):
            continue
        sources.update(arg for arg in args[:-1] if not arg.startswith("--"))
    return sources


def test_context_admits_every_local_copy_input() -> None:
    patterns = _patterns()
    assert patterns[0] == "**", "unrelated repository files must not enter the context"
    assert "!Dockerfile" in patterns
    sources = _local_copy_inputs()
    assert sources, "Dockerfile must have local build inputs"
    for source in sources:
        assert (ROOT / source).exists(), f"missing declared build input {source}"
        assert f"!{source}" in patterns, f"build context omitted {source}"
        if (ROOT / source).is_dir():
            assert f"!{source}/**" in patterns, f"build context omitted children of {source}"


def test_recursive_local_state_exclusions_follow_copy_allowlist() -> None:
    patterns = _patterns()
    last_allow = max(i for i, pattern in enumerate(patterns) if pattern.startswith("!"))
    for pattern in (
        "**/.env",
        "**/.env.*",
        "**/*.env",
        "**/*.env.*",
        "**/broker-token",
        "**/.kater/**",
        "**/.venv/**",
        "**/__pycache__/**",
        "**/node_modules/**",
        "**/*.key",
        "**/*.pem",
        "**/*.p12",
        "**/*.sqlite",
        "**/*.sqlite3-*",
        "**/*.db",
        "**/*.db-*",
    ):
        assert pattern in patterns, f"missing exclusion for {pattern}"
        assert patterns.index(pattern) > last_allow, f"{pattern} may be re-included by COPY rules"
