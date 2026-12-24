"""GitHub operations through the ``gh`` CLI (pull requests, checks, releases)."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

from . import forge
from .errors import MthError
from .log import say, warn
from .proc import run

# What `gh pr checks` says while none has registered yet (race window after a push).
_NO_CHECKS = "no checks reported"

_API_TIMEOUT = 60  # seconds for one question to the API

RULESET = "claude-methodology"  # the branch ruleset mth creates and recognises as its own


class GitHub:
    """Pull-request lifecycle used by integrate, release and hotfix.

    Args:
        root: Repository working tree (``gh`` resolves the repo from it).
    """

    def __init__(self, root: Path, repo: str | None = None) -> None:
        self.root = root
        self.repo = repo  # explicit target: never let gh guess between origin and upstream

    def _gh(self, *args: str, check: bool = True, timeout: float | None = None):
        return run(["gh", *args], cwd=self.root, check=check, timeout=timeout)

    def _gh_repo(self, *args: str, check: bool = True):
        """gh call scoped to the integration repository (appends --repo)."""
        return self._gh(*args, *(["--repo", self.repo] if self.repo else []), check=check)

    def ensure_ready(self) -> None:
        """Raises MthError when gh is missing or not authenticated."""
        if self._gh("auth", "status", check=False, timeout=_API_TIMEOUT).returncode != 0:
            raise MthError("gh no está autenticado.", hint="Ejecuta `gh auth login`.")

    def find_pr(self, head: str, base: str, state: str = "open") -> dict | None:
        out = self._gh_repo("pr", "list", "--head", head, "--base", base, "--state", state,
                       "--json", "number,state,url", "--limit", "1").stdout
        items = json.loads(out or "[]")
        return items[0] if items else None

    def create_pr(self, head: str, base: str, title: str, body: str) -> int:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(body)
            body_file = fh.name
        try:
            out = self._gh_repo("pr", "create", "--head", head, "--base", base,
                           "--title", title, "--body-file", body_file).stdout
        finally:
            os.unlink(body_file)
        m = re.search(r"/pull/(\d+)", out)
        if not m:
            raise MthError("No se pudo leer el número del PR creado.", hint=out.strip())
        return int(m.group(1))

    def ensure_pr(self, head: str, base: str, title: str, body: str) -> int:
        """Return the open PR ``head → base``, creating it if needed (idempotent).

        Whether the work is already merged is decided by git ancestry, never by
        PR metadata: a branch name reused later must not match an old PR.
        """
        if pr := self.find_pr(head, base, "open"):
            return pr["number"]
        number = self.create_pr(head, base, title, body)
        say(f"· PR #{number} creado: {head} → {base}")
        return number

    def wait_checks(self, number: int, required: bool) -> None:
        """Block until CI finishes; fail-safe on red or (when required) absent CI.

        Raises:
            MthError: Failing checks, or no checks while ``required``.
        """
        for attempt in range(forge.POLL_ATTEMPTS):
            proc = self._gh_repo("pr", "checks", str(number), "--watch", "--fail-fast", check=False)
            text = (proc.stdout + proc.stderr).lower()
            if _NO_CHECKS not in text:
                if proc.returncode != 0:
                    raise MthError(f"La CI del PR #{number} está en rojo.",
                                   hint=(proc.stdout or proc.stderr).strip()[-1500:])
                say(f"· CI en verde en el PR #{number}")
                return
            if attempt < forge.POLL_ATTEMPTS - 1:
                time.sleep(forge.POLL_SECONDS)
        if required:
            raise MthError(f"El PR #{number} no tiene checks de CI y ci.required = true.",
                           hint="Configura CI en el repo o pon ci.required = false de forma explícita.")
        warn(f"El PR #{number} no tiene CI; se continúa porque ci.required = false.")

    def ci_state(self, sha: str) -> str:
        """``green``, ``red``, ``pending``, ``none`` or ``unknown`` from the check runs and statuses of ``sha``.

        Raises:
            MthError: GitHub cannot be asked, or its answer cannot be read.
        """
        answers = []
        for path in ("check-runs?per_page=100", "status"):
            proc = self.api("GET", f"repos/{{owner}}/{{repo}}/commits/{sha}/{path}", check=False, timeout=_API_TIMEOUT)
            try:
                answer = json.loads(proc.stdout) if proc.returncode == 0 else None
            except ValueError:
                answer = None
            if not isinstance(answer, dict):
                raise MthError("gh api no devolvió el estado de la CI.", hint=(proc.stderr or proc.stdout).strip()[-300:])
            answers.append(answer)
        runs, status = answers[0].get("check_runs") or [], answers[1]
        legacy = status.get("state") if status.get("total_count") else None
        results = {r.get("conclusion") for r in runs if r.get("status") == "completed"}
        if results & {"failure", "timed_out", "action_required", "startup_failure"} or legacy in ("failure", "error"):
            return "red"
        if (answers[0].get("total_count") or 0) > len(runs):  # runs not read could be red: never call that green
            return "unknown"
        if any(r.get("status") != "completed" for r in runs) or legacy == "pending":
            return "pending"
        if not runs and legacy is None:
            return "none"
        return "green" if results <= {"success", "neutral", "skipped"} else "unknown"

    def _read(self, path: str):
        """JSON answer of a ``GET``.

        Raises:
            MthError: The request fails or its answer is not JSON; the hint carries the cause.
        """
        proc = self.api("GET", path, check=False, timeout=_API_TIMEOUT)
        cause = (proc.stderr or proc.stdout or "").strip()[-300:]
        if proc.returncode != 0:
            raise MthError(f"gh api no pudo leer {path}.", hint=cause)
        try:
            return json.loads(proc.stdout)
        except ValueError as exc:
            raise MthError(f"gh api no devolvió JSON al leer {path}.", hint=cause) from exc

    def ruleset(self, full: str) -> tuple[int | None, dict]:
        """Id and detail of the ruleset ``mth`` created in ``full``; ``(None, {})`` when there is none.

        Raises:
            MthError: GitHub did not answer: what is protected is unknown, so nothing may be rewritten.
        """
        listed = self._read(f"repos/{full}/rulesets")
        if not isinstance(listed, list):
            raise MthError("No se han podido leer los rulesets del repositorio.")
        found = next((r for r in listed if isinstance(r, dict) and r.get("name") == RULESET), None)
        if not found:
            return None, {}
        detail = self._read(f"repos/{full}/rulesets/{found['id']}")
        conditions = detail.get("conditions") if isinstance(detail, dict) else None
        if not isinstance(((conditions or {}).get("ref_name") or {}).get("include"), list):
            raise MthError("No se ha podido leer el ruleset de claude-methodology.")
        return found["id"], detail

    def protection(self, branch: str) -> str | None:
        """Who makes ``branch`` require a pull request: ``"mth"`` (our ruleset), ``"other"`` or ``None``.

        Raises:
            MthError: GitHub cannot be asked for the rules of the branch.
        """
        name = quote(branch, safe="/")
        rules = self._read(f"repos/{{owner}}/{{repo}}/rules/branches/{name}")
        ids = {r.get("ruleset_id") for r in rules if isinstance(r, dict) and r.get("type") == "pull_request"} \
            if isinstance(rules, list) else set()
        try:
            classic = self._read(f"repos/{{owner}}/{{repo}}/branches/{name}/protection")
        except MthError as exc:  # GitHub answers 404 for a branch without classic protection
            if "HTTP 404" not in (exc.hint or ""):
                if not ids:
                    raise
                warn(f"No se ha podido leer la protección clásica de {branch}: {exc.hint}", stderr=True)
            classic = None
        if isinstance(classic, dict) and classic.get("required_pull_request_reviews"):
            return "other"
        if not ids:
            return None
        try:
            ours = self.ruleset(self._read("repos/{owner}/{repo}")["full_name"])[0]
        except (MthError, KeyError, TypeError) as exc:  # protected for sure, by whom unknown
            warn(f"No se sabe quién protege {branch}: {exc}", stderr=True)
            return "other"
        return "mth" if ids == {ours} else "other"

    def merge(self, number: int, subject: str, body: str) -> None:
        """Merge with a merge commit (history of the branch is preserved)."""
        self._gh_repo("pr", "merge", str(number), "--merge", "--subject", subject, "--body", body)
        say(f"· PR #{number} mergeado con merge commit")

    def release(self, tag: str, notes: str) -> None:
        if self._gh_repo("release", "view", tag, check=False).returncode == 0:
            return
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(notes or tag)
            notes_file = fh.name
        try:
            self._gh_repo("release", "create", tag, "--title", tag, "--notes-file", notes_file, "--verify-tag")
        finally:
            os.unlink(notes_file)
        say(f"· Release de GitHub {tag} publicada")

    def api(self, method: str, path: str, payload: dict | None = None, check: bool = True,
            timeout: float | None = None):
        if self.repo:
            path = path.replace("{owner}/{repo}", self.repo)
        args = ["api", "-X", method, path, "-H", "Accept: application/vnd.github+json"]
        if payload is not None:
            args += ["--input", "-"]
        return run(["gh", *args], cwd=self.root, check=check, timeout=timeout,
                   input_text=json.dumps(payload) if payload is not None else None)
