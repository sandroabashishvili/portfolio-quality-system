from pathlib import Path
import os
import sys
from unittest.mock import patch

import pytest

from quality_system.models import Finding, Project, RunResult
from quality_system.policy import apply_policy, summarize_project
from quality_system.history import save_history, compare_with_previous, load_previous
from quality_system.process import run_command, guarded_check
from quality_system.retention import prune_outputs
from quality_system.__main__ import release_exit_code
from quality_system.report import write_reports


def result(findings, *, offline=False, signature="same"):
    return RunResult(
        "2026-10-27T10:00:00+01:00",
        "full",
        offline,
        ["p"],
        findings=findings,
        scope_signature=signature,
    )


@pytest.mark.parametrize(
    "finding",
    [
        Finding("p", "deps", "info", "Skipped offline"),
        Finding("p", "browser", "warning", "Host libraries are missing"),
    ],
)
def test_incomplete_is_not_ready_or_a_perfect_score(finding):
    summary = summarize_project(Project("p", "P", Path("."), "docs"), [finding])
    assert summary["verdict"] == "INCOMPLETE"
    assert summary["health_score"] is None
    assert release_exit_code({"p": summary}) == 1


def test_empty_and_required_missing_checks_are_incomplete():
    project = Project("p", "P", Path("."), "docs", required_checks=["browser"])
    assert summarize_project(project, [])["verdict"] == "INCOMPLETE"
    summary = summarize_project(project, [Finding("p", "inventory", "pass", "ok")])
    assert summary["missing_required_checks"] == ["browser"]


@pytest.mark.parametrize("offline,signature", [(True, "same"), (False, "changed")])
def test_history_rejects_different_scope(tmp_path, offline, signature):
    save_history(result([Finding("p", "deps", "error", "vulnerability")]), tmp_path)
    assert (
        load_previous(result([], offline=offline, signature=signature), tmp_path)
        is None
    )


def test_skipped_check_never_fixes_prior_issue(tmp_path):
    save_history(result([Finding("p", "deps", "error", "vulnerability")]), tmp_path)
    current = result([Finding("p", "deps", "info", "Skipped offline")])
    compare_with_previous(current, tmp_path)
    assert current.comparison["fixed"] == 0
    assert current.comparison["unverified"] == 1


def test_successful_recheck_confirms_fixed(tmp_path):
    save_history(result([Finding("p", "deps", "error", "vulnerability")]), tmp_path)
    current = result([Finding("p", "deps", "pass", "No vulnerabilities")])
    compare_with_previous(current, tmp_path)
    assert current.comparison["fixed"] == 1


def test_timeout_and_missing_executable_do_not_crash(tmp_path):
    timed = run_command(
        [sys.executable, "-c", "import time; time.sleep(5)"], cwd=tmp_path, timeout=0.05
    )
    missing = run_command(["/nonexistent/quality-tool"], cwd=tmp_path)
    assert timed.returncode == 124 and "[tool timeout]" in timed.stdout
    assert missing.returncode == 127 and "[tool unavailable]" in missing.stdout
    assert (
        Finding(
            "p", "tests", "error", "failed", details=timed.stdout
        ).execution_status()
        == "unavailable"
    )


def test_independent_check_continues_after_exception(tmp_path):
    from quality_system import checks

    p = Project("p", "P", tmp_path, "docs", checks={"inventory": True, "git": True})
    with (
        patch.object(checks, "check_inventory", side_effect=RuntimeError("broken")),
        patch.object(
            checks,
            "check_git_hygiene",
            return_value=[Finding("p", "git", "pass", "ok")],
        ),
    ):
        findings = checks.run_static_checks(p, tmp_path, "quick", True)
    assert any(
        f.check == "inventory" and f.execution_status() == "unavailable"
        for f in findings
    )
    assert any(f.check == "git" and f.severity == "pass" for f in findings)
    assert guarded_check("p", "test", lambda: [])[0].execution_status() == "completed"


