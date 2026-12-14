"""Regression coverage for the CI/CD workflow and packaging bumps in this PR.

Mirrors the plain-text-assertion convention established in
``test_ci_dependabot_policy.py``: workflow YAML is read as text and checked
for specific pinned versions/flags rather than executed, since these files
only run inside GitHub Actions.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github/workflows"
CI = WORKFLOWS / "ci.yml"
AUTOMERGE = WORKFLOWS / "automerge.yml"
RELEASE = WORKFLOWS / "release.yml"
NO_ORG_LEAK = WORKFLOWS / "no-org-leak.yml"
AGENT_TASTE = WORKFLOWS / "agent-taste-eval.yml"
DESIGN_SYSTEM = WORKFLOWS / "design-system-contract.yml"

HOSTED_RUNNER = re.compile(
    r"^\s*runs-on:\s*.*(ubuntu-latest|macos-latest|windows-latest)",
    re.MULTILINE,
)
UBUNTU_LATEST = "runs-on: ubuntu-latest"
FLEET_PR_OR_HEAVY = (
    "runs-on: ${{ github.event_name == 'pull_request' && "
    'fromJSON(\'["self-hosted","Linux","X64","pr-isolated"]\') || '
    'fromJSON(\'["self-hosted","Linux","X64","heavy"]\') }}'
)
FLEET_HEAVY = "runs-on: [self-hosted, Linux, X64, heavy]"
COMPANY_CONTROL = "runs-on: [self-hosted, Linux, X64, company-control]"
COMPANY_CONTROL_WF = WORKFLOWS / "company-control-deploy.yml"
PYPROJECT = ROOT / "pyproject.toml"
E2E_MCP = ROOT / "scripts/e2e-mcp.sh"

KATER_CHECKOUT_SHA = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
GITHUB_SCRIPT_SHA = "actions/github-script@3a2844b7e9c422d3c10d287c895573f7108da1b3"
SETUP_UV_V10_4_2 = "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2"
SETUP_UV_V10_4_0 = "astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d # v10.4.0"
SETUP_UV_V10_3_3 = "astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2 # v10.3.3"
SETUP_UV_V10_3_0 = "astral-sh/setup-uv@1c37ad07a6a961277cf70c0d37d6f313000f5884 # v10.3.0"
SETUP_UV_V10_1 = "astral-sh/setup-uv@bec219d24cd3e171d82865faccec33120bb574f4 # v10.1.0"
SETUP_UV_V10_0 = "astral-sh/setup-uv@20cfd1bf945f4377ade1205e4dbc17946fc9a30d"


def _job_block(text: str, job: str, next_job: str) -> str:
    return text.split(f"  {job}:\n", 1)[1].split(f"\n  {next_job}:\n", 1)[0]


HOSTED_CONCURRENCY_CANCEL = (
    "concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n  cancel-in-progress: true"
)


def test_public_workflows_use_ubuntu_latest() -> None:
    for path in (CI, AUTOMERGE, NO_ORG_LEAK, DESIGN_SYSTEM, AGENT_TASTE, RELEASE):
        text = path.read_text(encoding="utf-8")
        assert UBUNTU_LATEST in text, path.name
        assert FLEET_PR_OR_HEAVY not in text, path.name
        assert FLEET_HEAVY not in text, path.name
    assert CI.read_text(encoding="utf-8").count(UBUNTU_LATEST) == 11


def test_company_control_deploy_stays_on_private_fleet() -> None:
    text = COMPANY_CONTROL_WF.read_text(encoding="utf-8")
    assert COMPANY_CONTROL in text
    assert HOSTED_RUNNER.search(text) is None
    assert text.count("concurrency:") == 1
    assert "cancel-in-progress: false" in text


def test_company_control_deploy_is_manual_dispatch_only() -> None:
    """A merge to main must not start a production deploy on its own."""
    text = COMPANY_CONTROL_WF.read_text(encoding="utf-8")
    assert "workflow_run" not in text
    on_block = text.split("\njobs:", 1)[0]
    assert "workflow_dispatch:" in on_block
    sha_block = on_block.split("sha:", 1)[1]
    assert "required: true" in sha_block
    assert "if: github.event_name == 'workflow_dispatch'" in text
    assert "REQUESTED_DEPLOY_SHA: ${{ inputs.sha }}" in text
    assert "environment: production" in text


def test_lint_guards_cancel_superseded_runs() -> None:
    for path in (DESIGN_SYSTEM, NO_ORG_LEAK):
        text = path.read_text(encoding="utf-8")
        assert text.count("concurrency:") == 1, path.name
        assert HOSTED_CONCURRENCY_CANCEL in text, path.name


def test_release_does_not_cancel_in_progress() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    assert text.count("concurrency:") == 1
    assert "cancel-in-progress: false" in text


def test_setup_uv_is_pinned_to_v10_4_2() -> None:
    for path in (CI, NO_ORG_LEAK, AGENT_TASTE, RELEASE):
        text = path.read_text(encoding="utf-8")
        assert SETUP_UV_V10_4_2 in text, path.name
        assert SETUP_UV_V10_4_0 not in text, path.name
        assert SETUP_UV_V10_3_3 not in text, path.name
        assert SETUP_UV_V10_3_0 not in text, path.name
        assert SETUP_UV_V10_1 not in text, path.name
        assert SETUP_UV_V10_0 not in text, path.name
    assert CI.read_text(encoding="utf-8").count(SETUP_UV_V10_4_2) == 9


def test_ci_upload_artifacts_expire_after_seven_days() -> None:
    text = CI.read_text(encoding="utf-8")
    assert text.count("retention-days: 7") == 2
    acceptance = _job_block(text, "computer-acceptance", "e2e")
    coverage = _job_block(text, "coverage", "gate")
    assert "retention-days: 7" in acceptance
    assert "retention-days: 7" in coverage


def test_automerge_uses_github_script_v9() -> None:
    text = AUTOMERGE.read_text(encoding="utf-8")
    # v9, pinned by commit SHA rather than by a mutable tag.
    assert text.count(f"{GITHUB_SCRIPT_SHA} # v9") == 2
    assert "actions/github-script@v" not in text


def test_ci_runs_full_python_jobs_on_stacked_feature_base_prs() -> None:
    text = CI.read_text(encoding="utf-8")
    on_block = text.split("\njobs:", 1)[0]
    pr_block = on_block.split("pull_request:", 1)[1].split("schedule:", 1)[0]
    assert "branches:" not in pr_block
    assert "  lint-type:" in text
    assert "uv run ruff check ." in text
    assert "uv run mypy" in text
    assert "timeout 900s uv run pytest" in text
    assert "GRO-1209" in text
    assert "INTERIM" in text
    assert "production-safe isolation" in text
    assert "  validate:" in text
    assert "  unit:" in text
    assert "  gate:" in text


def test_no_org_leak_runs_on_stacked_feature_base_prs() -> None:
    text = NO_ORG_LEAK.read_text(encoding="utf-8")
    on_block = text.split("\njobs:", 1)[0]
    pr_block = on_block.split("pull_request:", 1)[1].split("push:", 1)[0]
    assert "branches:" not in pr_block
    assert "github.event.pull_request.base.ref" in text
    assert "PR_BASE_REF" in text
    assert "GRO-1209" in text
    assert 'origin "${{ github.event.pull_request.base.ref }}"' not in text
    assert "format('origin/{0}', github.event.pull_request.base.ref)" not in text
    assert "head.repo.full_name == github.repository" in text
    assert "github.event.pull_request.base.sha" in text
    assert "path: .ci-trusted-scanner" in text
    assert "path: ${{ runner.temp }}/trusted-scanner" not in text
    assert "${RUNNER_TEMP}/no_org_leak.py" in text
    assert "uv run --no-project python" in text
    assert "rm -rf .ci-trusted-scanner" in text


def test_ci_jobs_install_the_browser_extra() -> None:
    text = CI.read_text(encoding="utf-8")
    # lint-type, unit, integration, computer-acceptance, package: 5 occurrences.
    assert text.count("uv sync --frozen --dev --extra browser") == 5


def test_unit_matrix_job_uses_kater_checkout_sha_and_longer_timeout() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "unit", "integration")
    assert KATER_CHECKOUT_SHA in block
    assert "timeout 900s uv run pytest" in block
    assert "--no-cov" in block
    assert "timeout 180s" not in block
    assert "timeout 300s" not in block


def test_computer_acceptance_checks_out_kater_and_the_private_runtime() -> None:
    """Both checkouts share the pinned ``actions/checkout`` SHA -- the pin
    identifies the action, not the repository being cloned -- and the private
    contract runtime is selected via its own ``repository:`` input.

    The private runtime's repository name is deliberately not spelled out here:
    ``scripts/no_org_leak.py`` keeps private data-plane references confined to
    the audit docs and the private lane itself, so this asserts the shape of
    the input (owner-scoped ``repository:``) instead.
    """
    block = _job_block(CI.read_text(encoding="utf-8"), "computer-acceptance", "package")
    assert "- name: Checkout Kater" in block
    assert "- name: Checkout pinned private contract runtime" in block
    assert block.count(KATER_CHECKOUT_SHA) >= 2
    assert "repository: ${{ github.repository_owner }}/" in block


def test_computer_acceptance_explains_skipped_fork_runs() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "computer-acceptance", "package")
    assert "Explain skipped fork acceptance" in block
    assert "if: github.event.repository.fork == true" in block
    assert "skipped outside the upstream repository" in block


def test_security_pr_dependency_review_is_fork_guarded() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "security-pr", "coverage")
    assert (
        "if: github.event.repository.fork != true && github.event_name == 'pull_request'" in block
    )
    assert "Dependency review" in block


def test_coverage_job_installs_playwright_chromium() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "coverage", "gate")
    # Same pinned, dev-inclusive sync as every other job (no silent fallback
    # that would drop the dev extras and the coverage plugins with them).
    assert "uv sync --frozen --dev --extra browser" in block
    assert "uv run playwright install chromium" in block


def test_coverage_job_budget_and_xml_path_match_the_measured_suite() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "coverage", "gate")
    # The exact PR #169 coverage run needed 14:51 for tests after roughly 17s
    # of setup; a 15 minute job timed out after the suite passed and before the
    # artifact upload. Twenty minutes keeps headroom without hiding a failure.
    assert "timeout-minutes: 20" in block
    assert "--cov-report=xml:coverage.xml" in block
    assert "--cov-report=xml::coverage.xml" not in block


def test_release_workflow_bumps_checkout_action() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    # v7, pinned by commit SHA rather than by a mutable tag.
    assert f"{KATER_CHECKOUT_SHA} # v7" in text
    assert "actions/checkout@v7" not in text


def test_release_workflow_records_checksums_and_stamps_identity() -> None:
    text = RELEASE.read_text(encoding="utf-8")
    assert 'tags:\n      - "v*"' in text
    assert "stamp-build-identity.py" in text
    assert "--no-git" in text
    assert "sha256sum -- *.whl *.tar.gz" in text
    assert "tee SHA256SUMS" in text
    assert "dist/*.whl dist/*.tar.gz dist/SHA256SUMS" in text
    assert "# - name: Publish to PyPI" in text
    assert "#   uses: pypa/gh-action-pypi-publish@release/v1" in text


def test_no_org_leak_workflow_matches_shared_checkout_sha() -> None:
    text = NO_ORG_LEAK.read_text(encoding="utf-8")
    assert KATER_CHECKOUT_SHA in text


def test_pyproject_pins_newer_uv_build_range() -> None:
    text = PYPROJECT.read_text(encoding="utf-8")
    assert 'requires = ["uv_build>=0.12.19,<0.14"]' in text
    assert "0.11.32" not in text
    assert "0.12.2" not in text


def test_ci_builds_committed_studio_assets() -> None:
    text = CI.read_text(encoding="utf-8")
    validate = _job_block(text, "validate", "lint-type")
    assert "uv run npm --prefix studio ci --ignore-scripts" in validate
    assert "uv run npm --prefix studio run build" in validate
    assert "git status --porcelain -- src/kater/web/studio_dist" in validate


def test_package_job_requires_studio_runtime_assets() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "package", "security-pr")
    for asset in (
        "kater/web/studio_dist/index.html",
        "kater/web/studio_dist/assets/studio.js",
        "kater/web/studio_dist/assets/studio.css",
    ):
        assert asset in block


def test_e2e_smoke_covers_both_studio_and_dashboard() -> None:
    text = E2E_MCP.read_text(encoding="utf-8")
    assert '"/dashboard"' in text
    assert '"/studio"' in text
    assert '"/studio/assets/studio.js"' in text
    assert '"/studio/assets/studio.css"' in text


def test_package_smoke_reads_studio_from_installed_wheel() -> None:
    block = _job_block(CI.read_text(encoding="utf-8"), "package", "security-pr")
    assert "read_studio_resource" in block
    assert "index.html" in block


def _ci_job(job: str) -> dict:
    import yaml

    return yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"][job]


def _job_step(job: dict, name: str) -> dict:
    return next(step for step in job["steps"] if step.get("name") == name)


def _run_shell(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    import os

    merged = {"PATH": os.environ.get("PATH", ""), **env}
    return subprocess.run(
        ["bash", "-c", script],
        env=merged,
        capture_output=True,
        text=True,
        timeout=5,
    )


def test_gate_rereads_live_pr_head_before_dependency_evidence() -> None:
    workflow_text = CI.read_text(encoding="utf-8")
    assert "permissions:\n  contents: read\n  pull-requests: read\n" not in workflow_text
    gate = _ci_job("gate")
    assert gate["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert gate["if"] == "always()"
    assert [step.get("name") for step in gate["steps"]] == [
        "Resolve live PR state",
        "Reject inactive or superseded PR heads before dependency evidence",
        "Aggregate required checks",
    ]
    resolve = _job_step(gate, "Resolve live PR state")
    assert resolve["if"] == "github.event_name == 'pull_request'"
    assert resolve["shell"] == "bash"
    assert "api.github.com/repos/${REPO}/pulls/${PR_NUMBER}" in resolve["run"]
    assert "--max-time 10" in resolve["run"]
    assert "--retry-all-errors" in resolve["run"]
    assert "--config <(printf" in resolve["run"]
    assert '-H "Authorization: Bearer' not in resolve["run"]
    assert "-L" not in resolve["run"]
    aggregate = _job_step(gate, "Aggregate required checks")
    assert aggregate["if"] == (
        "github.event_name != 'pull_request' || steps.pr_state.outputs.admission != 'inactive'"
    )


@pytest.mark.parametrize(
    ("values", "allowed"),
    [
        ({"ADMISSION": "true", "LIVE_HEAD": "a" * 40, "TRIGGERED_HEAD": "a" * 40}, True),
        ({"ADMISSION": "inactive", "LIVE_HEAD": "a" * 40, "TRIGGERED_HEAD": "a" * 40}, True),
        ({"ADMISSION": "error", "LIVE_HEAD": "a" * 40, "TRIGGERED_HEAD": "a" * 40}, False),
        ({"ADMISSION": "superseded", "LIVE_HEAD": "b" * 40, "TRIGGERED_HEAD": "a" * 40}, False),
        ({"ADMISSION": "true", "LIVE_HEAD": "b" * 40, "TRIGGERED_HEAD": "a" * 40}, False),
        ({"ADMISSION": "true", "LIVE_HEAD": "", "TRIGGERED_HEAD": "a" * 40}, False),
        ({"ADMISSION": "true", "LIVE_HEAD": "a" * 40, "TRIGGERED_HEAD": ""}, False),
        ({"ADMISSION": "failure", "LIVE_HEAD": "a" * 40, "TRIGGERED_HEAD": "a" * 40}, False),
    ],
)
def test_gate_rejects_unknown_or_superseded_pr_heads(values: dict[str, str], allowed: bool) -> None:
    gate = _ci_job("gate")
    reject = _job_step(gate, "Reject inactive or superseded PR heads before dependency evidence")
    result = _run_shell(reject["run"], {"EVENT_NAME": "pull_request", **values})
    assert (result.returncode == 0) is allowed


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("closed", "inactive"),
        ("open", "true"),
        ("", "error"),
        ("unknown", "error"),
    ],
)
def test_gate_only_treats_exact_closed_pr_state_as_inactive(
    tmp_path: Path, state: str, expected: str
) -> None:
    gate = _ci_job("gate")
    resolve = _job_step(gate, "Resolve live PR state")["run"]
    mocked_curl = r"""
curl() {
  local output=''
  while [ "$#" -gt 0 ]; do
    case "$1" in
      -o) output="$2"; shift 2 ;;
      *) shift ;;
    esac
  done
  if [ -n "$output" ]; then
    printf '%s' "$MOCK_BODY" > "$output"
  fi
  printf '%s' "$MOCK_STATUS"
}
"""
    outputs = tmp_path / "outputs"
    head = "a" * 40
    body = json.dumps({"head": {"sha": head}, **({"state": state} if state else {})})
    result = _run_shell(
        mocked_curl + resolve,
        {
            "EVENT_NAME": "pull_request",
            "REPO": "owner/repo",
            "PR_NUMBER": "169",
            "TRIGGERED_HEAD": head,
            "GH_TOKEN": "fixture",
            "MOCK_STATUS": "200",
            "MOCK_BODY": body,
            "GITHUB_OUTPUT": str(outputs),
        },
    )
    assert result.returncode == 0, result.stderr
    values = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
    assert values["admission"] == expected
