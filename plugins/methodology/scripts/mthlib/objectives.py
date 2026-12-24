"""The measurable objectives of a plan (ADR-0041, SPEC-0040): pure parsing and validation of plan text.

A general plan states functional objectives (``O-NN``) per phase; a branch plan states objectives (``B-NN``)
that a command checks. An objective of a general plan is met when its execution log says so with evidence.
"""
from __future__ import annotations

import re

from . import planfmt

GENERAL_COLUMNS = ("ID", "Fase", "Objetivo funcional", "Se comprueba con")
BRANCH_COLUMNS = ("ID", "Objetivo", "Comprobación")
MAX_OBJECTIVES = 50

_COMMAND = re.compile(r"`([^`]+)`")


def _rows(text: str, columns: tuple[str, ...], prefix: str) -> tuple[list[tuple[int, list[str]]], list[planfmt.Problem]]:
    start, rows = planfmt.sections(text).get("Objetivos", (0, []))
    header, body = planfmt.table(rows)
    if (bad := planfmt.damaged_table(rows)) is not None:
        return [], [planfmt.Problem(bad, "la tabla de objetivos está dañada (falta el separador o una barra inicial)")]
    if tuple(header) != columns:
        return [], [planfmt.Problem(start, "la tabla de objetivos debe tener las columnas: " + " | ".join(columns))]
    if not body or len(body) > MAX_OBJECTIVES:
        return [], [planfmt.Problem(start, f"los objetivos deben ser entre 1 y {MAX_OBJECTIVES}")]
    good, problems, seen = [], [], set()
    for line, cells in body:
        if len(cells) != len(columns) or not all(cells):
            problems.append(planfmt.Problem(line, "fila de objetivo incompleta (¿un «|» dentro de una celda?)"))
        elif not re.fullmatch(rf"{prefix}-\d{{2}}", cells[0]) or cells[0] in seen:
            problems.append(planfmt.Problem(line, f"ID de objetivo inválido o repetido: '{cells[0]}' ({prefix}-NN)"))
        else:
            seen.add(cells[0])
            good.append((line, cells))
    return good, problems


def check_general(text: str) -> list[planfmt.Problem]:
    """Every problem of the objectives of a general plan: the table, and a phase without objective."""
    rows, problems = _rows(text, GENERAL_COLUMNS, "O")
    header, body = planfmt.table(planfmt.sections(text).get("Fases", (0, []))[1])
    if rows and "Fase" in header:
        covered = {cells[1] for _, cells in rows}
        column = header.index("Fase")
        problems += [planfmt.Problem(line, f"la fase {cells[column]} no tiene ningún objetivo")
                     for line, cells in body if len(cells) > column and cells[column] not in covered]
    return problems


def check_branch(text: str) -> list[planfmt.Problem]:
    """Every problem of the objectives of a branch plan: the table, and a check that is not a command."""
    rows, problems = _rows(text, BRANCH_COLUMNS, "B")
    return problems + [planfmt.Problem(line, f"{cells[0]}: la comprobación debe ser un comando entre comillas invertidas")
                       for line, cells in rows if not _COMMAND.fullmatch(cells[2])]


def branch_checks(text: str) -> list[tuple[str, str, str]]:
    """``(id, objective, command)`` of a valid branch plan."""
    return [(cells[0], cells[1], cells[2].strip("`")) for _, cells in _rows(text, BRANCH_COLUMNS, "B")[0]]


def unmet(text: str) -> list[str]:
    """Objectives of a general plan without a ``Cumplido: `O-NN` — evidence`` line in its execution log."""
    log = "\n".join(line for _, line in planfmt.sections(text).get("Registro de ejecución", (0, []))[1])
    return [cells[0] for _, cells in _rows(text, GENERAL_COLUMNS, "O")[0]
            if not re.search(rf"Cumplido: `{cells[0]}` — \S", log)]
