"""Hosting platform of the remote (SPEC-0016, ADR-0012): deduced from its URL, never from its credentials."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from .errors import MthError

GITHUB, GITLAB, NONE = "github", "gitlab", "none"
FORGES = (GITHUB, GITLAB, NONE)

_URL = re.compile(r"^[a-z][a-z0-9+.-]*://(?:[^@/]*@)?(?P<host>[^/:]+)")
_SCP = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:@]+):(?!//)")


class Forge(Protocol):
    """What ``integrate``, ``release`` and ``hotfix finish`` need from a hosting platform (ADR-0035)."""

    def ensure_ready(self) -> None: ...

    def ensure_pr(self, head: str, base: str, title: str, body: str) -> int: ...

    def wait_checks(self, number: int, required: bool) -> None: ...

    def merge(self, number: int, subject: str, body: str) -> None: ...

    def release(self, tag: str, notes: str) -> None: ...


def host_of(url: str) -> str | None:
    """Host of a remote URL (``https://``, ``ssh://`` or ``user@host:path``), lowercase; None if unreadable.

    The user and password of the URL are never part of the result.
    """
    text = url.strip()
    m = _URL.match(text) or _SCP.match(text)
    return m.group("host").lower() if m else None


def forge_of(url: str | None) -> str:
    """``github`` for github.com; ``gitlab`` for gitlab.com or a host whose first label is ``gitlab``; else ``none``."""
    host = host_of(url or "")
    if host == "github.com":
        return GITHUB
    if host and (host == "gitlab.com" or host.split(".")[0] == "gitlab"):
        return GITLAB
    return NONE


def automated(kind: str) -> bool:
    """Whether ``mth`` drives the platform itself with its CLI; otherwise the forge part is manual."""
    return kind == GITHUB


def open_client(root: Path, kind: str, remote_url: str | None, github_repo: str | None) -> Forge:
    """The ready-to-use client for ``kind`` (imports are lazy: only the platform in use is loaded).

    Raises:
        MthError: ``kind`` is not automated, or its CLI is missing or unauthenticated.
    """
    if kind != GITHUB:
        raise MthError(f"forge = {kind} no tiene cliente: la parte de la forja es manual.")
    from .gh import GitHub
    client: Forge = GitHub(root, github_repo)
    client.ensure_ready()
    return client
