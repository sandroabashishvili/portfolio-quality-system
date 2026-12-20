from __future__ import annotations

import fcntl
import os
import subprocess
import signal
from pathlib import Path
from contextlib import contextmanager
from typing import IO, Mapping, Sequence


def run_command(
    command: Sequence[str],
    *,
    cwd: Path,
    timeout: int = 180,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    try:
        process = subprocess.Popen(
            list(command),
            cwd=cwd,
            env=merged_env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(
            list(command), 127, f"[tool unavailable] {exc}"
        )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Kill the tool's process group, not unrelated workspace processes.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        output, _ = process.communicate()
        return subprocess.CompletedProcess(
            list(command), 124, f"[tool timeout] after {timeout}s\n{output}"
        )
    return subprocess.CompletedProcess(list(command), process.returncode, output)


def guarded_check(project_id, name, callback):
    """Keep independent checks running after one tool cannot complete."""
    from .models import Finding

    try:
        findings = callback()
        if not findings:
            return [
                Finding(
                    project_id,
                    name,
                    "info",
                    "Completed; no applicable findings",
                    status="completed",
                )
            ]
        if not any(
            item.project == project_id and item.check == name for item in findings
        ):
            status = (
                "unavailable"
                if any(
                    item.execution_status() in {"skipped", "unavailable"}
                    for item in findings
                )
                else "completed"
            )
            findings.append(
                Finding(project_id, name, "info", "Check stage finished", status=status)
            )
        return findings
    except Exception as exc:
        return [
            Finding(
                project_id,
                name,
                "warning",
                "Check could not complete",
                details=f"{type(exc).__name__}: {exc}",
                status="unavailable",
            )
        ]


def trim_output(output: str, limit: int = 1800) -> str:
    text = output.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n… output shortened …"


@contextmanager
def scan_lock(path: Path):
    handle: IO[str] = path.open("w", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RuntimeError("Another Quality System scan is already running") from None
    try:
        handle.write(str(os.getpid()))
        handle.flush()
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()
