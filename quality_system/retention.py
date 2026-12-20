"""Bound generated output only; never touch source, config or approved baselines."""

from datetime import datetime
from pathlib import Path
import re
import shutil
import time


def prune_outputs(
    root: Path, *, dry_run: bool = True, now: float | None = None
) -> list[Path]:
    root = root.resolve()
    cutoff = (time.time() if now is None else now) - 30 * 86400
    candidates = []
    for folder, pattern, keep, directories in (
        ("artifacts", r"\d{8}-\d{6}", 5, True),
        ("history/scans", r"scan-.+\.json", 30, False),
        ("reports", r"quality-.+\.(?:html|json)", 30, False),
    ):
        directory = root / folder
        if (
            directory.is_symlink()
            or not directory.is_dir()
            or not directory.resolve().is_relative_to(root)
            or any(
                parent.is_symlink()
                for parent in directory.parents
                if parent != root and root in parent.parents
            )
        ):
            continue
        items = []
        for path in directory.iterdir():
            if path.is_symlink() or not re.fullmatch(pattern, path.name):
                continue
            if path.is_dir() != directories:
                continue
            # Parse generated timestamps; unknown/manual names are never removed.
            try:
                stamp = (
                    path.name
                    if directories
                    else path.name.removeprefix("scan-")
                    .removeprefix("quality-")
                    .split(".")[0]
                )
                if directories:
                    datetime.strptime(stamp, "%Y%m%d-%H%M%S")
                else:
                    datetime.strptime(stamp[:19], "%Y-%m-%dT%H-%M-%S")
            except ValueError:
                continue
            items.append(path)
        items.sort(key=lambda p: p.name, reverse=True)
        for path in items[keep:]:
            if path.stat().st_mtime < cutoff:
                candidates.append(path)
    for path in candidates:
        if not dry_run:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    return candidates
