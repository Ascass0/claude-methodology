"""GitLab operations through the ``glab`` CLI (merge requests, pipelines, releases; ADR-0035, SPEC-0034).

Every call is ``glab api`` with an argument list (no shell) against the project of the remote.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import quote

from . import forge
from .errors import MthError
from .log import say, warn
from .proc import run

_NOT_FOUND = re.compile(r"(?<![\w.])404 Not Found|HTTP 404\b")

_TIMEOUT = forge.env_number("MTH_GLAB_TIMEOUT", "120")
MIN_VERSION = (1, 40, 0)
_RED = {"failed", "canceled", "skipped"}
_TOKEN = re.compile(r"(glpat-[\w-]+|gl[a-z]{2,3}-[\w-]{12,}|(?i:bearer)\s+\S+|(?i:private-token:?)\s*\S+)")


def redact(text: str) -> str:
    """``text`` with anything that looks like a GitLab token replaced."""
    return _TOKEN.sub("«token»", text)


def _unexpected(value: object) -> MthError:
    """Error for an answer of ``glab`` that does not have the expected shape."""
    return MthError("glab devolvió una respuesta con una forma inesperada.", hint=redact(str(value))[:300])


def _iid(item: object) -> int:
    """The ``iid`` of a merge request answer.

    Raises:
        MthError: The answer does not have the expected shape.
    """
    try:
        return int(item["iid"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError) as exc:
        raise _unexpected(item) from exc


class GitLab:
    """Merge-request lifecycle used by integrate, release and hotfix.

    Args:
        root: Repository working tree.
        remote_url: URL of the integration remote; host and project come from it.
    """

    def __init__(self, root: Path, remote_url: str) -> None:
        self.root = root
        self.host = forge.host_of(remote_url)
        self.project = forge.project_of(remote_url)
        self._verified: dict[int, str] = {}  # MR number -> commit whose pipeline passed

    def _target(self) -> str:
        if not forge.valid_target(self.host, self.project):
            raise MthError("El remoto no tiene un host y un proyecto de GitLab válidos.",
                           hint="Usa una URL como https://gitlab.com/grupo/proyecto.git (letras, cifras, '.', '_', '-').")
        return quote(self.project or "", safe="")

    def _glab(self, *args: str, check: bool = True):
        """``glab`` call whose failures never carry a token."""
        proc = run(["glab", *args], cwd=self.root, check=False, timeout=_TIMEOUT)
        if check and proc.returncode != 0:
            raise MthError(f"Falló: glab {args[0]}", hint=redact((proc.stderr or proc.stdout).strip())[-1500:] or None)
        return proc

    def _api(self, method: str, path: str, *fields: str, check: bool = True):
        """``glab api`` call on the project; with ``check = False`` a failing answer is returned, not raised."""
        args = ["api", "--hostname", self.host or "", "-X", method, f"projects/{self._target()}{path}"]
        for field in fields:
            args += ["-f", field]
        return self._glab(*args, check=check)

    def _json(self, method: str, path: str, *fields: str):
        out = self._api(method, path, *fields).stdout
        try:
            return json.loads(out or "null")
        except ValueError as exc:
            raise MthError("glab devolvió una respuesta que no es JSON.", hint=redact(out.strip())[-300:]) from exc

    def ensure_ready(self) -> None:
        """Raises MthError when the target is invalid, ``glab`` is missing or it is not authenticated for the host."""
        self._target()
        self._check_version()
        if run(["glab", "auth", "status", "--hostname", self.host or ""], cwd=self.root, check=False,
               timeout=_TIMEOUT).returncode != 0:
            raise MthError(f"glab no está autenticado contra {self.host}.", hint=f"Ejecuta `glab auth login --hostname {self.host}`.")

    def _check_version(self) -> None:
        text = run(["glab", "--version"], cwd=self.root, check=False, timeout=_TIMEOUT).stdout
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
        found = tuple(int(g) for g in m.groups()) if m else None
        if found is None or found < MIN_VERSION:
            wanted = ".".join(map(str, MIN_VERSION))
            raise MthError(f"glab {'.'.join(map(str, found)) if found else 'sin versión legible'} no cumple la versión mínima {wanted}.",
                           hint="Actualiza glab (https://gitlab.com/gitlab-org/cli).")

    def find_mr(self, head: str, base: str) -> dict | None:
        """The open MR ``head → base`` or ``None``.

        Raises:
            MthError: The answer of ``glab`` has an unexpected shape.
        """
        items = self._json("GET", f"/merge_requests?source_branch={quote(head, safe='')}"
                                  f"&target_branch={quote(base, safe='')}&state=opened&per_page=1")
        if not isinstance(items, list):
            raise _unexpected(items)
        return items[0] if items else None

    def ensure_pr(self, head: str, base: str, title: str, body: str) -> int:
        """Return the open MR ``head → base`` (its ``iid``), creating it if needed (idempotent)."""
        if mr := self.find_mr(head, base):
            return _iid(mr)
        created = self._json("POST", "/merge_requests", f"source_branch={head}", f"target_branch={base}",
                             f"title={title}", f"description={body}")
        number = _iid(created)
        say(f"· MR !{number} creado: {head} → {base}")
        return number

    def wait_checks(self, number: int, required: bool) -> None:
        """Block until the pipeline finishes; fail-safe on red, on a timeout, or (when required) on no pipeline.

        A running pipeline is waited for up to ``MTH_CI_TIMEOUT`` seconds; a missing one only for ``MTH_CI_POLL_ATTEMPTS`` polls.
        The commit whose pipeline passed is remembered: the merge is bound to it.

        Raises:
            MthError: Failed or too slow pipeline, or none while ``required``.
        """
        deadline, missing = time.monotonic() + forge.CI_TIMEOUT, 0
        while True:
            mr = self._json("GET", f"/merge_requests/{number}")
            if not isinstance(mr, dict):
                raise _unexpected(mr)
            pipeline = mr.get("head_pipeline") or {}
            status = pipeline.get("status")
            if status == "success":
                self._pin(number, pipeline.get("sha") or mr.get("sha"))
                return
            if status in _RED:
                raise MthError(f"El pipeline del MR !{number} está en {status}.", hint=redact(str(pipeline.get("web_url") or "")) or None)
            if status is None:
                missing += 1
                if missing >= forge.POLL_ATTEMPTS:
                    break
            elif time.monotonic() >= deadline:
                raise MthError(f"El pipeline del MR !{number} sigue en {status} tras {forge.CI_TIMEOUT:.0f} s.",
                               hint="Repite `mth` cuando acabe o sube MTH_CI_TIMEOUT.")
            time.sleep(forge.POLL_SECONDS)
        if required:
            raise MthError(f"El MR !{number} no tiene pipeline y ci.required = true.",
                           hint="Configura CI en el proyecto o pon ci.required = false de forma explícita.")
        warn(f"El MR !{number} no tiene pipeline; se continúa porque ci.required = false.")

    def ci_state(self, sha: str) -> str:
        """``green``, ``red``, ``pending``, ``none`` or ``unknown`` from the latest pipeline of ``sha``.

        Raises:
            MthError: GitLab cannot be asked, or its answer cannot be read.
        """
        found = self._json("GET", f"/pipelines?sha={sha}&order_by=id&sort=desc&per_page=1")
        if not isinstance(found, list) or (found and not isinstance(found[0], dict)):
            raise _unexpected(found)
        if not found:
            return "none"
        status = found[0].get("status")
        if status in ("success", "failed"):
            return "green" if status == "success" else "red"
        return "unknown" if status in ("canceled", "skipped", "manual") else "pending"

    def protection(self, branch: str) -> str | None:
        """``"other"`` when the project protects ``branch`` (``mth`` never creates it); ``None`` if not.

        Raises:
            MthError: GitLab cannot be asked.
        """
        proc = self._api("GET", f"/protected_branches/{quote(branch, safe='')}", check=False)
        if proc.returncode == 0:
            return "other"
        cause = f"{proc.stderr}{proc.stdout}"
        if _NOT_FOUND.search(cause):
            return None
        raise MthError("glab no pudo consultar la protección de la rama.", hint=redact(cause.strip())[-300:])

    def _pin(self, number: int, sha: str | None) -> None:
        """Remember the commit whose pipeline passed; without it the merge could not be bound to it.

        Raises:
            MthError: GitLab did not say which commit the green pipeline belongs to.
        """
        if not sha:
            raise MthError(f"El pipeline del MR !{number} está en verde, pero GitLab no dice a qué commit corresponde.",
                           hint="Sin ese commit no se puede fijar el merge; vuelve a intentarlo.")
        self._verified[number] = sha
        say(f"· Pipeline en verde en el MR !{number}")

    def _check_project(self) -> None:
        info = self._json("GET", "")
        if not isinstance(info, dict):
            raise _unexpected(info)
        missing = []
        if info.get("merge_method") != "merge":
            missing.append("Settings → Merge requests → Merge method = «Merge commit»")
        if not info.get("only_allow_merge_if_pipeline_succeeds"):
            missing.append("Settings → Merge requests → «Pipelines must succeed»")
        if missing:
            raise MthError("El proyecto GitLab no admite el merge que exige mth.", hint="; ".join(missing))

    def merge(self, number: int, subject: str, body: str) -> None:
        """Merge with a merge commit (history of the branch is preserved)."""
        self._check_project()
        fields = [f"merge_commit_message={subject}\n\n{body}", "squash=false", "should_remove_source_branch=false"]
        if sha := self._verified.get(number):  # GitLab refuses the merge if the branch moved after the green pipeline
            fields.append(f"sha={sha}")
        self._json("PUT", f"/merge_requests/{number}/merge", *fields)
        say(f"· MR !{number} fusionado con merge commit")

    def release(self, tag: str, notes: str) -> None:
        """Create the GitLab release of ``tag`` unless it exists (only a 404 means it does not)."""
        probe = self._api("GET", f"/releases/{quote(tag, safe='')}", check=False)
        if probe.returncode == 0:
            return
        if not _NOT_FOUND.search(probe.stderr + probe.stdout):
            raise MthError("No se pudo comprobar si existe la release de GitLab.",
                           hint=redact((probe.stderr or probe.stdout).strip())[-1500:] or None)
        self._api("POST", "/releases", f"tag_name={tag}", f"name={tag}", f"description={notes or tag}")
        say(f"· Release de GitLab {tag} publicada")
