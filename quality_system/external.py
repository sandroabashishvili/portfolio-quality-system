"""Small, non-executing external-project policy; not a sandbox."""

import os
import stat
from pathlib import Path
from .models import Finding
from .checks_common import IGNORED_DIRS


def skipped(project, check):
    return Finding(
        project.id,
        check,
        "info",
        "Skipped in external mode: " + check,
        details="Only local file analysis is allowed; this check was not passed or executed.",
    )


def validate_external_tree(project):
    root = project.path.resolve()
    paths = [
        *project.python_paths,
        *project.automation_paths,
        *project.required_files,
        *project.duplication_paths,
    ]
    if project.source_path:
        paths.append(str(project.source_path))
    for value in paths:
        if not (root / value).resolve().is_relative_to(root):
            return "Configured scan path leaves the external project directory"
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(parent) / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                return "External scan refused: symbolic link or special file: " + str(
                    path.relative_to(root)
                )
        dirs[:] = [name for name in dirs if name not in IGNORED_DIRS]
    return ""
