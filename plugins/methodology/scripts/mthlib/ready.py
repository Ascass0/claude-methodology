"""The verified state of a branch: the git tree of its working directory (ADR-0039, SPEC-0038).

The tree does not change when the same content is split into several commits, so ``mth ready`` records it once,
``mth commit`` requires it and ``mth integrate`` requires ``HEAD`` to be exactly it. Records live in
``.git/mth/ready.json``; an unreadable record counts as absent (fail closed).
"""
from __future__ import annotations

import json
from pathlib import Path

from .errors import MthError
from .files import atomic_write
from .git import Git
from .log import Tracer
from .work import WORK_DIR

GIT_TIMEOUT = 60  # seconds per git call
_HINT = "Ejecuta `mth ready` sobre lo que vas a commitear o integrar (skill mth-commit)."


def tree(git: Git) -> str:
    """Git tree of the working directory; the index is not touched.

    ``.work/`` is local (ADR-0006), excluded or not: the reports written while reviewing are not content.

    Raises:
        MthError: Git fails or takes too long, so nothing can be taken as verified (SPEC-0038/AC-07).
    """
    return git.worktree_tree(WORK_DIR, GIT_TIMEOUT)


def _path(git: Git) -> Path:
    return git.git_dir() / "mth" / "ready.json"


def _load(git: Git) -> dict:
    try:
        data = json.loads(_path(git).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record(git: Git, branch: str, verified: str) -> None:
    """Write ``verified`` as the verified tree of ``branch`` in ``.git/mth/ready.json``.

    Raises:
        MthError: The file cannot be written.
    """
    atomic_write(_path(git), json.dumps({**_load(git), branch: verified}, indent=2))


def require(git: Git, branch: str, current: str) -> None:
    """Deny unless ``current`` is the tree ``mth ready`` verified on ``branch``.

    Raises:
        MthError: Nothing was verified, the record is unreadable or the content changed since.
    """
    verified = _load(git).get(branch)
    if verified != current:
        reason = "no se ha verificado" if not verified else "ha cambiado desde que se verificó"
        raise MthError(f"El contenido de {branch} {reason}.", hint=_HINT)


def require_traced(git: Git, tracer: Tracer, branch: str, current: str) -> None:
    """:func:`require`, leaving a ``ready.denied`` event when it denies.

    Raises:
        MthError: As :func:`require`.
    """
    try:
        require(git, branch, current)
    except MthError as error:
        tracer.event("ready.denied", branch=branch, tree=current, reason=error.message)
        raise


def require_release_commit(git: Git, tracer: Tracer, branch: str, version: str, allowed: set[str]) -> None:
    """Deny resuming a publication unless ``HEAD`` is the release commit on top of the verified tree.

    Args:
        allowed: Paths a release commit may change.

    Raises:
        MthError: ``HEAD`` is something else, or what is under it was not verified (SPEC-0038/FM-07).
    """
    changed = set(git.out("diff", "--name-only", "--no-renames", "HEAD~1", "HEAD").splitlines())
    if git.out("log", "-1", "--format=%s") != f"chore(release): v{version}" or not changed <= allowed:
        tracer.event("ready.denied", branch=branch, reason="not a release commit")
        raise MthError(f"HEAD no es el commit de versión v{version}: no se publica lo que no se verificó.",
                       hint="Deshaz con `git revert` los commits posteriores y el de versión (vuelve el fragmento), "
                            "rehaz la corrección, `mth ready`, commit y repite `mth hotfix finish`.")
    require_traced(git, tracer, branch, git.sha("HEAD~1^{tree}"))
