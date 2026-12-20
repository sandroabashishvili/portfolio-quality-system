from __future__ import annotations

import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

from .checks_common import SECRET_PATTERNS, TEXT_SUFFIXES, _finding, _iter_files
from .models import Finding, Project
from .process import run_command, trim_output
from .external import skipped


def check_inventory(project: Project) -> list[Finding]:
    findings: list[Finding] = []
    if not project.path.is_dir():
        return [
            _finding(
                project,
                "inventory",
                "error",
                "Project directory is missing",
                project.path,
            )
        ]

    for required in project.required_files:
        target = project.path / required
        if not target.exists():
            findings.append(
                _finding(
                    project,
                    "inventory",
                    "error",
                    f"Required file is missing: {required}",
                    target,
                )
            )

    large_files = []
    heavy_images = []
    mismatched_images = []
    image_suffixes = {".webp", ".png", ".jpg", ".jpeg", ".gif"}
    for path in _iter_files(project.path, ignored_patterns=project.ignored_files):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > 5 * 1024 * 1024:
            large_files.append(
                f"{path.relative_to(project.path)} ({size / 1024 / 1024:.1f} MB)"
            )
        suffix = path.suffix.lower()
        if suffix in image_suffixes:
            if suffix == ".webp" and size >= 12:
                try:
                    header = path.read_bytes()[:12]
                except OSError:
                    header = b""
                if header and not (header[:4] == b"RIFF" and header[8:12] == b"WEBP"):
                    mismatched_images.append(
                        f"{path.relative_to(project.path)} ({size // 1024} KB, non-WebP payload)"
                    )
            if project.kind in {"static", "flask", "web"} and size > 750 * 1024:
                heavy_images.append(
                    f"{path.relative_to(project.path)} ({size // 1024} KB)"
                )
    if mismatched_images:
        findings.append(
            _finding(
                project,
                "inventory",
                "warning",
                f"{len(mismatched_images)} image file(s) have a mismatched .webp extension",
                details="\n".join(mismatched_images[:20]),
            )
        )
    if heavy_images:
        findings.append(
            _finding(
                project,
                "inventory",
                "warning",
                f"{len(heavy_images)} oversized web image(s) exceed 750 KB",
                details="\n".join(heavy_images[:20]),
            )
        )
    if large_files:
        findings.append(
            _finding(
                project,
                "inventory",
                "warning",
                f"{len(large_files)} unusually large project file(s)",
                details="\n".join(large_files[:20]),
            )
        )
    elif not mismatched_images and not heavy_images:
        findings.append(
            _finding(
                project,
                "inventory",
                "pass",
                "Required files and file sizes look reasonable",
            )
        )
    return findings


def check_git_hygiene(project: Project) -> list[Finding]:
    if project.external:
        return _external_file_hygiene(project)
    git_root = project.source_path or project.path
    if not (git_root / ".git").is_dir():
        if project.kind == "docs":
            return [
                _finding(
                    project,
                    "git",
                    "info",
                    "No Git repository; treated as local documentation",
                )
            ]
        return [
            _finding(project, "git", "warning", "No Git repository found", git_root)
        ]

    findings: list[Finding] = []
    status = run_command(["git", "status", "--porcelain"], cwd=git_root)
    if status.returncode != 0:
        return [
            _finding(
                project,
                "git",
                "error",
                "git status failed",
                details=trim_output(status.stdout),
            )
        ]
    changed = [line for line in status.stdout.splitlines() if line.strip()]
    if changed:
        findings.append(
            _finding(
                project,
                "git",
                "warning",
                f"Working tree has {len(changed)} uncommitted item(s)",
                details="\n".join(changed[:30]),
            )
        )
    else:
        findings.append(_finding(project, "git", "pass", "Git working tree is clean"))

    tracked = run_command(["git", "ls-files", "-z"], cwd=git_root)
    tracked_paths = [item for item in tracked.stdout.split("\0") if item]
    forbidden = []
    patterns = (
        re.compile(r"(^|/)\.env$"),
        re.compile(r"(^|/)\.venv/"),
        re.compile(r"(^|/)node_modules/"),
        re.compile(r"(^|/)__pycache__/"),
        re.compile(r"\.(?:db|sqlite|sqlite3|log|pyc)$", re.I),
    )
    for item in tracked_paths:
        if any(pattern.search(item) for pattern in patterns):
            forbidden.append(item)
    if forbidden:
        findings.append(
            _finding(
                project,
                "git",
                "error",
                f"Git tracks {len(forbidden)} generated or sensitive file(s)",
                details="\n".join(forbidden[:30]),
            )
        )

    secret_hits = []
    for item in tracked_paths:
        path = git_root / item
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > 2 * 1024 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in SECRET_PATTERNS.items():
            match = pattern.search(text)
            if match and not any(
                marker in match.group(0).lower()
                for marker in ("example", "replace", "change-me", "your-")
            ):
                secret_hits.append(f"{item}: possible {label}")
    if secret_hits:
        findings.append(
            _finding(
                project,
                "security",
                "error",
                "Possible secret material in tracked files",
                details="\n".join(secret_hits),
            )
        )
    return findings


