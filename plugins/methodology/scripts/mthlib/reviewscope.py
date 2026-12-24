"""Fingerprint of what a branch contributes, to reuse a clean review across commits (ADR-0037, SPEC-0036).

The fingerprint is the sha256 of the raw diff of the branch against its base: paths, modes and blobs of both sides. It
does not depend on the diff settings of the user, and it is the same after a merge of the base that adds nothing to the
branch or after a message amend. Reading git is bounded (timeout and a size limit) and lives in ``Git.raw_diff``.
"""
from __future__ import annotations

import hashlib

from .errors import MthError
from .git import Git

GIT_TIMEOUT = 30  # seconds
MAX_RAW = 16 << 20  # bytes of raw diff: past it nothing is reused


def fingerprint(git: Git, base: str, tree: str | None = None) -> str:
    """Fingerprint of what ``HEAD``, or ``tree``, contributes over ``base``.

    Raises:
        MthError: Git fails or times out, or the diff is bigger than the limit (nothing may be reused then).
    """
    data = git.raw_diff(base, GIT_TIMEOUT, tree).encode("utf-8", "surrogateescape")
    if len(data) > MAX_RAW:
        raise MthError(f"Lo que aporta la rama supera {MAX_RAW >> 20} MiB de diff.", hint="Se exige revisión nueva.")
    return hashlib.sha256(data).hexdigest()
