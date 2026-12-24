"""The gates of the two-level plans and their objectives (ADR-0038, ADR-0041, SPEC-0037, SPEC-0040)."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Iterator

from . import branches, objectives, planfmt, planflow, plans
from .agent_guard import redact
from .errors import MthError
from .log import say
from .proc import run_check

if TYPE_CHECKING:
    from .flow import Ctx

CHECK_TIMEOUT = 600  # seconds; a check is a test or a command, not a deployment


def plans_dir(ctx: Ctx) -> Path:
    """The plans directory of the repository of ``ctx``."""
    return plans.directory_of(ctx.root)


def linked(root: Path, path: Path) -> bool:
    """Whether ``path`` is reached through a symbolic link, which git would not follow to tell if it is versioned."""
    return path.resolve() != root.resolve() / path.relative_to(root)


def require_local(ctx: Ctx, path: Path) -> None:
    """A plan carries commands to run: it must be a local file, never one the repository brought (ADR-0041).

    Raises:
        MthError: git tracks the file, or it is reached through a symbolic link.
    """
    if linked(ctx.root, path):
        raise MthError(f"{path.name} se alcanza por un enlace simbólico: un plan es un fichero local del repositorio.",
                       hint="Sustituye el enlace por el directorio o el fichero real.")
    if ctx.git.out("ls-files", "--", f":(icase){path.relative_to(ctx.root).as_posix()}"):
        raise MthError(f"{path.name} está versionado: un plan es local y no se ejecuta lo que traiga el repositorio.",
                       hint="Quítalo del repositorio (`git rm --cached`) y revisa su contenido.")


@contextmanager
def traced(ctx: Ctx, branch: str, operation: str) -> Iterator[None]:
    """Leave a ``plan.denied`` event when a plan gate rejects ``operation``."""
    try:
        yield
    except MthError as error:
        ctx.tracer.event("plan.denied", branch=branch, operation=operation, reason=error.message.splitlines()[0])
        raise


def general_plan(ctx: Ctx, info: branches.BranchInfo) -> tuple[Path, str] | None:
    """The general plan that gates the feature of ``info``; ``None`` if plans are not required or it has an older one.

    Raises:
        MthError: No running plan lists the branch, or its phases are unusable: the gates deny instead of opening.
    """
    if "feat" != info.kind or "feat" not in ctx.cfg["plans"]["required_for"]:
        return None
    found, broken = plans.listing(plans_dir(ctx))
    plan = plans.running_for(found, info.top)
    if plan is None:
        if broken:  # SPEC-0037/FM-04: an unreadable plan may be the one that gates this branch
            raise MthError(f"Planes ilegibles: {', '.join(p.name for p in broken)}.", hint="Corrígelos antes de seguir.")
        raise MthError(f"Ningún plan en curso lista la rama {info.top}.",
                       hint="Recupera su plan en .work/plans/ con estado «en curso» y la rama en «Rama:».")
    text = plans.raw(plan.path)
    if not planflow.looks_general(text):
        return None
    if problems := planflow.check_phases(text):  # SPEC-0037/FM-05
        raise MthError(f"La tabla de fases de {plan.path.name} no sirve:\n" + planfmt.listing(problems),
                       hint="Corrígela antes de seguir.")
    return plan.path, text


def integrated(ctx: Ctx, info: branches.BranchInfo) -> list[str]:
    """Children of the feature of ``info`` already merged into it, as the remote records them."""
    g = ctx.git
    parent = g.remote_ref(info.top)
    if not g.ok("rev-parse", "--verify", "--quiet", parent):
        return []
    log = g.out("log", "--merges", "--format=%x00%B", f"{g.remote_ref(ctx.cfg.development)}..{parent}")
    return planflow.integrated_children(log, info.top)


def branch_plan(ctx: Ctx, info: branches.BranchInfo, branch: str) -> tuple[Path, str] | None:
    """The branch plan of ``branch``; ``None`` if it has none to hold it to (no running plan, or an older format).

    Raises:
        MthError: A child of a general plan has no branch plan, or the plan of the branch cannot be checked.
    """
    found, broken = plans.listing(plans_dir(ctx))
    plan = plans.running_for(found, info.top)
    if plan is None:
        if broken:  # SPEC-0037/FM-04: an unreadable plan may be the one of this branch
            raise MthError(f"Planes ilegibles: {', '.join(p.name for p in broken)}.", hint="Corrígelos antes de seguir.")
        return None
    text = plans.raw(plan.path)
    if not info.is_child:
        if planflow.is_branch_plan(text):
            return plan.path, text
    elif planflow.looks_general(text):
        path = planflow.child_plan(plan.path, branch.split("--", 1)[1])
        if path is None:
            raise MthError(f"Falta el plan de la rama {branch}: sin él no se comprueban sus objetivos.")
        return path, plans.raw(path)
    if planflow.is_older_format(text) or (not info.is_child and planflow.looks_general(text)):
        return None  # a parent is held to the objectives of its general plan, not to branch checks
    raise MthError(f"{plan.path.name} no es un plan que se pueda comprobar: sin él no se integra {branch}.",
                   hint="Recupera sus secciones (plantillas de `mth plan new`).")


def run_goals(ctx: Ctx, path: Path, text: str, branch: str) -> list[tuple[str, str, str | None]]:
    """Run the checks of the branch plan at ``path``: ``(id, objective, reason it is not met or None)``.

    Raises:
        MthError: The plan is versioned or its objectives are not usable.
    """
    require_local(ctx, path)
    if problems := objectives.check_branch(text):
        raise MthError("Los objetivos de la rama no sirven:\n" + planfmt.listing(problems),
                       hint="Complétalos en el plan de la rama.")
    from . import guard  # lazy: only running checks needs it (SPEC-0031)
    protected, autonomy = {ctx.cfg.main, ctx.cfg.development}, ctx.cfg["autonomy"]["level"]
    results = []
    for ident, goal, command in objectives.branch_checks(text):
        # SPEC-0040/AC-09: a plan is not a way around the guard nor around what the autonomy level asks to confirm
        blocked = guard.violation(command, protected, branch) or guard.confirmation(command, autonomy)
        say(f"· {ident}: {command}")
        why = f"el guard lo bloquea: {blocked}" if blocked else run_check(command, ctx.root, CHECK_TIMEOUT)
        why = why and redact(why)
        ctx.tracer.event("plan.goal", branch=branch, goal=ident, met=why is None, reason=why and why.splitlines()[0])
        results.append((ident, goal, why))
    return results


def _published_state(ctx: Ctx) -> tuple[str, str]:
    return ctx.git.out("rev-parse", "HEAD"), ctx.git.out("status", "--porcelain", "--untracked-files=no")


def require_objectives(ctx: Ctx, info: branches.BranchInfo, branch: str) -> None:
    """A branch is merged only with its objectives met (SPEC-0040/AC-03, AC-04).

    Raises:
        MthError: A plan is missing, versioned or unusable, a check fails or changes versioned files, or the feature
            has an objective without evidence.
    """
    if info.kind not in ctx.cfg["plans"]["required_for"]:
        return
    with traced(ctx, branch, "integrate"):
        if (found := branch_plan(ctx, info, branch)) is not None:
            before = _published_state(ctx)
            results = run_goals(ctx, found[0], found[1], branch)
            if failed := [(i, goal, why) for i, goal, why in results if why]:
                raise MthError(f"Objetivos sin cumplir: {', '.join(i for i, _, _ in failed)}\n"
                               + "\n".join(f"  - {i} {goal}: {why}" for i, goal, why in failed),
                               hint="`mth plan goals` los repite.")
            if _published_state(ctx) != before:  # what was reviewed and scanned is what gets published
                raise MthError("Una comprobación ha cambiado commits o ficheros versionados.",
                               hint="Una comprobación solo comprueba: corrígela y revisa los cambios que ha dejado.")
        if not info.is_child and (general := general_plan(ctx, info)) is not None:
            if problems := objectives.check_general(general[1]):
                raise MthError("Los objetivos del plan general no sirven:\n" + planfmt.listing(problems))
            if pending := objectives.unmet(general[1]):
                raise MthError(f"Objetivos sin cumplir: {', '.join(pending)}.",
                               hint="Anota en el Registro de ejecución «Cumplido: `O-NN` — evidencia».")