def check_live_home(project: Project, offline: bool) -> list[Finding]:
    if project.external:
        return [skipped(project, "live")]
    if offline and project.live_url:
        return [
            Finding(
                project.id,
                "live",
                "info",
                "Live URL check skipped in offline mode",
                status="skipped",
            )
        ]
    if not project.live_url:
        return []
    parsed_url = urlparse(project.live_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        return [
            _finding(
                project,
                "live",
                "error",
                "Configured live URL must be an absolute HTTPS URL",
            )
        ]
    try:
        request = urllib.request.Request(
            project.live_url, headers={"User-Agent": "PortfolioQualitySystem/1.0"}
        )
        # The absolute HTTPS URL is validated above before opening it.
        with urllib.request.urlopen(request, timeout=15) as response:  # nosec B310
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            headers = {key.lower(): value for key, value in response.headers.items()}
        if status == 200 and "text/html" in content_type:
            findings = [
                _finding(
                    project,
                    "live",
                    "pass",
                    "Published homepage responds with HTML (HTTP 200)",
                )
            ]
            findings.append(
                _finding(
                    project,
                    "security-headers",
                    "pass",
                    "Published site enforces HTTPS with Strict-Transport-Security",
                )
                if "strict-transport-security" in headers
                else _finding(
                    project,
                    "security-headers",
                    "warning",
                    "Published site does not return Strict-Transport-Security",
                )
            )
            optional = {
                "content-security-policy": "Content-Security-Policy",
                "x-content-type-options": "X-Content-Type-Options",
                "referrer-policy": "Referrer-Policy",
                "permissions-policy": "Permissions-Policy",
            }
            missing = [label for key, label in optional.items() if key not in headers]
            findings.append(
                _finding(
                    project,
                    "security-headers",
                    "info" if missing else "pass",
                    "Optional browser security headers are controlled by the hosting platform"
                    if missing
                    else "Recommended browser security headers are present",
                    details=", ".join(missing),
                )
            )
            return findings
        return [
            _finding(
                project,
                "live",
                "warning",
                f"Published homepage returned HTTP {status} ({content_type})",
            )
        ]
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return [
            _finding(
                project,
                "live",
                "warning",
                f"Published homepage could not be checked: {exc}",
            )
        ]


def _external_file_hygiene(project):
    findings = [skipped(project, "git-status")]
    hits = []
    for path in _iter_files(project.path, ignored_patterns=project.ignored_files):
        if path.stat().st_size > 2 * 1024 * 1024:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != ".env":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS.items():
            match = pattern.search(text)
            if match and not any(
                x in match.group(0).lower()
                for x in ("example", "replace", "change-me", "your-")
            ):
                hits.append(f"{path.relative_to(project.path)}: possible {label}")
    if hits:
        findings.append(
            _finding(
                project,
                "security",
                "error",
                "Possible secret material in local files",
                details="\n".join(hits),
            )
        )
    else:
        findings.append(
            _finding(
                project,
                "security",
                "pass",
                "No known secret patterns found in scanned local text files",
            )
        )
    return findings


SHARE_TRACKING_RE = re.compile(
    r"https?://[^\s\"'<>)\]]+[?&](?:si|mp_source)=[^\s\"'<>)\]]+", re.I
)
STALE_LINK_SUFFIXES = {
    ".html",
    ".md",
    ".py",
    ".js",
    ".mjs",
    ".css",
    ".json",
    ".xml",
    ".txt",
}


def check_deprecated_links(project: Project) -> list[Finding]:
    """Catch retired/forbidden brand URLs and dirty social share tracking params across project files."""
    forbidden = tuple(
        dict.fromkeys(
            v.strip()
            for v in project.forbidden_strings
            if isinstance(v, str) and v.strip()
        )
    )
    stale_hits: list[str] = []
    tracking_hits: list[str] = []
    for path in _iter_files(project.path, ignored_patterns=project.ignored_files):
        if path.suffix.lower() not in STALE_LINK_SUFFIXES:
            continue
        rel = str(path.relative_to(project.path)).replace("\\", "/")
        if rel.startswith(
            (
                "tests/",
                "history/",
                "reports/",
                "artifacts/",
                "baselines/",
                "config/operations",
                "config/projects",
                "shared/data/diagnostics/",
            )
        ):
            continue
        if project.id == "quality-system" and rel in {
            "quality_system/checks.py",
            "quality_system/checks_operations.py",
        }:
            continue
        try:
            if path.stat().st_size > 1_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for token in forbidden:
            if token in text:
                stale_hits.append(f"{rel}: {token}")
        for match in SHARE_TRACKING_RE.findall(text):
            tracking_hits.append(f"{rel}: {match}")

    findings: list[Finding] = []
    if stale_hits:
        findings.append(
            _finding(
                project,
                "stale-links",
                "error",
                f"{len(stale_hits)} retired or forbidden URL reference(s) found",
                details="\n".join(stale_hits[:25]),
            )
        )
    if tracking_hits:
        findings.append(
            _finding(
                project,
                "stale-links",
                "warning",
                f"{len(tracking_hits)} URL(s) contain share tracking parameters (?si= / ?mp_source=)",
                details="\n".join(tracking_hits[:25]),
            )
        )
    if not findings:
        findings.append(
            _finding(
                project,
                "stale-links",
                "pass",
                "No retired URLs or share tracking parameters found",
            )
        )
    return findings
