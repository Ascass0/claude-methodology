"""Stop hook: an agreed plan runs until its objectives are met (ADR-0041, SPEC-0040).

It blocks the end of a turn on a branch of a running, unpaused plan when ``autonomy.level`` is ``full``.
It can never trap a session: it gives up after ``MAX_BLOCKS`` blocks without progress and on any failure.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from . import branches, objectives, plangates, planflow, plans, work
from .config import CONFIG_PATH, load
from .errors import MthError
from .files import atomic_write
from .git import Git
from .log import Tracer
from .proc import run

MAX_BLOCKS = 3
GIT_TIMEOUT = 10  # seconds per git call: the hook must not hold the end of a turn
MAX_HASHED = 1024 * 1024  # bytes read of each changed file
MAX_FILES = 500  # changed files whose content is read


def _say(message: str) -> None:
    print(json.dumps({"systemMessage": f"[claude-methodology] {message}"}))


def _git(git: Git, *args: str) -> str:
    return run(["git", *args], cwd=git.root, timeout=GIT_TIMEOUT).stdout


def _changed(git: Git) -> list[str]:
    """Content of every changed or new file (bounded), so that editing counts and rewriting the same does not."""
    names = _git(git, "diff", "--name-only", "-z", "HEAD").split("\0")
    names += _git(git, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    found = []
    for index, name in enumerate(sorted(set(filter(None, names)))):
        if index >= MAX_FILES:  # past the bound only the name counts
            found.append(name)
            continue
        path = git.root / name
        try:
            if not path.is_file():
                found.append(f"{name}:-")
                continue
            with path.open("rb") as handle:
                found.append(f"{name}:{path.stat().st_size}:{hashlib.sha256(handle.read(MAX_HASHED)).hexdigest()}")
        except OSError:
            found.append(f"{name}:?")
    return found


def _fingerprint(git: Git, plan_path: Path) -> str:
    """What changes when the work advances: HEAD, the tree and the plans."""
    files = [plan_path, *sorted(planflow.child_plan_dir(plan_path).glob("*.md"))]
    parts = [_git(git, "rev-parse", "HEAD"), *_changed(git), *(plans.raw(f) for f in files)]
    return hashlib.sha256("\0".join(parts).encode("utf-8", "replace")).hexdigest()


def _next_step(plan: plans.Plan, text: str, info: branches.BranchInfo, branch: str) -> str:
    if info.is_child or not planflow.looks_general(text):
        step = f"Termina la rama {branch}: cumple sus objetivos (`mth plan goals`), commitea e intégrala."
    else:
        missing = objectives.unmet(text)
        step = ("Sigue con la próxima fase del plan general (su plan de rama y `mth branch … --child`) "
                "y, con todas integradas, comprueba los objetivos e integra la feature."
                + (f" Objetivos sin evidencia: {', '.join(missing)}." if missing else ""))
    return (f"{plan.ident} está en curso y no se pregunta si continuar. {step} Si debes parar de verdad: "
            f"`mth plan pause {plan.ident} --reason {'|'.join(plans.PAUSE_REASONS)} \"<motivo>\"`.")


def _count_block(state_path: Path, fingerprint: str) -> int:
    """How many turns in a row end with ``fingerprint``, this one included; records it.

    A damaged state file is overwritten and counts as given up: it must not disable the hook for good.
    """
    previous: dict = {}
    if state_path.is_file():
        try:
            previous = dict(json.loads(state_path.read_text(encoding="utf-8")))
        except (ValueError, TypeError):
            atomic_write(state_path, "{}")
            raise MthError(f"{state_path} estaba dañado y se ha reiniciado.") from None
    blocks = previous.get("blocks", 0) + 1 if previous.get("fingerprint") == fingerprint else 1
    state_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(state_path, json.dumps({"fingerprint": fingerprint, "blocks": min(blocks, MAX_BLOCKS + 1)}))
    return blocks


def _trace(cwd: str, name: str, **fields: str) -> None:
    """Record why the hook did not block; tracing never changes the answer."""
    try:
        Tracer(Git.discover(Path(cwd)).git_dir(), "stop").event(name, **fields)
    except (MthError, OSError):
        pass  # without a repository there is nowhere to record it


def _decide(event: dict) -> None:
    try:
        git = Git.discover(Path(event.get("cwd") or "."))
    except MthError:
        return
    if not (git.root / CONFIG_PATH).is_file():
        return
    cfg = load(git.root)
    if cfg["autonomy"]["level"] != "full":
        return
    branch = git.current_branch()
    info = branches.parse(branch, cfg)
    if info is None:
        return
    found, broken = plans.listing(plans.directory_of(git.root))
    plan = plans.running_for(found, info.top)
    if plan is None:
        if broken:
            _trace(str(git.root), "stop.skip", reason="unreadable plans")
            _say(f"planes ilegibles, no se comprueba la ejecución: {', '.join(p.name for p in broken)}.")
        return
    if plan.paused:
        return
    if plangates.linked(git.root, plan.path) or _git(git, "ls-files", "--", f":(icase){plan.path.relative_to(git.root).as_posix()}"):
        _trace(str(git.root), "stop.skip", reason="plan not local", plan=plan.ident)
        _say(f"{plan.path.name} está versionado o es un enlace: un plan es local y no dirige la sesión.")
        return
    tracer = Tracer(git.git_dir(), "stop")
    # written before answering: if the count cannot be kept, the turn is not blocked
    if _count_block(git.root / work.WORK_DIR / "tmp" / "stopgate.json", _fingerprint(git, plan.path)) > MAX_BLOCKS:
        tracer.event("stop.giveup", plan=plan.ident, branch=branch)  # SPEC-0040/AC-07
        _say(f"{MAX_BLOCKS} bloqueos sin progreso en {plan.ident}: se deja terminar.")
        return
    tracer.event("stop.block", plan=plan.ident, branch=branch)
    print(json.dumps({"decision": "block", "reason": _next_step(plan, plans.raw(plan.path), info, branch)}))


def main(stdin: str) -> int:
    """Answer the Stop hook event in ``stdin``: print the decision, keep the count in ``.work/tmp/``.

    Returns:
        Always 0: any failure is reported as a message and lets the turn end (SPEC-0040/AC-08).
    """
    cwd = "."
    try:
        event = json.loads(stdin or "{}")
        cwd = event.get("cwd") or "."
        _decide(event)
    except Exception as exc:  # noqa: BLE001 — boundary of a hook: fail-open
        _trace(cwd, "stop.error", error=type(exc).__name__, reason=str(exc)[:300])
        _say(f"hook Stop no disponible: {type(exc).__name__}: {exc}")
    return 0
