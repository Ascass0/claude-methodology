"""Local integration with a merge commit, and the CI gate of ``development`` (ADR-0040, SPEC-0039).

Only ``main`` is reached through a pull request. Everything else is ``git merge --no-ff`` and a push. Nothing is
published that no gate saw: a target with local commits of its own is refused, and a refused push is undone.
"""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

from . import branches, forge
from .agent_guard import redact
from .errors import MthError
from .log import say, warn
from .proc import CommandTimeout

if TYPE_CHECKING:
    from .flow import Ctx

BACK_PREFIX = "chore/merge-main-"  # the branch that solves a conflicting merge of main back into development
_PUSH_ATTEMPTS = 3
_PUSH_TIMEOUT = 300  # seconds
_PUSH_BACKOFF_SECONDS = 2  # grows with each retry
# Only what GitHub and GitLab say for a protected branch: any other server refusal is shown as it is.
_PROTECTED = ("protected branch", "gh006", "changes must be made through a pull request")


def _switch(ctx: Ctx, target: str) -> None:
    g = ctx.git
    if g.local_has(target):
        g.out("checkout", target)
    else:
        g.out("checkout", "-b", target, "--track", f"{g.remote}/{target}")


def _own_unpushed_merge(ctx: Ctx, target: str, source: str) -> list[str] | None:
    """Parents of the tip of the local ``target`` when it is a merge of ``source`` that never reached the remote."""
    g = ctx.git
    remote = g.remote_ref(target)
    parents = g.parents(target)
    if len(parents) != 2 or g.is_ancestor(target, remote):
        return None
    if not (g.is_ancestor(parents[0], remote) and g.is_ancestor(parents[1], source)):
        return None
    return parents


def _discard(ctx: Ctx, target: str) -> None:
    """Drop that merge from the checked-out ``target``: its two sides remain, only the merge commit goes."""
    g = ctx.git
    say(f"· Se descarta un merge local de {target} que no llegó a subirse ({g.sha(target)[:8]}); se rehace")
    ctx.tracer.event("integrate.discard", target=target, sha=g.sha(target))
    g.out("reset", "-q", "--keep", g.remote_ref(target))


def _require_no_local_commits(ctx: Ctx, target: str, carried_by: str | None = None) -> None:
    """Refuse commits of the local ``target`` that the push would publish without having passed any gate.

    Raises:
        MthError: ``target`` has commits that are neither on the remote nor in ``carried_by`` (the gated branch).
    """
    g = ctx.git
    if g.is_ancestor(target, g.remote_ref(target)) or (carried_by and g.is_ancestor(target, carried_by)):
        return
    raise MthError(f"La rama local '{target}' tiene commits que no están en {g.remote}/{target}.",
                   hint="Llévalos a una rama de trabajo; en el destino solo entra lo que integra mth.")


def _merge(ctx: Ctx, source: str, message: str) -> tuple[bool, str] | None:
    """``git merge --no-ff`` of ``source``: ``None`` when done, else (whether it conflicts, what git said)."""
    done = ctx.git.merge_no_ff(source, message)
    if done.returncode == 0:
        return None
    conflicted = bool(ctx.git.out("diff", "--name-only", "--diff-filter=U"))
    ctx.git.try_run("merge", "--abort")
    cause = redact((done.stderr or done.stdout).strip())[-600:]
    ctx.tracer.event("integrate.merge_failed", source=source, conflict=conflicted, cause=cause)
    return conflicted, cause


def _push_or_undo(ctx: Ctx, target: str) -> str | None:
    """Push ``target``; unless it arrived, leave it as the remote has it and return what went wrong."""
    g = ctx.git
    try:
        done = g.try_run("push", g.remote, target, timeout=_PUSH_TIMEOUT)
        if done.returncode == 0:
            return None
        cause = redact((done.stderr or done.stdout).strip())
    except CommandTimeout as error:
        cause = error.message
    try:
        g.fetch()
    except MthError as error:  # offline: the merge is undone anyway, over the last known remote
        cause += f"\n{error.message}"
    if g.is_ancestor(target, g.remote_ref(target)):
        return None  # it got there although the answer did not
    g.out("reset", "-q", "--keep", g.remote_ref(target))  # an unpublished merge of this very command
    ctx.tracer.event("integrate.push_refused", target=target, cause=cause[-600:])
    return cause[-600:]


def _refusal(target: str, cause: str, hint: str) -> MthError:
    if any(mark in cause.lower() for mark in _PROTECTED):  # SPEC-0039/FM-06
        return MthError(f"El remoto rechaza el push a {target} porque está protegida:\n{cause}",
                        hint="Solo main va protegida: quita la protección de esa rama en la forja.")
    return MthError(f"El push de {target} se ha rechazado:\n{cause}", hint=hint)


