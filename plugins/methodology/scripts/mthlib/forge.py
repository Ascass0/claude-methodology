"""Hosting platform of the remote (SPEC-0016, ADR-0012): deduced from its URL, never from its credentials."""
from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Protocol

from .errors import MthError

GITHUB, GITLAB, NONE = "github", "gitlab", "none"
FORGES = (GITHUB, GITLAB, NONE)

_URL = re.compile(r"^[a-z][a-z0-9+.-]*://(?:[^@/]*@)?(?P<host>[^/:]+)(?::\d+)?/(?P<path>.*)$")
_SCP = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:@]+):(?!//)(?P<path>.*)$")
_PROJECT = re.compile(r"[\w.-]+(?:/[\w.-]+)+")
_HOST = re.compile(r"[a-z0-9][a-z0-9.-]*")


class Forge(Protocol):
    """What ``integrate``, ``release`` and ``hotfix finish`` need from a hosting platform (ADR-0035)."""

    def ensure_ready(self) -> None: ...

    def ensure_pr(self, head: str, base: str, title: str, body: str) -> int: ...

    def wait_checks(self, number: int, required: bool) -> None: ...

    def merge(self, number: int, subject: str, body: str) -> None: ...

    def release(self, tag: str, notes: str) -> None: ...

    def protection(self, branch: str) -> str | None:
        """``"mth"``, ``"other"`` or ``None``: who makes ``branch`` require a pull or merge request.

        Raises:
            MthError: The forge cannot be asked.
        """

    def ci_state(self, sha: str) -> str:
        """``green``, ``red``, ``pending``, ``none`` (no run yet) or ``unknown`` for a commit (SPEC-0039).

        Raises:
            MthError: The forge cannot be asked, or its answer cannot be read.
        """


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
    """Whether ``mth`` drives the platform itself (``gh`` or ``glab``); with ``none`` the forge part is manual."""
    return kind in (GITHUB, GITLAB)


def project_of(url: str) -> str | None:
    """``group/sub/project`` of a remote URL (without ``.git``); None if unreadable. Never includes credentials."""
    text = url.strip()
    m = _URL.match(text) or _SCP.match(text)
    if not m:
        return None
    path = m.group("path").strip("/")
    return path[:-4] if path.endswith(".git") else path


def env_number(name: str, default: str, kind: type = float) -> float:
    """Finite, non-negative number of the environment variable ``name`` (``default`` when unset).

    Raises:
        MthError: The value is not a number, or is negative or not finite.
    """
    raw = os.environ.get(name, default)
    try:
        value = kind(raw)
        valid = math.isfinite(value) and value >= 0
    except (ValueError, OverflowError):
        valid = False
    if not valid:
        raise MthError(f"{name} debe ser un número finito y no negativo, no «{raw}».", hint=f"Corrige o quita la variable {name}.")
    return value


POLL_SECONDS = env_number("MTH_CI_POLL_SECONDS", "10")
POLL_ATTEMPTS = int(env_number("MTH_CI_POLL_ATTEMPTS", "6", int))  # polls without any run before it counts as absent
CI_TIMEOUT = env_number("MTH_CI_TIMEOUT", "3600")  # seconds a running CI may take


def valid_target(host: str | None, project: str | None) -> bool:
    """Whether host and project path only have characters that are safe to hand to a forge CLI (ADR-0035)."""
    return bool(host and project and _HOST.fullmatch(host) and _PROJECT.fullmatch(project)
                and ".." not in project.split("/"))


def open_client(root: Path, kind: str, remote_url: str | None, github_repo: str | None) -> Forge:
    """The ready-to-use client for ``kind`` (imports are lazy: only the platform in use is loaded).

    Raises:
        MthError: ``kind`` is not automated, or its CLI is missing or unauthenticated.
    """
    if kind == GITLAB:
        from .glab import GitLab
        client: Forge = GitLab(root, remote_url or "")
    elif kind == GITHUB:
        from .gh import GitHub
        client = GitHub(root, github_repo)
    else:
        raise MthError(f"forge = {kind} no tiene cliente: la parte de la forja es manual.")
    client.ensure_ready()
    return client
