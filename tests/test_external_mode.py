from contextlib import ExitStack
from unittest.mock import patch

import pytest

from quality_system.models import Project
from quality_system.runner import execute, app_server
from quality_system.checks import run_static_checks, check_dependencies
from quality_system.checks_website import _local_asset
from quality_system.config import load_projects
from quality_system.policy import summarize_project


def project_at(root, **kwargs):
    return Project("external", "External", root, "python", external=True, **kwargs)


@pytest.mark.parametrize("mode", ["quick", "full"])
def test_external_scan_never_executes_or_fetches(tmp_path, mode):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".git").mkdir()
    (root / "app.py").write_text("raise RuntimeError('must not run')\n")
    (root / "app.js").write_text("throw new Error('must not run');")
    (root / "requirements.txt").write_text("-e .\n")
    (root / "setup.py").write_text("raise RuntimeError('must not run')\n")
    (root / "data.json").write_text('{"ok": true}')
    (root / "index.html").write_text(
        "<html><title>Example</title><h1>Hello</h1></html>"
    )
    (root / ".github").mkdir()
    (root / ".github/workflows").mkdir()
    (root / ".github/workflows/check.yml").write_text(
        "name: Example\non: push\njobs: {}\n"
    )
    project = project_at(
        root,
        python_paths=["."],
        project_commands=[["unsafe"]],
        test_command=["unsafe"],
        start_command=["unsafe"],
        generator_contracts=[{"command": ["unsafe"]}],
        adapter="unsafe",
        browser_paths=["/"],
        lighthouse_path="/",
        live_url="https://example.com",
        checks={"automation": True, "generator_contract": True, "external_links": True},
    )
    with ExitStack() as stack:
        stack.enter_context(patch("quality_system.runner.SYSTEM_ROOT", tmp_path))
        for name in (
            "subprocess.run",
            "subprocess.Popen",
            "urllib.request.urlopen",
            "quality_system.runner.load_adapter",
            "quality_system.runner.static_server",
        ):
            stack.enter_context(
                patch(name, side_effect=AssertionError("Unexpected execution: " + name))
            )
        result = execute([project], mode=mode, offline=False, update_baselines=False)
    assert any(f.check == "python" and f.severity == "pass" for f in result.findings)
    assert any(
        f.check == "structured-data" and f.severity == "pass" for f in result.findings
    )
    assert any(f.check == "workflow" and f.severity == "pass" for f in result.findings)
    skipped = {f.check for f in result.findings if f.message.startswith("Skipped")}
    assert {
        "dependencies",
        "project-commands",
        "generator-contract",
        "browser",
        "lighthouse",
        "adapter",
        "app-server",
        "git-status",
        "python-tools",
        "javascript",
        "live",
        "external-links",
    } <= skipped
    assert not any(f.severity == "pass" for f in result.findings if f.check in skipped)


def test_external_dependency_and_server_guards(tmp_path):
    project = project_at(tmp_path, start_command=["unsafe"])
    with patch("subprocess.run", side_effect=AssertionError("must not run")):
        assert check_dependencies(project, tmp_path, False, True)[0].severity == "info"
    with pytest.raises(ValueError, match="External"):
        with app_server(project, tmp_path):
            pytest.fail("server started")


def test_external_scope_rejects_links_and_outside_paths(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("secret = 1")
    (root / "linked.py").symlink_to(outside)
    assert (
        run_static_checks(project_at(root), tmp_path, "full", False)[0].check
        == "external-scope"
    )
    (root / "linked.py").unlink()
    assert (
        run_static_checks(
            project_at(root, python_paths=["../"]), tmp_path, "quick", True
        )[0].severity
        == "error"
    )
    assert _local_asset(project_at(root), root / "index.html", "../outside.py") is None


@pytest.mark.parametrize("value", ["true", 1, None])
def test_external_flag_must_be_boolean(tmp_path, value):
    import json

    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "id": "x",
                        "name": "X",
                        "path": ".",
                        "profile": "custom",
                        "external": value,
                    }
                ]
            }
        )
    )
    with pytest.raises(ValueError, match="boolean"):
        load_projects(path)


def test_external_summary_does_not_claim_release_readiness(tmp_path):
    assert (
        summarize_project(project_at(tmp_path), [])["verdict"] == "STATIC REVIEW ONLY"
    )


def test_internal_project_commands_still_execute(tmp_path):
    import sys
    from quality_system.checks import check_project_commands

    marker = tmp_path / "executed.txt"
    command = [
        sys.executable,
        "-c",
        f"from pathlib import Path; Path({str(marker)!r}).write_text('ok')",
    ]
    project = Project(
        "internal", "Internal", tmp_path, "python", project_commands=[command]
    )
    assert check_project_commands(project)[0].severity == "pass"
    assert marker.read_text() == "ok"