def is_merged(ctx: Ctx, head: str, target: str) -> bool:
    """Whether the remote ``target`` already holds the merge of the branch whose tip is ``head``.

    Raises:
        MthError: Git cannot read the remote ``target``.
    """
    g = ctx.git
    merges = g.out("log", "--merges", "--first-parent", "--format=%P", g.remote_ref(target))
    return any(line.split()[1:2] == [head] for line in merges.splitlines())


def resume_interrupted(ctx: Ctx) -> None:
    """Back to the work branch whose merge an earlier run left half done on the current branch (SPEC-0039/AC-04).

    Effects: checks out that branch; the merge stays in the target for ``merge_branch`` to push or redo.

    Raises:
        MthError: The tree has uncommitted changes or git fails.
    """
    g = ctx.git
    current = g.current_branch()
    parents = g.parents("HEAD")
    if len(parents) != 2:
        return
    for name in g.out("branch", "--format=%(refname:short)", "--points-at", parents[1]).splitlines():
        try:
            info = branches.parse(name, ctx.cfg)
        except MthError:
            continue
        if info is not None and branches.target_of(info, ctx.cfg) == current:
            say(f"· Se retoma la integración a medias de {name}")
            g.require_clean()
            g.out("checkout", name)
            return


def require_unmoved(ctx: Ctx, branch: str, verified: str) -> None:
    """Refuse a branch that no longer points at the commit the gates saw (ADR-0039).

    Raises:
        MthError: ``branch`` moved while the gates ran.
    """
    if ctx.git.sha(branch) != verified:
        raise MthError(f"{branch} ha cambiado mientras pasaban los gates: no se publica.",
                       hint="`mth ready` sobre el nuevo contenido y repite `mth integrate`.")


def merge_branch(ctx: Ctx, branch: str, target: str, message: str, verified: str) -> None:
    """Merge the commit ``verified`` of ``branch`` into ``target``, push it and delete the branch.

    Raises:
        MthError: ``target`` has commits of its own, the merge does not apply or the push is refused;
            the remote is unchanged and ``branch`` is left checked out.
    """
    g = ctx.git
    require_unmoved(ctx, branch, verified)
    head, remote = verified, g.remote_ref(target)
    _switch(ctx, target)
    try:
        pending = False
        if parents := _own_unpushed_merge(ctx, target, branch):
            if parents != [g.sha(remote), head]:  # the remote or the branch moved since: redo it
                _discard(ctx, target)
            elif g.sha(f"{target}^{{tree}}") != g.sha(f"{head}^{{tree}}"):
                raise MthError(f"El merge sin subir de {target} tiene contenido que no está en {branch}.",
                               hint=f"Llévalo a {branch} y descarta el merge: "
                                    f"`git checkout {target} && git reset --keep {remote}`.")
            elif g.message_of(target).split() != message.split():  # only the message just checked is published
                _discard(ctx, target)
            else:
                pending = True  # SPEC-0039/AC-04: never a second merge
        if not pending:
            _require_no_local_commits(ctx, target, branch)
            g.checkout_synced(target)
            if not g.is_ancestor(target, verified):  # it advanced after the gates: nothing tested that merge
                raise MthError(f"{target} ha avanzado mientras pasaban los gates.",
                               hint="`mth sync`, `mth ready` y repite `mth integrate`.")
            if failed := _merge(ctx, verified, message):
                raise MthError(f"El merge de {branch} en {target} no se aplica:\n{failed[1]}", hint="`mth sync` y repite.")
        if cause := _push_or_undo(ctx, target):
            raise _refusal(target, cause, "Si el destino avanzó, `mth sync`, `mth ready` y repite `mth integrate`.")
    except MthError:
        g.out("checkout", branch)
        raise
    ctx.tracer.event("integrate.published", branch=branch, target=target, sha=g.sha(target))
    try:
        g.delete_branch(branch)
    except MthError as error:
        raise MthError(f"El merge de {branch} en {target} ya está publicado, pero no se ha podido borrar la rama: "
                       f"{error.message}", hint=f"Desde {branch}, repite `mth integrate` para completar la limpieza.") from error


