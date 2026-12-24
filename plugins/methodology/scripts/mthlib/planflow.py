"""Two-level plans (ADR-0038, SPEC-0037): a general plan with the branches of a feature and one plan per branch.

A general plan is recognised by the ``Rama hija`` column of its ``Fases`` table, and a branch plan by its
``Commits previstos`` section. Plans of earlier formats match neither and keep their previous rules.
Only local files of ``.work/plans/`` are read, always through ``planfmt.raw`` and its size limit.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Sequence

from . import branches, objectives, plan, planfmt
from .errors import MthError
from .files import atomic_write

GENERAL_SECTIONS = ("Idea", "Decisiones acordadas", "Objetivos", "Fases", "Agentes a instalar", "Fuera de alcance",
                    "Riesgos", "Preguntas abiertas", "Registro de ejecución")
BRANCH_SECTIONS = ("Objetivo", "Objetivos", "Tareas", "Pruebas", "Commits previstos", "Desviaciones")
PHASE_COLUMNS = ("Fase", "Rama hija", "Objetivo", "Completa cuando")
TASK_COLUMNS = ("Tarea", "Oleada", "Ficheros", "Criterios", "Modelo", "Hecho cuando")

_CHILD_NAME = re.compile(rf"^(?:{'|'.join(branches.CHILD_KINDS)})-{branches.SLUG}$")

GENERAL_TEMPLATE = """# {ident} · {title}

- Estado: borrador
- Fecha: {today}
- Acordado con: —
- Refs: —
- Rama: —

## Idea

## Decisiones acordadas

## Objetivos

| ID | Fase | Objetivo funcional | Se comprueba con |
|---|---|---|---|

## Fases

| Fase | Rama hija | Objetivo | Completa cuando |
|---|---|---|---|

## Agentes a instalar

Ninguno.

## Fuera de alcance

## Riesgos

## Preguntas abiertas

## Registro de ejecución
"""
_BRANCH_BODY = """
## Objetivo

## Objetivos

| ID | Objetivo | Comprobación |
|---|---|---|

## Tareas

| Tarea | Oleada | Ficheros | Criterios | Modelo | Hecho cuando |
|---|---|---|---|---|---|

## Pruebas

## Commits previstos

## Desviaciones
"""
SINGLE_TEMPLATE = """# {ident} · {title}

