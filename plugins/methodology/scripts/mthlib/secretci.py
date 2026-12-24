"""Secrets CI for GitHub Actions and GitLab CI (ADR-0022, ADR-0035, SPEC-0024, SPEC-0034): render it from the plugin template and keep it current.

The file is deterministic, so ``mth`` writes it; it carries a mark on its first line and a file without
the mark is the person's own and is never overwritten.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import forge
from .errors import MthError
from .files import atomic_write

_TEMPLATES = Path(__file__).resolve().parents[2] / "templates" / "workflows"
TEMPLATES = {forge.GITHUB: _TEMPLATES / "secrets.yml", forge.GITLAB: _TEMPLATES / "secrets.gitlab-ci.yml"}
WORKFLOWS = {forge.GITHUB: Path(".github") / "workflows" / "secrets.yml",
             forge.GITLAB: Path(".gitlab") / "ci" / "secrets.yml"}
TEMPLATE, WORKFLOW = TEMPLATES[forge.GITHUB], WORKFLOWS[forge.GITHUB]
GITLAB_INCLUDE = ".gitlab/ci/secrets.yml"
SUPPORTED = (forge.GITHUB, forge.GITLAB)
MARK = "# claude-methodology:secrets-workflow"
PLACEHOLDER = "@BASELINE@"
SAFE_BASELINE = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*")  # the value comes from the repo and ends inside a CI script


def check_baseline(baseline: str) -> None:
    """Fail unless ``baseline`` is safe to put inside the workflow script.

    Raises:
        MthError: ``baseline`` has characters that could change the script around it.
    """
    if not SAFE_BASELINE.fullmatch(baseline) or ".." in baseline.split("/"):
        raise MthError(f"'secrets.baseline' = {baseline!r} tiene caracteres que no se admiten en el workflow.",
                       hint="Usa solo letras, cifras, '.', '_', '-' y '/', sin empezar por '-' ni usar '..'.")


def render(baseline: str, kind: str = forge.GITHUB, development: str = "development") -> str:
    """The workflow text of forge ``kind`` for ``baseline``, run on ``main`` and on ``development``.

    Raises:
        MthError: ``baseline`` or ``development`` is unsafe to put inside the workflow.
    """
    check_baseline(baseline)
    if not SAFE_BASELINE.fullmatch(development):
        raise MthError(f"'branches.development' = {development!r} tiene caracteres que no se admiten en el workflow.",
                       hint="Usa solo letras, cifras, '.', '_', '-' y '/'.")
    text = TEMPLATES[kind].read_text(encoding="utf-8")
    return text.replace("@DEVELOPMENT@", development).replace(PLACEHOLDER, baseline)


def state(root: Path, baseline: str, kind: str = forge.GITHUB, development: str = "development") -> str:
    """``current``, ``stale`` (ours, outdated), ``foreign`` (no mark), ``absent`` or ``invalid`` (unreadable or unsafe baseline)."""
    path = root / WORKFLOWS[kind]
    if not path.is_file():
        return "absent"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        wanted = render(baseline, kind, development)
    except (OSError, MthError):
        return "invalid"  # unreadable file or unsafe baseline: report it, never stop the diagnosis
    if not text.startswith(MARK):
        return "foreign"
    return "current" if text == wanted else "stale"


def install(root: Path, baseline: str, kind: str = forge.GITHUB, development: str = "development") -> str:
    """Write the workflow unless the file is foreign. Returns the previous state (``foreign`` and ``invalid`` = left alone).

    Raises:
        MthError: ``baseline`` is unsafe (nothing is written).
    """
    previous = state(root, baseline, kind, development)
    if previous in ("absent", "stale"):
        atomic_write(root / WORKFLOWS[kind], render(baseline, kind, development))
    return previous


def gitlab_include_missing(root: Path) -> bool:
    """Whether the person's ``.gitlab-ci.yml`` does not include the generated file (``mth`` never edits it)."""
    path = root / ".gitlab-ci.yml"
    try:
        return GITLAB_INCLUDE not in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