def merge_back(ctx: Ctx, tag: str, message: str) -> None:
    """Merge ``main`` into ``development`` after publishing ``tag``, without a pull request or a CI gate.

    Done only when the remote ``development`` contains the remote ``main``.

    Raises:
        MthError: ``development`` has local commits, the merge fails (on conflict a branch to solve it is created)
            or the push is refused.
    """
    g, cfg = ctx.git, ctx.cfg
    dev, main = cfg.development, g.remote_ref(cfg.main)
    cause = ""
    for attempt in range(_PUSH_ATTEMPTS):  # development may move while we merge
        g.fetch()
        _switch(ctx, dev)
        if parents := _own_unpushed_merge(ctx, dev, main):
            automatic = g.merged_tree(*parents)
            if automatic != g.sha(f"{dev}^{{tree}}"):  # resolved by hand: keep it, never publish it
                why = ("tiene contenido propio" if automatic
                       else "no se puede comparar con el automático (conflicto, o git anterior a 2.38)")
                raise MthError(f"El merge sin subir de {dev} ({g.sha(dev)[:8]}) {why}.",
                               hint=f"Llévalo a la rama {BACK_PREFIX}{tag.replace('.', '-')} y descártalo: "
                                    f"`git checkout {dev} && git reset --keep {g.remote_ref(dev)}`.")
            _discard(ctx, dev)
        _require_no_local_commits(ctx, dev)
        g.checkout_synced(dev)
        if g.is_ancestor(main, g.remote_ref(dev)):
            return
        if failed := _merge(ctx, main, message):
            conflicted, cause = failed
            if not conflicted:
                raise MthError(f"No se puede fusionar {cfg.main} en {dev}:\n{cause}", hint="Corrige la causa y repite (un hotfix, desde su rama).")
            _raise_conflict(ctx, BACK_PREFIX + tag.replace(".", "-"))
        before = g.sha(g.remote_ref(dev))
        cause = _push_or_undo(ctx, dev)
        if cause is None:
            return
        if g.sha(g.remote_ref(dev)) == before:  # not a race: retrying cannot help
            break
        time.sleep(_PUSH_BACKOFF_SECONDS * (attempt + 1))
    raise _refusal(dev, cause, "Repite el comando (un hotfix, desde su rama).")


def _raise_conflict(ctx: Ctx, branch: str) -> None:
    g, cfg = ctx.git, ctx.cfg
    if not g.remote_has(branch):
        g.out("checkout", *([branch] if g.local_has(branch) else ["-b", branch]))
        g.push(branch)
    raise MthError(f"La vuelta de {cfg.main} a {cfg.development} tiene conflictos.",
                   hint=f"En {branch}: `git merge {g.remote}/{cfg.main}`, resuélvelos, `mth ready`, `mth commit`, "
                        "`mth integrate`; después repite el comando (un hotfix, desde su rama).")


def _ci_state(ctx: Ctx, sha: str) -> str:
    """``green``, ``red`` or ``unknown`` for ``sha``, waiting while its CI runs."""
    deadline, missing = time.monotonic() + forge.CI_TIMEOUT, 0
    try:
        hub = ctx.ready_forge()
        state = hub.ci_state(sha)
        while state not in ("green", "red", "unknown"):
            missing += state == "none"
            if missing >= forge.POLL_ATTEMPTS or time.monotonic() >= deadline:
                return "unknown"
            say("· Esperando a la CI del destino…")
            time.sleep(forge.POLL_SECONDS)
            state = hub.ci_state(sha)
    except MthError as error:
        warn(f"No se puede consultar la CI: {redact(' '.join(filter(None, (error.message, error.hint))))[-600:]}")
        return "unknown"
    return state


def _is_way_back(ctx: Ctx, branch: str) -> bool:
    """Whether ``branch`` really brings ``main`` back: it holds it and adds only merges of it or of ``development``."""
    if not branch.startswith(BACK_PREFIX):
        return False
    g = ctx.git
    main, dev = g.remote_ref(ctx.cfg.main), g.remote_ref(ctx.cfg.development)
    if g.is_ancestor(main, dev) or not g.is_ancestor(main, branch):
        return False
    own = [line.split() for line in g.out("log", "--first-parent", "--format=%P", f"{dev}..{branch}").splitlines()]
    if all(len(p) == 2 and (g.is_ancestor(p[1], main) or g.is_ancestor(p[1], dev)) for p in own):
        return True
    warn(f"{branch} tiene commits propios además de los merges: no se trata como la vuelta y pasa el gate de CI.")
    return False


def require_green_ci(ctx: Ctx, branch: str, is_single_fix: bool) -> None:
    """The CI gate before integrating ``branch`` into ``development`` (SPEC-0039/AC-05, AC-06).

    Raises:
        MthError: The CI of ``development`` is red and this is not a single ``fix/``, or it is unknown and required.
    """
    cfg = ctx.cfg
    if _is_way_back(ctx, branch):
        return
    if not forge.automated(cfg.forge):
        warn(f"Forja «{cfg.forge}»: no se comprueba la CI de {cfg.development}.")
        return
    state = _ci_state(ctx, ctx.git.sha(ctx.git.remote_ref(cfg.development)))
    ctx.tracer.event("integrate.ci", branch=branch, state=state)
    if state == "red":
        if not is_single_fix:
            raise MthError(f"La CI de {cfg.development} está en rojo.",
                           hint="Arréglala primero en una rama fix/ suelta.")
        say(f"· CI de {cfg.development} en rojo: entra la rama fix que la arregla")
    elif state == "unknown":
        if cfg["ci"]["required"]:
            raise MthError(f"No se sabe el estado de la CI de {cfg.development} y ci.required = true.",
                           hint="Espera a que termine, revisa la CI o pon ci.required = false de forma explícita.")
        warn(f"No se sabe el estado de la CI de {cfg.development}; se continúa porque ci.required = false.")