- Estado: borrador
- Fecha: {today}
- Acordado con: —
- Refs: —
- Rama: —
""" + _BRANCH_BODY


def is_general(text: str) -> bool:
    """Whether ``text`` is a general plan: its ``Fases`` table names the child branches."""
    found = planfmt.sections(text).get("Fases")
    return bool(found) and "Rama hija" in planfmt.table(found[1])[0]


def is_branch_plan(text: str) -> bool:
    """Whether ``text`` is the plan of one branch (a child or a single one)."""
    sections = planfmt.sections(text)
    return "Commits previstos" in sections and not {"Idea", "Agentes a instalar"} & set(sections)


def phases(text: str) -> list[str]:
    """Child branch names (``<kind>-<slug>``) of the ``Fases`` table, in order."""
    header, body = planfmt.table(planfmt.sections(text)["Fases"][1])
    column = header.index("Rama hija")
    return [cells[column].strip("` ") for _, cells in body if len(cells) > column]


def looks_general(text: str) -> bool:
    """A general plan even if its ``Fases`` table is damaged: it installs agents and has no ``Tareas``."""
    found = planfmt.sections(text)
    return is_general(text) or ("Agentes a instalar" in found and "Tareas" not in found)


def is_older_format(text: str) -> bool:
    """A plan of before the two levels, recognised by what it has: tasks, or the phases of a roadmap."""
    found = planfmt.sections(text)
    return "Idea" in found and ("Tareas" in found or ("Fases" in found and "Agentes a instalar" not in found))


def check_phases(text: str) -> list[planfmt.Problem]:
    """Every problem of the ``Fases`` table: columns, separator, rows, names and documentation first."""
    start, rows = planfmt.sections(text).get("Fases", (0, []))
    header, body = planfmt.table(rows)
    if (bad := planfmt.damaged_table(rows)) is not None:
        return [planfmt.Problem(bad, "la tabla de fases está dañada (falta el separador o una barra inicial)")]
    if tuple(header) != PHASE_COLUMNS:
        return [planfmt.Problem(start, "la tabla de fases debe tener las columnas: " + " | ".join(PHASE_COLUMNS))]
    problems = [planfmt.Problem(n, "fila de fase con columnas de más o de menos") for n, cells in body
                if len(cells) != len(PHASE_COLUMNS)]
    if problems:
        return problems
    names = phases(text)
    if not names or not names[0].startswith("docs-"):
        problems.append(planfmt.Problem(start, "la fase 1 debe ser una hija de documentación (docs-…)"))
    problems += [planfmt.Problem(start, f"nombre de rama hija inválido: '{n}'") for n in names if not _CHILD_NAME.fullmatch(n)]
    if len(names) != len(set(names)):
        problems.append(planfmt.Problem(start, "hay ramas hijas repetidas en las fases"))
    return problems


def check_general(text: str) -> list[planfmt.Problem]:
    """Every problem that keeps a general plan from being agreed (empty when it is valid)."""
    found = planfmt.sections(text)
    problems = planfmt.section_problems(found, GENERAL_SECTIONS)
    if "Preguntas abiertas" in found:
        problems += planfmt.question_problems(*found["Preguntas abiertas"])
    if "Tareas" in found:
        problems.append(planfmt.Problem(found["Tareas"][0], "un plan general no lleva tareas: van en el plan de cada rama"))
    if "Objetivos" in found:
        problems += objectives.check_general(text)
    return problems + (check_phases(text) if "Fases" in found else [])


def branch_tasks(text: str, ladder: Sequence[str] | None = None) -> tuple[list[plan.Task], list[planfmt.Problem]]:
    """The tasks of a branch plan and every problem of their table (empty problems when it can be used)."""
    start, rows = planfmt.sections(text).get("Tareas", (0, []))
    header, body = planfmt.table(rows)
    if (bad := planfmt.damaged_table(rows)) is not None:
        return [], [planfmt.Problem(bad, "la tabla de tareas está dañada (falta el separador o una barra inicial)")]
    if tuple(header) != TASK_COLUMNS:
        return [], [planfmt.Problem(start, "la tabla de tareas debe tener las columnas: " + " | ".join(TASK_COLUMNS))]
    if not body:
        return [], [planfmt.Problem(start, "el plan no tiene tareas")]
    goals = [ident for ident, _, _ in objectives.branch_checks(text)]
    tasks, problems = plan.check_branch_tasks(rows, ladder, goals)
    return tasks, [planfmt.Problem(p.line, p.message) for p in problems]


def wave_key(path: Path, is_child: bool) -> tuple[str, str]:
    """``(key, PLAN-NNNN)`` of the branch plan at ``path``: its waves are recorded under the key (SPEC-0037)."""
    ident = planfmt.ident_of(path.parent if is_child else path)
    return (f"{ident}-{path.stem}" if is_child else path.stem), ident


def check_branch(text: str) -> list[planfmt.Problem]:
    """Every problem that keeps a branch plan from being used (empty when complete)."""
    sections = planfmt.sections(text)
    problems = planfmt.section_problems(sections, BRANCH_SECTIONS)
    for name in ("Objetivo", "Pruebas", "Commits previstos"):
        if name in sections and not any(line.strip() for _, line in sections[name][1]):
            problems.append(planfmt.Problem(sections[name][0], f"«{name}» está vacía"))
    if "Tareas" in sections:
        problems += branch_tasks(text)[1]
    if "Objetivos" in sections:
        problems += objectives.check_branch(text)
    return problems


def _require(problems: list[planfmt.Problem], what: str) -> None:
    if problems:
        raise MthError(f"{what} está incompleto:\n" + planfmt.listing(problems),
                       hint="Complétalo y repite el comando.")


def child_plan_dir(plan_path: Path) -> Path:
    """The folder of the branch plans of the general plan at ``plan_path``."""
    return plan_path.with_suffix("")


def create_child(plan_path: Path, name: str) -> Path:
    """Create the folder and an empty plan for the child ``name`` of the general plan, numbered in creation order.

    Raises:
        MthError: Invalid name, the plan is unreadable or not general, or the child already has a plan.
    """
    if not _CHILD_NAME.fullmatch(name):
        raise MthError(f"Nombre de rama hija inválido: '{name}' (<tipo>-<slug>).")
    ident = planfmt.ident_of(plan_path)
    if not is_general(planfmt.raw(plan_path)):
        raise MthError(f"{ident} no es un plan general: no tiene hijas.")
    folder = child_plan_dir(plan_path)
    folder.mkdir(parents=True, exist_ok=True)
    if existing := child_plan(plan_path, name):
        raise MthError(f"Ya existe el plan de {name}: {existing.name}.")
    path = folder / f"{len(list(folder.glob('*.md'))) + 1:02d}-{name}.md"
    atomic_write(path, f"# {ident} · {name}\n" + _BRANCH_BODY)
    return path


def child_plan(plan_path: Path, name: str) -> Path | None:
    """The branch plan of the child ``name``, if it has one."""
    pattern = re.compile(rf"^\d{{2}}-{re.escape(name)}\.md$")
    return next((p for p in sorted(child_plan_dir(plan_path).glob("*.md")) if pattern.match(p.name)), None)


def merge_line(head: str, base: str) -> str:
    """The line with which ``mth`` states, in a merge commit, which branch went where."""
    return f"Merge {head} into {base}."


def integrated_children(log: str, parent: str) -> list[str]:
    """Children of ``parent`` merged into it, from a log of merge commits (``--format=%x00%B``).

    The line of ``mth`` counts as subject or first body line; the default subjects of GitHub, GitLab and
    ``git merge`` only as subject, so that a merge made by hand or on the forge does not block the feature.
    A child without commits has no merge.
    """
    name, child = re.escape(parent), rf"{re.escape(parent)}--([a-z0-9-]+)"
    own = re.compile(rf"Merge {child} into {name}\.")
    subjects = (own, re.compile(rf"Merge pull request #\d+ from [^/\s]+/{child}"),
                re.compile(rf"Merge (?:remote-tracking )?branch '(?:origin/)?{child}' into '?{name}'?"))
    found = []
    for message in log.split("\0"):
        lines = [line.strip() for line in message.splitlines() if line.strip()]
        matches = [pattern.fullmatch(lines[0]) for pattern in subjects] if lines else []
        matches += [own.fullmatch(line) for line in lines[1:2]]
        found += [match.group(1) for match in matches if match]
    return found


def check_child(plan_path: Path, text: str, name: str, done: list[str]) -> str:
    """A child of a general plan may start: documentation first and with a complete branch plan.

    ``text`` has a usable ``Fases`` table (``check_phases``).

    Returns:
        The name of the documentation child.

    Raises:
        MthError: Documentation is not integrated yet, or the branch plan is incomplete.
    """
    first = phases(text)[0]
    if name != first and first not in done:
        raise MthError(f"La primera hija es {first}: intégrala antes de crear {name}.")
    path = child_plan(plan_path, name)
    if path is None:
        raise MthError(f"Falta el plan de la rama {name}.",
                       hint=f"Créalo con `mth plan child {planfmt.ident_of(plan_path)} {name}` y complétalo.")
    _require(check_branch(planfmt.raw(path)), f"El plan {path.name}")
    return first


def check_single(text: str, ident: str) -> None:
    """Require a complete branch plan for a single branch.

    Raises:
        MthError: It is incomplete; lists what is missing.
    """
    _require(check_branch(text), f"El plan {ident}")


def pending_phases(text: str, done: list[str]) -> list[str]:
    """Phases neither integrated nor discarded with a reason in the execution log."""
    log = "\n".join(line for _, line in planfmt.sections(text).get("Registro de ejecución", (0, []))[1])
    return [n for n in phases(text)
            if n not in done and not re.search(rf"Descartada: `{re.escape(n)}` — \S", log)]