def test_retention_only_removes_generated_old_outputs(tmp_path):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    for day in range(1, 9):
        path = artifacts / f"202601{day:02d}-000000"
        path.mkdir()
        os.utime(path, (1, 1))
    baseline = tmp_path / "baselines" / "approved.png"
    baseline.parent.mkdir()
    baseline.write_bytes(b"baseline")
    protected = tmp_path / "outside"
    protected.mkdir()
    (artifacts / "20260109-000000").symlink_to(protected, target_is_directory=True)
    planned = prune_outputs(tmp_path, now=10_000_000)
    assert len(planned) == 3 and all(p.exists() for p in planned)
    removed = prune_outputs(tmp_path, dry_run=False, now=10_000_000)
    assert planned == removed and all(not p.exists() for p in removed)
    assert baseline.exists() and protected.exists()


def test_incomplete_report_renders_na_and_status(tmp_path):
    r = result([Finding("p", "deps", "info", "Skipped offline")])
    apply_policy([Project("p", "P", tmp_path, "docs")], r)
    html, _ = write_reports(r, tmp_path / "reports")
    text = html.read_text()
    assert "N/A" in text and "INCOMPLETE" in text and "skipped" in text


def test_required_disabled_browser_cannot_be_ready(tmp_path):
    from quality_system.runner import _browser_findings

    project = Project(
        "p",
        "P",
        tmp_path,
        "static",
        checks={"browser": False},
        required_checks=["browser"],
    )
    findings = _browser_findings([project], "quick", True, tmp_path, False)
    assert any(f.execution_status() in {"skipped", "unavailable"} for f in findings)
    assert summarize_project(project, findings)["verdict"] == "INCOMPLETE"


def test_pipeline_reports_survive_an_unavailable_tool(tmp_path):
    from quality_system import runner

    root = tmp_path / "inspector"
    root.mkdir()
    project = Project("p", "P", tmp_path, "docs")
    with (
        patch.object(runner, "SYSTEM_ROOT", root),
        patch.object(
            runner,
            "run_static_checks",
            return_value=[Finding("p", "inventory", "pass", "ok")],
        ),
        patch.object(
            runner, "_browser_findings", side_effect=RuntimeError("browser unavailable")
        ),
    ):
        r = runner.execute(
            [project], mode="quick", offline=True, update_baselines=False
        )
    apply_policy([project], r)
    assert r.scope_signature
    assert r.project_summaries["p"]["verdict"] == "INCOMPLETE"
    html, data = write_reports(r, root / "reports")
    assert html.exists() and data.exists()


def test_retention_preserves_recent_outputs(tmp_path):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    for day in range(1, 9):
        (artifacts / f"202601{day:02d}-000000").mkdir()
    assert prune_outputs(tmp_path, dry_run=False) == []


def test_real_profile_required_checks_are_configured():
    from quality_system.config import load_profiles

    profiles = load_profiles()
    assert "browser" in profiles["static_website"]["required_checks"]
    assert "tests" in profiles["flask_web_app"]["required_checks"]


def test_arbitrary_evidence_cannot_turn_security_failure_into_skip():
    finding = Finding(
        "p",
        "security",
        "error",
        "Exposed secret",
        details="source snippet: skipped = True",
        priority="critical",
    )
    assert finding.execution_status() == "failed"
    assert (
        summarize_project(Project("p", "P", Path("."), "docs"), [finding])["verdict"]
        == "NOT READY"
    )


def test_project_test_discovery_uses_isolated_application_environment(tmp_path):
    from quality_system.checks import check_project_commands

    active = tmp_path / "customer.sqlite3"
    active.write_bytes(b"untouched")
    command = [
        sys.executable,
        "-c",
        "import os; from pathlib import Path; p=Path(os.environ['CRM_DB_PATH']); p.write_bytes(b'test'); print(p)",
    ]
    project = Project(
        "p",
        "P",
        tmp_path,
        "flask",
        test_command=command,
        start_env={"CRM_DB_PATH": "{artifacts_dir}/test.sqlite3"},
    )
    findings = check_project_commands(project)
    assert active.read_bytes() == b"untouched"
    assert findings[0].severity == "pass"
    assert not Path(findings[0].details.strip()).exists()


def test_external_project_never_creates_test_environment(tmp_path):
    from quality_system.checks import check_project_commands

    project = Project("p", "P", tmp_path, "flask", external=True)
    with patch(
        "quality_system.checks.tempfile.TemporaryDirectory",
        side_effect=AssertionError("external must not run"),
    ):
        assert check_project_commands(project)[0].execution_status() == "skipped"
